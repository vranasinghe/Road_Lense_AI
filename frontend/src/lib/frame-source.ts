import { fitWithin } from "./geometry";

export interface CapturedFrame {
  jpeg: ArrayBuffer;
  capturedAt: number;
}

export interface FrameSource {
  /** Resolves with the next new camera frame, or null once closed. */
  next(maxSide: number, maxBytes: number): Promise<CapturedFrame | null>;
  /** Camera frames that were never sent. */
  readonly skipped: number;
  close(): void;
}

const QUALITIES = [0.8, 0.6, 0.4];

/**
 * Reads the newest camera frame on demand, so nothing queues while the server is busy. If a frame
 * arrived while waiting for the last result it is used at once, without waiting for another.
 */
export class VideoFrameSource implements FrameSource {
  skipped = 0;
  private closed = false;
  private freshAt: number | null = null;
  private presented: number | null = null;
  private lastSent: number | null = null;
  private wake: (() => void) | null = null;
  private timer?: ReturnType<typeof setInterval>;
  private readonly canvas = document.createElement("canvas");

  constructor(private readonly video: HTMLVideoElement) {
    if ("requestVideoFrameCallback" in video) this.watch();
    else this.timer = setInterval(() => this.arrived(performance.now(), null), 33);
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
        if (blob && blob.size <= maxBytes) return { jpeg: await blob.arrayBuffer(), capturedAt };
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
    this.video.requestVideoFrameCallback((now, { presentedFrames }) => {
      if (this.closed) return;
      this.arrived(now, presentedFrames);
      this.watch();
    });
  }

  private arrived(at: number, presented: number | null) {
    this.freshAt = at;
    this.presented = presented;
    this.wake?.();
    this.wake = null;
  }
}
