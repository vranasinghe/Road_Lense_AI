"use client";

import { useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { CameraIcon, SquareIcon, TriangleAlertIcon, VideoIcon } from "lucide-react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { Slider } from "@/components/ui/slider";
import {
  NO_SETUP,
  useLiveSession,
  type LiveSettings,
  type LiveStatus,
  type Traffic,
} from "@/hooks/use-live-session";
import { fetchModel } from "@/lib/api";
import { byDirection, directionNames, formatDuration } from "@/lib/counting";
import {
  clampConfidence,
  MAX_CONFIDENCE,
  MIN_CONFIDENCE,
  VEHICLE_CLASSES,
  type Setup,
  type Vehicle,
} from "@/lib/protocol";
import { Key, LineControls, type Editing } from "./line-controls";
import { LineEditor, LineOverlay } from "./line-overlay";
import { RegionControls, type RegionDraft } from "./region-controls";
import { RegionEditor, RegionOverlay } from "./region-overlay";
import { PLURAL, TrafficCounts } from "./traffic-counts";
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
  const live = useLiveSession(videoRef);
  const [settings, setSettings] = useState<LiveSettings>({
    camera: "environment",
    height: 720,
    imageSize: 640,
  });
  const [confidence, setConfidence] = useState(0.25);
  const model = useQuery({ queryKey: ["model"], queryFn: fetchModel, refetchInterval: 15_000 });

  const [editing, setEditing] = useState<Editing | null>(null);
  const [region, setRegion] = useState<RegionDraft | null>(null);

  const running = live.status !== "idle";
  const counting = live.traffic?.counting ?? null;
  const { lines, regions } = live.setup;
  const visible = live.vehicles.filter((vehicle) => vehicle.confidence >= confidence);
  const ratio = live.videoSize ? live.videoSize.width / live.videoSize.height : 16 / 9;

  const start = (next: LiveSettings, setup: Setup) => {
    setEditing(null);
    setRegion(null);
    void live.start(next, setup);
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
      <header className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1 py-4">
        <h1 className="text-lg font-semibold tracking-tight">RoadLens live monitor</h1>
        <p className="text-sm text-muted-foreground" data-testid="model-status">
          {model.data
            ? `${model.data.name} on ${model.data.device.startsWith("cuda") ? "GPU" : "CPU"}, accuracy not yet evaluated`
            : model.isError
              ? "Analysis server unavailable"
              : "Checking analysis server"}
        </p>
      </header>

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
          </div>
          {running && (
            <p className="mt-2 text-sm text-muted-foreground">
              Stop to change the resolution or detail.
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
              live.configure({ lines: next, regions });
              setEditing(null);
            }}
            onReset={live.resetCounts}
            live={live.status === "live"}
            changing={live.changing}
            refused={live.changeRefused}
            total={counting?.total ?? 0}
          />
          <RegionControls
            setup={live.setup}
            draft={region}
            onDraft={setRegion}
            onSave={(next) => {
              live.configure({ lines, regions: next });
              setRegion(null);
            }}
            disabled={live.status !== "live" || live.changing || editing !== null}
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
          {live.readings && live.readings.fps < (lines.length ? 10 : 5) && (
            <p className="mt-3 text-sm text-warn-text" data-testid="slow-warning">
              {lines.length
                ? "Under 10 FPS, counts may be unreliable because fast vehicles can be missed."
                : "Under 5 FPS, vehicle IDs may change often."}{" "}
              Try a lower analysis detail.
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

function Crossings({
  traffic,
  latest,
}: {
  traffic: Traffic | null;
  latest: ReturnType<typeof useLiveSession>["latest"];
}) {
  const counting = traffic?.counting.lines.length ? traffic.counting : null;
  const names = directionNames(counting?.lines ?? []);
  const sides = counting && byDirection(counting);
  const perMinute = counting?.rate.per_minute ?? null;
  const perHour = counting?.flow.value ?? null;
  const row = (label: React.ReactNode, id: string, value: React.ReactNode) => (
    <div className="flex items-baseline justify-between gap-4">
      <dt className="min-w-0 text-muted-foreground">{label}</dt>
      <dd className="shrink-0 font-medium tabular-nums" data-testid={id}>
        {value}
      </dd>
    </div>
  );
  return (
    <section className="mt-5" aria-label="Line crossings">
      <div className="flex items-baseline justify-between gap-4">
        <h2 className="font-medium">Crossed the line</h2>
        <span className="text-3xl font-semibold tabular-nums" data-testid="total">
          {counting ? counting.total : "–"}
        </span>
      </div>
      <p className="mt-1 text-sm text-muted-foreground">
        {counting
          ? "Added up since counting began. Each tracked vehicle counts once per line."
          : "Not counting. Draw a line on the video first."}
      </p>
      <dl className="mt-3 grid gap-1.5 text-sm">
        {row(<Key color="bg-dir-a">{names.forward}</Key>, "forward", sides?.forward ?? "–")}
        {row(<Key color="bg-dir-b">{names.reverse}</Key>, "reverse", sides?.reverse ?? "–")}
        {row(
          "Last 60 s",
          "rate",
          !counting
            ? "–"
            : perMinute === null
              ? "After 60 s"
              : `${perMinute.toFixed(1)} per minute`,
        )}
        {row(
          perHour === null ? "Flow" : `Flow, last ${formatDuration(counting!.flow.window_ms)}`,
          "flow",
          !counting ? "–" : perHour === null ? "After 60 s" : `${Math.round(perHour)} per hour`,
        )}
        {row(
          "Latest",
          "latest",
          latest && counting
            ? `${latest.vehicle_class}, ${latest.direction === "forward" ? "A" : "B"}`
            : "–",
        )}
        {row("Session time", "session-time", traffic ? formatDuration(traffic.durationMs) : "–")}
        {row("Time counted", "observed", counting ? formatDuration(counting.observed_ms) : "–")}
      </dl>
    </section>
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
  const known = cameras.some((camera) => camera.id === value);
  return (
    <Field id="camera" label="Camera">
      <NativeSelect
        id="camera"
        className="max-w-56 [&_select]:h-11"
        value={value}
        onChange={(event) => onChange(event.target.value)}
      >
        {!known && <NativeSelectOption value="environment">Rear camera</NativeSelectOption>}
        {!known && <NativeSelectOption value="user">Front camera</NativeSelectOption>}
        {cameras.map((camera) => (
          <NativeSelectOption key={camera.id} value={camera.id}>
            {camera.label}
          </NativeSelectOption>
        ))}
      </NativeSelect>
    </Field>
  );
}

function Field({ id, label, children }: { id: string; label: string; children: React.ReactNode }) {
  return (
    <div className="grid gap-1.5">
      <Label htmlFor={id}>{label}</Label>
      {children}
    </div>
  );
}

function InView({
  vehicles,
  live,
  regions,
}: {
  vehicles: Vehicle[];
  live: boolean;
  regions: number;
}) {
  return (
    <section className="mt-5 border-t pt-4" aria-label="Vehicles in view now">
      <div className="flex items-baseline justify-between gap-4">
        <h2 className="font-medium">In view now</h2>
        <span className="text-3xl font-semibold tabular-nums" data-testid="in-view">
          {live ? vehicles.length : "–"}
        </span>
      </div>
      <p className="mt-1 text-sm text-muted-foreground">
        Vehicles in the current frame only. This is not a traffic count.
      </p>
      {regions > 0 && (
        <p className="mt-2 flex items-baseline justify-between gap-4 text-sm font-medium">
          {regions > 1 ? "Inside the regions" : "Inside the region"}
          <span className="tabular-nums" data-testid="in-region">
            {live ? vehicles.filter((vehicle) => vehicle.in_region).length : "–"}
          </span>
        </p>
      )}
      <ul className="mt-3 grid gap-1.5 text-sm">
        {VEHICLE_CLASSES.map((kind) => (
          <li key={kind} className="flex items-center gap-2">
            <span aria-hidden="true" data-class={kind} className="class-swatch size-3 rounded-xs" />
            {PLURAL[kind]}
            <span className="ml-auto tabular-nums">
              {live ? vehicles.filter((vehicle) => vehicle.class === kind).length : "–"}
            </span>
          </li>
        ))}
      </ul>
      <details className="mt-3 text-sm">
        <summary className="cursor-pointer rounded-sm py-1 underline-offset-4 hover:underline">
          List vehicles
        </summary>
        <div
          className="mt-2 max-h-56 overflow-auto"
          tabIndex={0}
          role="group"
          aria-label="Vehicles"
        >
          <table className="w-full text-left tabular-nums">
            <thead className="text-muted-foreground">
              <tr>
                <th className="py-1 font-medium">Temporary ID</th>
                <th className="py-1 font-medium">Type</th>
                <th className="py-1 text-right font-medium">Confidence</th>
              </tr>
            </thead>
            <tbody>
              {vehicles.map((vehicle) => (
                <tr key={vehicle.id} className="border-t">
                  <td className="py-1">#{vehicle.id}</td>
                  <td className="py-1">{vehicle.class}</td>
                  <td className="py-1 text-right">{Math.round(vehicle.confidence * 100)}%</td>
                </tr>
              ))}
              {vehicles.length === 0 && (
                <tr>
                  <td colSpan={3} className="py-2 text-muted-foreground">
                    No vehicles in view.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </details>
    </section>
  );
}

function Reading({
  label,
  value,
  unit,
  digits = 0,
  id,
}: {
  label: string;
  value: number | undefined;
  unit?: string;
  digits?: number;
  id: string;
}) {
  return (
    <div className="flex items-baseline justify-between gap-4">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="font-medium tabular-nums" data-testid={id}>
        {value === undefined ? "–" : `${value.toFixed(digits)}${unit ? ` ${unit}` : ""}`}
      </dd>
    </div>
  );
}
