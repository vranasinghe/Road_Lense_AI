/** Rolling measurements over the most recent results. */
export class RollingStats {
  private samples: { at: number; inference: number; latency: number }[] = [];

  constructor(private readonly windowMs = 3000) {}

  add(at: number, inference: number, latency: number) {
    this.samples.push({ at, inference, latency });
    this.trim(at);
  }

  reset() {
    this.samples = [];
  }

  read(now: number) {
    this.trim(now);
    const count = this.samples.length;
    if (count < 2) return null;
    const span = this.samples[count - 1].at - this.samples[0].at;
    return {
      fps: span > 0 ? ((count - 1) * 1000) / span : 0,
      inferenceMs: median(this.samples.map((s) => s.inference)),
      latencyMs: median(this.samples.map((s) => s.latency)),
    };
  }

  private trim(now: number) {
    while (this.samples.length && now - this.samples[0].at > this.windowMs) this.samples.shift();
  }
}

function median(values: number[]) {
  const sorted = [...values].sort((a, b) => a - b);
  const middle = sorted.length >> 1;
  return sorted.length % 2 ? sorted[middle] : (sorted[middle - 1] + sorted[middle]) / 2;
}

/** What to do about a low rate, which depends on what is holding it back. */
export function slowAdvice(
  { fps, cameraFps }: { fps: number; cameraFps: number | null },
  maxFps: number,
): string {
  if (cameraFps !== null && cameraFps < 12 && fps > cameraFps * 0.8) {
    return `The camera itself sends only ${Math.round(cameraFps)} a second, which is common in poor light. Add light, or try another camera or resolution.`;
  }
  if (fps > maxFps * 0.8) return "Choose more frames per second.";
  return "Try a lower analysis detail.";
}
