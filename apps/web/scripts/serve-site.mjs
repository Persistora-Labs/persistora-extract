// Serve the exported public website (out-site/) under its project path, the way GitHub Pages
// does: /persistora-extract/ → index.html, directories redirect to a trailing slash, unknown
// paths get 404.html with status 404. For local previews and the Playwright site tests only.
//
//   node scripts/serve-site.mjs [--dir out-site] [--base /persistora-extract] [--port 8798]
import { createReadStream } from "node:fs";
import { stat } from "node:fs/promises";
import http from "node:http";
import path from "node:path";
import { parseArgs } from "node:util";

const { values } = parseArgs({
  options: {
    dir: { type: "string", default: "out-site" },
    base: { type: "string", default: process.env.PERSISTORA_BASE_PATH ?? "/persistora-extract" },
    port: { type: "string", default: process.env.SITE_PORT ?? "8798" },
    host: { type: "string", default: "127.0.0.1" },
  },
});

const root = path.resolve(values.dir);
const base = values.base.replace(/\/+$/, "");
const TYPES = {
  ".html": "text/html; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".json": "application/json; charset=utf-8",
  ".txt": "text/plain; charset=utf-8",
  ".svg": "image/svg+xml",
  ".png": "image/png",
  ".jpg": "image/jpeg",
  ".ico": "image/x-icon",
  ".woff2": "font/woff2",
  ".map": "application/json; charset=utf-8",
};

async function fileAt(p) {
  try {
    const s = await stat(p);
    return s;
  } catch {
    return null;
  }
}

function send(res, status, file, method) {
  res.writeHead(status, {
    "Content-Type": TYPES[path.extname(file)] ?? "application/octet-stream",
    "Cache-Control": "no-cache",
  });
  if (method === "HEAD") return res.end();
  createReadStream(file).pipe(res);
}

async function notFound(res, method) {
  const page = path.join(root, "404.html");
  if (await fileAt(page)) return send(res, 404, page, method);
  res.writeHead(404, { "Content-Type": "text/plain" }).end("Not found");
}

const server = http.createServer(async (req, res) => {
  const method = req.method ?? "GET";
  if (method !== "GET" && method !== "HEAD") return res.writeHead(405).end();
  const url = new URL(req.url ?? "/", "http://localhost");
  let pathname;
  try {
    pathname = decodeURIComponent(url.pathname);
  } catch {
    return res.writeHead(400).end();
  }
  if (pathname === base) return res.writeHead(301, { Location: `${base}/${url.search}` }).end();
  if (!pathname.startsWith(`${base}/`)) return notFound(res, method);

  const target = path.resolve(root, `.${pathname.slice(base.length)}`);
  if (target !== root && !target.startsWith(root + path.sep)) return notFound(res, method);

  const s = await fileAt(target);
  if (s?.isDirectory()) {
    if (!pathname.endsWith("/")) return res.writeHead(301, { Location: `${pathname}/${url.search}` }).end();
    const index = path.join(target, "index.html");
    return (await fileAt(index)) ? send(res, 200, index, method) : notFound(res, method);
  }
  if (s?.isFile()) return send(res, 200, target, method);
  const html = `${target}.html`;
  if (await fileAt(html)) return send(res, 200, html, method);
  return notFound(res, method);
});

server.listen(Number(values.port), values.host, () => {
  console.log(`Serving ${root} at http://${values.host}:${values.port}${base}/`);
});
