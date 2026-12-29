import type {
  CountingLine,
  CountingState,
  CountingUpdate,
  Direction,
  Point,
  Region,
  Setup,
} from "./protocol";
import { shownTypes, type VehicleClass } from "./protocol";

export const MAX_LINES = 4;
export const MAX_REGIONS = 4;
export const MAX_REGION_POINTS = 12;
const MIN_REGION_AREA = 0.002;
export const MIN_LINE_LENGTH = 0.05; // the server refuses shorter lines
const MAX_MINUTES = 24 * 60;

/** Add a frame's update to the full totals. Totals are absolute, so repeating one is harmless. */
export function mergeCounting(state: CountingState, update: CountingUpdate): CountingState {
  if (update.revision !== state.revision) return state; // from before a change or reset
  const changed = update.minutes;
  const first = changed[0]?.minute ?? Infinity;
  const kept = state.minutes.filter((minute) => minute.minute < first);
  return {
    revision: update.revision,
    total: update.total,
    totals: update.totals,
    uncertain_types: update.uncertain_types,
    observed_ms: update.observed_ms,
    flow: update.flow,
    rate: update.rate,
    earlier_crossings: update.earlier_crossings,
    lines: state.lines,
    regions: state.regions,
    speed: state.speed,
    traffic: update.traffic ?? state.traffic,
    minutes: [...kept, ...changed].slice(-MAX_MINUTES),
  };
}

export function byDirection(state: CountingState): Record<Direction, number> {
  const sum = { forward: 0, reverse: 0 };
  for (const row of state.totals) sum[row.direction] += row.count;
  return sum;
}

export function byClass(state: CountingState, known?: readonly VehicleClass[]) {
  const count = (kind: VehicleClass) =>
    state.totals
      .filter((row) => row.vehicle_class === kind)
      .reduce((sum, row) => sum + row.count, 0);
  return shownTypes(known, count).map((kind) => ({ kind, count: count(kind) }));
}

/** Names from the line itself, or general ones when several lines are added together. */
export function directionNames(lines: CountingLine[]): Record<Direction, string> {
  if (lines.length === 1) return { forward: lines[0].forward_name, reverse: lines[0].reverse_name };
  return { forward: "Direction A", reverse: "Direction B" };
}

export function clampPoint({ x, y }: Point): Point {
  const clamp = (value: number) => +Math.min(1, Math.max(0, value)).toFixed(4);
  return { x: clamp(x), y: clamp(y) };
}

/** What is wrong with a line, or null. The server checks the same rules again. */
export function lineProblem(line: CountingLine, regions: Region[] = []): string | null {
  const values = [line.a.x, line.a.y, line.b.x, line.b.y];
  if (!values.every((value) => value >= 0 && value <= 1)) return "The line must be on the video.";
  if (Math.hypot(line.b.x - line.a.x, line.b.y - line.a.y) < MIN_LINE_LENGTH) {
    return "The line is too short. Move the ends further apart.";
  }
  const names = [line.forward_name.trim(), line.reverse_name.trim()];
  if (names.includes("")) return "Give both directions a name.";
  if (names[0] === names[1]) return "Give the two directions different names.";
  return outsideProblem({ lines: [line], regions });
}

/** A line outside every region would never count anything, so the server refuses it. */
export function outsideProblem({ lines, regions }: Pick<Setup, "lines" | "regions">) {
  const outside = lines.find((line) => !regions.some((region) => touches(region.points, line)));
  if (!regions.length || !outside) return null;
  return `${outside.name} is outside the region, so it would count nothing.`;
}

type Segment = [Point, Point];
const turn = (a: Point, b: Point, c: Point) =>
  (b.x - a.x) * (c.y - a.y) - (b.y - a.y) * (c.x - a.x);
const between = (value: number, a: number, b: number) =>
  value >= Math.min(a, b) - 1e-9 && value <= Math.max(a, b) + 1e-9;
const onSegment = (p: Point, [a, b]: Segment) =>
  Math.abs(turn(a, b, p)) <= 1e-9 && between(p.x, a.x, b.x) && between(p.y, a.y, b.y);

function meet([a, b]: Segment, [c, d]: Segment): boolean {
  if (turn(a, b, c) * turn(a, b, d) < 0 && turn(c, d, a) * turn(c, d, b) < 0) return true;
  return (
    onSegment(c, [a, b]) || onSegment(d, [a, b]) || onSegment(a, [c, d]) || onSegment(b, [c, d])
  );
}

const edges = (points: Point[]) =>
  points.map((point, i): Segment => [point, points[(i + 1) % points.length]]);

function touches(points: Point[], { a, b }: CountingLine): boolean {
  const sides = edges(points);
  if (sides.some((side) => meet(side, [a, b]))) return true;
  // Otherwise the line is entirely inside or entirely outside.
  const crossed = sides.filter(
    ([p, q]) => p.y > a.y !== q.y > a.y && a.x < p.x + ((a.y - p.y) * (q.x - p.x)) / (q.y - p.y),
  );
  return crossed.length % 2 === 1;
}

/** What is wrong with a region, or null. The server checks the same rules again. */
export function regionProblem(points: Point[]): string | null {
  if (points.length < 3) return "A region needs at least 3 points.";
  const sides = edges(points);
  const tangled = sides.some(([a, b], i) =>
    sides.some((other, j) => {
      if (j <= i) return false;
      if (j === i + 1) return onSegment(other[1], [a, b]) || onSegment(a, other);
      if (i === 0 && j === sides.length - 1)
        return onSegment(other[0], [a, b]) || onSegment(b, other);
      return meet([a, b], other);
    }),
  );
  if (tangled) return "The edges cross or touch each other. Move a point.";
  const area = Math.abs(sides.reduce((sum, [a, b]) => sum + a.x * b.y - b.x * a.y, 0)) / 2;
  return area < MIN_REGION_AREA ? "The region is too small." : null;
}

/** The first unused name, so removing one never leaves two with the same name. */
export function unusedName(prefix: string, existing: { name: string }[]): string {
  let number = 1;
  while (existing.some(({ name }) => name === `${prefix} ${number}`)) number += 1;
  return `${prefix} ${number}`;
}

export function newLine(a: Point, b: Point, existing: CountingLine[]): CountingLine {
  return {
    name: unusedName("Line", existing),
    a: clampPoint(a),
    b: clampPoint(b),
    forward_name: "Direction A",
    reverse_name: "Direction B",
  };
}

/** Swap which way is A. The names stay with A and B. */
export function swapDirections(line: CountingLine): CountingLine {
  return { ...line, a: line.b, b: line.a };
}

/**
 * Middle of the line and the tips of both direction arrows. Distances are in picture heights, so
 * arrows are at a right angle on screen whatever the picture's shape.
 */
export function arrows({ a, b }: CountingLine, ratio: number, length = 0.13) {
  const middle = { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 };
  const dx = (b.x - a.x) * ratio;
  const dy = b.y - a.y;
  const size = Math.hypot(dx, dy) || 1;
  const tip = (sign: number) => ({
    x: middle.x + (sign * (-dy / size) * length) / ratio,
    y: middle.y + sign * (dx / size) * length,
  });
  return { middle, forward: tip(1), reverse: tip(-1) };
}

export function formatDuration(ms: number): string {
  const seconds = Math.floor(ms / 1000);
  const pad = (value: number) => String(value).padStart(2, "0");
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor(seconds / 60) % 60;
  const tail = `${pad(seconds % 60)}`;
  return hours ? `${hours}:${pad(minutes)}:${tail}` : `${minutes}:${tail}`;
}

/** Top of a count axis whose half is also a whole number. */
export function axisTop(largest: number): number {
  for (let scale = 1; ; scale *= 10) {
    for (const step of [2, 4, 6, 10]) if (largest <= step * scale) return step * scale;
  }
}
