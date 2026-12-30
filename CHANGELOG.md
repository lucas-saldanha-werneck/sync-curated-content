# Changelog

All notable changes to this project are documented here. Versions follow [Semantic Versioning](https://semver.org/).

## 1.1.1 (2026-12-30)
- The disk warning starts at 15% free (was 20%) and goes off only above 18%, so a disk that hovers around the limit no longer sends an e-mail each time it moves. The stop at 10% free did not change.

## 1.1.0 (2026-12-26)
- `health.json` tells a stopped service from a warning: new fields `running` and `warning` (`ok` did not change). A disk with 20% free or less, a dead proxy, a long queue or an old pending item is a warning. No heartbeat, expired auth, aborted batches, an open conflict or a disk with 10% free or less means stopped.
- The container healthcheck follows `running`: a warning does not make the container unhealthy.

## 1.0.1 (2026-12-15)
- Link filter compares the URL scheme without case: `HTTPS://` and `HTTP://` are now checked like `https://` (a bare uppercase URL no longer slips past the source-URL check). Other schemes stay rejected.

## 1.0.0 (2026-12-14)
- Installable as a Claude Code plugin (`sync-curated-content@lucas-tools`): `.claude-plugin/plugin.json`, the skill in `skills/sync-curated-content/`, in English.
- Everything that belonged to one person's setup is now a config key with a neutral default: `language` (`en` or `pt`), `owner_name`, `hub_pages`, `tags`, `triggers_vocab`, `distill_prompt_path`, `vault_root`, `catalog_page`, `tz`, `types_vocab`. Your values go in `config.local.json` (read on top of `config.json`; `SCC_CONFIG_LOCAL` points elsewhere).
- What the service writes in the vault (raw-file headings, catalog page, status page) follows `language`; the distill prompt is `prompts/distill.<language>.md`. Logs and error messages are in English.
- Default Raindrop state tags are `sr:partial` and `sr:error` (were `sr:parcial` and `sr:erro`; set `tags` to keep the old ones). Internal state names in the records are unchanged.
- `scripts/scc-remote.sh` runs the service commands over SSH from `~/.config/sync-curated-content/remote.env` (host, folder, container); the skill uses it instead of a hand-written `ssh` line.
- `deploy.sh` and `docker-compose.yml` take the server folder, container name, public folder, time zone and yt-dlp proxy from `remote.env` (no fixed host or paths). The stale-health cron is now `sync-curated-health-stale` with the health file passed in.
- `host/teto.sh` accepts `restore` (`restaura` still works).
- The optional hook `hooks/curated-suggest.sh` needs `SR_VAULT` and prints the catalog page from `SR_CATALOG_PAGE`.
- `config/triggers.txt` is a general English vocabulary.
- CI also runs `claude plugin validate` and the helper's tests.

## Before 1.0.0
The service ran as a personal skill with fixed settings; see the git history.
