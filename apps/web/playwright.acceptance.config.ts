import { defineConfig, devices } from "@playwright/test";

// Clean-install acceptance: the spec starts (and restarts) the installed `persistora-extract`
// itself, so there is no webServer here. Run it through scripts/clean_install_acceptance.py,
// which builds the wheel, installs it in a new virtual environment and sets PERSISTORA_PYTHON.
export default defineConfig({
  testDir: "./acceptance",
  timeout: 30 * 60_000,
  expect: { timeout: 120_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: process.env.CI ? [["github"], ["html", { open: "never", outputFolder: "playwright-report-acceptance" }]] : "list",
  use: {
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
    ...devices["Desktop Chrome"],
    viewport: { width: 1440, height: 900 },
    channel: process.env.PW_CHANNEL || undefined,
    acceptDownloads: true,
  },
});
