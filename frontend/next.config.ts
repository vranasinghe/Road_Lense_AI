import { existsSync, readFileSync } from "node:fs";
import { parseEnv } from "node:util";
import type { NextConfig } from "next";

// Settings are in the repository's .env. Take only this one, so no server secret can reach the build.
const shared = existsSync("../.env") ? parseEnv(readFileSync("../.env", "utf8")) : {};
const api =
  process.env.NEXT_PUBLIC_API_URL ?? shared.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000";
/** For the containers: plain files, which need no Node.js server. Their headers come from Caddy. */
const files = process.env.ROADLENS_STATIC === "1";
const dev = process.env.NODE_ENV === "development";

const contentSecurityPolicy = [
  "default-src 'self'",
  // Next.js needs inline scripts without per-request nonces; eval is for development only.
  `script-src 'self' 'unsafe-inline'${dev ? " 'unsafe-eval'" : ""}`,
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data:",
  "media-src 'self' blob:",
  `connect-src 'self' ${api} ${api.replace(/^http/, "ws")}${dev ? " ws:" : ""}`,
  "object-src 'none'",
  "base-uri 'none'",
  "form-action 'self'",
  "frame-ancestors 'none'",
].join("; ");

const nextConfig: NextConfig = {
  env: {
    NEXT_PUBLIC_API_URL: api,
    NEXT_PUBLIC_SOURCE_URL:
      process.env.NEXT_PUBLIC_SOURCE_URL ?? "https://github.com/vranasinghe/Road-Lense-AI",
    NEXT_PUBLIC_COMMIT: process.env.NEXT_PUBLIC_COMMIT ?? "",
  },
  ...(files && { output: "export" }),
  poweredByHeader: false,
  allowedDevOrigins: ["127.0.0.1"],
  turbopack: {
    rules: { "*.css": { loaders: ["@tailwindcss/turbopack"], as: "*.css" } },
  },
  headers: files
    ? undefined
    : async () => [
        {
          source: "/:path*",
          headers: [
            { key: "Content-Security-Policy", value: contentSecurityPolicy },
            { key: "Permissions-Policy", value: "camera=(self), microphone=(), geolocation=()" },
            { key: "Referrer-Policy", value: "no-referrer" },
            { key: "X-Content-Type-Options", value: "nosniff" },
            { key: "X-Frame-Options", value: "DENY" },
            { key: "Cross-Origin-Opener-Policy", value: "same-origin" },
          ],
        },
      ],
};

export default nextConfig;
