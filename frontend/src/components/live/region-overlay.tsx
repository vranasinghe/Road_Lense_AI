"use client";

import { useEffect, useRef, type KeyboardEvent, type PointerEvent } from "react";
import { clampPoint, MAX_REGION_POINTS } from "@/lib/counting";
import type { Point, Region } from "@/lib/protocol";
import { KEYS } from "./line-overlay";

/** Regions share the video's exact box and use 0..1 positions, like the counting lines. */
export function RegionOverlay({
  regions,
  ratio,
  hidden,
}: {
  regions: Region[];
  ratio: number;
  /** Position of the region being edited, which the editor draws instead. */
  hidden?: number;
}) {
  return (
    <div className="pointer-events-none absolute inset-0 overflow-hidden" aria-hidden="true">
      {regions.map((region, index) => {
        if (index === hidden) return null;
        const top = region.points.reduce((best, point) => (point.y < best.y ? point : best));
        return (
          <div key={index} data-testid="region">
            <Outline points={region.points} ratio={ratio} />
            {regions.length > 1 && (
              <span
                className="line-label absolute max-w-[40%] truncate rounded-sm px-1.5 py-0.5 text-xs font-semibold"
                style={{
                  left: `${Math.min(0.6, top.x) * 100}%`,
                  top: `${Math.min(0.92, top.y + 0.02) * 100}%`,
                }}
              >
                {region.name}
              </span>
            )}
          </div>
        );
      })}
    </div>
  );
}

function Outline({ points, ratio, draft }: { points: Point[]; ratio: number; draft?: boolean }) {
  const shape = points.map(({ x, y }) => `${x * ratio * 1000},${y * 1000}`).join(" ");
  return (
    <svg
      viewBox={`0 0 ${ratio * 1000} 1000`}
      preserveAspectRatio="none"
      className="absolute inset-0 size-full"
      aria-hidden="true"
    >
      <polygon points={shape} className="region-casing" />
      <polygon points={shape} className="region-ink" strokeDasharray={draft ? "8 6" : undefined} />
    </svg>
  );
}

/** Press on the video to add a point. Drag a point to move it, or use its keys. */
export function RegionEditor({
  points,
  ratio,
  onChange,
}: {
  points: Point[];
  ratio: number;
  onChange(points: Point[]): void;
}) {
  const area = useRef<HTMLDivElement>(null);
  const moving = useRef<number | null>(null);

  useEffect(() => {
    void area.current?.scrollIntoView({ block: "nearest" });
  }, []);

  const locate = (event: PointerEvent): Point => {
    const box = area.current!.getBoundingClientRect();
    return clampPoint({
      x: (event.clientX - box.left) / box.width,
      y: (event.clientY - box.top) / box.height,
    });
  };
  const replace = (index: number, point: Point) =>
    onChange(points.map((old, i) => (i === index ? point : old)));

  const down = (event: PointerEvent) => {
    if (event.button !== 0) return;
    const pressed = (event.target as HTMLElement).closest<HTMLElement>("[data-point]");
    if (pressed) {
      moving.current = Number(pressed.dataset.point);
    } else if (points.length < MAX_REGION_POINTS) {
      moving.current = points.length;
      onChange([...points, locate(event)]);
    } else {
      return;
    }
    area.current!.setPointerCapture(event.pointerId);
  };
  const key = (index: number) => (event: KeyboardEvent) => {
    if (event.key === "Delete" || event.key === "Backspace") {
      event.preventDefault();
      onChange(points.filter((_, i) => i !== index));
      return;
    }
    const step = KEYS[event.key];
    if (!step) return;
    event.preventDefault();
    const size = event.shiftKey ? 0.05 : 0.01;
    const { x, y } = points[index];
    replace(index, clampPoint({ x: x + step[0] * size, y: y + step[1] * size }));
  };

  return (
    <div
      ref={area}
      data-testid="region-editor"
      className="absolute inset-0 cursor-crosshair touch-none overflow-hidden select-none"
      onDragStart={(event) => event.preventDefault()}
      onPointerDown={down}
      onPointerMove={(event) => {
        if (moving.current !== null && moving.current < points.length) {
          replace(moving.current, locate(event));
        }
      }}
      onPointerUp={() => (moving.current = null)}
      onPointerCancel={() => (moving.current = null)}
    >
      <Outline points={points} ratio={ratio} draft />
      {points.map((point, index) => (
        <button
          key={index}
          type="button"
          data-point={index}
          className="line-handle absolute grid size-11 -translate-1/2 cursor-move touch-none place-items-center rounded-full outline-none"
          style={{ left: `${point.x * 100}%`, top: `${point.y * 100}%` }}
          aria-label={`Point ${index + 1} of ${points.length}, ${Math.round(point.x * 100)} percent across, ${Math.round(point.y * 100)} percent down`}
          aria-describedby="region-help"
          onKeyDown={key(index)}
        />
      ))}
    </div>
  );
}
