/**
 * Try this computer's real camera, with both servers running. Prints and saves numbers only:
 * no picture is saved, shown or logged. Usage: node e2e/real-camera.mjs OUTPUT.json
 */
import { writeFileSync } from "node:fs";
import { chromium } from "@playwright/test";

const [output] = process.argv.slice(2);
const browser = await chromium.launch({ channel: "chrome" });
const context = await browser.newContext({ permissions: ["camera"] });
const page = await context.newPage();
await page.addInitScript(() => {
  window.delays = [];
  window.tracks = [];
  window.audioAsked = false;
  const native = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
  navigator.mediaDevices.getUserMedia = async (constraints) => {
    window.audioAsked ||= Boolean(constraints.audio);
    const stream = await native(constraints);
    window.tracks.push(...stream.getTracks());
    return stream;
  };
});

const runs = [];
await page.goto("http://localhost:3100");
for (const height of ["480", "720"]) {
  await page.getByLabel("Camera resolution").selectOption(height);
  const pressed = Date.now();
  await page.getByRole("button", { name: "Start camera" }).click();
  await page.getByTestId("analysed-frame").waitFor({ state: "visible", timeout: 20_000 });
  const firstResultMs = Date.now() - pressed;
  await page.waitForTimeout(6000);
  const seen = await page.evaluate(() => {
    const track = window.tracks.at(-1);
    const { width, height, frameRate } = track.getSettings();
    const canvas = document.querySelector("[data-testid=analysed-frame]");
    return {
      camera: { width, height, frame_rate: frameRate },
      analysed: { width: canvas.width, height: canvas.height },
      last_frame_id: Number(canvas.dataset.frameId),
      advice: document.querySelector("[data-testid=slow-warning]")?.textContent ?? null,
    };
  });
  const fps = parseFloat(await page.getByTestId("fps").innerText());
  const latency = parseFloat(await page.getByTestId("latency").innerText());
  const status = await page.getByTestId("status").innerText();
  await page.getByRole("button", { name: "Stop" }).click();
  await page.waitForTimeout(1000);
  const released = await page.evaluate(
    () =>
      window.tracks.every((track) => track.readyState === "ended") &&
      document.querySelector("video").srcObject === null,
  );
  runs.push({ asked_height: Number(height), first_result_ms: firstResultMs, ...seen });
  Object.assign(runs.at(-1), { shown_fps: fps, shown_latency_ms: latency, status, released });
}
const audioAsked = await page.evaluate(() => window.audioAsked);
await browser.close();
const result = {
  measured_at: new Date().toISOString(),
  input:
    "REAL built-in camera of the development laptop, not pointed at traffic; no picture was kept",
  microphone_requested: audioAsked,
  runs,
};
writeFileSync(output, JSON.stringify(result, null, 2) + "\n");
console.log(JSON.stringify(result, null, 1));
