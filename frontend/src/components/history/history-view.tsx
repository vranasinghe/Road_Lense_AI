"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useInfiniteQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { DatabaseIcon } from "lucide-react";
import { AppHeader } from "@/components/app-header";
import { Field } from "@/components/live/readings";
import { Button } from "@/components/ui/button";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { formatDuration } from "@/lib/counting";
import {
  addSample,
  browserZone,
  fetchSessions,
  formatDate,
  HistoryError,
  zones,
  type Filters,
  type HistorySession,
} from "@/lib/history";
import { SampleBadge, SessionDetails } from "./session-details";

const DATE =
  "h-11 rounded-lg border border-input bg-transparent px-2.5 text-sm outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 dark:bg-input/30";

export function HistoryView() {
  // The browser's zone is unknown while the page is built on the server.
  const [filters, setFilters] = useState<Filters | null>(null);
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setFilters({ from: "", to: "", source: "", timezone: browserZone() });
  }, []);
  return (
    <div className="mx-auto flex w-full max-w-[90rem] flex-1 flex-col px-4 pb-10 sm:px-6">
      <AppHeader title="RoadLens history" />
      <main className="flex-1">
        {filters && <Sessions filters={filters} onFilters={setFilters} />}
      </main>
    </div>
  );
}

function Sessions({
  filters,
  onFilters,
}: {
  filters: Filters;
  onFilters: (filters: Filters) => void;
}) {
  const client = useQueryClient();
  const [selected, setSelected] = useState<string | null>(null);
  const backwards = Boolean(filters.from && filters.to && filters.from > filters.to);
  const list = useInfiniteQuery({
    queryKey: ["history-list", filters],
    queryFn: ({ pageParam }) => fetchSessions(filters, pageParam),
    initialPageParam: null as string | null,
    getNextPageParam: (page) => page.next_cursor,
    enabled: !backwards,
    refetchInterval: 15_000,
  });
  const refresh = () => client.invalidateQueries({ queryKey: ["history-list"] });
  const sample = useMutation({
    mutationFn: addSample,
    onSuccess: async ({ id }) => {
      await refresh();
      setSelected(id);
    },
  });
  const sessions = list.data?.pages.flatMap((page) => page.sessions) ?? [];
  const current = sessions.find(({ id }) => id === selected) ?? sessions[0];
  const filtered = Boolean(filters.from || filters.to || filters.source);
  const set = (change: Partial<Filters>) => onFilters({ ...filters, ...change });

  if (list.isError && !list.data) {
    const off = list.error instanceof HistoryError && list.error.fault === "unavailable";
    return (
      <Empty title={off ? "Saved history is not available" : "The history can't be loaded"}>
        {off
          ? "This server runs without a database, or can't reach it. Live monitoring still works, but its counts disappear when the session ends."
          : "Check that the analysis server is running. This page tries again by itself."}
      </Empty>
    );
  }

  return (
    <>
      <div className="mt-2 flex flex-wrap items-end gap-3 border-b pb-4">
        <Field id="from" label="From">
          <input
            id="from"
            type="date"
            className={DATE}
            value={filters.from}
            onChange={(event) => set({ from: event.target.value })}
          />
        </Field>
        <Field id="to" label="To">
          <input
            id="to"
            type="date"
            className={DATE}
            value={filters.to}
            onChange={(event) => set({ to: event.target.value })}
          />
        </Field>
        <Field id="source" label="Source">
          <NativeSelect
            id="source"
            className="[&_select]:h-11"
            value={filters.source}
            onChange={(event) => set({ source: event.target.value as Filters["source"] })}
          >
            <NativeSelectOption value="">All</NativeSelectOption>
            <NativeSelectOption value="camera">Live camera</NativeSelectOption>
            <NativeSelectOption value="upload">Video file</NativeSelectOption>
            <NativeSelectOption value="sample">Sample</NativeSelectOption>
          </NativeSelect>
        </Field>
        <Field id="timezone" label="Time zone">
          <NativeSelect
            id="timezone"
            className="w-56 max-w-full [&_select]:h-11"
            value={filters.timezone}
            onChange={(event) => set({ timezone: event.target.value })}
          >
            {zones().map((zone) => (
              <NativeSelectOption key={zone} value={zone}>
                {zone.replaceAll("_", " ")}
              </NativeSelectOption>
            ))}
          </NativeSelect>
        </Field>
      </div>
      {backwards ? (
        <p role="alert" className="mt-6 text-sm text-destructive">
          The first date is after the last one.
        </p>
      ) : list.isPending ? (
        <p role="status" className="mt-6 text-sm text-muted-foreground">
          Loading sessions.
        </p>
      ) : !current ? (
        filtered ? (
          <Empty title="No session matches these filters">
            Choose other dates or another source.{" "}
            <button
              type="button"
              className="underline underline-offset-4"
              onClick={() => set({ from: "", to: "", source: "" })}
            >
              Clear the filters
            </button>
          </Empty>
        ) : (
          <Empty title="No sessions yet">
            Sessions appear here a few seconds after you{" "}
            <Link href="/" className="underline underline-offset-4">
              start the camera
            </Link>{" "}
            or{" "}
            <Link href="/video" className="underline underline-offset-4">
              analyse a video
            </Link>
            . To see how this page works first, add a session with invented data.
            <Button
              variant="outline"
              className="mt-4 flex h-11 px-4"
              disabled={sample.isPending}
              onClick={() => sample.mutate()}
            >
              Add a sample session
            </Button>
            {sample.isError && (
              <span role="alert" className="mt-3 block text-destructive">
                The sample could not be added. Try again.
              </span>
            )}
          </Empty>
        )
      ) : (
        <div className="mt-6 grid items-start gap-8 lg:grid-cols-[20rem_minmax(0,1fr)]">
          <nav aria-label="Sessions">
            <ul className="grid max-h-80 gap-1 overflow-y-auto lg:max-h-none">
              {sessions.map((session) => (
                <SessionRow
                  key={session.id}
                  session={session}
                  timezone={filters.timezone}
                  current={session.id === current.id}
                  onSelect={() => setSelected(session.id)}
                />
              ))}
            </ul>
            {list.hasNextPage && (
              <Button
                variant="outline"
                className="mt-3 h-11 w-full"
                disabled={list.isFetchingNextPage}
                onClick={() => list.fetchNextPage()}
              >
                Show older sessions
              </Button>
            )}
            <p className="mt-4 text-sm text-muted-foreground">
              Only this browser can see these sessions. Each is deleted{" "}
              {list.data?.pages[0].retention_days} days after it ended.
            </p>
          </nav>
          <SessionDetails
            key={current.id}
            session={current}
            timezone={filters.timezone}
            onDeleted={() => {
              setSelected(null);
              void refresh();
            }}
          />
        </div>
      )}
    </>
  );
}

function SessionRow({
  session,
  timezone,
  current,
  onSelect,
}: {
  session: HistorySession;
  timezone: string;
  current: boolean;
  onSelect: () => void;
}) {
  return (
    <li>
      <button
        type="button"
        data-testid="session-row"
        aria-current={current || undefined}
        onClick={onSelect}
        className="grid w-full gap-0.5 rounded-lg px-3 py-2.5 text-left text-sm outline-none hover:bg-muted focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:ring-inset aria-[current=true]:bg-muted"
      >
        <span className="flex items-baseline justify-between gap-3">
          <span className="min-w-0 truncate font-medium">{session.name}</span>
          <span className="shrink-0 tabular-nums">
            {session.crossings === null ? "not counted" : `${session.crossings} crossings`}
          </span>
        </span>
        <span className="text-muted-foreground tabular-nums">
          {formatDate(session.started_at, timezone)}, {formatDuration(session.duration_ms)}
          {session.status === "running" && ", running"}
        </span>
        {session.synthetic && (
          <span className="mt-1">
            <SampleBadge />
          </span>
        )}
      </button>
    </li>
  );
}

function Empty({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="mt-10 max-w-prose" data-testid="history-empty">
      <DatabaseIcon className="size-7 text-muted-foreground" aria-hidden="true" />
      <h2 className="mt-3 text-lg font-semibold tracking-tight">{title}</h2>
      <div className="mt-1 text-sm text-muted-foreground">{children}</div>
    </section>
  );
}
