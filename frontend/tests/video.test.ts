import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { sameShape } from "@/lib/geometry";
import { isProblemCode } from "@/lib/problems";
import { cancelVideo, checkFile, MAX_VIDEO_BYTES, uploadVideo, videoProgress } from "@/lib/video";

const session = { id: "abc", token: "secret" };

describe("choosing a file", () => {
  it.each([
    ["road.mp4", "video/mp4", "video/mp4"],
    ["ROAD.MOV", "", "video/quicktime"], // Windows often gives no type
    ["road.webm", "video/webm", "video/webm"],
  ])("accepts %s", (name, type, expected) => {
    expect(checkFile({ name, type, size: 10 })).toBe(expected);
  });
  it.each([
    [{ name: "road.avi", type: "video/x-msvideo", size: 10 }, "unsupported_video"],
    [{ name: "road", type: "", size: 10 }, "unsupported_video"],
    [{ name: "road.mp4", type: "video/mp4", size: MAX_VIDEO_BYTES + 1 }, "video_too_large"],
    [{ name: "road.mp4", type: "video/mp4", size: 0 }, "bad_video"],
  ])("explains why %o cannot be used", (file, code) => {
    expect(() => checkFile(file)).toThrow(expect.objectContaining({ code }));
  });
});

class FakeRequest {
  static last: FakeRequest;
  upload: { onprogress?: (event: { loaded: number; total: number }) => void } = {};
  headers: Record<string, string> = {};
  status = 0;
  response: unknown = null;
  onload?: () => void;
  onerror?: () => void;
  ontimeout?: () => void;
  onabort?: () => void;
  body?: unknown;
  url = "";
  constructor() {
    FakeRequest.last = this;
  }
  open(_: string, url: string) {
    this.url = url;
  }
  setRequestHeader(name: string, value: string) {
    this.headers[name] = value;
  }
  send(body: unknown) {
    this.body = body;
  }
  abort() {
    this.onabort?.();
  }
  answer(status: number, response: unknown) {
    this.status = status;
    this.response = response;
    this.onload?.();
  }
}

describe("uploading", () => {
  const file = new File(["x"], "my holiday address.mp4");
  let stop: AbortController;
  let seen: number[];
  const send = () => uploadVideo(session, file, "video/mp4", (f) => seen.push(f), stop.signal);

  beforeEach(() => {
    vi.stubGlobal("XMLHttpRequest", FakeRequest);
    stop = new AbortController();
    seen = [];
  });
  afterEach(() => vi.unstubAllGlobals());

  it("reports progress, and sends neither the file's name nor the token in the address", async () => {
    const pending = send();
    const request = FakeRequest.last;
    request.upload.onprogress?.({ loaded: 5, total: 10 });
    request.answer(202, { stage: "waiting" });
    expect(await pending).toEqual({ stage: "waiting" });
    expect(seen).toEqual([0.5]);
    expect(request.body).toBe(file);
    expect(request.url + JSON.stringify(request.headers)).not.toContain("holiday");
    expect(request.url).not.toContain("secret");
  });
  it.each([
    [415, { code: "unsupported_video" }, "unsupported_video"],
    [429, { code: "server_full" }, "busy"],
    [503, null, "model"],
    [404, null, "video_interrupted"],
    [500, null, "analysis_failed"],
  ])("turns status %i into a clear problem", async (status, body, code) => {
    const pending = send();
    FakeRequest.last.answer(status, body);
    await expect(pending).rejects.toMatchObject({ code });
  });
  it("can be stopped", async () => {
    const pending = send();
    stop.abort();
    await expect(pending).rejects.toMatchObject({ name: "AbortError" });
  });
});

describe("following", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("keeps the cancel request alive while the page closes", async () => {
    const fetch = vi.fn(async () => new Response("{}", { status: 202 }));
    vi.stubGlobal("fetch", fetch);
    await cancelVideo(session);
    expect(fetch).toHaveBeenCalledWith(
      expect.stringContaining("/sessions/abc/cancel"),
      expect.objectContaining({ method: "POST", keepalive: true }),
    );
  });
  it("tells a lost connection from a lost video", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError()));
    await expect(videoProgress(session)).rejects.toMatchObject({ code: "offline" });
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response(null, { status: 401 })),
    );
    await expect(videoProgress(session)).rejects.toMatchObject({ code: "video_interrupted" });
  });
});

it("knows every reason that the server gives", () => {
  for (const code of [
    "video_too_large",
    "unsupported_video",
    "bad_video",
    "bad_video_dimensions",
    "video_too_long",
    "upload_timeout",
    "analysis_timeout",
    "analysis_failed",
  ]) {
    expect(isProblemCode(code), code).toBe(true);
  }
  expect(isProblemCode("toString")).toBe(false);
});

it("recognises a picture from before the phone was turned", () => {
  const wide = { width: 1280, height: 720 };
  expect(sameShape(wide, { width: 1920, height: 1080 })).toBe(true);
  expect(sameShape(wide, { width: 720, height: 1280 })).toBe(false);
  expect(sameShape({ width: 854, height: 480 }, wide)).toBe(true); // rounding
});
