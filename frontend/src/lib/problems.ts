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
  visitor_limit: [
    "A session from your network is still open",
    "This demo allows one at a time, so that others get a turn. Close the other tab or device, then try again.",
  ],
  time_limit: [
    "This session reached its time limit",
    "The demo ends sessions so that others get a turn. Your counts stay below. Press Start for a new session.",
  ],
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
    "The server restarted, or could not be reached for 30 seconds. Press Start to begin a new session.",
  ],
  protocol: [
    "The server rejected the video",
    "Reload the page. If it happens again, the page and server versions may not match.",
  ],
  video_too_large: ["The file is too large", "Choose a video of 100 MB or less, or trim this one."],
  unsupported_video: [
    "This type of video can't be analysed",
    "Choose an MP4, MOV or WebM file. Most phones and cameras can export MP4.",
  ],
  bad_video: [
    "The video can't be read",
    "The file is damaged or incomplete. Try exporting it again, or choose another one.",
  ],
  bad_video_dimensions: [
    "The picture size isn't supported",
    "Choose a video of 1920x1080 pixels or less, and at least 64 pixels on each side.",
  ],
  video_too_long: ["The video is too long", "Choose a video of 5 minutes or less."],
  video_unplayable: [
    "This browser can't show the video",
    "It must be visible to draw a line on it. Try another browser, or export it as H.264 MP4.",
  ],
  upload_timeout: ["The upload took too long", "Check your connection, then try again."],
  analysis_timeout: [
    "The analysis took too long",
    "The server is slow or busy. Try a lower analysis detail or a shorter video.",
  ],
  analysis_failed: ["The analysis failed", "The server had a problem with this video. Try again."],
  video_interrupted: [
    "The analysis was interrupted",
    "The server stopped or no longer has this video. Start the analysis again.",
  ],
} as const;

export type ProblemCode = keyof typeof PROBLEMS;

export function problem(code: ProblemCode): Problem {
  const [title, action] = PROBLEMS[code];
  return { code, title, action };
}

export function isProblemCode(code: unknown): code is ProblemCode {
  return typeof code === "string" && Object.hasOwn(PROBLEMS, code);
}

export class ProblemError extends Error {
  constructor(readonly code: ProblemCode) {
    super(code);
  }
}
