"use client";

import { useCallback, useEffect, useRef, useState, type RefObject } from "react";
import { createSession, streamUrl } from "@/lib/api";
import { closeCamera, listCameras, openCamera } from "@/lib/camera";
import { VideoFrameSource } from "@/lib/frame-source";
import { LiveClient } from "@/lib/live-client";
import { problem, ProblemError, type Problem, type ProblemCode } from "@/lib/problems";
import type { Vehicle } from "@/lib/protocol";
import { RollingStats } from "@/lib/stats";

export type LiveStatus =
  "idle" | "starting" | "connecting" | "live" | "reconnecting" | "camera_lost";

export interface LiveSettings {
  camera: string;
  height: number;
  imageSize: number;
}

export interface Readings {
  fps: number;
  inferenceMs: number;
  latencyMs: number;
  skipped: number;
}

const CAMERA_RETRY_MS = 1500;
const CAMERA_RETRIES = 12;

const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

export function useLiveSession(videoRef: RefObject<HTMLVideoElement | null>) {
  const [status, setStatus] = useState<LiveStatus>("idle");
  const [error, setError] = useState<Problem | null>(null);
  const [vehicles, setVehicles] = useState<Vehicle[]>([]);
  const [readings, setReadings] = useState<Readings | null>(null);
  const [cameras, setCameras] = useState<{ id: string; label: string }[]>([]);
  const [activeCamera, setActiveCamera] = useState<string | null>(null);
  const [videoSize, setVideoSize] = useState<{ width: number; height: number } | null>(null);

  /** Changes on every start and stop, so late async work from an old run is ignored. */
  const run = useRef(0);
  const stream = useRef<MediaStream | null>(null);
  const client = useRef<LiveClient | null>(null);
  const source = useRef<VideoFrameSource | null>(null);
  const [stats] = useState(() => new RollingStats());

  const release = useCallback(() => {
    run.current += 1;
    client.current?.stop();
    client.current = null;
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
      setVehicles([]);
      setReadings(null);
      setVideoSize(null);
      setError(code && problem(code));
    },
    [release, stats],
  );

  const start = useCallback(
    async (settings: LiveSettings) => {
      stop();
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
        setVehicles([]);
        for (let attempt = 0; attempt < CAMERA_RETRIES; attempt++) {
          await wait(CAMERA_RETRY_MS);
          if (!current()) return;
          try {
            if (await attachCamera()) setStatus("live");
            return;
          } catch {
            // Still unplugged. Try again.
          }
        }
        if (current()) stop("camera_lost");
      };

      try {
        if (!(await attachCamera())) return;
        setCameras(await listCameras());
        const session = await createSession(settings.imageSize);
        if (!current()) return;
        source.current = new VideoFrameSource(videoRef.current!);
        client.current = new LiveClient({
          url: streamUrl(session.id),
          token: session.token,
          source: source.current,
          onStatus: (next) => {
            if (!current() || next === "ended") return;
            setStatus(next);
            if (next === "reconnecting") {
              setVehicles([]);
              setReadings(null);
              stats.reset();
            }
          },
          onResult: (result, latencyMs) => {
            if (!current()) return;
            setVehicles(result.vehicles);
            stats.add(performance.now(), result.inference_ms, latencyMs);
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
    [stats, stop, videoRef],
  );

  // Numbers that change on every frame are unreadable, so readings update twice a second.
  useEffect(() => {
    if (status !== "live") return;
    const timer = setInterval(() => {
      const measured = stats.read(performance.now());
      setReadings(measured && { ...measured, skipped: source.current?.skipped ?? 0 });
    }, 500);
    return () => clearInterval(timer);
  }, [status, stats]);

  useEffect(() => {
    const refresh = () => void listCameras().then(setCameras);
    refresh();
    navigator.mediaDevices?.addEventListener?.("devicechange", refresh);
    const leave = () => stop();
    window.addEventListener("pagehide", leave);
    return () => {
      navigator.mediaDevices?.removeEventListener?.("devicechange", refresh);
      window.removeEventListener("pagehide", leave);
      release();
    };
  }, [release, stop]);

  const measureVideo = useCallback(() => {
    const video = videoRef.current;
    if (video?.videoWidth) setVideoSize({ width: video.videoWidth, height: video.videoHeight });
  }, [videoRef]);

  return {
    status,
    error,
    vehicles,
    readings,
    cameras,
    activeCamera,
    videoSize,
    measureVideo,
    start,
    stop: () => stop(),
  };
}
