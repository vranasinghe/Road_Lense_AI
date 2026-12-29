/** Writes the licences that must travel with the website. Runs before every build. */
import { copyFileSync, existsSync, readdirSync, readFileSync, writeFileSync } from "node:fs";
import path from "node:path";

const root = path.resolve(import.meta.dirname, "..");
const lock = JSON.parse(readFileSync(path.join(root, "package-lock.json"), "utf8"));
const parts = [
  "Other software in the RoadLens website, with its licences.",
  "The font is Geist, copyright The Geist Project Authors, SIL Open Font License 1.1: https://openfontlicense.org",
  "The server's Python packages carry their own licences inside its container image. See docs/LICENSING.md.",
];
for (const [folder, entry] of Object.entries(lock.packages)) {
  // Optional packages are build tools for one system, which never reach a visitor.
  if (!folder || entry.dev || entry.optional || entry.devOptional) continue;
  const at = path.join(root, folder);
  if (!existsSync(at)) throw new Error(`Run npm ci first: ${folder} is missing`);
  const file = readdirSync(at).find((name) => /^(licen[cs]e|copying)(\.|$)/i.test(name));
  const text = file ? readFileSync(path.join(at, file), "utf8").trim() : "(no licence file)";
  const name = folder.split("node_modules/").at(-1);
  parts.push(`${"=".repeat(78)}\n${name} ${entry.version}, ${entry.license}\n\n${text}`);
}
writeFileSync(path.join(root, "public/third-party.txt"), parts.join("\n\n") + "\n");

// In an image build the licence is copied next to the frontend instead.
const license = [path.join(root, "../LICENSE"), path.join(root, "LICENSE")].find(existsSync);
if (!license) throw new Error("LICENSE not found");
copyFileSync(license, path.join(root, "public/LICENSE.txt"));
