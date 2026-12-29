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
  ready(next_frame_id = 0, revision = 1) {
    this.open();
    const counting = { revision };
    const limits = { max_width: 1280, max_bytes: 1000, heartbeat_ms: 5000 };
    this.say({ type: "ready", next_frame_id, ...limits, counting });
  }
  get pings() {
    return this.sent.filter((data) => typeof data === "string" && data.includes('"ping"')).length;
  }
  get changes() {
    return this.sent
      .filter((data) => typeof data === "string")
      .map((data) => JSON.parse(data as string))
      .filter(({ type }) => ["configure", "reset", "alerts"].includes(type));
  }
  get frames() {
    return this.sent
      .filter((data) => typeof data !== "string")
      .map((data) => new DataView(data as ArrayBuffer).getUint32(0));
  }
}

const image = {} as HTMLCanvasElement;

class FakeSource implements FrameSource {
  skipped = 7;
  cameraFps = null;
  closed = false;
  captures = 0;
  async next(): Promise<CapturedFrame | null> {
    this.captures += 1;
    return this.closed ? null : { jpeg: new ArrayBuffer(2), capturedAt: this.captures, image };
  }
  close() {
    this.closed = true;
  }
}

const result = (frame_id: number) => ({ type: "result", frame_id, vehicles: [] });
const settle = () => vi.advanceTimersByTimeAsync(0);
const last = () => FakeSocket.all.at(-1)!;

let source: FakeSource;
let events: {
  statuses: string[];
  results: number[];
  captures: number[];
  ends: (string | null)[];
  revisions: number[];
  refused: number;
};
let client: LiveClient;

beforeEach(() => {
  vi.useFakeTimers();
  vi.stubGlobal("WebSocket", FakeSocket);
  FakeSocket.all = [];
  source = new FakeSource();
  events = { statuses: [], results: [], captures: [], ends: [], revisions: [], refused: 0 };
  client = new LiveClient({
    url: "ws://test",
    token: "secret",
    source,
    onStatus: (status) => events.statuses.push(status),
    onResult: (message, frame) => {
      events.results.push(message.frame_id);
      events.captures.push(frame.capturedAt);
    },
    onCounting: (counting) => events.revisions.push(counting.revision),
    onConfigError: () => (events.refused += 1),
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
      version: 2,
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
    last().say({ type: "frame_error", frame_id: 0, code: "bad_image" });
    await settle();
    expect(last().frames).toEqual([0, 1]);
    expect(events.results).toEqual([]);
  });
});

describe("matching frames", () => {
  it("hands over each result with the picture it was made from", async () => {
    last().ready(40);
    for (const frameId of [40, 41, 42]) {
      await settle();
      last().say(result(frameId));
    }
    expect(events.results).toEqual([40, 41, 42]);
    expect(events.captures).toEqual([1, 2, 3]);
  });

  it("never matches a result from before a reconnect to a newer picture", async () => {
    last().ready();
    await settle();
    const old = last();
    old.drop();
    await vi.advanceTimersByTimeAsync(250);
    last().ready(1);
    await settle();
    old.say(result(0));
    last().say(result(0));
    expect(events.results).toEqual([]);
  });
});

describe("heartbeat", () => {
  const source = () => (client as unknown as { options: { source: FakeSource } }).options.source;

  it("notices a dead connection when the camera sends nothing", async () => {
    source().next = () => new Promise(() => {}); // for example, a muted camera
    last().ready();
    await vi.advanceTimersByTimeAsync(5000);
    expect(last().pings).toBe(1);
    await vi.advanceTimersByTimeAsync(10_000);
    expect(events.statuses.at(-1)).toBe("reconnecting");
  });

  it("keeps a quiet connection that still answers", async () => {
    source().next = () => new Promise(() => {});
    last().ready();
    for (let i = 0; i < 12; i++) {
      await vi.advanceTimersByTimeAsync(5000);
      last().say({ type: "pong", sent_ms: 0 });
    }
    expect([FakeSocket.all.length, last().pings]).toEqual([1, 12]);
  });

  it("stops when the session does", async () => {
    last().ready();
    client.stop();
    await vi.advanceTimersByTimeAsync(2000);
    const pings = last().pings;
    await vi.advanceTimersByTimeAsync(60_000);
    expect(last().pings).toBe(pings);
    expect(vi.getTimerCount()).toBe(0);
  });
});

describe("counting changes", () => {
  it("sends one change at a time and reports the confirmation", () => {
    last().ready();
    client.resetCounts();
    client.configure({ lines: [], regions: [], speed: null }); // ignored: the first change is not confirmed yet
    expect(last().changes).toEqual([{ type: "reset" }]);
    last().say({ type: "counting", counting: { revision: 2 } });
    client.configure({ lines: [], regions: [], speed: null });
    expect(last().changes).toHaveLength(2);
    expect(events.revisions).toEqual([1, 2]);
  });

  it("sends a lost change again after reconnecting", async () => {
    last().ready();
    client.configure({ lines: [], regions: [], speed: null });
    last().drop();
    await vi.advanceTimersByTimeAsync(250);
    last().ready(1, 1); // the server never saw it
    expect(last().changes).toEqual([{ type: "configure", lines: [], regions: [], speed: null }]);
  });

  it("does not repeat a change whose confirmation was lost", async () => {
    last().ready();
    client.resetCounts();
    last().drop();
    await vi.advanceTimersByTimeAsync(250);
    last().ready(1, 2); // already applied
    expect(last().changes).toEqual([]);
    expect(events.revisions.at(-1)).toBe(2);
  });

  it("sends alert settings again when the confirmation was lost", async () => {
    last().ready();
    client.setAlerts({ level: "moderate", confirm_s: 60 });
    last().drop();
    await vi.advanceTimersByTimeAsync(250);
    last().ready(1, 1);
    expect(last().changes).toEqual([{ type: "alerts", level: "moderate", confirm_s: 60 }]);
  });

  it("keeps running after a refused change", () => {
    last().ready();
    client.configure({ lines: [], regions: [], speed: null });
    last().say({ type: "config_error", code: "invalid_lines", detail: "" });
    expect(events.refused).toBe(1);
    client.resetCounts();
    expect(last().changes).toHaveLength(2);
    expect(events.ends).toEqual([]);
  });

  it("reports the final totals before ending", async () => {
    last().ready();
    await settle();
    client.stop();
    last().say({ type: "ended", duration_ms: 5, counting: { revision: 9 } });
    expect(events.revisions.at(-1)).toBe(9);
    expect(events.ends).toEqual([null]);
  });
});

describe("recovery", () => {
  it("reconnects and continues the frame_id", async () => {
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

  it.each([["never opens"], ["opens but is never ready"]])(
    "retries a connection that %s",
    async (what) => {
      if (what.startsWith("opens")) last().open();
      await vi.advanceTimersByTimeAsync(10_250);
      expect(FakeSocket.all).toHaveLength(2);
      expect(events.statuses.at(-1)).toBe("reconnecting");
    },
  );

  it("replaces a connection that stops answering", async () => {
    last().ready();
    await vi.advanceTimersByTimeAsync(10_250);
    expect(FakeSocket.all).toHaveLength(2);
  });

  it.each([
    [4429, "busy"],
    [4409, "replaced"],
    [4408, "idle"],
    [4410, "time_limit"],
    [4430, "visitor_limit"],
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
    last().say({ type: "ended", counting: { revision: 1 } });
    last().drop(1000);
    await vi.advanceTimersByTimeAsync(5000);
    expect([events.ends, source.closed]).toEqual([[null], true]);
  });

  it("ends even if the server never confirms or never connected", async () => {
    client.stop();
    expect(events.ends).toEqual([null]);
  });
});
