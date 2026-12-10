# Launching a supervised pilot for one bookkeeping firm

The runbook for Phase 1 ([ROADMAP.md](../../ROADMAP.md#production-readiness-phase-gates)): one
invited firm processes 30 permissioned invoices on its own hosted deployment and imports the
approved bills into a test company without retyping.

For the first firm, start with the pilot kit in [first-pilot/](first-pilot/README.md): outreach,
kickoff and workspace checklists, the one-page guide and the 30-invoice scorecard.

It reuses what exists: the Lightsail Terraform in [deploy/aws-lightsail](../../deploy/aws-lightsail/README.md),
API keys per tenant, clients, batches, review, duplicate handling and the generic CSV.

## 0. The one value to supply: the pilot contact

`PERSISTORA_PILOT_CONTACT` is where every **Request a pilot** button points: an e-mail address
(opened as `mailto:` with a subject and the questions we need answered) or an `https://` form or
booking page. Nothing else needs a contact:

- The hosted home page reads it from its server (`GET /v1/public-info`).
- The GitHub Pages site sends **Request a pilot** to the hosted home page's pilot section
  (`https://extract.persistoralab.com/#request-pilot`), so the website needs no value of its own.
- While it is empty, the hosted home page says "Pilot requests are not open on this server yet"
  and the hero shows no pilot button.

Set it on the shared hosted server (the one the website links to):

```sh
ssh -i ~/.ssh/persistora-lightsail ubuntu@<static-ip>
sudo sh -c 'echo "PERSISTORA_PILOT_CONTACT=pilots@persistoralab.com" >> /opt/persistora/.env'   # your address
cd /opt/persistora && sudo docker compose up -d persistora
curl -s https://extract.persistoralab.com/v1/public-info      # "pilot_contact": "mailto:…"
```

The value is public by design. Use a role address or form, not a personal inbox.

## 1. Provision a dedicated pilot deployment

One firm, one server: its documents never share a disk, a database or a backup with another
firm or with the public demo. Use a separate **Terraform workspace** in the same directory, so
the live instance's state is never touched.

```sh
cd deploy/aws-lightsail
terraform workspace list                 # the live instance is in "default"
terraform workspace new pilot-<firm>     # new, empty state in terraform.tfstate.d/ (git-ignored)
cp terraform.tfvars.example pilot-<firm>.tfvars   # git-ignored (*.tfvars)
```

`pilot-<firm>.tfvars`:

```hcl
aws_profile       = "persistora"
region            = "us-east-2"                       # the account's home Region
name              = "persistora-pilot-<firm>"         # Lightsail names must not collide with the live instance
app_ref           = "<release tag that contains this change>"
domain            = "<firm>.pilot.persistoralab.com"  # or empty for <ip>.sslip.io
dns_zone          = "persistoralab.com"               # creates the A record; empty = do DNS yourself
api_tenant        = "operator"                        # the bootstrap key's tenant: yours, not the firm's
pilot_contact     = "pilots@persistoralab.com"
retention_hours   = 2160                              # 90 days, or what the pilot agreement says
ssh_allowed_cidrs = ["<your public IP>/32"]
budget_email      = "<your address>"
budget_usd        = 40
```

```sh
terraform workspace show                 # must print pilot-<firm> before every plan or apply
terraform plan -var-file=pilot-<firm>.tfvars -out pilot-<firm>.tfplan
terraform apply pilot-<firm>.tfplan
terraform output url
```

Before applying, read the plan: it must **create** resources named `persistora-pilot-<firm>…`
and change nothing else. A plan that replaces or destroys `persistora-extract` means you are in
the wrong workspace: stop. The cost is that of one instance (about USD 24 a month for
`medium_3_0`, plus snapshots). `pilot_contact` and `retention_hours` are read at first boot
only; on a running server edit `/opt/persistora/.env` and run `docker compose up -d persistora`.

After about 10 minutes, check it:

```sh
curl -s https://<firm>.pilot.persistoralab.com/ready         # "status": "ready"
curl -s https://<firm>.pilot.persistoralab.com/v1/public-info
```

Open the site in a private browser window: the home page leads with the bookkeeping workflow,
**Open your workspace** goes to the sign-in page, and every workspace page asks for a key.

## 2. Access for the firm

Access is by API key per tenant. Everyone holding a key of a tenant sees that tenant's whole
workspace: all its clients, batches, documents and exports. A key of another tenant sees none of
it (tested in `e2e/pilot-workflow.spec.ts` and `tests/integration/test_clients.py`).

- **Tenant:** one per firm, named after it (`acme-bookkeeping`). The bootstrap key's tenant
  (`operator`) is separate and sees nothing of the firm's work.
- **Staff accounts (from the hosted beta on):** invite the firm's owner
  (`persistora-extract staff invite --role owner`); the owner invites the others on the **Team**
  page as owner, approver or preparer, for every client or only some, and approvals and exports
  are recorded under each name. See [HOSTED_BETA.md](HOSTED_BETA.md) §2 and
  [ROLES_AND_ACCESS.md](../ROLES_AND_ACCESS.md). Keys below remain for the SDK, scripts and the
  operator, with access to every client.
- **Keys:** one per script or operator, labelled, so one can be revoked alone. Create them
  on the server; the key is printed once and only its hash is stored:

  ```sh
  cd /opt/persistora
  sudo docker compose exec persistora persistora-extract keys create --tenant acme-bookkeeping --name "Sam Rivera"
  sudo docker compose exec persistora persistora-extract keys list --tenant acme-bookkeeping
  sudo docker compose exec persistora persistora-extract keys revoke <key id>
  ```

- **You, during the supervised pilot:** create a key for yourself in the firm's tenant
  (`--name "operator: <your name>"`) to see what they see, and revoke it when the pilot ends.
- **Sharing a key:** put it straight into a shared password-manager item or a one-time secret
  link that expires within a day, and send the site address separately. Never send a key by
  e-mail, chat, ticket or in a document, and never paste it anywhere that keeps history. A key
  that may have been exposed is revoked and replaced, not "changed".
- **What the reviewer does:** open the site, choose **Open your workspace**, paste the key once
  (the browser keeps it until **Sign out**), and follow the five steps on the workspace home.
  On a shared computer they sign out when they finish.

Known limit for Phase 1: approvals record the reviewer name typed into the review screen, not
the key that made them. Named accounts and reviewer attribution are Phase 2.

## 3. Load the firm's import mapping

When the firm has sent its bill import template, write the profile file
([ACCOUNTING_IMPORT.md](ACCOUNTING_IMPORT.md#2-map-the-template-to-a-profile)), copy it to the
server outside the repository checkout, and point the app at it:

```sh
sudo install -m 0644 profiles.json /opt/persistora/profiles.json
# compose.yml mounts /data only; put the file in the data volume:
sudo docker compose cp /opt/persistora/profiles.json persistora:/data/profiles.json
sudo sh -c 'echo "PERSISTORA_EXPORT_PROFILES_FILE=/data/profiles.json" >> /opt/persistora/.env'
sudo docker compose up -d persistora
```

An invalid file stops the server at start with the reason; `/ready` then fails. Until the import
has been checked, the export box shows **Download generic CSV**.

## 4. Running the pilot

1. Agree the scope in writing: one client, about 30 supplier invoices the firm may share, who
   reviews, the retention period and the deletion date (below).
2. The reviewer adds the client (with its currency), creates a batch, uploads the files, and
   works the review queue: evidence, corrections, duplicates, account codes, approval.
3. Download the export and run the reconciliation and the test-company import
   ([ACCOUNTING_IMPORT.md](ACCOUNTING_IMPORT.md)).
4. Record the gate's numbers: bills approved, exported, imported; totals and tax per currency on
   both sides; fields corrected; minutes per invoice where timed.

## 5. The permissioned invoice benchmark

The same 30 invoices measure accuracy and review time, with the procedure in
[PILOT_BENCHMARK.md](PILOT_BENCHMARK.md). What the firm's permission must say:

- which invoices (client, period, count) and that the firm may share them for this purpose;
- that we process them on the pilot server and, for the benchmark, on one named machine;
- that the firm confirms the true values (the truth sheet) from the documents;
- how long documents, the truth sheet and results are kept, and when and how they are deleted;
- that only aggregate numbers the firm approves are published, never names or amounts.

Keep every file of it (documents, truth sheet, timesheet, results, profile file, permission)
outside every git repository, for example `D:/pilot/<firm>/`. The repository's `.gitignore`
also excludes `pilot-data/`. Nothing about the firm goes into commits, issues or logs.

## 6. Retention and deletion

| What | Where | How long | How it is deleted |
|---|---|---|---|
| Documents, page previews, results, reviews | Pilot server, data volume | Until deleted, or `PERSISTORA_RETENTION_HOURS` after upload | The reviewer deletes a batch (with its files, reviews and approvals) or a client in the app; retention deletes documents automatically; `terraform destroy` deletes all |
| Pre-deploy and manual backups | `/opt/persistora/backups` on the server | Last 5 pre-deploy backups | Deleted with the server, or `sudo rm` |
| Lightsail automatic snapshots | AWS | 7 days | Deleted with the instance; manual snapshots must be deleted by hand |
| Copies you took off the server | Your machine | As agreed | Delete them and record the date |
| Benchmark files | `D:/pilot/<firm>/` | As agreed | Delete and record the date |

Deleting in the app removes the data from the live database and storage at once; it stays in
backups and snapshots until those expire (at most 7 days for snapshots, 30 days for off-host
copies: [HOSTED_BETA.md](HOSTED_BETA.md) §4). Say so in the pilot agreement.

Retention deletes documents, previews, results and reviews, but the batch still lists each
file's **name** (shown as removed), and client and batch names stay until the reviewer deletes
the batch or client. File names often contain supplier names: delete the batches at the end of
the pilot, or tear the server down.

**End of the pilot:** revoke every key (`keys list`, `keys revoke`), take a final export if the
firm wants one, then remove the server:

```sh
cd deploy/aws-lightsail
terraform workspace select pilot-<firm>
terraform workspace show                                  # pilot-<firm>, nothing else
terraform plan -destroy -var-file=pilot-<firm>.tfvars     # only persistora-pilot-<firm>… resources
terraform destroy -var-file=pilot-<firm>.tfvars
terraform workspace select default
```

Delete manual snapshots and off-server copies, then write the deletion record: date, what was
deleted, by whom. The DNS record goes with `terraform destroy` when Terraform created it.

## 7. Checklist before the firm's first upload

- [ ] `PERSISTORA_PILOT_CONTACT` set on the shared hosted server; **Request a pilot** opens it.
- [ ] A release tag containing this change; the shared hosted server updated to it with
      `update.sh` (the hosted UI is behind the repository until then: `/sign-in/` and
      `/v1/public-info` answer 404). Merging to `main` deploys the website at once, and its
      **Open your workspace** and **Request a pilot** buttons point at the hosted server: update
      the hosted server right after the merge.
- [ ] Pilot deployment created from its own workspace; `/ready` is ready; home page, sign-in and
      workspace pages checked in a private window.
- [ ] Retention period set and written into the pilot agreement, with the deletion date.
- [ ] Firm tenant created; the firm's owner invited (`staff invite --role owner`), the link shared through a password manager or one-time link; the owner has the [firm onboarding guide](FIRM_ONBOARDING.md).
- [ ] `PERSISTORA_SUPPORT_CONTACT` (or the pilot contact) set; the guide's support section shows it. Support commitments confirmed ([SUPPORT_AND_DATA.md](SUPPORT_AND_DATA.md)).
- [ ] Operations timers installed with an off-host destination and the backup public key (HOSTED_BETA.md §4); a restore drill passed (§5).
- [ ] The firm's accounting product, plan and region known; its bill import template received;
      a test company available ([ACCOUNTING_IMPORT.md](ACCOUNTING_IMPORT.md#1-what-to-ask-the-firm-for)).
- [ ] Written permission for the 30 invoices; pilot folder outside git.
- [ ] A backup taken and a restore tested on the pilot server ([deploy README](../../deploy/aws-lightsail/README.md#backups-and-restore)).
