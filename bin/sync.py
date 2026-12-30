#!/usr/bin/env python3
"""sync-curated-content service CLI. run|once|now|status|retry <id>|recapture <id>|backfill|undo <run_id>"""
from __future__ import annotations
import argparse, json, os, shutil, signal, sys, time, traceback
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib.config import load_config, REQUIRED as SECRET_ENV, OPTIONAL as OPTIONAL_ENV
from lib.journal import Journal, _now as journal_now
from lib.raindrop import RaindropClient
from lib.dropbox_store import DropboxStore, RcloneTokenProvider, EnvTokenProvider
from lib.records import Records
from lib.queue import pending, needs_capture, needs_distill, is_nowiki
from lib.capture import Deps as CapDeps, capture_one
from lib.batch import BatchDeps, breaker_since, run_batch, should_run
from lib.snapshot import Snapshot, UndoRepo
from lib.health import run_checks, write_health_files, ping_uptimerobot, status_md, claude_auth_probe, proxy_probe, status_signature, STATUS_UPLOAD_MAX_AGE
from lib.undo import undo_run
from lib.fetcher import fetch
from lib import i18n

STOP = {"flag": False}
SKILL = Path(__file__).resolve().parents[1]

def make_raindrop(cfg): return RaindropClient(cfg.raindrop_token)
def make_store(cfg, env):
    conf = Path(env.get("RCLONE_CONF", "/secrets/rclone/rclone.conf"))
    prov = RcloneTokenProvider(conf) if conf.exists() else EnvTokenProvider(cfg.dropbox_refresh_token, cfg.dropbox_app_key, cfg.dropbox_app_secret)
    return DropboxStore(prov)
def make_fetch_fn(): return fetch

def load_triggers(cfg) -> set[str]:
    """Topic vocabulary: the `triggers_vocab` list from the config, or the file in `triggers_vocab_path`."""
    words = cfg.triggers_vocab or (SKILL / cfg.triggers_vocab_path).read_text(encoding="utf-8").replace(",", "\n").split("\n")
    return {w.strip().lower() for w in words if w.strip()}

def load_prompt(cfg) -> str:
    path = cfg.distill_prompt_path or f"prompts/distill.{i18n.language()}.md"
    return (SKILL / path).read_text(encoding="utf-8")

class App:
    def __init__(self, cfg, env):
        self.cfg, self.env = cfg, env
        self.work = Path(cfg.work_dir); self.work.mkdir(parents=True, exist_ok=True)
        self.journal = Journal(self.work / "journal.db")
        self.boot = journal_now()          # trava de lotes inválidos só conta o que aconteceu depois do boot
        self.raindrop = make_raindrop(cfg); self.store = make_store(cfg, env); self.records = Records(self.store, cfg)
        secrets = {"groq": cfg.groq_api_key, "apify": cfg.apify_token, "jina": cfg.jina_api_key, "firecrawl": cfg.firecrawl_api_key}
        self.cap = CapDeps(cfg=cfg, raindrop=self.raindrop, store=self.store, records=self.records, journal=self.journal, fetch_fn=make_fetch_fn(), secrets=secrets)
        vocab = load_triggers(cfg)
        self.bat = BatchDeps(cfg=cfg, store=self.store, records=self.records, raindrop=self.raindrop, journal=self.journal,
                             snapshot=Snapshot(self.store, cfg), undo_repo=UndoRepo(self.work / "wiki-git"), token=cfg.claude_oauth_token,
                             prompt_template=load_prompt(cfg), schema_path=SKILL / "schema/distill.json", triggers_vocab=vocab)
        self.last_poll = None; self.heartbeat = None; self.auth_ok = None; self.first_pending = None; self.force = False
        self.proxy_url = env.get("YTDLP_PROXY") or os.environ.get("YTDLP_PROXY"); self.proxy_state = None   # (quando, (ok, info))
        self.public_dir = Path(env.get("HEALTH_PUBLIC_DIR", "/public/sync-raindrop"))

    def now(self): return datetime.now(timezone.utc).astimezone(ZoneInfo(self.cfg.tz))

    def handle_requests(self):
        """Pedidos do CLI (retry/recapture/undo/now). Cada um isolado: um pedido ruim não derruba o ciclo
        nem apaga os outros (pop_requests já esvaziou a fila)."""
        for req in self.journal.pop_requests():
            try:
                if req["cmd"] == "now": self.force = True
                elif req["cmd"] == "retry": self.retry(int(req["arg"]))
                elif req["cmd"] == "recapture": self.recapture(int(req["arg"]))
                elif req["cmd"] == "undo": undo_run(req["arg"], self.store, self.journal, self.cfg, records=self.records)
                else: print(f"unknown request ignored: {req['cmd']}", file=sys.stderr, flush=True)
            except Exception as e:
                print(f"request {req['cmd']} {req.get('arg')!r} failed: {type(e).__name__}: {e}", file=sys.stderr, flush=True)
                self.journal.upsert_item(0, last_error=f"request {req['cmd']} {req.get('arg')!r}: {type(e).__name__}: {e}")

    def cycle(self, max_capture: int = 20) -> dict:
        cfg = self.cfg; out = {"captured": 0, "batches": 0}
        self.handle_requests()              # no início: retry/recapture/now valem já nesta volta, não na seguinte
        recs = self.records.refresh()
        items = self.raindrop.list_all()
        self.last_poll = self.now()
        q, full = pending(items, recs, cfg.queue_max)
        todo = [it for it in q if needs_capture(it, recs.get(it["id"], set()))][-max_capture:][::-1]   # mais antigos primeiro dentro do lote
        for it in todo:
            if STOP["flag"]: break
            try:
                st = capture_one(it, self.cap, self.work / "capture"); out["captured"] += st == "captured"
            except Exception as e:
                self.journal.upsert_item(it["id"], last_error=f"capture: {e}")
            shutil.rmtree(self.work / "capture" / f"r{it['id']}", ignore_errors=True)
            self.beat(recs)                 # até 20 capturas de até fetch_timeout_s: sem batimento o health ficava velho
        recs = self.records.refresh()
        ready = [iid for iid, k in recs.items() if needs_distill(k)]
        if ready and self.first_pending is None: self.first_pending = self.now()
        if not ready: self.first_pending = None
        if self.force:
            # `now`: dispensa o mínimo de itens e a espera do lote (teto diário e trava continuam valendo)
            self.force = False
            if ready: self.first_pending = self.now() - timedelta(minutes=cfg.batch_max_wait_min)
        while ready and not STOP["flag"] and should_run(ready, self.first_pending, self.now(), cfg, self.journal.runs_today("distill", cfg.tz),
                                                            self.journal.consecutive_invalid("distill", breaker_since(self.boot, self.now()))):
            batch = sorted(ready)[: cfg.batch_max_items]
            try:
                res = run_batch(batch, self.bat, self.work / "distill"); out["batches"] += 1
                shutil.rmtree(self.work / "distill" / res["run_id"], ignore_errors=True)
                if res.get("status") == "split":
                    for iid in batch:
                        try:
                            sres = run_batch([iid], self.bat, self.work / "distill")
                            shutil.rmtree(self.work / "distill" / sres["run_id"], ignore_errors=True)
                        except Exception as e:
                            self.journal.upsert_item(iid, last_error=f"batch: {e}")
                        self.beat(recs)     # split roda até 5 sub-lotes seguidos: cada um dá batimento
            except Exception as e:
                print(f"error in batch {batch}: {type(e).__name__}: {e}\n{traceback.format_exc()[-1500:]}", file=sys.stderr, flush=True)
                for iid in batch: self.journal.upsert_item(iid, last_error=f"batch: {type(e).__name__}: {e}")
                break
            recs = self.records.refresh(); ready = [iid for iid, k in recs.items() if needs_distill(k)]
            self.first_pending = self.now() if ready else None
            self.beat(recs)                                    # backfill longo não pode deixar o health velho
            if res.get("status") in ("distill_invalid", "distill_conflict"): break
        self.health(recs)
        return out

    def beat(self, recs):
        """Batimento do loop + republica o health. Chamado depois de CADA lote (inclusive sub-lote de split),
        senão o status fica horas velho num backfill e o monitor externo alarma com o serviço saudável."""
        self.heartbeat = self.now()
        try:
            self.health(recs)
        except Exception as e:
            self.journal.upsert_item(0, last_error=f"health: {e}")   # health nunca derruba o lote seguinte

    def health(self, recs):
        cfg = self.cfg
        if self.auth_ok is None or (self.now() - self.auth_ok).total_seconds() > 86400 / 2:
            ok, _ = claude_auth_probe(cfg, cfg.claude_oauth_token)
            if ok: self.auth_ok = self.now()
        if self.proxy_url and (self.proxy_state is None or (self.now() - self.proxy_state[0]).total_seconds() > 600):
            self.proxy_state = (self.now(), proxy_probe(self.proxy_url))       # 1 sonda a cada 10 min, não a cada ciclo
        free = shutil.disk_usage(self.work).free / shutil.disk_usage(self.work).total * 100
        h = run_checks(self.journal, recs, cfg, self.now(), self.last_poll, free, self.auth_ok, self.work,
                       heartbeat_ts=self.heartbeat, proxy=self.proxy_state[1] if self.proxy_state else None,
                       disk_warned=getattr(self, "disk_warned", False))
        self.disk_warned = not h.checks["disco"][0]
        write_health_files(h, self.public_dir, self.work); ping_uptimerobot(cfg.uptimerobot_url, h)
        md = status_md(self.journal, recs, cfg, h, self.journal.count_groq_seconds_today(cfg.tz))
        (self.work / "status.md").write_text(md, encoding="utf-8")
        p = cfg.vault_path(f"{cfg.state_dir}/status.md")
        ssig, last = status_signature(md), getattr(self, "_status_up", None)    # (assinatura, monotonic)
        if last is None or last[0] != ssig or time.monotonic() - last[1] >= STATUS_UPLOAD_MAX_AGE:
            try:
                ok, rev, _ = self.store.exists(p)
                self.store.update(p, md.encode(), rev) if ok else self.store.add(p, md.encode())
                self._status_up = (ssig, time.monotonic())
            except Exception as e:
                self.journal.upsert_item(0, last_error=f"status.md: {e}")
        # catalog-index.jsonl: 1 linha por item com registro "distill" — alimenta o hook do Mac (Tarefa 24)
        # Só reconstrói quando o conjunto de registros muda (2 downloads por item destilado — review Opus M5)
        sig = hash(tuple(sorted((i, tuple(sorted(k))) for i, k in recs.items())))
        if sig == getattr(self, "_catalog_sig", None) and (self.work / "catalog-index.jsonl").exists():
            return
        try:
            lines = []
            for iid, kinds in sorted(recs.items()):
                d = self.records.latest_distill(iid)
                # skip grava "catalog": null → sem linha no índice (o hook do Mac quebrava em triggers null)
                if not d or not isinstance(d.get("catalog"), dict): continue
                meta = self.records.read(iid, "meta") or {}
                cat = d.get("catalog") or {}
                lines.append(json.dumps({"id": iid, "type": cat.get("type"), "title": meta.get("title"),
                                         "triggers": cat.get("triggers"), "date": d.get("date")}, ensure_ascii=False))
            idx = "\n".join(lines) + ("\n" if lines else "")
            (self.work / "catalog-index.jsonl").write_text(idx, encoding="utf-8")
            ip = cfg.vault_path(f"{cfg.state_dir}/catalog-index.jsonl")
            ok, rev, _ = self.store.exists(ip)
            self.store.update(ip, idx.encode(), rev) if ok else self.store.add(ip, idx.encode())
            self._catalog_sig = sig
        except Exception as e:
            self.journal.upsert_item(0, last_error=f"catalog-index.jsonl: {e}")

    def recapture(self, iid: int):
        """Refaz a CAPTURA do item (raw novo) e depois a destilação. Para raw que nasceu vazio
        porque a origem bloqueou na hora — re-destilar o mesmo arquivo não muda nada."""
        self.records.refresh(); kind = self.records.request_recapture(iid)
        self.journal.upsert_item(iid, retries=0, last_error=None, state="captured")
        print(f"recapture r{iid}: {kind or 'was already reopened'}", flush=True)

    def retry(self, iid: int):
        # item já destilado (ex.: depois de um undo): registros são imutáveis → abre geração nova (redoN) para re-destilar
        self.records.refresh(); redo = self.records.request_redo(iid)
        self.journal.upsert_item(iid, retries=0, last_error=None, state="captured")
        if redo: print(f"retry r{iid}: {redo} written (re-distill)", flush=True)

    def run(self):
        if not self.journal.acquire_lock(): print("another instance is running"); return 2
        signal.signal(signal.SIGTERM, lambda *a: STOP.__setitem__("flag", True))
        while not STOP["flag"]:
            t0 = time.time()
            try: self.cycle()
            except Exception as e: self.journal.upsert_item(0, last_error=f"cycle: {e}"); print("error in cycle:", e, file=sys.stderr)
            time.sleep(max(1, self.cfg.poll_seconds - (time.time() - t0)))
        return 0

    def _may_distill(self, ready) -> bool:
        """Mesmas travas do loop: teto diário de lotes e trava de lotes inválidos seguidos.
        A espera do lote não vale aqui (o backfill chama em blocos de 5)."""
        now = self.now()
        return should_run(ready, now - timedelta(minutes=self.cfg.batch_max_wait_min), now, self.cfg,
                          self.journal.runs_today("distill", self.cfg.tz),
                          self.journal.consecutive_invalid("distill", breaker_since(self.boot, now)))

    def backfill(self, since: str | None, dry: bool, cont: bool):
        items = self.raindrop.list_all(since_iso=since, max_pages=None)     # sem teto de 2000 itens
        recs = self.records.refresh(); q, _ = pending(items, recs, 10**6)
        by_plat = {}
        for it in q: by_plat[it.get("domain", "")] = by_plat.get(it.get("domain", ""), 0) + 1
        print(f"pending: {len(q)}; by domain: {json.dumps(by_plat, ensure_ascii=False)}")
        if dry: return 0
        # grava no vault como o loop: precisa do MESMO lock do run(), senão os dois escrevem ao mesmo tempo
        if not self.journal.acquire_lock():
            print("backfill: another instance holds the lock (the service loop?). Stop the service before running backfill.")
            return 2
        try:
            done = 0
            for it in q:                                            # mais recentes primeiro
                if STOP["flag"]: break
                self.records.write(it["id"], "backfill", {})
                try:
                    capture_one(it, self.cap, self.work / "capture")
                except Exception as e:                              # um item ruim não derruba o backfill inteiro
                    print(f"backfill: capture of r{it['id']} failed: {type(e).__name__}: {e}", file=sys.stderr, flush=True)
                    self.journal.upsert_item(it["id"], last_error=f"capture: {e}")
                shutil.rmtree(self.work / "capture" / f"r{it['id']}", ignore_errors=True)
                done += 1
                if done % 5 == 0:
                    recs = self.records.refresh(); ready = [i for i, k in recs.items() if needs_distill(k)][: self.cfg.batch_max_items]
                    if ready and not self._may_distill(ready):
                        print("backfill: daily batch cap or invalid-batch breaker reached; stopped. Run again tomorrow or after fixing the cause.")
                        return 0
                    if ready:
                        try:
                            res = run_batch(ready, self.bat, self.work / "distill")
                            shutil.rmtree(self.work / "distill" / res["run_id"], ignore_errors=True)
                        except Exception as e:
                            print(f"backfill: batch {ready} failed: {type(e).__name__}: {e}", file=sys.stderr, flush=True)
                            for iid in ready: self.journal.upsert_item(iid, last_error=f"batch: {type(e).__name__}: {e}")
                if done == 20 and not cont:
                    print("checkpoint: 20 items. Read the wiki and run `backfill --all --continue` to go on."); return 0
            return 0
        finally:
            self.journal.release_lock()

def main(argv=None, env=None) -> int:
    env = dict(os.environ if env is None else env)
    ap = argparse.ArgumentParser(); ap.add_argument("cmd", choices=["run", "once", "now", "status", "retry", "recapture", "backfill", "undo"])
    ap.add_argument("arg", nargs="?"); ap.add_argument("--config", default=str(SKILL / "config.json"))
    ap.add_argument("--all", action="store_true"); ap.add_argument("--since"); ap.add_argument("--dry-run", action="store_true"); ap.add_argument("--continue", dest="cont", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd in ("retry", "recapture") and not (a.arg or "").isdigit():
        ap.error(f"{a.cmd} needs the numeric id of the Raindrop item (e.g. {a.cmd} 123456)")
    if a.cmd == "undo" and not a.arg:
        ap.error("undo needs the batch run_id (e.g. undo 20260911-031500-abc123)")
    cfg = load_config(Path(a.config), env)
    i18n.configure(cfg.language, cfg.owner_name)
    # segredos já estão no cfg: tira do ambiente do processo, senão todo filho (worker "spawn" do fetcher,
    # yt-dlp, ffmpeg) nasceria com o .env inteiro no ambiente. Quem precisa de chave recebe por argumento/env explícito.
    for k in (*SECRET_ENV, *OPTIONAL_ENV):
        os.environ.pop(k, None)
    app = App(cfg, env)
    if a.cmd == "run": return app.run()
    if a.cmd == "once": print(json.dumps(app.cycle(), ensure_ascii=False)); return 0
    if a.cmd == "now": app.journal.enqueue_request("now", None); print("request queued"); return 0
    if a.cmd == "status": print((app.work / "status.md").read_text() if (app.work / "status.md").exists() else "no status yet"); return 0
    if a.cmd == "retry": app.journal.enqueue_request("retry", a.arg); print("retry queued"); return 0
    if a.cmd == "recapture": app.journal.enqueue_request("recapture", a.arg); print("recapture queued"); return 0
    if a.cmd == "undo": print(json.dumps(undo_run(a.arg, app.store, app.journal, cfg, records=app.records), ensure_ascii=False)); return 0
    if a.cmd == "backfill": return app.backfill(None if a.all else a.since, a.dry_run, a.cont)
    return 1

if __name__ == "__main__":
    sys.exit(main())
