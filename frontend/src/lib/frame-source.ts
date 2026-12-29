import { fitWithin } from "./geometry";

export interface CapturedFrame {
  jpeg: ArrayBuffer;
  capturedAt: number;
  /** The same picture, for showing with its results. Overwritten by the next call to next(). */
  image: HTMLCanvasElement;
}

/** Chooses frames at an even rate, up to a limit. */
export class Pacer {
  private readonly interval: number;
  private due = -Infinity;

  constructor(maxFps: number) {
    this.interval = 1000 / maxFps;
  }

  accept(at: number): boolean {
    if (at < this.due - this.interval / 4) return false; // camera times are not perfectly even
    const next = this.due + this.interval;
    this.due = next > at ? next : at + this.interval;
    return true;
  }
}

export interface FrameSource {
  /** Resolves with the next new camera frame, or null once closed. */
  next(maxSide: number, maxBytes: number): Promise<CapturedFrame | null>;
  /** Camera frames that were never sent. */
  readonly skipped: number;
  /** What the camera itself delivers, whatever is sent. Null until known. */
  readonly cameraFps: number | null;
  close(): void;
}

export const MAX_CAPTURE_AGE_MS = 1000;
const QUALITIES = [0.8, 0.6, 0.4];
const RATE_WINDOW_MS = 3000;

/**
 * Reads the newest camera frame on demand, so nothing queues while the server is busy. If a frame
 * arrived while waiting for the last result it is used at once, without waiting for another.
 */
export class VideoFrameSource implements FrameSource {
  skipped = 0;
  private closed = false;
  private recent: { at: number; presented: number }[] = [];
  private freshAt: number | null = null;
  private lastAt = -Infinity;
  private presented: number | null = null;
  private lastSent: number | null = null;
  private wake: (() => void) | null = null;
  private timer?: ReturnType<typeof setInterval>;
  private readonly canvas = document.createElement("canvas");
  private readonly pacer: Pacer;

  constructor(
    private readonly video: HTMLVideoElement,
    maxFps = 30,
  ) {
    this.pacer = new Pacer(maxFps);
    if ("requestVideoFrameCallback" in video) this.watch();
    else this.timer = setInterval(() => this.arrived(performance.now(), null), 33);
  }

  get cameraFps() {
    const first = this.recent[0];
    const last = this.recent.at(-1);
    if (!first || !last || last.at - first.at < RATE_WINDOW_MS / 3) return null;
    return ((last.presented - first.presented) * 1000) / (last.at - first.at);
  }

  async next(maxSide: number, maxBytes: number): Promise<CapturedFrame | null> {
    while (!this.closed) {
      if (this.freshAt === null) await new Promise<void>((resolve) => (this.wake = resolve));
      const { videoWidth, videoHeight } = this.video;
      const capturedAt = this.freshAt;
      this.freshAt = null;
      if (this.closed) break;
      if (capturedAt === null || !videoWidth || !videoHeight) continue;
      if (this.presented !== null) {
        if (this.lastSent !== null) {
          this.skipped += Math.max(0, this.presented - this.lastSent - 1);
        }
        this.lastSent = this.presented;
      }
      const { width, height } = fitWithin(videoWidth, videoHeight, maxSide);
      if (this.canvas.width !== width) this.canvas.width = width;
      if (this.canvas.height !== height) this.canvas.height = height;
      this.canvas.getContext("2d", { alpha: false })!.drawImage(this.video, 0, 0, width, height);
      for (const quality of QUALITIES) {
        const blob = await new Promise<Blob | null>((resolve) =>
          this.canvas.toBlob(resolve, "image/jpeg", quality),
        );
        if (blob && blob.size <= maxBytes) {
          return { jpeg: await blob.arrayBuffer(), capturedAt, image: this.canvas };
        }
      }
      this.skipped += 1; // too large even at the lowest quality
    }
    return null;
  }

  close() {
    this.closed = true;
    clearInterval(this.timer);
    this.wake?.();
    this.canvas.width = this.canvas.height = 0;
  }

  private watch() {
    this.video.requestVideoFrameCallback((now, { presentedFrames, captureTime }) => {
      if (this.closed) return;
      this.arrived(plausible(captureTime, now), presentedFrames);
      this.watch();
    });
  }

  private arrived(at: number, presented: number | null) {
    this.presented = presented;
    if (at <= this.lastAt) return; // times must increase
    this.lastAt = at;
    if (presented !== null) {
      this.recent.push({ at, presented });
      while (at - this.recent[0].at > RATE_WINDOW_MS) this.recent.shift();
    }
    // A waiting frame is always replaced by the newest, which is what the video now shows.
    if (this.freshAt === null && !this.pacer.accept(at)) return;
    this.freshAt = at;
    this.wake?.();
    this.wake = null;
  }
}

/** Some browsers say when the camera took the frame. Otherwise use when it reached the page. */
export function plausible(captureTime: number | undefined, now: number): number {
  return captureTime !== undefined && captureTime <= now && now - captureTime < MAX_CAPTURE_AGE_MS
    ? captureTime
    : now;
}
