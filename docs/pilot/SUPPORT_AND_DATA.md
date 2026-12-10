# Support, data copies and account closure (operator)

What the operator does when a firm reports a wrong value, asks for its data, or closes its account.
The customer-facing promises are on the guide (`/guide/#support`) and in
[FIRM_ONBOARDING.md](FIRM_ONBOARDING.md); this page is how they are kept. Commands run on the
firm's server (`docker compose exec persistora …`); never paste a firm's values into tickets,
commits or chat.

**Before the first firm:** set `PERSISTORA_SUPPORT_CONTACT` (an e-mail or https address; it is
shown on the guide and the home page, and falls back to `PERSISTORA_PILOT_CONTACT`), and confirm
the commitments below with the owner of the service: response time, the date a data copy is sent,
and the 30-day backup expiry. Until confirmed they are **not** promised in writing beyond what the
guide says.

## 1. An incorrect extraction

The firm sends: batch name, file name, field, and the right value. The reviewer has already
corrected it, so their export is right; this report is to improve the extractor.

1. Acknowledge, and log it in the pilot log: date, firm, batch, file, field. No values.
2. Ask for written permission to look at that invoice in their workspace. Without it, stop here
   and log the field only.
3. With permission, open the invoice signed in as an operator account the firm's owner invited (or
   read it with the operator's API key): the review screen shows the extracted value, the
   correction and the evidence box.
4. Classify it: value on the page but not read (label wording, layout), read from the wrong place
   (supplier versus customer), OCR misread (scan quality), or a value the invoice does not print.
5. If it is a pattern, reproduce it with a **fictional** invoice of the same layout in
   `tests/fixtures/` and fix it in the repository. Never commit the firm's document or values.
6. Reply with what was found and whether a fix is planned. Corrected values already in the
   workspace are not changed by a fix.

## 2. A copy of the firm's data

Self-service covers the exports (Export history → **Download again**) and each approved invoice
(review screen → CSV or JSON). For a complete copy:

1. The request comes from the firm's owner (check `staff list --tenant <firm>`, role `owner`).
2. Take a consistent backup: `sudo systemctl start persistora-backup.service`, or
   `update.sh`'s pre-deploy archive. On a server shared by several firms, export only that
   tenant's data: its batch exports through the API with the firm's key, and its source files
   from `files/<tenant>/` in the data volume.
3. Encrypt the copy for the firm (a password they receive by a second channel) and share it as a
   time-limited download link. Log date, size, and who received it.
4. Delete the operator's working copy and log the deletion date.

## 3. Account closure

1. The owner asks in writing. Confirm in writing and agree the closure date.
2. Offer a final copy (§2) and send it before deleting.
3. On the closure date:
   - disable every staff account (`staff disable`) and revoke every key (`keys list`,
     `keys revoke`);
   - on a dedicated firm server, remove it as in [PILOT_LAUNCH.md](PILOT_LAUNCH.md#6-retention-and-deletion)
     (`terraform destroy` in the firm's workspace); on a shared server, delete the firm's clients
     and batches in the app (with their files, reviews and approvals);
   - delete manual snapshots and every off-server copy you hold.
4. Off-host backup copies: the firm's data remains in encrypted copies made before the closure.
   Prune off-host copies older than 30 days on the backup destination (this runbook provisions
   none, so it is the operator's job; a daily `find <dest> -name 'persistora-*.gpg' -mtime +30
   -delete` on the backup host is enough). Lightsail automatic snapshots expire after 7 days.
5. Write the deletion record (date, what was deleted, by whom) and confirm the date to the owner,
   noting that backup copies expire within 30 days.

## 4. Who to contact for what

| The firm needs | Who acts |
|---|---|
| A new invitation link, a role or client change | The firm's owner, on **Team** |
| A new owner (the owner left or lost access) | Operator: `staff set-role <email> owner` after the firm confirms in writing |
| A wrong value, a data copy, closure | Operator, through `PERSISTORA_SUPPORT_CONTACT` |
| Pricing | Owner of the service ("Contact us"; no self-service plan) |
