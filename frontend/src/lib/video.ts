import { API_URL } from "./api";
import { isProblemCode, ProblemError } from "./problems";
import type { CountingState, Vehicle } from "./protocol";

export const MAX_VIDEO_BYTES = 100 * 1024 * 1024;
export const MAX_VIDEO_SECONDS = 300;
export const ACCEPT = "video/mp4,video/quicktime,video/webm,.mp4,.mov,.webm";

const TYPES: Record<string, string> = {
  mp4: "video/mp4",
  mov: "video/quicktime",
  webm: "video/webm",
};
const UPLOAD_TIMEOUT_MS = 600_000;

/** Progress of one uploaded video. Mirrors docs/API_CONTRACT.md. */
export interface VideoState {
  session_id: string;
  status: "queued" | "running" | "completed" | "cancelled" | "failed" | "interrupted";
  stage: "uploading" | "waiting" | "running" | "finished";
  videos_ahead: number | null;
  duration_ms: number | null;
  position_ms: number;
  source_fps: number | null;
  analysed_frames: number;
  skipped_frames: number;
  ended_early: boolean;
  reason: string | null;
  counting: CountingState;
  latest: { video_ms: number; vehicles: Vehicle[] } | null;
}

/** The type to declare, or an error to show. The server checks the content itself. */
export function checkFile(file: { name: string; type: string; size: number }): string {
  const extension = file.name.split(".").at(-1)?.toLowerCase() ?? "";
  const type = Object.values(TYPES).includes(file.type) ? file.type : TYPES[extension];
  if (!type) throw new ProblemError("unsupported_video");
  if (file.size > MAX_VIDEO_BYTES) throw new ProblemError("video_too_large");
  if (file.size === 0) throw new ProblemError("bad_video");
  return type;
}

function failure(status: number, code: unknown): ProblemError {
  if (isProblemCode(code)) return new ProblemError(code);
  if (status === 429) return new ProblemError("busy");
  if (status === 503) return new ProblemError("model");
  // The server restarted, or the session was ended from elsewhere.
  if ([401, 404, 409].includes(status)) return new ProblemError("video_interrupted");
  return new ProblemError("analysis_failed");
}

const address = (id: string, action: "video" | "cancel") =>
  `${API_URL}/api/v1/sessions/${id}/${action}`;

/** fetch() cannot report upload progress, so this uses XMLHttpRequest. The file name is not sent. */
export function uploadVideo(
  session: { id: string; token: string },
  file: File,
  type: string,
  onProgress: (fraction: number) => void,
  signal: AbortSignal,
): Promise<VideoState> {
  return new Promise((resolve, reject) => {
    const request = new XMLHttpRequest();
    request.open("POST", address(session.id, "video"));
    request.setRequestHeader("Authorization", `Bearer ${session.token}`);
    request.setRequestHeader("Content-Type", type);
    request.responseType = "json";
    request.timeout = UPLOAD_TIMEOUT_MS;
    request.upload.onprogress = ({ loaded, total }) => total && onProgress(loaded / total);
    request.onload = () =>
      request.status === 202
        ? resolve(request.response)
        : reject(failure(request.status, request.response?.code));
    request.onerror = () => reject(new ProblemError("offline"));
    request.ontimeout = () => reject(new ProblemError("upload_timeout"));
    request.onabort = () => reject(new DOMException("Cancelled", "AbortError"));
    signal.addEventListener("abort", () => request.abort(), { once: true });
    request.send(file);
  });
}

async function call(
  session: { id: string; token: string },
  method: "GET" | "POST",
  init?: RequestInit,
): Promise<VideoState> {
  let response: Response;
  try {
    response = await fetch(address(session.id, method === "GET" ? "video" : "cancel"), {
      method,
      headers: { Authorization: `Bearer ${session.token}` },
      ...init,
    });
  } catch {
    throw new ProblemError("offline");
  }
  if (!response.ok) throw failure(response.status, null);
  return response.json();
}

export const videoProgress = (session: { id: string; token: string }) =>
  call(session, "GET", { signal: AbortSignal.timeout(5000) });

/** keepalive lets it finish while the page is closing, so the server deletes the file at once. */
export const cancelVideo = (session: { id: string; token: string }) =>
  call(session, "POST", { keepalive: true });
