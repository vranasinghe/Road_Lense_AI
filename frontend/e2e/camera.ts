import path from "node:path";
import { expect, type Page } from "@playwright/test";

export const FIXTURES = path.resolve("e2e/.fixtures");

export function fakeCamera(file: "still" | "pan") {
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
