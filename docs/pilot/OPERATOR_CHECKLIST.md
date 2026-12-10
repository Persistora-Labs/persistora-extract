# Operator checklist: deploying v0.1.0-rc.2 to a hosted pilot server

For one Lightsail pilot server created from `deploy/aws-lightsail` (the app in Docker,
`/opt/persistora`). Every command was rehearsed on fictional data (see
[RELEASE_CHECKLIST.md](RELEASE_CHECKLIST.md) § Release rehearsal); the Docker and Lightsail steps
themselves have not run on this release yet. Leave DNS, billing and the firm's data alone; no
step here needs them.

## Before

- [ ] The tag `v0.1.0-rc.2` exists, and the **Release** workflow for it passed (it runs the
      tests, builds the wheel and checks that the wheel serves the UI).
- [ ] CI is green on the tagged commit, including `postgres` and `docker`.
- [ ] Nobody at the firm is mid-batch: the upgrade stops the app for about a minute.
- [ ] Note the running version: `curl -s https://<host>/health` (today `0.1.0b1`).

## One time: the new update.sh

A server created from v0.1.0-beta.1 still runs the first `update.sh`, which takes no backup
and never rolls back. Install the new one from the tag before deploying:

```sh
sudo git -C /opt/persistora/src fetch --quiet --tags origin
sudo git -C /opt/persistora/src show v0.1.0-rc.2:deploy/aws-lightsail/server/update.sh | sudo tee /opt/persistora/update.sh >/dev/null
```

## Deploy

```sh
sudo /opt/persistora/update.sh v0.1.0-rc.2
```

It checks free disk, builds the image, keeps the running one as `persistora-extract:previous`,
takes a pre-deploy backup in `/opt/persistora/backups`, starts the new version (migrations
`0006` and `0007` run at start), and waits for `/ready` and a sample extraction.

| Exit | Meaning | Do |
|---|---|---|
| 0 | Deployed and checked | The steps under *After* |
| 1 | Not deployed, or rolled back automatically (no migration ran) | Read the printed reason; the previous version is running |
| 2 | A check failed **after** a migration; the app is stopped | *Recovery* below, with the command it printed |

## After (within 10 minutes)

```sh
cd /opt/persistora
sudo docker compose exec persistora persistora-extract staff list --tenant <firm>
sudo docker compose exec persistora persistora-extract staff set-role <owner-email> owner
```

After `0007` every existing staff account is an approver with every client, and nobody is an
owner until this `set-role`. A firm with no staff accounts yet gets its owner invited instead:
`staff invite --tenant <firm> --email <owner-email> --name "<name>" --role owner` (send the
printed link privately; it expires).

Smoke checks, from your own machine (read-only):

- [ ] `curl -s https://<host>/health` answers `{"status":"ok","version":"0.1.0rc2"}`.
- [ ] `curl -s https://<host>/ready` answers `"status":"ready"` with database, storage and worker true.
- [ ] `https://<host>/`, `/sign-in/`, `/guide/` and `/v1/public-info` answer 200.
- [ ] The owner signs in, opens **Team** and sees every account with its role and clients.
- [ ] The owner opens a batch exported before the upgrade and downloads its past export from
      **Export history** (the same file as before).
- [ ] On the server: `sudo bash /opt/persistora/src/deploy/aws-lightsail/server/healthcheck.sh` passes.

## Rollback trigger

Roll back (restore the pre-deploy backup) when, within the first day and before the firm has
approved or exported anything on the new version:

- `update.sh` exits 2, or the rollback in exit 1 does not become ready;
- `/ready` stays failed for more than 5 minutes after a restart;
- staff cannot sign in, or an account sees a client it was not given;
- a past export downloads differently from the file the firm already has;
- the sample extraction or a fictional test batch does not finish.

Once the firm has approved or exported on the new version, a restore would lose that work: fix
forward with `update.sh <fixed ref>` instead, unless the data itself is wrong.

## Recovery

The previous version cannot run on a migrated database, so a rollback always restores the
pre-deploy backup (the command `update.sh` printed, with the real file name):

```sh
sudo bash /opt/persistora/src/deploy/aws-lightsail/server/restore.sh /opt/persistora/backups/persistora-<time>-pre-v0.1.0-rc.2.tar.gz \
     --live --yes-replace-live-data --image persistora-extract:previous
sudo git -C /opt/persistora/src checkout --force --detach <old commit from /opt/persistora/deploy-history>
curl -s https://<host>/health     # back on 0.1.0b1
```

`restore.sh --live` checks the archive's checksum, backs up the current (migrated) data first
(label `pre-restore`), replaces the data volume, starts the given image and checks the counts
against the backup's inventory (`opscheck.py verify`). Rehearsed locally on fictional
data with the release wheels: see the measured time in RELEASE_CHECKLIST.md. Tell the firm what
was lost: anything written after the pre-deploy backup.

Record the deploy, the result and any manual step in the pilot log.
