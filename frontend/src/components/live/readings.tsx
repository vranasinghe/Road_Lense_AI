import { useQuery } from "@tanstack/react-query";
import { Label } from "@/components/ui/label";
import type { Traffic } from "@/hooks/use-live-session";
import { fetchModel } from "@/lib/api";
import { byDirection, directionNames, formatDuration } from "@/lib/counting";
import {
  shownTypes,
  typeName,
  type CountingState,
  type CountingUpdate,
  type Vehicle,
  type VehicleClass,
} from "@/lib/protocol";
import { Key } from "./line-controls";
import { PLURAL } from "./traffic-counts";

export function Crossings({
  traffic,
  latest,
}: {
  traffic: Traffic | null;
  latest: CountingUpdate["events"][number] | null;
}) {
  const counting = traffic?.counting.lines.length ? traffic.counting : null;
  const names = directionNames(counting?.lines ?? []);
  const sides = counting && byDirection(counting);
  const perMinute = counting?.rate.per_minute ?? null;
  const perHour = counting?.flow.value ?? null;
  const row = (label: React.ReactNode, id: string, value: React.ReactNode) => (
    <Row label={label} id={id}>
      {value}
    </Row>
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

export function Field({
  id,
  label,
  children,
}: {
  id: string;
  label: string;
  children: React.ReactNode;
}) {
  return (
    <div className="grid gap-1.5">
      <Label htmlFor={id}>{label}</Label>
      {children}
    </div>
  );
}

export function InView({
  vehicles,
  live,
  regions,
}: {
  vehicles: Vehicle[];
  live: boolean;
  regions: number;
}) {
  const model = useQuery({ queryKey: ["model"], queryFn: fetchModel });
  const seen = (kind: VehicleClass) => vehicles.filter((vehicle) => vehicle.class === kind).length;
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
        {shownTypes(model.data?.classes, seen).map((kind) => (
          <li key={kind} className="flex items-center gap-2">
            <span aria-hidden="true" data-class={kind} className="class-swatch size-3 rounded-xs" />
            {PLURAL[kind]}
            <span className="ml-auto tabular-nums">{live ? seen(kind) : "–"}</span>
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
                  <td className="py-1">{typeName(vehicle.class)}</td>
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

/** Crossings in an uploaded video. All times are the video's own. */
export function VideoCrossings({ counting }: { counting: CountingState | null }) {
  const names = directionNames(counting?.lines ?? []);
  const sides = counting && byDirection(counting);
  const perHour = counting?.flow.value ?? null;
  return (
    <section className="mt-5" aria-label="Line crossings">
      <div className="flex items-baseline justify-between gap-4">
        <h2 className="font-medium">Crossed the line</h2>
        <span className="text-3xl font-semibold tabular-nums" data-testid="total">
          {counting ? counting.total : "–"}
        </span>
      </div>
      <p className="mt-1 text-sm text-muted-foreground">
        Each tracked vehicle counts once per line.
      </p>
      <dl className="mt-3 grid gap-1.5 text-sm">
        <Row label={<Key color="bg-dir-a">{names.forward}</Key>} id="forward">
          {sides?.forward ?? "–"}
        </Row>
        <Row label={<Key color="bg-dir-b">{names.reverse}</Key>} id="reverse">
          {sides?.reverse ?? "–"}
        </Row>
        <Row label="Flow" id="flow">
          {!counting
            ? "–"
            : perHour === null
              ? "Needs 60 s of video"
              : `${Math.round(perHour)} per hour`}
        </Row>
        <Row label="Video time counted" id="observed">
          {counting ? formatDuration(counting.observed_ms) : "–"}
        </Row>
      </dl>
    </section>
  );
}

function Row({
  label,
  id,
  children,
}: {
  label: React.ReactNode;
  id: string;
  children: React.ReactNode;
}) {
  return (
    <div className="flex items-baseline justify-between gap-4">
      <dt className="min-w-0 text-muted-foreground">{label}</dt>
      <dd className="shrink-0 font-medium tabular-nums" data-testid={id}>
        {children}
      </dd>
    </div>
  );
}

export function Reading({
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
