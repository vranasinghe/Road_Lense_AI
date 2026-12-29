/** Live stream messages. Mirrors docs/API_CONTRACT.md. */

export const VEHICLE_CLASSES = [
  "car",
  "van",
  "truck",
  "bus",
  "three_wheeler",
  "motorcycle",
  "bicycle",
] as const;
export type VehicleClass = (typeof VEHICLE_CLASSES)[number];
/** For labels on boxes and in tables. */
export const typeName = (kind: VehicleClass) => kind.replace("_", "-");

const COMMON = ["car", "truck", "bus", "motorcycle", "bicycle"] as const;
/**
 * The types worth a row. One that the model cannot recognise is left out, because "0 vans" would
 * read as a measurement. Without knowing the model, only types that every model has are certain.
 */
export function shownTypes(
  known: readonly VehicleClass[] = COMMON,
  counted: (kind: VehicleClass) => number = () => 0,
): VehicleClass[] {
  return VEHICLE_CLASSES.filter((kind) => known.includes(kind) || counted(kind) > 0);
}

/** Left, top, right, bottom, from 0 to 1. */
export type Box = [number, number, number, number];

export interface Vehicle {
  id: number;
  class: VehicleClass;
  confidence: number;
  box: Box;
  /** Whether its ground point is in a region. Always true without regions. */
  in_region: boolean;
}

export interface Point {
  x: number;
  y: number;
}

/** "Forward" means from the left of a->b to its right, as seen on screen. */
export interface CountingLine {
  name: string;
  a: Point;
  b: Point;
  forward_name: string;
  reverse_name: string;
}

/** A polygon whose edges do not cross. */
export interface Region {
  name: string;
  points: Point[];
}

/** Two of the lines, by position, and the distance between them measured on the road. */
export interface Calibration {
  first: number;
  second: number;
  distance_m: number;
}

/** What to count. Without regions, the whole picture is used. */
export interface Setup {
  lines: CountingLine[];
  regions: Region[];
  /** Without it there is never a speed. */
  speed: Calibration | null;
}

export type Level = "free_flow" | "light" | "moderate" | "heavy" | "severe";

export interface AlertSettings {
  /** The lowest level that raises an alert, or null for none. */
  level: Exclude<Level, "free_flow"> | null;
  confirm_s: number;
}

export interface CongestionFactor {
  name: "occupancy" | "stopped_ratio" | "relative_motion";
  value: number | null;
  scaled: number;
  weight: number;
  points: number;
}

export interface TrafficAlert {
  alert_id: string;
  raised_ms: number;
  began_ms: number;
  peak: Level;
  ended_ms: number | null;
  end_reason: string | null;
}

/** Traffic conditions. Everything but the speed is measured in the picture, not on the road. */
export interface Conditions {
  captured_ms: number | null;
  now: {
    vehicles: number;
    measured: number;
    stopped: number;
    occupancy: number;
    relative_motion: number | null;
  } | null;
  dwell: {
    current_median_ms: number | null;
    current_longest_ms: number | null;
    completed_median_ms: number | null;
    completed: number;
  };
  queue: { vehicles: number; extent: number };
  congestion: {
    level: Level | "insufficient_data";
    reason: string | null;
    score: number | null;
    support: number | null;
    factors: CongestionFactor[];
    observed_ms: number;
    since_ms: number | null;
  };
  speed: {
    average_kmh: number | null;
    reason: string | null;
    vehicles: number;
    rejected_timing: number;
    rejected_implausible: number;
    calibration: Calibration | null;
  };
  quality: { issues: string[]; fps: number | null; camera_shift: number | null };
  alerts: { settings: AlertSettings; items: TrafficAlert[] };
}

export type Direction = "forward" | "reverse";

export interface CrossingCount {
  line: number;
  direction: Direction;
  vehicle_class: VehicleClass;
  count: number;
}

export interface Minute {
  minute: number;
  observed_ms: number;
  forward: number;
  reverse: number;
}

/** Totals since the setup was last changed or the counts were last reset. */
export interface Counting {
  revision: number;
  total: number;
  totals: CrossingCount[];
  uncertain_types: number;
  observed_ms: number;
  flow: {
    value: number | null;
    per_minute: number | null;
    by_direction: Record<Direction, number> | null;
    window_ms: number;
  };
  /** Over the last 60 s of video. */
  rate: { per_minute: number | null; crossings: number; observed_ms: number };
  earlier_crossings: number;
  minutes: Minute[];
}

export interface CountingState extends Counting, Setup {
  traffic: Conditions;
}

/** Sent with each result. It has only the latest two minutes. */
export interface CountingUpdate extends Counting {
  events: (Omit<CrossingCount, "count"> & { event_id: string; captured_ms: number })[];
  /** Twice a second. Null means that nothing changed. */
  traffic: Conditions | null;
}

export interface ReadyMessage {
  type: "ready";
  session_id: string;
  resumed: boolean;
  image_size: number;
  max_fps: number;
  heartbeat_ms: number;
  next_frame_id: number;
  min_captured_ms: number;
  max_width: number;
  max_bytes: number;
  counting: CountingState;
}

export interface ResultMessage {
  type: "result";
  session_id: string;
  frame_id: number;
  captured_ms: number;
  inference_ms: number;
  processing_ms: number;
  /** Size of the picture that these results describe. */
  width: number;
  height: number;
  vehicles: Vehicle[];
  duration_ms: number;
  counting: CountingUpdate;
}

export type ServerMessage =
  | ReadyMessage
  | ResultMessage
  | { type: "frame_error"; session_id: string; frame_id: number; code: string }
  | { type: "pong"; session_id: string; sent_ms: number }
  | { type: "counting"; session_id: string; counting: CountingState }
  | { type: "config_error"; session_id: string; code: string; detail: string }
  | {
      type: "ended";
      session_id: string;
      status: string;
      duration_ms: number;
      counting: CountingState;
    };

const HEADER_BYTES = 12;

/** uint32 frame ID and float64 capture time, big-endian, then the JPEG. */
export function encodeFrame(frameId: number, capturedMs: number, jpeg: ArrayBuffer): ArrayBuffer {
  const message = new Uint8Array(HEADER_BYTES + jpeg.byteLength);
  const view = new DataView(message.buffer);
  view.setUint32(0, frameId);
  view.setFloat64(4, capturedMs);
  message.set(new Uint8Array(jpeg), HEADER_BYTES);
  return message.buffer;
}

export function parseMessage(data: unknown): ServerMessage | null {
  if (typeof data !== "string") return null;
  try {
    const message = JSON.parse(data);
    return typeof message?.type === "string" ? message : null;
  } catch {
    return null;
  }
}

export const MIN_CONFIDENCE = 0.1;
export const MAX_CONFIDENCE = 0.9;

export function clampConfidence(value: number): number {
  if (!Number.isFinite(value)) return 0.25;
  return Math.min(MAX_CONFIDENCE, Math.max(MIN_CONFIDENCE, value));
}
