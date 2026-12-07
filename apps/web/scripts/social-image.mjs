// Regenerate site-assets/social-preview.png, the 1200×630 picture shown when the website is
// shared: the demo with the invoice total selected. Build and serve the website first:
//
//   npm run build:site && npm run serve:site      # in another terminal
//   node scripts/social-image.mjs [--url http://127.0.0.1:8798/persistora-extract/]
//
// Uses Playwright's Chromium, or an installed browser with PW_CHANNEL=msedge|chrome.
import path from "node:path";
import { parseArgs } from "node:util";

import { chromium } from "@playwright/test";

const { values } = parseArgs({ options: { url: { type: "string", default: "http://127.0.0.1:8798/persistora-extract/" } } });
const OUT = path.resolve("site-assets/social-preview.png");

const browser = await chromium.launch({ channel: process.env.PW_CHANNEL || undefined });
const page = await browser.newPage({ viewport: { width: 1200, height: 630 }, deviceScaleFactor: 1 });
await page.goto(values.url, { waitUntil: "networkidle" });
// Hide the site chrome so the picture is the headline over the demo.
await page.addStyleTag({ content: "header, [data-testid=trace-steps], [data-testid=precomputed-note] { display: none !important; }" });
await page.locator("#demo .site-eyebrow").evaluate((el) => (el.textContent = "Persistora Extract · open source, self-hosted · sample data"));
await page.getByTestId("sample-field-total_amount").click();
await page.locator('[data-testid="evidence-box"][data-active="true"]').waitFor();
await page.locator("#demo").evaluate((el) => window.scrollTo(0, el.getBoundingClientRect().top + window.scrollY - 24));
await page.screenshot({ path: OUT });
await browser.close();
console.log(`Wrote ${path.relative(process.cwd(), OUT)}`);
