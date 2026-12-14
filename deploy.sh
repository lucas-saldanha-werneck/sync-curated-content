#!/bin/zsh
# Deploys the service to your server over SSH and (re)starts the container.
# Settings: the file in $SCC_DEPLOY_ENV, or ~/.config/sync-curated-content/remote.env (see remote.env.example):
#   SCC_HOST (ssh alias), SCC_HOME (folder on the server, holds .env with the secrets), SCC_CONTAINER,
#   SCC_PUBLIC_DIR (where health.json is published), SCC_TZ, SCC_YTDLP_PROXY (optional).
# Optional: config.local.json next to that file is copied as app/config.local.json (your values over config.json).
# Usage: ./deploy.sh [ssh-host]   (the argument wins over SCC_HOST)
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
SETTINGS="${SCC_DEPLOY_ENV:-$HOME/.config/sync-curated-content/remote.env}"
[ -f "$SETTINGS" ] && { set -a; . "$SETTINGS"; set +a; }
HOST="${1:-${SCC_HOST:-}}"
[ -n "$HOST" ] || { echo "no host: set SCC_HOST in $SETTINGS or pass it as the first argument"; exit 1; }
H="${SCC_HOME:-/opt/sync-curated-content}"
C="${SCC_CONTAINER:-sync-curated-content}"
PUB="${SCC_PUBLIC_DIR:-$H/public}"
LOCAL_CFG="$(dirname "$SETTINGS")/config.local.json"

# list in deploy.exclude (tested in tests/test_deploy_exclude.py). --delete-excluded removes from the server what
# went there before: nothing excluded here is needed in $H/app.
rsync -az --delete --delete-excluded --exclude-from="$HERE/deploy.exclude" "$HERE/" "$HOST:$H/app/"
[ -f "$LOCAL_CFG" ] && scp -q "$LOCAL_CFG" "$HOST:$H/app/config.local.json"

# values for docker-compose.yml, read by `docker compose` from app/.env (written on every deploy)
q() { printf '%q' "$1"; }
ssh "$HOST" "H=$(q "$H") C=$(q "$C") PUB=$(q "$PUB") TZV=$(q "${SCC_TZ:-UTC}") PROXY=$(q "${SCC_YTDLP_PROXY:-}") bash -s" <<'REMOTE'
set -e
test -f "$H/.env" || { echo "missing $H/.env (secrets, see .env.example)"; exit 1; }
printf 'SCC_HOME=%s\nSCC_CONTAINER=%s\nSCC_PUBLIC_DIR=%s\nSCC_TZ=%s\nSCC_YTDLP_PROXY=%s\n' "$H" "$C" "$PUB" "$TZV" "$PROXY" > "$H/app/.env"
# rclone rewrites the conf through a temp file in the SAME folder: mount the folder (rw), not just the file
mkdir -p "$H/rclone"
test -f "$H/rclone/rclone.conf" || { test -f "$H/rclone.conf" && mv "$H/rclone.conf" "$H/rclone/rclone.conf"; }
# only the [dropbox] remote (the service uses no other remote of root); if the file exists, only drops the others
python3 "$H/app/host/rclone_only_remote.py" /root/.config/rclone/rclone.conf "$H/rclone/rclone.conf" dropbox
chmod 600 "$H/.env"
chmod 700 "$H/rclone"
chmod 600 "$H/rclone/rclone.conf"
chown -R 10001:10001 "$H/rclone"
mkdir -p /var/lib/sync-raindrop "$PUB"
chown -R 10001:10001 /var/lib/sync-raindrop "$PUB"
install -m 755 "$H/app/host/health-stale.sh" /usr/local/bin/sync-curated-health-stale
( crontab -l 2>/dev/null | grep -v "sync-curated-health-stale\|sync-raindrop-health-stale"
  echo "*/5 * * * * SR_HEALTH_FILE=$PUB/health.json /usr/local/bin/sync-curated-health-stale" ) | crontab -
# the service runs as app, not root: a local 700 folder becomes 700 in /app and the container fails with
# "Permission denied" (rsync on macOS ignores --chmod). Allow reading before the build.
chmod -R go+rX "$H/app"
bash "$H/app/host/docker-user-egress.sh"
cd "$H/app"
docker compose build --pull
docker compose up -d
sleep 5
docker ps --filter "name=$C" --format "{{.Names}} {{.Status}}"
docker logs --tail 20 "$C"
REMOTE
