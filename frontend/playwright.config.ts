import { defineConfig, devices } from "@playwright/test";

/** An address of a running copy, such as the containers. Without it, both servers are started. */
const elsewhere = process.env.ROADLENS_URL;

/** Runs the real backend with the real model. Only the camera is synthetic. */
export default defineConfig({
  testDir: "e2e",
  globalSetup: "./e2e/global-setup.ts",
  workers: 1, // the server allows two live sessions
  timeout: 45_000,
  expect: { timeout: 15_000 },
  reporter: process.env.CI ? [["list"], ["github"], ["junit"]] : [["list"]],
  use: {
    baseURL: elsewhere ?? "http://localhost:3100",
    trace: "off", // traces would record video frames
  },
  projects: [
    {
      name: "chromium",
      // Locally, use the installed Chrome. CI uses Playwright's full Chromium, because its default
      // "headless shell" does not answer the camera permission prompt.
      use: { ...devices["Desktop Chrome"], channel: process.env.CI ? "chromium" : "chrome" },
    },
    // Only Chromium takes a video file as its camera, so the other two run the main paths.
    ...(["firefox", "webkit"] as const).map((name) => ({
      name,
      use: devices[name === "firefox" ? "Desktop Firefox" : "Desktop Safari"],
      testMatch: ["about.spec.ts", "browsers.spec.ts"],
    })),
  ],
  webServer: elsewhere
    ? undefined
    : [
        {
          // With its own empty database, which is removed again. An installed one is never used.
          command: "uv run --locked python ../scripts/private_postgres.py python -m app",
          cwd: "../backend",
          url: "http://127.0.0.1:8000/health/ready",
          env: { ROADLENS_WORKSPACES_PER_MINUTE: "1000", ROADLENS_SAVE_INTERVAL_S: "1" },
          timeout: 60_000,
          reuseExistingServer: false,
        },
        {
          // "npm run e2e" builds first.
          command: "node node_modules/next/dist/bin/next start -p 3100 -H 127.0.0.1",
          url: "http://localhost:3100",
          timeout: 30_000,
          reuseExistingServer: false,
        },
      ],
});
