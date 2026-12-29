"use client";

import { useState } from "react";
import { ArrowLeftRightIcon, PencilIcon, PlusIcon, RotateCcwIcon, Trash2Icon } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { lineProblem, MAX_LINES, newLine, swapDirections } from "@/lib/counting";
import type { CountingLine, Region } from "@/lib/protocol";

export interface Editing {
  /** Position in the saved lines. Equal to their number for a new line. */
  index: number;
  draft: CountingLine | null;
}

interface Props {
  lines: CountingLine[];
  regions: Region[];
  /** Another editor is open, so this one offers nothing to press. */
  blocked: boolean;
  editing: Editing | null;
  onEdit(editing: Editing | null): void;
  onSave(lines: CountingLine[]): void;
  /** Left out where there is nothing to reset. */
  onReset?(): void;
  live: boolean;
  /** Shown while there is no picture to draw on. */
  prompt: string;
  changing: boolean;
  refused: boolean;
  total: number;
}

export const BUTTON = "h-11 px-4";

export function LineControls(props: Props) {
  const { lines, editing, onEdit, onSave, onReset, live, changing, refused, total, blocked } =
    props;
  const [asking, setAsking] = useState<Question | null>(null);
  const disabled = !live || changing || blocked;

  /** Ask first only if there is something to lose. */
  const confirm = (question: string, label: string, act: () => void) =>
    total > 0 ? setAsking({ question, label, act }) : act();

  return (
    <section aria-labelledby="line-heading" className="mt-6 border-t pt-5">
      <h2 id="line-heading" className="font-medium">
        {lines.length > 1 ? "Counting lines" : "Counting line"}
      </h2>
      {refused && (
        <p role="alert" className="mt-2 text-sm text-destructive">
          The server refused that change. The previous setup is still counting. Adjust it and save
          again.
        </p>
      )}
      {editing ? (
        <EditForm {...props} editing={editing} />
      ) : (
        <>
          {lines.length === 0 ? (
            <p className="mt-1 max-w-prose text-sm text-muted-foreground">
              {live
                ? "No line yet, so nothing is being counted. Draw one across the road, where vehicles pass clearly."
                : props.prompt}
            </p>
          ) : (
            <ul className="mt-2 divide-y">
              {lines.map((line, index) => (
                <li key={index} className="flex flex-wrap items-center gap-x-4 gap-y-1 py-1.5">
                  <span className="mr-auto min-w-0 text-sm">
                    <span className="font-medium">{line.name}</span>
                    <span className="ml-3 inline-flex flex-wrap gap-x-3 text-muted-foreground">
                      <Key color="bg-dir-a">{line.forward_name}</Key>
                      <Key color="bg-dir-b">{line.reverse_name}</Key>
                    </span>
                  </span>
                  <span className="flex gap-2">
                    <Button
                      variant="ghost"
                      className={BUTTON}
                      disabled={disabled}
                      aria-label={`Edit ${line.name}`}
                      onClick={() => onEdit({ index, draft: line })}
                    >
                      <PencilIcon aria-hidden="true" /> Edit
                    </Button>
                    <Button
                      variant="ghost"
                      className={BUTTON}
                      disabled={disabled}
                      aria-label={`Remove ${line.name}`}
                      onClick={() =>
                        confirm(
                          `Remove ${line.name}? This also returns all counts to zero.`,
                          "Remove line",
                          () => onSave(lines.filter((_, i) => i !== index)),
                        )
                      }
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
            <div className="mt-3 flex flex-wrap gap-2">
              {lines.length < MAX_LINES && (
                <Button
                  variant={lines.length ? "outline" : "default"}
                  className={BUTTON}
                  disabled={disabled}
                  onClick={() => onEdit({ index: lines.length, draft: null })}
                >
                  <PlusIcon aria-hidden="true" />
                  {lines.length ? "Add another line" : "Draw counting line"}
                </Button>
              )}
              {lines.length > 0 && onReset && (
                <Button
                  variant="outline"
                  className={BUTTON}
                  disabled={disabled || total === 0}
                  onClick={() =>
                    confirm("Return all counts to zero? The lines stay.", "Reset counts", onReset)
                  }
                >
                  <RotateCcwIcon aria-hidden="true" /> Reset counts
                </Button>
              )}
            </div>
          )}
        </>
      )}
    </section>
  );
}

export interface Question {
  question: string;
  label: string;
  act(): void;
}

export function Confirm({
  question,
  disabled,
  onClose,
}: {
  question: Question;
  disabled: boolean;
  onClose(): void;
}) {
  return (
    <div role="group" aria-label="Confirm" className="mt-3 rounded-lg border bg-panel p-4">
      <p className="text-sm">{question.question}</p>
      <div className="mt-3 flex flex-wrap gap-2">
        <Button
          autoFocus
          className={BUTTON}
          disabled={disabled}
          onClick={() => {
            question.act();
            onClose();
          }}
        >
          {question.label}
        </Button>
        <Button variant="outline" className={BUTTON} onClick={onClose}>
          Keep counting
        </Button>
      </div>
    </div>
  );
}

function EditForm({
  lines,
  regions,
  editing,
  onEdit,
  onSave,
  live,
  changing,
  total,
}: Props & { editing: Editing }) {
  const { draft, index } = editing;
  const problem = draft && lineProblem(draft, regions);
  const update = (patch: Partial<CountingLine>) =>
    draft && onEdit({ index, draft: { ...draft, ...patch } });
  const save = () => {
    if (!draft || problem) return;
    const saved = {
      ...draft,
      forward_name: draft.forward_name.trim(),
      reverse_name: draft.reverse_name.trim(),
    };
    onSave([...lines.slice(0, index), saved, ...lines.slice(index + 1)]);
  };

  return (
    <form
      className="mt-2"
      onSubmit={(event) => {
        event.preventDefault();
        save();
      }}
    >
      <p id="line-help" className="max-w-prose text-sm text-muted-foreground">
        {draft
          ? "Drag either end to adjust it, or focus an end and use the arrow keys. Hold Shift for larger steps."
          : "Drag across the road on the video, or press once for each end."}{" "}
        {lines.length > 0
          ? "The saved setup keeps counting until you save."
          : "Nothing is counted until you save."}
      </p>
      {!draft && (
        <Button
          variant="outline"
          className={`${BUTTON} mt-3`}
          onClick={() =>
            onEdit({ index, draft: newLine({ x: 0.2, y: 0.6 }, { x: 0.8, y: 0.6 }, lines) })
          }
        >
          Place a level line for me
        </Button>
      )}
      {draft && (
        <div className="mt-4 grid items-end gap-4 sm:grid-cols-[1fr_1fr_auto]">
          <NameField
            id="forward-name"
            label="Name of direction A"
            color="bg-dir-a"
            value={draft.forward_name}
            onChange={(forward_name) => update({ forward_name })}
          />
          <NameField
            id="reverse-name"
            label="Name of direction B"
            color="bg-dir-b"
            value={draft.reverse_name}
            onChange={(reverse_name) => update({ reverse_name })}
          />
          <Button
            variant="outline"
            className={BUTTON}
            onClick={() => onEdit({ index, draft: swapDirections(draft) })}
          >
            <ArrowLeftRightIcon aria-hidden="true" /> Swap directions
          </Button>
        </div>
      )}
      <p role="status" className="mt-3 min-h-5 text-sm text-destructive">
        {problem}
      </p>
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <Button
          type="submit"
          className={BUTTON}
          disabled={!draft || !!problem || !live || changing}
        >
          {changing ? "Saving…" : "Save line"}
        </Button>
        <Button
          variant="outline"
          className={BUTTON}
          disabled={changing}
          onClick={() => onEdit(null)}
        >
          Cancel
        </Button>
        {total > 0 && (
          <span className="text-sm text-muted-foreground">Saving returns all counts to zero.</span>
        )}
      </div>
    </form>
  );
}

function NameField({
  id,
  label,
  color,
  value,
  onChange,
}: {
  id: string;
  label: string;
  color: string;
  value: string;
  onChange(value: string): void;
}) {
  return (
    <div className="grid gap-1.5">
      <Label htmlFor={id}>
        <span aria-hidden="true" className={`size-2.5 rounded-full ${color}`} />
        {label}
      </Label>
      <input
        id={id}
        className="h-11 w-full min-w-0 rounded-lg border border-input bg-background px-3 text-base outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 md:text-sm"
        maxLength={80}
        autoComplete="off"
        value={value}
        onChange={(event) => onChange(event.target.value)}
      />
    </div>
  );
}

export function Key({ color, children }: { color: string; children: React.ReactNode }) {
  return (
    <span className="inline-flex items-center gap-1.5">
      <span aria-hidden="true" className={`size-2.5 shrink-0 rounded-full ${color}`} />
      {children}
    </span>
  );
}
