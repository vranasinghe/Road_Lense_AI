"use client";

import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { DownloadIcon, FlaskConicalIcon, Trash2Icon } from "lucide-react";
import { Bars, PLURAL } from "@/components/live/traffic-counts";
import { Field } from "@/components/live/readings";
import { Button } from "@/components/ui/button";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { fetchModel } from "@/lib/api";
import { issueText, LEVEL_TEXT } from "@/lib/conditions";
import { formatDuration } from "@/lib/counting";
import {
  defaultInterval,
  deleteSession,
  downloadCsv,
  fetchReport,
  formatDate,
  HistoryError,
  placeText,
  type HistorySession,
  type Interval,
  type SessionReport,
} from "@/lib/history";
import { shownTypes, type Direction } from "@/lib/protocol";
import { CongestionChart, VolumeChart } from "./series-charts";

const SOURCE_TEXT = { camera: "Live camera", upload: "Video file", sample: "Sample" } as const;
const STATUS_TEXT = {
  running: "Running now",
  completed: "Completed",
  interrupted: "Interrupted",
  cancelled: "Cancelled",
  failed: "Failed part-way",
} as const;

export function SampleBadge() {
  return (
    <span className="inline-flex items-center gap-1 rounded-md border border-warn px-1.5 py-0.5 text-xs font-medium text-warn-text">
      <FlaskConicalIcon className="size-3" aria-hidden="true" />
      Sample, invented data
    </span>
  );
}

export function SessionDetails({
  session,
  timezone,
  onDeleted,
}: {
  session: HistorySession;
  timezone: string;
  onDeleted: () => void;
}) {
  const [chosen, setChosen] = useState<Interval | null>(null);
  const interval = chosen ?? defaultInterval(session.duration_ms);
  const [confirming, setConfirming] = useState(false);
  const report = useQuery({
    queryKey: ["history", session.id, interval, timezone],
    queryFn: () => fetchReport(session.id, interval, timezone),
    refetchInterval: session.status === "running" ? 10_000 : false,
    placeholderData: (previous) => previous,
  });
  const download = useMutation({ mutationFn: () => downloadCsv(session.id, interval, timezone) });
  const remove = useMutation({
    mutationFn: () => deleteSession(session.id),
    onSuccess: onDeleted,
  });
  const failure = download.error ?? remove.error;

  return (
    <section aria-labelledby="session-heading" className="min-w-0">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <h2 id="session-heading" className="text-lg font-semibold tracking-tight break-words">
          {session.name}
        </h2>
        {session.synthetic && <SampleBadge />}
      </div>
      <p className="mt-1 text-sm text-muted-foreground">
        {SOURCE_TEXT[session.source]}, {formatDate(session.started_at, timezone)},{" "}
        {formatDuration(session.duration_ms)} long. {STATUS_TEXT[session.status]}.{" "}
        {session.model_version ? `Model: ${session.model_version}.` : "No model saw this data."}
      </p>
      {session.synthetic && (
        <p className="mt-2 max-w-prose text-sm text-warn-text">
          Everything below was made up by a program to show how this page works. It is not real
          traffic.
        </p>
      )}
      {session.source === "upload" && (
        <p className="mt-2 max-w-prose text-sm text-muted-foreground">
          The file does not say when it was filmed, so times are positions in the video.
        </p>
      )}

      <div className="mt-4 flex flex-wrap items-end gap-3">
        <Field id="interval" label="Interval">
          <NativeSelect
            id="interval"
            className="[&_select]:h-11"
            value={interval}
            onChange={(event) => setChosen(event.target.value as Interval)}
          >
            <NativeSelectOption value="1m">1 minute</NativeSelectOption>
            <NativeSelectOption value="5m">5 minutes</NativeSelectOption>
            <NativeSelectOption value="1h">1 hour</NativeSelectOption>
          </NativeSelect>
        </Field>
        <Button
          variant="outline"
          className="h-11 px-4"
          disabled={download.isPending}
          onClick={() => download.mutate()}
        >
          <DownloadIcon aria-hidden="true" />
          Download CSV
        </Button>
        {confirming ? (
          <>
            <Button
              variant="destructive"
              className="h-11 px-4"
              disabled={remove.isPending}
              onClick={() => remove.mutate()}
            >
              Delete for good
            </Button>
            <Button variant="ghost" className="h-11 px-4" onClick={() => setConfirming(false)}>
              Keep it
            </Button>
          </>
        ) : (
          <Button
            variant="ghost"
            className="h-11 px-4"
            disabled={session.status === "running"}
            onClick={() => setConfirming(true)}
          >
            <Trash2Icon aria-hidden="true" />
            Delete
          </Button>
        )}
      </div>
      {failure && (
        <p role="alert" className="mt-3 text-sm text-destructive">
          {explain(failure)}
        </p>
      )}

      {report.isError ? (
        <p role="alert" className="mt-6 text-sm text-destructive">
          {explain(report.error)}
        </p>
      ) : report.data ? (
        <Report
          data={report.data}
          version={session.model_version}
          interval={interval}
          timezone={timezone}
        />
      ) : (
        <p className="mt-6 text-sm text-muted-foreground" role="status">
          Loading the session.
        </p>
      )}
    </section>
  );
}

function explain(error: Error): string {
  const fault = error instanceof HistoryError ? error.fault : null;
  if (fault === "too_long")
    return "The session is too long for this interval. Choose a longer one.";
  if (fault === "gone") return "This session no longer exists. Reload the page.";
  if (fault === "unavailable") return "The database can't be reached right now. Try again soon.";
  return "The server didn't answer properly. Try again.";
}

function Report({
  data,
  version,
  interval,
  timezone,
}: {
  data: SessionReport;
  version: string | null;
  interval: Interval;
  timezone: string;
}) {
  const { summary, classes, directions, lines, alerts } = data;
  // Which types a model knows is only certain if it is the one running now.
  const model = useQuery({ queryKey: ["model"], queryFn: fetchModel });
  const known = model.data?.version === version ? model.data?.classes : undefined;
  const single = new Set(lines.map((l) => `${l.forward_name}\n${l.reverse_name}`)).size === 1;
  const names: Record<Direction, string> = single
    ? { forward: lines[0].forward_name, reverse: lines[0].reverse_name }
    : { forward: "Direction A", reverse: "Direction B" };
  return (
    <>
      <dl className="mt-6 grid grid-cols-2 gap-x-6 gap-y-3 border-y py-4 text-sm sm:grid-cols-4">
        {(
          [
            ["Crossings", summary.crossings ?? "Not counted", "summary-crossings"],
            [
              "Average per hour",
              summary.per_hour === null ? "–" : Math.round(summary.per_hour),
              "summary-rate",
            ],
            ["Time observed", formatDuration(summary.observed_ms), "summary-observed"],
            [
              "Longest congestion level",
              summary.congestion_level ? LEVEL_TEXT[summary.congestion_level] : "No estimate",
              "summary-level",
            ],
          ] as const
        ).map(([label, value, id]) => (
          <div key={id}>
            <dt className="text-muted-foreground">{label}</dt>
            <dd className="mt-0.5 text-lg font-semibold tabular-nums" data-testid={id}>
              {value}
            </dd>
          </div>
        ))}
      </dl>
      {summary.lost_records > 0 && (
        <p className="mt-3 max-w-prose text-sm text-warn-text">
          {summary.lost_records} records could not be saved, so these figures are incomplete.
        </p>
      )}

      {data.volume.length === 0 ? (
        <p className="mt-6 text-sm text-muted-foreground" data-testid="report-empty">
          No video was analysed in this session, so there is nothing to show.
        </p>
      ) : (
        <div className="mt-6 grid gap-8">
          {classes && directions ? (
            <>
              <VolumeChart
                points={data.volume}
                names={names}
                interval={interval}
                timezone={timezone}
              />
              <div className="grid gap-x-10 gap-y-8 md:grid-cols-2">
                <Bars
                  title="Crossings by vehicle type"
                  rows={shownTypes(known, (kind) => classes[kind].count).map((kind) => ({
                    key: kind,
                    count: classes[kind].count,
                    color: "bg-muted-foreground",
                    label: PLURAL[kind],
                  }))}
                />
                <Bars
                  title="Crossings by direction"
                  rows={(["forward", "reverse"] as const).map((direction) => ({
                    key: direction,
                    count: directions[direction].count,
                    color: direction === "forward" ? "bg-dir-a" : "bg-dir-b",
                    label: names[direction],
                  }))}
                  note={
                    lines.length > 1
                      ? "All lines are added together, so a vehicle that crosses two lines counts twice."
                      : undefined
                  }
                />
              </div>
              {lines.length > 1 && <LineTable lines={lines} />}
            </>
          ) : (
            <p className="text-sm text-muted-foreground" data-testid="counts-missing">
              No counting line was set in this session, so no vehicle could be counted.
            </p>
          )}
          <CongestionChart points={data.congestion} interval={interval} timezone={timezone} />
          {alerts.length > 0 && (
            <div className="text-sm">
              <h3 className="font-medium">Congestion alerts</h3>
              <ul className="mt-2 divide-y">
                {alerts.map((alert) => (
                  <li key={`${alert.revision}:${alert.number}`} className="py-2 tabular-nums">
                    {LEVEL_TEXT[alert.peak]} from{" "}
                    {placeText({ start: alert.began_at, position_ms: alert.began_ms }, timezone)}
                    {alert.ended_ms === null
                      ? ", still going on"
                      : ` to ${placeText({ start: alert.ended_at, position_ms: alert.ended_ms }, timezone)}`}
                  </li>
                ))}
              </ul>
            </div>
          )}
          {summary.quality_flags.length > 0 && (
            <div className="text-sm">
              <h3 className="font-medium">Limits of this data</h3>
              <ul className="mt-2 grid max-w-prose gap-1 text-muted-foreground">
                {summary.quality_flags.map((flag) => (
                  <li key={flag}>For part of the time: {issueText(flag)}</li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}
    </>
  );
}

function LineTable({ lines }: { lines: SessionReport["lines"] }) {
  return (
    <div className="max-w-2xl overflow-x-auto text-sm">
      <h3 className="font-medium">Crossings by line</h3>
      <table className="mt-2 w-full text-left tabular-nums">
        <thead className="text-muted-foreground">
          <tr>
            <th className="py-1 pr-4 font-medium">Setup</th>
            <th className="py-1 pr-4 font-medium">Line</th>
            <th className="py-1 font-medium">Crossings</th>
          </tr>
        </thead>
        <tbody>
          {lines.map((line) => (
            <tr key={`${line.revision}:${line.line}`} className="border-t">
              <td className="py-1 pr-4">{line.revision}</td>
              <td className="py-1 pr-4">{line.name}</td>
              <td className="py-1">
                {line.forward_name} {line.forward}, {line.reverse_name} {line.reverse}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
