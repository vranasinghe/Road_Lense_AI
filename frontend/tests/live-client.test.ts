import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { CapturedFrame, FrameSource } from "@/lib/frame-source";
import { LiveClient } from "@/lib/live-client";

class FakeSocket {
  static OPEN = 1;
  static all: FakeSocket[] = [];
  readyState = 0;
  sent: (string | ArrayBuffer)[] = [];
  onopen?: () => void;
  onmessage?: (event: { data: string }) => void;
  onclose?: (event: { code: number }) => void;
  constructor(readonly url: string) {
    FakeSocket.all.push(this);
  }
  send(data: string | ArrayBuffer) {
    this.sent.push(data);
  }
  close() {
    this.readyState = 3;
  }
  open() {
    this.readyState = 1;
    this.onopen?.();
  }
  say(message: object) {
    this.onmessage?.({ data: JSON.stringify(message) });
  }
  drop(code = 1006) {
    this.readyState = 3;
    this.onclose?.({ code });
  }
  ready(next_sequence = 0) {
    this.open();
    this.say({ type: "ready", next_sequence, max_width: 1280, max_bytes: 1000 });
  }
  get frames() {
    return this.sent
      .filter((data) => typeof data !== "string")
      .map((data) => new DataView(data as ArrayBuffer).getUint32(0));
  }
}

class FakeSource implements FrameSource {
  skipped = 7;
  closed = false;
  captures = 0;
  async next(): Promise<CapturedFrame | null> {
    this.captures += 1;
    return this.closed ? null : { jpeg: new ArrayBuffer(2), capturedAt: performance.now() };
  }
  close() {
    this.closed = true;
  }
}

const result = (sequence: number) => ({ type: "result", sequence, vehicles: [] });
const settle = () => vi.advanceTimersByTimeAsync(0);
const last = () => FakeSocket.all.at(-1)!;

let source: FakeSource;
let events: { statuses: string[]; results: number[]; ends: (string | null)[] };
let client: LiveClient;

beforeEach(() => {
  vi.useFakeTimers();
  vi.stubGlobal("WebSocket", FakeSocket);
  FakeSocket.all = [];
  source = new FakeSource();
  events = { statuses: [], results: [], ends: [] };
  client = new LiveClient({
    url: "ws://test",
    token: "secret",
    source,
    onStatus: (status) => events.statuses.push(status),
    onResult: (message) => events.results.push(message.sequence),
    onEnd: (problem) => events.ends.push(problem),
  });
  client.start();
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("backpressure", () => {
  it("sends the token first and keeps it out of the address", () => {
    last().open();
    expect(JSON.parse(last().sent[0] as string)).toEqual({
      type: "start",
      version: 1,
      token: "secret",
    });
    expect(last().url).not.toContain("secret");
  });

  it("never captures or sends a second frame before the first result", async () => {
    last().ready();
    await vi.advanceTimersByTimeAsync(5000);
    expect([last().frames, source.captures]).toEqual([[0], 1]);
    last().say(result(0));
    await settle();
    expect(last().frames).toEqual([0, 1]);
  });

  it("continues after a rejected frame, and ignores results it is not waiting for", async () => {
    last().ready();
    await settle();
    last().say(result(99));
    await settle();
    expect(last().frames).toEqual([0]);
    last().say({ type: "frame_error", sequence: 0, code: "bad_image" });
    await settle();
    expect(last().frames).toEqual([0, 1]);
    expect(events.results).toEqual([]);
  });
});

describe("recovery", () => {
  it("reconnects and continues the sequence", async () => {
    last().ready();
    await settle();
    last().drop();
    expect(events.statuses.at(-1)).toBe("reconnecting");
    await vi.advanceTimersByTimeAsync(250);
    expect(FakeSocket.all).toHaveLength(2);
    last().ready(1);
    await settle();
    expect(last().frames).toEqual([1]);
    expect(events.statuses.at(-1)).toBe("live");
  });

  it("gives up after 30 seconds and releases the source", async () => {
    last().ready();
    await settle();
    last().drop();
    for (let i = 0; i < 20 && !events.ends.length; i++) {
      await vi.advanceTimersByTimeAsync(4000);
      last().drop();
    }
    expect(events.ends).toEqual(["lost"]);
    expect(source.closed).toBe(true);
    const count = FakeSocket.all.length;
    await vi.advanceTimersByTimeAsync(60_000);
    expect(FakeSocket.all).toHaveLength(count);
  });

  it("replaces a connection that stops answering", async () => {
    last().ready();
    await vi.advanceTimersByTimeAsync(10_250);
    expect(FakeSocket.all).toHaveLength(2);
  });

  it.each([
    [4429, "busy"],
    [4409, "replaced"],
    [4408, "idle"],
    [4400, "protocol"],
  ])("does not retry close code %i", async (code, problem) => {
    last().drop(code);
    await vi.advanceTimersByTimeAsync(60_000);
    expect([events.ends, FakeSocket.all.length]).toEqual([[problem], 1]);
  });
});

describe("stopping", () => {
  it("reports skipped frames, then ends once", async () => {
    last().ready();
    await settle();
    client.stop();
    expect(JSON.parse(last().sent.at(-1) as string)).toEqual({ type: "stop", dropped_frames: 7 });
    last().say({ type: "ended", status: "completed" });
    last().drop(1000);
    await vi.advanceTimersByTimeAsync(5000);
    expect([events.ends, source.closed]).toEqual([[null], true]);
  });

  it("ends even if the server never confirms or never connected", async () => {
    client.stop();
    expect(events.ends).toEqual([null]);
  });
});
