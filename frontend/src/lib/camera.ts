import { ProblemError, type ProblemCode } from "./problems";

export interface CameraRequest {
  /** A device ID, or a facing direction before any device is known. */
  camera: string;
  /** Requested video height. The camera may choose the nearest it supports. */
  height: number;
  maxFps: number;
}

const FACING = new Set(["environment", "user"]);

export function cameraConstraints({
  camera,
  height,
  maxFps,
}: CameraRequest): MediaStreamConstraints {
  return {
    audio: false,
    video: {
      ...(FACING.has(camera) ? { facingMode: { ideal: camera } } : { deviceId: { exact: camera } }),
      height: { ideal: height },
      width: { ideal: Math.round((height * 16) / 9) },
      // Many cameras cannot go below 15. The frame source thins what is left.
      frameRate: { ideal: Math.max(15, maxFps) },
    },
  };
}

export function cameraProblem(error: unknown): ProblemCode {
  switch ((error as { name?: string } | null)?.name) {
    case "NotAllowedError":
    case "SecurityError":
      return "denied";
    case "NotFoundError":
    case "OverconstrainedError":
      return "no_camera";
    case "NotReadableError":
    case "AbortError":
      return "camera_busy";
    default:
      return "camera_failed";
  }
}

export function checkSupport() {
  if (!window.isSecureContext) throw new ProblemError("insecure");
  if (!navigator.mediaDevices?.getUserMedia || !("WebSocket" in window)) {
    throw new ProblemError("unsupported");
  }
}

export async function openCamera(request: CameraRequest): Promise<MediaStream> {
  checkSupport();
  try {
    return await navigator.mediaDevices.getUserMedia(cameraConstraints(request));
  } catch (error) {
    throw new ProblemError(cameraProblem(error));
  }
}

export function closeCamera(stream: MediaStream | null) {
  stream?.getTracks().forEach((track) => track.stop());
}

/** Device names are blank until the user has granted camera access. */
export async function listCameras(): Promise<{ id: string; label: string }[]> {
  const devices = (await navigator.mediaDevices?.enumerateDevices?.()) ?? [];
  return devices
    .filter((device) => device.kind === "videoinput" && device.deviceId)
    .map((device, index) => ({
      id: device.deviceId,
      label: device.label || `Camera ${index + 1}`,
    }));
}
