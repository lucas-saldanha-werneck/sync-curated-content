# sync-curated-content

[![CI](https://github.com/lucas-saldanha-werneck/sync-curated-content/actions/workflows/test.yml/badge.svg)](https://github.com/lucas-saldanha-werneck/sync-curated-content/actions/workflows/test.yml)
[![License](https://img.shields.io/github/license/lucas-saldanha-werneck/sync-curated-content)](LICENSE)
[![Version](https://img.shields.io/badge/version-1.0.0-blue)](CHANGELOG.md)
[![plugin score](https://img.shields.io/badge/plugin%20score-100%20A-brightgreen)](https://github.com/NVIDIA/SkillEvaluator)
[![skill score](https://img.shields.io/badge/skill%20score-100%20A-brightgreen)](https://github.com/NVIDIA/SkillEvaluator)

You save links in Raindrop as you always do. A small service on your own server reads each new item, fetches the
article, video or post, has Claude pull out the few facts worth keeping, and files them into the right pages of
your Markdown wiki (an Obsidian-style vault in Dropbox), with a link back to the source. A Claude Code skill lets
you ask how it is going, retry an item or undo a batch from the chat.

[![sync-curated-content demo: tap to open the video](https://lucas-saldanha-werneck.github.io/sync-curated-content/demo-poster.gif)](https://lucas-saldanha-werneck.github.io/sync-curated-content/demo.mp4)

## What you get

- **Saved links become notes.** 3 to 7 concrete claims per source, each placed under an existing heading of the
  page on that subject, or a new page when nothing fits. A gap is better than noise: promos and teasers are skipped.
- **Videos too.** YouTube, TikTok, Instagram and X videos are transcribed (yt-dlp + Groq Whisper) and a few frames
  are read, so claims can come from what is on screen.
- **Nothing is lost or silently changed.** The raw capture of every source is kept in `raw/curated/`. Writes to
  the wiki are checked against the page's current version, so your own edits are never overwritten, and every
  batch can be undone.
- **A catalog of tools and ideas.** One page lists every source with what it is for, when to use it and trigger
  words. The optional hook suggests a catalog item when your prompt matches its triggers.
- **Ask from the chat.** "How is the curated sync?", "retry 123", "undo the last batch", "backfill since March".
- **You see it in Raindrop too.** Each item gets a state tag (`sr:wiki`, `sr:partial`, `sr:skip`, `sr:error`, ...).
  Tag an item `nowiki` and it is left out.

## How it works

```
Raindrop ──► capture (article / video / post) ──► raw/curated/…md ──► Claude distills a batch ──► wiki pages
   ▲                                                                                              │
   └──────────────────── state tag on the item (sr:wiki, sr:error, …) ◄───────────────────────────┘
```

The service runs in one Docker container on a Linux server, in a loop. Fetching runs as a separate user that gets
only the one key it needs; Claude runs as a third user that only sees a copy of the pages it may change; the container can not reach
private networks. A `health.json` file is published so an outside monitor can tell you when it stops.
Use one keyword monitor per state: alert when `"running": true` is missing (the service stopped), and alert when
`"warning": true` is present (it works, but the disk, the proxy or the queue needs a look).

## Requirements

- A Linux server with Docker and SSH access without a password (`ssh my-server` works).
- A vault folder in Dropbox, reached through an `rclone` remote named `dropbox` on the server.
- Tokens: Raindrop (test token), Groq (transcription), and a Claude Code OAuth token from `claude setup-token`.
  Optional: Apify, Jina, Firecrawl (more fetch fallbacks), UptimeRobot.
- Claude Code on your computer, for the skill.

## Install

1. The skill, in Claude Code:

   ```
   /plugin marketplace add lucas-saldanha-werneck/lucas-tools
   /plugin install sync-curated-content@lucas-tools
   ```

2. The service, from a clone of this repo:

   ```
   mkdir -p ~/.config/sync-curated-content
   cp remote.env.example ~/.config/sync-curated-content/remote.env    # set SCC_HOST and the rest
   # on the server: put your secrets in $SCC_HOME/.env (see .env.example), chmod 600
   ./deploy.sh
   ```

   `deploy.sh` copies the code to the server, writes the container settings, installs a cron check for a stale
   `health.json`, and builds and starts the container.

3. Ask Claude: "sync curated status".

## Your settings

`config.json` holds neutral defaults. Put your own values in `~/.config/sync-curated-content/config.local.json`;
`deploy.sh` sends it to the server, where it is read on top of `config.json`.

| Key | Default | What it changes |
|---|---|---|
| `language` | `en` | Language of what the service writes in your vault and of the distill prompt (`en` or `pt`) |
| `owner_name` | empty ("the user") | The name in "Note from …" in raw files and in the prompt |
| `vault_root` | `/vault` | Vault folder in Dropbox |
| `catalog_page` | `wiki/tools-and-ideas.md` | Page the catalog is written to |
| `hub_pages` | none | Pages that never receive claims (index pages you keep by hand) |
| `tags` | `sr:raw`, `sr:retry`, `sr:wiki`, `sr:partial`, `sr:skip`, `sr:error` | Raindrop tag for each state |
| `types_vocab` | `skill`, `plugin`, `tool`, `method`, `idea`, `content` | Catalog types |
| `triggers_vocab` | the list in `config/triggers.txt` | Words the catalog triggers may use |
| `tz` | `UTC` | Time zone for dates and the daily batch cap |
| `max_batches_per_day`, `batch_max_items`, ... | see `config.json` | Limits |

Server-side settings (`remote.env`): `SCC_HOST`, `SCC_HOME`, `SCC_CONTAINER`, `SCC_PUBLIC_DIR`, `SCC_TZ`,
`SCC_YTDLP_PROXY` (optional HTTP proxy for yt-dlp). Logs and error messages are in English.

## Commands

The skill runs these through `scripts/scc-remote.sh`; you can run them yourself too.

| Command | What it does |
|---|---|
| `status` | Last round, items per state, batches today, recent errors |
| `now` | Distill what is already captured on the next loop turn |
| `retry <id>` / `recapture <id>` | Distill again / fetch again and distill one Raindrop item |
| `undo <run_id>` | Take a batch back out of the wiki (files you edited since are left alone) |
| `backfill --all\|--since YYYY-MM-DD [--dry-run] [--continue]` | Process older items, stopping every 20 for review |
| `ps`, `logs [N]` | Container state and log lines |

## Optional hook

`hooks/curated-suggest.sh` is not turned on by the plugin. To get catalog suggestions while you work, add it as a
`UserPromptSubmit` hook (and as a `SessionStart` hook with `--status`) with `SR_VAULT` set to your local vault
folder and `SR_CATALOG_PAGE` to your catalog page.

## Limitations

- Raindrop is the only source, and Dropbox (through rclone) the only vault storage.
- The service needs a Linux server with Docker; the skill only talks to it over SSH.
- Distillation uses your Claude subscription (or monthly API credit), up to `max_batches_per_day` batches.
- Video transcription uses Groq's free quota (`groq_daily_seconds`); YouTube may block a data-center IP, which is
  what `SCC_YTDLP_PROXY` and the Apify fallback are for.

## Troubleshooting

| Symptom | What to do |
|---|---|
| The skill says it is not set up | Create `~/.config/sync-curated-content/remote.env` from `remote.env.example` |
| An item has the error tag | Read `raw/curated/_state/status.md`, then `retry <id>` (or `recapture <id>` if the raw came out empty) |
| `status` says "no status yet" | Wait one loop; if it stays, `logs 100` |
| `backfill` says another instance holds the lock | Run it without `--dry-run` through the helper: it stops and restarts the service |
| The monitor says the service stopped | `ps`, then `logs 100` |

## Development

Tests run in CI (`pytest`, the shell tests in `tests/*.sh`, a Docker build and `claude plugin validate`).
`DESIGN.md` and `PLAN.md` are the original design notes, in Portuguese.

## Credits

The idea of a wiki vault that Claude keeps up to date from your sources came from Austin Marchese's video
[How to Build A Self-Improving System with Claude](https://www.youtube.com/watch?v=2fc0NX9vIJ8). The Raindrop
service is my own addition.

## License

MIT. See [LICENSE](LICENSE).
