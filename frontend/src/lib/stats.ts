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
