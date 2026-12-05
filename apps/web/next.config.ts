import type { NextConfig } from "next";

// Static export: the FastAPI server serves the built `out/` directory (single origin, no Node in production).
//
// The same app also builds the public website (`npm run build:site`, deployed to GitHub Pages):
// PERSISTORA_SITE=public switches to the website's pages, which use a precomputed sample instead
// of the API, and PERSISTORA_BASE_PATH (e.g. /persistora-extract) serves it from a project path.
// The website is exported to out-site/ so it never overwrites the self-hosted build in out/.
// Without these variables the build is the self-hosted app, served at "/".
const site = process.env.PERSISTORA_SITE === "public";
const basePath = site ? (process.env.PERSISTORA_BASE_PATH ?? "").replace(/\/+$/, "") : "";
if (basePath && !/^\/[A-Za-z0-9._~/-]+$/.test(basePath)) {
  throw new Error(`PERSISTORA_BASE_PATH must look like "/persistora-extract", got "${basePath}"`);
}

const config: NextConfig = {
  output: "export",
  trailingSlash: true,
  images: { unoptimized: true },
  reactStrictMode: true,
  poweredByHeader: false,
  ...(site ? { distDir: "out-site" } : {}),
  ...(basePath ? { basePath, assetPrefix: basePath } : {}),
  env: {
    NEXT_PUBLIC_SITE: site ? "public" : "app",
    NEXT_PUBLIC_BASE_PATH: basePath,
  },
};

export default config;
