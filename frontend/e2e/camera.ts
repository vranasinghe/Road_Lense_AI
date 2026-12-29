import path from "node:path";
import { expect, type Page } from "@playwright/test";

export const FIXTURES = path.resolve("e2e/.fixtures");

export function fakeCamera(file: "still" | "pan" | "cross" | "queue") {
  return {
    permissions: ["camera"],
    launchOptions: {
      args: [
        "--use-fake-ui-for-media-stream",
        "--use-fake-device-for-media-stream",
        `--use-file-for-fake-video-capture=${path.join(FIXTURES, `${file}.mjpeg`)}`,
      ],
    },
  };
}

export async function startLive(page: Page) {
  await page.goto("/");
  await page.getByRole("button", { name: "Start camera" }).click();
  const problem = page.getByRole("alert").filter({ hasText: /\S/ });
  await expect(page.getByTestId("status").filter({ hasText: "Live" }).or(problem)).toBeVisible();
  expect(await problem.allInnerTexts()).toEqual([]); // so a failure shows what the page said
  await expect(page.getByTestId("vehicle-box").first()).toBeVisible();
}

/**
 * End the session before the test does. Needed when the socket is routed: Playwright may then close
 * it without a code, which the server treats as a lost connection and keeps its slot for 30 s.
 */
export async function stopLive(page: Page) {
  const token = await page.evaluate(() => localStorage.getItem("roadlens.workspace"));
  await page.getByRole("button", { name: "Stop" }).click();
  const running = async () => {
    const response = await page.request.get("http://127.0.0.1:8000/api/v1/sessions", {
      headers: { Authorization: `Bearer ${token}` },
    });
    const { sessions } = (await response.json()) as { sessions: { status: string }[] };
    return sessions.filter(({ status }) => status === "running").length;
  };
  await expect.poll(running).toBe(0);
}
