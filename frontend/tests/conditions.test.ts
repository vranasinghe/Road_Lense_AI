import { describe, expect, it } from "vitest";
import {
  changeLines,
  FACTOR_TEXT,
  issueText,
  LEVEL_TEXT,
  LEVELS,
  reasonText,
  speedProblem,
} from "@/lib/conditions";
import type { CountingLine, Setup } from "@/lib/protocol";

const level = (name: string, y: number): CountingLine => ({
  name,
  a: { x: 0.1, y },
  b: { x: 0.9, y },
  forward_name: "A",
  reverse_name: "B",
});
const [top, middle, bottom] = [level("Top", 0.3), level("Middle", 0.5), level("Bottom", 0.8)];
const speed = { first: 0, second: 1, distance_m: 20 };

describe("speed calibration", () => {
  it("accepts two lines one after the other", () => {
    expect(speedProblem(speed, [top, bottom])).toBeNull();
    expect(speedProblem({ ...speed, first: 1, second: 0 }, [top, bottom])).toBeNull();
  });

  it.each([
    ["the same line", { ...speed, second: 0 }, [top, bottom]],
    ["a missing line", speed, [top]],
    ["lines too close", speed, [top, level("Near", 0.33)]],
    ["crossing lines", speed, [top, { ...top, a: { x: 0.1, y: 0.1 }, b: { x: 0.9, y: 0.6 } }]],
    ["no distance", { ...speed, distance_m: NaN }, [top, bottom]],
    ["a short distance", { ...speed, distance_m: 4.9 }, [top, bottom]],
    ["a long distance", { ...speed, distance_m: 501 }, [top, bottom]],
  ])("refuses %s", (_, calibration, lines) => {
    expect(speedProblem(calibration, lines)).toMatch(/\.$/);
  });
});

describe("changing lines", () => {
  const setup: Setup = {
    lines: [top, middle, bottom],
    regions: [],
    speed: { ...speed, second: 2 },
  };

  it("keeps the distance when only names change or another line goes", () => {
    const renamed = [{ ...top, forward_name: "Town" }, middle, bottom];
    expect(changeLines(setup, renamed).speed).toEqual(setup.speed);
    expect(changeLines(setup, [top, bottom]).speed).toEqual({ ...speed, second: 1 });
  });

  it("drops the distance when a measured line moves or goes", () => {
    expect(changeLines(setup, [top, middle]).speed).toBeNull();
    expect(changeLines(setup, [top, middle, level("Bottom", 0.81)]).speed).toBeNull();
  });

  it("changes nothing else", () => {
    const next = changeLines({ ...setup, speed: null }, [middle]);
    expect(next).toEqual({ lines: [middle], regions: [], speed: null });
  });
});

describe("words", () => {
  it("has a text for every code that the server can send", () => {
    // Mirrors Issue, Reason and SpeedReason in backend/app/analytics.
    const issues = [
      "detection_failing",
      "insufficient_frames",
      "very_low_fps",
      "camera_moving",
      "camera_moved",
      "camera_drifted",
      "low_fps",
      "some_detections_failed",
      "unstable_detections",
      "camera_unchecked",
      "not_calibrated",
      "no_region",
    ];
    const reasons = [
      "not_enough_observed",
      "no_vehicle_seen",
      "motion_unknown",
      "not_enough_vehicles",
      "frame_rate_too_low",
      "calibration_suspect",
    ];
    for (const code of issues) expect(issueText(code)).not.toBe(issueText("?"));
    for (const code of [...issues, ...reasons]) expect(reasonText(code)).not.toBe(reasonText("?"));
    expect(reasonText(null)).toBe("Not available right now.");
    expect(LEVELS.map((name) => LEVEL_TEXT[name])).toHaveLength(5);
    expect(Object.keys(FACTOR_TEXT)).toHaveLength(3);
  });
});
