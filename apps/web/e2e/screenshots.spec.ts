import path from "node:path";

import { expect, test } from "@playwright/test";

// Regenerates docs/screenshots/*.png from the real app. Run with: SCREENSHOTS=1 npx playwright test screenshots
const OUT = path.resolve(__dirname, "../../../docs/screenshots");
const FIXTURES = path.resolve(__dirname, "../../../tests/fixtures");

test.skip(!process.env.SCREENSHOTS, "set SCREENSHOTS=1 to regenerate documentation screenshots");

test("documentation screenshots", async ({ page }) => {
  await page.goto("/");
  await page.screenshot({ path: path.join(OUT, "landing.png") });

  await page.getByTestId("sample-invoice-scanned").click();
  await expect(page.getByTestId("result-viewer")).toBeVisible({ timeout: 90_000 });
  await page.getByTestId("field-total_amount").click();
  await page.getByTestId("result-viewer").scrollIntoViewIfNeeded();
  await page.evaluate(() => window.scrollBy(0, -80));
  await page.screenshot({ path: path.join(OUT, "result-scanned-invoice.png") });

  await page.goto("/playground/");
  await page.getByTestId("file-input").setInputFiles(path.join(FIXTURES, "purchase_order.pdf"));
  await page.getByLabel("Template").selectOption("purchase_order");
  await page.screenshot({ path: path.join(OUT, "playground.png") });

  await page.goto("/templates/");
  await expect(page.getByTestId("template-invoice")).toBeVisible();
  await page.screenshot({ path: path.join(OUT, "templates.png") });

  await page.goto("/schemas/?from=invoice");
  await expect(page.getByTestId("schema-preview")).toContainText("invoice_number");
  await page.screenshot({ path: path.join(OUT, "schema-builder.png") });

  await page.goto("/jobs/");
  await expect(page.getByTestId("job-row").first()).toBeVisible();
  await page.screenshot({ path: path.join(OUT, "jobs.png") });

  await page.goto("/settings/");
  await expect(page.getByTestId("server-settings")).toBeVisible();
  await page.screenshot({ path: path.join(OUT, "settings.png") });
});

test("review screen screenshot", async ({ page }) => {
  await page.goto("/playground/");
  await page.getByTestId("file-input").setInputFiles(path.join(FIXTURES, "invoice_review_demo.pdf"));
  await page.getByLabel("Template").selectOption("invoice");
  await page.getByTestId("start-extraction").click();
  await page.getByTestId("review-invoice").click();
  await expect(page.getByTestId("review-field-tax")).toBeVisible();
  await page.getByTestId("reviewer").fill("Dana (bookkeeper)");
  await page.getByTestId("review-field-tax").click();
  await page.screenshot({ path: path.join(OUT, "review-invoice.png") });
});
