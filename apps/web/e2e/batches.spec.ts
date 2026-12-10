import fs from "node:fs";
import path from "node:path";

import { expect, test, type Page } from "@playwright/test";

import { addToBatch, createBatch, createClient, FIXTURES } from "./support";

// Fictional fixtures: a missed tax ("State levy (8%)"), the same invoice with "8% Sales Tax"
// (read in full), a second supplier's invoice, and a truncated PDF that cannot be read.
const FILES = ["invoice_missed_tax.pdf", "invoice_review_demo.pdf", "invoice.pdf", "truncated.pdf"].map((f) => path.join(FIXTURES, f));

/** Whether the page asks before it is closed or reloaded (a cancelled beforeunload). */
function beforeUnloadBlocked(page: Page): Promise<boolean> {
  return page.evaluate(() => {
    const e = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(e);
    return e.defaultPrevented;
  });
}

/** Press Tab until ``target`` has the focus (or give up): reaching it by keyboard alone. */
async function tabTo(page: Page, testId: string) {
  const target = page.getByTestId(testId);
  for (let i = 0; i < 60; i++) {
    if (await target.evaluate((el) => el === document.activeElement)) return;
    await page.keyboard.press("Tab");
  }
}

test("batch: files in review-queue order, review from the queue, resume, retry one failed file", async ({ page }) => {
  await page.goto("/batches/");
  await expect(page.getByTestId("batch-client").locator("option").first()).toBeAttached();
  await page.getByTestId("batch-client").selectOption(""); // "No client": this check needs no client's other batches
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
  // Totals read with thousands separators and two decimals.
  await expect(item("invoice.pdf")).toContainText("Total 2,000.00");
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
  // Leaving with a correction not yet saved asks first; staying keeps it.
  let asked = "";
  page.once("dialog", (d) => {
    asked = d.message();
    void d.dismiss();
  });
  await page.getByTestId("back-to-batch").click();
  await expect.poll(() => asked).toContain("not saved");
  await expect(page).toHaveURL(/\/review\/\?id=ext_/);
  await expect(page.getByLabel("Tax", { exact: true })).toHaveValue("52.00");
  // Closing or reloading the tab asks too (the browser's own prompt).
  expect(await beforeUnloadBlocked(page)).toBe(true);
  await page.getByTestId("save-review").click();
  await expect(page.getByTestId("review-message")).toContainText("Saved 1 correction");
  await page.getByTestId("approve").click();
  await expect(page.getByTestId("review-status")).toHaveText("Approved");
  await expect(page.getByTestId("batch-bar")).toContainText("1 approved");
  expect(await beforeUnloadBlocked(page)).toBe(false);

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

test("batch upload: by keyboard; a too-large file stays listed with the reason; leaving during an upload asks first", async ({ page, request }) => {
  const batchId = await createBatch(request, `Keyboard upload ${Date.now()}`);
  const filesUrl = `**/v1/batches/${batchId}/files`;
  // A small upload limit for this page, so a "too large" file need not be large.
  await page.route("**/v1/settings", async (route) => {
    const res = await route.fetch();
    const json = await res.json();
    await route.fulfill({ response: res, json: { ...json, limits: { ...json.limits, max_upload_mb: 1 } } });
  });
  let posts = 0;
  page.on("request", (r) => {
    if (r.method() === "POST" && new URL(r.url()).pathname === `/v1/batches/${batchId}/files`) posts++;
  });
  await page.goto(`/batches/?id=${batchId}`);
  await expect(page.getByTestId("batch-dropzone")).toContainText("up to 1 MB each");

  // Keyboard only: Tab reaches the upload area (named by its text), Enter opens the file chooser.
  const input = page.getByTestId("batch-file-input");
  await tabTo(page, "batch-file-input");
  await expect(input).toBeFocused();
  await expect(page.getByLabel(/Add invoices to this batch/)).toBeFocused();
  const [chooser] = await Promise.all([page.waitForEvent("filechooser"), page.keyboard.press("Enter")]);
  await chooser.setFiles(path.join(FIXTURES, "invoice.pdf"));
  await expect(page.getByTestId("count-files")).toHaveText("1 file");
  expect(posts).toBe(1);

  // Over the limit: not sent, and listed with the reason instead of silently missing.
  await input.setInputFiles({ name: "big-scan.pdf", mimeType: "application/pdf", buffer: Buffer.alloc(1536 * 1024, 0x20) });
  const big = page.getByTestId("upload-row").filter({ hasText: "big-scan.pdf" });
  await expect(big).toHaveAttribute("data-status", "error");
  await expect(big).toContainText("this server accepts files up to 1 MB. It was not uploaded.");
  expect(posts).toBe(1);
  await expect(page.getByTestId("count-files")).toHaveText("1 file");

  // The server's own refusal (413, before any batch item exists) is said in the same words.
  await page.route(filesUrl, (route) =>
    route.fulfill({ status: 413, json: { error: { code: "file_too_large", message: "Request body exceeds the upload limit" } } }),
  );
  await input.setInputFiles({ name: "server-refused.pdf", mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.4\n") });
  const refused = page.getByTestId("upload-row").filter({ hasText: "server-refused.pdf" });
  await expect(refused).toHaveAttribute("data-status", "error");
  await expect(refused).toContainText("this server accepts files up to 1 MB. It was not uploaded.");
  await page.unroute(filesUrl);

  // Leaving while a file is still uploading asks first; staying lets it finish.
  let release = () => {};
  const held = new Promise<void>((r) => (release = r));
  await page.route(filesUrl, async (route) => {
    await held;
    await route.continue();
  });
  await input.setInputFiles(path.join(FIXTURES, "invoice_missed_tax.pdf"));
  await expect(page.getByTestId("upload-row").last()).toHaveAttribute("data-status", "uploading");
  let asked = "";
  page.once("dialog", (d) => {
    asked = d.message();
    void d.dismiss();
  });
  await page.getByRole("link", { name: "All batches" }).click();
  await expect.poll(() => asked).toContain("still being uploaded");
  await expect(page).toHaveURL(new RegExp(`id=${batchId}`));
  expect(await beforeUnloadBlocked(page)).toBe(true);
  release();
  await expect(page.getByTestId("upload-row").last()).toHaveAttribute("data-status", "added");
  await expect(page.getByTestId("count-files")).toHaveText("2 files");
  expect(await beforeUnloadBlocked(page)).toBe(false);
  await page.unroute(filesUrl);

  // The playground's upload area works by keyboard too.
  await page.goto("/playground/");
  await tabTo(page, "file-input");
  await expect(page.getByTestId("file-input")).toBeFocused();
  const [single] = await Promise.all([page.waitForEvent("filechooser"), page.keyboard.press("Enter")]);
  await single.setFiles(path.join(FIXTURES, "invoice.pdf"));
  await expect(page.getByTestId("uploaded-doc")).toContainText("invoice.pdf");
});

test("batch: putting a batch under a client shows that client's duplicates at once; totals read with separators", async ({ page, request }) => {
  const stamp = Date.now();
  const harbor = path.join(FIXTURES, "acceptance", "02_harborpine_HPS-2048.pdf");
  const clientName = `Harbor test client ${stamp}`;
  const clientId = await createClient(request, clientName);
  const october = await createBatch(request, `October ${stamp}`, clientId);
  await addToBatch(request, october, [harbor]);
  const november = await createBatch(request, `November, no client yet ${stamp}`);
  await addToBatch(request, november, [harbor]);

  await page.goto(`/batches/?id=${november}`);
  const item = page.getByTestId("batch-item").first();
  await expect(item).toContainText(/Total (USD )?1,201\.36/);
  await expect(page.getByTestId("count-duplicates")).toHaveCount(0);
  await page.getByTestId("assign-client").selectOption(clientId);
  await page.getByRole("button", { name: "Put under this client" }).click();
  await expect(page.getByTestId("batch-client-name")).toContainText(clientName);
  // No reload needed: the queue now compares with the client's other batch.
  await expect(page.getByTestId("count-duplicates")).toHaveText("1 possible duplicate to resolve");
  await expect(item.getByTestId("item-duplicate")).toHaveText("possible duplicate: resolve");

  // The duplicate check on the review screen shows both totals with separators.
  await item.getByTestId("review-item").click();
  const total = page.getByTestId("duplicate-match").getByTestId("duplicate-signal-total_amount").locator("td");
  await expect(total.nth(1)).toHaveText(/^(USD )?1,201\.36$/);
  await expect(total.nth(2)).toHaveText(/^(USD )?1,201\.36$/);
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

test("delete: a client with batches cannot be deleted; delete its batch, then the client", async ({ page, request }) => {
  const clientId = await createClient(request, `Delete check ${Date.now()}`);
  const batchId = await createBatch(request, "To delete", clientId);
  await addToBatch(request, batchId, [path.join(FIXTURES, "invoice.pdf")]);
  page.on("dialog", (d) => void d.accept());

  await page.goto(`/clients/?id=${clientId}`);
  await expect(page.getByTestId("client-batches")).toContainText("To delete");
  await expect(page.getByTestId("delete-client")).toBeDisabled();

  await page.goto(`/batches/?id=${batchId}`);
  await expect(page.getByTestId("count-files")).toHaveText("1 file");
  await page.getByTestId("delete-batch").click();
  await expect(page).toHaveURL((url) => url.pathname === "/clients/" && url.searchParams.get("id") === clientId);
  await expect(page.getByText("No batches for this client yet.")).toBeVisible();
  expect((await request.get(`/v1/batches/${batchId}`)).status()).toBe(404);

  await page.getByTestId("delete-client").click();
  await expect(page).toHaveURL(/\/clients\/$/);
  expect((await request.get(`/v1/clients/${clientId}`)).status()).toBe(404);
});
