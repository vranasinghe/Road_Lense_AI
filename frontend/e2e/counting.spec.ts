import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { fakeCamera, startLive, stopLive } from "./camera";

/** The camera shows one bus driving right, then one driving left, every 12 s. SYNTHETIC. */
test.use(fakeCamera("cross"));

const number = async (page: Page, id: string) => Number(await page.getByTestId(id).innerText());

async function drag(page: Page, from: [number, number], to: [number, number]) {
  await page.getByTestId("line-editor").scrollIntoViewIfNeeded();
  const box = (await page.getByTestId("line-editor").boundingBox())!;
  const at = ([x, y]: [number, number]) => [box.x + x * box.width, box.y + y * box.height] as const;
  await page.mouse.move(...at(from));
  await page.mouse.down();
  await page.mouse.move(...at([(from[0] + to[0]) / 2, (from[1] + to[1]) / 2]));
  await page.mouse.move(...at(to));
  await page.mouse.up();
}

/** Drawn downward, so A (the right-hand side of the line) is toward the left of the picture. */
async function drawAcross(page: Page) {
  await page.getByRole("button", { name: "Draw counting line" }).click();
  await drag(page, [0.5, 0.1], [0.5, 0.95]);
}
const save = (page: Page) => page.getByRole("button", { name: "Save line" }).click();

async function expectReconciled(page: Page) {
  // Read in one step, because the numbers keep changing.
  const seen = await page.evaluate(() => {
    const value = (selector: string) => Number(document.querySelector(selector)!.textContent);
    const bars = (keys: string[]) =>
      keys.reduce((sum, key) => sum + value(`[data-testid=bar-${key}] [data-count]`), 0);
    return [
      value("[data-testid=forward]") + value("[data-testid=reverse]"),
      bars(["forward", "reverse"]),
      bars(["car", "truck", "bus", "motorcycle", "bicycle"]),
      value("[data-testid=total]"),
    ];
  });
  expect(new Set(seen).size, seen.join()).toBe(1);
  // The pretrained model cannot recognise a van, so "0 vans" must not be shown as a count.
  await expect(page.getByTestId("bar-van")).toHaveCount(0);
}

test("counts each pass once, in the right direction and type", async ({ page }) => {
  test.setTimeout(90_000);
  await startLive(page);
  await expect(page.getByTestId("total")).toHaveText("–");
  await expect(page.getByTestId("counts-empty")).toBeVisible();
  await drawAcross(page);
  await expect(page.getByTestId("total")).toHaveText("–"); // a draft counts nothing
  await save(page);
  await expect(page.getByTestId("total")).toHaveText(/^\d+$/);

  // Watch which way the bus really moves in the video, and compare after every new count.
  await expect.poll(() => number(page, "total"), { timeout: 20_000 }).toBeGreaterThan(0);
  const first = await number(page, "total");
  const startedAt = Date.now();
  const directions: string[] = [];
  for (let n = first + 1; n <= first + 4; n++) {
    await expect(page.getByTestId("total")).toHaveText(String(n), { timeout: 9_000 });
    directions.push((await page.getByTestId("latest").innerText()).trim());
    await expectReconciled(page);
  }
  // Two loops of 12 s hold exactly four passes, alternating in direction.
  expect(Math.abs(Date.now() - startedAt - 24_000)).toBeLessThan(2_500);
  expect(new Set(directions.filter((_, i) => i % 2 === 0)).size).toBe(1);
  expect(new Set(directions).size).toBe(2);
  expect(directions.every((text) => /^bus, [AB]$/.test(text))).toBe(true);

  await page.getByText("Show as a table").click();
  const rows = page.getByRole("group", { name: "Crossings per minute" }).locator("tbody tr");
  await expect(rows.first()).toBeVisible();

  await page.getByRole("button", { name: "Stop" }).click();
  await expect(page.getByTestId("status")).toHaveText("Not running");
  await expect(page.getByTestId("counts-notice")).toContainText("final counts");
  expect(await number(page, "total")).toBeGreaterThanOrEqual(first + 4);
  await expectReconciled(page);
});

test("A is the side its arrow points to", async ({ page }) => {
  await startLive(page);
  await drawAcross(page);
  await page.getByLabel("Name of direction A").fill("Leftward");
  await page.getByLabel("Name of direction B").fill("Rightward");
  await save(page);
  await expect(page.getByTestId("counting-line")).toContainText("Leftward");
  // Follow the box on screen until the next crossing, then compare it with what was counted.
  const observed = await page.evaluate(async () => {
    const total = () => document.querySelector("[data-testid=total]")!.textContent;
    const before = total();
    const centers: number[] = [];
    while (total() === before) {
      const box = document.querySelector("[data-testid=vehicle-box]") as HTMLElement | null;
      if (box) centers.push(parseFloat(box.style.left) + parseFloat(box.style.width) / 2);
      await new Promise((resolve) => setTimeout(resolve, 50));
    }
    const recent = centers.slice(-10);
    const text = (id: string) => document.querySelector(`[data-testid=${id}]`)!.textContent;
    return { moved: recent.at(-1)! - recent[0], a: text("forward"), b: text("reverse") };
  });
  expect(Math.abs(observed.moved)).toBeGreaterThan(1);
  expect([observed.a, observed.b]).toEqual(observed.moved < 0 ? ["1", "0"] : ["0", "1"]);
});

test("edits, swaps, resets and removes a line", async ({ page }) => {
  await startLive(page);
  await drawAcross(page);
  await save(page);
  await expect(page.getByTestId("counting-line")).toHaveCount(1);
  await expect.poll(() => number(page, "total"), { timeout: 20_000 }).toBeGreaterThan(0);

  // Cancelling keeps the line and its counts.
  const before = await number(page, "total");
  await page.getByRole("button", { name: "Edit Line 1" }).click();
  await expect(page.getByText("Saving returns all counts to zero.")).toBeVisible();
  const handle = page.getByRole("button", { name: /^First end of the line/ });
  await expect(handle).toHaveAccessibleName(/50 percent across, 10 percent down/);
  await handle.focus();
  await page.keyboard.press("ArrowRight");
  await page.keyboard.press("Shift+ArrowDown");
  await expect(handle).toHaveAccessibleName(/51 percent across, 15 percent down/);
  await page.getByRole("button", { name: "Cancel" }).click();
  expect(await number(page, "total")).toBeGreaterThanOrEqual(before);

  await page.getByRole("button", { name: "Reset counts" }).click();
  await page.getByRole("button", { name: "Keep counting" }).click();
  expect(await number(page, "total")).toBeGreaterThanOrEqual(before);
  await page.getByRole("button", { name: "Reset counts" }).click();
  await page.getByRole("button", { name: "Reset counts" }).click();
  await expect(page.getByTestId("total")).toHaveText("0");
  await expect(page.getByTestId("counting-line")).toHaveCount(1);

  await page.getByRole("button", { name: "Edit Line 1" }).click();
  await page.getByRole("button", { name: "Swap directions" }).click();
  await expect(page.getByRole("button", { name: /^First end/ })).toHaveAccessibleName(/95 percent/);
  await save(page);
  await expect(page.getByTestId("draft-line")).toHaveCount(0);

  await page.getByRole("button", { name: "Remove Line 1" }).click();
  const confirm = page.getByRole("button", { name: "Remove line", exact: true });
  await expect(confirm.or(page.getByRole("button", { name: "Draw counting line" }))).toBeVisible();
  if (await confirm.isVisible()) await confirm.click();
  await expect(page.getByTestId("counting-line")).toHaveCount(0);
  await expect(page.getByTestId("total")).toHaveText("–");
});

test("a line can be placed and saved with the keyboard alone", async ({ page }) => {
  await startLive(page);
  await page.getByRole("button", { name: "Draw counting line" }).focus();
  await page.keyboard.press("Enter");
  await page.getByRole("button", { name: "Place a level line for me" }).focus();
  await page.keyboard.press("Enter");
  const end = page.getByRole("button", { name: /^Second end of the line/ });
  await end.focus();
  await page.keyboard.press("ArrowUp");
  await expect(end).toHaveAccessibleName(/80 percent across, 59 percent down/);
  await page.getByRole("button", { name: "Save line" }).focus();
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("counting-line")).toHaveCount(1);
  await expect(page.getByTestId("total")).toHaveText(/^\d+$/);
});

test.describe("touch", () => {
  test.use({ hasTouch: true, viewport: { width: 390, height: 500 } });

  test("two taps draw a line", async ({ page }) => {
    await startLive(page);
    await page.getByRole("button", { name: "Draw counting line" }).tap();
    await expect(page.getByTestId("line-editor")).toBeInViewport({ ratio: 0.99 });
    const box = (await page.getByTestId("line-editor").boundingBox())!;
    await page.touchscreen.tap(box.x + box.width * 0.5, box.y + box.height * 0.2);
    await page.touchscreen.tap(box.x + box.width * 0.5, box.y + box.height * 0.9);
    await page.getByRole("button", { name: "Save line" }).tap();
    await expect(page.getByTestId("counting-line")).toHaveCount(1);
  });
});

test("warns about counts when processing is slow", async ({ page }) => {
  await page.routeWebSocket(/\/ws\/live\//, (socket) => {
    const server = socket.connectToServer();
    server.onMessage((message) => {
      setTimeout(() => socket.send(message), 100);
    });
  });
  await startLive(page);
  await drawAcross(page);
  await save(page);
  await expect(page.getByTestId("slow-warning")).toContainText("counts may be unreliable");
  await stopLive(page);
});

test("refuses short lines and matching names", async ({ page }) => {
  await startLive(page);
  await page.getByRole("button", { name: "Draw counting line" }).click();
  await drag(page, [0.4, 0.5], [0.42, 0.5]);
  await expect(page.getByTestId("draft-line")).toHaveCount(0); // only the first point is set
  await drag(page, [0.8, 0.5], [0.8, 0.5]); // a second press finishes the line
  await expect(page.getByTestId("draft-line")).toHaveCount(1);
  await drag(page, [0.8, 0.5], [0.41, 0.5]); // now drag its end on top of the other one
  await expect(page.getByText("The line is too short.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Save line" })).toBeDisabled();
  await drag(page, [0.41, 0.5], [0.8, 0.5]);
  await page.getByLabel("Name of direction B").fill("Direction A");
  await expect(page.getByText("Give the two directions different names.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Save line" })).toBeDisabled();
});

test("says so when the server refuses a line, and keeps counting with the old one", async ({
  page,
}) => {
  await page.routeWebSocket(/\/ws\/live\//, (socket) => {
    const server = socket.connectToServer();
    let changes = 0;
    socket.onMessage((message) => {
      const broken =
        typeof message === "string" && message.includes('"configure"') && ++changes === 2;
      server.send(broken ? message.replace('"forward_name"', '"unknown"') : message);
    });
  });
  await startLive(page);
  await drawAcross(page);
  await save(page);
  await expect(page.getByTestId("counting-line")).toHaveCount(1);
  await page.getByRole("button", { name: "Add another line" }).click();
  await page.getByRole("button", { name: "Place a level line for me" }).click();
  await save(page);
  await expect(page.getByRole("alert").filter({ hasText: "The server refused" })).toBeVisible();
  await expect(page.getByTestId("counting-line")).toHaveCount(1);
  await expect(page.getByTestId("status")).toHaveText("Live");
  await stopLive(page);
});

test("keeps the line on the same spot of the video at every size", async ({ page }) => {
  await startLive(page);
  await page.getByRole("button", { name: "Draw counting line" }).click();
  await drag(page, [0.2, 0.3], [0.7, 0.8]);
  await save(page);
  await expect(page.getByTestId("counting-line")).toHaveCount(1);
  for (const [width, height] of [
    [1440, 900],
    [768, 1024],
    [360, 740],
    [740, 360],
  ]) {
    await page.setViewportSize({ width, height });
    await page.waitForTimeout(300);
    const { ends, overflow } = await page.evaluate(() => {
      const video = document.querySelector("video")!.getBoundingClientRect();
      const path = document.querySelector<SVGPathElement>(
        "[data-testid=counting-line] path.line-ink",
      )!;
      const matrix = path.getScreenCTM()!;
      const place = (at: number) => {
        const point = path.getPointAtLength(at).matrixTransform(matrix);
        return [(point.x - video.left) / video.width, (point.y - video.top) / video.height];
      };
      return {
        ends: [...place(0), ...place(path.getTotalLength())],
        overflow: document.documentElement.scrollWidth > innerWidth,
      };
    });
    [0.2, 0.3, 0.7, 0.8].forEach((expected, i) =>
      expect(Math.abs(ends[i] - expected), `${width}x${height} ${i}`).toBeLessThan(0.006),
    );
    expect(overflow, `${width}x${height} horizontal scrolling`).toBe(false);
  }
});

test("keeps counts and the line after reconnecting", async ({ page }) => {
  let sockets = 0;
  let drop = () => {};
  await page.routeWebSocket(/\/ws\/live\//, (socket) => {
    sockets += 1;
    const server = socket.connectToServer();
    drop = () => {
      void server.close();
      void socket.close({ code: 4999 });
    };
  });
  await startLive(page);
  await drawAcross(page);
  await save(page);
  await expect.poll(() => number(page, "total"), { timeout: 20_000 }).toBeGreaterThan(0);
  const before = await number(page, "total");
  drop();
  await expect.poll(() => sockets).toBe(2);
  await expect(page.getByTestId("status")).toHaveText("Live");
  await expect(page.getByTestId("counting-line")).toHaveCount(1);
  const after = await number(page, "total");
  expect(after - before).toBeGreaterThanOrEqual(0);
  expect(after - before).toBeLessThanOrEqual(1); // one more bus may have passed
  await expect(page.getByTestId("total")).toHaveText(String(after + 1), { timeout: 9_000 });
  await expectReconciled(page);
  await stopLive(page);
});

test("a new session starts from zero with the same line", async ({ page }) => {
  await startLive(page);
  await drawAcross(page);
  await save(page);
  await expect.poll(() => number(page, "total"), { timeout: 20_000 }).toBeGreaterThan(0);
  await page.getByRole("button", { name: "Stop" }).click();
  await page.getByRole("button", { name: "Start camera" }).click();
  await expect(page.getByTestId("status")).toHaveText("Live");
  await expect(page.getByTestId("counting-line")).toHaveCount(1);
  expect(await number(page, "total")).toBeLessThanOrEqual(1);
});

for (const [scheme, width] of [
  ["light", 1440],
  ["dark", 360],
] as const) {
  test(`has no detectable accessibility problems while counting, ${scheme}`, async ({ page }) => {
    await page.emulateMedia({ colorScheme: scheme });
    await page.setViewportSize({ width, height: 900 });
    await startLive(page);
    const scan = async () =>
      (await new AxeBuilder({ page }).analyze()).violations.map(
        (v) => `${v.id}: ${v.nodes[0].target}`,
      );
    await drawAcross(page);
    expect(await scan()).toEqual([]);
    await save(page);
    await expect(page.getByTestId("volume")).toBeVisible();
    await expect(page.getByRole("button", { name: "Add another line" })).toBeEnabled();
    await page.waitForTimeout(300); // until the button has finished fading in
    expect(await scan()).toEqual([]);
  });
}
