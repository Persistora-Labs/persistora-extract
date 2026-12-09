#!/usr/bin/env bash
# Install (or refresh) the operations timers of a Persistora Extract server:
#   sudo bash /opt/persistora/src/deploy/aws-lightsail/server/install-ops.sh
#
#   persistora-backup.timer   daily at 03:30 UTC (plus up to 15 min): daily-backup.sh
#   persistora-health.timer   every 5 minutes: healthcheck.sh (results in the journal:
#                             journalctl -u persistora-health)
#
# Settings go in /opt/persistora/ops.env (mode 0600), one KEY=value per line, e.g.:
#   OFFSITE_DEST=backup@backup-host.example:/srv/persistora-pilot
#   OFFSITE_RECIPIENT_FILE=/opt/persistora/backup-recipient.asc
#   HEALTHCHECK_PING_URL=https://hc-ping.com/<uuid>
# The scripts run from the checked-out version (src/), so update.sh keeps them current.
# Idempotent: run it again after changing nothing or after an update.
set -euo pipefail

ROOT="${PERSISTORA_ROOT:-/opt/persistora}"
SYSTEMD="${SYSTEMD_DIR:-/etc/systemd/system}"
SERVER="$ROOT/src/deploy/aws-lightsail/server"

[ -f "$SERVER/daily-backup.sh" ] || { echo "no $SERVER/daily-backup.sh: update to a version that has it first" >&2; exit 1; }
touch "$ROOT/ops.env"
chmod 0600 "$ROOT/ops.env"

cat > "$SYSTEMD/persistora-backup.service" <<UNIT
[Unit]
Description=Persistora Extract daily backup and encrypted off-host copy
After=docker.service

[Service]
Type=oneshot
Environment=PERSISTORA_ROOT=$ROOT
ExecStart=/usr/bin/bash $SERVER/daily-backup.sh
UNIT

cat > "$SYSTEMD/persistora-backup.timer" <<UNIT
[Unit]
Description=Daily Persistora Extract backup

[Timer]
OnCalendar=*-*-* 03:30:00 UTC
RandomizedDelaySec=15m
Persistent=true

[Install]
WantedBy=timers.target
UNIT

cat > "$SYSTEMD/persistora-health.service" <<UNIT
[Unit]
Description=Persistora Extract health check (worker, queue, disk, backup age)
After=docker.service

[Service]
Type=oneshot
Environment=PERSISTORA_ROOT=$ROOT
ExecStart=/usr/bin/bash $SERVER/healthcheck.sh
UNIT

cat > "$SYSTEMD/persistora-health.timer" <<UNIT
[Unit]
Description=Persistora Extract health check every 5 minutes

[Timer]
OnBootSec=5min
OnUnitActiveSec=5min

[Install]
WantedBy=timers.target
UNIT

if [ -z "${SYSTEMD_DIR:-}" ]; then
  systemctl daemon-reload
  systemctl enable --now persistora-backup.timer persistora-health.timer
  systemctl list-timers 'persistora-*' --no-pager
fi
echo "installed: persistora-backup.timer (daily), persistora-health.timer (every 5 min); settings in $ROOT/ops.env"
