"use client";

import { memo, useState } from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { fetchModel, fetchReady } from "@/lib/api";
import { axisTop, byClass, byDirection, directionNames } from "@/lib/counting";
import type { CountingState, Minute, VehicleClass } from "@/lib/protocol";
import { Key } from "./line-controls";

export const PLURAL: Record<VehicleClass, string> = {
  car: "Cars",
  truck: "Trucks",
  bus: "Buses",
  motorcycle: "Motorcycles",
  bicycle: "Bicycles",
  three_wheeler: "Three-wheelers",
  van: "Vans",
};

const SHOWN_MINUTES = 30;

/** Full-width charts. Only drawn from crossings that the server confirmed. */
export const TrafficCounts = memo(function TrafficCounts({
  counting,
  phase,
  notice: given,
}: {
  counting: CountingState | null;
  phase: "idle" | "waiting" | "live" | "ended";
  /** Replaces the usual sentence about a live session. */
  notice?: string | null;
}) {
  const names = directionNames(counting?.lines ?? []);
  const model = useQuery({ queryKey: ["model"], queryFn: fetchModel });
  const ready = useQuery({ queryKey: ["ready"], queryFn: fetchReady, refetchInterval: 30_000 });
  const notice =
    given !== undefined
      ? given
      : phase === "waiting"
        ? counting
          ? "Not receiving video right now. These counts are from before the interruption."
          : "Waiting for the first results."
        : phase === "ended"
          ? "The session has ended. These are its final counts, and they disappear when you start again or close the page."
          : null;

  return (
    <section aria-labelledby="counts-heading" className="border-t pt-6 lg:col-span-2">
      <h2 id="counts-heading" className="text-lg font-semibold tracking-tight">
        Traffic counts
      </h2>
      {notice && (
        <p className="mt-1 text-sm text-warn-text" data-testid="counts-notice">
          {notice}
        </p>
      )}
      {!counting || counting.lines.length === 0 ? (
        <p className="mt-2 max-w-prose text-sm text-muted-foreground" data-testid="counts-empty">
          Charts appear here once a counting line is set. They show only vehicles that crossed it.
        </p>
      ) : (
        <>
          <div className="mt-5 grid gap-x-10 gap-y-8 md:grid-cols-2 xl:grid-cols-[1fr_1fr_1.6fr]">
            <Bars
              title="Crossings by vehicle type"
              rows={byClass(counting, model.data?.classes).map(({ kind, count }) => ({
                key: kind,
                count,
                color: "bg-muted-foreground",
                label: (
                  <>
                    <span
                      aria-hidden="true"
                      data-class={kind}
                      className="class-swatch size-3 rounded-xs"
                    />
                    {PLURAL[kind]}
                  </>
                ),
              }))}
              note={
                counting.uncertain_types > 0
                  ? `The type was unclear for ${counting.uncertain_types} of ${counting.total}. The crossing itself still counts.`
                  : undefined
              }
            />
            <Bars
              title="Crossings by direction"
              rows={(["forward", "reverse"] as const).map((direction) => ({
                key: direction,
                count: byDirection(counting)[direction],
                color: direction === "forward" ? "bg-dir-a" : "bg-dir-b",
                label: names[direction],
              }))}
              note={
                counting.flow.by_direction
                  ? `Flow: ${names.forward} ${Math.round(counting.flow.by_direction.forward)} per hour, ${names.reverse} ${Math.round(counting.flow.by_direction.reverse)} per hour.`
                  : undefined
              }
            />
            <Volume minutes={counting.minutes} names={names} />
          </div>
          {counting.lines.length > 1 && <ByLine counting={counting} />}
        </>
      )}
      <p className="mt-6 max-w-prose text-sm text-muted-foreground">
        {ready.data?.history === "available" ? (
          <>
            Counts are saved every few seconds, without pictures. See{" "}
            <Link href="/history" className="underline underline-offset-4">
              History
            </Link>
            .
          </>
        ) : (
          "Counts exist only in the server's memory for this session. A server restart loses them."
        )}{" "}
        Counting has been tried on only five short road clips, so its accuracy on other roads is not
        known.
      </p>
    </section>
  );
});

interface BarRow {
  key: string;
  label: React.ReactNode;
  count: number;
  color: string;
}

/** A list with bars, so the values are readable without the picture. */
export function Bars({ title, rows, note }: { title: string; rows: BarRow[]; note?: string }) {
  const largest = Math.max(1, ...rows.map((row) => row.count));
  const total = rows.reduce((sum, row) => sum + row.count, 0);
  return (
    <div>
      <h3 className="text-sm font-medium">{title}</h3>
      <ul className="mt-3 grid gap-2.5 text-sm">
        {rows.map((row) => (
          <li
            key={row.key}
            data-testid={`bar-${row.key}`}
            title={
              total
                ? `${row.count} of ${total}, ${Math.round((row.count / total) * 100)}%`
                : undefined
            }
          >
            <span className="flex items-center gap-2">
              {row.label}
              <span className="ml-auto font-medium tabular-nums" data-count>
                {row.count}
              </span>
            </span>
            <span aria-hidden="true" className="mt-1 block h-2 border-l">
              <span
                className={`block h-full rounded-r-[4px] ${row.color}`}
                style={{ width: `${(row.count / largest) * 100}%` }}
              />
            </span>
          </li>
        ))}
      </ul>
      {note && <p className="mt-3 text-sm text-muted-foreground">{note}</p>}
    </div>
  );
}

function Volume({
  minutes,
  names,
}: {
  minutes: Minute[];
  names: { forward: string; reverse: string };
}) {
  const [active, setActive] = useState<number | null>(null);
  const last = minutes.at(-1)?.minute ?? 0;
  const first = Math.max(0, last - SHOWN_MINUTES + 1);
  const slots = Array.from({ length: Math.max(10, last - first + 1) }, (_, i) => first + i);
  const known = new Map(minutes.map((minute) => [minute.minute, minute]));
  const top = axisTop(
    Math.max(0, ...slots.map((n) => (known.get(n)?.forward ?? 0) + (known.get(n)?.reverse ?? 0))),
  );
  const shown = active === null ? null : known.get(active);
  const tick = (n: number) => (n - first) % (slots.length > 15 ? 5 : 3) === 0;

  return (
    <div className="min-w-0 md:col-span-2 xl:col-span-1">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <h3 className="text-sm font-medium">Crossings per minute</h3>
        <span className="flex flex-wrap gap-x-3 text-sm text-muted-foreground">
          <Key color="bg-dir-a">{names.forward}</Key>
          <Key color="bg-dir-b">{names.reverse}</Key>
        </span>
      </div>
      <div className="mt-3 flex gap-2 text-xs text-muted-foreground" aria-hidden="true">
        <div className="flex h-36 flex-col justify-between text-right tabular-nums">
          {[top, top / 2, 0].map((value) => (
            <span key={value} className="-my-2">
              {value}
            </span>
          ))}
        </div>
        <div className="min-w-0 flex-1">
          <div
            data-testid="volume"
            className="relative flex h-36"
            onPointerLeave={() => setActive(null)}
          >
            {[0, 50, 100].map((y) => (
              <span
                key={y}
                className="pointer-events-none absolute inset-x-0 border-t"
                style={{ top: `${y}%` }}
              />
            ))}
            {slots.map((n) => {
              const minute = known.get(n);
              return (
                <div
                  key={n}
                  data-minute={n}
                  className={`relative flex flex-1 flex-col items-center justify-end gap-0.5 ${active === n ? "bg-muted" : ""}`}
                  onPointerEnter={() => setActive(n)}
                  onPointerDown={() => setActive(n)}
                >
                  {minute?.reverse ? (
                    <Block share={minute.reverse / top} color="bg-dir-b" top />
                  ) : null}
                  {minute?.forward ? (
                    <Block share={minute.forward / top} color="bg-dir-a" top={!minute.reverse} />
                  ) : null}
                </div>
              );
            })}
          </div>
          <div className="mt-1 flex">
            {slots.map((n) => (
              <span key={n} className="flex-1 text-center tabular-nums">
                {tick(n) ? n + 1 : ""}
              </span>
            ))}
          </div>
        </div>
      </div>
      <p className="mt-1 min-h-10 text-sm text-muted-foreground" data-testid="volume-detail">
        {active === null
          ? "Minutes since counting began. The latest minute is still filling."
          : shown
            ? `Minute ${active + 1}: ${names.forward} ${shown.forward}, ${names.reverse} ${shown.reverse}, from ${Math.round(shown.observed_ms / 1000)} s of video.`
            : `Minute ${active + 1}: no video was analysed.`}
      </p>
      <details className="mt-1 text-sm">
        <summary className="cursor-pointer rounded-sm py-1 underline-offset-4 hover:underline">
          Show as a table
        </summary>
        <div
          className="mt-2 max-h-56 overflow-auto"
          tabIndex={0}
          role="group"
          aria-label="Crossings per minute"
        >
          <table className="w-full text-left tabular-nums">
            <thead className="text-muted-foreground">
              <tr>
                <th className="py-1 font-medium">Minute</th>
                <th className="py-1 text-right font-medium">{names.forward}</th>
                <th className="py-1 text-right font-medium">{names.reverse}</th>
                <th className="py-1 text-right font-medium">Video</th>
              </tr>
            </thead>
            <tbody>
              {minutes.toReversed().map((minute) => (
                <tr key={minute.minute} className="border-t">
                  <td className="py-1">{minute.minute + 1}</td>
                  <td className="py-1 text-right">{minute.forward}</td>
                  <td className="py-1 text-right">{minute.reverse}</td>
                  <td className="py-1 text-right">{Math.round(minute.observed_ms / 1000)} s</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </div>
  );
}

function Block({ share, color, top }: { share: number; color: string; top: boolean }) {
  return (
    <span
      className={`w-[70%] max-w-6 shrink-0 ${color} ${top ? "rounded-t-[4px]" : ""}`}
      // The gap between two blocks comes out of the lower one's height.
      style={{ height: `calc(${share * 100}% - ${top ? 0 : 2}px)` }}
    />
  );
}

function ByLine({ counting }: { counting: CountingState }) {
  const count = (line: number, direction: string) =>
    counting.totals
      .filter((row) => row.line === line && row.direction === direction)
      .reduce((sum, row) => sum + row.count, 0);
  return (
    <div className="mt-8 max-w-2xl text-sm">
      <h3 className="font-medium">Crossings by line</h3>
      <p className="mt-1 text-muted-foreground">
        Totals add all lines together, so a vehicle that crosses two lines is counted twice.
      </p>
      <ul className="mt-2 divide-y">
        {counting.lines.map((line, index) => (
          <li key={index} className="flex flex-wrap gap-x-6 gap-y-1 py-2 tabular-nums">
            <span className="mr-auto font-medium">{line.name}</span>
            <Key color="bg-dir-a">
              {line.forward_name} {count(index, "forward")}
            </Key>
            <Key color="bg-dir-b">
              {line.reverse_name} {count(index, "reverse")}
            </Key>
          </li>
        ))}
      </ul>
    </div>
  );
}
