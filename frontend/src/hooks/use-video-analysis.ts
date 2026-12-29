"use client";

import { useCallback, useEffect, useRef, useState, type RefObject } from "react";
import { createSession } from "@/lib/api";
import { problem, ProblemError, isProblemCode, type Problem } from "@/lib/problems";
import type { AlertSettings, Setup, Vehicle } from "@/lib/protocol";
import {
  cancelVideo,
  checkFile,
  MAX_VIDEO_SECONDS,
  uploadVideo,
  videoProgress,
  type VideoState,
} from "@/lib/video";

export type VideoPhase = "empty" | "ready" | "uploading" | "waiting" | "running" | "finished";

export interface VideoSettings {
  imageSize: number;
  maxFps: number;
}

const POLL_MS = 1000;
const GIVE_UP_MS = 30_000;
/** Half a frame at 25 FPS: closer than this, the video shows the frame that was analysed. */
const SAME_FRAME_MS = 20;

const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

export function useVideoAnalysis(videoRef: RefObject<HTMLVideoElement | null>) {
  const [file, setFile] = useState<{ file: File; type: string; url: string } | null>(null);
  const [size, setSize] = useState<{ width: number; height: number; seconds: number } | null>(null);
  const [phase, setPhase] = useState<VideoPhase>("empty");
  const [sent, setSent] = useState(0);
  const [state, setState] = useState<VideoState | null>(null);
  const [error, setError] = useState<Problem | null>(null);
  const [boxes, setBoxes] = useState<{ videoMs: number; vehicles: Vehicle[] } | null>(null);

  /** Changes whenever work starts or stops, so late answers are ignored. */
  const run = useRef(0);
  const session = useRef<{ id: string; token: string } | null>(null);
  const upload = useRef<AbortController | null>(null);

  /** Stop the work here and on the server. */
  const abandon = useCallback(() => {
    run.current += 1;
    upload.current?.abort();
    upload.current = null;
    const active = session.current;
    session.current = null;
    setBoxes(null);
    return active ? cancelVideo(active).catch(() => null) : Promise.resolve(null);
  }, []);

  const fail = useCallback((caught: unknown) => {
    setError(problem(caught instanceof ProblemError ? caught.code : "analysis_failed"));
  }, []);

  const choose = useCallback(
    (chosen: File) => {
      void abandon();
      setState(null);
      setSize(null);
      setError(null);
      try {
        const type = checkFile(chosen);
        setFile({ file: chosen, type, url: URL.createObjectURL(chosen) });
        setPhase("ready");
      } catch (caught) {
        setFile(null);
        setPhase("empty");
        fail(caught);
      }
    },
    [abandon, fail],
  );

  /** The clip that comes with the website, for visitors without a video of their own. */
  const chooseSample = useCallback(async () => {
    try {
      const response = await fetch("/demo/road.webm");
      if (!response.ok) throw new ProblemError("offline");
      choose(new File([await response.blob()], "road.webm", { type: "video/webm" }));
    } catch {
      fail(new ProblemError("offline"));
    }
  }, [choose, fail]);

  useEffect(() => () => void (file && URL.revokeObjectURL(file.url)), [file]);

  useEffect(() => {
    const leave = () => void abandon();
    window.addEventListener("pagehide", leave);
    return () => {
      window.removeEventListener("pagehide", leave);
      leave();
    };
  }, [abandon]);

  /** Show the analysed frame in the visitor's own copy, and its boxes only once it is there. */
  const follow = useCallback(
    (latest: VideoState["latest"], current: () => boolean) => {
      const video = videoRef.current;
      setBoxes(null);
      if (!video || !latest) return;
      const show = (mediaMs: number) => {
        if (current() && Math.abs(mediaMs - latest.video_ms) < SAME_FRAME_MS) {
          setBoxes({ videoMs: latest.video_ms, vehicles: latest.vehicles });
        }
      };
      if ("requestVideoFrameCallback" in video) {
        video.requestVideoFrameCallback((_, { mediaTime }) => show(mediaTime * 1000));
      } else {
        const target = video as HTMLVideoElement;
        target.addEventListener("seeked", () => show(target.currentTime * 1000), { once: true });
      }
      video.currentTime = (latest.video_ms + 1) / 1000; // just inside the frame
    },
    [videoRef],
  );

  const analyse = useCallback(
    async (settings: VideoSettings, setup: Setup, alerts: AlertSettings) => {
      if (!file) return;
      await abandon();
      const id = run.current;
      const current = () => run.current === id;
      setState(null);
      setError(null);
      setSent(0);
      setPhase("uploading");
      videoRef.current?.pause();
      try {
        const created = await createSession(
          { source: "upload", image_size: settings.imageSize, max_fps: settings.maxFps },
          setup,
          alerts,
        );
        if (!current()) return;
        session.current = created;
        upload.current = new AbortController();
        let latest = await uploadVideo(
          created,
          file.file,
          file.type,
          (fraction) => current() && setSent(fraction),
          upload.current.signal,
        );
        let heard = performance.now();
        let shownMs = -1;
        while (current()) {
          setState(latest);
          if (latest.stage === "finished") break;
          setPhase(latest.stage === "running" ? "running" : "waiting");
          if (latest.latest && latest.latest.video_ms !== shownMs) {
            shownMs = latest.latest.video_ms;
            follow(latest.latest, current);
          }
          await wait(POLL_MS);
          if (!current()) return;
          try {
            latest = await videoProgress(created);
            heard = performance.now();
          } catch (caught) {
            const offline = caught instanceof ProblemError && caught.code === "offline";
            if (!offline || performance.now() - heard > GIVE_UP_MS) throw caught;
          }
        }
        if (!current()) return;
        session.current = null;
        setBoxes(null);
        setPhase("finished");
        if (latest.status === "failed") {
          setError(problem(isProblemCode(latest.reason) ? latest.reason : "analysis_failed"));
        } else if (latest.status === "interrupted") {
          setError(problem("video_interrupted"));
        }
      } catch (caught) {
        if (!current()) return;
        void abandon();
        setPhase("ready");
        fail(caught);
      }
    },
    [abandon, fail, file, follow, videoRef],
  );

  const cancel = useCallback(async () => {
    const answer = abandon();
    setPhase("ready");
    const final = await answer;
    if (final?.analysed_frames) {
      setState(final);
      setPhase("finished");
    }
  }, [abandon]);

  const measure = useCallback(() => {
    const video = videoRef.current;
    if (!video) return;
    const { videoWidth: width, videoHeight: height, duration } = video;
    if (!width) return setError(problem("video_unplayable")); // sound only, or an unknown codec
    setSize({ width, height, seconds: Number.isFinite(duration) ? duration : 0 });
    if (Number.isFinite(duration) && duration > MAX_VIDEO_SECONDS * 1.02) {
      setError(problem("video_too_long"));
    }
  }, [videoRef]);

  return {
    url: file?.url ?? null,
    name: file?.file.name ?? null,
    size,
    phase,
    sent,
    state,
    error,
    boxes,
    choose,
    chooseSample,
    analyse,
    cancel,
    measure,
    unplayable: () => setError(problem("video_unplayable")),
  };
}
