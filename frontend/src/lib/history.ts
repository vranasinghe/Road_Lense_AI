/** Saved sessions. The server does all adding up; this only asks, and puts times into words. */
import { newToken, request, TOKEN_KEY } from "./api";
import { ProblemError } from "./problems";
import type { Direction, Level, VehicleClass } from "./protocol";

export type Interval = "1m" | "5m" | "1h";
export type HistorySource = "camera" | "upload" | "sample";

export interface HistorySession {
  id: string;
  name: string;
  source: HistorySource;
  synthetic: boolean;
  status: "running" | "completed" | "interrupted" | "cancelled" | "failed";
  started_at: string;
  ended_at: string | null;
  duration_ms: number;
  model_version: string | null;
  crossings: number | null;
}

export interface HistoryPage {
  sessions: HistorySession[];
  next_cursor: string | null;
  retention_days: number;
}

export interface Summary {
  observed_ms: number;
  counted_ms: number;
  crossings: number | null;
  per_hour: number | null;
  max_visible: number;
  congestion_level: Level | null;
  congestion_known_ms: number;
  alerts: number;
  quality_flags: string[];
  lost_records: number;
}

export interface Place {
  start: string | null;
  position_ms: number | null;
}

export interface VolumePoint extends Place {
  coverage: "missing" | "partial" | "complete";
  observed_ms: number;
  counted_ms: number;
  crossings: number | null;
  forward: number | null;
  reverse: number | null;
}

export interface CongestionPoint extends Place {
  level: Level | null;
  score: number | null;
  known_ms: number;
}

export interface HistoryAlert {
  revision: number;
  number: number;
  peak: Level;
  began_at: string | null;
  ended_at: string | null;
  began_ms: number;
  ended_ms: number | null;
}

export interface SessionReport {
  summary: Summary;
  volume: VolumePoint[];
  congestion: CongestionPoint[];
  alerts: HistoryAlert[];
  classes: Record<VehicleClass, { count: number }> | null;
  directions: Record<Direction, { count: number }> | null;
  lines: {
    revision: number;
    line: number;
    name: string;
    forward_name: string;
    reverse_name: string;
    forward: number;
    reverse: number;
  }[];
}

export type HistoryFault = "unavailable" | "too_long" | "gone";

export class HistoryError extends Error {
  constructor(readonly fault: HistoryFault) {
    super(fault);
  }
}

/** Null when this browser has no saved workspace, so it cannot have any history. */
async function ask(path: string, init: RequestInit = {}): Promise<Response | null> {
  const token = localStorage.getItem(TOKEN_KEY);
  if (!token) return null;
  const response = await request(path, {
    ...init,
    headers: { Authorization: `Bearer ${token}` },
  });
  if (response.ok) return response;
  if (response.status === 401) return null;
  if (response.status === 404) throw new HistoryError("gone");
  const { code } = await response.json().catch(() => ({ code: "" }));
  if (code === "history_unavailable") throw new HistoryError("unavailable");
  if (code === "range_too_long") throw new HistoryError("too_long");
  throw new ProblemError("protocol");
}

export interface Filters {
  from: string; // a date such as 2026-03-01, or empty
  to: string; // the last day included
  source: HistorySource | "";
  timezone: string;
}

export async function fetchSessions(filters: Filters, cursor: string | null): Promise<HistoryPage> {
  const query = new URLSearchParams();
  if (filters.from) query.set("from", dayStart(filters.from, filters.timezone));
  if (filters.to) query.set("to", dayStart(filters.to, filters.timezone, 1));
  if (filters.source) query.set("source", filters.source);
  if (cursor) query.set("cursor", cursor);
  const response = await ask(`/api/v1/history/sessions?${query}`);
  if (response) return response.json();
  // Without a workspace there is nothing to list, but say so only if history works at all.
  const { history } = await (await request("/health/ready")).json();
  if (history !== "available") throw new HistoryError("unavailable");
  return { sessions: [], next_cursor: null, retention_days: 0 };
}

export async function fetchReport(
  id: string,
  interval: Interval,
  timezone: string,
): Promise<SessionReport> {
  const get = async (part: string) => {
    const response = await ask(`/api/v1/history/sessions/${id}/${part}`);
    if (!response) throw new HistoryError("gone");
    return response.json();
  };
  const series = `?${new URLSearchParams({ interval, timezone })}`;
  const [summary, volume, congestion, vehicles, directions] = await Promise.all([
    get("summary"),
    get(`volume${series}`),
    get(`congestion${series}`),
    get("vehicles"),
    get("directions"),
  ]);
  return {
    summary,
    volume: volume.points,
    congestion: congestion.points,
    alerts: congestion.alerts,
    classes: vehicles.classes,
    directions: directions.directions,
    lines: directions.lines,
  };
}

export async function addSample(): Promise<HistorySession> {
  const send = () => ask("/api/v1/history/sample", { method: "POST" });
  let response = await send();
  if (!response) {
    await newToken();
    response = await send();
  }
  if (!response) throw new ProblemError("protocol");
  return response.json();
}

export async function deleteSession(id: string): Promise<void> {
  await ask(`/api/v1/sessions/${id}`, { method: "DELETE" });
}

export async function downloadCsv(id: string, interval: Interval, timezone: string) {
  const query = new URLSearchParams({ interval, timezone });
  const response = await ask(`/api/v1/history/sessions/${id}/export.csv?${query}`);
  if (!response) throw new HistoryError("gone");
  const link = document.createElement("a");
  link.href = URL.createObjectURL(await response.blob());
  link.download = `roadlens-${id.slice(0, 8)}-${interval}.csv`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 10_000);
}

// Times

/** Milliseconds that a zone is ahead of UTC at a moment. */
function offsetAt(moment: number, timezone: string): number {
  const parts = new Intl.DateTimeFormat("en-US", {
    timeZone: timezone,
    hourCycle: "h23",
    year: "numeric",
    month: "numeric",
    day: "numeric",
    hour: "numeric",
    minute: "numeric",
    second: "numeric",
  }).formatToParts(moment);
  const part = (type: string) => Number(parts.find((p) => p.type === type)?.value);
  const wall = Date.UTC(
    part("year"),
    part("month") - 1,
    part("day"),
    part("hour"),
    part("minute"),
    part("second"),
  );
  return wall - Math.floor(moment / 1000) * 1000;
}

/** When a day begins in a zone, in UTC. */
export function dayStart(day: string, timezone: string, daysLater = 0): string {
  const wall = Date.parse(`${day}T00:00:00Z`) + daysLater * 86_400_000;
  const guess = wall - offsetAt(wall, timezone);
  return new Date(wall - offsetAt(guess, timezone)).toISOString();
}

export function formatDate(at: string, timezone: string): string {
  return new Intl.DateTimeFormat("en-GB", {
    timeZone: timezone,
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).format(new Date(at));
}

export function formatTime(at: string, timezone: string): string {
  return new Intl.DateTimeFormat("en-GB", {
    timeZone: timezone,
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).format(new Date(at));
}

/** A clock time, or for a video file the time in the video. */
export function placeText({ start, position_ms }: Place, timezone: string): string {
  if (start) return formatTime(start, timezone);
  const minutes = Math.floor((position_ms ?? 0) / 60_000);
  return `${Math.floor(minutes / 60)}:${String(minutes % 60).padStart(2, "0")}`;
}

/** Short sessions by the minute, long ones by the hour, so that a chart stays readable. */
export function defaultInterval(durationMs: number): Interval {
  const minutes = durationMs / 60_000;
  return minutes <= 60 ? "1m" : minutes <= 12 * 60 ? "5m" : "1h";
}

export const browserZone = () => Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";

export function zones(): string[] {
  const known = Intl.supportedValuesOf?.("timeZone") ?? [];
  return [...new Set([browserZone(), "UTC", ...known])];
}

/** Text for one interval. Nothing observed and no traffic are never said the same way. */
export function volumeText(point: VolumePoint, names: Record<Direction, string>): string {
  if (point.crossings === null) {
    return point.observed_ms > 0 ? "observed, but no line was set" : "nothing was observed";
  }
  const counts = point.crossings
    ? `${names.forward} ${point.forward}, ${names.reverse} ${point.reverse}`
    : "no vehicle crossed";
  return point.coverage === "partial"
    ? `${counts}, from ${Math.round(point.counted_ms / 1000)} s of video`
    : counts;
}
