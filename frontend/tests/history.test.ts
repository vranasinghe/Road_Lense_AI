import { describe, expect, it } from "vitest";
import {
  dayStart,
  defaultInterval,
  formatDate,
  formatTime,
  placeText,
  volumeText,
  type VolumePoint,
} from "@/lib/history";

const names = { forward: "North", reverse: "South" };
const point = (change: Partial<VolumePoint>): VolumePoint => ({
  start: "2026-03-01T10:00:00Z",
  position_ms: null,
  coverage: "complete",
  observed_ms: 60_000,
  counted_ms: 60_000,
  crossings: 3,
  forward: 2,
  reverse: 1,
  ...change,
});

describe("time zones", () => {
  it("starts a day at local midnight", () => {
    expect(dayStart("2026-03-01", "UTC")).toBe("2026-03-01T00:00:00.000Z");
    expect(dayStart("2026-03-01", "Asia/Colombo")).toBe("2026-02-28T18:30:00.000Z");
    expect(dayStart("2026-03-01", "America/New_York")).toBe("2026-03-01T05:00:00.000Z");
  });

  it("follows summer time, so such a day is 23 or 25 hours long", () => {
    const hours = (day: string) =>
      (Date.parse(dayStart(day, "Europe/Berlin", 1)) - Date.parse(dayStart(day, "Europe/Berlin"))) /
      3_600_000;
    expect([hours("2026-03-28"), hours("2026-03-29"), hours("2026-10-25")]).toEqual([24, 23, 25]);
  });

  it("shows a stored time in the chosen zone", () => {
    expect(formatTime("2026-03-01T20:00:00Z", "Asia/Colombo")).toBe("01:30");
    expect(formatDate("2026-03-01T20:00:00Z", "Asia/Colombo")).toBe("2 Mar 2026, 01:30");
  });

  it("shows a position when there is no clock time", () => {
    expect(placeText({ start: null, position_ms: 3_900_000 }, "UTC")).toBe("1:05");
  });
});

describe("words for one interval", () => {
  it("never says the same for no traffic and no observation", () => {
    expect(volumeText(point({ crossings: 0 }), names)).toBe("no vehicle crossed");
    const missing = { crossings: null, coverage: "missing", counted_ms: 0 } as const;
    expect(volumeText(point({ ...missing, observed_ms: 0 }), names)).toBe("nothing was observed");
    expect(volumeText(point(missing), names)).toBe("observed, but no line was set");
  });

  it("says when an interval was only partly observed", () => {
    const text = volumeText(point({ coverage: "partial", counted_ms: 20_400 }), names);
    expect(text).toBe("North 2, South 1, from 20 s of video");
  });
});

it("chooses an interval that keeps a chart readable", () => {
  const minutes = [5, 60, 61, 720, 721];
  expect(minutes.map((n) => defaultInterval(n * 60_000))).toEqual(["1m", "1m", "5m", "5m", "1h"]);
});
