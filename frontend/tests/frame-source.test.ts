import { beforeEach, expect, it, vi } from "vitest";
import { VideoFrameSource } from "@/lib/frame-source";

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
  show(20, 2);
  show(30, 3);
  show(40, 4);
  expect((await source.next(1280, 1000))?.capturedAt).toBe(40);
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
  show(20, 2);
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
