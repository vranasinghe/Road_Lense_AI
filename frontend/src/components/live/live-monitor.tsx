"use client";

import { useRef, useState } from "react";
import { CameraIcon, SquareIcon, TriangleAlertIcon, VideoIcon } from "lucide-react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { AppHeader } from "@/components/app-header";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { Slider } from "@/components/ui/slider";
import {
  NO_SETUP,
  useLiveSession,
  type LiveSettings,
  type LiveStatus,
} from "@/hooks/use-live-session";
import { clampConfidence, MAX_CONFIDENCE, MIN_CONFIDENCE, type Setup } from "@/lib/protocol";
import { changeLines } from "@/lib/conditions";
import { slowAdvice } from "@/lib/stats";
import { AlertNotice, CongestionSummary, TrafficConditions } from "./conditions";
import { LineControls, type Editing } from "./line-controls";
import { LineEditor, LineOverlay } from "./line-overlay";
import { Crossings, Field, InView, Reading } from "./readings";
import { RegionControls, type RegionDraft } from "./region-controls";
import { RegionEditor, RegionOverlay } from "./region-overlay";
import { SpeedControls } from "./speed-controls";
import { TrafficCounts } from "./traffic-counts";
import { VehicleOverlay } from "./vehicle-overlay";

const STATUS_TEXT: Record<LiveStatus, string> = {
  idle: "Not running",
  starting: "Opening camera",
  connecting: "Connecting",
  live: "Live",
  reconnecting: "Connection lost, reconnecting",
  camera_lost: "Camera disconnected, waiting for it",
};

export function LiveMonitor() {
  const videoRef = useRef<HTMLVideoElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const live = useLiveSession(videoRef, canvasRef);
  const [settings, setSettings] = useState<LiveSettings>({
    camera: "environment",
    height: 720,
    imageSize: 640,
    maxFps: 30,
  });
  const [confidence, setConfidence] = useState(0.25);

  const [editing, setEditing] = useState<Editing | null>(null);
  const [region, setRegion] = useState<RegionDraft | null>(null);

  const running = live.status !== "idle";
  const counting = live.traffic?.counting ?? null;
  const { lines, regions } = live.setup;
  const visible = live.vehicles.filter((vehicle) => vehicle.confidence >= confidence);
  const ratio = live.videoSize ? live.videoSize.width / live.videoSize.height : 16 / 9;

  const freshness = !counting
    ? "none"
    : !running
      ? "final"
      : live.status === "live" && !live.stale
        ? "current"
        : "stale";

  const start = (next: LiveSettings, setup: Setup) => {
    setEditing(null);
    setRegion(null);
    void live.start(next, setup, live.alerts);
  };
  const change = (patch: Partial<LiveSettings>) => {
    const next = { ...settings, ...patch };
    setSettings(next);
    // A new view needs new tracks and new lines, so changing camera starts a new session.
    if (running) start(next, NO_SETUP);
    else if (patch.camera) live.forgetCounts();
  };

  return (
    <div className="mx-auto flex w-full max-w-[90rem] flex-1 flex-col px-4 pb-10 sm:px-6">
      <AppHeader title="RoadLens live monitor" />

      <main className="grid flex-1 items-start gap-6 lg:grid-cols-[minmax(0,1fr)_21rem]">
        <section aria-label="Camera view" className="min-w-0">
          <div className="flex justify-center overflow-hidden rounded-lg bg-stage">
            <div
              data-testid="stage"
              className="relative w-full"
              style={{ aspectRatio: ratio, maxWidth: `calc(72dvh * ${ratio})` }}
            >
              <video
                ref={videoRef}
                className="absolute inset-0 size-full"
                aria-label="Live camera preview"
                playsInline
                muted
                onLoadedMetadata={live.measureVideo}
                onResize={live.measureVideo}
              />
              <canvas
                ref={canvasRef}
                data-testid="analysed-frame"
                data-frame-id={live.frameId ?? undefined}
                hidden={live.frameId === null}
                className="absolute inset-0 size-full"
                aria-hidden="true"
              />
              {live.status === "live" && (
                <RegionOverlay regions={regions} ratio={ratio} hidden={region?.index} />
              )}
              <VehicleOverlay vehicles={visible} />
              {live.status === "live" && (
                <LineOverlay lines={lines} ratio={ratio} hidden={editing?.index} />
              )}
              {live.status === "live" && editing && (
                <LineEditor
                  draft={editing.draft}
                  existing={lines}
                  ratio={ratio}
                  onChange={(draft) => setEditing({ index: editing.index, draft })}
                />
              )}
              {live.status === "live" && region && (
                <RegionEditor
                  points={region.points}
                  ratio={ratio}
                  onChange={(points) => setRegion({ ...region, points })}
                />
              )}
              {live.status !== "live" && (
                <div className="absolute inset-0 grid place-items-center bg-stage/70 p-6 text-center text-stage-foreground">
                  {running ? (
                    <p className="font-medium">{STATUS_TEXT[live.status]}…</p>
                  ) : (
                    <div className="max-w-sm">
                      <VideoIcon className="mx-auto mb-3 size-8" aria-hidden="true" />
                      <p className="font-medium">Point a steady camera at the road</p>
                      <p className="mt-1 text-sm text-stage-muted">
                        Video frames are sent to the server for analysis and are not saved. No sound
                        is recorded.
                      </p>
                    </div>
                  )}
                </div>
              )}
            </div>
          </div>

          <AlertNotice traffic={counting?.traffic ?? null} live={live.status === "live"} />
          {live.error && (
            <Alert variant="destructive" className="mt-4" role="alert">
              <TriangleAlertIcon aria-hidden="true" />
              <AlertTitle>{live.error.title}</AlertTitle>
              <AlertDescription>{live.error.action}</AlertDescription>
            </Alert>
          )}

          <div className="mt-4 flex flex-wrap items-end gap-x-4 gap-y-4">
            {running ? (
              <Button variant="outline" className="h-11 w-full px-5 sm:w-auto" onClick={live.stop}>
                <SquareIcon aria-hidden="true" /> Stop
              </Button>
            ) : (
              <Button
                className="h-11 w-full px-5 sm:w-auto"
                onClick={() => start(settings, live.setup)}
              >
                <CameraIcon aria-hidden="true" /> Start camera
              </Button>
            )}
            <CameraSelect
              cameras={live.cameras}
              value={running ? (live.activeCamera ?? settings.camera) : settings.camera}
              onChange={(camera) => change({ camera })}
            />
            <Field id="height" label="Camera resolution">
              <NativeSelect
                id="height"
                className="[&_select]:h-11"
                value={settings.height}
                disabled={running}
                onChange={(event) => change({ height: Number(event.target.value) })}
              >
                <NativeSelectOption value={480}>480p</NativeSelectOption>
                <NativeSelectOption value={720}>720p</NativeSelectOption>
                <NativeSelectOption value={1080}>1080p</NativeSelectOption>
              </NativeSelect>
            </Field>
            <Field id="image-size" label="Analysis detail">
              <NativeSelect
                id="image-size"
                className="[&_select]:h-11"
                value={settings.imageSize}
                disabled={running}
                onChange={(event) => change({ imageSize: Number(event.target.value) })}
              >
                <NativeSelectOption value={320}>Fast (320)</NativeSelectOption>
                <NativeSelectOption value={480}>Balanced (480)</NativeSelectOption>
                <NativeSelectOption value={640}>Detailed (640)</NativeSelectOption>
              </NativeSelect>
            </Field>
            <Field id="max-fps" label="Frames per second">
              <NativeSelect
                id="max-fps"
                className="[&_select]:h-11"
                value={settings.maxFps}
                disabled={running}
                onChange={(event) => change({ maxFps: Number(event.target.value) })}
              >
                <NativeSelectOption value={30}>Up to 30</NativeSelectOption>
                <NativeSelectOption value={15}>Up to 15</NativeSelectOption>
                <NativeSelectOption value={10}>Up to 10</NativeSelectOption>
                <NativeSelectOption value={5}>Up to 5</NativeSelectOption>
              </NativeSelect>
            </Field>
          </div>
          {running && (
            <p className="mt-2 text-sm text-muted-foreground">
              Stop to change the resolution, detail or rate.
              {live.cameras.length > 1 && " Changing the camera removes the lines and regions."}
            </p>
          )}

          <LineControls
            lines={lines}
            regions={regions}
            blocked={region !== null}
            editing={editing}
            onEdit={setEditing}
            onSave={(next) => {
              live.configure(changeLines(live.setup, next));
              setEditing(null);
            }}
            onReset={live.resetCounts}
            live={live.status === "live"}
            prompt="Start the camera, then draw a line across the road to count vehicles."
            changing={live.changing}
            refused={live.changeRefused}
            total={counting?.total ?? 0}
          />
          <RegionControls
            setup={live.setup}
            draft={region}
            onDraft={setRegion}
            onSave={(next) => {
              live.configure({ ...live.setup, regions: next });
              setRegion(null);
            }}
            disabled={live.status !== "live" || live.changing || editing !== null}
            total={counting?.total ?? 0}
          />
          <SpeedControls
            setup={live.setup}
            onSave={(speed) => live.configure({ ...live.setup, speed })}
            disabled={
              live.status !== "live" || live.changing || editing !== null || region !== null
            }
            total={counting?.total ?? 0}
          />
        </section>

        <aside aria-label="Live readings" className="rounded-lg border bg-panel p-5">
          <p className="flex items-center gap-2 text-sm font-medium">
            <span
              aria-hidden="true"
              className={`size-2.5 rounded-full ${
                live.status === "live"
                  ? "bg-ok"
                  : live.status === "reconnecting" || live.status === "camera_lost"
                    ? "bg-warn"
                    : "bg-muted-foreground/50"
              }`}
            />
            <span role="status" data-testid="status">
              {STATUS_TEXT[live.status]}
            </span>
          </p>

          <Crossings traffic={live.traffic} latest={live.latest} />
          <CongestionSummary traffic={counting?.traffic ?? null} freshness={freshness} />
          <InView vehicles={visible} live={live.status === "live"} regions={regions.length} />

          <dl className="mt-5 grid gap-2 border-t pt-4 text-sm">
            <Reading label="Processed" value={live.readings?.fps} unit="FPS" digits={1} id="fps" />
            <Reading
              label="Inference time"
              value={live.readings?.inferenceMs}
              unit="ms"
              id="inference"
            />
            <Reading
              label="Delay, camera to screen"
              value={live.readings?.latencyMs}
              unit="ms"
              id="latency"
            />
            <Reading label="Camera frames skipped" value={live.readings?.skipped} id="skipped" />
          </dl>
          {live.readings && live.readings.fps < (lines.length ? 9.5 : 4.5) && (
            <p className="mt-3 text-sm text-warn-text" data-testid="slow-warning">
              {lines.length
                ? "Under 10 FPS, counts may be unreliable because fast vehicles can be missed."
                : "Under 5 FPS, vehicle IDs may change often."}{" "}
              {slowAdvice(live.readings, settings.maxFps)}
            </p>
          )}

          <div className="mt-5 border-t pt-4">
            <div className="mb-3 flex justify-between text-sm">
              <span id="confidence-label">Show vehicles above</span>
              <output className="tabular-nums">{Math.round(confidence * 100)}%</output>
            </div>
            <Slider
              aria-labelledby="confidence-label"
              min={MIN_CONFIDENCE}
              max={MAX_CONFIDENCE}
              step={0.05}
              value={[confidence]}
              onValueChange={(value) =>
                setConfidence(clampConfidence(Array.isArray(value) ? value[0] : Number(value)))
              }
            />
          </div>
        </aside>

        <TrafficConditions
          traffic={counting?.traffic ?? null}
          freshness={freshness}
          alerts={live.alerts}
          onAlerts={live.configureAlerts}
          disabled={(running && live.status !== "live") || live.changing}
        />
        <TrafficCounts
          counting={counting}
          phase={
            live.status === "live" ? "live" : running ? "waiting" : live.traffic ? "ended" : "idle"
          }
        />
      </main>
    </div>
  );
}

function CameraSelect({
  cameras,
  value,
  onChange,
}: {
  cameras: { id: string; label: string }[];
  value: string;
  onChange(camera: string): void;
}) {
  if (cameras.length === 1) return null; // nothing to choose
  return (
    <Field id="camera" label="Camera">
      <NativeSelect
        id="camera"
        className="max-w-56 [&_select]:h-11"
        value={value}
        onChange={(event) => onChange(event.target.value)}
      >
        <NativeSelectOption value="environment">Rear camera</NativeSelectOption>
        <NativeSelectOption value="user">Front camera</NativeSelectOption>
        {cameras.map((camera) => (
          <NativeSelectOption key={camera.id} value={camera.id}>
            {camera.label}
          </NativeSelectOption>
        ))}
      </NativeSelect>
    </Field>
  );
}
