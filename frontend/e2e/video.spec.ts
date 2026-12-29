import path from "node:path";
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { FIXTURES } from "./camera";

/** One bus drives right, then one drives left, in 12 s. SYNTHETIC. */
const VIDEO = path.join(FIXTURES, "cross.webm");
const API = "http://127.0.0.1:8000/api/v1";

async function choose(
  page: Page,
  file: string | { name: string; mimeType: string; buffer: Buffer },
) {
  await page.goto("/video");
  await page.getByLabel("Video file").setInputFiles(file);
}

async function drawLine(page: Page) {
  await page.getByRole("button", { name: "Draw counting line" }).click();
  const editor = page.getByTestId("line-editor");
  await editor.scrollIntoViewIfNeeded();
  const box = (await editor.boundingBox())!;
  await page.mouse.move(box.x + box.width / 2, box.y + box.height * 0.1);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width / 2, box.y + box.height * 0.5);
  await page.mouse.move(box.x + box.width / 2, box.y + box.height * 0.95);
  await page.mouse.up();
  await page.getByRole("button", { name: "Save line" }).click();
}

const latestStatus = async (page: Page, token: string | null) => {
  const response = await page.request.get(`${API}/sessions`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  return (await response.json()).sessions[0].status as string;
};
const tokenOf = (page: Page) => page.evaluate(() => localStorage.getItem("roadlens.workspace"));

test("counts both passes, with boxes only on the frame they belong to", async ({ page }) => {
  test.setTimeout(90_000);
  const problems: string[] = [];
  page.on("pageerror", (error) => problems.push(error.message));
  page.on("console", (message) => message.type() === "error" && problems.push(message.text()));
  await choose(page, VIDEO);
  await expect(page.getByTestId("status")).toHaveText("Draw a counting line first");
  await expect(page.getByRole("button", { name: "Analyse" })).toBeDisabled();
  await drawLine(page);

  // Note the video's own time whenever boxes are drawn.
  await page.evaluate(() => {
    const seen: { videoMs: number; box: number[] }[] = [];
    Object.assign(window, { seen });
    new MutationObserver(() => {
      const box = document.querySelector("[data-testid=vehicle-box]")?.getBoundingClientRect();
      const video = document.querySelector("video")!;
      const area = video.getBoundingClientRect();
      if (box) {
        const left = (box.left - area.left) / area.width;
        const right = (box.right - area.left) / area.width;
        seen.push({ videoMs: video.currentTime * 1000, box: [left, right] });
      }
    }).observe(document.querySelector("[data-testid=stage]")!, { childList: true, subtree: true });
  });
  await page.getByRole("button", { name: "Analyse" }).click();
  await expect(page.getByTestId("status")).toHaveText("Analysing");
  await expect(page.getByTestId("progress")).toHaveText(/^0:\d\d of 0:12$/);
  await expect(page.getByTestId("status")).toHaveText("Finished", { timeout: 60_000 });

  await expect(page.getByTestId("total")).toHaveText("2");
  await expect(page.getByTestId("forward")).toHaveText("1");
  await expect(page.getByTestId("reverse")).toHaveText("1");
  await expect(page.getByTestId("analysed")).toHaveText("360");
  await expect(page.getByTestId("skipped")).toHaveText("0");
  await expect(page.getByTestId("flow")).toHaveText("Needs 60 s of video");
  await expect(page.locator("[data-testid=bar-bus] [data-count]")).toHaveText("2");

  // The bus's true place is known from how the video was made (scripts/benchmark.py).
  const seen = await page.evaluate(
    () => (window as unknown as { seen: { videoMs: number; box: number[] }[] }).seen,
  );
  expect(seen.length).toBeGreaterThan(1);
  // Results come once a second, and in that time the bus moves 0.35 of the width.
  const LOOSE = 0.03;
  for (const { videoMs, box } of seen) {
    const frame = Math.floor(videoMs / (1000 / 30) + 0.01) % 360;
    const step = (i: number) => -485 + (1280 + 485) * (i / 119);
    const x = frame < 180 ? step(frame) : 1280 - 485 - step(frame - 180);
    const [left, right] = [Math.max(0, x) / 1280, Math.min(1280, x + 485) / 1280];
    expect(Math.abs(box[0] - left), `left at ${videoMs}`).toBeLessThan(LOOSE);
    expect(Math.abs(box[1] - right), `right at ${videoMs}`).toBeLessThan(LOOSE);
  }
  expect(problems).toEqual([]);
});

test("cancelling stops the work and keeps what was counted, marked as incomplete", async ({
  page,
}) => {
  await choose(page, VIDEO);
  await drawLine(page);
  await page.getByRole("button", { name: "Analyse" }).click();
  await expect(page.getByTestId("status")).toHaveText("Analysing");
  await expect
    .poll(async () => Number(await page.getByTestId("analysed").innerText()))
    .toBeGreaterThan(5);
  await page.getByRole("button", { name: "Cancel" }).click();
  await expect(page.getByTestId("status")).toHaveText("Cancelled");
  await expect(page.getByTestId("counts-notice")).toContainText("not complete");
  expect(await latestStatus(page, await tokenOf(page))).toBe("cancelled");
  await expect(page.getByRole("button", { name: "Analyse again" })).toBeEnabled();
});

test("leaving the page stops the analysis on the server", async ({ page }) => {
  await choose(page, VIDEO);
  await drawLine(page);
  await page.getByRole("button", { name: "Analyse" }).click();
  await expect(page.getByTestId("status")).toHaveText("Analysing");
  const token = await tokenOf(page);
  await page.goto("about:blank");
  await expect.poll(() => latestStatus(page, token), { timeout: 3000 }).toBe("cancelled");
});

test("explains files that cannot be used", async ({ page }) => {
  const alert = (text: string) => page.getByRole("alert").filter({ hasText: text });
  await choose(page, { name: "notes.txt", mimeType: "text/plain", buffer: Buffer.from("hello") });
  await expect(alert("can't be analysed")).toBeVisible();
  await choose(page, { name: "road.mp4", mimeType: "video/mp4", buffer: Buffer.from("not video") });
  await expect(alert("This browser can't show the video")).toBeVisible();
  await expect(page.getByRole("button", { name: "Analyse" })).toHaveCount(0);
});

test("fits a phone, and the drawing survives a refused upload", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 740 });
  await page.route("**/video", (route) =>
    route.request().method() === "POST"
      ? route.fulfill({
          status: 422,
          json: { code: "bad_video" },
          headers: { "Access-Control-Allow-Origin": "*" },
        })
      : route.fallback(),
  );
  await choose(page, VIDEO);
  await drawLine(page);
  expect(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth)).toBe(false);
  await page.getByRole("button", { name: "Analyse" }).click();
  await expect(
    page.getByRole("alert").filter({ hasText: "The video can't be read" }),
  ).toBeVisible();
  await expect(page.getByTestId("counting-line")).toHaveCount(1);
  await expect(page.getByRole("button", { name: "Analyse" })).toBeEnabled();
});

for (const scheme of ["light", "dark"] as const) {
  test(`the video page has no detectable accessibility problems, ${scheme}`, async ({ page }) => {
    await page.emulateMedia({ colorScheme: scheme });
    const scan = async () =>
      (await new AxeBuilder({ page }).analyze()).violations.map(
        (v) => `${v.id}: ${v.nodes[0].target}`,
      );
    await page.goto("/video");
    await expect(page.getByTestId("model-status")).toContainText("yolo26n");
    expect(await scan()).toEqual([]);
    await page.getByLabel("Video file").setInputFiles(VIDEO);
    await drawLine(page);
    // The button fades from disabled to enabled, and has less contrast on the way.
    await expect(page.getByRole("button", { name: "Analyse" })).toHaveCSS("opacity", "1");
    expect(await scan()).toEqual([]);
  });
}
