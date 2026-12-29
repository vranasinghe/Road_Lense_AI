import { expect, test } from "@playwright/test";

// Chrome offers only one camera when it plays a file, so this uses its built-in test pictures.
test.use({
  permissions: ["camera"],
  launchOptions: {
    args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream=device-count=2"],
  },
});

test("switches between two cameras and starts a new session", async ({ page }) => {
  const sessions: string[] = [];
  page.on("websocket", (socket) => sessions.push(socket.url()));
  const device = () =>
    page.evaluate(() => {
      const stream = document.querySelector("video")!.srcObject as MediaStream | null;
      return stream?.getVideoTracks()[0].getSettings().deviceId;
    });
  await page.goto("/");
  await page.getByRole("button", { name: "Start camera" }).click();
  await expect(page.getByTestId("status")).toHaveText("Live");

  const select = page.getByLabel("Camera", { exact: true });
  await expect(select.locator("option")).toHaveCount(4); // rear, front, and both devices
  const first = await device();
  await expect(select).toHaveValue(first!);
  const second = await select
    .locator("option")
    .evaluateAll(
      (options, used) =>
        options
          .map((o) => (o as HTMLOptionElement).value)
          .find((v) => ![used, "environment", "user"].includes(v)),
      first,
    );
  const started = Date.now();
  await select.selectOption(second!);
  await expect.poll(device).toBe(second);
  expect(Date.now() - started).toBeLessThan(3000);
  await expect(page.getByTestId("status")).toHaveText("Live");
  expect(new Set(sessions).size).toBe(2);
});
