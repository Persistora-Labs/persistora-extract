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

/** The release the website's install commands are pinned to. */
export const RELEASE = "v0.1.0-alpha.1";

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
