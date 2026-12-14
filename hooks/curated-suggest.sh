#!/bin/zsh
# Optional hook (not registered by the plugin; see README). UserPromptSubmit: matches catalog triggers against the
# prompt; SessionStart (--status): warns when the service is degraded. Reads a local mirror
# ~/.claude/curated-catalog.jsonl (copied from the vault when newer; 2 s timeout because of Dropbox online-only files).
# SR_VAULT = local path of the vault (required); SR_CATALOG_PAGE = catalog page shown in the hint.
set -u
VAULT="${SR_VAULT:-}"; [ -n "$VAULT" ] || exit 0
CATALOG_PAGE="${SR_CATALOG_PAGE:-wiki/tools-and-ideas.md}"
SRC="$VAULT/raw/curated/_state/catalog-index.jsonl"; MIR="$HOME/.claude/curated-catalog.jsonl"; LOG="$HOME/.claude/curated-suggest.log"
SEEN="/tmp/curated-seen-${CLAUDE_SESSION_ID:-$PPID}"
# macOS has no `timeout` (only Homebrew coreutils, sometimes as gtimeout): without it, run with no limit
if command -v timeout >/dev/null 2>&1; then t2() { timeout 2 "$@"; }
elif command -v gtimeout >/dev/null 2>&1; then t2() { gtimeout 2 "$@"; }
else t2() { "$@"; }; fi
refresh() { [ -f "$SRC" ] && { [ ! -f "$MIR" ] || [ "$SRC" -nt "$MIR" ]; } && t2 cp "$SRC" "$MIR" 2>/dev/null; }
if [ "${1:-}" = "--status" ]; then
  refresh; ST="$VAULT/raw/curated/_state/status.md"
  [ -f "$ST" ] && t2 grep -qE 'DEGRADED|DEGRADADO' "$ST" 2>/dev/null && echo "sync-curated-content: status DEGRADED, see raw/curated/_state/status.md"
  exit 0
fi
INPUT=$(cat); PROMPT=$(printf '%s' "$INPUT" | python3 -c 'import sys,json; print(json.load(sys.stdin).get("prompt",""))' 2>/dev/null)
[ ${#PROMPT} -lt 20 ] && exit 0
refresh; [ -f "$MIR" ] || exit 0
python3 - "$MIR" "$SEEN" "$LOG" "$CATALOG_PAGE" <<'EOF' "$PROMPT"
import json, re, sys, unicodedata, time
mir, seen_path, log, page, prompt = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5]
def norm(s): return re.sub(r"[^a-z0-9 -]", " ", unicodedata.normalize("NFKD", s.lower()).encode("ascii", "ignore").decode())
p = " " + " ".join(norm(prompt).split()) + " "
try: seen = set(open(seen_path).read().split())
except FileNotFoundError: seen = set()
best = None
for line in open(mir, encoding="utf-8"):
    try: e = json.loads(line)
    except Exception: continue
    if str(e.get("id")) in seen: continue
    trig = e.get("triggers") if isinstance(e, dict) else None
    if not isinstance(trig, list): continue          # item sem catálogo (skip) tem triggers null: pula a linha, não o hook
    hits = [t for t in trig if isinstance(t, str) and f" {norm(t).strip()} " in p]
    if len(hits) >= 2 and (best is None or len(hits) > best[0]): best = (len(hits), e)
if best:
    e = best[1]; title = re.sub(r"[^A-Za-z0-9 ,.:/_-]", "", str(e.get("title", "")))[:60]
    print(f"Catalog: r{e['id']} · {e.get('type','')} · {title} · {page}#r{e['id']}")
    open(seen_path, "a").write(f"{e['id']}\n"); open(log, "a").write(f"{time.strftime('%F %T')} r{e['id']} hits={best[0]}\n")
EOF
exit 0
