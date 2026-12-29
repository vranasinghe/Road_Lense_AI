/**
 * The main paths in Chromium, Firefox and WebKit, on a computer's screen and a phone's.
 *
 * The camera is SIMULATED: a moving picture that the page draws itself, because Firefox and WebKit
 * cannot be given a video file as camera. The server and the model are real. WebKit is the engine
 * of Safari, but this is not Safari, and none of this is a phone.
 *
 * ROADLENS_URL=http://localhost:8080 runs it against the containers instead.
 */
import { readFileSync } from "node:fs";
import path from "node:path";
import { expect, test, type Page } from "@playwright/test";
import { FIXTURES } from "./camera";

const PHOTO = path.join(FIXTURES, "photo.jpg");

/** Replaces the camera by the photo, which slides from side to side. */
async function simulateCamera(page: Page) {
  const photo = `data:image/jpeg;base64,${readFileSync(PHOTO).toString("base64")}`;
  await page.addInitScript((source) => {
    const image = new Image();
    const canvas = document.createElement("canvas");
    canvas.width = 1280;
    canvas.height = 720;
    const context = canvas.getContext("2d")!;
    navigator.mediaDevices.getUserMedia = async () => {
      image.src = source;
      await image.decode();
      const draw = () => {
        const shift = 60 * Math.sin(performance.now() / 1500);
        context.drawImage(image, shift - 60, 0, 1400, 720);
      };
      draw();
      setInterval(draw, 40);
      return canvas.captureStream(25);
    };
  }, photo);
}

for (const [name, viewport] of [
  ["desktop", { width: 1280, height: 800 }],
  ["phone-sized", { width: 390, height: 844 }],
] as const) {
  test.describe(name, () => {
    test.use({ viewport });

    test("live monitoring finds vehicles and stops cleanly", async ({ page }) => {
      const refused: string[] = [];
      page.on("console", (message) => {
        if (/content.security.policy|refused to/i.test(message.text()))
          refused.push(message.text());
      });
      await simulateCamera(page);
      await page.goto("/");
      expect(await page.evaluate(() => window.isSecureContext)).toBe(true);
      await page.getByRole("button", { name: "Start camera" }).click();
      const problem = page.getByRole("alert").filter({ hasText: /\S/ });
      const live = page.getByTestId("status").filter({ hasText: "Live" });
      await expect(live.or(problem)).toBeVisible();
      expect(await problem.allInnerTexts()).toEqual([]);
      const box = page.getByTestId("vehicle-box").first();
      await expect(box).toBeVisible();

      // The bus fills most of the photo's width, so its box must lie on the picture.
      const [vehicle, video] = [await box.boundingBox(), await page.locator("video").boundingBox()];
      expect(vehicle!.x + vehicle!.width / 2).toBeGreaterThan(video!.x);
      expect(vehicle!.x + vehicle!.width / 2).toBeLessThan(video!.x + video!.width);
      await page.getByRole("button", { name: "Stop" }).click();
      await expect(page.getByTestId("vehicle-box")).toHaveCount(0);
      expect(refused).toEqual([]);
    });

    test("every page fits the screen", async ({ page }) => {
      for (const address of ["/", "/video", "/history", "/about"]) {
        await page.goto(address);
        await expect(page.getByTestId("source")).toBeVisible();
        const spare = await page.evaluate(
          () => document.documentElement.scrollWidth - window.innerWidth,
        );
        expect(spare, address).toBeLessThanOrEqual(0);
      }
    });
  });
}

test("a refused camera is explained", async ({ page }) => {
  await page.addInitScript(() => {
    navigator.mediaDevices.getUserMedia = () =>
      Promise.reject(new DOMException("no", "NotAllowedError"));
  });
  await page.goto("/");
  await page.getByRole("button", { name: "Start camera" }).click();
  await expect(page.getByRole("alert").filter({ hasText: /camera/i })).toBeVisible();
});
