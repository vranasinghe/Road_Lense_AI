import { execFileSync } from "node:child_process";
import { existsSync } from "node:fs";
import path from "node:path";
import { FIXTURES } from "./camera";

export default function setup() {
  if (existsSync(path.join(FIXTURES, "cross.mjpeg"))) return;
  execFileSync("uv", ["run", "--locked", "python", "../scripts/make_e2e_camera.py", FIXTURES], {
    cwd: path.resolve("../backend"),
    stdio: "inherit",
  });
}
