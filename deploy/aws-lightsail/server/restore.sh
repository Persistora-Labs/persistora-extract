#!/usr/bin/env bash
# Restore a backup made by backup.sh.
#
#   sudo bash restore.sh ARCHIVE [--image IMAGE] [--keep]
#       Into a fresh, disposable test instance on this server: a new volume and a container with
#       no network, never the live data. Starts the app on it, waits for /ready, and checks that
#       every source file is present and unchanged and every extraction result and approval is
#       readable (opscheck.py verify), against the counts recorded at backup time. Removed
#       afterwards unless --keep.
#
#   sudo bash restore.sh ARCHIVE.gpg ...
#       An encrypted copy made by offsite.sh: checked against ARCHIVE.gpg.sha256 and decrypted
#       first with the private key in this user's GnuPG keyring (or GNUPGHOME), into a temporary
#       directory that is removed afterwards. Then as above.
#
#   sudo bash restore.sh ARCHIVE --live --yes-replace-live-data [--image IMAGE]
#       Replace the live data with the archive (recovery). The current data is backed up first
#       (label pre-restore). --image picks the image to run on it, e.g. persistora-extract:previous
#       after a failed deploy that migrated the database.
#
# Only counts are printed, never file names, values or keys.
set -euo pipefail

ROOT="${PERSISTORA_ROOT:-/opt/persistora}"
DOCKER="${DOCKER:-docker}"
READY_TIMEOUT="${READY_TIMEOUT:-180}"
HERE="$(cd "$(dirname "$0")" && pwd)"
VOLUME="${VOLUME:-persistora_persistora-data}"
IMAGE=persistora-extract:deployed
ARCHIVE=""
live=0
confirmed=0
keep=0
while [ $# -gt 0 ]; do
  case "$1" in
    --image) IMAGE="$2"; shift 2 ;;
    --keep) keep=1; shift ;;
    --live) live=1; shift ;;
    --yes-replace-live-data) confirmed=1; shift ;;
    -*) echo "unknown option $1" >&2; exit 2 ;;
    *) ARCHIVE="$1"; shift ;;
  esac
done
[ -n "$ARCHIVE" ] || { echo "usage: restore.sh ARCHIVE [--image IMAGE] [--keep] | ARCHIVE --live --yes-replace-live-data [--image IMAGE]" >&2; exit 2; }

log() { printf '%s restore.sh: %s\n' "$(date -u +%FT%TZ)" "$*"; }
die() { log "FAILED: $*"; exit 1; }
compose() { (cd "$ROOT" && "$DOCKER" compose "$@"); }

ARCHIVE="$(cd "$(dirname "$ARCHIVE")" && pwd)/$(basename "$ARCHIVE")"
[ -f "$ARCHIVE" ] || die "no archive $ARCHIVE"
case "$ARCHIVE" in
  *.gpg)
    src="$(dirname "$ARCHIVE")"; enc="$(basename "$ARCHIVE")"; plain="${enc%.gpg}"
    if [ -f "$ARCHIVE.sha256" ]; then
      (cd "$src" && sha256sum -c --quiet "$enc.sha256") || die "checksum does not match: the encrypted copy is damaged"
    fi
    decrypted="$(mktemp -d)"
    chmod 0700 "$decrypted"
    trap 'rm -rf "$decrypted"' EXIT
    "${GPG:-gpg}" --batch --quiet --yes --output "$decrypted/$plain" --decrypt "$ARCHIVE"       || die "cannot decrypt $enc: is the private key in this user's keyring (or GNUPGHOME)?"
    for f in "$plain.sha256" "$plain.inventory"; do [ -f "$src/$f" ] && cp "$src/$f" "$decrypted/"; done
    log "decrypted $enc"
    ARCHIVE="$decrypted/$plain"
    ;;
esac
if [ -f "$ARCHIVE.sha256" ]; then
  (cd "$(dirname "$ARCHIVE")" && sha256sum -c --quiet "$(basename "$ARCHIVE").sha256") || die "checksum does not match: the archive is damaged"
  log "checksum ok"
fi
"$DOCKER" image inspect "$IMAGE" >/dev/null 2>&1 || die "no image $IMAGE on this server"
DIR="$(dirname "$ARCHIVE")"
NAME="$(basename "$ARCHIVE")"
expected="$(sed -n 's/^inventory: //p' "$ARCHIVE.inventory" 2>/dev/null || true)"

READY_PY='import sys, urllib.request
try:
    sys.exit(0 if urllib.request.urlopen("http://127.0.0.1:8000/ready", timeout=4).status == 200 else 1)
except Exception:
    sys.exit(1)'

# The counts that must survive a backup and restore.
compare() {  # $1 = verify output after the restore
  python3 - "$1" "$expected" <<'PY'
import json, sys
got = json.loads(sys.argv[1])
print("restored:", json.dumps(got["counts"], sort_keys=True))
if not got["ok"]:
    sys.exit("verify failed: missing or changed source files, or unreadable results or approvals")
if sys.argv[2]:
    want = json.loads(sys.argv[2])["counts"]
    keys = ("documents", "approvals", "review_events", "clients", "batches", "extractions",
            "staff_accounts", "exports", "export_files")
    # A backup from before a count existed has no value for it: nothing to compare.
    diff = {k: (want.get(k), got["counts"].get(k)) for k in keys if k in want and want.get(k) != got["counts"].get(k)}
    if diff:
        sys.exit(f"counts differ from the backup (backup, restored): {diff}")
    print("counts equal the backup's")
PY
}

extract_into() {  # $1 = volume
  "$DOCKER" run --rm --user 0 --network none -v "$1:/data" -v "$DIR:/backup:ro" "$IMAGE" \
    sh -c "find /data -mindepth 1 -delete && tar -xzf '/backup/$NAME' -C /data && chown -R 10001:10001 /data"
}

if [ "$live" = 0 ]; then
  test_name="persistora-restore-test-$(date -u +%Y%m%d%H%M%S)"
  cleanup() {
    [ -n "${decrypted:-}" ] && rm -rf "$decrypted"
    if [ "$keep" = 0 ]; then
      "$DOCKER" rm -f "$test_name" >/dev/null 2>&1 || true
      "$DOCKER" volume rm "$test_name" >/dev/null 2>&1 || true
    else
      log "kept: container and volume $test_name (remove with: docker rm -f $test_name; docker volume rm $test_name)"
    fi
  }
  trap cleanup EXIT
  "$DOCKER" volume create "$test_name" >/dev/null
  extract_into "$test_name"
  log "archive extracted into volume $test_name"
  "$DOCKER" run -d --name "$test_name" --network none --read-only --tmpfs /tmp \
    --security-opt no-new-privileges:true --cap-drop ALL \
    -e PERSISTORA_DATA_DIR=/data -v "$test_name:/data" "$IMAGE" >/dev/null
  end=$(( $(date +%s) + READY_TIMEOUT ))
  until "$DOCKER" exec "$test_name" python -c "$READY_PY" >/dev/null 2>&1; do
    (( $(date +%s) < end )) || die "the test instance did not answer /ready within ${READY_TIMEOUT}s: $("$DOCKER" logs --tail 20 "$test_name" 2>&1)"
    sleep 2
  done
  log "test instance ready (image $IMAGE)"
  result="$("$DOCKER" exec -i "$test_name" python - verify < "$HERE/opscheck.py" || true)"
  compare "$result" || die "the restored data is not complete"
  log "restore test passed: source files, extraction results and approvals are readable"
  exit 0
fi

[ "$confirmed" = 1 ] || die "--live replaces the live data: add --yes-replace-live-data to confirm"
safety="$(bash "$HERE/backup.sh" --label pre-restore --leave-stopped --print-path)"
log "current live data saved first: $safety"
compose stop persistora >/dev/null
extract_into "$VOLUME"
if [ "$IMAGE" != persistora-extract:deployed ]; then
  "$DOCKER" tag "$IMAGE" persistora-extract:deployed
  log "the app now runs $IMAGE (tagged persistora-extract:deployed)"
fi
compose up -d persistora >/dev/null
end=$(( $(date +%s) + READY_TIMEOUT ))
until compose exec -T persistora python -c "$READY_PY" >/dev/null 2>&1; do
  (( $(date +%s) < end )) || die "the app did not answer /ready within ${READY_TIMEOUT}s after the restore. The data before the restore is in $safety"
  sleep 2
done
result="$(compose exec -T persistora python - verify < "$HERE/opscheck.py" || true)"
compare "$result" || die "the restored live data is not complete. The data before the restore is in $safety"
echo "$(basename "$ARCHIVE") restore $(date -u +%FT%TZ) ok" >> "$ROOT/deploy-history"
log "live data restored from $NAME and verified"
