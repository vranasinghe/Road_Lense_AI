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
}

export interface ReadyMessage {
  type: "ready";
  session_id: string;
  resumed: boolean;
  next_sequence: number;
  min_captured_ms: number;
  max_width: number;
  max_bytes: number;
}

export interface ResultMessage {
  type: "result";
  session_id: string;
  sequence: number;
  captured_ms: number;
  inference_ms: number;
  processing_ms: number;
  vehicles: Vehicle[];
}

export type ServerMessage =
  | ReadyMessage
  | ResultMessage
  | { type: "frame_error"; session_id: string; sequence: number; code: string }
  | { type: "ended"; session_id: string; status: string };

const HEADER_BYTES = 12;

/** uint32 sequence and float64 capture time, big-endian, then the JPEG. */
export function encodeFrame(sequence: number, capturedMs: number, jpeg: ArrayBuffer): ArrayBuffer {
  const message = new Uint8Array(HEADER_BYTES + jpeg.byteLength);
  const view = new DataView(message.buffer);
  view.setUint32(0, sequence);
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
