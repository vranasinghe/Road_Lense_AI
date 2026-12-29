import path from "node:path";
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { fakeCamera, FIXTURES, startLive } from "./camera";

/** Six buses stand still. SYNTHETIC. It shows that the steps work, not that the level is right. */
test.use(fakeCamera("queue"));

async function boxRegion(page: Page) {
  await page.getByRole("button", { name: "Draw region" }).click();
  await page.getByRole("button", { name: "Place a box for me" }).click();
  await page.getByRole("button", { name: "Save region" }).click();
}

/** Lines straight down, at 30% and 70% of the width: 512 pixels apart in the test video. */
async function twoLines(page: Page) {
  for (const x of [0.3, 0.7]) {
    await page.getByRole("button", { name: /^(Draw counting|Add another) line$/ }).click();
    const editor = page.getByTestId("line-editor");
    await editor.scrollIntoViewIfNeeded();
    const box = (await editor.boundingBox())!;
    await page.mouse.move(box.x + box.width * x, box.y + box.height * 0.1);
    await page.mouse.down();
    await page.mouse.move(box.x + box.width * x, box.y + box.height * 0.9, { steps: 3 });
    await page.mouse.up();
    await page.getByRole("button", { name: "Save line" }).click();
    await expect(editor).toHaveCount(0);
  }
}

const scan = async (page: Page) =>
  (await new AxeBuilder({ page }).analyze()).violations.map((v) => `${v.id}: ${v.nodes[0].target}`);

test("a standing queue is explained, raises one alert, and can be reconfigured", async ({
  page,
}) => {
  test.setTimeout(90_000);
  await startLive(page);
  const level = page.getByTestId("congestion-level");
  await expect(level).toHaveText("Insufficient data");
  await expect(page.getByTestId("congestion-detail")).toContainText("Draw a region");
  await expect(page.getByTestId("speed")).toHaveText("Unavailable");
  await page.getByLabel("When it lasts").selectOption("10");

  await boxRegion(page);
  await expect(page.getByTestId("congestion-detail")).toContainText("15 seconds");
  await expect(page.getByTestId("region-vehicles")).not.toHaveText("0");
  await expect(level).toHaveText(/^(Heavy|Severe)$/, { timeout: 30_000 });
  await expect(page.getByTestId("factor-stopped_ratio")).toContainText("Average 100%");
  await expect(page.getByTestId("congestion-short")).toHaveText(await level.innerText());

  const notice = page.getByTestId("congestion-alert");
  await expect(notice).toContainText("Congestion alert", { timeout: 20_000 });
  await expect(page.getByTestId("alert-item")).toHaveCount(1);
  await page.waitForTimeout(400); // until everything has faded in
  expect(await scan(page)).toEqual([]);
  if (process.env.SHOTS)
    await page.screenshot({ path: `${process.env.SHOTS}/queue.png`, fullPage: true });
  await page.waitForTimeout(3000);
  await expect(page.getByTestId("alert-item")).toHaveCount(1);

  await page.getByLabel("Alert from").selectOption("off");
  await expect(page.getByTestId("alert-item")).toContainText("settings changed");
  await expect(notice).toBeEmpty();

  await page.getByRole("button", { name: "Stop" }).click();
  await expect(page.getByTestId("conditions-notice")).toContainText("session has ended");
  await expect(page.getByLabel("Alert from")).toHaveValue("off");
});

test("readings are marked as old when results stop", async ({ page }) => {
  await page.routeWebSocket(/\/ws\/live\//, (socket) => {
    const server = socket.connectToServer();
    let quiet = false;
    void page.exposeFunction("silence", () => (quiet = true)).catch(() => undefined);
    server.onMessage((message) => {
      if (!quiet) socket.send(message);
    });
  });
  await startLive(page);
  await expect(page.getByTestId("region-vehicles")).not.toHaveText("–");
  await page.evaluate(() => (window as unknown as { silence(): Promise<void> }).silence());
  await expect(page.getByTestId("conditions-notice")).toContainText("may no longer be true", {
    timeout: 5000,
  });
  await expect(page.getByTestId("congestion-short")).toHaveText("–");
});

test("a speed needs two lines and a distance, and matches the video", async ({ page }) => {
  test.setTimeout(120_000);
  await page.goto("/video");
  await page.getByLabel("Video file").setInputFiles(path.join(FIXTURES, "speed.webm"));
  await expect(page.getByRole("button", { name: "Enter distance" })).toBeDisabled();
  await twoLines(page);

  await page.getByRole("button", { name: "Enter distance" }).click();
  const save = page.getByRole("button", { name: "Save distance" });
  const distance = page.getByLabel("Distance in metres");
  await expect(save).toBeDisabled();
  await distance.fill("2");
  await expect(page.getByText("Enter a distance from 5 to 500 metres.")).toBeVisible();
  await page.getByLabel("Second line").selectOption("0");
  await expect(page.getByText("Choose two different lines.")).toBeVisible();
  await page.getByLabel("Second line").selectOption("1");
  await distance.fill("20");
  await save.click();
  await expect(page.getByTestId("speed-setup")).toContainText("20 m between Line 1 and Line 2");

  // Moving a line makes the distance wrong, so it goes.
  await page.getByRole("button", { name: "Edit Line 2" }).click();
  await page.getByTestId("line-editor").getByRole("button").first().press("ArrowRight");
  await page.getByRole("button", { name: "Save line" }).click();
  await expect(page.getByTestId("speed-setup")).toContainText("Enter the real distance");
  await page.getByRole("button", { name: "Enter distance" }).click();
  await distance.fill("20");
  await save.press("Enter");

  await page.getByRole("button", { name: "Analyse" }).click();
  await expect(page.getByTestId("status")).toHaveText("Finished", { timeout: 90_000 });
  // 20 m in 512 pixels at 640 pixels per second: 90 km/h, known from how the video was made.
  const kmh = Number.parseInt(await page.getByTestId("speed").innerText());
  expect(kmh).toBeGreaterThan(85);
  expect(kmh).toBeLessThan(95);
  await expect(page.getByTestId("speed-detail")).toContainText("Untested estimate from 7 vehicles");
});

for (const [scheme, width] of [
  ["light", 1440],
  ["dark", 360],
] as const) {
  test(`conditions fit and are accessible, ${scheme} at ${width}`, async ({ page }) => {
    await page.emulateMedia({ colorScheme: scheme });
    await page.setViewportSize({ width, height: 900 });
    await startLive(page);
    await boxRegion(page);
    await twoLines(page);
    await page.getByRole("button", { name: "Enter distance" }).click();
    await page.getByLabel("Distance in metres").fill("1");
    await expect(page.getByTestId("congestion-level")).not.toHaveText("Insufficient data", {
      timeout: 40_000,
    });
    await page.waitForTimeout(400);
    expect(await scan(page)).toEqual([]);
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth > innerWidth);
    expect(overflow).toBe(false);
    if (process.env.SHOTS)
      await page.screenshot({ path: `${process.env.SHOTS}/cond-${scheme}.png`, fullPage: true });
  });
}
