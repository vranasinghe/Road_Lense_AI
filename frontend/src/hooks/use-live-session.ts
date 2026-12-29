"use client";

import { useCallback, useEffect, useRef, useState, type RefObject } from "react";
import { flushSync } from "react-dom";
import { createSession, endSession, streamUrl } from "@/lib/api";
import { closeCamera, listCameras, openCamera } from "@/lib/camera";
import { VideoFrameSource } from "@/lib/frame-source";
import { sameShape } from "@/lib/geometry";
import { LiveClient } from "@/lib/live-client";
import { problem, ProblemError, type Problem, type ProblemCode } from "@/lib/problems";
import { mergeCounting } from "@/lib/counting";
import { DEFAULT_ALERTS } from "@/lib/conditions";
import type { AlertSettings, CountingState, CountingUpdate, Setup, Vehicle } from "@/lib/protocol";
import { RollingStats } from "@/lib/stats";

export type LiveStatus =
  "idle" | "starting" | "connecting" | "live" | "reconnecting" | "camera_lost";

export interface LiveSettings {
  camera: string;
  height: number;
  imageSize: number;
  /** Most frames analysed per second. */
  maxFps: number;
}

/** One analysed frame. Its picture is on the canvas for exactly as long as this is set. */
export interface Shown {
  frameId: number;
  vehicles: Vehicle[];
}

export interface Traffic {
  counting: CountingState;
  durationMs: number;
}

export const NO_SETUP: Setup = { lines: [], regions: [], speed: null };

export interface Readings {
  fps: number;
  inferenceMs: number;
  latencyMs: number;
  skipped: number;
  cameraFps: number | null;
}

const CAMERA_RETRY_MS = 1500;
const CAMERA_RETRIES = 12;
/** An older picture would pass for the present, so the plain camera view replaces it. */
const STALE_MS = 2000;
const NO_VEHICLES: Vehicle[] = [];

const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

export function useLiveSession(
  videoRef: RefObject<HTMLVideoElement | null>,
  /** Shows the analysed picture, over the video. */
  canvasRef: RefObject<HTMLCanvasElement | null>,
) {
  const [status, setStatus] = useState<LiveStatus>("idle");
  const [error, setError] = useState<Problem | null>(null);
  const [shown, setShown] = useState<Shown | null>(null);
  const shownAt = useRef(0);
  const [readings, setReadings] = useState<Readings | null>(null);
  const [cameras, setCameras] = useState<{ id: string; label: string }[]>([]);
  const [activeCamera, setActiveCamera] = useState<string | null>(null);
  const [videoSize, setVideoSize] = useState<{ width: number; height: number } | null>(null);

  /** Totals of the latest session. They stay on screen after it ends. */
  const [traffic, setTraffic] = useState<Traffic | null>(null);
  /** The lines and regions last confirmed by the server, kept for the next start. */
  const [setup, setSetup] = useState<Setup>(NO_SETUP);
  const [latest, setLatest] = useState<CountingUpdate["events"][number] | null>(null);
  const [alerts, setAlerts] = useState<AlertSettings>(DEFAULT_ALERTS);
  /** Live, but without results for a while, so the readings may no longer be true. */
  const [stale, setStale] = useState(false);
  const heardAt = useRef(0);
  const [changing, setChanging] = useState(false);
  const [changeRefused, setChangeRefused] = useState(false);
  const newest = useRef<Traffic | null>(null);
  const shownSession = useRef<string | null>(null);

  /** Changes on every start and stop, so late async work from an old run is ignored. */
  const run = useRef(0);
  const stream = useRef<MediaStream | null>(null);
  const open = useRef<{ id: string; token: string } | null>(null);
  const client = useRef<LiveClient | null>(null);
  const source = useRef<VideoFrameSource | null>(null);
  const [stats] = useState(() => new RollingStats());

  const hideResults = useCallback(() => {
    setShown(null);
    if (canvasRef.current) canvasRef.current.width = 0; // forgets the picture
  }, [canvasRef]);

  const release = useCallback(() => {
    run.current += 1;
    client.current?.stop();
    client.current = null;
    open.current = null;
    source.current?.close();
    source.current = null;
    closeCamera(stream.current);
    stream.current = null;
    if (videoRef.current) videoRef.current.srcObject = null;
  }, [videoRef]);

  const stop = useCallback(
    (code: ProblemCode | null = null) => {
      release();
      stats.reset();
      setStatus("idle");
      hideResults();
      setReadings(null);
      setVideoSize(null);
      setStale(false);
      setChanging(false);
      setChangeRefused(false);
      setError(code && problem(code));
    },
    [hideResults, release, stats],
  );

  const start = useCallback(
    async (settings: LiveSettings, setup: Setup, alerts: AlertSettings) => {
      stop();
      setSetup(setup);
      shownSession.current = null;
      newest.current = null;
      setTraffic(null);
      setLatest(null);
      const id = run.current;
      const current = () => run.current === id;
      setStatus("starting");

      /** Open the camera and show it. Returns false if this run was cancelled meanwhile. */
      const attachCamera = async (): Promise<boolean> => {
        const opened = await openCamera(settings);
        const video = videoRef.current;
        if (!current() || !video) {
          closeCamera(opened);
          return false;
        }
        stream.current = opened;
        const track = opened.getVideoTracks()[0];
        track.addEventListener("ended", () => void recoverCamera(), { once: true });
        setActiveCamera(track.getSettings().deviceId ?? null);
        video.srcObject = opened;
        await video.play();
        return current();
      };

      const recoverCamera = async () => {
        if (!current()) return;
        setStatus("camera_lost");
        hideResults();
        for (let attempt = 0; attempt < CAMERA_RETRIES; attempt++) {
          await wait(CAMERA_RETRY_MS);
          if (!current()) return;
          try {
            if (await attachCamera()) setStatus("live");
            return;
          } catch (caught) {
            // Usually still unplugged, so try again. Not when the visitor withdrew permission.
            if (current() && caught instanceof ProblemError && caught.code === "denied") {
              return stop("denied");
            }
          }
        }
        if (current()) stop("camera_lost");
      };

      try {
        if (!(await attachCamera())) return;
        setCameras(await listCameras());
        const session = await createSession(
          { source: "camera", image_size: settings.imageSize, max_fps: settings.maxFps },
          setup,
          alerts,
        );
        if (!current()) return;
        shownSession.current = session.id;
        open.current = session;
        source.current = new VideoFrameSource(videoRef.current!, settings.maxFps);
        client.current = new LiveClient({
          url: streamUrl(session.id),
          token: session.token,
          source: source.current,
          onStatus: (next) => {
            if (!current() || next === "ended") return;
            setStatus(next);
            if (next === "live") heardAt.current = performance.now();
            if (next === "reconnecting") {
              hideResults();
              setReadings(null);
              stats.reset();
            }
          },
          // Not limited to the current run: the final totals arrive just after Stop.
          onCounting: (counting, finalDurationMs) => {
            if (shownSession.current !== session.id) return;
            if (counting.revision !== newest.current?.counting.revision) setLatest(null);
            const durationMs = finalDurationMs ?? newest.current?.durationMs ?? 0;
            newest.current = { counting, durationMs };
            setTraffic(newest.current);
            setSetup({ lines: counting.lines, regions: counting.regions, speed: counting.speed });
            setAlerts(counting.traffic.alerts.settings);
            setChanging(false);
          },
          onConfigError: () => {
            if (!current()) return;
            setChanging(false);
            setChangeRefused(true);
          },
          onResult: (result, frame) => {
            const [video, canvas] = [videoRef.current, canvasRef.current];
            if (!current() || !video || !canvas) return;
            heardAt.current = performance.now();
            if (newest.current) {
              newest.current = {
                counting: mergeCounting(newest.current.counting, result.counting),
                durationMs: result.duration_ms,
              };
            }
            const events = result.counting.events;
            if (events.length) {
              setTraffic(newest.current);
              setLatest(events[events.length - 1]);
            }
            const picture = frame.image;
            const view = { width: video.videoWidth, height: video.videoHeight };
            if (
              picture.width !== result.width ||
              picture.height !== result.height ||
              !sameShape(picture, view)
            ) {
              return hideResults();
            }
            // Boxes and picture change in the same task, so the browser paints them together.
            flushSync(() => setShown({ frameId: result.frame_id, vehicles: result.vehicles }));
            canvas.width = picture.width;
            canvas.height = picture.height;
            canvas.getContext("2d", { alpha: false })!.drawImage(picture, 0, 0);
            shownAt.current = performance.now();
            requestAnimationFrame((painted) => {
              if (current()) stats.add(painted, result.inference_ms, painted - frame.capturedAt);
            });
          },
          onEnd: (code) => {
            if (current()) stop(code);
          },
        });
        client.current.start();
      } catch (caught) {
        if (current()) stop(caught instanceof ProblemError ? caught.code : "camera_failed");
      }
    },
    [canvasRef, hideResults, stats, stop, videoRef],
  );

  // Numbers that change on every frame are unreadable, so readings update twice a second.
  useEffect(() => {
    if (status !== "live") return;
    const timer = setInterval(() => {
      const measured = stats.read(performance.now());
      setReadings(
        measured && {
          ...measured,
          skipped: source.current?.skipped ?? 0,
          cameraFps: source.current?.cameraFps ?? null,
        },
      );
      setTraffic(newest.current);
      setStale(performance.now() - heardAt.current > STALE_MS);
      if (performance.now() - shownAt.current > STALE_MS) hideResults();
    }, 500);
    return () => clearInterval(timer);
  }, [hideResults, status, stats]);

  useEffect(() => {
    const refresh = () => void listCameras().then(setCameras);
    refresh();
    navigator.mediaDevices?.addEventListener?.("devicechange", refresh);
    const leave = () => {
      if (open.current) endSession(open.current);
      stop();
    };
    window.addEventListener("pagehide", leave);
    return () => {
      navigator.mediaDevices?.removeEventListener?.("devicechange", refresh);
      window.removeEventListener("pagehide", leave);
      release();
    };
  }, [release, stop]);

  const measureVideo = useCallback(() => {
    const video = videoRef.current;
    if (!video?.videoWidth) return;
    setVideoSize({ width: video.videoWidth, height: video.videoHeight });
    hideResults(); // they belong to the old shape
  }, [hideResults, videoRef]);

  const change = (send: (client: LiveClient) => void) => {
    if (!client.current) return;
    setChanging(true);
    setChangeRefused(false);
    send(client.current);
  };

  return {
    traffic,
    setup,
    latest,
    changing,
    changeRefused,
    configure: (setup: Setup) => change((c) => c.configure(setup)),
    resetCounts: () => change((c) => c.resetCounts()),
    alerts,
    /** While no session runs, this is kept for the next one. */
    configureAlerts: (next: AlertSettings) =>
      client.current ? change((c) => c.setAlerts(next)) : setAlerts(next),
    stale,
    status,
    error,
    vehicles: shown?.vehicles ?? NO_VEHICLES,
    /** The analysed frame on screen, or null while the plain camera view shows. */
    frameId: shown?.frameId ?? null,
    readings,
    cameras,
    activeCamera,
    videoSize,
    measureVideo,
    start,
    stop: () => stop(),
    /** Another camera sees another road, so old lines, regions and totals no longer apply. */
    forgetCounts: () => {
      shownSession.current = null;
      newest.current = null;
      setTraffic(null);
      setLatest(null);
      setSetup(NO_SETUP);
    },
  };
}
