import { type ChildProcess, spawn, spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

import { expect, type Page, test } from "@playwright/test";

/**
 * Clean-install acceptance: a bookkeeper's batch of 20 fictional supplier invoices and one
 * unreadable file, on the app installed from the wheel in a new virtual environment.
 *
 * Create the client; correct a missed tax and approve; restart the server; resume the batch
 * where it was left; enter the accounting fields and approve the rest but one; retry the failed
 * file; download the batch CSV and check it row by row against the values a bookkeeper would
 * approve. Next month's batch repeats one invoice: decide it is a duplicate, then preview and
 * download the accounting CSV and check it row by row too. The extractor's original values and
 * the correction history must survive all of it.
 *
 * PERSISTORA_PYTHON: the clean environment's interpreter (scripts/clean_install_acceptance.py
 * sets it). The server is started as `python -m persistora_extract.cli serve` so the test can
 * stop and restart that exact process.
 */

const PYTHON = process.env.PERSISTORA_PYTHON;
const PORT = Number(process.env.ACCEPTANCE_PORT ?? 8810);
const BASE = `http://127.0.0.1:${PORT}`;
const FIXTURES = path.resolve(__dirname, "../../../tests/fixtures/acceptance");
const REVIEWER = "Dana (bookkeeper)";
const CSV_HEADER =
  "vendor_name,invoice_number,invoice_date,subtotal,tax,total_amount,corrected_fields,approved_by,approved_at,document,extraction_id";
const ACCOUNTING_HEADER =
  "supplier_name,invoice_number,invoice_date,due_date,currency,subtotal,tax_amount,total_amount,account_code,tax_code,description,source_document,extraction_id";
const ACCOUNT_CODE = "5100";
const CLIENT_CURRENCY = "USD";

type Truth = {
  file: string;
  layout: string;
  supplier: string;
  invoice_number: string;
  invoice_date: string;
  subtotal: number;
  tax: number;
  total_amount: number;
  note: string;
};
const TRUTH = JSON.parse(fs.readFileSync(path.join(FIXTURES, "truth.json"), "utf8")) as { client: string; invalid_file: string; invoices: Truth[] };
const INVOICES = TRUTH.invoices;
const INVALID = TRUTH.invalid_file;
const byNote = (note: string) => INVOICES.filter((t) => t.note === note);
const MISSED_TAX = byNote("missed_tax")[0];
const TWO_TAXES = byNote("two_taxes")[0];
const UNAPPROVED = byNote("left_unapproved")[0];
const REPEATED = byNote("")[0]; // sent again with next month's invoices
const CLIENT_FIRST = new Set(byNote("supplier_vs_customer").map((t) => t.file));
const truthFor = (file: string) => INVOICES.find((t) => t.file === file)!;

const dataDir = fs.mkdtempSync(path.join(os.tmpdir(), "persistora-acceptance-"));
let server: ChildProcess | null = null;
const serverLog: string[] = [];

async function listening(): Promise<boolean> {
  try {
    return (await fetch(`${BASE}/ready`)).ok;
  } catch {
    return false;
  }
}

async function startServer(): Promise<void> {
  if (!PYTHON) throw new Error("Set PERSISTORA_PYTHON to the clean environment's python (see scripts/clean_install_acceptance.py)");
  // A server already on the port would make a "restart" meaningless.
  if (await listening()) throw new Error(`something is already listening on ${BASE}`);
  server = spawn(PYTHON, ["-m", "persistora_extract.cli", "serve", "--port", String(PORT)], {
    // Run from the data directory, so nothing can be imported from this checkout by accident.
    cwd: dataDir,
    env: { ...process.env, PERSISTORA_DATA_DIR: dataDir, PERSISTORA_RATE_LIMIT_PER_MINUTE: "100000" },
    stdio: ["ignore", "pipe", "pipe"],
  });
  server.stdout?.on("data", (b) => serverLog.push(String(b)));
  server.stderr?.on("data", (b) => serverLog.push(String(b)));
  const deadline = Date.now() + 120_000;
  while (Date.now() < deadline) {
    if (server.exitCode !== null) throw new Error(`server exited (${server.exitCode}):\n${serverLog.join("")}`);
    try {
      if ((await fetch(`${BASE}/ready`)).ok) return;
    } catch {
      // not listening yet
    }
    await new Promise((r) => setTimeout(r, 500));
  }
  throw new Error(`server not ready after 120 s:\n${serverLog.join("")}`);
}

async function stopServer(): Promise<void> {
  const p = server;
  server = null;
  if (!p || p.exitCode !== null) return;
  const exited = new Promise((r) => p.once("exit", r));
  if (process.platform === "win32") {
    // A venv's python.exe on Windows starts the real interpreter as a child: end the whole tree.
    spawnSync("taskkill", ["/pid", String(p.pid), "/t", "/f"], { stdio: "ignore" });
  } else {
    p.kill("SIGKILL"); // no graceful shutdown: whatever was not committed is lost
  }
  await exited;
  // The port must go dead, or the next start would talk to the old process.
  const deadline = Date.now() + 30_000;
  while (await listening()) {
    if (Date.now() > deadline) throw new Error("the server still answers after it was stopped");
    await new Promise((r) => setTimeout(r, 250));
  }
}

test.afterAll(async () => {
  await stopServer();
});

/**
 * Type the accounting fields a bookkeeper adds before approving: the account code and, when
 * the invoice shows no currency, the client's default (recorded as the reviewer's entry).
 */
async function enterAccounting(page: Page) {
  await page.getByLabel("Account code", { exact: true }).fill(ACCOUNT_CODE);
  const currency = page.getByLabel("Currency", { exact: true });
  if ((await currency.inputValue()) === "") await page.getByTestId("use-client-currency").click();
  await expect(currency).toHaveValue(CLIENT_CURRENCY);
  await page.getByTestId("save-accounting").click();
  await expect(page.getByTestId("accounting-readiness")).toHaveAttribute("data-ready", "true");
}

/** Approve the invoice open on the review screen and wait until the server says so. */
async function approve(page: Page) {
  await page.getByTestId("approve").click();
  await expect(page.getByTestId("review-status")).toHaveText("Approved");
}

type Opened = { item: string; file: string };

/**
 * After a click that opens an invoice from the batch, wait until the review screen shows a
 * different invoice than `previous` and return it. The click navigates on the client, so the
 * previous invoice (and its batch bar) is still on screen for a moment: read nothing before
 * the URL and the bar have both moved on.
 */
async function openedFile(page: Page, previous?: Opened): Promise<Opened> {
  const reviewItem = () => {
    const url = new URL(page.url());
    return url.pathname.startsWith("/review") ? (url.searchParams.get("item") ?? "") : "";
  };
  const fileLabel = page.getByTestId("batch-bar").getByTestId("batch-file");
  await expect.poll(reviewItem).toMatch(/^bit_/);
  if (previous) {
    await expect.poll(reviewItem).not.toBe(previous.item);
    await expect(fileLabel).not.toHaveText(previous.file);
  }
  const item = reviewItem();
  await expect(fileLabel).toBeVisible();
  return { item, file: (await fileLabel.textContent())!.trim() };
}

function parseCsv(text: string): string[][] {
  // The export quotes only when needed; supplier names here have commas in none of them, but
  // "&" and "." appear. A small RFC 4180 reader keeps the test independent of a CSV package.
  const rows: string[][] = [];
  let row: string[] = [];
  let cell = "";
  let quoted = false;
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (quoted) {
      if (ch === '"' && text[i + 1] === '"') (cell += '"'), i++;
      else if (ch === '"') quoted = false;
      else cell += ch;
    } else if (ch === '"') quoted = true;
    else if (ch === ",") row.push(cell), (cell = "");
    else if (ch === "\n") row.push(cell), rows.push(row), (row = []), (cell = "");
    else cell += ch;
  }
  if (cell || row.length) row.push(cell), rows.push(row);
  return rows;
}

test("clean install: 20 invoices and a bad file, reviewed across a restart, exported once each", async ({ page, request }) => {
  await startServer();

  // The client, then a batch for its month of supplier invoices; all 21 files chosen at once.
  await page.goto(`${BASE}/clients/`);
  await page.getByTestId("client-name").fill(TRUTH.client);
  await page.getByTestId("client-currency").fill(CLIENT_CURRENCY);
  await page.getByTestId("create-client").click();
  await expect(page).toHaveURL(/\/clients\/\?id=cli_/);
  const clientUrl = page.url();
  await page.getByTestId("client-batch-name").fill("November 2026 supplier invoices");
  await page.getByTestId("create-client-batch").click();
  await expect(page).toHaveURL(/\/batches\/\?id=bat_/);
  await expect(page.getByTestId("batch-client-name")).toContainText(TRUTH.client);
  const batchId = new URL(page.url()).searchParams.get("id")!;
  await page.getByTestId("batch-file-input").setInputFiles([...INVOICES.map((t) => path.join(FIXTURES, t.file)), path.join(FIXTURES, INVALID)]);
  await expect(page.getByTestId("count-files")).toHaveText("21 files");
  await expect(page.locator("[data-testid=batch-item][data-state=processing]")).toHaveCount(0, { timeout: 15 * 60_000 });

  // Problems first: the invoices whose totals do not add up, then the unreadable file.
  const item = (name: string) => page.locator(`[data-testid=batch-item][data-filename="${name}"]`);
  await expect(page.getByTestId("queue-check").getByTestId("batch-item")).toHaveCount(2);
  await expect(page.getByTestId("queue-check").getByTestId("batch-item").nth(0)).toHaveAttribute("data-filename", MISSED_TAX.file);
  await expect(page.getByTestId("queue-check").getByTestId("batch-item").nth(1)).toHaveAttribute("data-filename", TWO_TAXES.file);
  await expect(page.getByTestId("queue-failed")).toContainText(INVALID);
  await expect(page.getByTestId("queue-ready").getByTestId("batch-item")).toHaveCount(18);
  await expect(page.getByTestId("count-failed")).toHaveText("1 failed");
  await expect(page.getByTestId("count-issues")).toHaveText("2 with issues");

  // 1. The missed tax: enter it from the page, save, approve.
  await page.getByTestId("next-to-review").click();
  expect((await openedFile(page)).file).toBe(MISSED_TAX.file);
  await expect(page.getByTestId("review-field-tax").getByTestId("field-review-status")).toHaveText("not found");
  await page.getByTestId("reviewer").fill(REVIEWER);
  await page.getByLabel("Tax", { exact: true }).fill(MISSED_TAX.tax.toFixed(2));
  await page.getByTestId("save-review").click();
  await expect(page.getByTestId("review-message")).toContainText("Saved 1 correction");
  await enterAccounting(page);
  await approve(page);
  const missedTaxExtraction = new URL(page.url()).searchParams.get("id")!;

  // 2. Restart the app. Nothing of the review lives in the browser.
  await stopServer();
  await startServer();
  await page.reload();
  await expect(page.getByTestId("review-status")).toHaveText("Approved");
  await expect(page.getByLabel("Tax", { exact: true })).toHaveValue(MISSED_TAX.tax.toFixed(2));

  // 3. Resume: a fresh visit to the batch lands on the invoice opened last, and the next one
  //    to review is the other invoice with a problem.
  await page.goto(`${BASE}/batches/?id=${batchId}`);
  await expect(item(MISSED_TAX.file)).toHaveAttribute("data-focused", "true");
  await expect(item(MISSED_TAX.file)).toHaveAttribute("data-state", "approved");
  await expect(page.getByTestId("count-approved")).toHaveText("1 approved");
  await page.getByTestId("next-to-review").click();
  let opened = await openedFile(page);
  expect(opened.file).toBe(TWO_TAXES.file);

  // 4. GST and PST on two lines: the extractor took one; the tax to approve is their sum.
  await expect(page.getByTestId("review-field-tax").getByTestId("field-review-status")).toHaveText("rule failed");
  await page.getByTestId("reviewer").fill(REVIEWER);
  await page.getByLabel("Tax", { exact: true }).fill(TWO_TAXES.tax.toFixed(2));
  await page.getByTestId("save-review").click();
  await expect(page.getByTestId("review-message")).toContainText("Saved 1 correction");
  await enterAccounting(page);
  await approve(page);

  // 5. The rest, in queue order, through "Next to review". The supplier is the letterhead even
  //    when the client's name is the first and largest text on the page. Each gets its account
  //    code before approval. One is left for later.
  for (;;) {
    await page.getByTestId("next-invoice").click();
    opened = await openedFile(page, opened);
    const file = opened.file;
    if (file === UNAPPROVED.file) break;
    const t = truthFor(file);
    await expect(page.getByLabel("Vendor", { exact: true })).toHaveValue(t.supplier);
    if (CLIENT_FIRST.has(file)) await expect(page.getByLabel("Vendor", { exact: true })).not.toHaveValue(/Juniper Street Bakery/);
    await expect(page.getByTestId("review-status")).toHaveText("Not reviewed");
    await page.getByTestId("reviewer").fill(REVIEWER);
    await enterAccounting(page);
    await approve(page);
  }
  await page.getByTestId("back-to-batch").click();
  await expect(page.getByTestId("count-approved")).toHaveText("19 approved");
  await expect(page.getByTestId("count-not-approved")).toHaveText("1 not approved");

  // 6. Retry only the failed file. It is still unreadable; nothing else is reprocessed.
  const before = await (await request.get(`${BASE}/v1/batches/${batchId}`)).json();
  await item(INVALID).getByTestId("retry-item").click();
  await expect(item(INVALID)).toContainText("retried 1×");
  await expect(item(INVALID)).toHaveAttribute("data-state", "failed");
  const after = await (await request.get(`${BASE}/v1/batches/${batchId}`)).json();
  const ext = (b: { items: { filename: string; extraction_id: string }[] }) =>
    Object.fromEntries(b.items.filter((i) => i.filename !== INVALID).map((i) => [i.filename, i.extraction_id]));
  expect(ext(after)).toEqual(ext(before));
  expect(after.counts.files).toBe(21);

  // 7. The export says what it holds before the download.
  await expect(page.getByTestId("export-included")).toHaveText("19 approved invoices");
  await expect(page.getByTestId("export-excluded")).toContainText(UNAPPROVED.file);
  await expect(page.getByTestId("export-excluded")).toContainText(INVALID);
  const [download] = await Promise.all([page.waitForEvent("download"), page.getByTestId("download-batch-csv").click()]);
  const rows = parseCsv(fs.readFileSync(await download.path(), "utf8"));
  expect(rows[0].join(",")).toBe(CSV_HEADER);
  const body = rows.slice(1);
  expect(body).toHaveLength(19);
  const col = (name: string) => rows[0].indexOf(name);
  const documents = body.map((r) => r[col("document")]);
  expect(new Set(documents).size).toBe(19);
  expect(new Set(body.map((r) => r[col("extraction_id")])).size).toBe(19);
  expect(documents).not.toContain(UNAPPROVED.file);
  expect(documents).not.toContain(INVALID);
  for (const r of body) {
    const t = truthFor(r[col("document")]);
    expect(r[col("vendor_name")], t.file).toBe(t.supplier);
    expect(r[col("invoice_number")], t.file).toBe(t.invoice_number);
    expect(r[col("invoice_date")], t.file).toBe(t.invoice_date);
    expect(r[col("subtotal")], t.file).toBe(t.subtotal.toFixed(2));
    expect(r[col("tax")], t.file).toBe(t.tax.toFixed(2));
    expect(r[col("total_amount")], t.file).toBe(t.total_amount.toFixed(2));
    expect(r[col("approved_by")], t.file).toBe(REVIEWER);
    const corrected = t === MISSED_TAX || t === TWO_TAXES ? "tax" : "";
    expect(r[col("corrected_fields")], t.file).toBe(corrected);
  }

  // 8. Next month the client sends one of November's invoices again. It is flagged against
  //    November's copy, decided once with a reason, and nothing is deleted.
  await page.goto(clientUrl);
  await page.getByTestId("client-batch-name").fill("December 2026 supplier invoices");
  await page.getByTestId("create-client-batch").click();
  await expect(page).toHaveURL(/\/batches\/\?id=bat_/);
  const decemberId = new URL(page.url()).searchParams.get("id")!;
  await page.getByTestId("batch-file-input").setInputFiles(path.join(FIXTURES, REPEATED.file));
  await expect(page.getByTestId("count-files")).toHaveText("1 file");
  await expect(page.locator("[data-testid=batch-item][data-state=processing]")).toHaveCount(0);
  await expect(page.getByTestId("count-duplicates")).toHaveText("1 possible duplicate to resolve");
  await item(REPEATED.file).getByTestId("review-item").click();
  await openedFile(page);
  const match = page.getByTestId("duplicate-match");
  await expect(match).toHaveAttribute("data-level", "likely");
  await expect(match).toContainText("November 2026 supplier invoices");
  await page.getByTestId("reviewer").fill(REVIEWER);
  await match.getByTestId("duplicate-choice").selectOption("duplicate");
  await match.getByTestId("duplicate-reason").fill("Sent again in December; booked in November");
  await match.getByTestId("duplicate-save").click();
  await expect(match).toHaveAttribute("data-resolved", "true");
  const december = await (await request.get(`${BASE}/v1/batches/${decemberId}/export/summary?profile=accounting`)).json();
  expect(december.counts.exportable).toBe(0);
  expect(december.excluded[0].reasons).toContain(`marked by a reviewer as a duplicate of ${REPEATED.file} in November 2026 supplier invoices`);
  expect((await (await request.get(`${BASE}/v1/batches/${decemberId}`)).json()).counts.files).toBe(1);

  // 9. November's accounting CSV: the preview first (the repeat was resolved from December's
  //    side), then one row per approved invoice with the reviewer's account code.
  await page.goto(`${BASE}/batches/?id=${batchId}`);
  await expect(page.getByTestId("count-approved")).toHaveText("19 approved");
  await expect(page.getByTestId("count-duplicates")).toHaveCount(0);
  await page.getByTestId("export-profile").selectOption("accounting");
  await expect(page.getByTestId("export-exportable")).toHaveText("19 exportable");
  const left = page.getByTestId("export-excluded-row");
  await expect(left).toHaveCount(2);
  await expect(left.filter({ hasText: UNAPPROVED.file })).toContainText("not approved yet");
  await expect(left.filter({ hasText: INVALID })).toContainText("failed to process");
  // The approved CSV of step 7 already held these 19 invoices, so the export asks before
  // including them again (the same bills imported twice); this file is the one to import.
  await expect(page.getByTestId("export-already")).toContainText("19 of these invoices were already exported");
  await page.getByTestId("download-batch-csv").click();
  await expect(page.getByTestId("export-repeat-warning")).toContainText("19 invoices were already exported");
  const [accounting] = await Promise.all([page.waitForEvent("download"), page.getByTestId("export-repeat-confirm").click()]);
  expect(accounting.suggestedFilename()).toBe(`${batchId}-accounting.csv`);
  const accRows = parseCsv(fs.readFileSync(await accounting.path(), "utf8"));
  expect(accRows[0].join(",")).toBe(ACCOUNTING_HEADER);
  const accBody = accRows.slice(1);
  expect(accBody).toHaveLength(19);
  const ac = (name: string) => accRows[0].indexOf(name);
  expect(new Set(accBody.map((r) => r[ac("source_document")])).size).toBe(19);
  for (const r of accBody) {
    const t = truthFor(r[ac("source_document")]);
    expect(r[ac("supplier_name")], t.file).toBe(t.supplier);
    expect(r[ac("invoice_number")], t.file).toBe(t.invoice_number);
    expect(r[ac("invoice_date")], t.file).toBe(t.invoice_date);
    expect(r[ac("currency")], t.file).toBe(CLIENT_CURRENCY);
    expect(r[ac("subtotal")], t.file).toBe(t.subtotal.toFixed(2));
    expect(r[ac("tax_amount")], t.file).toBe(t.tax.toFixed(2));
    expect(r[ac("total_amount")], t.file).toBe(t.total_amount.toFixed(2));
    expect(r[ac("account_code")], t.file).toBe(ACCOUNT_CODE);
  }

  // 10. The extractor's own result and the history are kept next to the approved values.
  const original = await (await request.get(`${BASE}/v1/extractions/${missedTaxExtraction}/export?format=json&corrected=false`)).json();
  expect(original.data.tax).toBeNull();
  expect(original.data.total_amount).toBe(MISSED_TAX.total_amount);
  const review = await (await request.get(`${BASE}/v1/extractions/${missedTaxExtraction}/review`)).json();
  const kinds = review.history.map((h: { kind: string }) => h.kind);
  expect(kinds.at(-1)).toBe("approval");
  expect(new Set(kinds.slice(0, -1))).toEqual(new Set(["correction"]));
  expect(review.history[0]).toMatchObject({ field: "tax", previous_value: null, new_value: MISSED_TAX.tax, reviewer: REVIEWER });
  expect(review.history.map((h: { field?: string }) => h.field)).toContain("account_code");

  // 11. The same downloads after another restart: identical rows, so nothing is added twice.
  await stopServer();
  await startServer();
  const again = await request.get(`${BASE}/v1/batches/${batchId}/export`);
  expect(again.status()).toBe(200);
  expect(parseCsv(await again.text()).slice(1)).toEqual(body);
  const accAgain = await request.get(`${BASE}/v1/batches/${batchId}/export?profile=accounting`);
  expect(accAgain.status()).toBe(200);
  expect(parseCsv(await accAgain.text()).slice(1)).toEqual(accBody);
});
