import fs from "node:fs";
import path from "node:path";

import { expect, test, type Locator, type Page } from "@playwright/test";

// The public website: a first-time visitor tries the precomputed sample, traces the total back
// to the original document, downloads the JSON and finds the quickstart. No backend exists, so
// any request outside the site (an API call, localhost, a CDN) is a failure.

const BASE = process.env.PERSISTORA_BASE_PATH ?? "/persistora-extract";
const ORIGIN = `http://127.0.0.1:${Number(process.env.SITE_PORT ?? 8798)}`;
const SAMPLES = path.resolve(__dirname, "../public/samples");
// The release the install commands are pinned to (RELEASE in lib/site.ts); the web package has the same version.
const RELEASE = `v${JSON.parse(fs.readFileSync(path.resolve(__dirname, "../package.json"), "utf8")).version}`;

type Bbox = [number, number, number, number];
interface Field {
  path: string;
  value: unknown;
  evidence: { page: number; text: string; bbox: Bbox } | null;
}
interface Result {
  data: Record<string, unknown>;
  fields: Field[];
  document: { pages: { number: number; width: number; height: number }[] };
}

function sample(name: string): Result {
  return JSON.parse(fs.readFileSync(path.join(SAMPLES, name, "result.json"), "utf8"));
}

function evidenceOf(result: Result, fieldPath: string) {
  const f = result.fields.find((x) => x.path === fieldPath);
  if (!f?.evidence) throw new Error(`no evidence for ${fieldPath}`);
  const page = result.document.pages.find((p) => p.number === f.evidence!.page)!;
  return { field: f, evidence: f.evidence, page };
}

/** Records console errors, failed requests, HTTP errors and any request that leaves the site. */
function watch(page: Page, allow: (url: string, status: number) => boolean = () => false) {
  const problems: string[] = [];
  page.on("console", (m) => {
    if (m.type() === "error" && !allow(m.location().url, 0)) problems.push(`console error: ${m.text()} (${m.location().url})`);
  });
  page.on("pageerror", (e) => problems.push(`page error: ${e.message}`));
  page.on("request", (r) => {
    const url = new URL(r.url());
    if (url.protocol === "data:" || url.protocol === "blob:") return;
    if (url.origin !== ORIGIN) problems.push(`request outside the site: ${r.url()}`);
    else if (!url.pathname.startsWith(`${BASE}/`)) problems.push(`request outside ${BASE}/: ${r.url()}`);
    if (/\/v1\/|\/health|\/ready/.test(url.pathname)) problems.push(`API request: ${r.url()}`);
  });
  page.on("requestfailed", (r) => {
    // A download navigation is reported as aborted once the download takes over.
    if (r.failure()?.errorText === "net::ERR_ABORTED" && r.url().endsWith(".json")) return;
    problems.push(`request failed: ${r.url()} ${r.failure()?.errorText}`);
  });
  page.on("response", (r) => r.status() >= 400 && !allow(r.url(), r.status()) && problems.push(`HTTP ${r.status()}: ${r.url()}`));
  return problems;
}

/** The box must sit on the page image exactly where the bounding box says (page units → pixels). */
async function expectAligned(box: Locator, image: Locator, bbox: Bbox, page: { width: number; height: number }) {
  // Measure only once the picture has loaded: before that it has no height to scale by.
  await expect.poll(() => image.evaluate((img) => img instanceof HTMLImageElement && img.complete && img.naturalWidth > 0 && img.getBoundingClientRect().height > 0)).toBe(true);
  const b = await box.boundingBox();
  const i = await image.boundingBox();
  expect(b, "box is rendered").not.toBeNull();
  expect(i, "image is rendered").not.toBeNull();
  const sx = i!.width / page.width;
  const sy = i!.height / page.height;
  const expected = { x: i!.x + bbox[0] * sx, y: i!.y + bbox[1] * sy, w: (bbox[2] - bbox[0]) * sx, h: (bbox[3] - bbox[1]) * sy };
  for (const [k, actual] of Object.entries({ x: b!.x, y: b!.y, w: b!.width, h: b!.height })) {
    expect(Math.abs(actual - expected[k as keyof typeof expected]), `${k}: ${actual} vs ${expected[k as keyof typeof expected]}`).toBeLessThan(1.5);
  }
  // Same aspect ratio as the page, so vertical and horizontal scales agree.
  expect(Math.abs(sx - sy) / sx).toBeLessThan(0.01);
}

async function expectTotalHighlighted(page: Page, result: Result) {
  const { evidence, page: info } = evidenceOf(result, "total_amount");
  const active = page.locator('[data-testid="evidence-box"][data-active="true"]');
  await expect(active).toHaveCount(1);
  await expect(active).toHaveAttribute("data-field", "total_amount");
  await expect(active).toBeVisible();
  await expectAligned(active, page.getByTestId("page-image"), evidence.bbox, info);
  // The close-up next to the field shows the same spot.
  const loupe = page.getByTestId("evidence-loupe");
  await expect(loupe).toBeVisible();
  await expectAligned(loupe.getByTestId("loupe-box"), loupe.locator("img"), evidence.bbox, info);
}

test("first visit: try the demo, trace the total, download the JSON, open the quickstart", async ({ page }) => {
  const invoice = sample("invoice-classic");
  const { evidence } = evidenceOf(invoice, "total_amount");
  const problems = watch(page);

  await page.goto(`${BASE}/`);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Supplier invoices to approved bills, checked against the source.");
  // The calls to action are above the fold: a pilot request and the workspace go to the hosted service.
  for (const id of ["cta-request-pilot", "cta-open-workspace", "cta-try-demo"]) await expect(page.getByTestId(id)).toBeInViewport();
  await expect(page.getByTestId("cta-request-pilot")).toHaveAttribute("href", "https://extract.persistoralab.com/#request-pilot");
  await expect(page.getByTestId("cta-open-workspace")).toHaveAttribute("href", "https://extract.persistoralab.com/sign-in/");
  await expect(page.getByTestId("cta-try-demo")).toHaveText(/Try the sample invoice/);
  await expect(page.getByTestId("uploads-notice")).toContainText("uploads nothing");
  await expect(page.getByTestId("uploads-notice")).toContainText("extract.persistoralab.com");

  await page.getByTestId("cta-try-demo").click();
  await expect(page).toHaveURL(`${ORIGIN}${BASE}/#demo`);
  await expect(page.getByRole("heading", { level: 2, name: "Trace a value back to its source" })).toBeInViewport();
  await expect(page.getByTestId("precomputed-note")).toContainText("Sample data");
  await expect(page.getByTestId("try-this")).toBeVisible();

  const total = page.getByTestId("sample-field-total_amount");
  await expect(total.getByTestId("field-value")).toHaveText(String(invoice.data.total_amount));
  await total.click();
  await expect(total).toHaveAttribute("aria-expanded", "true");
  const detail = page.getByTestId("evidence-detail");
  await expect(detail).toContainText(evidence.text);
  await expect(detail).toContainText(`Page ${evidence.page}, box`);
  await expect(page.getByTestId("evidence-panel")).toContainText(evidence.text);
  await expectTotalHighlighted(page, invoice);

  const [download] = await Promise.all([page.waitForEvent("download"), page.getByTestId("download-json").click()]);
  expect(download.suggestedFilename()).toBe("persistora-sample-invoice-classic.json");
  const exported = JSON.parse(fs.readFileSync((await download.path())!, "utf8"));
  expect(exported.data.total_amount).toBe(invoice.data.total_amount);
  expect(exported.fields.find((f: Field) => f.path === "total_amount").evidence).toEqual(evidence);
  expect(exported.validation.schema_valid).toBe(true);

  await page.getByTestId("uploads-notice").getByRole("link", { name: "run it on their own machine" }).click();
  const runLocally = page.locator("#run-locally");
  await expect(runLocally.getByRole("heading", { level: 2 })).toBeInViewport();
  await expect(runLocally).toContainText("docker compose up -d");
  await expect(runLocally).toContainText(`git clone --branch ${RELEASE} `);
  await page.getByTestId("open-quickstart").click();
  await expect(page).toHaveURL(`${ORIGIN}${BASE}/quickstart/`);
  await expect(page.getByRole("heading", { level: 1, name: "Quickstart" })).toBeVisible();
  await expect(page.locator("pre").first()).toContainText("docker compose up -d");
  await expect(page.locator("pre").first()).toContainText(`git clone --branch ${RELEASE} `);

  expect(problems).toEqual([]);
});

test("review demo: check the supplier, fix the currency, approve, export; unapproved stays out", async ({ page }) => {
  const invoice = sample("invoice-classic");
  const problems = watch(page);
  await page.goto(`${BASE}/#review-demo`);
  const demo = page.getByTestId("review-demo");
  await expect(demo).toBeVisible();

  // Three exceptions: the low-quality supplier, the currency the invoice does not print, the account code.
  await expect(page.getByTestId("review-demo-status")).toHaveText("3 items need attention");
  await expect(page.getByTestId("review-demo-approve")).toBeDisabled();
  await expect(page.getByTestId("review-demo-export-summary")).toContainText("Left out: this invoice, because it is not approved");
  await expect(page.getByTestId("review-demo-csv")).toHaveText(/^supplier_name,invoice_number,.*extraction_id\s*$/);
  await expect(page.getByTestId("review-demo-download")).toHaveAttribute("aria-disabled", "true");
  await expect(page.getByTestId("review-demo-origin-currency")).toHaveText("not found");

  // Evidence for the doubtful value, then the fixes. The original of a corrected value is kept.
  await expect(page.getByTestId("review-demo-field-vendor_name")).toContainText(invoice.fields.find((f) => f.path === "vendor_name")!.evidence!.text);
  await page.getByTestId("review-demo-check-supplier").check();
  await page.getByTestId("review-demo-input-currency").fill("usd");
  await expect(page.getByTestId("review-demo-input-currency")).toHaveValue("USD");
  await expect(page.getByTestId("review-demo-origin-currency")).toHaveText("entered");
  await page.getByTestId("review-demo-input-account_code").fill("6100");
  await page.getByTestId("review-demo-input-invoice_number").fill("A70786-1");
  await expect(page.getByTestId("review-demo-origin-invoice_number")).toHaveText("corrected");
  await expect(page.getByTestId("review-demo-field-invoice_number")).toContainText("Original kept: A70786");
  await page.getByTestId("review-demo-input-invoice_number").fill(String(invoice.data.invoice_number));
  await expect(page.getByTestId("review-demo-status")).toHaveText("Ready to approve");

  await page.getByTestId("review-demo-reviewer").fill("Sam Rivera");
  await page.getByTestId("review-demo-approve").click();
  await expect(page.getByTestId("review-demo-status")).toContainText("Approved by Sam Rivera");
  await expect(page.getByTestId("review-demo-export-summary")).toHaveText("1 approved bill in the export, 0 left out.");

  const [download] = await Promise.all([page.waitForEvent("download"), page.getByTestId("review-demo-download").click()]);
  expect(download.suggestedFilename()).toBe("sample-generic.csv");
  const lines = fs.readFileSync((await download.path())!, "utf8").trim().split(/\r?\n/);
  expect(lines[0]).toBe("supplier_name,invoice_number,invoice_date,due_date,currency,subtotal,tax_amount,total_amount,account_code,tax_code,description,source_document,extraction_id");
  expect(lines[1]).toBe(
    `${invoice.data.vendor_name},${invoice.data.invoice_number},${invoice.data.invoice_date},${invoice.data.due_date},USD,2727.98,545.60,3273.58,6100,,,invoice-classic.pdf,sample`,
  );

  // An edit after approval withdraws it, and the export is empty again.
  await page.getByTestId("review-demo-input-account_code").fill("6200");
  await expect(page.getByTestId("review-demo-notice")).toContainText("approval was withdrawn");
  await expect(page.getByTestId("review-demo-export-summary")).toContainText("not approved");
  await expect(page.getByTestId("review-demo-download")).toHaveAttribute("aria-disabled", "true");
  expect(problems).toEqual([]);
});

test("the highlight stays on the evidence when the preview resizes", async ({ page, isMobile }) => {
  test.skip(isMobile, "resizes a desktop window");
  const invoice = sample("invoice-classic");
  const problems = watch(page);
  await page.goto(`${BASE}/#demo`);
  await page.getByTestId("sample-field-total_amount").click();
  for (const width of [1440, 1100, 900, 600]) {
    await page.setViewportSize({ width, height: 900 });
    await expectTotalHighlighted(page, invoice);
  }
  expect(problems).toEqual([]);
});

test("receipt sample: OCR evidence for the total", async ({ page }) => {
  const receipt = sample("receipt-scanned");
  const { evidence } = evidenceOf(receipt, "total_amount");
  const problems = watch(page);
  await page.goto(`${BASE}/#sample`);
  const toggle = page.getByTestId("sample-switch-receipt-scanned");
  await toggle.click();
  await expect(toggle).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByTestId("sample-summary")).toContainText("OCR");
  await page.getByTestId("sample-field-total_amount").click();
  await expect(page.getByTestId("evidence-detail")).toContainText(evidence.text);
  await expectTotalHighlighted(page, receipt);
  // Selecting a box on the page selects its field.
  await page.locator('[data-testid="evidence-box"][data-field="subtotal"]').click();
  await expect(page.getByTestId("sample-field-subtotal")).toHaveAttribute("aria-expanded", "true");
  await expect(page.getByTestId("download-json")).toHaveAttribute("href", `${BASE}/samples/receipt-scanned/export.json`);
  expect(problems).toEqual([]);
});

test("keyboard: open the sample, select the total, copy the Docker quickstart", async ({ page, context }) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"], { origin: ORIGIN });
  const problems = watch(page);
  await page.goto(`${BASE}/`);

  await page.keyboard.press("Tab");
  await expect(page.getByRole("link", { name: "Skip to content" })).toBeFocused();

  await page.getByTestId("cta-try-demo").focus();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/#demo$/);

  const total = page.getByTestId("sample-field-total_amount");
  await total.focus();
  await page.keyboard.press("Enter");
  await expect(total).toHaveAttribute("aria-expanded", "true");
  await expect(page.getByTestId("evidence-detail")).toBeVisible();
  await page.keyboard.press("Space");
  await expect(total).toHaveAttribute("aria-expanded", "false");
  await page.keyboard.press("Space");
  await expect(total).toHaveAttribute("aria-expanded", "true");
  // Evidence boxes are mouse shortcuts; the keyboard path is the field list.
  await expect(page.locator('[data-testid="evidence-box"]').first()).toHaveAttribute("tabindex", "-1");

  const copy = page.getByRole("button", { name: "Copy: Docker quickstart" });
  await copy.focus();
  await page.keyboard.press("Enter");
  await expect(copy).toHaveText("Copied");
  const clipboard = await page.evaluate(() => navigator.clipboard.readText());
  // Windows clipboards turn line feeds into CRLF.
  expect(clipboard.replace(/\r\n/g, "\n")).toBe(
    `git clone --branch ${RELEASE} https://github.com/Persistora-Labs/persistora-extract\ncd persistora-extract\ndocker compose up -d`,
  );
  expect(problems).toEqual([]);
});

test("pages, images and internal links resolve under the base path", async ({ page, request }) => {
  const problems = watch(page);
  const internal = new Set<string>();
  for (const route of [`${BASE}/`, `${BASE}/quickstart/`, `${BASE}/guide/`]) {
    await page.goto(route);
    await page.waitForLoadState("networkidle");
    // Nothing is wider than the screen (a wide page breaks taps and zoom on phones).
    const widths = await page.evaluate(() => [document.documentElement.scrollWidth, document.documentElement.clientWidth]);
    expect(widths[0], `${route} has no horizontal overflow`).toBeLessThanOrEqual(widths[1]);
    const images = await page.locator("img").evaluateAll((els) =>
      (els as HTMLImageElement[]).map((img) => ({ src: img.src, ok: img.complete && img.naturalWidth > 0 })),
    );
    for (const img of images) expect(img.ok, img.src).toBe(true);
    const hrefs = await page.locator("a[href]").evaluateAll((els) => (els as HTMLAnchorElement[]).map((a) => a.href));
    for (const href of hrefs) {
      const url = new URL(href);
      if (url.origin === ORIGIN) {
        internal.add(url.pathname);
        continue;
      }
      expect(/^(localhost|127\.0\.0\.1|\[::1\])$/.test(url.hostname), `no links to a local server: ${href}`).toBe(false);
      expect(url.protocol, href).toBe("https:");
    }
  }
  for (const p of internal) {
    expect(p.startsWith(`${BASE}/`), `internal link inside the base path: ${p}`).toBe(true);
    const res = await request.get(p);
    expect(res.status(), p).toBe(200);
  }
  expect(problems).toEqual([]);
});

// Every page of the app except the website's own needs the API server. The list comes from app/
// on disk, so a page added to the self-hosted app later is covered without editing this test.
const APP_DIR = path.resolve(__dirname, "../app");
const WEBSITE_PAGES = new Set(["quickstart", "guide"]);
const SERVER_PAGES = fs
  .readdirSync(APP_DIR, { withFileTypes: true })
  .filter((d) => d.isDirectory() && fs.existsSync(path.join(APP_DIR, d.name, "page.tsx")) && !WEBSITE_PAGES.has(d.name))
  .map((d) => `/${d.name}/`)
  .sort();
const NOTICE = "This page is part of the self-hosted app";

test("server-only pages, opened directly, explain how to run the app instead of calling an API", async ({ page, request }) => {
  // The bookkeeping pages a visitor may reach from a shared link are among them.
  expect(SERVER_PAGES).toEqual(expect.arrayContaining(["/batches/", "/clients/", "/playground/", "/review/", "/settings/"]));
  const problems = watch(page);
  const direct = [
    ...SERVER_PAGES,
    "/review/?id=ext_example",
    "/batches/?id=bat_example&item=itm_example",
    "/batches/?client=cli_example",
    "/clients/?id=cli_example",
  ];
  for (const route of direct) {
    // The exported HTML already holds the notice, so it shows before scripts run (and to crawlers).
    const html = await request.get(`${BASE}${route}`);
    expect(html.status(), route).toBe(200);
    expect((await html.text()).includes(NOTICE), `${route} is exported with the notice`).toBe(true);

    await page.goto(`${BASE}${route}`);
    await expect(page.getByRole("heading", { level: 1, name: NOTICE }), route).toBeVisible();
    // A notice is not content: its own title, and kept out of search results.
    await expect(page, route).toHaveTitle(/Self-hosted app only · Persistora Extract$/);
    await expect(page.locator('head meta[name="robots"]'), route).toHaveAttribute("content", "noindex");
    await expect(page.locator('link[rel="canonical"]'), route).toHaveCount(0);
    const content = page.locator("#content");
    await expect(content.getByRole("link", { name: "Run locally" })).toHaveAttribute("href", `${BASE}/#run-locally`);
    // An invited bookkeeper who lands here is sent to the hosted workspace instead.
    await expect(page.getByTestId("hosted-workspace-path").getByRole("link")).toHaveAttribute("href", /^https:\/\/extract\.persistoralab\.com\/[a-z-]+\/$/);
    // Let link prefetches finish: leaving mid-request would abort them and count as a failure.
    await page.waitForLoadState("networkidle");
  }
  // Every app page is in the pinned release, so none says it is unreleased.
  for (const route of ["/batches/", "/clients/", "/review/", "/playground/", "/team/", "/invite/"]) {
    await page.goto(`${BASE}${route}`);
    await expect(page.getByTestId("unreleased-note"), route).toHaveCount(0);
    // Let link prefetches finish: leaving mid-request would abort them and count as a failure.
    await page.waitForLoadState("networkidle");
  }
  expect(problems).toEqual([]);
});

test("each public page has its own title, description, canonical URL and social preview", async ({ page, request }) => {
  const SITE = "https://persistora-labs.github.io/persistora-extract/";
  const pages = [
    { route: "/", title: /approved bills, checked against the source/, canonical: SITE },
    { route: "/quickstart/", title: /^Quickstart · Persistora Extract$/, canonical: `${SITE}quickstart/` },
    { route: "/guide/", title: /^Bookkeeper guide · Persistora Extract$/, canonical: `${SITE}guide/` },
  ];
  const titles = new Set<string>();
  for (const p of pages) {
    await page.goto(`${BASE}${p.route}`);
    await expect(page).toHaveTitle(p.title);
    titles.add(await page.title());
    await expect(page.locator('head link[rel="canonical"]')).toHaveAttribute("href", p.canonical);
    await expect(page.locator('head meta[name="description"]')).toHaveAttribute("content", /.{60,}/);
    await expect(page.locator('head meta[name="robots"]')).toHaveCount(0);
    const image = await page.locator('head meta[property="og:image"]').getAttribute("content");
    expect(image).toBe(`${SITE}social-preview.png`);
    await expect(page.locator('head meta[name="twitter:card"]')).toHaveAttribute("content", "summary_large_image");
  }
  expect(titles.size).toBe(pages.length);
  // The social preview is served by the site itself.
  const png = await request.get(`${BASE}/social-preview.png`);
  expect(png.status()).toBe(200);
  expect(png.headers()["content-type"]).toBe("image/png");
});

test("the bookkeeper guide: sample only, sample batch, no verified import, pricing on request", async ({ page }) => {
  const problems = watch(page);
  await page.goto(`${BASE}/guide/`);
  await expect(page.getByTestId("sample-only-banner")).toBeVisible();
  await expect(page.getByTestId("guide-sample-only")).toContainText("sample only");
  await expect(page.getByTestId("guide-verified-none")).toContainText("None verified yet");
  await expect(page.getByTestId("guide-pricing")).toHaveText(/^Contact us\./);
  await expect(page.getByTestId("guide-limits")).toContainText("invoices");
  await expect(page.getByTestId("guide-roles")).toContainText("Preparer");
  const [download] = await Promise.all([page.waitForEvent("download"), page.getByTestId("sample-batch-download").click()]);
  expect(download.suggestedFilename()).toBe("sample-supplier-invoices.zip");
  const zip = fs.readFileSync(await download.path());
  expect(zip.subarray(0, 2).toString()).toBe("PK");
  expect(zip).toEqual(fs.readFileSync(path.join(SAMPLES, "batch", "sample-supplier-invoices.zip")));
  expect(problems).toEqual([]);
});

test("mobile navigation opens, closes with Escape and reaches the quickstart", async ({ page, isMobile }) => {
  test.skip(!isMobile, "the menu button only shows on narrow screens");
  const problems = watch(page);
  await page.goto(`${BASE}/`);
  await page.waitForLoadState("networkidle");
  const button = page.getByRole("button", { name: "Menu" });
  await expect(button).toHaveAttribute("aria-expanded", "false");
  await button.click();
  const menu = page.getByRole("navigation", { name: "Mobile" });
  await expect(menu).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(menu).toBeHidden();
  await expect(button).toBeFocused();
  await button.click();
  await menu.getByRole("link", { name: "Quickstart" }).click();
  await expect(page).toHaveURL(`${ORIGIN}${BASE}/quickstart/`);
  await expect(page.getByRole("heading", { level: 1, name: "Quickstart" })).toBeVisible();
  await page.waitForLoadState("networkidle");
  expect(problems).toEqual([]);
});

test("unknown pages return 404 with the site's own styling", async ({ page }) => {
  const problems = watch(page, (url) => url === `${ORIGIN}${BASE}/no-such-page/`);
  const res = await page.goto(`${BASE}/no-such-page/`);
  expect(res?.status()).toBe(404);
  await expect(page.getByRole("link", { name: "Persistora Extract on GitHub" })).toBeVisible();
  await expect(page.getByRole("heading", { level: 1, name: "Page not found" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Go to the home page" })).toHaveAttribute("href", `${BASE}/`);
  expect(problems).toEqual([]);
});
