"""Personal setup lives in config: English defaults, Portuguese on request, owner/hubs/tags/vocabulary from config."""
import json
from pathlib import Path

from lib import i18n
from lib.applier import render_catalog, insert_after_anchor
from lib.config import Config, DEFAULT_TAGS, load_config, service_tags
from lib.distill import render_prompt

ROOT = Path(__file__).resolve().parents[1]
ENV = {"RAINDROP_TOKEN": "t", "DROPBOX_REFRESH_TOKEN": "r", "DROPBOX_APP_KEY": "k", "DROPBOX_APP_SECRET": "s",
       "GROQ_API_KEY": "g", "CLAUDE_CODE_OAUTH_TOKEN": "c"}


def test_public_defaults_are_neutral():
    cfg = Config()
    assert cfg.language == "en" and cfg.owner_name == "" and cfg.hub_pages == [] and cfg.tz == "UTC"
    assert cfg.catalog_page == "wiki/tools-and-ideas.md" and cfg.vault_root == "/vault"
    assert cfg.tags == DEFAULT_TAGS and cfg.tags["erro"] == "sr:error"
    shipped = json.loads((ROOT / "config.json").read_text())
    assert shipped["language"] == "en" and shipped["hub_pages"] == [] and shipped["owner_name"] == ""


def test_local_config_overlays_shipped_config(tmp_path):
    (tmp_path / "config.json").write_text(json.dumps({"language": "en", "tz": "UTC"}))
    (tmp_path / "config.local.json").write_text(json.dumps(
        {"language": "pt", "owner_name": "Ana", "hub_pages": ["wiki/home.md"], "tags": {"erro": "sr:erro"},
         "triggers_vocab": ["solar", "video"]}))
    cfg = load_config(tmp_path / "config.json", ENV)
    assert cfg.language == "pt" and cfg.owner_name == "Ana" and cfg.hub_pages == ["wiki/home.md"]
    assert cfg.tags["erro"] == "sr:erro" and cfg.tags["raw"] == "sr:raw"      # partial map keeps the other defaults
    assert cfg.triggers_vocab == ["solar", "video"]


def test_local_config_path_from_env(tmp_path):
    other = tmp_path / "mine.json"; other.write_text(json.dumps({"owner_name": "Bo"}))
    cfg = load_config(tmp_path / "missing.json", {**ENV, "SCC_CONFIG_LOCAL": str(other)})
    assert cfg.owner_name == "Bo"


def test_service_tags_map_states_to_configured_tags():
    assert service_tags(Config(), ["sr:erro", "sr:parcial", "sr:raw"]) == ["sr:error", "sr:partial", "sr:raw"]
    cfg = Config(tags={**DEFAULT_TAGS, "erro": "curated/failed"})
    assert service_tags(cfg, ["sr:erro", "other"]) == ["curated/failed", "other"]


def test_english_vault_text():
    i18n.configure("en", "")
    cat = render_catalog([]).decode()
    assert cat.startswith("# Tools and ideas") and "| Date | Name |" in cat
    assert insert_after_anchor("# P\n\nbody\n\n## Sources\n- a\n", "", "- new") == "# P\n\nbody\n\n- new\n\n## Sources\n- a\n"
    assert i18n.t("note_heading") == "## Note from the user"
    i18n.configure("en", "Sam")
    assert i18n.t("note_heading") == "## Note from Sam"


def test_english_prompt_without_hubs_has_no_hub_rule():
    i18n.configure("en", "")
    tpl = (ROOT / "prompts/distill.en.md").read_text()
    out = render_prompt(tpl, [], ["wiki/a.md"], ["solar"], ["tool"])
    assert "saved by the user" in out and "Hub pages" not in out and "{{" not in out


def test_portuguese_prompt_with_owner_and_hubs():
    i18n.configure("pt", "Ana")
    tpl = (ROOT / "prompts/distill.pt.md").read_text()
    out = render_prompt(tpl, [], ["wiki/a.md"], ["solar"], ["ferramenta"], ["wiki/casa.md", "wiki/firma.md"])
    assert "salvas pelo Ana (Raindrop)" in out and "a nota do Ana pedir" in out
    assert "Nome kebab-case. Hubs de negócio (`casa.md`, `firma.md`) NUNCA recebem claims" in out
    assert "{{" not in out


def test_no_personal_values_in_shipped_code():
    banned = ["2olhares", "luxvolt", "Lucas", "/Projects/vault", "ferramentas-e-ideias", "America/Sao_Paulo"]
    files = [*ROOT.glob("lib/*.py"), *ROOT.glob("bin/*"), *ROOT.glob("prompts/*.md"), ROOT / "config.json",
             ROOT / "docker-compose.yml", ROOT / "deploy.sh", ROOT / "skills/sync-curated-content/SKILL.md",
             *ROOT.glob("host/*"), *ROOT.glob("hooks/*"), *ROOT.glob("config/*")]
    def text(f):   # the author credit in the skill's metadata is fine
        return "\n".join(l for l in f.read_text(encoding="utf-8", errors="ignore").splitlines() if not l.strip().startswith("author:"))
    hits = [(f.name, b) for f in files if f.is_file() for b in banned if b in text(f)]
    assert hits == []
