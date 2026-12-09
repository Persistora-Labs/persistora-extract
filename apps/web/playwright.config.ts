import crypto from "node:crypto";
import os from "node:os";
import path from "node:path";

import { defineConfig, devices } from "@playwright/test";

// End-to-end tests run the real API server (Python) serving the exported UI from ./out.
// Build first: `npm run build`. Python: set PERSISTORA_PYTHON to the interpreter with the
// package installed (defaults to "python"). Browser: PW_CHANNEL=msedge|chrome uses an
// installed browser; otherwise Playwright's Chromium (`npx playwright install chromium`).
const PORT = Number(process.env.E2E_PORT ?? 8799);
const python = process.env.PERSISTORA_PYTHON ?? "python";
const dataDir = path.join(os.tmpdir(), `persistora-e2e-${process.pid}`);

// A second server with authentication on, as a hosted instance runs: e2e/public-home.spec.ts
// visits it without a key. The key is made up per run and only reaches the tests through the
// environment (test workers inherit it), never the browser of the anonymous test.
const AUTH_PORT = Number(process.env.E2E_AUTH_PORT ?? PORT + 1);
process.env.E2E_AUTH_URL = `http://127.0.0.1:${AUTH_PORT}`;
process.env.E2E_AUTH_KEY ??= `pex_e2e_${crypto.randomBytes(24).toString("hex")}`;
// A second firm's workspace on the same server (e2e/pilot-workflow.spec.ts checks the boundary).
process.env.E2E_AUTH_KEY_OTHER ??= `pex_e2e_${crypto.randomBytes(24).toString("hex")}`;
// e2e/staff-beta.spec.ts invites staff accounts with the CLI, on this server's database.
process.env.E2E_AUTH_DATA_DIR ??= `${dataDir}-auth`;
process.env.E2E_PYTHON = python;

export default defineConfig({
  testDir: "./e2e",
  timeout: 120_000,
  expect: { timeout: 60_000 },
  fullyParallel: false,
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [["github"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL: `http://127.0.0.1:${PORT}`,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
    ...devices["Desktop Chrome"],
    viewport: { width: 1440, height: 900 },
    channel: process.env.PW_CHANNEL || undefined,
    acceptDownloads: true,
  },
  webServer: [
    {
      command: `"${python}" -m persistora_extract.cli serve --port ${PORT} --web-dir out`,
      url: `http://127.0.0.1:${PORT}/ready`,
      timeout: 120_000,
      reuseExistingServer: false,
      env: {
        PERSISTORA_DATA_DIR: dataDir,
        PERSISTORA_RATE_LIMIT_PER_MINUTE: "100000",
      },
    },
    {
      command: `"${python}" -m persistora_extract.cli serve --port ${AUTH_PORT} --web-dir out`,
      url: `http://127.0.0.1:${AUTH_PORT}/ready`,
      timeout: 120_000,
      reuseExistingServer: false,
      env: {
        PERSISTORA_DATA_DIR: `${dataDir}-auth`,
        PERSISTORA_RATE_LIMIT_PER_MINUTE: "100000",
        PERSISTORA_API_KEYS: `e2e:${process.env.E2E_AUTH_KEY},e2e-other:${process.env.E2E_AUTH_KEY_OTHER}`,
        PERSISTORA_PILOT_CONTACT: "pilots@example.test",
      },
    },
  ],
});
