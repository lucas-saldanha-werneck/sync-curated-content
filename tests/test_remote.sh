#!/bin/bash
# scripts/scc-remote.sh: settings, argument checks and the exact ssh command (ssh replaced by a stub that prints).
set -u
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TMP=$(mktemp -d); trap 'rm -rf "$TMP"' EXIT
mkdir -p "$TMP/bin"; printf '#!/bin/sh\nprintf "%%s|" "$@"; echo\n' > "$TMP/bin/ssh"; chmod +x "$TMP/bin/ssh"
R() { PATH="$TMP/bin:$PATH" SCC_DEPLOY_ENV="$TMP/remote.env" bash "$DIR/scripts/scc-remote.sh" "$@" 2>&1; }
pass=0; fail=0
check() { if [ "$2" = "1" ]; then echo "PASS: $1"; pass=$((pass+1)); else echo "FAIL: $1"; fail=$((fail+1)); fi; }

R status >/dev/null; [ $? = 3 ] && OK=1 || OK=0; check "no settings -> exit 3" "$OK"
printf 'SCC_HOST=srv\nSCC_HOME=/opt/x\nSCC_CONTAINER=cx\n' > "$TMP/remote.env"
OUT=$(R status); case "$OUT" in "srv|docker exec 'cx' sh -c '"*"python3 /app/bin/sync.py status '|") OK=1;; *) OK=0;; esac
check "status -> docker exec in the configured container ($OUT)" "$OK"
R retry abc >/dev/null; [ $? = 2 ] && OK=1 || OK=0; check "retry needs a number" "$OK"
R undo 'x;rm' >/dev/null; [ $? = 2 ] && OK=1 || OK=0; check "odd characters refused" "$OK"
R bogus >/dev/null; [ $? = 2 ] && OK=1 || OK=0; check "unknown command refused" "$OK"
OUT=$(R backfill --all --dry-run); case "$OUT" in *"docker exec 'cx'"*"backfill --all --dry-run"*) OK=1;; *) OK=0;; esac
check "dry-run backfill runs inside the live container" "$OK"
OUT=$(R backfill --all); case "$OUT" in *"cd '/opt/x/app' && docker compose stop && docker compose run --rm sync-raindrop backfill --all; docker compose start"*) OK=1;; *) OK=0;; esac
check "real backfill stops, runs and starts the service" "$OK"
echo "----"; echo "$pass PASS, $fail FAIL"; [ "$fail" -eq 0 ]
