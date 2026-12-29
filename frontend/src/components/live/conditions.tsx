"use client";

import { memo } from "react";
import { BellIcon, CircleAlertIcon } from "lucide-react";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import {
  CONFIRM_SECONDS,
  FACTOR_TEXT,
  issueText,
  LEVEL_TEXT,
  LEVELS,
  motion,
  OPTIONAL_ISSUES,
  percent,
  reasonText,
} from "@/lib/conditions";
import { formatDuration } from "@/lib/counting";
import type { AlertSettings, Conditions, Level, TrafficAlert } from "@/lib/protocol";
import { Field } from "./readings";

/** none: nothing yet. stale: the road may look different by now. final: the session is over. */
export type Freshness = "none" | "current" | "stale" | "final";

const COLOR: Record<Level, string> = {
  free_flow: "bg-ok",
  light: "bg-ok",
  moderate: "bg-warn",
  heavy: "bg-destructive",
  severe: "bg-destructive",
};

export const activeAlert = (traffic: Conditions | null): TrafficAlert | null => {
  const last = traffic?.alerts.items.at(-1);
  return last && last.ended_ms === null ? last : null;
};

/** One polite announcement for each alert, however long it lasts. */
export function AlertNotice({ traffic, live }: { traffic: Conditions | null; live: boolean }) {
  const alert = live ? activeAlert(traffic) : null;
  return (
    <div role="status" data-testid="congestion-alert" className={alert ? "mt-4" : ""}>
      {alert && (
        <p
          key={alert.alert_id}
          className="flex items-start gap-2 rounded-lg border border-destructive/50 bg-panel p-3 text-sm"
        >
          <BellIcon className="mt-0.5 size-4 shrink-0 text-destructive" aria-hidden="true" />
          <span>
            <span className="font-medium">Congestion alert: {LEVEL_TEXT[alert.peak]}.</span> It
            began {formatDuration(alert.began_ms)} into the session. This is an estimate from the
            picture.
          </span>
        </p>
      )}
    </div>
  );
}

export function CongestionSummary({
  traffic,
  freshness,
}: {
  traffic: Conditions | null;
  freshness: Freshness;
}) {
  const level = traffic?.congestion.level;
  const known = level && level !== "insufficient_data" && freshness !== "none";
  return (
    <section className="mt-5 border-t pt-4" aria-label="Congestion">
      <div className="flex items-baseline justify-between gap-4">
        <h2 className="font-medium">Congestion</h2>
        <span className="text-xl font-semibold" data-testid="congestion-short">
          {known && freshness !== "stale" ? LEVEL_TEXT[level] : "–"}
        </span>
      </div>
      <p className="mt-1 text-sm text-muted-foreground">
        {freshness === "stale"
          ? "Out of date: no new results."
          : known
            ? "An untested estimate. See Traffic conditions for how it was made."
            : traffic && freshness !== "none"
              ? reasonText(traffic.congestion.reason)
              : "Needs a region around the road."}
      </p>
    </section>
  );
}

export const TrafficConditions = memo(function TrafficConditions({
  traffic,
  freshness,
  alerts,
  onAlerts,
  disabled,
  upload = false,
}: {
  traffic: Conditions | null;
  freshness: Freshness;
  alerts: AlertSettings;
  onAlerts(settings: AlertSettings): void;
  disabled: boolean;
  upload?: boolean;
}) {
  const shown = freshness === "none" ? null : traffic;
  const problems = shown?.quality.issues.filter((code) => !OPTIONAL_ISSUES.includes(code)) ?? [];
  return (
    <section aria-labelledby="conditions-heading" className="border-t pt-6 lg:col-span-2">
      <h2 id="conditions-heading" className="text-lg font-semibold tracking-tight">
        Traffic conditions
      </h2>
      {freshness === "stale" && (
        <p className="mt-1 text-sm text-warn-text" data-testid="conditions-notice">
          No new results right now. These figures are from before and may no longer be true.
        </p>
      )}
      {freshness === "final" && (
        <p className="mt-1 text-sm text-warn-text" data-testid="conditions-notice">
          {upload
            ? "These figures describe the end of the video. Alerts cover all of it."
            : "The session has ended. These figures are its last ones."}
        </p>
      )}
      {problems.length > 0 && (
        <ul className="mt-3 grid gap-1.5 text-sm" data-testid="quality" aria-label="Data quality">
          {problems.map((code) => (
            <li key={code} className="flex items-start gap-2" data-issue={code}>
              <CircleAlertIcon
                className="mt-0.5 size-4 shrink-0 text-warn-text"
                aria-hidden="true"
              />
              {issueText(code)}
            </li>
          ))}
        </ul>
      )}
      <div
        className={`mt-5 grid gap-x-10 gap-y-8 md:grid-cols-2 xl:grid-cols-[1.3fr_1fr_1fr] ${freshness === "stale" ? "opacity-60" : ""}`}
      >
        <Congestion traffic={shown} />
        <Measurements traffic={shown} />
        <div>
          <Speed traffic={shown} />
          <Alerts
            traffic={shown}
            settings={alerts}
            onChange={onAlerts}
            disabled={disabled}
            upload={upload}
          />
        </div>
      </div>
      <p className="mt-6 max-w-prose text-sm text-muted-foreground">
        The congestion level is a rule-based estimate. It has not been checked against labelled
        traffic, so its accuracy is unknown. Tall or near vehicles hide others and make the region
        look fuller than the road is.
      </p>
    </section>
  );
});

function Congestion({ traffic }: { traffic: Conditions | null }) {
  const found = traffic?.congestion;
  const level = found && found.level !== "insufficient_data" ? found.level : null;
  const reached = level ? LEVELS.indexOf(level) : -1;
  return (
    <div>
      <h3 className="text-sm font-medium">Congestion</h3>
      <p className="mt-2 text-2xl font-semibold" data-testid="congestion-level">
        {level ? LEVEL_TEXT[level] : found ? "Insufficient data" : "–"}
      </p>
      <div aria-hidden="true" className="mt-2 flex gap-0.5">
        {LEVELS.map((step, i) => (
          <span
            key={step}
            className={`h-2 flex-1 rounded-xs ${level && i <= reached ? COLOR[level] : "bg-muted"}`}
          />
        ))}
      </div>
      <p className="mt-2 text-sm text-muted-foreground" data-testid="congestion-detail">
        {level && found && found.score !== null
          ? `Score ${Math.round(found.score)} of 100, from the last ${formatDuration(found.observed_ms)} of video.`
          : found
            ? reasonText(found.reason)
            : "Start with a region around the road to get an estimate."}
      </p>
      {found && level && (
        <>
          <h4 className="mt-4 text-sm font-medium">What the score is made of</h4>
          <ul className="mt-2 grid gap-2.5 text-sm">
            {found.factors.map((factor) => (
              <li key={factor.name} data-testid={`factor-${factor.name}`}>
                <span className="flex items-baseline justify-between gap-4">
                  <span>{FACTOR_TEXT[factor.name]}</span>
                  <span className="shrink-0 font-medium tabular-nums">
                    {Math.round(factor.points)} of {Math.round(factor.weight * 100)}
                  </span>
                </span>
                <span aria-hidden="true" className="mt-1 block h-2 border-l">
                  <span
                    className="block h-full rounded-r-[4px] bg-muted-foreground"
                    style={{ width: `${factor.weight ? factor.points / factor.weight : 0}%` }}
                  />
                </span>
                <span className="text-muted-foreground">
                  {factor.value === null
                    ? "No vehicle to measure"
                    : factor.name === "relative_motion"
                      ? `Average ${motion(factor.value)}`
                      : `Average ${percent(factor.value)}`}
                </span>
              </li>
            ))}
          </ul>
          {found.support !== null && found.support < 0.995 && (
            <p className="mt-3 text-sm text-muted-foreground" data-testid="support">
              Few vehicles were in the region, so standing and slow ones count for{" "}
              {percent(found.support)}.
            </p>
          )}
        </>
      )}
    </div>
  );
}

function Measurements({ traffic }: { traffic: Conditions | null }) {
  const now = traffic?.now;
  const rows: [string, string, string][] = [
    ["Vehicles in the region", "region-vehicles", now ? String(now.vehicles) : "–"],
    ["Region covered by vehicles", "occupancy", now ? percent(now.occupancy) : "–"],
    ["Standing still", "stopped", now ? `${now.stopped} of ${now.measured} judged` : "–"],
    [
      "Average movement",
      "motion",
      typeof now?.relative_motion === "number" ? `${now.relative_motion.toFixed(1)} sizes/s` : "–",
    ],
    ["Time in the region now, median", "dwell", time(traffic?.dwell.current_median_ms)],
    ["Time in the region, finished", "dwell-done", time(traffic?.dwell.completed_median_ms)],
    [
      "Longest standing queue",
      "queue",
      !now ? "–" : traffic?.queue.vehicles ? `${traffic.queue.vehicles} vehicles` : "None",
    ],
  ];
  return (
    <div>
      <h3 className="text-sm font-medium">Measured in the picture</h3>
      <dl className="mt-2 grid gap-1.5 text-sm">
        {rows.map(([label, id, value]) => (
          <div key={id} className="flex items-baseline justify-between gap-4">
            <dt className="min-w-0 text-muted-foreground">{label}</dt>
            <dd className="shrink-0 font-medium tabular-nums" data-testid={id}>
              {value}
            </dd>
          </div>
        ))}
      </dl>
      <p className="mt-3 text-sm text-muted-foreground">
        These are not road measurements. Movement is compared with each vehicle&apos;s own size on
        screen, not with metres. Hidden vehicles are missing.
      </p>
    </div>
  );
}

const time = (ms: number | null | undefined) =>
  typeof ms === "number" ? `${(ms / 1000).toFixed(1)} s` : "–";

function Speed({ traffic }: { traffic: Conditions | null }) {
  const speed = traffic?.speed;
  const rejected = speed ? speed.rejected_timing + speed.rejected_implausible : 0;
  return (
    <div>
      <h3 className="text-sm font-medium">Average speed</h3>
      <p className="mt-2 text-2xl font-semibold tabular-nums" data-testid="speed">
        {typeof speed?.average_kmh === "number"
          ? `${Math.round(speed.average_kmh)} km/h`
          : "Unavailable"}
      </p>
      <p className="mt-1 text-sm text-muted-foreground" data-testid="speed-detail">
        {typeof speed?.average_kmh === "number"
          ? `Untested estimate from ${speed.vehicles} vehicles in the last 5 minutes, over the ${speed.calibration?.distance_m} m you entered.`
          : reasonText(speed ? speed.reason : "not_calibrated")}
        {rejected > 0 && ` ${rejected} left out as unreliable.`}
      </p>
    </div>
  );
}

const END_TEXT: Record<string, string> = {
  recovered: "traffic recovered",
  data_lost: "no longer measurable",
  settings_changed: "settings changed",
};

function Alerts({
  traffic,
  settings,
  onChange,
  disabled,
  upload,
}: {
  traffic: Conditions | null;
  settings: AlertSettings;
  onChange(settings: AlertSettings): void;
  disabled: boolean;
  upload: boolean;
}) {
  const items = traffic?.alerts.items ?? [];
  const seconds = [...new Set([...CONFIRM_SECONDS, settings.confirm_s])].sort((a, b) => a - b);
  return (
    <div className="mt-6">
      <h3 className="text-sm font-medium">Congestion alerts</h3>
      <div className="mt-3 flex flex-wrap gap-4">
        <Field id="alert-level" label="Alert from">
          <NativeSelect
            id="alert-level"
            className="[&_select]:h-11"
            value={settings.level ?? "off"}
            disabled={disabled}
            onChange={({ target }) =>
              onChange({
                ...settings,
                level: target.value === "off" ? null : (target.value as AlertSettings["level"]),
              })
            }
          >
            <NativeSelectOption value="off">Off</NativeSelectOption>
            {LEVELS.slice(1).map((level) => (
              <NativeSelectOption key={level} value={level}>
                {LEVEL_TEXT[level]}
              </NativeSelectOption>
            ))}
          </NativeSelect>
        </Field>
        <Field id="alert-confirm" label="When it lasts">
          <NativeSelect
            id="alert-confirm"
            className="[&_select]:h-11"
            value={settings.confirm_s}
            disabled={disabled || settings.level === null}
            onChange={({ target }) => onChange({ ...settings, confirm_s: Number(target.value) })}
          >
            {seconds.map((value) => (
              <NativeSelectOption key={value} value={value}>
                {value < 60 ? `${value} seconds` : `${value / 60} min`}
              </NativeSelectOption>
            ))}
          </NativeSelect>
        </Field>
      </div>
      {items.length === 0 ? (
        <p className="mt-3 text-sm text-muted-foreground" data-testid="no-alerts">
          No alerts. They appear only here and are not sent anywhere.
        </p>
      ) : (
        <ol className="mt-3 grid gap-1.5 text-sm" aria-label="Alerts, newest first">
          {items.toReversed().map((alert) => (
            <li key={alert.alert_id} data-testid="alert-item" className="tabular-nums">
              <span className="font-medium">{LEVEL_TEXT[alert.peak]}</span>, from{" "}
              {formatDuration(alert.began_ms)}{" "}
              {alert.ended_ms === null
                ? upload
                  ? "to the end of the video"
                  : "until now"
                : `to ${formatDuration(alert.ended_ms)}${alert.end_reason ? `, ${END_TEXT[alert.end_reason] ?? ""}` : ""}`}
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}
