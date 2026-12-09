# Persistora Extract on AWS Lightsail (Terraform)

One `terraform apply` creates a hosted Persistora Extract: a Lightsail server that builds the app from
this repository and serves it over HTTPS (Caddy, Let's Encrypt), with authentication on.

| Resource | What it is | Cost (us-east-1) |
|---|---|---|
| `aws_lightsail_instance` | Ubuntu 24.04, `medium_3_0` = 4 GB RAM, 2 vCPU, 80 GB disk | USD 24/month |
| Automatic snapshots (add-on) | Daily, kept 7 days | about USD 5/month |
| `aws_lightsail_static_ip` | Fixed public IPv4 | free while attached |
| `aws_lightsail_instance_public_ports` | Firewall: 80, 443 (TCP+UDP); 22 only from `ssh_allowed_cidrs` and Lightsail browser SSH | free |
| `aws_lightsail_key_pair` | Your SSH public key | free |
| `aws_budgets_budget` (optional) | Cost alert email at 80 % forecast / 100 % actual | free |
| `random_password` | The bootstrap API key (Terraform state only) | – |

Port 8000 is never published: only Caddy reaches the app, which therefore trusts Caddy's
`X-Forwarded-For` so rate limits count real client addresses.

A dedicated deployment for one pilot firm uses the same files in its own Terraform workspace:
see [docs/pilot/PILOT_LAUNCH.md](../../docs/pilot/PILOT_LAUNCH.md). `pilot_contact`
(`PERSISTORA_PILOT_CONTACT`, the **Request a pilot** link) and `retention_hours` are read at
first boot only; on a running server, edit `/opt/persistora/.env` and run
`docker compose up -d persistora`.

## Requirements

- Terraform ≥ 1.6 and the AWS CLI, with a profile (default `persistora`) that may use Lightsail.
  If the account belongs to an AWS Organization, its service control policies must allow
  `lightsail:*` (and `budgets:*` for the alert).
- Accounts made with **Sign up for AWS (new)** ("projects") may create resources only in their
  home Region, picked from the contact address (us-east-2, eu-north-1 or ap-southeast-2; see AWS
  Settings → Project → Overview → Additional Info). Set `region` to it: us-east-1 and us-west-2 only
  allow a few read-only calls there.
- An SSH key pair at `~/.ssh/persistora-lightsail` (`ssh-keygen -t ed25519 -f ~/.ssh/persistora-lightsail`).

## Deploy

```sh
cd deploy/aws-lightsail
cp terraform.tfvars.example terraform.tfvars   # optional: your IP for SSH, domain, budget email
terraform init
terraform plan -out deploy.tfplan
terraform apply deploy.tfplan
terraform output url
terraform output -raw api_key                  # enter on the site's Settings page (tenant: admin)
```

The first boot builds the image on the server and takes about 10 minutes. Progress:
`ssh … sudo tail -f /var/log/persistora-bootstrap.log`.

Without `domain`, the site is `https://<static-ip-with-dashes>.sslip.io` (no DNS needed).

### Custom domain

```hcl
domain   = "extract.example.com"
dns_zone = "example.com"   # Route 53 hosted zone; leave empty if DNS is elsewhere
```

`terraform apply` then creates the A record in Route 53 (with `dns_zone`) and, over SSH, updates
`SITE_ADDRESS` and `PERSISTORA_ALLOWED_HOSTS` in `/opt/persistora/.env` and restarts the containers;
Caddy fetches the certificate for the new name. The sslip.io name keeps working. DNS elsewhere: leave
`dns_zone` empty and point an A record for `domain` at `terraform output static_ip` first. The SSH step
needs the address you run Terraform from in `ssh_allowed_cidrs`.

## Deploy a new version

The instance ignores changes to its first-boot script on purpose: replacing the server would lose
its data. New app versions are built in place:

```sh
ssh -i ~/.ssh/persistora-lightsail ubuntu@<static-ip> sudo /opt/persistora/update.sh v0.1.0-beta.2
```

`update.sh` reports success only when the new version has passed two checks:

1. `/ready` answers 200 within `READY_TIMEOUT` seconds (default 180). `/ready` fails while any
   worker thread is dead or stalled, not only when all of them are (see Monitoring).
2. A sample extraction passes (`opscheck.py smoke`, at most `SMOKE_TIMEOUT` seconds, default 300).
   The bundled fictional invoice is uploaded under a disposable tenant with a key created only for
   this check. The result must have invoice number A70786, total 3273.58 and a valid schema. The
   document is then deleted and the key revoked. No customer document is read, and no key is
   printed.

Before it switches versions, the script:

- checks for at least `MIN_FREE_MB` (default 3072) free on disk;
- resolves the ref, refusing unknown ones with "Nothing was changed";
- builds the new image while the old version keeps serving;
- tags the running image `persistora-extract:previous`;
- stops the app and writes a consistent backup to `/opt/persistora/backups` (see
  [Backups and restore](#backups-and-restore)). The last `KEEP_BACKUPS` (5) pre-deploy backups
  are kept.

If the build fails, nothing changes.

Exit codes:

| Exit | Meaning | State afterwards |
|---|---|---|
| 0 | Deployed; both checks passed | New version running |
| 1 | Not deployed. Either the preflight or the build failed, or a check failed and the database revision was unchanged | Previous version running. After a failed check it has been rolled back automatically: the `:previous` image retagged, `src/` checked out at the old commit, and `/ready` checked again |
| 2 | A check failed and the new version had migrated the database (its Alembic revision changed) | App stopped. The previous image is not started on a database it may not understand. The output prints the exact restore command |

The recovery printed for exit 2 is:

```sh
sudo bash /opt/persistora/src/deploy/aws-lightsail/server/restore.sh /opt/persistora/backups/persistora-<time>-pre-<ref>.tar.gz \
     --live --yes-replace-live-data --image persistora-extract:previous
sudo git -C /opt/persistora/src checkout --force --detach <old commit>
```

This brings back the data exactly as it was before the deploy, running on the previous image. The
alternative is to fix forward with `update.sh <fixed ref>`. The failure output includes the
`/ready` body and the app's last 30 log lines. It never includes `.env`, keys or document content.

To roll back by hand after a deploy that succeeded (same rules: only if no migration ran, or after
restoring the pre-deploy backup):

```sh
sudo docker tag persistora-extract:previous persistora-extract:deployed
sudo git -C /opt/persistora/src checkout --force --detach <previous commit from deploy-history>
cd /opt/persistora && sudo docker compose up -d persistora
```

`/opt/persistora/deploy-history` lists every deploy, failure and rollback. Data lives in the
`persistora_persistora-data` volume.

### One-time: install the new update.sh

A server created from v0.1.0-beta.1 still has the first `update.sh`, which reports success after
`docker compose up` without these checks. Install the new script from the release you are deploying
before you run it:

```sh
sudo git -C /opt/persistora/src fetch --quiet --tags origin
sudo git -C /opt/persistora/src show v0.1.0-beta.2:deploy/aws-lightsail/server/update.sh | sudo tee /opt/persistora/update.sh >/dev/null
sudo /opt/persistora/update.sh v0.1.0-beta.2
```

After that, `update.sh` prints a note whenever a release ships a different version of itself.

## Backups and restore

`offsite.sh` encrypts an archive to your public GnuPG key and copies it off the server
(`OFFSITE_DEST`: a directory or `user@host:/path`); `restore.sh ARCHIVE.gpg` decrypts it with the
private key on the machine you restore on. The server never holds the private key.

```sh
sudo bash /opt/persistora/src/deploy/aws-lightsail/server/backup.sh --label weekly
```

The app is stopped for the copy, so the SQLite database and the stored files match, and then
started again. Downtime is seconds for a small volume. The script writes three files to
`/opt/persistora/backups` (mode 0700, files 0600):

- `persistora-<UTC time>-<label>.tar.gz`: the whole data volume. It contains documents, so keep it
  as private as they are.
- a `.sha256` checksum.
- an `.inventory`: the database revision and counts of documents, extractions, approvals, review
  events, clients and batches. It has no names or values.

The API key (`.env`) is not in the backup. Keep it in Terraform state.

Keep copies off the server. The Lightsail automatic snapshots cover the whole disk once a day. For
a known-good point between them, copy archives to your machine:

```sh
scp -i ~/.ssh/persistora-lightsail 'ubuntu@<static-ip>:/opt/persistora/backups/persistora-*' ./backups/
```

The `scp` needs `sudo chmod` on the files first, or `sudo cp` them to the ubuntu user's home.

**Test a restore** after each backup you rely on:

```sh
sudo bash /opt/persistora/src/deploy/aws-lightsail/server/restore.sh /opt/persistora/backups/persistora-<time>-weekly.tar.gz
```

This restores into a fresh, disposable test instance on the same server. It uses a new Docker
volume and a container with no network and a read-only root, and never touches the live data. The
script then:

1. checks the archive against its checksum;
2. starts the app on the restored data and waits for `/ready`;
3. runs `opscheck.py verify`, which checks that every source file is present with its original
   SHA-256, that every finished extraction's result and every approval is readable, and that the
   counts equal the backup's inventory.

The test instance is removed afterwards; `--keep` leaves it for a look. On a fresh Lightsail
instance (for example one created from a snapshot, or a new `terraform apply` in a test workspace),
copy the archive, its `.sha256` and its `.inventory` to `/opt/persistora/backups` and run the same
command.

**Replace the live data** (recovery):

```sh
sudo bash /opt/persistora/src/deploy/aws-lightsail/server/restore.sh ARCHIVE --live --yes-replace-live-data [--image persistora-extract:previous]
```

The current live data is backed up first (label `pre-restore`). After the restore the script waits
for `/ready` and runs the same verification.

## Monitoring

For a pilot server, install the timers once: a daily backup with an encrypted off-host copy, and a
health check every 5 minutes covering the worker, queue age, stuck jobs, disk space, backup age
and off-host copy age (`healthcheck.sh`, optional dead man's switch ping). Settings and the
restore drill: [docs/pilot/HOSTED_BETA.md](../../docs/pilot/HOSTED_BETA.md) §4–5.

```sh
sudo bash /opt/persistora/src/deploy/aws-lightsail/server/install-ops.sh
sudo bash /opt/persistora/src/deploy/aws-lightsail/server/healthcheck.sh   # one check, by hand
```

The server has two endpoints for checks:

- **`/ready`** (no key) answers 503 unless the database, the storage and every worker thread are
  healthy. `checks.worker_threads` shows:
  - `job_threads` and `job_threads_alive`;
  - `job_threads_stalled`: no loop for longer than the job timeout plus a minute;
  - whether the `maintenance` thread is alive.

  A server whose job threads died while the maintenance thread kept running used to report ready;
  it no longer does. Point an uptime monitor (Lightsail, UptimeRobot) at
  `https://<site>/ready`.
- **`/metrics`** (Prometheus, needs an API key) has the counters for alerts:

  | Detect | PromQL |
  |---|---|
  | Jobs stalled: uploads arrive but nothing finishes | `increase(persistora_documents_uploaded_total[30m]) > 0 and increase(persistora_extractions_total[30m]) == 0` |
  | Jobs failing | `increase(persistora_extractions_total{status="failed"}[1h]) > 0` |
  | Slow extractions | `histogram_quantile(0.95, rate(persistora_extraction_duration_seconds_bucket[1h])) > 60` |
  | Server errors | `increase(persistora_http_requests_total{status=~"5.."}[15m]) > 0` |

There is no disk or queue-depth metric. Both are checked by `opscheck.py status`, run inside the
container. It reports:

- queued and running jobs;
- the age of the oldest queued job (stalled above `STATUS_MAX_QUEUE_AGE`, default 900 s);
- running jobs whose heartbeat stopped;
- free space on the data volume (low below `STATUS_MIN_FREE_MB` 2048 or
  `STATUS_MIN_FREE_PERCENT` 10).

It exits 1 when there is a problem. Run it from cron and send yourself the failures:

```cron
*/10 * * * * root cd /opt/persistora && docker compose exec -T persistora python - status < src/deploy/aws-lightsail/server/opscheck.py > /var/log/persistora-status.json || logger -t persistora "status check failed: $(cat /var/log/persistora-status.json)"
```

The output has counts and sizes only. A full disk also stops `update.sh` before it changes
anything. To free space, run `docker image prune` and remove old files in `/opt/persistora/backups`
after copying them off.

## Layout

```
versions.tf, variables.tf, main.tf, outputs.tf   Terraform
templates/bootstrap.sh.tftpl                     first-boot script (Lightsail user data)
server/compose.yml, server/Caddyfile             what runs on the server (/opt/persistora)
server/update.sh                                 build, back up, switch, check (/ready + sample extraction), roll back
server/backup.sh, server/restore.sh              consistent backup; restore into a test instance or the live volume
server/opscheck.py                               checks run inside the app container: revision, smoke, verify, status
```

## State and secrets

State is local (`terraform.tfstate`, git-ignored) and contains the API key: keep a private backup,
or move it to an S3 backend before several people run this. The API key also reaches the server
through Lightsail user data.

## Remove everything

```sh
terraform destroy
```

This deletes the server, its data and the static IP. Automatic snapshots are deleted with the
instance; take a manual snapshot first if you want to keep the data.
