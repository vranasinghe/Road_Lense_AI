"use client";

import { useEffect, useRef, type KeyboardEvent, type PointerEvent } from "react";
import { arrows, clampPoint, MIN_LINE_LENGTH, newLine } from "@/lib/counting";
import type { CountingLine, Point } from "@/lib/protocol";

/**
 * Lines share the video's exact box and use 0..1 positions, so they stay aligned at any size.
 * The drawing area has the video's shape, which keeps the arrows undistorted.
 */
export function LineOverlay({
  lines,
  ratio,
  hidden,
}: {
  lines: CountingLine[];
  ratio: number;
  /** Position of the line being edited, which the editor draws instead. */
  hidden?: number;
}) {
  return (
    <div className="pointer-events-none absolute inset-0 overflow-hidden" aria-hidden="true">
      {lines.map(
        (line, index) =>
          index !== hidden && (
            <LineDrawing key={index} line={line} ratio={ratio} prefix={lines.length > 1} />
          ),
      )}
    </div>
  );
}

function LineDrawing({
  line,
  ratio,
  draft = false,
  prefix = false,
}: {
  line: CountingLine;
  ratio: number;
  draft?: boolean;
  prefix?: boolean;
}) {
  const { middle, forward, reverse } = arrows(line, ratio);
  const at = (point: Point) => [point.x * ratio * 1000, point.y * 1000] as const;
  const path = (from: Point, to: Point) => `M${at(from).join(" ")}L${at(to).join(" ")}`;
  const drawn = path(line.a, line.b);
  return (
    <div data-testid={draft ? "draft-line" : "counting-line"}>
      <svg
        viewBox={`0 0 ${ratio * 1000} 1000`}
        preserveAspectRatio="none"
        className="absolute inset-0 size-full"
      >
        <path d={drawn} className="line-casing" />
        <path d={drawn} className="line-ink" strokeDasharray={draft ? "8 6" : undefined} />
        {(
          [
            [forward, "var(--line-a)"],
            [reverse, "var(--line-b)"],
          ] as const
        ).map(([tip, color]) => {
          const arrow = path(middle, tip) + arrowHead(at(middle), at(tip));
          return (
            <g key={color}>
              <path d={arrow} className="line-casing" />
              <path d={arrow} className="line-ink" style={{ stroke: color }} />
            </g>
          );
        })}
      </svg>
      <ArrowLabel at={forward} from={middle} color="var(--line-a)">
        {prefix && `${line.name}: `}
        {line.forward_name}
      </ArrowLabel>
      <ArrowLabel at={reverse} from={middle} color="var(--line-b)">
        {prefix && `${line.name}: `}
        {line.reverse_name}
      </ArrowLabel>
    </div>
  );
}

function arrowHead([x0, y0]: readonly [number, number], [x1, y1]: readonly [number, number]) {
  const angle = Math.atan2(y1 - y0, x1 - x0);
  const wing = (turn: number) =>
    `${x1 - 32 * Math.cos(angle + turn)} ${y1 - 32 * Math.sin(angle + turn)}`;
  return `M${wing(0.55)}L${x1} ${y1}L${wing(-0.55)}`;
}

function ArrowLabel({
  at,
  from,
  color,
  children,
}: {
  at: Point;
  from: Point;
  color: string;
  children: React.ReactNode;
}) {
  // Beyond the arrow's tip, and never outside the picture.
  const across = at.x - from.x;
  const x = 100 * Math.min(0.77, Math.max(0.23, at.x));
  const beside = Math.abs(across) > 0.02;
  const position = !beside
    ? { left: `${x}%`, maxWidth: "45%" }
    : across > 0
      ? { left: `${x}%`, maxWidth: `${100 - x}%` }
      : { right: `${100 - x}%`, maxWidth: `${x}%` };
  const vertical = beside ? "-50%" : at.y > from.y ? "10%" : "-110%";
  return (
    <span
      className="line-label absolute flex items-center gap-1.5 rounded-sm px-1.5 py-0.5 text-xs font-semibold"
      style={{
        ...position,
        top: `${Math.min(92, Math.max(8, at.y * 100))}%`,
        transform: `translate(${beside ? 0 : "-50%"}, ${vertical})`,
      }}
    >
      <span className="size-2 shrink-0 rounded-full" style={{ background: color }} />
      <span className="truncate">{children}</span>
    </span>
  );
}

export const KEYS: Record<string, [number, number]> = {
  ArrowLeft: [-1, 0],
  ArrowRight: [1, 0],
  ArrowUp: [0, -1],
  ArrowDown: [0, 1],
};

/** Draw by dragging, or by choosing two points. Then move either end by dragging or arrow keys. */
export function LineEditor({
  draft,
  existing,
  ratio,
  onChange,
}: {
  draft: CountingLine | null;
  existing: CountingLine[];
  ratio: number;
  onChange(line: CountingLine): void;
}) {
  const area = useRef<HTMLDivElement>(null);
  const first = useRef<Point | null>(null);
  const moving = useRef<"a" | "b" | "draw" | null>(null);

  // On a phone, the button that opens the editor can be below the video.
  useEffect(() => {
    // In braces: Chrome returns a promise, which React would mistake for a cleanup function.
    void area.current?.scrollIntoView({ block: "nearest" });
  }, []);

  const locate = (event: PointerEvent): Point => {
    const box = area.current!.getBoundingClientRect();
    return clampPoint({
      x: (event.clientX - box.left) / box.width,
      y: (event.clientY - box.top) / box.height,
    });
  };
  const place = (end: Point) => {
    const start = first.current!;
    if (Math.hypot(end.x - start.x, end.y - start.y) < MIN_LINE_LENGTH) return false;
    onChange(draft ? { ...draft, a: start, b: end } : newLine(start, end, existing));
    return true;
  };

  const down = (event: PointerEvent) => {
    if (event.button !== 0) return;
    const end = (event.target as HTMLElement).closest<HTMLElement>("[data-end]")?.dataset.end;
    area.current!.setPointerCapture(event.pointerId);
    if (end === "a" || end === "b") {
      moving.current = end;
    } else if (!draft) {
      moving.current = "draw";
      first.current ??= locate(event);
    }
  };
  const move = (event: PointerEvent) => {
    if (moving.current === "draw") place(locate(event));
    else if (moving.current && draft) onChange({ ...draft, [moving.current]: locate(event) });
  };
  const up = (event: PointerEvent) => {
    // A press without dragging sets the first point, and the next press sets the second.
    if (moving.current === "draw" && place(locate(event))) first.current = null;
    moving.current = null;
  };
  const nudge = (end: "a" | "b") => (event: KeyboardEvent) => {
    const step = KEYS[event.key];
    if (!step || !draft) return;
    event.preventDefault();
    const size = event.shiftKey ? 0.05 : 0.01;
    onChange({
      ...draft,
      [end]: clampPoint({ x: draft[end].x + step[0] * size, y: draft[end].y + step[1] * size }),
    });
  };

  return (
    <div
      ref={area}
      data-testid="line-editor"
      className={`absolute inset-0 touch-none overflow-hidden select-none ${draft ? "" : "cursor-crosshair"}`}
      // Otherwise the browser can start dragging selected text, which cancels moving the line.
      onDragStart={(event) => event.preventDefault()}
      onPointerDown={down}
      onPointerMove={move}
      onPointerUp={up}
      onPointerCancel={() => (moving.current = null)}
    >
      {draft && (
        <>
          <div aria-hidden="true">
            <LineDrawing line={draft} ratio={ratio} draft />
          </div>
          {(["a", "b"] as const).map((end) => (
            <button
              key={end}
              type="button"
              data-end={end}
              className="line-handle absolute grid size-11 -translate-1/2 cursor-move touch-none place-items-center rounded-full outline-none"
              style={{ left: `${draft[end].x * 100}%`, top: `${draft[end].y * 100}%` }}
              aria-label={`${end === "a" ? "First" : "Second"} end of the line, ${Math.round(draft[end].x * 100)} percent across, ${Math.round(draft[end].y * 100)} percent down`}
              aria-describedby="line-help"
              onKeyDown={nudge(end)}
            />
          ))}
        </>
      )}
    </div>
  );
}
