// Build-time switches for the public website. The self-hosted app (served by the API at "/")
// is the default build; `npm run build:site` builds the public website, which has no backend
// and is served from a project path such as /persistora-extract on GitHub Pages.

/** True only in the public website build (no API, precomputed sample). */
export const PUBLIC_SITE = process.env.NEXT_PUBLIC_SITE === "public";

/** Path prefix of the public website ("" in the self-hosted app). */
export const BASE_PATH = process.env.NEXT_PUBLIC_BASE_PATH ?? "";

/** Prefix a site-relative path for plain <a>/<img> tags (next/link adds the base path itself). */
export function withBase(path: string): string {
  return `${BASE_PATH}${path}`;
}

export const REPO = "https://github.com/Persistora-Labs/persistora-extract";
export const SITE_URL = "https://persistora-labs.github.io/persistora-extract/";
export const DB_SITE_URL = "https://persistora-labs.github.io/persistora-db/";

/**
 * The hosted service where invited firms upload real invoices. The public website links its
 * "Open your workspace" and "Request a pilot" buttons there; override at build time with
 * NEXT_PUBLIC_HOSTED_APP_URL (no trailing slash).
 */
export const HOSTED_APP_URL = (process.env.NEXT_PUBLIC_HOSTED_APP_URL ?? "https://extract.persistoralab.com").replace(/\/+$/, "");

/** The release the website's install commands are pinned to. */
export const RELEASE = "v0.1.0-beta.1";

export const LINKS = {
  repo: REPO,
  docs: `${REPO}#documentation`,
  readme: `${REPO}#readme`,
  limitations: `${REPO}#limitations`,
  release: `${REPO}/releases/tag/${RELEASE}`,
  releaseNotes: `${REPO}/blob/main/docs/releases/${RELEASE}.md`,
  changelog: `${REPO}/blob/main/CHANGELOG.md`,
  bookkeeping: `${REPO}/blob/main/docs/pilot/BOOKKEEPING_QUICKSTART.md`,
  benchmarks: `${REPO}/tree/main/benchmarks/results`,
  benchmarksSynthetic: `${REPO}/blob/main/benchmarks/results/LATEST.md`,
  benchmarksReceipts: `${REPO}/blob/main/benchmarks/results/CORD_RECEIPTS.md`,
  api: `${REPO}/blob/main/docs/API.md`,
  configuration: `${REPO}/blob/main/docs/CONFIGURATION.md`,
  security: `${REPO}/blob/main/SECURITY.md`,
  roadmap: `${REPO}/blob/main/ROADMAP.md`,
  license: `${REPO}/blob/main/LICENSE`,
  sampleGenerator: `${REPO}/blob/main/scripts/build_site_sample.py`,
  pilotLaunch: `${REPO}/blob/main/docs/pilot/PILOT_LAUNCH.md`,
  accountingImport: `${REPO}/blob/main/docs/pilot/ACCOUNTING_IMPORT.md`,
  selfHostKeys: `${REPO}/blob/main/docs/pilot/BOOKKEEPING_QUICKSTART.md#privacy-and-access`,
  hostedSignIn: `${HOSTED_APP_URL}/sign-in/`,
  /** The hosted home page's pilot section, which carries the operator's contact (PERSISTORA_PILOT_CONTACT). */
  hostedPilot: `${HOSTED_APP_URL}/#request-pilot`,
  /** The bookkeeper guide on the hosted service (it shows that server's support contact). */
  hostedGuide: `${HOSTED_APP_URL}/guide/`,
};

/**
 * The batch size and file limits the guide promises, from the load test in
 * docs/pilot/RELEASE_EVIDENCE.md (scripts/beta_rehearsal.py load). Change them only with a new
 * measurement.
 */
// Measured by `python scripts/beta_rehearsal.py load --files 200` (docs/pilot/RELEASE_CHECKLIST.md):
// 200 one-page digital PDFs in one batch, every result in under 5 minutes on a 4-core test machine.
// Not yet measured on the hosted server or with scans.
export const TESTED_LIMITS = {
  batchFiles: 200,
  maxFileMb: 25,
  maxPages: 100,
  note: "one-page digital PDFs, all read in about 5 minutes on a 4-core test server; scans take longer",
};

/**
 * Metadata for a page of the self-hosted app. On the public website the page is only a notice
 * that explains how to run the app (PublicRouteGuard), so it is titled as such and not indexed.
 */
export function appPageMetadata(title: string): { title: string; robots?: { index: boolean } } {
  return PUBLIC_SITE
    ? { title: `${title} · Self-hosted app only · Persistora Extract`, robots: { index: false } }
    : { title: `${title} · Persistora Extract` };
}

/** Absolute URL of a page of the public website, for canonical links and social previews. */
export function siteUrl(path: string): string {
  return new URL(path.replace(/^\/+/, ""), SITE_URL).toString();
}

/** The social preview: a 1200×630 picture of the demo, made from the built site by scripts/social-image.mjs. */
export const SOCIAL_IMAGE = {
  url: siteUrl("/social-preview.png"),
  width: 1200,
  height: 630,
  alt: "Persistora Extract: an invoice total linked to the box on the page it was read from",
};
