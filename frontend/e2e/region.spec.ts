import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { fakeCamera, startLive } from "./camera";

/** The camera shows one bus driving right, then one driving left, every 12 s. SYNTHETIC. */
test.use(fakeCamera("cross"));

type Spot = [number, number];
const number = async (page: Page, id: string) => Number(await page.getByTestId(id).innerText());

async function place(page: Page, id: string) {
  await page.getByTestId(id).scrollIntoViewIfNeeded();
  const box = (await page.getByTestId(id).boundingBox())!;
  return ([x, y]: Spot) => [box.x + x * box.width, box.y + y * box.height] as const;
}

async function drawLine(page: Page) {
  await page.getByRole("button", { name: "Draw counting line" }).click();
  const at = await place(page, "line-editor");
  await page.mouse.move(...at([0.5, 0.1]));
  await page.mouse.down();
  await page.mouse.move(...at([0.5, 0.95]), { steps: 3 });
  await page.mouse.up();
  await page.getByRole("button", { name: "Save line" }).click();
  await expect(page.getByTestId("counting-line")).toHaveCount(1);
}

async function drawRegion(page: Page, spots: Spot[]) {
  await page.getByRole("button", { name: /^(Draw|Add another) region$/ }).click();
  const at = await place(page, "region-editor");
  for (const spot of spots) await page.mouse.click(...at(spot));
}
const save = (page: Page) => page.getByRole("button", { name: "Save region" });
const everywhere: Spot[] = [
  [0.02, 0.02],
  [0.98, 0.02],
  [0.98, 0.98],
  [0.02, 0.98],
];
/** The top strip of the picture, which the line enters but no bus drives through. */
const strip: Spot[] = [
  [0.02, 0.02],
  [0.98, 0.02],
  [0.98, 0.18],
  [0.02, 0.18],
];

test("only counts vehicles that cross inside the region", async ({ page }) => {
  test.setTimeout(90_000);
  await startLive(page);
  await drawLine(page);
  await drawRegion(page, strip);
  await expect(page.getByTestId("region-points")).toContainText("4 of 12 points");
  await save(page).click();
  await expect(page.getByTestId("region")).toHaveCount(1);
  await expect(page.getByTestId("in-region")).toHaveText("0");
  await expect(page.locator("[data-testid=vehicle-box][data-outside]").first()).toBeVisible();
  await page.waitForTimeout(13_000); // a full loop: both buses pass, neither counts
  expect(await number(page, "total")).toBe(0);

  await page.getByRole("button", { name: "Remove Region 1" }).click();
  await expect(page.getByTestId("region")).toHaveCount(0);
  await drawRegion(page, everywhere);
  await save(page).click();
  await expect(page.getByTestId("in-region")).toHaveText("1");
  await expect(page.locator("[data-testid=vehicle-box][data-outside]")).toHaveCount(0);
  await expect.poll(() => number(page, "total"), { timeout: 20_000 }).toBeGreaterThan(0);
  await expect(page.getByTestId("rate")).toHaveText("After 60 s");
});

test("explains regions that cannot be saved", async ({ page }) => {
  await startLive(page);
  await drawRegion(page, [everywhere[0], everywhere[1]]);
  await expect(page.getByTestId("region-points")).toContainText("at least 3 needed");
  await expect(save(page)).toBeDisabled();
  const at = await place(page, "region-editor");
  await page.mouse.click(...at([0.1, 0.9]));
  await page.mouse.click(...at([0.9, 0.9]));
  await expect(page.getByText(/edges cross or touch/)).toBeVisible();
  await expect(save(page)).toBeDisabled();
  await page.getByRole("button", { name: "Remove last point" }).click();
  await expect(save(page)).toBeEnabled();
  await page.getByRole("button", { name: "Cancel" }).click();
  await expect(page.getByTestId("region")).toHaveCount(0);

  await drawLine(page);
  await drawRegion(page, [
    [0.02, 0.02],
    [0.3, 0.02],
    [0.3, 0.9],
  ]);
  await expect(page.getByText(/Line 1 is outside the region/)).toBeVisible();
  await expect(save(page)).toBeDisabled();
});

test("a region can be drawn and edited with the keyboard", async ({ page }) => {
  await startLive(page);
  await page.getByRole("button", { name: "Draw region" }).press("Enter");
  await page.getByRole("button", { name: "Place a box for me" }).press("Enter");
  const first = page.getByRole("button", { name: /^Point 1 of 4/ });
  await expect(first).toHaveAccessibleName(/10 percent across, 30 percent down/);
  await first.focus();
  await page.keyboard.press("ArrowLeft");
  await page.keyboard.press("Shift+ArrowUp");
  await expect(first).toHaveAccessibleName(/9 percent across, 25 percent down/);
  await page.keyboard.press("Delete");
  await expect(page.getByTestId("region-points")).toContainText("3 of 12 points");
  await save(page).press("Enter");
  await expect(page.getByTestId("region")).toHaveCount(1);
  await page.getByRole("button", { name: "Edit Region 1" }).click();
  await expect(page.getByRole("button", { name: /^Point/ })).toHaveCount(3);
  await expect(page.getByRole("button", { name: "Draw counting line" })).toBeDisabled();
  await page.getByRole("button", { name: "Cancel" }).click();

  // Kept for the next session, like the counting line.
  await page.getByRole("button", { name: "Stop" }).click();
  await page.getByRole("button", { name: "Start camera" }).click();
  await expect(page.getByTestId("status")).toHaveText("Live");
  await expect(page.getByTestId("region")).toHaveCount(1);
});

test("the region stays aligned with the video at every size", async ({ page }) => {
  await startLive(page);
  const corners: Spot[] = [
    [0.2, 0.3],
    [0.8, 0.2],
    [0.7, 0.9],
  ];
  await drawRegion(page, corners);
  await save(page).click();
  await expect(page.getByTestId("region")).toHaveCount(1);
  for (const [width, height] of [
    [1440, 900],
    [768, 1024],
    [360, 740],
    [740, 360],
  ]) {
    await page.setViewportSize({ width, height });
    await page.waitForTimeout(300);
    const { seen, overflow } = await page.evaluate(() => {
      const video = document.querySelector("video")!.getBoundingClientRect();
      const shape = document.querySelector<SVGPolygonElement>(
        "[data-testid=region] polygon.region-ink",
      )!;
      const matrix = shape.getScreenCTM()!;
      return {
        seen: [...shape.points].flatMap((point) => {
          const p = point.matrixTransform(matrix);
          return [(p.x - video.left) / video.width, (p.y - video.top) / video.height];
        }),
        overflow: document.documentElement.scrollWidth > innerWidth,
      };
    });
    corners
      .flat()
      .forEach((expected, i) =>
        expect(Math.abs(seen[i] - expected), `${width}x${height} ${i}`).toBeLessThan(0.006),
      );
    expect(overflow, `${width}x${height} horizontal scrolling`).toBe(false);
  }
});

for (const [scheme, width] of [
  ["light", 1440],
  ["dark", 360],
] as const) {
  test(`region tools have no detectable accessibility problems, ${scheme}`, async ({ page }) => {
    await page.emulateMedia({ colorScheme: scheme });
    await page.setViewportSize({ width, height: 900 });
    await startLive(page);
    const scan = async () =>
      (await new AxeBuilder({ page }).analyze()).violations.map(
        (v) => `${v.id}: ${v.nodes[0].target}`,
      );
    await page.getByRole("button", { name: "Draw region" }).click();
    await page.getByRole("button", { name: "Place a box for me" }).click();
    expect(await scan()).toEqual([]);
    if (process.env.SHOTS)
      await page.screenshot({ path: `${process.env.SHOTS}/edit-${scheme}.png`, fullPage: true });
    await save(page).click();
    await expect(page.getByTestId("in-region")).toBeVisible();
    await page.waitForTimeout(300); // until the buttons have finished fading in
    expect(await scan()).toEqual([]);
    if (process.env.SHOTS)
      await page.screenshot({ path: `${process.env.SHOTS}/saved-${scheme}.png`, fullPage: true });
  });
}
