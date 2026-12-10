import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";

import { expect, request as apiRequest, test, type Browser, type Page } from "@playwright/test";

import { FIXTURES } from "./support";

// Phase 3 release acceptance, in clean browsers, with fictional invoices only. The steps follow the
// bookkeeper guide (/guide/): the operator invites the firm's owner (the only command-line step);
// the owner adds two clients and invites a preparer limited to one of them and an approver from
// the Team page; an expired invitation is recovered by the owner; the preparer uploads the sample
// batch, checks the evidence and enters a missed tax but cannot approve or export; the approver
// approves and exports; the export holds only the approved bills; the file downloads again
// exactly. The preparer never sees the other client.
//
// Server: the authentication-on webServer in playwright.config.ts, shared with the other specs. The
// firm is a new tenant on every run, as a newly invited firm is: its checklist starts empty.

const AUTH_URL = process.env.E2E_AUTH_URL!;
const PYTHON = process.env.E2E_PYTHON!;
const DATA_DIR = process.env.E2E_AUTH_DATA_DIR!;
const ACCEPTANCE = path.join(FIXTURES, "acceptance");
// The sample batch of the guide (apps/web/public/samples/batch, scripts/build_sample_batch.py).
const SAMPLE = [
  "01_larkspur-print_LPP-2041.pdf",
  "02_harborpine_HPS-2048.pdf",
  "03_kestrel-eng_KE-2055.pdf",
  "04_bramblewood_BWC-2062.pdf",
  "06_ashgrove-electric_AEC-2083.pdf",
  "08_larkspur-print_LPP-2042.pdf",
];
const MISSED_TAX = "08_larkspur-print_LPP-2042.pdf";
const READ_IN_FULL = "02_harborpine_HPS-2048.pdf";
const RUN = Date.now();
const FIRM = `firm-c-${RUN}`;
const PASSWORD = "fictional phase three passphrase";
const OLIVIA = { email: `olivia.${RUN}@firm-c.example.test`, name: "Olivia Owner" };
const PAT = { email: `pat.${RUN}@firm-c.example.test`, name: "Pat Preparer" };
const ARI = { email: `ari.${RUN}@firm-c.example.test`, name: "Ari Approver" };
const LATE = { email: `late.${RUN}@firm-c.example.test`, name: "Lou Late" };
const BAKERY = `Juniper Street Bakery ${RUN}`;
const DENTAL = `Harbor Dental ${RUN}`;

function cli(...args: string[]): string {
  return execFileSync(PYTHON, ["-m", "persistora_extract.cli", ...args], {
    env: { ...process.env, PERSISTORA_DATA_DIR: DATA_DIR },
    encoding: "utf8",
    stdio: ["ignore", "pipe", "pipe"],
  });
}

/** Let an invitation run out (what seven days would do), directly in the test server's database. */
function expireInvitation(email: string) {
  execFileSync(
    PYTHON,
    [
      "-c",
      "import sys\nfrom datetime import timedelta\nfrom sqlalchemy import update\n" +
        "from persistora_extract.config import get_settings\nfrom persistora_extract.db import StaffAccount, make_engine, make_session_factory, utcnow\n" +
        "S = make_session_factory(make_engine(get_settings().resolved_database_url))\n" +
        "with S() as s:\n    s.execute(update(StaffAccount).where(StaffAccount.email == sys.argv[1]).values(invite_expires_at=utcnow() - timedelta(minutes=1)))\n    s.commit()\n",
      email,
    ],
    { env: { ...process.env, PERSISTORA_DATA_DIR: DATA_DIR }, stdio: ["ignore", "pipe", "pipe"] },
  );
}

async function freshPage(browser: Browser): Promise<Page> {
  const context = await browser.newContext({ baseURL: AUTH_URL, storageState: undefined, acceptDownloads: true });
  const page = await context.newPage();
  return page;
}

async function accept(page: Page, link: string, who: { email: string; name: string }, role: string) {
  await page.goto(link);
  await expect(page.getByTestId("invite-for")).toContainText(who.email);
  await expect(page.getByTestId("invite-role")).toHaveText(role);
  await page.getByTestId("invite-password").fill(PASSWORD);
  await page.getByTestId("invite-confirm").fill(PASSWORD);
  await page.getByTestId("invite-submit").click();
  await expect(page).toHaveURL(/\/batches\/$/);
  await expect(page.getByTestId("nav-identity")).toHaveText(`${who.name} · ${role}`);
}

/** The owner invites on the Team page and copies the link shown once. */
async function teamInvite(owner: Page, who: { email: string; name: string }, role: string, clients: string[] | null): Promise<string> {
  await owner.goto("/team/");
  await owner.getByTestId("invite-name").fill(who.name);
  await owner.getByTestId("invite-email").fill(who.email);
  await owner.getByTestId("invite-role").selectOption(role);
  if (clients) {
    await owner.getByTestId("invite-clients-some").check();
    for (const c of clients) await owner.locator(`[data-testid=invite-clients-client][data-client="${c}"]`).check();
  }
  await owner.getByTestId("invite-submit-team").click();
  const url = owner.getByTestId("invitation-url");
  await expect(url).toHaveValue(/\/invite\/#token=pinv_/);
  const link = await url.inputValue();
  await owner.getByRole("button", { name: "Done" }).click();
  return link;
}

async function csvOf(page: Page, click: () => Promise<void>): Promise<string> {
  const [download] = await Promise.all([page.waitForEvent("download"), click()]);
  return fs.readFileSync(await download.path(), "utf8");
}

const item = (p: Page, name: string) => p.locator(`[data-testid=batch-item][data-filename="${name}"]`);

test("Phase 3 acceptance: owner onboarding, team roles and client access, expired invitation, preparer and approver, export of approved bills only", async ({
  browser,
}) => {
  test.setTimeout(240_000);
  const pageErrors: string[] = [];

  // 1. The operator's one step: the owner's invitation.
  const ownerLink = cli("staff", "invite", "--tenant", FIRM, "--email", OLIVIA.email, "--name", OLIVIA.name, "--role", "owner", "--base-url", AUTH_URL)
    .trim()
    .split(/\r?\n/)
    .pop()!;

  // 2. The owner signs up and sees the getting-started checklist and the Team page.
  const olivia = await freshPage(browser);
  olivia.on("pageerror", (e) => pageErrors.push(e.message));
  await accept(olivia, ownerLink, OLIVIA, "Owner");
  await expect(olivia.getByTestId("getting-started")).toBeVisible();
  await expect(olivia.getByTestId("getting-started-invite_team")).toHaveAttribute("data-done", "false");
  await expect(olivia.getByRole("navigation", { name: "Workspace" }).getByRole("link", { name: "Team" })).toBeVisible();

  // 3. Two clients.
  for (const [i, name] of [BAKERY, DENTAL].entries()) {
    await olivia.goto("/clients/");
    await olivia.getByTestId("client-name").fill(name);
    await olivia.getByTestId("create-client").click();
    await expect(olivia).toHaveURL(/\/clients\/\?id=cli_/);
    // The new-batch form preselects the firm's only client; with two it guesses nothing.
    await olivia.goto("/batches/");
    const pick = olivia.getByTestId("batch-client");
    await expect(pick.locator("option")).toHaveCount(i + 2);
    if (i === 0) await expect(pick.locator("option:checked")).toHaveText(BAKERY);
    else await expect(pick).toHaveValue("");
  }

  // 4. The team: a preparer for the bakery only, an approver, and someone who is late.
  const patLink = await teamInvite(olivia, PAT, "preparer", [BAKERY]);
  const ariLink = await teamInvite(olivia, ARI, "approver", null);
  const lateLink = await teamInvite(olivia, LATE, "preparer", null);
  const member = (email: string) => olivia.locator(`[data-testid=team-member][data-email="${email}"]`);
  await expect(member(PAT.email).getByTestId("team-role")).toHaveText("Preparer");
  await expect(member(PAT.email).getByTestId("team-clients")).toHaveText(BAKERY);
  await expect(member(PAT.email).getByTestId("team-state")).toHaveText("Invited");

  // 5. An expired invitation: the person is told what to do, the owner makes a new link.
  expireInvitation(LATE.email);
  const late = await freshPage(browser);
  await late.goto(lateLink);
  await expect(late.getByTestId("invite").getByRole("alert")).toContainText("expired");
  await expect(late.getByTestId("invite-recovery")).toContainText("owner");
  await olivia.reload();
  await expect(member(LATE.email).getByTestId("team-state")).toHaveText("Invitation expired");
  await member(LATE.email).getByTestId("team-new-link").click();
  const newLateLink = await olivia.getByTestId("invitation-url").inputValue();
  await olivia.getByRole("button", { name: "Done" }).click();
  await accept(late, newLateLink, LATE, "Preparer");
  await late.context().close();

  // 6. The preparer: only the bakery, uploads the sample batch, enters the missed tax.
  const pat = await freshPage(browser);
  pat.on("pageerror", (e) => pageErrors.push(e.message));
  await accept(pat, patLink, PAT, "Preparer");
  await pat.goto("/clients/");
  await expect(pat.getByTestId("client-row")).toHaveCount(1);
  await expect(pat.getByTestId("client-row")).toContainText(BAKERY);
  await expect(pat.getByTestId("client-form")).toHaveCount(0);
  await pat.getByTestId("client-row").click();
  await pat.getByTestId("client-batch-name").fill("November bills");
  await pat.getByTestId("create-client-batch").click();
  await expect(pat).toHaveURL(/\/batches\/\?id=bat_/);
  const batchId = new URL(pat.url()).searchParams.get("id")!;
  await pat.getByTestId("batch-file-input").setInputFiles(SAMPLE.map((f) => path.join(ACCEPTANCE, f)));
  await expect(pat.getByTestId("count-files")).toHaveText(`${SAMPLE.length} files`);
  await expect(pat.locator("[data-testid=batch-item][data-state=processing]")).toHaveCount(0, { timeout: 120_000 });
  await expect(pat.locator("[data-testid=batch-item][data-state=failed]")).toHaveCount(0);
  await expect(pat.getByTestId("export-not-allowed")).toBeVisible();
  await expect(pat.getByTestId("download-batch-csv")).toHaveCount(0);

  await item(pat, MISSED_TAX).getByTestId("review-item").click();
  await expect(pat).toHaveURL(/\/review\/\?id=ext_/);
  const missedId = new URL(pat.url()).searchParams.get("id")!;
  await pat.getByTestId("review-field-tax").click();
  await expect(pat.getByTestId("page-image")).toBeVisible(); // the evidence: the page itself
  await pat.getByLabel("Tax", { exact: true }).fill("55.68");
  await pat.getByTestId("save-review").click();
  await expect(pat.getByTestId("review-message")).toContainText("Saved 1 correction");
  await expect(pat.getByTestId("review-history")).toContainText(`${PAT.name}changed Tax`);
  await expect(pat.getByTestId("approve")).toHaveCount(0);
  await expect(pat.getByTestId("approve-not-allowed")).toContainText("approver");
  await expect(pat.getByTestId("download-approved")).toHaveCount(0);

  // The other client does not exist for the preparer, in the UI or the API.
  const dentalId = await olivia.evaluate(async (name) => {
    const r = await fetch("/v1/clients", { headers: { Authorization: `Bearer ${localStorage.getItem("persistora.apiKey")}` } });
    return ((await r.json()).data as { id: string; name: string }[]).find((c) => c.name === name)!.id;
  }, DENTAL);
  await pat.goto(`/clients/?id=${dentalId}`);
  await expect(pat.getByText("Client not found")).toBeVisible();
  const approveAsPat = await pat.evaluate(async (id) => {
    const r = await fetch(`/v1/extractions/${id}/review/approve`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${localStorage.getItem("persistora.apiKey")}` },
      body: JSON.stringify({ acknowledge_issues: true }),
    });
    return [r.status, (await r.json()).error.code];
  }, missedId);
  expect(approveAsPat).toEqual([403, "permission_denied"]);

  // 7. The approver approves two bills and exports: only those two are in the file.
  const ari = await freshPage(browser);
  ari.on("pageerror", (e) => pageErrors.push(e.message));
  await accept(ari, ariLink, ARI, "Approver");
  for (const f of [MISSED_TAX, READ_IN_FULL]) {
    await ari.goto(`/batches/?id=${batchId}`);
    await item(ari, f).getByTestId("review-item").click();
    await expect(ari).toHaveURL(/\/review\/\?id=ext_/);
    const ack = ari.getByTestId("acknowledge");
    if (await ack.isVisible()) await ack.check();
    await ari.getByTestId("approve").click();
    await expect(ari.getByTestId("review-status")).toHaveText("Approved");
    await expect(ari.getByTestId("approval-note")).toContainText(`Approved by ${ARI.name}`);
  }
  await ari.goto(`/batches/?id=${batchId}`);
  await expect(ari.getByTestId("export-included")).toHaveText("2 approved invoices");
  const exported = await csvOf(ari, () => ari.getByTestId("download-batch-csv").click());
  const rows = exported.trim().split(/\r?\n/);
  expect(rows).toHaveLength(3); // header + the two approved bills
  expect(exported).toContain("LPP-2042");
  expect(exported).toContain("55.68");
  expect(exported).toContain("HPS-2048");
  for (const other of ["LPP-2041", "KE-2055", "BWC-2062", "AEC-2083"]) expect(exported).not.toContain(other);
  await expect(ari.getByTestId("export-history-who").first()).toHaveText(ARI.name);

  // 8. Re-download: the same bytes, and the history is unchanged.
  await ari.reload();
  const again = await csvOf(ari, () => ari.getByTestId("export-history-download").first().click());
  expect(again).toBe(exported);
  await expect(ari.getByTestId("export-history-row")).toHaveCount(1);

  // 9. The preparer sees the export in the history but cannot download it.
  await pat.goto(`/batches/?id=${batchId}`);
  await expect(pat.getByTestId("export-history-row")).toHaveCount(1);
  await expect(pat.getByTestId("export-history-download")).toHaveCount(0);

  // 10. The owner's checklist is complete.
  const api = await apiRequest.newContext({ baseURL: AUTH_URL });
  const token = await olivia.evaluate(() => localStorage.getItem("persistora.apiKey"));
  const onboarding = await (await api.get("/v1/onboarding", { headers: { Authorization: `Bearer ${token}` } })).json();
  expect(onboarding.steps.filter((s: { done: boolean }) => !s.done)).toEqual([]);
  await olivia.goto("/batches/");
  await expect(olivia.getByRole("heading", { name: "Batches" })).toBeVisible();
  await expect(olivia.getByTestId("getting-started")).toHaveCount(0);
  await api.dispose();

  expect(pageErrors).toEqual([]);
});
