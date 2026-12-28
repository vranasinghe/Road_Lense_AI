"use client";

import { useState } from "react";
import { PencilIcon, PentagonIcon, Trash2Icon, Undo2Icon } from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  MAX_REGION_POINTS,
  MAX_REGIONS,
  outsideProblem,
  regionProblem,
  unusedName,
} from "@/lib/counting";
import type { Point, Region, Setup } from "@/lib/protocol";
import { BUTTON, Confirm, type Question } from "./line-controls";

export interface RegionDraft {
  /** Position in the saved regions. Equal to their number for a new region. */
  index: number;
  name: string;
  points: Point[];
}

const BOX: Point[] = [
  { x: 0.1, y: 0.3 },
  { x: 0.9, y: 0.3 },
  { x: 0.9, y: 0.9 },
  { x: 0.1, y: 0.9 },
];

interface Props {
  setup: Setup;
  draft: RegionDraft | null;
  onDraft(draft: RegionDraft | null): void;
  onSave(regions: Region[]): void;
  disabled: boolean;
  total: number;
}

export function RegionControls({ setup, draft, onDraft, onSave, disabled, total }: Props) {
  const { regions } = setup;
  const [asking, setAsking] = useState<Question | null>(null);

  return (
    <section aria-labelledby="region-heading" className="mt-6 border-t pt-5">
      <h2 id="region-heading" className="font-medium">
        {regions.length > 1 ? "Regions" : "Region"}
      </h2>
      {draft ? (
        <EditForm
          setup={setup}
          draft={draft}
          onDraft={onDraft}
          onSave={onSave}
          disabled={disabled}
          total={total}
        />
      ) : (
        <>
          {regions.length === 0 ? (
            <p className="mt-1 max-w-prose text-sm text-muted-foreground">
              Optional. Draw a region around the road to ignore parked cars and other roads. Without
              one, the whole picture is used.
            </p>
          ) : (
            <ul className="mt-2 divide-y">
              {regions.map((region, index) => (
                <li key={index} className="flex flex-wrap items-center gap-x-4 gap-y-1 py-1.5">
                  <span className="mr-auto min-w-0 text-sm">
                    <span className="font-medium">{region.name}</span>
                    <span className="ml-3 text-muted-foreground">
                      {region.points.length} points
                    </span>
                  </span>
                  <span className="flex gap-2">
                    <Button
                      variant="ghost"
                      className={BUTTON}
                      disabled={disabled}
                      aria-label={`Edit ${region.name}`}
                      onClick={() => onDraft({ index, ...region })}
                    >
                      <PencilIcon aria-hidden="true" /> Edit
                    </Button>
                    <Button
                      variant="ghost"
                      className={BUTTON}
                      disabled={disabled}
                      aria-label={`Remove ${region.name}`}
                      onClick={() => {
                        const act = () => onSave(regions.filter((_, i) => i !== index));
                        if (total === 0) return act();
                        setAsking({
                          question: `Remove ${region.name}? This also returns all counts to zero.`,
                          label: "Remove region",
                          act,
                        });
                      }}
                    >
                      <Trash2Icon aria-hidden="true" /> Remove
                    </Button>
                  </span>
                </li>
              ))}
            </ul>
          )}
          {asking ? (
            <Confirm question={asking} disabled={disabled} onClose={() => setAsking(null)} />
          ) : (
            regions.length < MAX_REGIONS && (
              <Button
                variant="outline"
                className={`${BUTTON} mt-3`}
                disabled={disabled}
                onClick={() =>
                  onDraft({
                    index: regions.length,
                    name: unusedName("Region", regions),
                    points: [],
                  })
                }
              >
                <PentagonIcon aria-hidden="true" />
                {regions.length ? "Add another region" : "Draw region"}
              </Button>
            )
          )}
        </>
      )}
    </section>
  );
}

function EditForm({
  setup,
  draft,
  onDraft,
  onSave,
  disabled,
  total,
}: Props & { draft: RegionDraft }) {
  const { index, name, points } = draft;
  const next = [
    ...setup.regions.slice(0, index),
    { name, points },
    ...setup.regions.slice(index + 1),
  ];
  // Fewer than three points is simply unfinished, so it is not reported as a mistake.
  const problem =
    points.length < 3
      ? null
      : (regionProblem(points) ?? outsideProblem({ lines: setup.lines, regions: next }));

  return (
    <form
      className="mt-2"
      onSubmit={(event) => {
        event.preventDefault();
        if (points.length >= 3 && !problem) onSave(next);
      }}
    >
      <p id="region-help" className="max-w-prose text-sm text-muted-foreground">
        Press on the video to add points, in order around the road. Drag a point to move it. With
        the keyboard, use the arrow keys on a point, Shift for larger steps, and Delete to remove
        it.
      </p>
      <p className="mt-2 text-sm tabular-nums" data-testid="region-points">
        {points.length} of {MAX_REGION_POINTS} points
        {points.length < 3 && `, at least 3 needed`}
      </p>
      <div className="mt-3 flex flex-wrap gap-2">
        {points.length === 0 ? (
          <Button
            variant="outline"
            className={BUTTON}
            onClick={() => onDraft({ ...draft, points: BOX })}
          >
            Place a box for me
          </Button>
        ) : (
          <Button
            variant="outline"
            className={BUTTON}
            onClick={() => onDraft({ ...draft, points: points.slice(0, -1) })}
          >
            <Undo2Icon aria-hidden="true" /> Remove last point
          </Button>
        )}
      </div>
      <p role="status" className="mt-3 min-h-5 text-sm text-destructive">
        {problem}
      </p>
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <Button
          type="submit"
          className={BUTTON}
          disabled={disabled || points.length < 3 || problem !== null}
        >
          Save region
        </Button>
        <Button variant="outline" className={BUTTON} onClick={() => onDraft(null)}>
          Cancel
        </Button>
        {total > 0 && (
          <span className="text-sm text-muted-foreground">Saving returns all counts to zero.</span>
        )}
      </div>
    </form>
  );
}
