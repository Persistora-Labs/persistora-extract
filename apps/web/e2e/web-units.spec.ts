import { expect, test } from "@playwright/test";

import { api, ApiError, errorText, seg } from "../lib/api";
import { backoffMs, formatAmount, isAmountField, isTransient } from "../lib/hooks";

// The web app's pure logic, run by Playwright without a browser or a server: what the screens
// show for amounts and errors, and what the API client sends.

type Call = { url: string; body: unknown };

/** Replace fetch for one test: answers come from ``reply``; every call is recorded. */
function stubFetch(reply: (url: string) => unknown) {
  const calls: Call[] = [];
  const original = globalThis.fetch;
  globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    calls.push({ url, body: typeof init?.body === "string" ? JSON.parse(init.body) : null });
    return new Response(JSON.stringify(reply(url)), { status: 200, headers: { "Content-Type": "application/json" } });
  }) as typeof fetch;
  return { calls, restore: () => (globalThis.fetch = original) };
}

test("amounts are displayed with separators, 2 to 4 decimals and the currency code; nothing else changes", () => {
  expect(formatAmount(702.5)).toBe("702.50");
  expect(formatAmount(702)).toBe("702.00");
  expect(formatAmount(1201.36)).toBe("1,201.36");
  expect(formatAmount(10.005)).toBe("10.005");
  expect(formatAmount(1201.3612)).toBe("1,201.3612");
  expect(formatAmount(1234567.1, "USD")).toBe("USD 1,234,567.10");
  expect(formatAmount(-52, "EUR")).toBe("EUR -52.00");
  expect(formatAmount("10.0050")).toBe("10.005");
  expect(formatAmount(509.64, null)).toBe("509.64");
  expect(formatAmount(509.64, "usd?")).toBe("509.64");
  // Not a number: shown as it is.
  expect(formatAmount(null)).toBe("");
  expect(formatAmount("n/a")).toBe("n/a");
  expect(formatAmount("91,56")).toBe("91,56");
  expect(isAmountField("total_amount")).toBe(true);
  expect(isAmountField("line_items[2].unit_price")).toBe(true);
  expect(isAmountField("line_items[2].quantity")).toBe(false);
  expect(isAmountField("invoice_number")).toBe(false);
});

test("errors: the per-field messages of a 422 and a plain message for a file over the limit", () => {
  const invalid = new ApiError(422, "invalid_request", "Request validation failed", "req1", {
    errors: [
      { loc: ["body", "default_currency"], message: "Value error, must be a three-letter ISO 4217 code such as USD" },
      { loc: ["body", "name"], message: "String should have at most 200 characters" },
    ],
  });
  expect(errorText(invalid)).toBe(
    "Request validation failed: default_currency: must be a three-letter ISO 4217 code such as USD; name: String should have at most 200 characters (invalid_request)",
  );
  expect(errorText(new ApiError(422, "invalid_value", "'tax' must be a number", null, { field: "tax" }))).toBe("'tax' must be a number (invalid_value)");
  const tooLarge = errorText(new ApiError(413, "file_too_large", "Request body exceeds the upload limit"));
  expect(tooLarge).toContain("The file is larger than this server accepts. It was not uploaded.");
  const withLimit = errorText(new ApiError(413, "file_too_large", "File is 30000000 bytes", null, { size_bytes: 30_000_000, limit_bytes: 25 * 1024 * 1024 }));
  expect(withLimit).toContain("(up to 25 MB per file)");
});

test("ids from data or the address are sent as one encoded path segment", async () => {
  expect(seg("ext_123")).toBe("ext_123");
  expect(seg("../documents/doc_x")).toBe("..%2Fdocuments%2Fdoc_x");
  expect(seg("a b?c#d")).toBe("a%20b%3Fc%23d");
  // A whole "." or ".." would be resolved by the browser even as %2E: its dots are encoded twice.
  expect(seg("..")).toBe("%252E%252E");
  expect(seg(".")).toBe("%252E");
  expect(seg("%2E%2E")).toBe("%252E%252E");
  expect(seg("...")).toBe("...");
  const f = stubFetch(() => ({}));
  try {
    await api.result("../documents/doc_x");
    await api.retryBatchItem("bat_1", "../../extractions/ext_2");
    await api.review("..");
  } finally {
    f.restore();
  }
  expect(f.calls.map((c) => c.url)).toEqual([
    "/v1/extractions/..%2Fdocuments%2Fdoc_x/result",
    "/v1/batches/bat_1/items/..%2F..%2Fextractions%2Fext_2/retry",
    "/v1/extractions/%252E%252E/review",
  ]);
  // What the browser makes of them: still one segment under /v1/extractions/.
  for (const c of f.calls) expect(new URL(c.url, "http://x").pathname).toBe(c.url);
});

test("approval sends expected_version only when the server gave the review a version", async () => {
  const f = stubFetch(() => ({ object: "review" }));
  try {
    await api.reviewApprove("ext_1", "Dana", false, undefined);
    await api.reviewApprove("ext_1", "Dana", true, 3);
    await api.reviewApprove("ext_1", "Dana", false, 0);
  } finally {
    f.restore();
  }
  expect(f.calls.map((c) => c.body)).toEqual([
    { reviewer: "Dana", acknowledge_issues: false },
    { reviewer: "Dana", acknowledge_issues: true, expected_version: 3 },
    { reviewer: "Dana", acknowledge_issues: false, expected_version: 0 },
  ]);
});

test("client and batch lists follow next_cursor to the last page", async () => {
  const f = stubFetch((url) => {
    const cursor = new URL(url, "http://x").searchParams.get("cursor");
    if (!cursor) return { object: "list", data: Array.from({ length: 100 }, (_, i) => ({ id: `c${i}` })), has_more: true, next_cursor: "p2" };
    return { object: "list", data: [{ id: "c100" }], has_more: false, next_cursor: null };
  });
  try {
    expect((await api.clients()).map((c) => c.id)).toHaveLength(101);
    expect(await api.batches("cli_1")).toHaveLength(101);
  } finally {
    f.restore();
  }
  expect(f.calls.map((c) => c.url)).toEqual([
    "/v1/clients?limit=100",
    "/v1/clients?limit=100&cursor=p2",
    "/v1/batches?client_id=cli_1&limit=100",
    "/v1/batches?client_id=cli_1&limit=100&cursor=p2",
  ]);
});

test("polling retries what can pass (no connection, 5xx, 429) with growing waits, not a 404", () => {
  expect(isTransient(new ApiError(0, "network_error", "Cannot reach the API"))).toBe(true);
  expect(isTransient(new ApiError(503, "http_error", "Service Unavailable"))).toBe(true);
  expect(isTransient(new ApiError(429, "rate_limited", "Too many requests"))).toBe(true);
  expect(isTransient(new ApiError(404, "not_found", "Extraction not found"))).toBe(false);
  expect(isTransient(new Error("boom"))).toBe(false);
  expect([1, 2, 3, 4, 5, 6, 10].map(backoffMs)).toEqual([1000, 2000, 4000, 8000, 15000, 15000, 15000]);
});
