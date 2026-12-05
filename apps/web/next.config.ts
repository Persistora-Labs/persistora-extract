import type { NextConfig } from "next";

// Static export: the FastAPI server serves the built `out/` directory (single origin, no Node in production).
const config: NextConfig = {
  output: "export",
  trailingSlash: true,
  images: { unoptimized: true },
  reactStrictMode: true,
  poweredByHeader: false,
};

export default config;
