import fs from "node:fs";
import path from "node:path";

import { expect, test, type Page } from "@playwright/test";

import { extract } from "./support";

const FIXTURES = path.resolve(__dirname, "../../../tests/fixtures");
const truth = JSON.parse(fs.readFileSync(path.join(FIXTURES, "invoice.expected.json"), "utf8"));

async function fieldValue(page: Page, name: string) {
  return page.getByTestId(`field-${name}`).getByTestId("field-value");
}

test("landing page demo runs a real extraction on a bundled sample", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Any document. Structured data. Your infrastructure." })).toBeVisible();
  await expect(page.getByTestId("api-status")).toContainText("Local-only mode");
  await page.getByTestId("sample-invoice-classic").click();
  await expect(page.getByTestId("result-viewer")).toBeVisible();
  await expect(page.getByTestId("status-badge").first()).toHaveText("succeeded");
  await expect(await fieldValue(page, "invoice_number")).not.toBeEmpty();
  await expect(page.getByTestId("schema-valid")).toHaveText("Schema valid");
  // Evidence boxes are drawn on the rendered page preview.
  await expect(page.getByTestId("page-preview").locator("button").first()).toBeVisible();
  // The honest comparison and integration examples are part of the landing page.
  await expect(page.getByTestId("comparison")).toContainText(
    "Alpha. Measured on synthetic documents and one set of real receipts",
  );
  await expect(page.getByTestId("integration-examples")).toContainText("extract_file");
});

test("playground: upload, extract, inspect evidence, correct, export, delete", async ({ page, request }) => {
  await page.goto("/playground/");
  await page.getByTestId("file-input").setInputFiles(path.join(FIXTURES, "invoice.pdf"));
  await expect(page.getByTestId("uploaded-doc")).toContainText("invoice.pdf");
  await page.getByLabel("Template").selectOption("invoice");
  await page.getByTestId("start-extraction").click();

  await expect(page.getByTestId("result-viewer")).toBeVisible();
  await expect(await fieldValue(page, "invoice_number")).toHaveText(truth.invoice_number);
  // Amounts read with thousands separators and two decimals (the stored value is the number 2000).
  expect(truth.total_amount).toBe(2000);
  await expect(await fieldValue(page, "total_amount")).toHaveText("2,000.00");
  await expect(await fieldValue(page, "customer_name")).toHaveText(truth.customer_name);
  await expect(page.getByTestId("table-line_items").locator("tbody tr")).toHaveCount(truth.line_items.length);
  await expect(page.getByTestId("rules")).toContainText("passed");

  // Evidence for a field.
  await page.getByTestId("field-total_amount").click();
  const evidence = page.getByTestId("evidence-panel");
  await expect(evidence).toContainText("Total Due");
  await expect(evidence).toContainText("deterministic:");

  // Manual correction keeps the original value alongside.
  await page.getByRole("button", { name: "Correct values" }).click();
  await page.getByLabel("customer_name", { exact: true }).fill("Corrected Customer LLC");
  await page.getByLabel("total_amount", { exact: true }).fill("2100");
  await page.getByRole("button", { name: "Save corrections" }).click();
  await expect(page.getByText("Corrections saved")).toBeVisible();
  await expect(page.getByTestId("field-customer_name")).toContainText("(corrected)");
  // The screen shows the saved result and checks it again: the total no longer adds up.
  await expect(page.getByTestId("field-total_amount")).toContainText("2,100.00");
  await expect(page.getByTestId("rules")).toContainText("failed");
  // After a reload the checks are still those of the corrected values, not the extractor's.
  await page.reload();
  await expect(page.getByTestId("result-viewer")).toBeVisible();
  await expect(page.getByTestId("field-total_amount")).toContainText("2,100.00");
  await expect(page.getByTestId("rules")).toContainText("failed");

  // Downloads.
  const [jsonDl] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Download JSON" }).click()]);
  const exported = JSON.parse(fs.readFileSync(await jsonDl.path(), "utf8"));
  expect(exported.data.customer_name).toBe("Corrected Customer LLC");
  expect(exported.data.total_amount).toBe(2100);
  expect(exported.data.invoice_number).toBe(truth.invoice_number);
  const [csvDl] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Download CSV" }).click()]);
  expect(fs.readFileSync(await csvDl.path(), "utf8")).toContain("field,value,status,page");

  // Delete the document and its results.
  const extractionId = new URL(page.url()).searchParams.get("extraction");
  expect(extractionId).toBeTruthy();
  const docId = (await (await request.get(`/v1/extractions/${extractionId}`)).json()).document_id;
  page.once("dialog", (d) => d.accept());
  await page.getByRole("button", { name: "Delete document" }).click();
  await expect(page.getByTestId("dropzone")).toBeVisible();
  expect((await request.get(`/v1/documents/${docId}`)).status()).toBe(404);
  expect((await request.get(`/v1/extractions/${extractionId}`)).status()).toBe(404);
});

test("playground: custom fields on a text document", async ({ page }) => {
  await page.goto("/playground/");
  await page.getByTestId("file-input").setInputFiles(path.join(FIXTURES, "invoice.txt"));
  await expect(page.getByTestId("uploaded-doc")).toBeVisible();
  await page.getByRole("tab", { name: "Custom fields" }).click();
  await page.getByTestId("start-extraction").click();
  await expect(page.getByTestId("result-viewer")).toBeVisible();
  await expect(await fieldValue(page, "invoice_number")).toHaveText("MG-3301");
  // Text formats have no geometry: the preview shows text, not invented boxes.
  await expect(page.getByTestId("page-preview")).toHaveCount(0);
});

test("playground: unsupported files are rejected with a clear error", async ({ page }) => {
  await page.goto("/playground/");
  await page.getByTestId("file-input").setInputFiles(path.join(FIXTURES, "program.exe"));
  await expect(page.getByRole("alert").filter({ hasText: "Unsupported file type" })).toContainText("unsupported_file_type");
  await expect(page.getByTestId("uploaded-doc")).toHaveCount(0);
});

test("results: a lost connection is retried with a reconnecting note, and the result still loads", async ({ page, request }) => {
  const { extractionId } = await extract(request, path.join(FIXTURES, "invoice.pdf"));
  let drops = 2;
  await page.route(
    (url) => url.pathname === `/v1/extractions/${extractionId}`,
    (route) => (drops-- > 0 ? route.abort("internetdisconnected") : route.continue()),
  );
  await page.goto(`/results/?id=${extractionId}`);
  await expect(page.getByTestId("reconnecting")).toBeVisible();
  await expect(page.getByTestId("result-viewer")).toBeVisible();
  await expect(page.getByTestId("reconnecting")).toHaveCount(0);
  expect(drops).toBeLessThan(0);
});

test("results: an id from the address stays one path segment and cannot reach another resource", async ({ page, request }) => {
  const { documentId } = await extract(request, path.join(FIXTURES, "invoice.pdf"));
  const paths: string[] = [];
  page.on("request", (r) => paths.push(new URL(r.url()).pathname));
  await page.goto(`/results/?id=../documents/${documentId}`);
  await expect(page.getByRole("alert").filter({ hasText: /not found/i })).toBeVisible();
  expect(paths).toContain(`/v1/extractions/..%2Fdocuments%2F${documentId}`);
  expect(paths.filter((p) => p.startsWith("/v1/documents/"))).toEqual([]);

  // A bare ".." would be resolved by the browser (to /v1/): it is sent as an unknown id instead.
  paths.length = 0;
  await page.goto("/results/?id=..");
  await expect(page.getByRole("alert").filter({ hasText: /not found/i })).toBeVisible();
  expect(paths).toContain("/v1/extractions/%252E%252E");
  expect(paths).not.toContain("/v1/");
});

test("templates gallery lists all templates with fields", async ({ page }) => {
  await page.goto("/templates/");
  for (const name of ["invoice", "receipt", "purchase_order", "bank_statement", "resume", "contract", "utility_bill", "shipping_document", "insurance_document"]) {
    await expect(page.getByTestId(`template-${name}`)).toBeVisible();
  }
  await page.getByTestId("template-receipt").getByRole("button", { name: "Fields" }).click();
  await expect(page.getByTestId("template-receipt")).toContainText("merchant_name");
});

test("schema builder: start from a template, save, use in the playground", async ({ page }) => {
  await page.goto("/schemas/?from=purchase_order");
  await expect(page.getByLabel("Name", { exact: true })).toHaveValue(/purchase_order/);
  await expect(page.getByTestId("schema-preview")).toContainText('"po_number"');
  await page.getByLabel("Name", { exact: true }).fill("E2E purchase order");
  await page.getByTestId("save-schema").click();
  await expect(page.getByText('Saved "E2E purchase order".')).toBeVisible();
  const saved = page.getByTestId("saved-schemas").locator("li", { hasText: "E2E purchase order" });
  await saved.getByRole("link", { name: "Use" }).click();
  await expect(page).toHaveURL(/\/playground\/\?schema_id=/);
  await page.getByTestId("file-input").setInputFiles(path.join(FIXTURES, "purchase_order.pdf"));
  await page.getByTestId("start-extraction").click();
  await expect(page.getByTestId("result-viewer")).toBeVisible();
  const po = JSON.parse(fs.readFileSync(path.join(FIXTURES, "purchase_order.expected.json"), "utf8"));
  await expect(await fieldValue(page, "po_number")).toHaveText(po.po_number);
});

test("jobs history shows finished extractions and links to results", async ({ page }) => {
  await page.goto("/jobs/");
  await expect(page.getByTestId("job-row").first()).toBeVisible();
  await page.getByLabel("Filter by status").selectOption("succeeded");
  const row = page.getByTestId("job-row").first();
  await expect(row.getByTestId("status-badge")).toHaveText("succeeded");
  await row.getByRole("link", { name: "View" }).click();
  await expect(page).toHaveURL(/\/results\/\?id=/);
  await expect(page.getByTestId("result-viewer")).toBeVisible();
});

test("settings shows privacy mode and provider status without secrets", async ({ page }) => {
  await page.goto("/settings/");
  await expect(page.getByTestId("local-only")).toBeVisible();
  const providers = page.getByTestId("providers");
  await expect(providers).toContainText("ollama");
  await expect(providers).toContainText("not configured");
});

test("results: the page is titled with the document's file name and a cell's evidence opens from the keyboard", async ({ page, request }) => {
  const { extractionId } = await extract(request, path.join(FIXTURES, "invoice.pdf"));
  await page.goto(`/results/?id=${extractionId}`);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("invoice.pdf");
  await expect(page).toHaveTitle("Result · Persistora Extract");
  // Field names and line-item cells are buttons, so the evidence panel needs no mouse.
  const total = page.getByTestId("field-total_amount").getByRole("button", { name: "Total Amount" });
  await total.focus();
  await page.keyboard.press("Enter");
  await expect(total).toHaveAttribute("aria-pressed", "true");
  const cell = page.getByRole("button", { name: "Amount, row 1: show evidence" });
  await cell.focus();
  await page.keyboard.press("Enter");
  await expect(cell).toHaveAttribute("aria-pressed", "true");
  await expect(total).toHaveAttribute("aria-pressed", "false");
});
