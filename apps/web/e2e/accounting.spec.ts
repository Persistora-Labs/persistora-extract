import fs from "node:fs";
import path from "node:path";

import { expect, test } from "@playwright/test";

// Fictional supplier invoices from the acceptance set. Larkspur LPP-2041 is sent again in
// November after it was already in October's batch: the repeated invoice to catch.
const FIXTURES = path.resolve(__dirname, "../../../tests/fixtures/acceptance");
const LARKSPUR = "01_larkspur-print_LPP-2041.pdf";
const KESTREL = "03_kestrel-eng_KE-2055.pdf";
const REVIEWER = "Dana (bookkeeper)";
const CLIENT = `Juniper Street Bakery ${Date.now()}`;
const ACCOUNTING_HEADER =
  "supplier_name,invoice_number,invoice_date,due_date,currency,subtotal,tax_amount,total_amount,account_code,tax_code,description,source_document,extraction_id";

test("accounting: client, two monthly batches, accounting fields, a repeated invoice, accounting CSV", async ({ page }) => {
  // 1. A client of the firm, with the currency its books are kept in.
  await page.goto("/clients/");
  await page.getByTestId("client-name").fill(CLIENT);
  await page.getByTestId("client-currency").fill("usd");
  await page.getByTestId("create-client").click();
  await expect(page).toHaveURL(/\/clients\/\?id=cli_/);
  const clientUrl = page.url();
  await expect(page.getByTestId("client-detail")).toContainText(CLIENT);

  // 2. October's batch, created from the client page, with one invoice.
  await page.getByTestId("client-batch-name").fill("October 2026");
  await page.getByTestId("create-client-batch").click();
  await expect(page).toHaveURL(/\/batches\/\?id=bat_/);
  await expect(page.getByTestId("batch-client-name")).toContainText(CLIENT);
  await page.getByTestId("batch-file-input").setInputFiles(path.join(FIXTURES, LARKSPUR));
  await expect(page.getByTestId("count-files")).toHaveText("1 file");
  await expect(page.locator("[data-testid=batch-item][data-state=processing]")).toHaveCount(0);

  // 3. November's batch: Larkspur's invoice again, and a new one from Kestrel.
  await page.goto(clientUrl);
  await expect(page.getByTestId("client-batches")).toContainText("October 2026");
  await page.getByTestId("client-batch-name").fill("November 2026");
  await page.getByTestId("create-client-batch").click();
  await expect(page).toHaveURL(/\/batches\/\?id=bat_/);
  const batchId = new URL(page.url()).searchParams.get("id")!;
  await page.getByTestId("batch-file-input").setInputFiles([LARKSPUR, KESTREL].map((f) => path.join(FIXTURES, f)));
  await expect(page.getByTestId("count-files")).toHaveText("2 files");
  await expect(page.locator("[data-testid=batch-item][data-state=processing]")).toHaveCount(0);

  // The repeated invoice waits in "Check" until someone decides; the other batch is searched too.
  const item = (name: string) => page.locator(`[data-testid=batch-item][data-filename="${name}"]`);
  await expect(page.getByTestId("count-duplicates")).toHaveText("1 possible duplicate to resolve");
  await expect(page.getByTestId("queue-check")).toContainText(LARKSPUR);
  await expect(item(LARKSPUR).getByTestId("item-duplicate")).toHaveText("possible duplicate: resolve");

  // 4. Kestrel: the accounting fields are typed by the reviewer, never read from the page.
  await item(KESTREL).getByTestId("review-item").click();
  await expect(page).toHaveURL(/\/review\/\?id=ext_/);
  await page.getByTestId("reviewer").fill(REVIEWER);
  const panel = page.getByTestId("accounting-panel");
  await expect(panel.getByTestId("accounting-readiness")).toHaveAttribute("data-ready", "false");
  await expect(panel.getByTestId("accounting-readiness")).toContainText("Account code is required by this export and is empty");
  await expect(page.getByTestId("review-field-vendor_name").getByTestId("value-source")).toHaveText("from document");
  await page.getByLabel("Account code", { exact: true }).fill("6200");
  await page.getByLabel("Description", { exact: true }).fill("Engineering, November");
  // No currency on the invoice: the client's default is offered, and recorded as the reviewer's entry.
  const currency = page.getByTestId("review-field-currency");
  await expect(page.getByLabel("Currency", { exact: true })).toHaveValue("");
  await currency.getByTestId("use-client-currency").click();
  await expect(page.getByLabel("Currency", { exact: true })).toHaveValue("USD");
  await page.getByTestId("save-accounting").click();
  await expect(page.getByTestId("review-message")).toContainText("Saved");
  await expect(page.getByTestId("review-field-account_code").getByTestId("value-source")).toHaveText("entered by reviewer");
  await expect(panel.getByTestId("accounting-readiness")).toHaveAttribute("data-ready", "true");
  await expect(page.getByTestId("review-history")).toContainText("entered Account code");
  await page.getByTestId("approve").click();
  await expect(page.getByTestId("review-status")).toHaveText("Approved");

  // 5. Larkspur: compare with October's copy, record the decision and the reason, approve.
  await page.goto(`/batches/?id=${batchId}`);
  await item(LARKSPUR).getByTestId("review-item").click();
  await expect(page).toHaveURL(/\/review\/\?id=ext_/);
  const larkspurUrl = page.url();
  const match = page.getByTestId("duplicate-match");
  await expect(match).toHaveAttribute("data-level", "likely");
  await expect(match).toContainText("October 2026");
  await expect(page.getByTestId("accounting-readiness")).toContainText("likely duplicate");
  await page.getByTestId("reviewer").fill(REVIEWER);
  await match.getByTestId("duplicate-choice").selectOption("duplicate");
  await match.getByTestId("duplicate-reason").fill("The client sent October's invoice again");
  await match.getByTestId("duplicate-save").click();
  await expect(page.getByTestId("review-message")).toContainText("Marked as a duplicate");
  await expect(match).toHaveAttribute("data-resolved", "true");
  await expect(match.getByTestId("duplicate-decision")).toContainText("left out of accounting exports");
  await expect(page.getByTestId("review-history").getByTestId("history-duplicate")).toContainText("The client sent October's invoice again");
  await page.getByTestId("approve").click();
  await expect(page.getByTestId("review-status")).toHaveText("Approved");

  // The match links to the other invoice, where the same decision shows from its side.
  await match.getByRole("link", { name: LARKSPUR }).click();
  await expect(page).not.toHaveURL(larkspurUrl);
  await expect(page.getByTestId("duplicate-match").getByTestId("duplicate-decision")).toContainText("The other invoice was marked as the duplicate");

  // 6. The export: choose the accounting profile; see what it holds and why files are left out.
  await page.goto(`/batches/?id=${batchId}`);
  await expect(page.getByTestId("count-approved")).toHaveText("2 approved");
  await expect(page.getByTestId("export-included")).toHaveText("2 approved invoices"); // the default CSV is unchanged
  await page.getByTestId("export-profile").selectOption("accounting");
  await expect(page.getByTestId("export-counts")).toContainText("2 invoices");
  await expect(page.getByTestId("export-exportable")).toHaveText("1 exportable");
  // Every reason is listed, not only the first.
  const left = page.getByTestId("export-excluded-row");
  await expect(left).toHaveCount(1);
  await expect(left).toHaveText(
    `${LARKSPUR}: Account code is required by this export and is empty; marked by a reviewer as a duplicate of ${LARKSPUR} in October 2026`,
  );
  await expect(page.getByTestId("export-columns")).toContainText("not the import format of QuickBooks Online, Xero");
  const [download] = await Promise.all([page.waitForEvent("download"), page.getByTestId("download-batch-csv").click()]);
  expect(download.suggestedFilename()).toBe(`${batchId}-accounting.csv`);
  const lines = fs.readFileSync(await download.path(), "utf8").trim().split(/\r?\n/);
  expect(lines[0]).toBe(ACCOUNTING_HEADER);
  expect(lines).toHaveLength(2);
  expect(lines[1]).toMatch(
    new RegExp(`^Kestrel Engineering Ltd,KE-2055,2026-11-07,,USD,987\\.20,197\\.44,1184\\.64,6200,,"Engineering, November",${KESTREL},ext_`),
  );
});
