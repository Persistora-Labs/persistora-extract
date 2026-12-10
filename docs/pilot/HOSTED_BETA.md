# Hosted beta runbook (Phase 2)

For the operator running the invite-only hosted beta: 2–3 bookkeeping firms, each on its own
deployment, staff signing in by name, approvals and exports attributed, backups encrypted and
copied off the server. Everything here uses fictional invoices until a firm signs the benchmark
permission (PILOT_BENCHMARK.md). Phase 1 setup (contact, Terraform workspace per firm, profile
file) is in [PILOT_LAUNCH.md](PILOT_LAUNCH.md); this page adds what Phase 2 needs.

**Checklist per firm** (details in the numbered sections):

1. Dedicated deployment on this release, `PERSISTORA_PUBLIC_URL` set (§1).
2. Backup key pair made off the server; `ops.env` and `install-ops.sh` run; first backup and
   `healthcheck.sh` green, including the off-host copy (§4).
3. Restore drill passed on a disposable instance, date recorded (§5).
4. Staff invited by name, links sent one-to-one; nobody given the bootstrap API key (§2).
5. A fictional batch run end to end by the firm's first reviewer: sign in, upload, review,
   approve, export, re-download, and the export history showing their name (§3).
6. Manual baseline timed before real batches start; two batches timed, reconciled and imported
   into the firm's test company; `benchmarks.gate` run (§7). Until then the result is **pending**.

## 1. One deployment per firm

Create it as in PILOT_LAUNCH.md §1 (`terraform workspace new pilot-<firm>`). Then, on the server:

```bash
# The workspace address, for invitation links (once; restart to apply)
echo 'PERSISTORA_PUBLIC_URL=https://pilot-<firm>.<your-domain>' | sudo tee -a /opt/persistora/.env
cd /opt/persistora && sudo docker compose up -d
sudo bash /opt/persistora/update.sh <release tag>      # migrates to the staff/export-history schema
```

New deployments get `PERSISTORA_PUBLIC_URL` from Terraform (the `domain` variable). The firm's
tenant name is the one you use below (`--tenant <firm>`); keep one firm per deployment for the
beta even though the server would keep two tenants apart (tested: `tests/integration/
test_staff_and_exports.py`, `apps/web/e2e/staff-beta.spec.ts`).

## 2. Staff accounts

Invite each reviewer by name. The link is printed once; send it to that person only, through a
password manager share or a one-time secret link, never in a ticket.

Invite the firm's **owner** only; from then on the owner invites the rest of the firm on the
**Team** page (role, clients, new links), as the [firm onboarding guide](FIRM_ONBOARDING.md) says.
Roles and client access: [ROLES_AND_ACCESS.md](../ROLES_AND_ACCESS.md).

```bash
docker compose exec persistora persistora-extract staff invite \
  --tenant <firm> --email dana@firm.example --name "Dana Reyes" --role owner   # valid 7 days (--days)
docker compose exec persistora persistora-extract staff list --tenant <firm>
docker compose exec persistora persistora-extract staff reinvite dana@firm.example   # lost link or forgotten password
docker compose exec persistora persistora-extract staff disable dana@firm.example    # leaver: sign-ins end now
```

- The person opens the link, chooses a password (12+ characters) and is signed in. The token sits
  after `#` in the link, so it never reaches the server's access log.
- Sign-ins last `PERSISTORA_STAFF_SESSION_HOURS` (default 12). Wrong passwords count against the
  same per-address limit as wrong API keys.
- Approvals, corrections, duplicate decisions and exports by a signed-in person are recorded under
  their account (`reviewer_verified: true`); the name field is not shown to them. Records from
  before this release, and anything done with an API key, keep the typed name and are shown as
  "name typed", not verified.
- A disabled account's history stays readable under its name.
- API keys still work unchanged for the SDK and scripts (`keys create`, `keys revoke`). Keep the
  bootstrap key for operations only; do not give it to reviewers.

## 3. Export history

Every batch export is recorded: who, when, which batch, which approved invoices (and which
approval of each), the profile and a checksum of the file. The batch page lists it under
**Export** with **Download again** (the exact file, not a new export).

- Exporting invoices that an earlier export of the batch held asks first, naming who exported
  them and when. "Export again anyway" records a new export marked "exported before". Use it only
  when the earlier file was not imported (or was removed from the accounting system).
- Double clicks, refreshes and network retries do not add records (Idempotency-Key, and the same
  person getting the same file within 10 minutes returns the existing record).
- Scripts using `GET /v1/batches/{id}/export` are recorded too, without the warning.
- Files of past exports are deleted with the batch and after `PERSISTORA_RETENTION_HOURS`; their
  records stay.

## 4. Monitoring and backups

Generate the backup key pair **off the server** (your machine or an offline one), keep the private
key in the password manager, and copy only the public key to the server:

```bash
gpg --quick-gen-key "Persistora pilot backups <ops@your-domain>" default default never
gpg --armor --export ops@your-domain > backup-recipient.asc
scp backup-recipient.asc <server>:/tmp/ && ssh <server> 'sudo install -m 0644 /tmp/backup-recipient.asc /opt/persistora/'
```

Choose an off-host destination you already control (a second provider, the operator's NAS, or a
storage bucket you pay for: this runbook provisions none). Then on the server:

```bash
sudo tee /opt/persistora/ops.env >/dev/null <<'EOF'
OFFSITE_DEST=backup@backup-host.example:/srv/persistora/pilot-<firm>
OFFSITE_RECIPIENT_FILE=/opt/persistora/backup-recipient.asc
HEALTHCHECK_PING_URL=https://hc-ping.com/<uuid>
EOF
sudo bash /opt/persistora/src/deploy/aws-lightsail/server/install-ops.sh
sudo systemctl start persistora-backup.service     # first backup now
sudo bash /opt/persistora/src/deploy/aws-lightsail/server/healthcheck.sh
```

| Check | Threshold (ops.env) | Alert |
|---|---|---|
| App ready: database, storage, worker threads alive and looping | — | `/ready` not ready |
| Oldest queued job | `STATUS_MAX_QUEUE_AGE` 900 s | worker stalled |
| Running job without heartbeat | 1.5 × job timeout (the worker itself requeues a job silent for 2 minutes) | stuck job |
| Free disk on the data volume | `STATUS_MIN_FREE_MB` 2048, `STATUS_MIN_FREE_PERCENT` 10 | low disk |
| Newest backup on the server | `BACKUP_MAX_AGE_HOURS` 26 | backup missing or old |
| Last encrypted off-host copy | `OFFSITE_MAX_AGE_HOURS` 26 | copy missing or old |

`healthcheck.sh` runs every 5 minutes; results are in `journalctl -u persistora-health`. With
`HEALTHCHECK_PING_URL` a dead man's switch alerts you when checks fail **or stop running**.
The daily backup stops the app for a few seconds at 03:30 UTC (± 15 min) for a consistent copy,
keeps 7 daily archives on the server (`KEEP_DAILY`) and sends an encrypted copy off-host.
**Prune off-host copies older than 30 days** on the backup destination (the guide tells firms that
backup copies expire within 30 days of a deletion): for example a daily
`find /srv/persistora/pilot-<firm> -name 'persistora-*' -mtime +30 -delete` on the backup host.

## 5. Restore drill (monthly, and before the beta starts)

On a machine that holds the private key and the app image (a disposable test server is best):

```bash
scp backup-host:/srv/persistora/pilot-<firm>/persistora-<time>-daily.tar.gz.* .
sudo bash restore.sh persistora-<time>-daily.tar.gz.gpg     # decrypt, checksum, test instance, verify
```

It decrypts into a temporary directory, checks the archive against the checksum taken at backup
time, starts the app on a new volume with no network, and checks that every source file, result,
approval, staff account, export record and kept export file is present and unchanged
(`opscheck.py verify` counts equal the backup's inventory). Then sign in to the restored instance
as a test staff account and download a past export. Record the date and result in the pilot log.

The same flow without Docker, on fictional data, is what this repository rehearses:
`python scripts/beta_rehearsal.py restore`.

## 6. Upgrades

`sudo bash /opt/persistora/update.sh <tag>` as before: it backs up first, migrates, checks
`/ready` and a sample extraction, and rolls back automatically when no migration ran. This
release adds migration 0006 (staff accounts and sessions, export history, actors on review
events; additive). After it, a failed check stops the app and prints how to restore the
pre-deploy backup. `python scripts/beta_rehearsal.py upgrade` rehearses v0.1.0-beta.1 data
opened by this version.

The Phase 3 release adds migration **0007** (staff roles, client access, the client of each
export; additive). Existing staff become **approvers for every client**; nobody becomes owner
automatically. Right after `update.sh`, name the firm's owner and check:

```bash
docker compose exec persistora persistora-extract staff set-role dana@firm.example owner
docker compose exec persistora persistora-extract staff list --tenant <firm>   # role and clients
```

Set `PERSISTORA_SUPPORT_CONTACT` in `/opt/persistora/.env` if support is not the pilot contact.
`python scripts/beta_rehearsal.py upgrade --release 47c90dd` rehearses Phase 2 data (staff and
export history) opened by this version.

## 7. Measuring the Phase 2 gate

Per firm, two reconciled batches, timed both ways. Use the existing runner
([PILOT_BENCHMARK.md](PILOT_BENCHMARK.md)); nothing here estimates a result.

1. **Baseline (manual).** Before the firm uses the product, time a sample of at least 20 invoices
   keyed its usual way: from opening the invoice to the bill saved in the accounting system.
   Record `manual_seconds` per invoice in the timesheet
   (`python -m benchmarks.pilot --docs <batch dir> --timesheet <file>`).
2. **Assisted.** For each of the two batches, record `assisted_seconds` per invoice: from opening it
   in the batch to approving it. Record batch-level hands-on time separately in the notes column
   (upload, export, import, fixing anything the import refused), and divide it over the batch's
   invoices when comparing.
3. **Corrections.** Export the approved CSV of each batch and pass it as `--approved`: the runner
   reports the share of invoices where a reviewer changed a value, and checks approved values
   against the confirmed ones. The review history (per invoice) and export history (per batch)
   say who did it.
4. **Reconciliation.** `python -m benchmarks.reconcile` per batch (PILOT_BENCHMARK.md §5), then the
   import into the firm's test company with counts, totals and currencies compared (§6).
5. **Decision.** For each firm: median manual seconds per invoice (baseline) and median assisted
   seconds per invoice over both batches, including the batch overhead share. The gate is met when
   `1 − assisted / manual ≥ 0.30` for both firms, and both batches of both firms reconcile.
   Also report the runner's paired median over invoices timed both ways, and how many invoices
   each figure rests on. `python -m benchmarks.gate --plan phase2-gate.json --out result.json`
   does this arithmetic from the timesheets, overhead seconds, reconciliation reports and your
   import confirmation (plan format in `benchmarks/gate.py`); it says **pending** while anything
   is missing and never fills in a figure.

| Firm | Batch | Invoices | Reconciled | Import verified | Median manual s | Median assisted s | Reduction |
|---|---|---|---|---|---|---|---|
| Firm 1 | 1 | — | pending | pending | pending | pending | pending |
| Firm 1 | 2 | — | pending | pending | pending | pending | pending |
| Firm 2 | 1 | — | pending | pending | pending | pending | pending |
| Firm 2 | 2 | — | pending | pending | pending | pending | pending |

Fill this in only from measured results the firm agreed to share.
