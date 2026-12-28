import { expect, test, type Page } from "@playwright/test";

test.use({
  launchOptions: {
    args: ["--use-fake-device-for-media-stream", "--deny-permission-prompts"],
  },
});

async function startAndExpect(page: Page, title: string) {
  await page.goto("/");
  await page.getByRole("button", { name: "Start camera" }).click();
  await expect(page.getByRole("alert").filter({ hasText: title })).toBeVisible();
  await expect(page.getByTestId("status")).toHaveText("Not running");
}

test("explains a blocked camera", async ({ page }) => {
  await startAndExpect(page, "Camera access is blocked");
});

test("explains an unsupported browser", async ({ page }) => {
  await page.addInitScript(() =>
    Object.defineProperty(navigator, "mediaDevices", { value: undefined }),
  );
  await startAndExpect(page, "This browser can't run live analysis");
});

test("explains an unreachable server", async ({ page, context }) => {
  await context.grantPermissions(["camera"]);
  await page.route("**/api/v1/**", (route) => route.abort());
  await startAndExpect(page, "Can't reach the analysis server");
  await expect(page.getByTestId("model-status")).toHaveText("Analysis server unavailable");
});
