import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { fakeCamera, startLive, stopLive } from "./camera";

test.use(fakeCamera("pan"));

const tag = (page: Page) => page.getByTestId("vehicle-box").first().innerText();
const idOf = (text: string) => text.match(/#(\d+)/)?.[1];

test("shows tracked vehicles, live readings, and releases the camera on stop", async ({ page }) => {
  const problems: string[] = [];
  page.on("pageerror", (error) => problems.push(error.message));
  page.on("console", (message) => {
    if (message.type() === "error") problems.push(message.text());
  });
  await startLive(page);
  expect(await tag(page)).toMatch(/^bus #\d+ \d+%$/);

  const first = idOf(await tag(page));
  for (let i = 0; i < 10; i++) {
    await page.waitForTimeout(400);
    expect(idOf(await tag(page))).toBe(first);
  }
  await expect(page.getByTestId("in-view")).toHaveText("1");
  for (const [id, unit] of [
    ["fps", "FPS"],
    ["inference", "ms"],
    ["latency", "ms"],
  ]) {
    await expect(page.getByTestId(id)).toHaveText(new RegExp(`^\\d+(\\.\\d)? ${unit}$`));
  }
  // Without a region or a measured distance, no level, speed or rate may be claimed.
  await expect(page.locator("body")).not.toContainText(/km\/h|forecast|per hour/i);
  await expect(page.getByTestId("congestion-level")).toHaveText("Insufficient data");
  await expect(page.getByTestId("speed")).toHaveText("Unavailable");

  await page.evaluate(() => {
    const stream = document.querySelector("video")!.srcObject as MediaStream;
    Object.assign(window, { track: stream.getVideoTracks()[0], audio: stream.getAudioTracks() });
  });
  await page.getByRole("button", { name: "Stop" }).click();
  await expect(page.getByTestId("status")).toHaveText("Not running");
  expect(
    await page.evaluate(() => {
      const w = window as unknown as { track: MediaStreamTrack; audio: unknown[] };
      return [w.track.readyState, w.audio.length, document.querySelector("video")!.srcObject];
    }),
  ).toEqual(["ended", 0, null]);
  await expect(page.getByTestId("vehicle-box")).toHaveCount(0);
  expect(problems).toEqual([]);
});

test("reconnects after losing the connection and keeps the vehicle's ID", async ({ page }) => {
  let sockets = 0;
  await page.routeWebSocket(/\/ws\/live\//, (socket) => {
    sockets += 1;
    const server = socket.connectToServer();
    if (sockets === 1) {
      setTimeout(() => {
        void server.close();
        void socket.close({ code: 4999 });
      }, 2500);
    }
  });
  await startLive(page);
  const before = idOf(await tag(page));
  await expect.poll(() => sockets).toBe(2);
  await expect(page.getByTestId("status")).toHaveText("Live");
  await expect(page.getByTestId("vehicle-box").first()).toBeVisible();
  expect(idOf(await tag(page))).toBe(before);
  await stopLive(page);
});

test("recovers when the camera drops out", async ({ page }) => {
  await startLive(page);
  await page.evaluate(() => {
    const track = (document.querySelector("video")!.srcObject as MediaStream).getVideoTracks()[0];
    track.stop();
    track.dispatchEvent(new Event("ended")); // what the browser fires when a camera is unplugged
  });
  await expect(page.getByTestId("status")).toContainText("Camera disconnected");
  await expect(page.getByTestId("status")).toHaveText("Live");
  await expect(page.getByTestId("vehicle-box").first()).toBeVisible();
});

test("two visitors run separate sessions, and a third is told the server is full", async ({
  browser,
}) => {
  const open = () => browser.newContext({ permissions: ["camera"] }).then((c) => c.newPage());
  const [a, b, c] = [await open(), await open(), await open()];
  const ids: string[] = [];
  for (const page of [a, b]) {
    page.on("websocket", (socket) => ids.push(socket.url()));
    await startLive(page);
    expect(await tag(page)).toMatch(/^bus #1 /); // each session numbers from 1
  }
  expect(new Set(ids).size).toBe(2);
  await c.goto("/");
  await c.getByRole("button", { name: "Start camera" }).click();
  await expect(c.getByRole("alert").filter({ hasText: "The server is full" })).toBeVisible();
  await expect(a.getByTestId("status")).toHaveText("Live");
  for (const page of [a, b]) await page.getByRole("button", { name: "Stop" }).click();
  for (const page of [a, b, c]) await page.context().close();
});

test("leaving the page ends the session at once", async ({ page, request }) => {
  await startLive(page);
  const token = await page.evaluate(() => localStorage.getItem("roadlens.workspace"));
  const status = async () => {
    const response = await request.get("http://127.0.0.1:8000/api/v1/sessions", {
      headers: { Authorization: `Bearer ${token}` },
    });
    return (await response.json()).sessions[0].status;
  };
  expect(await status()).toBe("running");
  await page.goto("about:blank");
  await expect.poll(status, { timeout: 1000 }).toBe("completed");
});

test("warns when processing is slow", async ({ page }) => {
  await page.routeWebSocket(/\/ws\/live\//, (socket) => {
    const server = socket.connectToServer();
    server.onMessage((message) => {
      setTimeout(() => socket.send(message), 400);
    });
  });
  await startLive(page);
  const fps = async () => parseFloat(await page.getByTestId("fps").innerText());
  await expect.poll(fps).toBeLessThan(5);
  await expect(page.getByTestId("slow-warning")).toContainText("lower analysis detail");
  await stopLive(page);
});

test("the confidence slider only filters what is shown", async ({ page }) => {
  await startLive(page);
  await page.getByRole("slider").focus();
  await page.keyboard.press("End");
  await expect(page.getByText("90%", { exact: true })).toBeVisible();
  await page.keyboard.press("Home");
  await expect(page.getByText("10%", { exact: true })).toBeVisible();
  await expect(page.getByTestId("vehicle-box").first()).toBeVisible();
});

for (const scheme of ["light", "dark"] as const) {
  test(`has no detectable accessibility problems, ${scheme}`, async ({ page }) => {
    await page.emulateMedia({ colorScheme: scheme });
    await page.goto("/");
    const scan = async () =>
      (await new AxeBuilder({ page }).analyze()).violations.map(
        (v) => `${v.id}: ${v.nodes[0].target}`,
      );
    await expect(page.getByTestId("model-status")).toContainText("yolo26n");
    expect(await scan()).toEqual([]);
    await startLive(page);
    expect(await scan()).toEqual([]);
  });
}
