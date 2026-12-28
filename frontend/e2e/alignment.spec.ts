import { readFileSync } from "node:fs";
import path from "node:path";
import { expect, test } from "@playwright/test";
import { fakeCamera, FIXTURES, startLive } from "./camera";

test.use(fakeCamera("still"));

test("boxes match the model's own position at every size", async ({ page }) => {
  await startLive(page);
  // Computed by the model directly from the same frame, without the browser or server.
  const { box: expected } = JSON.parse(
    readFileSync(path.join(FIXTURES, "expected.json"), "utf8"),
  ) as { box: number[] };

  for (const viewport of [
    { width: 1440, height: 900 },
    { width: 1024, height: 500 },
    { width: 768, height: 1024 },
    { width: 360, height: 740 },
    { width: 740, height: 360 },
  ]) {
    await page.setViewportSize(viewport);
    await page.waitForTimeout(600);
    const { video, box, overflow, ratio } = await page.evaluate(() => {
      const rect = (e: Element) => {
        const { left, top, right, bottom } = e.getBoundingClientRect();
        return [left, top, right, bottom];
      };
      const element = document.querySelector("video")!;
      return {
        video: rect(element),
        ratio: element.videoWidth / element.videoHeight,
        box: rect(document.querySelector("[data-testid=vehicle-box]")!),
        overflow: document.documentElement.scrollWidth > innerWidth,
      };
    });
    const width = video[2] - video[0];
    const height = video[3] - video[1];
    const measured = [
      (box[0] - video[0]) / width,
      (box[1] - video[1]) / height,
      (box[2] - video[0]) / width,
      (box[3] - video[1]) / height,
    ];
    const label = `${viewport.width}x${viewport.height}`;
    measured.forEach((value, i) =>
      expect(Math.abs(value - expected[i]), `${label} side ${i}`).toBeLessThan(0.015),
    );
    expect(width / height, `${label} shape`).toBeCloseTo(ratio, 1);
    expect(overflow, `${label} horizontal scrolling`).toBe(false);
  }
});
