"use client";

import { useRef, useState } from "react";
import { FileVideoIcon, PlayIcon, SquareIcon, TriangleAlertIcon } from "lucide-react";
import { AppHeader } from "@/components/app-header";
import { TrafficConditions } from "@/components/live/conditions";
import { LineControls, type Editing } from "@/components/live/line-controls";
import { LineEditor, LineOverlay } from "@/components/live/line-overlay";
import { Field, Reading, VideoCrossings } from "@/components/live/readings";
import { RegionControls, type RegionDraft } from "@/components/live/region-controls";
import { RegionEditor, RegionOverlay } from "@/components/live/region-overlay";
import { SpeedControls } from "@/components/live/speed-controls";
import { TrafficCounts } from "@/components/live/traffic-counts";
import { VehicleOverlay } from "@/components/live/vehicle-overlay";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { Slider } from "@/components/ui/slider";
import { NO_SETUP } from "@/hooks/use-live-session";
import { useVideoAnalysis, type VideoSettings } from "@/hooks/use-video-analysis";
import { changeLines, DEFAULT_ALERTS } from "@/lib/conditions";
import { formatDuration } from "@/lib/counting";
import type { AlertSettings, Setup } from "@/lib/protocol";
import { ACCEPT, type VideoState } from "@/lib/video";

export function VideoAnalysis() {
  const videoRef = useRef<HTMLVideoElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const video = useVideoAnalysis(videoRef);
  const [settings, setSettings] = useState<VideoSettings>({ imageSize: 640, maxFps: 30 });
  const [setup, setSetup] = useState<Setup>(NO_SETUP);
  const [editing, setEditing] = useState<Editing | null>(null);
  const [region, setRegion] = useState<RegionDraft | null>(null);
  const [alerts, setAlerts] = useState<AlertSettings>(DEFAULT_ALERTS);
  const [position, setPosition] = useState(0);

  const { phase, state, size, boxes } = video;
  const working = phase === "uploading" || phase === "waiting" || phase === "running";
  const drawable = size !== null && !working;
  const drawing = editing !== null || region !== null;
  const ratio = size ? size.width / size.height : 16 / 9;
  const { lines, regions } = setup;

  const forget = () => {
    // Another video shows another road.
    setSetup(NO_SETUP);
    setEditing(null);
    setRegion(null);
    setPosition(0);
  };
  const choose = (file: File | undefined) => {
    if (!file) return;
    forget();
    video.choose(file);
  };

  return (
    <div className="mx-auto flex w-full max-w-[90rem] flex-1 flex-col px-4 pb-10 sm:px-6">
      <AppHeader title="RoadLens video analysis" />

      <main className="grid flex-1 items-start gap-6 lg:grid-cols-[minmax(0,1fr)_21rem]">
        <section aria-label="Video" className="min-w-0">
          <div className="flex justify-center overflow-hidden rounded-lg bg-stage">
            <div
              data-testid="stage"
              className="relative w-full"
              style={{ aspectRatio: ratio, maxWidth: `calc(72dvh * ${ratio})` }}
            >
              {video.url && (
                <video
                  key={video.url}
                  ref={videoRef}
                  src={video.url}
                  className="absolute inset-0 size-full"
                  aria-label="Your video"
                  preload="auto"
                  playsInline
                  muted
                  onLoadedMetadata={video.measure}
                  onError={video.unplayable}
                />
              )}
              <RegionOverlay regions={regions} ratio={ratio} hidden={region?.index} />
              {boxes && <VehicleOverlay vehicles={boxes.vehicles} />}
              <LineOverlay lines={lines} ratio={ratio} hidden={editing?.index} />
              {drawable && editing && (
                <LineEditor
                  draft={editing.draft}
                  existing={lines}
                  ratio={ratio}
                  onChange={(draft) => setEditing({ index: editing.index, draft })}
                />
              )}
              {drawable && region && (
                <RegionEditor
                  points={region.points}
                  ratio={ratio}
                  onChange={(points) => setRegion({ ...region, points })}
                />
              )}
              {!video.url && (
                <div className="absolute inset-0 grid place-items-center bg-stage/70 p-6 text-center text-stage-foreground">
                  <div className="max-w-sm">
                    <FileVideoIcon className="mx-auto mb-3 size-8" aria-hidden="true" />
                    <p className="font-medium">Choose a video from a steady camera</p>
                    <p className="mt-1 text-sm text-stage-muted">
                      MP4, MOV or WebM, up to 5 minutes, 100 MB and 1920x1080. It stays on this
                      device until you press Analyse. The server deletes its copy when it finishes.
                    </p>
                  </div>
                </div>
              )}
            </div>
          </div>

          {size && size.seconds > 0 && !working && (
            <div className="mt-4 flex items-center gap-4 text-sm">
              <span id="position-label">Position</span>
              <Slider
                aria-labelledby="position-label"
                className="flex-1"
                min={0}
                max={size.seconds}
                step={0.1}
                value={[position]}
                onValueChange={(value) => {
                  const seconds = Array.isArray(value) ? value[0] : Number(value);
                  setPosition(seconds);
                  if (videoRef.current) videoRef.current.currentTime = seconds;
                }}
              />
              <span className="tabular-nums">{formatDuration(position * 1000)}</span>
            </div>
          )}

          {video.error && (
            <Alert variant="destructive" className="mt-4" role="alert">
              <TriangleAlertIcon aria-hidden="true" />
              <AlertTitle>{video.error.title}</AlertTitle>
              <AlertDescription>{video.error.action}</AlertDescription>
            </Alert>
          )}

          <div className="mt-4 flex flex-wrap items-end gap-x-4 gap-y-4">
            <input
              ref={inputRef}
              type="file"
              accept={ACCEPT}
              className="sr-only"
              tabIndex={-1}
              aria-label="Video file"
              disabled={working}
              onChange={(event) => {
                choose(event.target.files?.[0]);
                event.target.value = ""; // so the same file can be chosen again
              }}
            />
            {working ? (
              <Button
                variant="outline"
                className="h-11 w-full px-5 sm:w-auto"
                onClick={() => void video.cancel()}
              >
                <SquareIcon aria-hidden="true" /> Cancel
              </Button>
            ) : (
              <>
                {size && (
                  <Button
                    className="h-11 w-full px-5 sm:w-auto"
                    disabled={lines.length === 0 || drawing}
                    onClick={() => void video.analyse(settings, setup, alerts)}
                  >
                    <PlayIcon aria-hidden="true" />
                    {phase === "finished" ? "Analyse again" : "Analyse"}
                  </Button>
                )}
                <Button
                  variant={size ? "outline" : "default"}
                  className="h-11 w-full px-5 sm:w-auto"
                  onClick={() => inputRef.current?.click()}
                >
                  <FileVideoIcon aria-hidden="true" />
                  {video.url ? "Choose another video" : "Choose video"}
                </Button>
                {!video.url && (
                  <Button
                    variant="outline"
                    className="h-11 w-full px-5 sm:w-auto"
                    onClick={() => {
                      forget();
                      void video.chooseSample();
                    }}
                  >
                    Use the sample video
                  </Button>
                )}
              </>
            )}
            <Field id="image-size" label="Analysis detail">
              <NativeSelect
                id="image-size"
                className="[&_select]:h-11"
                value={settings.imageSize}
                disabled={working}
                onChange={(event) =>
                  setSettings({ ...settings, imageSize: Number(event.target.value) })
                }
              >
                <NativeSelectOption value={320}>Fast (320)</NativeSelectOption>
                <NativeSelectOption value={480}>Balanced (480)</NativeSelectOption>
                <NativeSelectOption value={640}>Detailed (640)</NativeSelectOption>
              </NativeSelect>
            </Field>
            <Field id="max-fps" label="Frames analysed">
              <NativeSelect
                id="max-fps"
                className="[&_select]:h-11"
                value={settings.maxFps}
                disabled={working}
                onChange={(event) =>
                  setSettings({ ...settings, maxFps: Number(event.target.value) })
                }
              >
                <NativeSelectOption value={30}>All, up to 30 per second</NativeSelectOption>
                <NativeSelectOption value={15}>15 per second</NativeSelectOption>
                <NativeSelectOption value={10}>10 per second</NativeSelectOption>
              </NativeSelect>
            </Field>
          </div>
          {settings.maxFps < 15 && (
            <p className="mt-2 text-sm text-warn-text">
              Fewer frames are faster, but more vehicles are missed.
            </p>
          )}

          <LineControls
            lines={lines}
            regions={regions}
            blocked={region !== null}
            editing={editing}
            onEdit={setEditing}
            onSave={(next) => {
              setSetup(changeLines(setup, next));
              setEditing(null);
            }}
            live={drawable}
            prompt="Choose a video, then draw a line across the road to count vehicles."
            changing={false}
            refused={false}
            total={0}
          />
          <RegionControls
            setup={setup}
            draft={region}
            onDraft={setRegion}
            onSave={(next) => {
              setSetup({ ...setup, regions: next });
              setRegion(null);
            }}
            disabled={!drawable || editing !== null}
            total={0}
          />
          <SpeedControls
            setup={setup}
            onSave={(speed) => setSetup({ ...setup, speed })}
            disabled={!drawable || drawing}
            total={0}
          />
        </section>

        <aside aria-label="Analysis" className="rounded-lg border bg-panel p-5">
          <p className="text-sm font-medium" role="status" data-testid="status">
            {statusText(phase, state, lines.length > 0)}
          </p>
          {working && <Progress phase={phase} sent={video.sent} state={state} />}
          <VideoCrossings counting={state?.counting ?? null} />
          <dl className="mt-5 grid gap-2 border-t pt-4 text-sm">
            <Reading label="Frames analysed" value={state?.analysed_frames} id="analysed" />
            <Reading label="Frames skipped" value={state?.skipped_frames} id="skipped" />
          </dl>
          <p className="mt-3 text-sm text-muted-foreground">
            Frames are analysed in order, at their own times in the video. Above the chosen rate,
            evenly spaced frames are skipped.
          </p>
          {state?.ended_early && (
            <p className="mt-3 text-sm text-warn-text" data-testid="ended-early">
              The video stopped before its stated length, so the end may be missing.
            </p>
          )}
        </aside>

        <TrafficConditions
          traffic={state?.counting.traffic ?? null}
          freshness={!state ? "none" : phase === "finished" ? "final" : "current"}
          alerts={alerts}
          onAlerts={setAlerts}
          disabled={working}
          upload
        />
        <TrafficCounts
          counting={state?.counting ?? null}
          phase={phase === "finished" ? "ended" : "idle"}
          notice={notice(phase, state)}
        />
      </main>
    </div>
  );
}

function statusText(phase: string, state: VideoState | null, hasLine: boolean): string {
  switch (phase) {
    case "uploading":
      return "Uploading";
    case "waiting":
      return state?.videos_ahead
        ? `Waiting, ${state.videos_ahead} ${state.videos_ahead === 1 ? "video" : "videos"} ahead`
        : "Waiting to start";
    case "running":
      return "Analysing";
    case "finished":
      return state?.status === "completed"
        ? "Finished"
        : state?.status === "cancelled"
          ? "Cancelled"
          : "Stopped";
    case "ready":
      return hasLine ? "Ready to analyse" : "Draw a counting line first";
    default:
      return "No video chosen";
  }
}

function notice(phase: string, state: VideoState | null): string | null {
  if (!state) return null;
  if (phase === "running") return "Still counting. Times are times in the video.";
  if (state.status !== "completed" && phase === "finished") {
    return `Only the first ${formatDuration(state.position_ms)} of the video was analysed, so these counts are not complete.`;
  }
  return "Counts for the whole video. They disappear when you close the page or analyse again.";
}

function Progress({
  phase,
  sent,
  state,
}: {
  phase: string;
  sent: number;
  state: VideoState | null;
}) {
  const known = state?.duration_ms ?? null;
  const fraction =
    phase === "uploading"
      ? sent
      : phase === "running" && known && state
        ? Math.min(1, state.position_ms / known)
        : null;
  const label =
    phase === "uploading"
      ? sent < 1
        ? `${Math.round(sent * 100)}% sent`
        : "Checking the file"
      : phase === "running" && state
        ? `${formatDuration(state.position_ms)}${known ? ` of ${formatDuration(known)}` : ""}`
        : "";
  return (
    <div className="mt-3">
      <progress
        className="h-2 w-full accent-primary"
        aria-label={phase === "uploading" ? "Upload" : "Analysis"}
        max={1}
        value={fraction ?? undefined}
      />
      <p className="mt-1 text-sm text-muted-foreground tabular-nums" data-testid="progress">
        {label}
      </p>
    </div>
  );
}
