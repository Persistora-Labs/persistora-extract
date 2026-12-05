import { defineConfig, devices } from "@playwright/test";

// Browser tests for the public website (the GitHub Pages build). Build it first with
// `npm run build:site`; the export in out-site/ is served under the project path the way GitHub
// Pages serves it. Nothing here needs Python or the API server. Browser: PW_CHANNEL=msedge|chrome
// uses an installed browser; otherwise Playwright's Chromium (`npx playwright install chromium`).
const PORT = Number(process.env.SITE_PORT ?? 8798);
const BASE_PATH = process.env.PERSISTORA_BASE_PATH ?? "/persistora-extract";
const channel = process.env.PW_CHANNEL || undefined;

export default defineConfig({
  testDir: "./e2e-site",
  timeout: 60_000,
  expect: { timeout: 15_000 },
  fullyParallel: true,
  retries: process.env.CI ? 1 : 0,
  outputDir: "test-results/site",
  reporter: process.env.CI ? [["github"], ["html", { open: "never", outputFolder: "playwright-report-site" }]] : "list",
  use: {
    baseURL: `http://127.0.0.1:${PORT}`,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
    acceptDownloads: true,
  },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 }, channel } },
    { name: "mobile", use: { ...devices["Pixel 7"], channel } },
  ],
  webServer: {
    command: `node scripts/serve-site.mjs --dir out-site --base ${BASE_PATH} --port ${PORT}`,
    url: `http://127.0.0.1:${PORT}${BASE_PATH}/`,
    timeout: 30_000,
    reuseExistingServer: !process.env.CI,
  },
});
