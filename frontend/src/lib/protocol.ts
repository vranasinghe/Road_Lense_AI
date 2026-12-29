/** Live stream messages. Mirrors docs/API_CONTRACT.md. */

export const VEHICLE_CLASSES = ["car", "truck", "bus", "motorcycle", "bicycle"] as const;
export type VehicleClass = (typeof VEHICLE_CLASSES)[number];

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

/** What to count. Without regions, the whole picture is used. */
export interface Setup {
  lines: CountingLine[];
  regions: Region[];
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
  flow: { value: number | null; per_minute: number | null; window_ms: number };
  /** Over the last 60 s of video. */
  rate: { per_minute: number | null; crossings: number; observed_ms: number };
  earlier_crossings: number;
  minutes: Minute[];
}

export interface CountingState extends Counting, Setup {}

/** Sent with each result. It has only the latest two minutes. */
export interface CountingUpdate extends Counting {
  events: (Omit<CrossingCount, "count"> & { event_id: string; captured_ms: number })[];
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
