import { readFileSync } from "node:fs";
import path from "node:path";
import { expect, test, type Page } from "@playwright/test";
import { fakeCamera, FIXTURES, startLive, stopLive } from "./camera";

test.use(fakeCamera("cross"));

/** Every answer arrives this late, so the camera has moved on by many frames. */
const DELAY_MS = 350;

/** Keep a small copy of each frame sent, and of each result received, by frame ID. */
async function record(page: Page) {
  await page.addInitScript(() => {
    const sent: Record<number, Blob> = {};
    const results: Record<number, { vehicles: { confidence: number; box: number[] }[] }> = {};
    const flow = { inFlight: 0, most: 0 };
    Object.assign(window, { sent, results, flow });
    const Native = window.WebSocket;
    window.WebSocket = class extends Native {
      constructor(url: string | URL) {
        super(url);
        this.addEventListener("message", ({ data }) => {
          const message = JSON.parse(data);
          if (message.type === "result") results[message.frame_id] = message;
          if (message.type === "result" || message.type === "frame_error") flow.inFlight -= 1;
        });
      }
      send(data: string | ArrayBuffer) {
        if (typeof data !== "string") {
          sent[new DataView(data).getUint32(0)] = new Blob([data.slice(12)], {
            type: "image/jpeg",
          });
          flow.most = Math.max(flow.most, ++flow.inFlight);
        }
        super.send(data);
      }
    };
  });
}

/** What is on screen right now, compared with the frame it claims to be and with other pictures. */
const inspect = (page: Page) =>
  page.evaluate(async () => {
    const w = window as unknown as {
      sent: Record<number, Blob>;
      results: Record<number, { vehicles: { confidence: number; box: number[] }[] }>;
    };
    const canvas = document.querySelector<HTMLCanvasElement>("[data-testid=analysed-frame]")!;
    const video = document.querySelector("video")!;
    const pixels = (source: CanvasImageSource) => {
      const small = new OffscreenCanvas(160, 90);
      const context = small.getContext("2d")!;
      context.drawImage(source, 0, 0, 160, 90);
      return context.getImageData(0, 0, 160, 90).data;
    };
    const difference = (a: Uint8ClampedArray, b: Uint8ClampedArray) =>
      a.reduce((sum, value, i) => sum + Math.abs(value - b[i]), 0) / a.length;

    // Read everything in one task, as one painted picture would show it.
    const frameId = Number(canvas.dataset.frameId);
    const shown = pixels(canvas);
    const newest = pixels(video);
    const stage = canvas.getBoundingClientRect();
    const boxes = [...document.querySelectorAll("[data-testid=vehicle-box]")].map((element) => {
      const { left, top, right, bottom } = element.getBoundingClientRect();
      return [
        (left - stage.left) / stage.width,
        (top - stage.top) / stage.height,
        (right - stage.left) / stage.width,
        (bottom - stage.top) / stage.height,
      ];
    });
    const claimed = pixels(await createImageBitmap(w.sent[frameId]));
    return {
      frameId,
      boxes,
      // The page hides anything under the slider's 25%.
      expected: w.results[frameId].vehicles
        .filter(({ confidence }) => confidence >= 0.25)
        .map(({ box }) => box),
      toItsFrame: difference(shown, claimed),
      toTheCamera: difference(shown, newest),
    };
  });

async function delayAnswers(page: Page) {
  await page.routeWebSocket(/\/ws\/live\//, (socket) => {
    const server = socket.connectToServer();
    server.onMessage((message) => void setTimeout(() => socket.send(message), DELAY_MS));
  });
}

test.describe("with a moving vehicle and slow answers", () => {
  test("the picture and its boxes always belong to the same frame", async ({ page }) => {
    await delayAnswers(page);
    await record(page);
    await startLive(page);
    let movedOn = 0;
    const seen = new Set<number>();
    for (let i = 0; i < 25; i++) {
      await page.waitForTimeout(170);
      const now = await inspect(page);
      seen.add(now.frameId);
      expect(now.toItsFrame, `frame ${now.frameId}`).toBeLessThan(2.5);
      if (now.toTheCamera > 5) movedOn += 1;
      expect(now.boxes.length).toBe(now.expected.length);
      now.boxes.forEach((box, n) =>
        box.forEach((side, k) => expect(side).toBeCloseTo(now.expected[n][k], 2)),
      );
    }
    expect(seen.size).toBeGreaterThan(5);
    // Proof that the check could fail: the camera really was showing something else by then.
    expect(movedOn).toBeGreaterThan(3);
    const { most } = await page.evaluate(
      () => (window as unknown as { flow: { most: number } }).flow,
    );
    expect(most).toBe(1); // however slow the server is, nothing queues
    await stopLive(page);
  });

  test("results that stop coming are taken off the screen", async ({ page }) => {
    let silent = false;
    await page.routeWebSocket(/\/ws\/live\//, (socket) => {
      const server = socket.connectToServer();
      server.onMessage((message) => {
        if (!silent) socket.send(message);
      });
    });
    await startLive(page);
    silent = true;
    await expect(page.getByTestId("vehicle-box")).toHaveCount(0, { timeout: 4000 });
    await expect(page.getByTestId("analysed-frame")).toBeHidden();
    await expect(page.getByLabel("Live camera preview")).toBeVisible();
    silent = false;
    await stopLive(page);
  });
});

test.describe("rate and permission", () => {
  test("analyses no faster than chosen", async ({ page }) => {
    await page.goto("/");
    await page.getByLabel("Frames per second").selectOption("10");
    await page.getByRole("button", { name: "Start camera" }).click();
    await expect(page.getByTestId("vehicle-box").first()).toBeVisible();
    await page.waitForTimeout(4000);
    const fps = parseFloat(await page.getByTestId("fps").innerText());
    expect(fps).toBeGreaterThan(8.5);
    expect(fps).toBeLessThan(10.8);
    await stopLive(page);
  });

  test("stops at once when camera permission is withdrawn", async ({ page }) => {
    await startLive(page);
    await page.evaluate(() => {
      navigator.mediaDevices.getUserMedia = () =>
        Promise.reject(new DOMException("", "NotAllowedError"));
      const track = (document.querySelector("video")!.srcObject as MediaStream).getVideoTracks()[0];
      track.stop();
      track.dispatchEvent(new Event("ended"));
    });
    await expect(
      page.getByRole("alert").filter({ hasText: "Camera access is blocked" }),
    ).toBeVisible();
    await expect(page.getByTestId("status")).toHaveText("Not running");
  });
});

/** The first JPEG of the still camera file, whose vehicle position is known. */
function stillPicture() {
  const file = readFileSync(path.join(FIXTURES, "still.mjpeg"));
  const end = file.indexOf(Buffer.from([0xff, 0xd9]));
  return file.subarray(0, end + 2).toString("base64");
}

/** A camera that the test can turn, like a phone. SYNTHETIC. */
async function turningCamera(page: Page) {
  await page.addInitScript((jpeg) => {
    const canvas = document.createElement("canvas");
    const photo = new Image();
    photo.src = `data:image/jpeg;base64,${jpeg}`;
    let portrait = false;
    const draw = () => {
      const [width, height] = portrait ? [720, 1280] : [1280, 720];
      if (canvas.width !== width) [canvas.width, canvas.height] = [width, height];
      const context = canvas.getContext("2d")!;
      context.fillStyle = "#666";
      context.fillRect(0, 0, width, height);
      const scale = width / photo.naturalWidth || 1;
      context.drawImage(photo, 0, 0, width, photo.naturalHeight * scale);
    };
    setInterval(draw, 33);
    draw();
    Object.assign(window, { turn: (tall: boolean) => (portrait = tall) });
    navigator.mediaDevices.getUserMedia = async () => canvas.captureStream(30);
  }, stillPicture());
}

for (const scale of [1, 2, 3]) {
  test(`boxes stay on the vehicle when the phone turns, at ${scale}x pixels`, async ({
    browser,
  }) => {
    const context = await browser.newContext({
      viewport: { width: 390, height: 780 },
      deviceScaleFactor: scale,
      isMobile: scale > 1,
      hasTouch: scale > 1,
      permissions: ["camera"],
    });
    const page = await context.newPage();
    await turningCamera(page);
    await startLive(page);
    const { box: expected } = JSON.parse(
      readFileSync(path.join(FIXTURES, "expected.json"), "utf8"),
    ) as { box: number[] };

    for (const portrait of [false, true, false]) {
      await page.evaluate(
        (tall) => (window as unknown as { turn(tall: boolean): void }).turn(tall),
        portrait,
      );
      await page.setViewportSize(
        portrait ? { width: 390, height: 780 } : { width: 780, height: 390 },
      );
      const shape = portrait ? 720 / 1280 : 1280 / 720;
      const read = () =>
        page.evaluate(() => {
          const canvas = document.querySelector<HTMLCanvasElement>("[data-testid=analysed-frame]")!;
          const box = document.querySelector("[data-testid=vehicle-box]")?.getBoundingClientRect();
          const area = canvas.getBoundingClientRect();
          return {
            encoded: canvas.width / canvas.height,
            displayed: area.width / area.height,
            left: box && (box.left - area.left) / area.width,
            right: box && (box.right - area.left) / area.width,
            bottom: box && (box.bottom - area.top) / area.height,
            overflow: document.documentElement.scrollWidth > innerWidth,
          };
        });
      await expect.poll(async () => (await read()).encoded).toBeCloseTo(shape, 2);
      await expect(page.getByTestId("vehicle-box").first()).toBeVisible();
      await page.waitForTimeout(500);
      const now = await read();
      expect(now.displayed).toBeCloseTo(shape, 1);
      expect(now.left!).toBeLessThan(0.04);
      expect(now.right!).toBeGreaterThan(expected[2] - 0.04);
      // In the tall picture the same photo fills only the top part.
      expect(now.bottom!).toBeCloseTo(portrait ? (720 / 1280) * (720 / 1280) : 1, 1);
      expect(now.overflow).toBe(false);
    }
    await stopLive(page);
    await context.close();
  });
}
