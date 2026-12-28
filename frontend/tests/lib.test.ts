import { describe, expect, it, vi } from "vitest";
import { cameraConstraints, cameraProblem, closeCamera, openCamera } from "@/lib/camera";
import { boxStyle, fitWithin } from "@/lib/geometry";
import { problem } from "@/lib/problems";
import { clampConfidence, encodeFrame, parseMessage } from "@/lib/protocol";
import { RollingStats } from "@/lib/stats";

describe("geometry", () => {
  it("places a normalised box by percentage", () => {
    expect(boxStyle([0.1, 0.2, 0.6, 0.95])).toEqual({
      left: "10%",
      top: "20%",
      width: "50%",
      height: "75%",
    });
  });
  it.each([
    [1920, 1080, 1280, 720],
    [1080, 1920, 720, 1280],
    [640, 480, 640, 480],
  ])("fits %ix%i into 1280 without enlarging", (w, h, width, height) => {
    expect(fitWithin(w, h, 1280)).toEqual({ width, height });
  });
});

describe("protocol", () => {
  it("writes the big-endian header the server expects", () => {
    const view = new DataView(encodeFrame(258, 1.5, new Uint8Array([255, 216]).buffer));
    expect([view.byteLength, view.getUint32(0), view.getFloat64(4)]).toEqual([14, 258, 1.5]);
    expect([view.getUint8(12), view.getUint8(13)]).toEqual([255, 216]);
  });
  it("ignores malformed messages", () => {
    expect([parseMessage("{"), parseMessage("null"), parseMessage(new Blob())]).toEqual([
      null,
      null,
      null,
    ]);
  });
  it("keeps confidence between 0.1 and 0.9", () => {
    expect([0, 0.5, 5, NaN].map(clampConfidence)).toEqual([0.1, 0.5, 0.9, 0.25]);
  });
});

describe("rolling stats", () => {
  it("measures rate and medians over the recent window only", () => {
    const stats = new RollingStats(1000);
    stats.add(0, 999, 999);
    for (let i = 0; i <= 10; i++) stats.add(2000 + i * 100, 40 + i, 60);
    expect(stats.read(3000)).toEqual({ fps: 10, inferenceMs: 45, latencyMs: 60 });
    expect(stats.read(9000)).toBeNull();
  });
});

describe("camera", () => {
  it("never asks for the microphone", () => {
    expect(cameraConstraints({ camera: "environment", height: 720 })).toMatchObject({
      audio: false,
      video: { facingMode: { ideal: "environment" }, height: { ideal: 720 } },
    });
    expect(cameraConstraints({ camera: "abc", height: 480 })).toMatchObject({
      video: { deviceId: { exact: "abc" } },
    });
  });
  it.each([
    ["NotAllowedError", "denied"],
    ["NotFoundError", "no_camera"],
    ["NotReadableError", "camera_busy"],
    ["Whatever", "camera_failed"],
  ] as const)("turns %s into a clear problem", (name, code) => {
    expect(cameraProblem(new DOMException("", name))).toBe(code);
    expect(problem(code).action.length).toBeGreaterThan(10);
  });
  it("reports insecure pages and unsupported browsers", async () => {
    vi.stubGlobal("isSecureContext", false);
    await expect(openCamera({ camera: "user", height: 720 })).rejects.toMatchObject({
      code: "insecure",
    });
    vi.stubGlobal("isSecureContext", true);
    await expect(openCamera({ camera: "user", height: 720 })).rejects.toMatchObject({
      code: "unsupported",
    });
    vi.unstubAllGlobals();
  });
  it("stops every track", () => {
    const tracks = [{ stop: vi.fn() }, { stop: vi.fn() }];
    closeCamera({ getTracks: () => tracks } as unknown as MediaStream);
    tracks.forEach((track) => expect(track.stop).toHaveBeenCalledOnce());
  });
});
