/** Words and rules for traffic conditions. The server does all measuring. */
import type { AlertSettings, Calibration, CountingLine, Level, Setup } from "./protocol";

export const LEVELS: Level[] = ["free_flow", "light", "moderate", "heavy", "severe"];

export const LEVEL_TEXT: Record<Level, string> = {
  free_flow: "Free flow",
  light: "Light",
  moderate: "Moderate",
  heavy: "Heavy",
  severe: "Severe",
};

export const DEFAULT_ALERTS: AlertSettings = { level: "heavy", confirm_s: 30 };
export const CONFIRM_SECONDS = [10, 30, 60, 120, 300];

/** Problems with the data, and what the visitor can do about each. */
const ISSUE_TEXT: Record<string, string> = {
  detection_failing: "Most frames could not be analysed.",
  insufficient_frames: "Too few frames so far.",
  very_low_fps: "Under 4 frames per second are analysed, too few to judge movement.",
  camera_moving: "The camera is moving. Hold it still or put it on a stand.",
  camera_moved: "The camera now shows another view. Save the region again for this view.",
  camera_drifted:
    "The camera has moved a little since the setup was saved, so lines and regions no longer fit exactly.",
  low_fps: "Under 10 frames per second are analysed, so fast vehicles can be missed.",
  some_detections_failed: "Some frames could not be analysed.",
  unstable_detections:
    "Vehicles keep disappearing between frames. The view may be dark or blocked.",
  camera_unchecked: "There is too little still background to tell whether the camera moves.",
  no_region: "Draw a region around the road. Without one, sky and pavement would count as road.",
  not_calibrated: "No distance has been entered, so there is no speed.",
};

const REASON_TEXT: Record<string, string> = {
  ...ISSUE_TEXT,
  not_enough_observed: "Watching the road. The first estimate needs 15 seconds or more.",
  no_vehicle_seen: "No vehicle has been seen in the region yet, so it may not show a road.",
  motion_unknown: "Vehicles pass too briefly to judge their movement. Make the region larger.",
  not_enough_vehicles: "At least 5 vehicles must cross both lines.",
  frame_rate_too_low:
    "Vehicles pass between the lines too fast for this frame rate. Move the lines further apart.",
  calibration_suspect: "Most results were impossible, so check the distance and the lines.",
};

export const issueText = (code: string) => ISSUE_TEXT[code] ?? "Something limits these figures.";
export const reasonText = (code: string | null) =>
  (code && REASON_TEXT[code]) ?? "Not available right now.";

/** Listed as notes: they only mean that an optional step has not been done. */
export const OPTIONAL_ISSUES = ["no_region", "not_calibrated"];

export const FACTOR_TEXT = {
  occupancy: "Region covered by vehicles",
  stopped_ratio: "Vehicles standing still",
  relative_motion: "Slow movement",
} as const;

export const percent = (share: number) => `${Math.round(share * 100)}%`;
export const motion = (value: number) => `${value.toFixed(1)} times its own size per second`;

const MIN_DISTANCE_M = 5;
const MAX_DISTANCE_M = 500;
const MIN_SEPARATION = 0.05;

/** Distance from the endless line through a and b. Its sign tells the side. */
function side({ a, b }: CountingLine, p: { x: number; y: number }): number {
  const [dx, dy] = [b.x - a.x, b.y - a.y];
  return (dx * (p.y - a.y) - dy * (p.x - a.x)) / Math.hypot(dx, dy);
}

/** What is wrong with a calibration, or null. The server checks the same rules again. */
export function speedProblem({ first, second, distance_m }: Calibration, lines: CountingLine[]) {
  const [a, b] = [lines[first], lines[second]];
  if (!a || !b || first === second) return "Choose two different lines.";
  const apart = (line: CountingLine, other: CountingLine) => {
    const [p, q] = [side(line, other.a), side(line, other.b)];
    return p * q > 0 && Math.min(Math.abs(p), Math.abs(q)) >= MIN_SEPARATION;
  };
  if (!apart(a, b) || !apart(b, a)) {
    return "These lines are too close or would cross. Draw them across the same road, one after the other.";
  }
  if (!(distance_m >= MIN_DISTANCE_M && distance_m <= MAX_DISTANCE_M)) {
    return `Enter a distance from ${MIN_DISTANCE_M} to ${MAX_DISTANCE_M} metres.`;
  }
  return null;
}

/** A measured distance belongs to two places. It is dropped when either line moves or goes. */
export function changeLines(setup: Setup, lines: CountingLine[]): Setup {
  const { speed } = setup;
  if (!speed) return { ...setup, lines };
  const find = (old: number) => {
    const { a, b } = setup.lines[old];
    return lines.findIndex(
      (line) => line.a.x === a.x && line.a.y === a.y && line.b.x === b.x && line.b.y === b.y,
    );
  };
  const [first, second] = [find(speed.first), find(speed.second)];
  const kept = first >= 0 && second >= 0;
  return { ...setup, lines, speed: kept ? { ...speed, first, second } : null };
}
