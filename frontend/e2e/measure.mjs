/**
 * Measure the whole path in a real browser: camera frame to drawn result.
 * Needs both servers running. Usage: node e2e/measure.mjs <output.json> [screenshot folder]
 * The camera is SYNTHETIC (see scripts/make_e2e_camera.py). Speed only, not accuracy.
 */
import { writeFileSync } from "node:fs";
import path from "node:path";
import { chromium } from "@playwright/test";

const [output, shots] = process.argv.slice(2);
const SECONDS = 12;
const counting = !process.env.NO_LINE; // set NO_LINE=1 to measure without a counting line
const browser = await chromium.launch({
  channel: "chrome",
  args: [
    "--use-fake-ui-for-media-stream",
    "--use-fake-device-for-media-stream",
    `--use-file-for-fake-video-capture=${path.resolve("e2e/.fixtures/pan.mjpeg")}`,
  ],
});
const results = [];
for (const [size, viewport, colorScheme] of [
  [320, { width: 390, height: 844 }, "dark"],
  [480, { width: 768, height: 1024 }, "light"],
  [640, { width: 1440, height: 900 }, "light"],
]) {
  const page = await browser.newPage({ viewport, colorScheme });
  const sent = new Map();
  const inference = [];
  page.on("websocket", (socket) => {
    socket.on("framesent", ({ payload }) => {
      if (typeof payload !== "string") sent.set(payload.readUInt32BE(0), payload.length);
    });
    socket.on("framereceived", ({ payload }) => {
      const message = JSON.parse(payload);
      if (message.type === "result") inference.push(message.inference_ms);
    });
  });
  // Time every frame from camera arrival to the first paint after its result. The client's clock
  // starts when it opens the socket, so capture times in the frame header are relative to 1 s before that.
  await page.addInitScript(() => {
    window.delays = [];
    const Native = window.WebSocket;
    window.WebSocket = class extends Native {
      constructor(url) {
        super(url);
        const opened = performance.now();
        this.addEventListener("message", ({ data }) => {
          const message = JSON.parse(data);
          if (message.type !== "result") return;
          requestAnimationFrame((now) =>
            window.delays.push(now - (opened - 1000) - message.captured_ms),
          );
        });
      }
    };
  });
  await page.goto("http://localhost:3100");
  if (shots && size === 640) await page.screenshot({ path: `${shots}/idle.png` });
  await page.getByLabel("Analysis detail").selectOption(String(size));
  await page.getByRole("button", { name: "Start camera" }).click();
  await page.getByTestId("vehicle-box").first().waitFor();
  if (counting) {
    await page.getByRole("button", { name: "Draw counting line" }).click();
    await page.getByRole("button", { name: "Place a level line for me" }).click();
    await page.getByRole("button", { name: "Save line" }).click();
    await page.getByTestId("volume").waitFor();
  }
  await page.waitForTimeout(3000);
  sent.clear();
  await page.evaluate(() => (window.delays.length = 0));
  inference.length = 0;
  const fps = [];
  for (let i = 0; i < SECONDS; i++) {
    await page.waitForTimeout(1000);
    fps.push(parseFloat(await page.getByTestId("fps").innerText()));
  }
  const delays = await page.evaluate(() => window.delays);
  if (shots) await page.screenshot({ path: `${shots}/live-${size}.png`, fullPage: true });
  const at = (values, q) =>
    [...values].sort((a, b) => a - b)[Math.min(values.length - 1, Math.floor(values.length * q))];
  results.push({
    image_size: size,
    seconds: SECONDS,
    results: inference.length,
    fps: +(inference.length / SECONDS).toFixed(1),
    displayed_fps_median: at(fps, 0.5),
    camera_to_drawn_ms: {
      p50: +at(delays, 0.5).toFixed(1),
      p95: +at(delays, 0.95).toFixed(1),
      max: +Math.max(...delays).toFixed(1),
    },
    inference_ms: { p50: at(inference, 0.5), p95: at(inference, 0.95) },
    mean_frame_kb: +([...sent.values()].reduce((a, b) => a + b, 0) / sent.size / 1024).toFixed(1),
  });
  await page.getByRole("button", { name: "Stop" }).click();
  await page.close();
}
await browser.close();
const model = await (await fetch("http://127.0.0.1:8000/api/v1/model")).json();
writeFileSync(
  output,
  JSON.stringify(
    {
      measured_at: new Date().toISOString(),
      input: `SYNTHETIC 1280x720 30 FPS fake camera, ${counting ? 1 : 0} counting lines; localhost; speed only, not accuracy`,
      device: model.device,
      results,
    },
    null,
    2,
  ) + "\n",
);
console.log(JSON.stringify(results));
