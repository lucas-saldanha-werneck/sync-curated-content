#!/bin/bash
# Runs one service command on the server over SSH, with the right quoting and user switch.
# Settings: $SCC_DEPLOY_ENV or ~/.config/sync-curated-content/remote.env (SCC_HOST, SCC_HOME, SCC_CONTAINER).
# Usage: scc-remote.sh status | now | retry <id> | recapture <id> | undo <run_id>
#        scc-remote.sh backfill --all|--since YYYY-MM-DD --dry-run      (counts only, service keeps running)
#        scc-remote.sh backfill --all|--since YYYY-MM-DD [--continue]   (stops the service, runs, starts it again)
#        scc-remote.sh ps | logs [N] | config
set -euo pipefail
SETTINGS="${SCC_DEPLOY_ENV:-$HOME/.config/sync-curated-content/remote.env}"
[ -f "$SETTINGS" ] && { set -a; . "$SETTINGS"; set +a; }
HOST="${SCC_HOST:-}"; H="${SCC_HOME:-/opt/sync-curated-content}"; C="${SCC_CONTAINER:-sync-curated-content}"
if [ -z "$HOST" ]; then
  echo "not set up: create $SETTINGS from remote.env.example (SCC_HOST, SCC_HOME, SCC_CONTAINER)" >&2; exit 3
fi
cmd="${1:-}"; [ -n "$cmd" ] || { sed -n '4,8p' "$0" >&2; exit 2; }; shift
for a in "$@"; do
  case "$a" in *[!A-Za-z0-9._:-]*) echo "refused argument: $a" >&2; exit 2;; esac   # nothing to quote, nothing to inject
done
case "$cmd" in
  config) echo "host=$HOST home=$H container=$C"; exit 0;;
  ps)     exec ssh "$HOST" "cd '$H/app' && docker compose ps";;
  logs)   n="${1:-50}"; case "$n" in *[!0-9]*) echo "logs takes a number" >&2; exit 2;; esac
          exec ssh "$HOST" "docker logs --tail $n '$C'";;
  status|now) [ $# -eq 0 ] || { echo "$cmd takes no argument" >&2; exit 2; };;
  retry|recapture) case "${1:-}" in ''|*[!0-9]*) echo "$cmd needs the numeric Raindrop id" >&2; exit 2;; esac;;
  undo) [ -n "${1:-}" ] || { echo "undo needs the batch run_id" >&2; exit 2; };;
  backfill)
    case " $* " in
      *" --dry-run "*) ;;
      *) # the service holds the lock: stop it, run once in a throwaway container, start it again
         exec ssh "$HOST" "cd '$H/app' && docker compose stop && docker compose run --rm sync-raindrop backfill $*; docker compose start";;
    esac;;
  *) echo "unknown command: $cmd" >&2; exit 2;;
esac
# same user switch as entrypoint.sh (not gosu: it clears the capabilities the drop to app-fetch/app-claude needs)
exec ssh "$HOST" "docker exec '$C' sh -c 'set -a; . /secrets/.env; set +a; exec setpriv --reuid app --regid app --init-groups --inh-caps +setuid,+setgid --ambient-caps +setuid,+setgid python3 /app/bin/sync.py $cmd $*'"
