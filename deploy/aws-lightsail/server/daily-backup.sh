#!/usr/bin/env bash
# The daily backup (install-ops.sh runs it from a timer): a consistent backup (backup.sh, the
# app stops for seconds), then an encrypted copy off the server (offsite.sh) when OFFSITE_DEST is
# set, then old daily archives on this server are pruned (KEEP_DAILY, default 7; pre-deploy
# backups made by update.sh are not touched). Exit 1 if the backup or the off-host copy failed;
# healthcheck.sh reports the age of both either way.
set -euo pipefail

ROOT="${PERSISTORA_ROOT:-/opt/persistora}"
BACKUPS="${BACKUP_DIR:-$ROOT/backups}"
HERE="$(cd "$(dirname "$0")" && pwd)"

setting() {
  local v="${!1:-}"
  if [ -z "$v" ] && [ -f "$ROOT/ops.env" ]; then
    v="$(sed -n "s/^$1=//p" "$ROOT/ops.env" | tail -n 1)"
    v="${v%\"}"; v="${v#\"}"
  fi
  printf '%s' "${v:-$2}"
}

archive="$(bash "$HERE/backup.sh" --label daily --print-path)"
if [ -n "$(setting OFFSITE_DEST "")" ]; then
  bash "$HERE/offsite.sh" "$archive"
else
  printf '%s daily-backup.sh: OFFSITE_DEST not set: the backup stays on this server only\n' "$(date -u +%FT%TZ)" >&2
fi

keep="$(setting KEEP_DAILY 7)"
ls -1 "$BACKUPS"/persistora-*-daily.tar.gz 2>/dev/null | sort | head -n -"$keep" | while read -r old; do
  rm -f "$old" "$old.sha256" "$old.inventory"
done
