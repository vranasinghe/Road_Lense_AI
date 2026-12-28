import type { CountingLine, CountingState, CountingUpdate, Direction, Point } from "./protocol";
import { VEHICLE_CLASSES } from "./protocol";

export const MAX_LINES = 4;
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
    earlier_crossings: update.earlier_crossings,
    lines: state.lines,
    minutes: [...kept, ...changed].slice(-MAX_MINUTES),
  };
}

export function byDirection(state: CountingState): Record<Direction, number> {
  const sum = { forward: 0, reverse: 0 };
  for (const row of state.totals) sum[row.direction] += row.count;
  return sum;
}

export function byClass(state: CountingState) {
  return VEHICLE_CLASSES.map((kind) => ({
    kind,
    count: state.totals
      .filter((row) => row.vehicle_class === kind)
      .reduce((sum, row) => sum + row.count, 0),
  }));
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
export function lineProblem(line: CountingLine): string | null {
  const values = [line.a.x, line.a.y, line.b.x, line.b.y];
  if (!values.every((value) => value >= 0 && value <= 1)) return "The line must be on the video.";
  if (Math.hypot(line.b.x - line.a.x, line.b.y - line.a.y) < MIN_LINE_LENGTH) {
    return "The line is too short. Move the ends further apart.";
  }
  const names = [line.forward_name.trim(), line.reverse_name.trim()];
  if (names.includes("")) return "Give both directions a name.";
  if (names[0] === names[1]) return "Give the two directions different names.";
  return null;
}

/** The first unused "Line n" name, so removing a line never leaves two with the same name. */
export function newLine(a: Point, b: Point, existing: CountingLine[]): CountingLine {
  let number = 1;
  while (existing.some((line) => line.name === `Line ${number}`)) number += 1;
  return {
    name: `Line ${number}`,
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
