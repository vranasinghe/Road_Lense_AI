import type { FrameSource } from "./frame-source";
import type { ProblemCode } from "./problems";
import {
  encodeFrame,
  parseMessage,
  type CountingLine,
  type CountingState,
  type ReadyMessage,
  type ResultMessage,
} from "./protocol";

export type ConnectionStatus = "connecting" | "live" | "reconnecting" | "ended";

export interface LiveClientOptions {
  url: string;
  token: string;
  source: FrameSource;
  onStatus(status: ConnectionStatus): void;
  onResult(result: ResultMessage, latencyMs: number): void;
  /** Full totals: on connecting, after a change, and (with the duration) when the session ends. */
  onCounting(counting: CountingState, finalDurationMs?: number): void;
  /** The server refused a change of lines. The previous lines are still counting. */
  onConfigError(): void;
  onEnd(problem: ProblemCode | null): void;
  /** Total time to keep trying after losing the connection. Matches the server. */
  reconnectForMs?: number;
}

type Change = { type: "configure"; lines: CountingLine[] } | { type: "reset" };

const RESULT_TIMEOUT_MS = 10_000;
const STOP_TIMEOUT_MS = 2_000;

const CLOSE_PROBLEMS: Record<number, ProblemCode> = {
  4400: "protocol",
  4401: "protocol",
  4404: "lost",
  4408: "idle",
  4409: "replaced",
  4413: "protocol",
  4429: "busy",
};

/**
 * Sends one frame, waits for its result, then sends the newest frame. A slow server lowers the
 * frame rate instead of building up delay.
 */
export class LiveClient {
  private socket: WebSocket | null = null;
  private limits: ReadyMessage | null = null;
  private inFlight: { sequence: number; capturedAt: number } | null = null;
  private sequence = 0;
  private readonly startedAt = performance.now();
  private pumping = false;
  /** A change that the server has not confirmed yet. It is sent again after a reconnect. */
  private change: Change | null = null;
  private revision = 0;
  private stopping = false;
  private finished = false;
  private lostAt: number | null = null;
  private attempts = 0;
  private retryTimer?: ReturnType<typeof setTimeout>;
  private resultTimer?: ReturnType<typeof setTimeout>;

  constructor(private readonly options: LiveClientOptions) {}

  start() {
    this.options.onStatus("connecting");
    this.connect();
  }

  /** Finish the session. The camera can be released straight away. */
  stop() {
    if (this.finished || this.stopping) return;
    this.stopping = true;
    if (this.limits && this.socket?.readyState === WebSocket.OPEN) {
      this.socket.send(
        JSON.stringify({ type: "stop", dropped_frames: this.options.source.skipped }),
      );
      this.retryTimer = setTimeout(() => this.finish(null), STOP_TIMEOUT_MS);
    } else {
      this.finish(null);
    }
  }

  /** Replace all lines, which starts counting from zero. */
  configure(lines: CountingLine[]) {
    this.request({ type: "configure", lines });
  }

  resetCounts() {
    this.request({ type: "reset" });
  }

  private request(change: Change) {
    if (this.change || this.finished || this.stopping) return;
    this.change = change;
    this.sendChange();
  }

  private sendChange() {
    if (this.change && this.limits && this.socket?.readyState === WebSocket.OPEN) {
      this.socket.send(JSON.stringify(this.change));
    }
  }

  private counted(counting: CountingState) {
    this.revision = counting.revision;
    this.options.onCounting(counting);
  }

  private connect() {
    const socket = new WebSocket(this.options.url);
    this.socket = socket;
    this.limits = null;
    this.inFlight = null;
    socket.onopen = () =>
      socket.send(JSON.stringify({ type: "start", version: 1, token: this.options.token }));
    socket.onmessage = (event) => {
      if (this.socket === socket) this.receive(event.data);
    };
    socket.onclose = (event) => {
      if (this.socket === socket) this.disconnected(event.code);
    };
  }

  private receive(data: unknown) {
    const message = parseMessage(data);
    if (!message) return;
    if (message.type === "ready") {
      this.limits = message;
      this.sequence = Math.max(this.sequence, message.next_sequence);
      this.lostAt = null;
      this.attempts = 0;
      // A higher revision means the change arrived and only its confirmation was lost.
      if (message.counting.revision > this.revision) this.change = null;
      this.counted(message.counting);
      this.sendChange();
      this.options.onStatus("live");
      void this.pump();
    } else if (message.type === "ended") {
      this.options.onCounting(message.counting, message.duration_ms);
      this.finish(null);
    } else if (message.type === "counting") {
      this.change = null;
      this.counted(message.counting);
    } else if (message.type === "config_error") {
      this.change = null;
      this.options.onConfigError();
    } else if (this.inFlight?.sequence === message.sequence) {
      const { capturedAt } = this.inFlight;
      this.inFlight = null;
      clearTimeout(this.resultTimer);
      if (message.type === "result" && !this.stopping) {
        this.options.onResult(message, performance.now() - capturedAt);
      }
      void this.pump();
    }
  }

  private async pump() {
    if (this.pumping || this.inFlight || !this.limits || this.stopping || this.finished) return;
    this.pumping = true;
    try {
      const frame = await this.options.source.next(this.limits.max_width, this.limits.max_bytes);
      // The connection may have changed while the frame was being captured.
      if (!frame || !this.limits || this.stopping || this.finished) return;
      if (this.socket?.readyState !== WebSocket.OPEN) return;
      const sequence = this.sequence++;
      this.inFlight = { sequence, capturedAt: frame.capturedAt };
      this.socket.send(encodeFrame(sequence, frame.capturedAt - this.startedAt, frame.jpeg));
      this.resultTimer = setTimeout(() => this.reconnectNow(), RESULT_TIMEOUT_MS);
    } finally {
      this.pumping = false;
    }
  }

  /** The connection looks open but has stopped answering. */
  private reconnectNow() {
    const socket = this.socket;
    this.socket = null;
    socket?.close();
    this.disconnected(1006);
  }

  private disconnected(code: number) {
    clearTimeout(this.resultTimer);
    const wasLive = this.limits !== null;
    this.limits = null;
    this.inFlight = null;
    if (this.finished) return;
    if (this.stopping || code === 1000) return this.finish(null);
    const known = CLOSE_PROBLEMS[code];
    if (known) return this.finish(known);

    const now = performance.now();
    this.lostAt ??= now;
    if (now - this.lostAt >= (this.options.reconnectForMs ?? 30_000)) {
      return this.finish(wasLive || this.sequence > 0 ? "lost" : "offline");
    }
    this.options.onStatus("reconnecting");
    this.retryTimer = setTimeout(() => this.connect(), Math.min(4000, 250 * 2 ** this.attempts++));
  }

  private finish(problem: ProblemCode | null) {
    if (this.finished) return;
    this.finished = true;
    clearTimeout(this.retryTimer);
    clearTimeout(this.resultTimer);
    this.options.source.close();
    const socket = this.socket;
    this.socket = null;
    socket?.close();
    this.options.onStatus("ended");
    this.options.onEnd(problem);
  }
}
