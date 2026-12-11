import fs from "node:fs";
import path from "node:path";

import { expect, request as apiRequest, test, type Browser, type Page } from "@playwright/test";

import { FIXTURES } from "./support";

// A first-time visitor on a hosted server (authentication on, as on the Lightsail instance), in a
// fresh browser with no saved key: the branded home page and its precomputed sample work, the
// evidence for a value can be traced on the page, and nothing in the workspace is reachable,
// neither through the UI nor through the API. A second test signs in with the operator's key to
// show the boundary is the API key and not a broken page.
//
// The server is the second webServer in playwright.config.ts (PERSISTORA_API_KEYS set).

const AUTH_URL = process.env.E2E_AUTH_URL!;
const AUTH_KEY = process.env.E2E_AUTH_KEY!;
const SAMPLE = JSON.parse(
  fs.readFileSync(path.resolve(__dirname, "../public/samples/invoice-classic/result.json"), "utf8"),
) as { data: Record<string, unknown>; fields: { path: string; evidence: { text: string; page: number } | null; quality: { level: string } | null }[] };

/** A new browser context: no cookies, no local storage, so no API key. */
async function freshPage(browser: Browser): Promise<Page> {
  const context = await browser.newContext({ baseURL: AUTH_URL, storageState: undefined });
  return context.newPage();
}

/** Every API request the page makes, with its answer. */
function apiCalls(page: Page) {
  const calls: { method: string; path: string; status: number; auth: boolean }[] = [];
  page.on("response", (r) => {
    const url = new URL(r.url());
    if (url.pathname.startsWith("/v1/")) {
      calls.push({ method: r.request().method(), path: url.pathname, status: r.status(), auth: !!r.request().headers()["authorization"] });
    }
  });
  return calls;
}

test("anonymous visitor: branded home page, sample invoice, evidence and no workspace access", async ({ browser }) => {
  const page = await freshPage(browser);
  const calls = apiCalls(page);
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));

  await page.goto("/");
  expect(await page.evaluate(() => window.localStorage.length)).toBe(0);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Supplier invoices to approved bills, checked against the source.");
  // The bookkeeping workflow leads; both ways in are above the fold.
  await expect(page.getByTestId("cta-request-pilot")).toHaveText("Request a pilot");
  await expect(page.getByTestId("cta-request-pilot")).toHaveAttribute("href", /^mailto:pilots@example\.test\?subject=Pilot%20request/);
  await expect(page.getByTestId("cta-open-workspace")).toHaveText("Open your workspace");
  await expect(page.getByTestId("cta-open-workspace")).toHaveAttribute("href", "/sign-in/");
  await expect(page.getByTestId("cta-try-demo")).toHaveText(/Try the sample invoice/);
  for (const id of ["cta-request-pilot", "cta-open-workspace", "cta-try-demo"]) await expect(page.getByTestId(id)).toBeInViewport();
  await expect(page.getByTestId("workflow-steps").locator("li")).toHaveCount(5);
  await expect(page.getByTestId("uploads-notice")).toContainText("Real uploads go to this hosted service");
  await expect(page.getByTestId("uploads-notice")).toContainText("no cloud AI service sees them");
  await expect(page.getByTestId("pilot-request")).toHaveAttribute("href", /^mailto:pilots@example\.test/);

  // Public navigation only: the workspace (clients, batches, jobs, settings) is not offered.
  await expect(page.getByTestId("nav-sign-in")).toBeVisible();
  await expect(page.getByTestId("nav-workspace")).toHaveCount(0);
  const header = page.locator("header");
  for (const name of ["Clients", "Batches", "Jobs", "Settings", "Playground"]) {
    await expect(header.getByRole("link", { name, exact: true })).toHaveCount(0);
  }
  await expect(page.getByTestId("api-status")).toHaveCount(0);

  // The sample experience: precomputed, and labelled so.
  await page.getByTestId("cta-try-demo").click();
  await expect(page).toHaveURL(/#demo$/);
  await expect(page.getByTestId("precomputed-note")).toContainText("Sample data");
  await expect(page.getByTestId("precomputed-note")).toContainText("processed ahead of time");
  await expect(page.getByTestId("precomputed-note")).toContainText("Nothing is uploaded or processed on this page");
  const image = page.getByTestId("page-image");
  await expect(image).toBeVisible();
  expect(await image.evaluate((img: HTMLImageElement) => img.complete && img.naturalWidth > 0)).toBe(true);

  // Select the total: its box on the page is highlighted and the source text is shown.
  const total = SAMPLE.fields.find((f) => f.path === "total_amount")!;
  const totalRow = page.getByTestId("sample-field-total_amount");
  await expect(totalRow.getByTestId("field-value")).toHaveText(String(SAMPLE.data.total_amount));
  await totalRow.click();
  await expect(totalRow).toHaveAttribute("aria-expanded", "true");
  await expect(page.getByTestId("evidence-detail")).toContainText(total.evidence!.text);
  await expect(page.getByTestId("loupe-box")).toBeVisible();
  const active = page.locator('[data-testid="evidence-box"][data-active="true"]');
  await expect(active).toHaveCount(1);
  await expect(active).toHaveAttribute("data-field", "total_amount");

  // The highlight is clickable too: a box on the page selects its field.
  await page.locator('[data-testid="evidence-box"][data-field="invoice_number"]').click();
  await expect(page.getByTestId("sample-field-invoice_number")).toHaveAttribute("aria-expanded", "true");
  await expect(page.locator('[data-testid="evidence-box"][data-active="true"]')).toHaveAttribute("data-field", "invoice_number");

  // A field that needs review: the supplier has a low quality score.
  const flagged = SAMPLE.fields.filter((f) => f.quality?.level === "low" && f.evidence).map((f) => f.path);
  expect(flagged).toContain("vendor_name");
  await expect(page.getByTestId("sample-needs-review-count")).toContainText("need");
  await expect(page.getByTestId("needs-review-vendor_name")).toHaveText("Needs review");
  await expect(page.getByTestId("needs-review-total_amount")).toHaveCount(0);
  await page.getByTestId("sample-field-vendor_name").click();
  await expect(page.getByTestId("review-reason")).toContainText("quality score is low");

  // No upload anywhere on the public page.
  await expect(page.locator('input[type="file"]')).toHaveCount(0);

  // Workspace pages ask for a key and load no workspace data.
  // Each says what it is and how to get in: a key from the firm's contact, a pilot request, or setup.
  for (const route of ["/batches/", "/clients/", "/jobs/", "/settings/", "/playground/", "/review/?id=ext_000000000000000000000000"]) {
    await page.goto(route);
    await expect(page.getByTestId("sign-in")).toBeVisible();
    await expect(page.getByTestId("sign-in").getByRole("heading", { level: 1 })).toContainText("Sign in to open");
    await expect(page.getByLabel("E-mail address")).toBeVisible();
    await expect(page.getByTestId("sign-in-request-pilot")).toHaveAttribute("href", /^mailto:pilots@example\.test/);
    await expect(page.getByTestId("sign-in-help")).toContainText("persistora-extract keys create");
    await expect(page.locator('input[type="file"]')).toHaveCount(0);
  }

  // The only API calls the UI made: the access check without a key (refused) and the public
  // facts for the home page (contact, retention), which need no key and hold no workspace data.
  expect(calls.length).toBeGreaterThan(0);
  for (const c of calls) {
    if (c.path === "/v1/public-info") expect(c, JSON.stringify(c)).toMatchObject({ method: "GET", status: 200, auth: false });
    else expect(c, JSON.stringify(c)).toMatchObject({ method: "GET", path: "/v1/settings", status: 401, auth: false });
  }
  expect(errors).toEqual([]);
  await page.context().close();
});

test("a link to #request-pilot (the website's Request a pilot button) lands on the pilot section", async ({ browser }) => {
  // The hosted home page appears only after the access check, after the browser looked for the
  // anchor; the page scrolls to it itself.
  const page = await freshPage(browser);
  await page.goto("/#request-pilot");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await expect(page.locator("#request-pilot")).toBeInViewport();
  await expect(page.getByTestId("pilot-request")).toBeInViewport();
  await page.context().close();
});

test("anonymous API requests: no workspace data, no uploads, no sample runs", async () => {
  const anon = await apiRequest.newContext({ baseURL: AUTH_URL });
  for (const p of ["/v1/settings", "/v1/documents", "/v1/extractions", "/v1/batches", "/v1/clients", "/v1/samples", "/v1/templates", "/metrics"]) {
    expect((await anon.get(p)).status(), p).toBe(401);
  }
  const pdf = fs.readFileSync(path.join(FIXTURES, "invoice.pdf"));
  const upload = await anon.post("/v1/documents", { multipart: { file: { name: "invoice.pdf", mimeType: "application/pdf", buffer: pdf } } });
  expect(upload.status()).toBe(401);
  expect((await anon.post("/v1/samples/invoice-classic")).status()).toBe(401);
  expect((await anon.post("/v1/batches", { data: { name: "x" } })).status()).toBe(401);
  // Liveness and readiness stay public: they hold no data.
  expect((await anon.get("/health")).status()).toBe(200);
  expect((await anon.get("/ready")).status()).toBe(200);
  await anon.dispose();
});

test("signing in with the operator's key opens the workspace; a wrong key does not", async ({ browser }) => {
  const page = await freshPage(browser);
  await page.goto("/sign-in/?next=/batches/");
  // Staff sign in with e-mail and password; the operator's key is one click away.
  await expect(page.getByTestId("sign-in-email")).toBeVisible();
  await page.getByTestId("sign-in-use-key").click();
  await page.getByTestId("sign-in-key").fill("pex_not_a_real_key");
  await page.getByTestId("sign-in-submit").click();
  await expect(page.getByTestId("sign-in").getByRole("alert")).toContainText("did not accept");
  expect(await page.evaluate(() => window.localStorage.getItem("persistora.apiKey"))).toBeNull();

  await page.getByTestId("sign-in-key").fill(AUTH_KEY);
  await page.getByTestId("sign-in-submit").click();
  await expect(page).toHaveURL(/\/batches\/$/);
  await expect(page.getByRole("heading", { level: 1, name: "Batches" })).toBeVisible();
  await expect(page.getByTestId("nav-workspace")).toBeVisible();
  for (const name of ["Clients", "Batches", "Jobs", "Settings"]) {
    await expect(page.getByTestId("nav-workspace").getByRole("link", { name, exact: true })).toBeVisible();
  }

  // The home page is now the workspace's, and signing out returns to the public one.
  await page.goto("/");
  await expect(page.getByTestId("public-home")).toHaveCount(0);
  await expect(page.getByTestId("workspace-home")).toBeVisible();
  await expect(page.getByTestId("workspace-steps").locator("li")).toHaveCount(5);
  await page.getByTestId("nav-sign-out").click();
  await expect(page.getByTestId("public-home")).toBeVisible();
  expect(await page.evaluate(() => window.localStorage.getItem("persistora.apiKey"))).toBeNull();
  await page.context().close();
});
