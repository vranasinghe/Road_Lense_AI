import { describe, expect, it } from "vitest";
import {
  arrows,
  axisTop,
  byClass,
  byDirection,
  clampPoint,
  directionNames,
  formatDuration,
  lineProblem,
  mergeCounting,
  newLine,
  outsideProblem,
  regionProblem,
  swapDirections,
} from "@/lib/counting";
import type {
  Conditions,
  CountingLine,
  CountingState,
  CountingUpdate,
  Minute,
} from "@/lib/protocol";

const line: CountingLine = newLine({ x: 0.2, y: 0.5 }, { x: 0.8, y: 0.5 }, []);
const minute = (n: number, forward: number): Minute => ({
  minute: n,
  observed_ms: 60_000,
  forward,
  reverse: 0,
});
const conditions = (captured_ms: number) => ({ captured_ms }) as Conditions;
const state = (patch: Partial<CountingState> = {}): CountingState => ({
  revision: 1,
  total: 3,
  totals: [
    { line: 0, direction: "forward", vehicle_class: "car", count: 2 },
    { line: 0, direction: "reverse", vehicle_class: "bus", count: 1 },
  ],
  uncertain_types: 0,
  observed_ms: 0,
  flow: { value: null, per_minute: null, by_direction: null, window_ms: 0 },
  rate: { per_minute: null, crossings: 0, observed_ms: 0 },
  earlier_crossings: 0,
  minutes: [minute(0, 1), minute(1, 2), minute(2, 0)],
  lines: [line],
  regions: [],
  speed: null,
  traffic: conditions(0),
  ...patch,
});

describe("traffic conditions", () => {
  it("keeps the last ones when an update has none", () => {
    const update = (traffic: Conditions | null): CountingUpdate => ({
      ...state(),
      events: [],
      traffic,
    });
    const merged = mergeCounting(state(), update(conditions(500)));
    expect(merged.traffic.captured_ms).toBe(500);
    expect(mergeCounting(merged, update(null)).traffic.captured_ms).toBe(500);
  });
});

describe("totals", () => {
  it("replaces the latest minutes and keeps the older ones", () => {
    const update: CountingUpdate = {
      ...state({ total: 9, minutes: [minute(2, 5), minute(3, 1)] }),
      events: [],
    };
    const merged = mergeCounting(state(), update);
    expect(merged.minutes.map((m) => [m.minute, m.forward])).toEqual([
      [0, 1],
      [1, 2],
      [2, 5],
      [3, 1],
    ]);
    expect([merged.total, merged.lines]).toEqual([9, [line]]);
    expect(mergeCounting(merged, update)).toEqual(merged); // the same update again
  });

  it("ignores an update from before a reset", () => {
    const now = state({ revision: 2, total: 0 });
    expect(mergeCounting(now, { ...state(), events: [] })).toBe(now);
  });

  it("gives the same total by direction and by type", () => {
    expect(byDirection(state())).toEqual({ forward: 2, reverse: 1 });
    expect(byClass(state()).reduce((sum, row) => sum + row.count, 0)).toBe(3);
  });
});

describe("lines", () => {
  it("checks a line before it is sent", () => {
    expect(lineProblem(line)).toBeNull();
    expect(lineProblem({ ...line, b: { x: 0.24, y: 0.5 } })).toMatch(/too short/);
    expect(lineProblem({ ...line, b: { x: 1.2, y: 0.5 } })).toMatch(/on the video/);
    expect(lineProblem({ ...line, b: { x: NaN, y: 0.5 } })).toMatch(/on the video/);
    expect(lineProblem({ ...line, forward_name: " " })).toMatch(/both directions/);
    expect(lineProblem({ ...line, reverse_name: "Direction A " })).toMatch(/different/);
  });

  it("keeps points on the video", () => {
    expect(clampPoint({ x: -3, y: 1.5 })).toEqual({ x: 0, y: 1 });
  });

  it("picks an unused name", () => {
    expect(newLine(line.a, line.b, [{ ...line, name: "Line 2" }]).name).toBe("Line 1");
    expect(newLine(line.a, line.b, [line]).name).toBe("Line 2");
  });

  it("points A to the right of the line as drawn, like the server", () => {
    // Drawn left to right, so the right-hand side is down.
    const { middle, forward, reverse } = arrows(line, 16 / 9, 0.1);
    expect([forward.x, forward.y]).toEqual([middle.x, expect.closeTo(0.6)]);
    expect(reverse.y).toBeCloseTo(0.4);
    expect(arrows(swapDirections(line), 16 / 9, 0.1).forward.y).toBeCloseTo(0.4);
  });

  it("draws arrows at a right angle on a wide picture", () => {
    const ratio = 16 / 9;
    const slanted = { ...line, a: { x: 0.2, y: 0.2 }, b: { x: 0.7, y: 0.8 } };
    const { middle, forward } = arrows(slanted, ratio);
    const dot =
      (forward.x - middle.x) * ratio * (slanted.b.x - slanted.a.x) * ratio +
      (forward.y - middle.y) * (slanted.b.y - slanted.a.y);
    expect(dot).toBeCloseTo(0);
  });

  it("uses general direction names for several lines", () => {
    const named = { ...line, forward_name: "North", reverse_name: "South" };
    expect(directionNames([named])).toEqual({ forward: "North", reverse: "South" });
    expect(directionNames([named, line]).forward).toBe("Direction A");
  });
});

describe("regions", () => {
  const points = (...pairs: [number, number][]) => pairs.map(([x, y]) => ({ x, y }));
  const box = points([0.1, 0.3], [0.9, 0.3], [0.9, 0.9], [0.1, 0.9]);
  const region = { name: "Region 1", points: box };

  it("checks a region before it is sent", () => {
    expect(regionProblem(box)).toBeNull();
    expect(regionProblem([...box].reverse())).toBeNull();
    expect(
      regionProblem(points([0.1, 0.1], [0.9, 0.1], [0.5, 0.5], [0.9, 0.9], [0.1, 0.9])),
    ).toBeNull();
    expect(regionProblem(box.slice(0, 2))).toMatch(/at least 3/);
    expect(regionProblem([box[0], box[2], box[1], box[3]])).toMatch(/cross/);
    expect(regionProblem([...box, box[3]])).toMatch(/touch/); // the same point twice
    expect(regionProblem(points([0.1, 0.1], [0.5, 0.5], [0.9, 0.9]))).toMatch(/touch/); // flat
    expect(regionProblem(points([0.1, 0.1], [0.12, 0.1], [0.12, 0.12]))).toMatch(/too small/);
  });

  it("refuses a line outside every region", () => {
    const outside = { ...line, a: { x: 0.2, y: 0.1 }, b: { x: 0.8, y: 0.1 } };
    expect(outsideProblem({ lines: [outside], regions: [] })).toBeNull();
    expect(outsideProblem({ lines: [line], regions: [region] })).toBeNull(); // entirely inside
    expect(outsideProblem({ lines: [line, outside], regions: [region] })).toMatch(/outside/);
    const through = { ...line, a: { x: 0, y: 0.5 }, b: { x: 1, y: 0.5 } };
    expect(lineProblem(through, [region])).toBeNull();
    expect(lineProblem(outside, [region])).toMatch(/count nothing/);
  });

  it("keeps the regions when totals are updated", () => {
    const rate = { per_minute: 4, crossings: 4, observed_ms: 60_000 };
    const merged = mergeCounting(state({ regions: [region] }), { ...state({ rate }), events: [] });
    expect([merged.regions, merged.rate]).toEqual([[region], rate]);
  });
});

it("formats time and axis tops", () => {
  expect([0, 65_900, 3_725_000].map(formatDuration)).toEqual(["0:00", "1:05", "1:02:05"]);
  expect([0, 2, 3, 7, 11, 61, 101].map(axisTop)).toEqual([2, 2, 4, 10, 20, 100, 200]);
});
