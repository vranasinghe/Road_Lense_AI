import { beforeEach, expect, it, vi } from "vitest";
import { Pacer, plausible, VideoFrameSource } from "@/lib/frame-source";

type Callback = (now: number, metadata: { presentedFrames: number }) => void;

let show: (at: number, presented: number) => void;
let video: HTMLVideoElement;
let sizes: number[];

beforeEach(() => {
  let pending: Callback | null = null;
  show = (at, presentedFrames) => {
    const callback = pending;
    pending = null;
    callback?.(at, { presentedFrames });
  };
  video = {
    videoWidth: 1920,
    videoHeight: 1080,
    requestVideoFrameCallback: (callback: Callback) => (pending = callback),
  } as unknown as HTMLVideoElement;
  sizes = [100];
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({
    drawImage: vi.fn(),
  } as never);
  vi.spyOn(HTMLCanvasElement.prototype, "toBlob").mockImplementation((done) => {
    const size = sizes.length > 1 ? sizes.shift()! : sizes[0];
    done({ size, arrayBuffer: async () => new ArrayBuffer(size) } as Blob);
  });
});

it("uses the newest frame at once and counts the ones it passed over", async () => {
  const source = new VideoFrameSource(video);
  show(10, 1);
  expect((await source.next(1280, 1000))?.capturedAt).toBe(10);
  show(50, 2);
  show(90, 3);
  show(130, 4);
  expect((await source.next(1280, 1000))?.capturedAt).toBe(130);
  expect(source.skipped).toBe(2);
});

it("waits for a new frame rather than sending the same one twice", async () => {
  const source = new VideoFrameSource(video);
  show(10, 1);
  await source.next(1280, 1000);
  const settled = vi.fn();
  const pending = source.next(1280, 1000).then(settled);
  await Promise.resolve();
  expect(settled).not.toHaveBeenCalled();
  show(50, 2);
  await pending;
  expect(settled).toHaveBeenCalledOnce();
});

it("lowers the quality until the frame fits the server's limit", async () => {
  const source = new VideoFrameSource(video);
  sizes = [900, 700, 400];
  show(10, 1);
  expect((await source.next(1280, 500))?.jpeg.byteLength).toBe(400);
});

it("ends a waiting read when closed", async () => {
  const source = new VideoFrameSource(video);
  const pending = source.next(1280, 1000);
  source.close();
  expect(await pending).toBeNull();
});

it("keeps to the chosen rate without falling behind it", () => {
  for (const [camera, limit, expected] of [
    [30, 30, 300],
    [30, 15, 150],
    [30, 10, 100],
    [60, 30, 300],
    [24, 30, 240],
  ]) {
    const pacer = new Pacer(limit);
    let kept = 0;
    // Real cameras are uneven, so move every frame by up to 3 ms.
    for (let i = 0; i < camera * 10; i++) {
      if (pacer.accept((i * 1000) / camera + 3 * Math.sin(i * 7))) kept += 1;
    }
    expect(Math.abs(kept - expected), `${camera} to ${limit}`).toBeLessThanOrEqual(2);
  }
});

it("skips frames above the rate, but always sends what the video shows", async () => {
  const source = new VideoFrameSource(video, 10);
  show(0, 1);
  show(33, 2); // replaces the waiting frame, because drawing now would show this one
  expect((await source.next(1280, 1000))?.capturedAt).toBe(33);
  const pending = source.next(1280, 1000);
  show(66, 3);
  show(100, 4);
  expect((await pending)?.capturedAt).toBe(100);
});

it("uses the camera's own time only when it makes sense", () => {
  expect(plausible(undefined, 5000)).toBe(5000);
  expect(plausible(4960, 5000)).toBe(4960);
  expect(plausible(5001, 5000)).toBe(5000);
  expect(plausible(12, 5000)).toBe(5000);
});

it("measures what the camera delivers, even if few frames are used", () => {
  const source = new VideoFrameSource(video, 5);
  show(0, 1);
  expect(source.cameraFps).toBeNull();
  for (let i = 1; i <= 90; i++) show(i * 50, 1 + i);
  expect(source.cameraFps).toBeCloseTo(20);
});
