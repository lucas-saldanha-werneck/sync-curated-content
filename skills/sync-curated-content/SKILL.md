---
name: sync-curated-content
description: Controls the curated-content service on your server (Raindrop saves → wiki in your vault). Use when the user says "sync raindrop", "sync curated", "curated content", "raindrop status", "what went into the wiki", "retry raindrop", "undo batch", "backfill raindrop", or asks to check, force, reprocess or undo the curated-content sync.
metadata:
  author: Lucas Saldanha Werneck
  tags: [raindrop, curated-content, wiki, vault, docker]
---

# sync-curated-content

## Purpose

Run, from the chat, the service that turns items saved in Raindrop into knowledge in the vault: see its status, force a round, reprocess an item, undo a batch and sweep the history. Write to the user in their language.

## When to use

When the user says "sync raindrop", "sync curated", "curated content", "raindrop status", "what went into the wiki", "retry raindrop", "undo batch", "backfill raindrop" (or the same in their language), or asks to check, force, reprocess or undo the curated-content sync.

## Prerequisites

- The service runs as a Docker container on a server you reach by SSH without a password (set up with `deploy.sh`, see the README).
- `~/.config/sync-curated-content/remote.env` with `SCC_HOST`, `SCC_HOME` and `SCC_CONTAINER` (copy of `remote.env.example`). Check it with `bash "${CLAUDE_PLUGIN_ROOT}/scripts/scc-remote.sh" config`. Missing file: exit code 3; tell the user to create it from `${CLAUDE_PLUGIN_ROOT}/remote.env.example` and stop.

## Commands (always through the helper)

```
bash "${CLAUDE_PLUGIN_ROOT}/scripts/scc-remote.sh" <command> [args]
```

The helper reads the settings, refuses odd arguments and runs the service CLI inside the container with the same user switch as `entrypoint.sh`. Do not hand-write the `ssh ... docker exec` line: its quoting is easy to break (without the outer double quotes, only `set` runs in the container and prints its environment).

- `status`: prints the latest `status.md` (last round, pending items, errors, Groq quota).
- `now`: on the next loop turn (up to `poll_seconds`), distills what is already captured without waiting for the minimum number of items or the batch wait. The daily batch cap and the invalid-batch breaker still apply.
- `retry <id>`: queues a Raindrop item again by id (number required) and resets its error count. An item already distilled is distilled again, and its old claims in the wiki are replaced by the new ones (not added).
- `recapture <id>`: reopens the item and redoes the CAPTURE (new raw file), not only the distillation. Use it when the raw came out empty or wrong; `retry` only queues it.
- `undo <run_id>`: undoes a distillation batch: removes the claims, the catalog and log lines and the new pages the batch wrote (only in files nobody edited afterwards; the others are listed in `skipped`). Writes `r<id>.undoneN.json` in `raw/curated/_catalog/` so the item does not come back to the catalog in the next batch. The captured raw stays. To distill again, `retry <id>`.
- `backfill --all | --since YYYY-MM-DD --dry-run`: counts the pending items in Raindrop (all, or since the date); the service keeps running.
- `backfill --all | --since YYYY-MM-DD [--continue]`: processes them. It needs the service's lock, so the helper stops the service, runs the backfill in a throwaway container and starts the service again. Without `--continue` it stops every 20 items (checkpoint) so the user can review the wiki before going on.
- `ps` and `logs [N]`: container state and its last N log lines.

Any other command or flag is an error, with no silent fallback. `run` and `once` exist in the service CLI but belong to the service itself (the container loop and a synchronous debug round): do not call them day to day.

## Files

| File | Runs on | What it does |
|---|---|---|
| `scripts/scc-remote.sh` | your computer | the helper above |
| `bin/sync.py` | container | service CLI: `status`, `now`, `retry`, `recapture`, `undo`, `backfill`, `run`, `once` |
| `deploy.sh` | your computer | sends the code to `$SCC_HOME/app` on the server (rsync) and starts the container |
| `host/health-stale.sh` | server (cron) | writes `ok:false` to the published `health.json` when it stops being updated (over 20 min) |
| `host/teto.sh` | server | changes only `MAX_BATCHES_PER_DAY` in `.env` (`teto.sh <N>`) or puts back the old value (`restore`) |
| `hooks/curated-suggest.sh` | your computer | optional Claude Code hook: suggests catalog items that match the prompt |

## How to use

1. Run the requested command through the helper.
2. Read the output and summarize it for the user in plain words: what happened, how many items, whether there was an error.
3. For "what went into the wiki": instead of the CLI, read `wiki/log/YYYY-MM_curated.md` (current month) in the vault and summarize the new entries.
4. To look into one item (why it was not captured, why it is in error), read `raw/curated/_state/status.md` in the vault: it lists the last errors by id.
5. The tools-and-ideas catalog is the page in the config key `catalog_page` (default `wiki/tools-and-ideas.md`), kept by the service from the distilled items.

## Never

- **Never edit files in `raw/curated/`**: they are the service's output; editing them by hand breaks its version tracking. If something is wrong, use `retry` or `undo`.
- **Never run two instances of the service**: it already runs as a single container; do not start a second copy, local or remote.

## Error handling and validation

- Invalid arguments are refused before anything runs: `retry` and `recapture` need a numeric id, `undo` needs the batch `run_id`; an unknown command or flag is an error.
- Before a `backfill` without `--dry-run`, run it with `--dry-run` to see the count, and tell the user the service will stop while it runs.
- After any command, check the result with `status` (or `raw/curated/_state/status.md`) instead of assuming it worked.
- An item that fails more than `retry_max` times (3) gets the error tag in Raindrop (default `sr:error`, config key `tags`) and shows up in `status.md`.

## Limitations

- Nothing runs on your computer except SSH: the work happens in the container on the server.
- `now`, `retry` and `recapture` only queue the request; the service acts on the next loop turn (up to `poll_seconds`, 30 s).
- The daily batch cap (`max_batches_per_day`, 12) and the invalid-batch breaker still apply with `now`.
- `undo` does not delete the captured raw and leaves in `skipped` the files someone edited afterwards.
- Raindrop is the only source today.

## Troubleshooting

| Symptom | Likely cause | What to do |
|---|---|---|
| Helper exits with code 3 | no `remote.env` | create it from `remote.env.example` |
| A command prints the container environment and nothing else | the `ssh` line was written by hand and lost its quotes | use the helper |
| `setuid`/`app-fetch` fails | `gosu` was used, which clears the capabilities | use the helper (it uses `setpriv`, like `entrypoint.sh`) |
| `backfill` says another instance holds the lock (code 2) | the service loop holds it | run it through the helper without `--dry-run`: it stops and restarts the service |
| Item with the error tag | it failed `retry_max` times | read the error in `status.md`, then `retry <id>` (or `recapture <id>` if the raw came out empty) |
| `status` says "no status yet" | the service has not finished a round yet | wait one cycle and repeat; if nothing changes, `logs 100` |
| An outside monitor says the service stopped | `health.json` went over 20 min without an update | `ps`, then `logs 100` |
