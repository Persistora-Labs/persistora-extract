#!/usr/bin/env bash
# Build, check and (re)start Persistora Extract from a tag, branch or commit of the repository.
#   sudo /opt/persistora/update.sh v0.1.0-beta.2
#
# Reports success only after the new version answers /ready (bounded wait) and extracts a bundled
# fictional sample invoice (opscheck.py smoke: its own disposable tenant and key, deleted and
# revoked afterwards). Before switching it keeps the running image as persistora-extract:previous
# and takes a consistent backup of the data volume. If the new version fails a check:
#   - no database migration ran (same Alembic revision as before): roll back to the previous image
#     automatically and exit 1;
#   - a migration ran: the previous image cannot be trusted with the migrated database, so stop
#     the app and print how to restore the pre-deploy backup (exit 2). Nothing is rolled back
#     automatically.
# Data stays in the persistora-data volume. No API key or document content is printed.
set -euo pipefail

REF="${1:?usage: update.sh <tag|branch|commit>}"
ROOT="${PERSISTORA_ROOT:-/opt/persistora}"
DOCKER="${DOCKER:-docker}"
READY_TIMEOUT="${READY_TIMEOUT:-180}"   # seconds for /ready after a (re)start
SMOKE_TIMEOUT="${SMOKE_TIMEOUT:-300}"   # seconds for the sample extraction
MIN_FREE_MB="${MIN_FREE_MB:-3072}"      # free disk needed to build and back up
KEEP_BACKUPS="${KEEP_BACKUPS:-5}"       # pre-deploy backups kept in $ROOT/backups
IMAGE=persistora-extract:deployed
PREVIOUS=persistora-extract:previous
SERVER=src/deploy/aws-lightsail/server  # scripts of the checked-out version

log() { printf '%s update.sh: %s\n' "$(date -u +%FT%TZ)" "$*"; }
die() { log "FAILED: $*"; exit "${2:-1}"; }
compose() { "$DOCKER" compose "$@"; }

READY_PY='import sys, urllib.request
try:
    sys.exit(0 if urllib.request.urlopen("http://127.0.0.1:8000/ready", timeout=4).status == 200 else 1)
except Exception:
    sys.exit(1)'

# /ready within READY_TIMEOUT seconds; a container that keeps exiting fails at once.
wait_ready() {
  local end=$(( $(date +%s) + READY_TIMEOUT ))
  while (( $(date +%s) < end )); do
    if compose exec -T persistora python -c "$READY_PY" >/dev/null 2>&1; then
      return 0
    fi
    sleep "${READY_POLL:-3}"
  done
  return 1
}

# The database's Alembic revision, read by the given image (empty when it cannot be read).
db_revision() {
  if [ -f "$SERVER/opscheck.py" ]; then
    compose run --rm --no-deps -T persistora python - revision < "$SERVER/opscheck.py" 2>/dev/null | tail -n 1 || true
  fi
}

READY_BODY_PY='import urllib.error, urllib.request
try:
    print(urllib.request.urlopen("http://127.0.0.1:8000/ready", timeout=4).read().decode())
except urllib.error.HTTPError as e:
    print(e.read().decode())
except Exception as e:
    print(type(e).__name__)'

show_failure() {
  log "readiness: $(compose exec -T persistora python -c "$READY_BODY_PY" 2>/dev/null || echo 'no answer')"
  log "last app log lines:"
  compose logs --no-color --tail 30 persistora 2>/dev/null | sed 's/^/    /' || true
}

cd "$ROOT"
if command -v flock >/dev/null 2>&1; then
  exec 9>"$ROOT/.update.lock"
  flock -n 9 || die "another update.sh is running"
fi

# --- 1. preflight --------------------------------------------------------------------------
free_mb=$(df -Pm "$ROOT" | awk 'NR==2 {print $4}')
if [ "${free_mb:-0}" -lt "$MIN_FREE_MB" ]; then
  die "only ${free_mb} MB free on $(df -P "$ROOT" | awk 'NR==2 {print $6}'); need ${MIN_FREE_MB} MB to build and back up. Free space (docker image prune, old files in $ROOT/backups) and run again. Nothing was changed."
fi

REPO_URL="$(cat "$ROOT/repo-url")"
if [ ! -d src/.git ]; then
  git clone --quiet "$REPO_URL" src
fi
OLD_COMMIT="$(git -C src rev-parse --short HEAD 2>/dev/null || echo none)"
git -C src fetch --quiet --tags --force origin
if git -C src rev-parse --verify --quiet "origin/$REF" >/dev/null; then
  TARGET="origin/$REF"
elif git -C src rev-parse --verify --quiet "$REF^{commit}" >/dev/null; then
  TARGET="$REF"
else
  die "unknown ref '$REF'. Nothing was changed."
fi

git -C src checkout --quiet --force --detach "$TARGET"
NEW_COMMIT="$(git -C src rev-parse --short HEAD)"

# The running version: its image, kept as $PREVIOUS, and the database revision it runs on, read
# by that image (the new image is not built yet) with this version's opscheck.py.
OLD_IMAGE="$("$DOCKER" image inspect -f '{{.Id}}' "$IMAGE" 2>/dev/null || true)"
OLD_REV=""
if [ -n "$OLD_IMAGE" ]; then
  "$DOCKER" tag "$IMAGE" "$PREVIOUS"
  OLD_REV="$(db_revision)"
fi
if ! cmp -s "$SERVER/update.sh" "$0"; then
  log "note: $REF ships a different update.sh. After this deploy, install it with:"
  log "      sudo install -m 0755 $ROOT/$SERVER/update.sh $ROOT/update.sh"
fi
log "deploying $REF ($NEW_COMMIT); running: $OLD_COMMIT, database revision ${OLD_REV:-unknown}"

# --- 2. build (the running version keeps serving) -------------------------------------------
if ! compose build --quiet persistora; then
  git -C src checkout --quiet --force --detach "$OLD_COMMIT" 2>/dev/null || true
  [ -n "$OLD_IMAGE" ] && "$DOCKER" tag "$PREVIOUS" "$IMAGE"
  die "image build failed. The running version is unchanged."
fi

# --- 3. consistent backup, then switch ------------------------------------------------------
BACKUP=""
if [ -n "$OLD_IMAGE" ]; then
  # backup.sh stops the app, so database and files match; it leaves it stopped for the switch.
  if ! BACKUP="$(IMAGE="$PREVIOUS" bash "$ROOT/$SERVER/backup.sh" --label "pre-$REF" --leave-stopped --print-path)"; then
    "$DOCKER" tag "$PREVIOUS" "$IMAGE"
    git -C src checkout --quiet --force --detach "$OLD_COMMIT" 2>/dev/null || true
    compose up -d persistora >/dev/null 2>&1 || true
    die "pre-deploy backup failed. The previous version was started again; nothing was deployed."
  fi
  log "pre-deploy backup: $BACKUP"
fi
compose up -d --remove-orphans

# --- 4. checks ------------------------------------------------------------------------------
FAILED=""
if ! wait_ready; then
  FAILED="/ready did not answer 200 within ${READY_TIMEOUT}s"
  show_failure
elif ! SMOKE="$(SMOKE_TIMEOUT="$SMOKE_TIMEOUT" timeout $(( SMOKE_TIMEOUT + 60 )) "$DOCKER" compose exec -T -e SMOKE_TIMEOUT persistora python - smoke < "$SERVER/opscheck.py")"; then
  FAILED="the sample extraction failed: ${SMOKE:-no answer}"
  show_failure
else
  log "sample extraction: $SMOKE"
fi

if [ -z "$FAILED" ]; then
  echo "$REF $NEW_COMMIT $(date -u +%FT%TZ) ok" >> "$ROOT/deploy-history"
  "$DOCKER" image prune -f >/dev/null || true  # dangling only: $PREVIOUS stays for a rollback
  if [ -d "$ROOT/backups" ]; then
    ls -1t "$ROOT"/backups/persistora-*-pre-*.tar.gz 2>/dev/null | tail -n +"$(( KEEP_BACKUPS + 1 ))" | while read -r old; do
      rm -f "$old" "$old".*
    done
  fi
  log "Deployed $REF ($NEW_COMMIT): /ready answered and the sample extraction passed."
  exit 0
fi

# --- 5. the new version failed: roll back only if the database is still the old one's ------
echo "$REF $NEW_COMMIT $(date -u +%FT%TZ) failed" >> "$ROOT/deploy-history"
log "the new version failed: $FAILED"
if [ -z "$OLD_IMAGE" ]; then
  compose stop persistora || true
  die "no previous image to roll back to (first deploy). The app is stopped. Fix the cause and run update.sh again." 2
fi
compose stop persistora || true
NEW_REV="$(db_revision)"
if [ -n "$OLD_REV" ] && [ "$NEW_REV" = "$OLD_REV" ]; then
  log "database revision unchanged ($OLD_REV): rolling back to the previous image ($OLD_COMMIT)"
  "$DOCKER" tag "$PREVIOUS" "$IMAGE"
  git -C src checkout --quiet --force --detach "$OLD_COMMIT" 2>/dev/null || true
  compose up -d persistora
  if wait_ready; then
    echo "$OLD_COMMIT rollback $(date -u +%FT%TZ) ok" >> "$ROOT/deploy-history"
    die "$REF was not deployed: $FAILED. Rolled back to $OLD_COMMIT, which answers /ready."
  fi
  show_failure
  die "rollback to $OLD_COMMIT did not become ready either. Restore the pre-deploy backup:
    sudo bash $ROOT/$SERVER/restore.sh $BACKUP --live --yes-replace-live-data --image $PREVIOUS" 2
fi

cat <<EOF
$(date -u +%FT%TZ) update.sh: FAILED: $REF ($NEW_COMMIT) did not pass its checks: $FAILED

NOT ROLLED BACK. The database revision changed (${OLD_REV:-unknown} -> ${NEW_REV:-unknown}): the new
version migrated the database, and the previous image ($OLD_COMMIT) cannot be trusted to run on
it. The app is stopped (the site answers 502) so nothing more is written to the migrated data.

Recover the previous version with the data as it was just before this deploy:

    sudo bash $ROOT/$SERVER/restore.sh $BACKUP --live --yes-replace-live-data --image $PREVIOUS
    sudo git -C $ROOT/src checkout --force --detach $OLD_COMMIT

Anything written between the backup and now (only this script's sample check, unless users reached
the new version) is lost by the restore. Or fix forward: sudo $ROOT/update.sh <fixed ref>
EOF
exit 2
