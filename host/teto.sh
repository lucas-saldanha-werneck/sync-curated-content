#!/bin/sh
# teto.sh <N> | restore  — changes only MAX_BATCHES_PER_DAY in the service's secrets file; prints no values.
# ("restaura" is kept as an alias of "restore".)
# restaura volta só ESSA linha ao valor de antes do primeiro `teto N` (o resto do arquivo fica como está agora).
set -e
D="${SR_TETO_DIR:-${SCC_HOME:-/opt/sync-curated-content}}"
F="$D/.env"
B="$D/.env.bak-teto-20260930"
K=MAX_BATCHES_PER_DAY
if [ "${1:-}" = "restore" ] || [ "${1:-}" = "restaura" ]; then
  [ -f "$B" ] || { echo "no cap backup: nothing to restore"; exit 1; }
  OLD=$(grep "^$K=" "$B" | cut -d= -f2-) || OLD=""
  case "$OLD" in
    '') grep -v "^$K=" "$F" > "$F.new" || true ;;                       # não existia antes: tira a linha
    *[!0-9]*) echo "backup value is not a number: left as is"; exit 1 ;;
    *) sed "s/^$K=.*/$K=$OLD/" "$F" > "$F.new" ;;
  esac
  chmod 600 "$F.new"; mv "$F.new" "$F"; rm "$B"
  echo "ok: cap restored"
else
  case "${1:-}" in ''|*[!0-9]*) echo "usage: teto.sh <number> | restore"; exit 1;; esac   # valida ANTES de mexer
  [ -f "$B" ] || cp -p "$F" "$B"
  if grep -q "^$K=" "$F"; then
    sed "s/^$K=.*/$K=$1/" "$F" > "$F.new"
  else
    { cat "$F"; echo "$K=$1"; } > "$F.new"
  fi
  chmod 600 "$F.new"; mv "$F.new" "$F"
  N=$(grep "^$K=" "$F" | cut -d= -f2)
  case "$N" in ''|*[!0-9]*) echo failed; exit 1;; esac
  echo "ok: cap=$N"
fi
cd "$D/app" && docker compose up -d --force-recreate >/dev/null 2>&1 && echo recriado
