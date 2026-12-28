/** Everything that can stop a session, in words that say what to do next. */
export interface Problem {
  code: string;
  title: string;
  action: string;
}

const PROBLEMS = {
  insecure: [
    "This page can't use the camera",
    "Browsers only allow cameras on HTTPS pages or on localhost. Open RoadLens from one of those.",
  ],
  unsupported: [
    "This browser can't run live analysis",
    "Use a current version of Chrome, Edge, Firefox or Safari.",
  ],
  denied: [
    "Camera access is blocked",
    "Allow the camera for this site in your browser's address bar, then press Start again.",
  ],
  no_camera: ["No camera found", "Connect a camera, then press Start again."],
  camera_busy: [
    "The camera is in use",
    "Close other apps or tabs that use the camera, then press Start again.",
  ],
  camera_failed: ["The camera didn't start", "Try another camera, or reconnect this one."],
  camera_lost: [
    "The camera was disconnected",
    "Reconnect it or choose another camera, then press Start again.",
  ],
  offline: [
    "Can't reach the analysis server",
    "Check your connection and that the RoadLens backend is running, then press Start again.",
  ],
  model: [
    "The detection model isn't loaded",
    "The server is running without its model. Check the server log, then try again.",
  ],
  busy: ["The server is full", "Other sessions are using it. Try again in a minute."],
  replaced: [
    "This session was opened or ended elsewhere",
    "Press Start to begin a new session here.",
  ],
  idle: [
    "Analysis stopped because no video arrived",
    "This happens when the tab is in the background. Keep it visible, then press Start again.",
  ],
  lost: [
    "The connection was lost",
    "Reconnecting for 30 seconds didn't work. Press Start to begin a new session.",
  ],
  protocol: [
    "The server rejected the video",
    "Reload the page. If it happens again, the page and server versions may not match.",
  ],
} as const;

export type ProblemCode = keyof typeof PROBLEMS;

export function problem(code: ProblemCode): Problem {
  const [title, action] = PROBLEMS[code];
  return { code, title, action };
}

export class ProblemError extends Error {
  constructor(readonly code: ProblemCode) {
    super(code);
  }
}
