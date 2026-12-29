import { ProblemError } from "./problems";
import type { AlertSettings, Setup, VehicleClass } from "./protocol";

/** Empty when the website and the server share one address, as in the containers. */
export const API_URL = (process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000").replace(
  /\/$/,
  "",
);
export const TOKEN_KEY = "roadlens.workspace";

export interface ModelInfo {
  name: string;
  device: string;
  classes: VehicleClass[];
  version: string;
  /** Null until this exact model file was measured. */
  evaluation: { dataset: string; pictures: number } | null;
}

export async function request(path: string, init: RequestInit = {}): Promise<Response> {
  try {
    return await fetch(`${API_URL}${path}`, init);
  } catch {
    throw new ProblemError("offline");
  }
}

function check(response: Response): Response {
  if (response.ok) return response;
  if (response.status === 429) throw new ProblemError("busy");
  if (response.status === 503) throw new ProblemError("model");
  throw new ProblemError("protocol");
}

/** What the server runs and allows. */
export interface About {
  version: string;
  commit: string | null;
  source_url: string | null;
  host_notice: string | null;
  max_live_sessions: number;
  live_time_limit_s: number | null;
}

export async function fetchAbout(): Promise<About> {
  return check(await request("/api/v1/about")).json();
}

/** Whether sessions are being saved. Answers even while the model is missing. */
export async function fetchReady(): Promise<{ history: "available" | "unavailable" | "off" }> {
  return (await request("/health/ready")).json();
}

export async function fetchModel(): Promise<ModelInfo> {
  return check(await request("/api/v1/model")).json();
}

export async function newToken(): Promise<string> {
  const { token } = await check(await request("/api/v1/workspaces", { method: "POST" })).json();
  localStorage.setItem(TOKEN_KEY, token);
  return token;
}

/** Create a session, replacing the stored workspace if the server no longer knows it. */
export async function createSession(
  options: { source: "camera" | "upload"; image_size: number; max_fps: number },
  setup: Setup,
  alerts: AlertSettings,
): Promise<{ id: string; token: string }> {
  const create = (token: string) =>
    request("/api/v1/sessions", {
      method: "POST",
      headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
      body: JSON.stringify({ ...options, ...setup, alerts }),
    });
  let token = localStorage.getItem(TOKEN_KEY) ?? (await newToken());
  let response = await create(token);
  if (response.status === 401) {
    token = await newToken();
    response = await create(token);
  }
  const { id } = await check(response).json();
  return { id, token };
}

/** Also works while the page is closing, when a goodbye on the stream can get lost. */
export function endSession({ id, token }: { id: string; token: string }): void {
  void fetch(`${API_URL}/api/v1/sessions/${id}/end`, {
    method: "POST",
    headers: { Authorization: `Bearer ${token}` },
    keepalive: true,
  }).catch(() => {}); // the server then ends it after the reconnect period
}

export function streamUrl(sessionId: string): string {
  const base = API_URL || window.location.origin;
  return `${base.replace(/^http/, "ws")}/api/v1/ws/live/${sessionId}`;
}
