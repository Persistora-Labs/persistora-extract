# Dedicated workspace setup checklist (operator)

One firm, one server. Tick every box before the firm's first upload. Commands are in
[PILOT_LAUNCH.md](../PILOT_LAUNCH.md) (provisioning, keys, retention, teardown),
[OPERATOR_CHECKLIST.md](../OPERATOR_CHECKLIST.md) (deploying the release) and
[HOSTED_BETA.md](../HOSTED_BETA.md) (staff, backups, restore drill); this list does not repeat them.
Provisioning a server costs money and creates DNS: both need the owner's approval first.

## 1. The server

- [ ] Owner approved the cost (about USD 24 a month) and the DNS name.
- [ ] Created from its own Terraform workspace `pilot-<firm>`; the plan created only
      `persistora-pilot-<firm>…` resources and changed nothing else.
- [ ] Runs the release under test: `/health` answers `0.1.0rc2` (or the tag the owner chose).
- [ ] `/ready`, `/`, `/sign-in/`, `/guide/` and `/v1/public-info` answer 200; a private browser
      window shows the sign-in page, and every workspace page asks to sign in.
- [ ] Not the shared hosted server (`extract.persistoralab.com`) and not the public sample site:
      no firm document is ever processed there.

## 2. Staff access

- [ ] Tenant named after the firm; the bootstrap key's tenant (`operator`) is separate.
- [ ] The firm's owner invited with `staff invite --role owner`; the link delivered through a
      password-manager share or a one-time link that expires within a day, the address sent
      separately. Never in plain e-mail or chat.
- [ ] The owner invites the bookkeeper on **Team** as **approver** (every client, or the pilot's
      client only). Each person has their own account: no shared logins.
- [ ] If the operator needs to see the batch for support: an account the firm's owner invites,
      used only with the firm's permission and removed at the end. Operator API keys labelled and
      revoked at the end (`keys list`, `keys revoke`).

## 3. Secure document intake

- [ ] The only way in is the bookkeeper's signed-in upload over HTTPS to this server.
- [ ] The firm has been told, in the kickoff and in writing: no invoices by e-mail, chat, file
      share, the public demo or any website form. Invoices that arrive another way are deleted
      unopened and the firm is told.
- [ ] `PERSISTORA_PILOT_CONTACT` / `PERSISTORA_SUPPORT_CONTACT` point to an address or page that
      does **not** accept file uploads.
- [ ] Nothing from the firm (documents, values, file names, the template, the profile file, the
      truth sheet, timings, reports) is kept in a repository, issue, ticket, chat or log. The
      pilot's private folder (for example `D:/pilot/<firm>/`) holds them, outside every git work tree.
- [ ] The firm's template is loaded as a profile file on the server
      (`PERSISTORA_EXPORT_PROFILES_FILE`, PILOT_LAUNCH.md §3), with an honest
      `compatibility_note` and no `verified_import`.

## 4. Retention and deletion

- [ ] `PERSISTORA_RETENTION_HOURS` set to the agreed period; the deletion date written in the
      permission and the one-page guide.
- [ ] Backups: timers installed with the off-host destination and the backup public key; one
      restore drill passed on this server (HOSTED_BETA.md §4–5). Off-host copies expire after
      30 days; Lightsail snapshots after 7.
- [ ] End of pilot planned: final export if wanted → delete the batches and client in the app →
      revoke keys → `terraform destroy` in `pilot-<firm>` → delete manual snapshots and our copies →
      written deletion record (date, what, by whom) sent to the firm.

## 5. Who owns pilot support

| Item | Answer |
|---|---|
| Pilot support owner (one named person) | |
| Stand-in when they are away | |
| Channel the firm uses (no attachments) | |
| Hours and first-response time promised | |
| Who may look inside the firm's workspace, and on whose permission | |
| Who runs `update.sh`, backups and the teardown | |
| Where incidents and interventions are logged (no values) | |

- [ ] The owner confirmed the commitments in this table and in
      [SUPPORT_AND_DATA.md](../SUPPORT_AND_DATA.md) (response time, data copy, 30-day backup expiry).

## 6. Last check before the firm's upload

- [ ] Upload, review, approve and export one **fictional** invoice (the guide's sample batch) as
      the operator account, with the firm's template selected; the file has the template's header.
      Then delete that batch.
- [ ] The scorecard dry run passes on the rehearsal (`python scripts/pilot_rehearsal.py`).
