#!/usr/bin/env bash
# Consistent backup of the app's data volume: the SQLite database and every stored file, taken
# while the app is stopped so the two match.
#   sudo bash /opt/persistora/src/deploy/aws-lightsail/server/backup.sh [--label NAME]
#
# Writes to $ROOT/backups (mode 0700):
#   persistora-<UTC time>-<label>.tar.gz             the volume (documents: keep it as private as they are)
#   persistora-<UTC time>-<label>.tar.gz.sha256      its checksum
#   persistora-<UTC time>-<label>.tar.gz.inventory   counts at backup time (opscheck.py verify), and
#                                                    the database revision; no names or values
# The app is stopped for the copy (seconds for a small volume) and started again, unless
# --leave-stopped (update.sh switches versions next). .env (the API key) is not in the backup.
# Copy archives off the server (scp) and test a restore: bash restore.sh ARCHIVE.
set -euo pipefail

ROOT="${PERSISTORA_ROOT:-/opt/persistora}"
DOCKER="${DOCKER:-docker}"
IMAGE="${IMAGE:-persistora-extract:deployed}"
BACKUPS="${BACKUP_DIR:-$ROOT/backups}"
VOLUME="${VOLUME:-persistora_persistora-data}"
HERE="$(cd "$(dirname "$0")" && pwd)"
label=manual
leave_stopped=0
print_path=0
while [ $# -gt 0 ]; do
  case "$1" in
    --label) label="$2"; shift 2 ;;
    --leave-stopped) leave_stopped=1; shift ;;
    --print-path) print_path=1; shift ;;
    *) echo "usage: backup.sh [--label NAME] [--leave-stopped] [--print-path]" >&2; exit 2 ;;
  esac
done
label="$(printf '%s' "$label" | tr -c 'A-Za-z0-9._-' '_')"

log() { printf '%s backup.sh: %s\n' "$(date -u +%FT%TZ)" "$*" >&2; }
compose() { (cd "$ROOT" && "$DOCKER" compose "$@"); }

mkdir -p "$BACKUPS"
chmod 0700 "$BACKUPS"
name="persistora-$(date -u +%Y%m%dT%H%M%SZ)-$label.tar.gz"
archive="$BACKUPS/$name"

was_running="$(compose ps -q --status running persistora 2>/dev/null || true)"
restart() {
  if [ -n "$was_running" ] && [ "$leave_stopped" = 0 ]; then
    compose start persistora >/dev/null && log "app started again"
  fi
}
trap restart EXIT

compose stop persistora >/dev/null
log "app stopped for a consistent copy"

# Counts and database revision now, to compare after a restore (counts only).
rev="$(compose run --rm --no-deps -T persistora python - revision < "$HERE/opscheck.py" 2>/dev/null || true)"
inv="$(compose run --rm --no-deps -T persistora python - verify < "$HERE/opscheck.py" 2>/dev/null || true)"
{
  echo "revision: $(printf '%s\n' "${rev:-unknown}" | tail -n 1)"
  echo "inventory: $(printf '%s\n' "${inv:-unavailable}" | tail -n 1)"
  echo "image: $("$DOCKER" image inspect -f '{{.Id}}' "$IMAGE" 2>/dev/null || echo unknown)"
  echo "commit: $(git -C "$ROOT/src" rev-parse --short HEAD 2>/dev/null || echo unknown)"
} > "$archive.inventory"

"$DOCKER" run --rm --user 0 --network none -v "$VOLUME:/data:ro" -v "$BACKUPS:/backup" "$IMAGE" \
  tar -czf "/backup/$name" -C /data .
tar -tzf "$archive" >/dev/null || { log "the archive does not read back"; exit 1; }
(cd "$BACKUPS" && sha256sum "$name" > "$name.sha256")
chmod 0600 "$archive" "$archive.sha256" "$archive.inventory"
log "backup written: $archive ($(du -h "$archive" | cut -f1))"
if [ "$print_path" = 1 ]; then
  echo "$archive"
fi
