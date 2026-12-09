#!/usr/bin/env bash
# One health check of a Persistora Extract server, for a timer (install-ops.sh: every 5 minutes)
# or by hand:   sudo bash healthcheck.sh
#
# Checks, each with a threshold:
#   ready     the app answers /ready: database, storage, and the worker (every job thread alive
#             and coming round its loop, the maintenance thread alive)
#   queue     the oldest queued job waits less than STATUS_MAX_QUEUE_AGE seconds (default 900),
#             and no running job has lost its heartbeat (opscheck.py status)
#   disk      free space on the data volume: STATUS_MIN_FREE_MB (2048) and STATUS_MIN_FREE_PERCENT (10)
#   backup    the newest archive in $BACKUPS is younger than BACKUP_MAX_AGE_HOURS (default 26)
#   offsite   the last encrypted off-host copy (offsite.sh) is younger than OFFSITE_MAX_AGE_HOURS
#             (default 26). OFFSITE_REQUIRED=0 turns this check off (e.g. a test server).
#
# Prints one JSON line (counts and ages only) and exits 1 when any check fails. With
# HEALTHCHECK_PING_URL set (a dead man's switch such as healthchecks.io), it requests that URL on
# success and URL/fail on failure; nothing else is sent. Settings: environment, or $ROOT/ops.env.
set -euo pipefail

ROOT="${PERSISTORA_ROOT:-/opt/persistora}"
DOCKER="${DOCKER:-docker}"
BACKUPS="${BACKUP_DIR:-$ROOT/backups}"
HERE="$(cd "$(dirname "$0")" && pwd)"

setting() {  # $1 = name, $2 = default: environment first, then ops.env (never executed)
  local v="${!1:-}"
  if [ -z "$v" ] && [ -f "$ROOT/ops.env" ]; then
    v="$(sed -n "s/^$1=//p" "$ROOT/ops.env" | tail -n 1)"
    v="${v%\"}"; v="${v#\"}"
  fi
  printf '%s' "${v:-$2}"
}
compose() { (cd "$ROOT" && "$DOCKER" compose "$@"); }

READY_BODY_PY='import json, urllib.error, urllib.request
try:
    r = urllib.request.urlopen("http://127.0.0.1:8000/ready", timeout=4)
    print(r.read().decode())
except urllib.error.HTTPError as e:
    print(e.read().decode())
except Exception as e:
    print(json.dumps({"status": "unreachable", "error": type(e).__name__}))'

ready="$(compose exec -T persistora python -c "$READY_BODY_PY" 2>/dev/null || true)"
status="$(compose exec -T \
  -e STATUS_MAX_QUEUE_AGE="$(setting STATUS_MAX_QUEUE_AGE 900)" \
  -e STATUS_MIN_FREE_MB="$(setting STATUS_MIN_FREE_MB 2048)" \
  -e STATUS_MIN_FREE_PERCENT="$(setting STATUS_MIN_FREE_PERCENT 10)" \
  persistora python - status < "$HERE/opscheck.py" 2>/dev/null || true)"
newest="$(ls -1t "$BACKUPS"/persistora-*.tar.gz 2>/dev/null | head -n 1 || true)"
backup_epoch=""
[ -n "$newest" ] && backup_epoch="$(date -r "$newest" +%s)"
offsite_epoch=""
if [ -f "$BACKUPS/last-offsite" ]; then
  offsite_epoch="$(date -d "$(cut -d' ' -f1 "$BACKUPS/last-offsite")" +%s 2>/dev/null || true)"
fi

set +e
result="$(python3 - "$ready" "$status" "$backup_epoch" "$offsite_epoch" \
  "$(setting BACKUP_MAX_AGE_HOURS 26)" "$(setting OFFSITE_MAX_AGE_HOURS 26)" "$(setting OFFSITE_REQUIRED 1)" <<'PY'
import json, sys, time

ready_raw, status_raw, backup_epoch, offsite_epoch, backup_max, offsite_max, offsite_required = sys.argv[1:8]
now = time.time()
problems = []
out = {"check": "health"}


def load(raw):
    try:
        return json.loads(raw.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return None


ready = load(ready_raw)
if not ready:
    problems.append("the app did not answer /ready")
else:
    checks = ready.get("checks") or {}
    out["ready"] = ready.get("status")
    out["worker"] = checks.get("worker")
    if ready.get("status") != "ready":
        failing = sorted(k for k in ("database", "storage", "worker") if checks.get(k) is False)
        problems.append("not ready: " + (", ".join(failing) or ready.get("status", "unknown")))

status = load(status_raw)
if not status:
    problems.append("opscheck status gave no answer")
else:
    for k in ("queued", "running", "oldest_queued_seconds", "running_without_heartbeat", "data_free_mb", "data_free_percent"):
        out[k] = status.get(k)
    problems.extend(status.get("problems") or [])


def age_hours(epoch):
    return round((now - int(epoch)) / 3600, 1) if epoch else None


out["backup_age_hours"] = age_hours(backup_epoch)
if out["backup_age_hours"] is None:
    problems.append("no backup on this server")
elif out["backup_age_hours"] > float(backup_max):
    problems.append(f"newest backup is {out['backup_age_hours']} h old (> {backup_max} h)")

out["offsite_age_hours"] = age_hours(offsite_epoch)
if offsite_required != "0":
    if out["offsite_age_hours"] is None:
        problems.append("no encrypted off-host copy yet (offsite.sh)")
    elif out["offsite_age_hours"] > float(offsite_max):
        problems.append(f"last off-host copy is {out['offsite_age_hours']} h old (> {offsite_max} h)")

out["ok"] = not problems
out["problems"] = problems
print(json.dumps(out, sort_keys=True))
sys.exit(0 if not problems else 1)
PY
)"
code=$?
set -e
printf '%s\n' "$result"

ping="$(setting HEALTHCHECK_PING_URL "")"
if [ -n "$ping" ]; then
  if [ "$code" = 0 ]; then url="$ping"; else url="${ping%/}/fail"; fi
  curl -fsS -m 10 --retry 2 -o /dev/null "$url" || printf 'healthcheck.sh: could not reach the ping URL\n' >&2
fi
exit "$code"
