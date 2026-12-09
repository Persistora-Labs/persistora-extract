import fs from "node:fs";
import path from "node:path";

import { expect, request as apiRequest, test, type Browser, type Page } from "@playwright/test";

import { FIXTURES } from "./support";

// The pilot workflow on a hosted server (authentication on, as on the Lightsail instance), in a
// clean browser, with fictional invoices only: a bookkeeper opens a workspace page without a key,
// signs in, adds a client, uploads a batch with one unreadable file, retries it, checks evidence,
// corrects a value, approves two bills and exports the generic CSV. The unapproved bill is not in
// the export. A second firm on the same server, with its own key, can reach none of it: not the
// batch, the review, the document, its page preview or any export.
//
// The server is the second webServer in playwright.config.ts (tenants e2e and e2e-other).

const AUTH_URL = process.env.E2E_AUTH_URL!;
const KEY = process.env.E2E_AUTH_KEY!;
const OTHER_KEY = process.env.E2E_AUTH_KEY_OTHER!;
const ACCEPTANCE = path.join(FIXTURES, "acceptance");
const MISSED_TAX = "invoice_missed_tax.pdf"; // Larkspur LPP-2041; the tax line is not read
const KESTREL = "03_kestrel-eng_KE-2055.pdf"; // no currency printed
const HARBORPINE = "02_harborpine_HPS-2048.pdf"; // left unapproved
const BROKEN = "truncated.pdf"; // cannot be read
const REVIEWER = "Dana (pilot reviewer)";
const CLIENT = `Juniper Street Bakery ${Date.now()}`;
const GENERIC_HEADER =
  "supplier_name,invoice_number,invoice_date,due_date,currency,subtotal,tax_amount,total_amount,account_code,tax_code,description,source_document,extraction_id";

async function freshPage(browser: Browser): Promise<Page> {
  const context = await browser.newContext({ baseURL: AUTH_URL, storageState: undefined, acceptDownloads: true });
  return context.newPage();
}

/** Sign in from the gate a workspace page shows, and land back on that page. */
async function signInAt(page: Page, route: string, key: string) {
  await page.goto(route);
  await expect(page.getByTestId("sign-in")).toBeVisible();
  await page.getByTestId("sign-in-use-key").click();
  await page.getByLabel("Workspace access key").fill(key);
  await page.getByTestId("sign-in-submit").click();
  await expect(page.getByTestId("sign-in")).toHaveCount(0);
}

/** Approve the open invoice after entering what the generic CSV needs. */
async function finishAccounting(page: Page, account: string) {
  await page.getByLabel("Account code", { exact: true }).fill(account);
  const useClient = page.getByTestId("review-field-currency").getByTestId("use-client-currency");
  if (await useClient.isVisible()) await useClient.click();
  await expect(page.getByLabel("Currency", { exact: true })).toHaveValue("USD");
  await page.getByTestId("save-accounting").click();
  await expect(page.getByTestId("review-message")).toContainText("Saved");
  await expect(page.getByTestId("accounting-readiness")).toHaveAttribute("data-ready", "true");
  await page.getByTestId("approve").click();
  await expect(page.getByTestId("review-status")).toHaveText("Approved");
}

test("pilot: access, client, batch, failed-file retry, evidence, correction, approval, generic CSV; another firm sees none of it", async ({ browser }) => {
  const page = await freshPage(browser);
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));

  // 1. Access: the clients page, opened without a key, explains itself and signs in in place.
  await signInAt(page, "/clients/", KEY);
  await expect(page).toHaveURL(/\/clients\/$/);
  await expect(page.getByRole("heading", { level: 1, name: "Clients" })).toBeVisible();

  // 2. The client, with the currency its books are kept in.
  await page.getByTestId("client-name").fill(CLIENT);
  await page.getByTestId("client-currency").fill("usd");
  await page.getByTestId("create-client").click();
  await expect(page).toHaveURL(/\/clients\/\?id=cli_/);

  // 3. A batch for the month, and the upload: three invoices and one file that cannot be read.
  await page.getByTestId("client-batch-name").fill("December 2026");
  await page.getByTestId("create-client-batch").click();
  await expect(page).toHaveURL(/\/batches\/\?id=bat_/);
  const batchId = new URL(page.url()).searchParams.get("id")!;
  await page
    .getByTestId("batch-file-input")
    .setInputFiles([path.join(FIXTURES, MISSED_TAX), path.join(ACCEPTANCE, KESTREL), path.join(ACCEPTANCE, HARBORPINE), path.join(FIXTURES, BROKEN)]);
  await expect(page.getByTestId("count-files")).toHaveText("4 files");
  await expect(page.locator("[data-testid=batch-item][data-state=processing]")).toHaveCount(0);
  const item = (name: string) => page.locator(`[data-testid=batch-item][data-filename="${name}"]`);

  // 4. The failed file: listed with a reason, retried, still failed, nothing else touched.
  await expect(page.getByTestId("queue-failed")).toContainText(BROKEN);
  await item(BROKEN).getByTestId("retry-item").click();
  await expect(item(BROKEN)).toContainText("retried 1×");
  await expect(item(BROKEN)).toHaveAttribute("data-state", "failed");
  await expect(page.getByTestId("count-files")).toHaveText("4 files");

  // 5. Evidence: the invoice with the missed tax comes first. The total links to its box on the page.
  await expect(page.getByTestId("queue-check").getByTestId("batch-item").first()).toHaveAttribute("data-filename", MISSED_TAX);
  await item(MISSED_TAX).getByTestId("review-item").click();
  await expect(page).toHaveURL(/\/review\/\?id=ext_/);
  const extractionId = new URL(page.url()).searchParams.get("id")!;
  const total = page.getByTestId("review-field-total_amount");
  await total.click();
  await expect(total.getByTestId("field-source")).toContainText("702.00");
  await expect(page.locator('[data-testid="evidence-box"][data-field="total_amount"]')).toHaveAttribute("data-active", "true");
  await expect(page.getByTestId("page-image")).toBeVisible();

  // 6. Correction: the tax the extractor missed, typed from the page; the original stays recorded.
  await page.getByTestId("reviewer").fill(REVIEWER);
  await page.getByLabel("Tax", { exact: true }).fill("52.00");
  await page.getByTestId("save-review").click();
  await expect(page.getByTestId("review-message")).toContainText("Saved 1 correction");
  await expect(page.getByTestId("review-history")).toContainText(`${REVIEWER}(name typed)changed Tax: empty → 52.00`);

  // 7. Approval, here and on Kestrel's invoice (no currency printed: the client's is used).
  await finishAccounting(page, "6100");
  await page.goto(`/batches/?id=${batchId}`);
  await item(KESTREL).getByTestId("review-item").click();
  await page.getByTestId("reviewer").fill(REVIEWER);
  await finishAccounting(page, "6200");

  // 8. Export: the generic CSV, labelled as such; Harborpine (not approved) and the failed file are left out.
  await page.goto(`/batches/?id=${batchId}`);
  await expect(page.getByTestId("count-approved")).toHaveText("2 approved");
  await page.getByTestId("export-profile").selectOption("accounting");
  await expect(page.getByTestId("export-exportable")).toHaveText("2 exportable");
  await expect(page.getByTestId("export-unverified")).toContainText("Generic CSV: not yet verified");
  await expect(page.getByTestId("download-batch-csv")).toHaveText("Download generic CSV");
  const excludedRow = (name: string) => page.getByTestId("export-excluded-row").filter({ hasText: name });
  await expect(excludedRow(HARBORPINE)).toContainText("not approved");
  await expect(excludedRow(BROKEN)).toContainText("failed to process");
  const [download] = await Promise.all([page.waitForEvent("download"), page.getByTestId("download-batch-csv").click()]);
  const lines = fs.readFileSync(await download.path(), "utf8").trim().split(/\r?\n/);
  expect(lines[0]).toBe(GENERIC_HEADER);
  expect(lines).toHaveLength(3);
  expect(lines.some((l) => l.startsWith("Larkspur Paper & Print Co.,LPP-2041,2026-11-03,") && l.includes(",USD,650.00,52.00,702.00,6100,"))).toBe(true);
  expect(lines.some((l) => l.startsWith("Kestrel Engineering Ltd,KE-2055,") && l.includes(",USD,") && l.includes(",6200,"))).toBe(true);
  expect(lines.join("\n")).not.toContain("HPS-2048");
  expect(lines.join("\n")).not.toContain(BROKEN);
  expect(errors).toEqual([]);

  // Ids the other firm will try to reach.
  const own = await apiRequest.newContext({ baseURL: AUTH_URL, extraHTTPHeaders: { Authorization: `Bearer ${KEY}` } });
  const review = await (await own.get(`/v1/extractions/${extractionId}/review`)).json();
  const documentId: string = review.document_id ?? (await (await own.get(`/v1/extractions/${extractionId}`)).json()).document_id;
  expect(documentId).toMatch(/^doc_/);
  const ownPaths = [
    `/v1/batches/${batchId}`,
    `/v1/batches/${batchId}/export`,
    `/v1/batches/${batchId}/export?profile=accounting`,
    `/v1/batches/${batchId}/export/summary?profile=accounting`,
    `/v1/extractions/${extractionId}/review`,
    `/v1/extractions/${extractionId}/result`,
    `/v1/extractions/${extractionId}/export?format=csv`,
    `/v1/extractions/${extractionId}/review/export?format=csv`,
    `/v1/documents/${documentId}`,
    `/v1/documents/${documentId}/content`,
    `/v1/documents/${documentId}/pages/1/image`,
  ];
  for (const p of ownPaths) expect((await own.get(p)).status(), `own firm: ${p}`).toBe(200);
  await own.dispose();
  await page.context().close();

  // 9. Another firm, signed in on the same server with its own key, in its own clean browser.
  const other = await freshPage(browser);
  await signInAt(other, "/batches/", OTHER_KEY);
  await expect(other.getByRole("heading", { level: 1, name: "Batches" })).toBeVisible();
  await expect(other.getByText("December 2026")).toHaveCount(0);
  await other.goto("/clients/");
  await expect(other.getByRole("heading", { level: 1, name: "Clients" })).toBeVisible();
  await expect(other.getByText(CLIENT)).toHaveCount(0);
  await other.goto(`/batches/?id=${batchId}`);
  await expect(other.locator("main").getByRole("alert")).toContainText("not found");
  await expect(other.getByTestId("batch-item")).toHaveCount(0);
  await other.goto(`/review/?id=${extractionId}`);
  await expect(other.locator("main").getByRole("alert").first()).toContainText("not found");
  await expect(other.getByTestId("page-image")).toHaveCount(0);
  await other.context().close();

  const api = await apiRequest.newContext({ baseURL: AUTH_URL, extraHTTPHeaders: { Authorization: `Bearer ${OTHER_KEY}` } });
  for (const p of ownPaths) expect((await api.get(p)).status(), `other firm: ${p}`).toBe(404);
  for (const p of ["/v1/batches", "/v1/clients", "/v1/documents", "/v1/extractions"]) {
    const body = await (await api.get(p)).json();
    const ids = JSON.stringify(body.data);
    expect(ids, p).not.toContain(batchId);
    expect(ids, p).not.toContain(extractionId);
    expect(ids, p).not.toContain(documentId);
  }
  await api.dispose();
});
