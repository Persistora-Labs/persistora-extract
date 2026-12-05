# ADR 0008: Web UI as a static Next.js export served by the API

- Status: accepted
- Date: 2026-12-05

## Context

The product needs a web UI (playground, schema builder, jobs, results) without adding a Node.js
server to every deployment.

## Decision

Build the UI with Next.js, TypeScript and Tailwind, exported as static files (`output: "export"`)
and served by FastAPI from `PERSISTORA_WEB_DIR` on the same origin as the API. Pages use query
parameters instead of dynamic routes so they can be exported. The API key (when auth is on) is
kept in the browser's local storage and sent as a header; provider keys never reach the
browser.

## Consequences

- One container serves UI and API; no CORS configuration needed for the default setup.
- No server-side rendering; all data is fetched from the API in the browser.
- A small custom static-file handler maps Next.js prefetch file names to the exported files.
