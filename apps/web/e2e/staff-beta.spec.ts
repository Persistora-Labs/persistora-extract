import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";

import {
  expect,
  request as apiRequest,
  test,
  type Browser,
  type Page,
} from "@playwright/test";

import { FIXTURES } from "./support";

// The Phase 2 hosted beta, in clean browsers, with fictional invoices only: an operator invites
// staff with the CLI; a bookkeeper opens the invitation link, chooses a password, uploads a batch,
// reviews and approves under her own name and exports. A colleague at the same firm signs in with
// e-mail and password, is warned before exporting the same bills again, exports on purpose, and
// re-downloads the first file exactly. A third person at another firm reaches none of it.
//
// The server is the authentication-on webServer in playwright.config.ts (tenants e2e and e2e-other).

const AUTH_URL = process.env.E2E_AUTH_URL!;
const PYTHON = process.env.E2E_PYTHON!;
const DATA_DIR = process.env.E2E_AUTH_DATA_DIR!;
const ACCEPTANCE = path.join(FIXTURES, "acceptance");
const LARKSPUR = "01_larkspur-print_LPP-2041.pdf";
const HARBORPINE = "02_harborpine_HPS-2048.pdf";
const RUN = Date.now();
const PASSWORD = "fictional pilot passphrase";
const DANA = { email: `dana.${RUN}@firm-a.example.test`, name: "Dana Reyes" };
const SAM = { email: `sam.${RUN}@firm-a.example.test`, name: "Sam Okafor" };
const LEE = { email: `lee.${RUN}@firm-b.example.test`, name: "Lee Park" };

/** `persistora-extract staff invite` on the test server's database: the invitation link (stdout). */
function invite(tenant: string, who: { email: string; name: string }, role = "approver"): string {
  const out = execFileSync(
    PYTHON,
    [
      "-m",
      "persistora_extract.cli",
      "staff",
      "invite",
      "--tenant",
      tenant,
      "--email",
      who.email,
      "--name",
      who.name,
      "--role",
      role,
      "--base-url",
      AUTH_URL,
    ],
    {
      env: { ...process.env, PERSISTORA_DATA_DIR: DATA_DIR },
      encoding: "utf8",
      stdio: ["ignore", "pipe", "pipe"],
    },
  );
  const link = out.trim().split(/\r?\n/).pop()!;
  expect(link).toMatch(/\/invite\/#token=pinv_/);
  return link;
}

async function freshPage(browser: Browser): Promise<Page> {
  const context = await browser.newContext({
    baseURL: AUTH_URL,
    storageState: undefined,
    acceptDownloads: true,
  });
  return context.newPage();
}

async function acceptInvitation(
  page: Page,
  link: string,
  who: { email: string; name: string },
) {
  await page.goto(link);
  await expect(page.getByTestId("invite-for")).toContainText(who.email);
  // The token is taken out of the address bar once read.
  expect(page.url()).not.toContain("pinv_");
  await page.getByTestId("invite-password").fill(PASSWORD);
  await page.getByTestId("invite-confirm").fill(PASSWORD);
  await page.getByTestId("invite-submit").click();
  await expect(page).toHaveURL(/\/batches\/$/);
  await expect(page.getByTestId("nav-identity")).toContainText(who.name);
}

async function approveOpenInvoice(page: Page, who: string) {
  await expect(page.getByTestId("reviewer-identity")).toContainText(who);
  await expect(page.getByTestId("reviewer")).toHaveCount(0);
  const ack = page.getByTestId("acknowledge");
  if (await ack.isVisible()) await ack.check();
  await page.getByTestId("approve").click();
  await expect(page.getByTestId("review-status")).toHaveText("Approved");
  await expect(page.getByTestId("approval-note")).toContainText(
    `Approved by ${who}`,
  );
}

async function csvOf(page: Page, click: () => Promise<void>): Promise<string> {
  const [download] = await Promise.all([
    page.waitForEvent("download"),
    click(),
  ]);
  return fs.readFileSync(await download.path(), "utf8");
}

test("hosted beta: invitation, sign-in, batch, review, approval, export, repeat warning, re-download; another firm sees none of it", async ({
  browser,
}) => {
  const danaLink = invite("e2e", DANA);
  const samLink = invite("e2e", SAM);
  const leeLink = invite("e2e-other", LEE);

  // 1. Dana accepts her invitation in a clean browser and is signed in.
  const dana = await freshPage(browser);
  const errors: string[] = [];
  dana.on("pageerror", (e) => errors.push(e.message));
  await acceptInvitation(dana, danaLink, DANA);
  // The link works once.
  const again = await freshPage(browser);
  await again.goto(danaLink);
  await expect(again.getByTestId("invite").getByRole("alert")).toContainText(
    "not valid or was already used",
  );
  await again.context().close();

  // 2. A client and a batch of two fictional invoices.
  await dana.goto("/clients/");
  await dana.getByTestId("client-name").fill(`Maple Ridge Cafe ${RUN}`);
  await dana.getByTestId("create-client").click();
  await expect(dana).toHaveURL(/\/clients\/\?id=cli_/);
  await dana.getByTestId("client-batch-name").fill("Staff beta, December");
  await dana.getByTestId("create-client-batch").click();
  await expect(dana).toHaveURL(/\/batches\/\?id=bat_/);
  const batchId = new URL(dana.url()).searchParams.get("id")!;
  await dana
    .getByTestId("batch-file-input")
    .setInputFiles([
      path.join(ACCEPTANCE, LARKSPUR),
      path.join(ACCEPTANCE, HARBORPINE),
    ]);
  await expect(dana.getByTestId("count-files")).toHaveText("2 files");
  await expect(
    dana.locator("[data-testid=batch-item][data-state=processing]"),
  ).toHaveCount(0);
  const item = (p: Page, name: string) =>
    p.locator(`[data-testid=batch-item][data-filename="${name}"]`);

  // 3. Review and approve Larkspur under her own name (no name to type).
  await item(dana, LARKSPUR).getByTestId("review-item").click();
  await expect(dana).toHaveURL(/\/review\/\?id=ext_/);
  await approveOpenInvoice(dana, DANA.name);

  // 4. Export: one bill (Harborpine is not approved); the history names Dana.
  await dana.goto(`/batches/?id=${batchId}`);
  await expect(dana.getByTestId("export-included")).toHaveText(
    "1 approved invoice",
  );
  const first = await csvOf(dana, () =>
    dana.getByTestId("download-batch-csv").click(),
  );
  expect(first).toContain("LPP-2041");
  expect(first).toContain(DANA.name);
  expect(first).not.toContain("HPS-2048");
  await expect(dana.getByTestId("export-history-row")).toHaveCount(1);
  await expect(dana.getByTestId("export-history-who").first()).toHaveText(
    DANA.name,
  );
  await dana.getByTestId("nav-sign-out").click();
  await expect(dana.getByTestId("nav-sign-in")).toBeVisible();
  expect(
    await dana.evaluate(() => window.localStorage.getItem("persistora.apiKey")),
  ).toBeNull();

  // 5. Sam: invitation, then a later sign-in with e-mail and password at the batch's own page.
  const sam = await freshPage(browser);
  await acceptInvitation(sam, samLink, SAM);
  await sam.getByTestId("nav-sign-out").click();
  await sam.goto(`/batches/?id=${batchId}`);
  await expect(sam.getByTestId("sign-in")).toBeVisible();
  await sam.getByTestId("sign-in-email").fill(SAM.email.toUpperCase());
  await sam.getByTestId("sign-in-password").fill("not the password at all");
  await sam.getByTestId("sign-in-submit").click();
  await expect(sam.getByTestId("sign-in").getByRole("alert")).toContainText(
    "do not match an active account",
  );
  await sam.getByTestId("sign-in-password").fill(PASSWORD);
  await sam.getByTestId("sign-in-submit").click();
  await expect(sam.getByTestId("export-panel")).toBeVisible();

  // 6. Sam approves Harborpine. Exporting now would repeat Larkspur: warned first, with who and when.
  await item(sam, HARBORPINE).getByTestId("review-item").click();
  await approveOpenInvoice(sam, SAM.name);
  await sam.goto(`/batches/?id=${batchId}`);
  await expect(sam.getByTestId("export-already")).toContainText(
    `by ${DANA.name}`,
  );
  await sam.getByTestId("download-batch-csv").click();
  const warning = sam.getByTestId("export-repeat-warning");
  await expect(warning).toContainText("1 invoice was already exported");
  await expect(warning).toContainText(LARKSPUR);
  await expect(warning).toContainText(DANA.name);
  await sam.getByTestId("export-repeat-cancel").click();
  await expect(sam.getByTestId("export-history-row")).toHaveCount(1);

  // ...and exports on purpose: both bills; the history marks the repeat.
  await sam.getByTestId("download-batch-csv").click();
  const second = await csvOf(sam, () => sam.getByTestId("export-repeat-confirm").click());
  expect(second).toContain("LPP-2041");
  expect(second).toContain("HPS-2048");
  await expect(sam.getByTestId("export-history-row")).toHaveCount(2);
  await expect(sam.getByTestId("export-history-who").first()).toHaveText(
    SAM.name,
  );
  await expect(sam.getByTestId("export-history-repeat").first()).toHaveText(
    "1 exported before",
  );

  // 7. A refresh shows the same history; the first file downloads again byte for byte.
  await sam.reload();
  await expect(sam.getByTestId("export-history-row")).toHaveCount(2);
  const redownload = await csvOf(sam, () =>
    sam.getByTestId("export-history-download").last().click(),
  );
  expect(redownload).toBe(first);
  await expect(sam.getByTestId("export-history-row")).toHaveCount(2);

  // 8. Approvals and exports are attributed to the signed-in accounts on the server too.
  const signIn = async (email: string) => {
    const r = await (
      await apiRequest.newContext({ baseURL: AUTH_URL })
    ).post("/v1/auth/sign-in", { data: { email, password: PASSWORD } });
    expect(r.status()).toBe(200);
    return { Authorization: `Bearer ${(await r.json()).token}` };
  };
  const api = await apiRequest.newContext({ baseURL: AUTH_URL });
  const samAuth = await signIn(SAM.email);
  const history = (
    await (
      await api.get(`/v1/exports?batch_id=${batchId}`, { headers: samAuth })
    ).json()
  ).data;
  expect(
    history.map((h: { exported_by: { name: string; verified: boolean } }) => [
      h.exported_by.name,
      h.exported_by.verified,
    ]),
  ).toEqual([
    [SAM.name, true],
    [DANA.name, true],
  ]);
  expect(history[1].downloads).toBe(2);
  expect(history[1].last_downloaded_by).toBe(SAM.name);

  // 9. Lee, at the other firm: signed in, and none of firm A's batch, documents or exports exist.
  const lee = await freshPage(browser);
  await acceptInvitation(lee, leeLink, LEE);
  await lee.goto(`/batches/?id=${batchId}`);
  await expect(lee.getByTestId("export-panel")).toHaveCount(0);
  const leeAuth = await signIn(LEE.email);
  const batch = await (
    await api.get(`/v1/batches/${batchId}`, { headers: samAuth })
  ).json();
  const doc = batch.items[0].document_id as string;
  for (const p of [
    `/v1/batches/${batchId}`,
    `/v1/batches/${batchId}/export/summary`,
    `/v1/documents/${doc}`,
    `/v1/documents/${doc}/pages/1/image`,
    `/v1/exports/${history[0].id}`,
    `/v1/exports/${history[0].id}/download`,
    `/v1/extractions/${batch.items[0].extraction_id}/review`,
  ]) {
    expect((await api.get(p, { headers: samAuth })).status(), p).toBe(200);
    expect((await api.get(p, { headers: leeAuth })).status(), p).toBe(404);
  }
  expect(
    (await (await api.get("/v1/exports", { headers: leeAuth })).json()).data,
  ).toEqual([]);
  expect(
    (
      await api.post(`/v1/batches/${batchId}/exports`, {
        headers: leeAuth,
        data: { allow_repeat: true },
      })
    ).status(),
  ).toBe(404);
  await api.dispose();
  expect(errors).toEqual([]);
});
