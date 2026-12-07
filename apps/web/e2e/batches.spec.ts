import fs from "node:fs";
import path from "node:path";

import { expect, test, type Page } from "@playwright/test";

import { addToBatch, createBatch, createClient, FIXTURES } from "./support";

// Fictional fixtures: a missed tax ("State levy (8%)"), the same invoice with "8% Sales Tax"
// (read in full), a second supplier's invoice, and a truncated PDF that cannot be read.
const FILES = ["invoice_missed_tax.pdf", "invoice_review_demo.pdf", "invoice.pdf", "truncated.pdf"].map((f) => path.join(FIXTURES, f));

test("batch: files in review-queue order, review from the queue, resume, retry one failed file", async ({ page }) => {
  await page.goto("/batches/");
  await page.getByTestId("batch-name").fill("Juniper Street Bakery, November bills");
  await page.getByTestId("create-batch").click();
  await expect(page).toHaveURL(/\/batches\/\?id=bat_/);
  const batchId = new URL(page.url()).searchParams.get("id")!;

  // Several files at once; each is read on the server and the list updates by itself.
  await page.getByTestId("batch-file-input").setInputFiles(FILES);
  await expect(page.getByTestId("count-files")).toHaveText("4 files");
  await expect(page.locator("[data-testid=batch-item][data-state=processing]")).toHaveCount(0);

  // Problems first: the missed tax needs checking; the unreadable file failed; clean ones wait.
  const item = (name: string) => page.locator(`[data-testid=batch-item][data-filename="${name}"]`);
  await expect(page.getByTestId("queue-check").getByTestId("batch-item").first()).toHaveAttribute("data-filename", "invoice_missed_tax.pdf");
  await expect(item("invoice_missed_tax.pdf").getByTestId("item-issues")).toContainText("tax: Not found by the extractor");
  await expect(page.getByTestId("queue-failed")).toContainText("truncated.pdf");
  await expect(item("truncated.pdf").getByTestId("retry-item")).toBeVisible();
  // The two Larkspur files are the same invoice (LPP-2041): both wait for a duplicate decision.
  await expect(page.getByTestId("queue-check")).toContainText("invoice_review_demo.pdf");
  await expect(item("invoice_review_demo.pdf").getByTestId("item-duplicate")).toHaveText("possible duplicate: resolve");
  await expect(page.getByTestId("count-duplicates")).toHaveText("2 possible duplicates to resolve");
  await expect(page.getByTestId("queue-ready")).toContainText("invoice.pdf");
  await expect(page.getByTestId("count-failed")).toHaveText("1 failed");
  await expect(page.getByTestId("count-not-approved")).toHaveText("3 not approved");

  // The same file again is not a second invoice.
  await page.getByTestId("batch-file-input").setInputFiles(path.join(FIXTURES, "invoice.pdf"));
  await expect(page.getByTestId("upload-row").last()).toContainText("already in this batch");
  await expect(page.getByTestId("count-files")).toHaveText("4 files");

  // Open the first invoice that needs a reviewer, fix it and approve it there.
  await page.getByTestId("next-to-review").click();
  await expect(page).toHaveURL(/\/review\/\?id=ext_.*&batch=bat_.*&item=bit_/);
  await expect(page.getByTestId("batch-bar")).toContainText("invoice_missed_tax.pdf");
  await page.getByTestId("reviewer").fill("Dana (bookkeeper)");
  await page.getByLabel("Tax", { exact: true }).fill("52.00");
  await page.getByTestId("save-review").click();
  await expect(page.getByTestId("review-message")).toContainText("Saved 1 correction");
  await page.getByTestId("approve").click();
  await expect(page.getByTestId("review-status")).toHaveText("Approved");
  await expect(page.getByTestId("batch-bar")).toContainText("1 approved");

  // Back to the batch, at the same invoice.
  await page.getByTestId("back-to-batch").click();
  await expect(item("invoice_missed_tax.pdf")).toHaveAttribute("data-focused", "true");
  await expect(item("invoice_missed_tax.pdf")).toHaveAttribute("data-state", "approved");
  await expect(page.getByTestId("count-approved")).toHaveText("1 approved");

  // A fresh visit (no item in the address) resumes at the invoice opened last.
  await page.goto(`/batches/?id=${batchId}`);
  await expect(item("invoice_missed_tax.pdf")).toHaveAttribute("data-focused", "true");
  await expect(page.getByTestId("queue-approved")).toContainText("invoice_missed_tax.pdf");

  // Retry only the failed file: the others keep their extraction and their review.
  const reviewed = await item("invoice_missed_tax.pdf").getByTestId("review-item").getAttribute("href");
  await item("truncated.pdf").getByTestId("retry-item").click();
  await expect(item("truncated.pdf")).toContainText("retried 1×");
  await expect(item("truncated.pdf")).toHaveAttribute("data-state", "failed");
  await expect(page.getByTestId("count-files")).toHaveText("4 files");
  await expect(item("invoice_missed_tax.pdf").getByTestId("review-item")).toHaveAttribute("href", reviewed!);
  await expect(page.getByTestId("count-approved")).toHaveText("1 approved");

  // The batch CSV: what it holds is shown first, then one row per approved invoice.
  await expect(page.getByTestId("export-included")).toHaveText("1 approved invoice");
  await expect(page.getByTestId("export-excluded")).toContainText("truncated.pdf: failed to process");
  await expect(page.getByTestId("export-excluded")).toContainText("invoice.pdf: not approved yet");
  const [download] = await Promise.all([page.waitForEvent("download"), page.getByTestId("download-batch-csv").click()]);
  expect(download.suggestedFilename()).toBe(`${batchId}-approved.csv`);
  const lines = fs.readFileSync(await download.path(), "utf8").trim().split("\n");
  expect(lines).toHaveLength(2);
  expect(lines[1]).toContain("Larkspur Paper & Print Co.,LPP-2041,2026-11-03,650.00,52.00,702.00,tax,Dana (bookkeeper),");
  expect(lines[1]).toContain(",invoice_missed_tax.pdf,ext_");
});

test("lists: every client and batch is listed, not only the first 100", async ({ page, request }) => {
  test.setTimeout(300_000);
  const stamp = Date.now();
  const firstClient = `Aardvark first client ${stamp}`;
  const firstClientId = await createClient(request, firstClient);
  const firstBatch = `First of many batches ${stamp}`;
  await createBatch(request, firstBatch);
  // Created after the first ones, so the first ones are past the first page of 100.
  for (let i = 0; i < 100; i += 10) {
    await Promise.all(
      Array.from({ length: 10 }, (_, k) =>
        Promise.all([createClient(request, `Bulk client ${stamp} ${i + k}`), createBatch(request, `Bulk batch ${stamp} ${i + k}`)]),
      ),
    );
  }

  await page.goto("/clients/");
  await expect(page.getByTestId("client-row").filter({ hasText: firstClient })).toBeVisible();
  await page.goto("/batches/");
  await expect(page.getByTestId("batch-list")).toContainText(firstBatch);
  await expect(page.getByTestId("batch-client").locator(`option[value="${firstClientId}"]`)).toHaveCount(1);
});

test("clients: a value the server refuses is named in the message", async ({ page }) => {
  await page.goto("/clients/");
  await page.getByTestId("client-name").fill(`Currency check ${Date.now()}`);
  await page.getByTestId("client-currency").fill("US");
  await page.getByTestId("create-client").click();
  await expect(page.getByRole("alert").filter({ hasText: "Request validation failed" })).toContainText(
    "default_currency: must be a three-letter ISO 4217 code such as USD",
  );
});
