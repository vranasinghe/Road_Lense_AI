"use client";

import { useState } from "react";
import { Key } from "@/components/live/line-controls";
import { LEVEL_TEXT, LEVELS } from "@/lib/conditions";
import { axisTop } from "@/lib/counting";
import {
  placeText,
  volumeText,
  type CongestionPoint,
  type Interval,
  type Place,
  type VolumePoint,
} from "@/lib/history";
import type { Direction } from "@/lib/protocol";

const LENGTH = { "1m": "minute", "5m": "5 minutes", "1h": "hour" } as const;
const MISSING =
  "bg-[repeating-linear-gradient(135deg,var(--border)_0_2px,transparent_2px_6px)] forced-colors:border-x";

interface Common {
  interval: Interval;
  timezone: string;
}

export function VolumeChart({
  points,
  names,
  interval,
  timezone,
}: Common & { points: VolumePoint[]; names: Record<Direction, string> }) {
  const top = axisTop(Math.max(0, ...points.map((point) => point.crossings ?? 0)));
  const title = `Crossings per ${LENGTH[interval]}`;
  return (
    <Chart
      title={title}
      testId="history-volume"
      points={points}
      timezone={timezone}
      axis={[String(top), String(top / 2), "0"]}
      legend={
        <>
          <Key color="bg-dir-a">{names.forward}</Key>
          <Key color="bg-dir-b">{names.reverse}</Key>
          <MissingKey>Not counted</MissingKey>
        </>
      }
      missing={(point) => point.crossings === null}
      bar={(point) =>
        point.crossings ? (
          <>
            <Block share={point.reverse! / top} color="bg-dir-b" top />
            <Block share={point.forward! / top} color="bg-dir-a" top={!point.reverse} />
          </>
        ) : (
          // Measured, and nothing crossed. A gap has stripes instead.
          <span className="h-0.5 w-[70%] max-w-6 bg-muted-foreground" />
        )
      }
      describe={(point) => volumeText(point, names)}
      hint="Point at a bar for its numbers. A short line on the axis means that no vehicle crossed."
      columns={[names.forward, names.reverse, "Video"]}
      cells={(point) => [
        point.forward ?? "–",
        point.reverse ?? "–",
        point.counted_ms ? `${Math.round(point.counted_ms / 1000)} s` : "none",
      ]}
    />
  );
}

export function CongestionChart({
  points,
  interval,
  timezone,
}: Common & { points: CongestionPoint[] }) {
  if (points.every((point) => point.level === null)) {
    return (
      <div>
        <h3 className="text-sm font-medium">Congestion</h3>
        <p className="mt-2 text-sm text-muted-foreground" data-testid="congestion-empty">
          No level was estimated in this session. It needs a region around the road and enough clear
          video.
        </p>
      </div>
    );
  }
  return (
    <Chart
      title={`Congestion, longest level in each ${LENGTH[interval].replace("5 minutes", "5-minute period")}`}
      testId="history-congestion"
      points={points}
      timezone={timezone}
      axis={LEVELS.map((level) => LEVEL_TEXT[level]).toReversed()}
      legend={<MissingKey>No estimate</MissingKey>}
      missing={(point) => point.level === null}
      bar={(point) => (
        <Block share={(LEVELS.indexOf(point.level!) + 1) / LEVELS.length} color="bg-primary" top />
      )}
      describe={(point) =>
        point.level === null
          ? "no estimate"
          : `${LEVEL_TEXT[point.level]}, from ${Math.round(point.known_ms / 1000)} s`
      }
      hint="Untested estimates from the picture, not measurements."
      columns={["Level", "Known for"]}
      cells={(point) => [
        point.level ? LEVEL_TEXT[point.level] : "–",
        `${Math.round(point.known_ms / 1000)} s`,
      ]}
    />
  );
}

function MissingKey({ children }: { children: React.ReactNode }) {
  return (
    <span className="inline-flex items-center gap-1.5">
      <span aria-hidden="true" className={`size-3 shrink-0 border ${MISSING}`} />
      {children}
    </span>
  );
}

function Block({ share, color, top }: { share: number; color: string; top: boolean }) {
  if (share <= 0) return null;
  return (
    <span
      className={`w-[70%] max-w-6 shrink-0 ${color} ${top ? "rounded-t-[4px]" : ""}`}
      style={{ height: `calc(${share * 100}% - ${top ? 0 : 2}px)` }}
    />
  );
}

function Chart<P extends Place>({
  title,
  testId,
  points,
  timezone,
  axis,
  legend,
  missing,
  bar,
  describe,
  hint,
  columns,
  cells,
}: {
  title: string;
  testId: string;
  points: P[];
  timezone: string;
  axis: string[];
  legend: React.ReactNode;
  missing: (point: P) => boolean;
  bar: (point: P) => React.ReactNode;
  describe: (point: P) => string;
  hint: string;
  columns: string[];
  cells: (point: P) => (string | number)[];
}) {
  const [active, setActive] = useState<number | null>(null);
  const shown = active === null ? undefined : points[active];
  const every = Math.max(1, Math.ceil(points.length / 6));
  const place = (point: P) => placeText(point, timezone);
  const levels = axis.length > 3;
  return (
    <div className="min-w-0">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <h3 className="text-sm font-medium">{title}</h3>
        <span className="flex flex-wrap gap-x-3 text-sm text-muted-foreground">{legend}</span>
      </div>
      <div className="mt-3 flex gap-2 text-xs text-muted-foreground" aria-hidden="true">
        <div
          className={`flex h-36 flex-col text-right tabular-nums ${levels ? "" : "justify-between"}`}
        >
          {axis.map((label) => (
            <span key={label} className={levels ? "flex flex-1 items-start justify-end" : "-my-2"}>
              <span className={levels ? "-mt-2" : ""}>{label}</span>
            </span>
          ))}
        </div>
        <div className="min-w-0 flex-1 overflow-x-auto">
          <div style={{ minWidth: points.length * 3 }}>
            <div
              data-testid={testId}
              className="relative flex h-36 border-y"
              onPointerLeave={() => setActive(null)}
            >
              {points.map((point, index) => (
                <div
                  key={index}
                  data-missing={missing(point) || undefined}
                  className={`flex flex-1 flex-col items-center justify-end gap-0.5 ${missing(point) ? MISSING : ""} ${active === index ? "bg-muted" : ""}`}
                  onPointerEnter={() => setActive(index)}
                  onPointerDown={() => setActive(index)}
                >
                  {!missing(point) && bar(point)}
                </div>
              ))}
            </div>
            <div className="relative mt-1 h-4 tabular-nums">
              {points.map((point, index) =>
                index % every === 0 && index <= points.length - every / 2 ? (
                  <span
                    key={index}
                    className="absolute whitespace-nowrap"
                    style={{ left: `${(index / points.length) * 100}%` }}
                  >
                    {place(point)}
                  </span>
                ) : null,
              )}
            </div>
          </div>
        </div>
      </div>
      <p className="mt-1 min-h-10 text-sm text-muted-foreground" data-testid={`${testId}-detail`}>
        {shown ? `${place(shown)}: ${describe(shown)}.` : hint}
      </p>
      <details className="mt-1 text-sm">
        <summary className="cursor-pointer rounded-sm py-1 underline-offset-4 hover:underline">
          Show as a table
        </summary>
        <div
          className="mt-2 max-h-56 overflow-auto"
          tabIndex={0}
          role="group"
          aria-label={`${title}, as a table`}
        >
          <table className="w-full text-left tabular-nums">
            <thead className="text-muted-foreground">
              <tr>
                {["From", ...columns].map((name, index) => (
                  <th key={name} className={`py-1 font-medium ${index ? "text-right" : ""}`}>
                    {name}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {points.map((point, row) => (
                <tr key={row} className="border-t">
                  <td className="py-1">{place(point)}</td>
                  {cells(point).map((cell, column) => (
                    <td key={column} className="py-1 text-right">
                      {cell}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </div>
  );
}
