/**
 * Writes the content security policy of the exported website as a Caddy snippet.
 *
 *     node scripts/csp.mjs out csp.caddy
 *
 * Next.js puts small scripts into each page. Listing their hashes allows exactly those, so injected
 * scripts stay blocked. A policy without hashes would need 'unsafe-inline', which allows any.
 */
import { createHash } from "node:crypto";
import { globSync, readFileSync, writeFileSync } from "node:fs";
import path from "node:path";

const [folder, target] = process.argv.slice(2);
const hashes = new Set();
for (const page of globSync("**/*.html", { cwd: folder })) {
  const html = readFileSync(path.join(folder, page), "utf8");
  for (const [, attributes, code] of html.matchAll(/<script([^>]*)>([\s\S]*?)<\/script>/g)) {
    if (/\ssrc=/.test(attributes) || !code) continue;
    hashes.add(`'sha256-${createHash("sha256").update(code).digest("base64")}'`);
  }
}
if (!hashes.size) throw new Error(`No pages with scripts in ${folder}`);
const policy = [
  "default-src 'self'",
  `script-src 'self' ${[...hashes].sort().join(" ")}`,
  "style-src 'self' 'unsafe-inline'", // positions of boxes and lines
  "img-src 'self' data:",
  "media-src 'self' blob:",
  "connect-src 'self'",
  "object-src 'none'",
  "base-uri 'none'",
  "form-action 'self'",
  "frame-ancestors 'none'",
].join("; ");
writeFileSync(target, `header Content-Security-Policy "${policy}"\n`);
console.log(`${hashes.size} inline scripts allowed`);
