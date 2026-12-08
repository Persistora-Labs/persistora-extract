// Build the public website (GitHub Pages) into out-site/: the same app with PERSISTORA_SITE=public,
// served under PERSISTORA_BASE_PATH (default /persistora-extract). See next.config.ts.
import { spawnSync } from "node:child_process";
import { copyFileSync, cpSync, existsSync, readdirSync } from "node:fs";
import { createRequire } from "node:module";
import path from "node:path";

const require = createRequire(import.meta.url);
const OUT = path.resolve("out-site");
const env = {
  ...process.env,
  PERSISTORA_SITE: "public",
  PERSISTORA_BASE_PATH: process.env.PERSISTORA_BASE_PATH ?? "/persistora-extract",
  NEXT_TELEMETRY_DISABLED: "1",
};
const result = spawnSync(process.execPath, [require.resolve("next/dist/bin/next"), "build"], { stdio: "inherit", env });
if (result.status !== 0) process.exit(result.status ?? 1);

// The static export writes route-segment prefetch files as `__next.<route>/<segment>.txt`, while
// the client requests `__next.<route>.<segment>.txt`. The self-hosted server maps one onto the
// other (WebStaticFiles in src/persistora_extract/api/app.py); GitHub Pages cannot, so write the
// names the client asks for next to the originals.
function flatten(dir) {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    if (!entry.isDirectory()) continue;
    const full = path.join(dir, entry.name);
    if (entry.name.startsWith("__next.")) {
      for (const file of readdirSync(full, { recursive: true, withFileTypes: true })) {
        if (!file.isFile() || !file.name.endsWith(".txt")) continue;
        const rel = path.relative(full, path.join(file.parentPath, file.name));
        const flat = path.join(dir, `${entry.name}.${rel.split(path.sep).join(".")}`);
        if (!existsSync(flat)) copyFileSync(path.join(file.parentPath, file.name), flat);
      }
    } else if (entry.name !== "_next") {
      flatten(full);
    }
  }
}
flatten(OUT);

// Website-only files (the favicon and the social preview) live in site-assets/ rather than public/,
// so the self-hosted build and the release wheels do not carry them. The precomputed samples are in
// public/samples: a hosted server shows them to signed-out visitors (components/site/PublicHome.tsx).
cpSync(path.resolve("site-assets"), OUT, { recursive: true });
console.log(`Public website exported to ${path.relative(process.cwd(), OUT)}/ (base path ${env.PERSISTORA_BASE_PATH})`);
