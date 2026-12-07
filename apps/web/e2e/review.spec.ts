import fs from "node:fs";
import path from "node:path";

import { expect, test } from "@playwright/test";

import { extract } from "./support";

// Fictional invoice: subtotal 650.00 + "State levy (8%)" 52.00 = 702.00. The deterministic engine
// does not know that tax wording, so the bookkeeper enters the tax by hand.
const DEMO = path.resolve(__dirname, "../../../tests/fixtures/invoice_missed_tax.pdf");
const CSV_HEADER =
  "vendor_name,invoice_number,invoice_date,subtotal,tax,total_amount,corrected_fields,approved_by,approved_at,document,extraction_id";

test("review: a missed tax is entered from the page, approved, kept after reload and exported", async ({ page, request }) => {
  // Upload through the normal playground flow, with the file chooser.
  await page.goto("/playground/");
  const [chooser] = await Promise.all([page.waitForEvent("filechooser"), page.getByTestId("dropzone").click()]);
  await chooser.setFiles(DEMO);
  await expect(page.getByTestId("uploaded-doc")).toContainText("invoice_missed_tax.pdf");
  await page.getByLabel("Template").selectOption("invoice");
  await page.getByTestId("start-extraction").click();
  await expect(page.getByTestId("result-viewer")).toBeVisible();

  await page.getByTestId("review-invoice").click();
  await expect(page).toHaveURL(/\/review\/\?id=ext_/);
  const extractionId = new URL(page.url()).searchParams.get("id")!;

  // Tax was missed: it comes first, flagged, and the totals rule fails on the extracted values.
  await expect(page.getByTestId("review-status")).toHaveText("Not reviewed");
  await expect(page.locator("li[data-testid^='review-field-']").first()).toHaveAttribute("data-testid", "review-field-tax");
  const tax = page.getByTestId("review-field-tax");
  await expect(tax.getByTestId("field-review-status")).toHaveText("not found");
  const issues = page.getByTestId("review-issues");
  await expect(issues).toContainText("Tax: Not found by the extractor");
  await expect(issues).toContainText("Rule failed: subtotal + tax equals total_amount");
  await expect(page.getByTestId("download-approved")).toBeDisabled();
  await expect(page.getByTestId("approve")).toBeDisabled();

  // Selecting tax: there is no evidence box, but the page stays visible to find the value on.
  await tax.click();
  await expect(tax.getByTestId("no-evidence")).toBeVisible();
  await expect(page.getByTestId("page-image")).toBeVisible();
  // A field with evidence shows its source text and highlights its box on the page.
  const total = page.getByTestId("review-field-total_amount");
  await total.click();
  await expect(total.getByTestId("field-source")).toContainText("702.00");
  await expect(page.locator('[data-testid="evidence-box"][data-field="total_amount"]')).toHaveAttribute("data-active", "true");

  // Enter the tax from the page and save; validation runs again on the reviewed values.
  await page.getByTestId("reviewer").fill("Dana (bookkeeper)");
  await page.getByLabel("Tax", { exact: true }).fill("52.00");
  await page.getByTestId("save-review").click();
  await expect(page.getByTestId("review-message")).toContainText("Saved 1 correction");
  await expect(issues).toContainText("None. The reviewed values pass");
  await expect(tax.getByTestId("field-review-status")).toHaveText("passes checks");
  await expect(page.getByTestId("review-history")).toContainText("Dana (bookkeeper)changed Tax: empty → 52.00");

  // Approve, reload: the review is stored on the server, not in the page.
  await page.getByTestId("approve").click();
  await expect(page.getByTestId("review-status")).toHaveText("Approved");
  await page.reload();
  await expect(page.getByTestId("review-status")).toHaveText("Approved");
  await expect(page.getByLabel("Tax", { exact: true })).toHaveValue("52.00");
  await expect(page.getByTestId("approval-note")).toContainText("Dana (bookkeeper)");

  // The approved CSV holds the corrected amount.
  const [download] = await Promise.all([page.waitForEvent("download"), page.getByTestId("download-approved").click()]);
  expect(download.suggestedFilename()).toBe(`${extractionId}-approved.csv`);
  const lines = fs.readFileSync(await download.path(), "utf8").trim().split("\n");
  expect(lines[0]).toBe(CSV_HEADER);
  expect(lines[1]).toContain("Larkspur Paper & Print Co.,LPP-2041,2026-11-03,650.00,52.00,702.00,tax,Dana (bookkeeper),");

  // The approved JSON holds the corrected values too. The extractor's original output is a
  // separate download, named so nobody takes it for the approved values.
  const [jsonDl] = await Promise.all([page.waitForEvent("download"), page.getByTestId("download-approved-json").click()]);
  expect(jsonDl.suggestedFilename()).toBe(`${extractionId}-approved.json`);
  const approvedJson = JSON.parse(fs.readFileSync(await jsonDl.path(), "utf8"));
  expect(Number(approvedJson.approved_values.tax)).toBe(52);
  expect(Number(approvedJson.approved_values.total_amount)).toBe(702);
  expect(approvedJson.original_values.tax).toBeNull();
  await expect(page.getByTestId("download-original")).toHaveText(/original values, not reviewed/);

  // A second reviewer sees what the extractor returned and what changed; the original is intact.
  await expect(page.getByTestId("review-field-tax").getByTestId("original-value")).toHaveText("nothing");
  await expect(page.getByTestId("review-history").getByTestId("history-entry")).toHaveCount(2);
  const original = await (await request.get(`/v1/extractions/${extractionId}/export?format=json&corrected=false`)).json();
  expect(original.data.tax).toBeNull();
  expect(original.data.total_amount).toBe(702);

  // Changing an approved value requires approval again before the next approved export.
  await page.getByLabel("Vendor", { exact: true }).fill("Larkspur Paper and Print Co.");
  await page.getByTestId("save-review").click();
  await expect(page.getByTestId("review-status")).toHaveText("Changed after approval");
  await expect(page.getByTestId("download-approved")).toBeDisabled();
  await expect(page.getByTestId("download-approved-json")).toBeDisabled();
  expect((await request.get(`/v1/extractions/${extractionId}/review/export`)).status()).toBe(409);
  await page.getByTestId("approve").click();
  await expect(page.getByTestId("review-status")).toHaveText("Approved");
  await expect(page.getByTestId("download-approved")).toBeEnabled();
  await expect(page.getByTestId("download-approved-json")).toBeEnabled();
});

test("review: an amount is sent exactly as typed; the server's refusal shows on that field and nothing is stored", async ({ page, request }) => {
  const { extractionId } = await extract(request, DEMO);
  const reviewUrl = `/v1/extractions/${extractionId}/review`;
  const sent: unknown[] = [];
  page.on("request", (r) => {
    if (r.method() === "POST" && new URL(r.url()).pathname === `${reviewUrl}/corrections`) sent.push(r.postDataJSON());
  });
  await page.goto(`/review/?id=${extractionId}`);
  await page.getByTestId("reviewer").fill("Dana (bookkeeper)");
  const tax = page.getByTestId("review-field-tax");
  const taxBox = page.getByLabel("Tax", { exact: true });
  await expect(taxBox).toHaveAttribute("type", "text");
  await expect(taxBox).toHaveAttribute("inputmode", "decimal");

  // A decimal comma is not turned into 9156 (or into an empty value): it goes to the server as typed.
  await taxBox.fill("91,56");
  await page.getByTestId("save-review").click();
  await expect(tax.getByTestId("field-error")).toContainText("must be a number");
  await expect(taxBox).toHaveAttribute("aria-invalid", "true");
  await expect(taxBox).toHaveValue("91,56");
  expect(sent).toEqual([{ changes: { tax: "91,56" }, reviewer: "Dana (bookkeeper)" }]);
  let stored = await (await request.get(reviewUrl)).json();
  expect(stored.fields.find((f: { path: string }) => f.path === "tax").value).toBeNull();
  expect(stored.history).toHaveLength(0);

  // Thousands separators are not dropped either.
  await taxBox.fill("1,201.36");
  await expect(tax.getByTestId("field-error")).toHaveCount(0);
  await page.getByTestId("save-review").click();
  await expect(tax.getByTestId("field-error")).toBeVisible();
  expect(sent[1]).toEqual({ changes: { tax: "1,201.36" }, reviewer: "Dana (bookkeeper)" });
  stored = await (await request.get(reviewUrl)).json();
  expect(stored.fields.find((f: { path: string }) => f.path === "tax").value).toBeNull();

  // The amount as the server expects it is saved.
  await taxBox.fill("91.56");
  await page.getByTestId("save-review").click();
  await expect(page.getByTestId("review-message")).toContainText("Saved 1 correction");
  await expect(tax.getByTestId("field-error")).toHaveCount(0);
  stored = await (await request.get(reviewUrl)).json();
  expect(Number(stored.fields.find((f: { path: string }) => f.path === "tax").value)).toBe(91.56);
});

test("review: approving after someone else changed the invoice is refused; the screen reloads and says so", async ({ page, request }) => {
  const { extractionId } = await extract(request, DEMO);
  const reviewUrl = `/v1/extractions/${extractionId}/review`;
  const reviewPaths = new Set([reviewUrl, `${reviewUrl}/corrections`, `${reviewUrl}/approve`, `${reviewUrl}/duplicates`]);
  const approvals: { expected_version?: number }[] = [];
  // A server without review versions (before they were added) answers as the contract says:
  // version = number of review events; approve with another expected_version → 409 review_changed.
  // A server that has them is only observed.
  let native: boolean | null = null;
  await page.route(
    (url) => reviewPaths.has(url.pathname),
    async (route) => {
      const req = route.request();
      if (new URL(req.url()).pathname === `${reviewUrl}/approve`) {
        const body = req.postDataJSON();
        approvals.push(body);
        if (native) return route.continue();
        const version = (await (await request.get(reviewUrl)).json()).history.length;
        if (typeof body.expected_version === "number" && body.expected_version !== version) {
          return route.fulfill({
            status: 409,
            json: { error: { code: "review_changed", message: "The review changed", details: { current_version: version } } },
          });
        }
        const rest = { ...body };
        delete rest.expected_version;
        const res = await route.fetch({ postData: JSON.stringify(rest) });
        const json = await res.json();
        return route.fulfill({ response: res, json: res.ok() ? { ...json, version: json.history.length } : json });
      }
      const res = await route.fetch();
      const json = await res.json();
      if (native === null && res.ok()) native = typeof json.version === "number";
      return route.fulfill({ response: res, json: res.ok() && !native ? { ...json, version: json.history.length } : json });
    },
  );

  await page.goto(`/review/?id=${extractionId}`);
  await page.getByTestId("reviewer").fill("Dana (bookkeeper)");
  await page.getByLabel("Tax", { exact: true }).fill("52.00");
  await page.getByTestId("save-review").click();
  await expect(page.getByTestId("review-message")).toContainText("Saved 1 correction");

  // Meanwhile a colleague corrects the supplier in another window.
  const other = await request.post(`${reviewUrl}/corrections`, {
    data: { changes: { vendor_name: "Larkspur Paper and Print Co." }, reviewer: "Sam (colleague)" },
  });
  expect(other.ok()).toBeTruthy();

  // Dana approves what her screen shows: refused, nothing approved, the screen shows the change.
  await page.getByTestId("approve").click();
  await expect(page.getByTestId("review-changed")).toContainText("changed after you opened it");
  await expect(page.getByTestId("review-status")).not.toHaveText("Approved");
  await expect(page.getByLabel("Vendor", { exact: true })).toHaveValue("Larkspur Paper and Print Co.");
  await expect(page.getByTestId("review-history")).toContainText("Sam (colleague)");
  expect((await (await request.get(reviewUrl)).json()).status).not.toBe("approved");

  // Checked against the document: approve again, now for the values on screen.
  await page.getByTestId("approve").click();
  await expect(page.getByTestId("review-status")).toHaveText("Approved");
  await expect(page.getByTestId("review-changed")).toHaveCount(0);
  expect(approvals.map((a) => a.expected_version)).toEqual([1, 2]);
  const approved = await (await request.get(`${reviewUrl}/export?format=json`)).json();
  expect(approved.approved_values.vendor_name).toBe("Larkspur Paper and Print Co.");
});

test("review: a box edited while a save runs keeps its text; a date that is not YYYY-MM-DD stays visible", async ({ page, request }) => {
  const { extractionId } = await extract(request, DEMO);
  const reviewUrl = `/v1/extractions/${extractionId}/review`;
  // A date stored through the corrections API (or by a model) in another format.
  const result = await (await request.get(`/v1/extractions/${extractionId}/result`)).json();
  const put = await request.put(`/v1/extractions/${extractionId}/corrections`, {
    data: { data: { ...result.data, due_date: "03/12/2026" } },
  });
  expect(put.ok()).toBeTruthy();

  await page.goto(`/review/?id=${extractionId}`);
  // A date box would show nothing for it; the value stays readable (and fixable) as text.
  const due = page.locator("#review-due_date");
  await expect(due).toHaveAttribute("type", "text");
  await expect(due).toHaveValue("03/12/2026");
  await expect(page.locator("#review-invoice_date")).toHaveAttribute("type", "date");

  // Hold the save on the network while the reviewer goes on typing in another box.
  let release!: () => void;
  const held = new Promise<void>((resolve) => (release = resolve));
  await page.route(`**${reviewUrl}/corrections`, async (route) => {
    await held;
    await route.continue();
  });
  await page.getByTestId("reviewer").fill("Dana (bookkeeper)");
  await page.getByLabel("Tax", { exact: true }).fill("52.00");
  await page.getByTestId("save-review").click();
  const number = page.locator("#review-invoice_number");
  await number.fill("LPP-2041-B");
  release();
  await expect(page.getByTestId("review-message")).toContainText("Saved 1 correction");
  await expect(page.getByLabel("Tax", { exact: true })).toHaveValue("52.00");
  // Not saved, and not wiped: the text typed during the save is still there to save next.
  await expect(number).toHaveValue("LPP-2041-B");
  await expect(page.getByTestId("save-review")).toBeEnabled();
  const stored = await (await request.get(reviewUrl)).json();
  expect(stored.fields.find((f: { path: string }) => f.path === "invoice_number").value).toBe("LPP-2041");
});
