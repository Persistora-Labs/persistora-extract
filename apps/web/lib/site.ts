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

export const LINKS = {
  repo: REPO,
  docs: `${REPO}#documentation`,
  readme: `${REPO}#readme`,
  limitations: `${REPO}#limitations`,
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
