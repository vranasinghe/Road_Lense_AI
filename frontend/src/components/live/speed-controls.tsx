"use client";

import { useState } from "react";
import { PencilIcon, RulerIcon, Trash2Icon } from "lucide-react";
import { Button } from "@/components/ui/button";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { speedProblem } from "@/lib/conditions";
import type { Calibration, Setup } from "@/lib/protocol";
import { BUTTON } from "./line-controls";
import { Field } from "./readings";

interface Props {
  setup: Setup;
  onSave(speed: Calibration | null): void;
  disabled: boolean;
  total: number;
}

export function SpeedControls({ setup, onSave, disabled, total }: Props) {
  const { lines, speed } = setup;
  const [open, setOpen] = useState(false);
  const zero = total > 0 && " This also returns all counts to zero.";

  return (
    <section aria-labelledby="speed-heading" className="mt-6 border-t pt-5">
      <h2 id="speed-heading" className="font-medium">
        Speed measurement
      </h2>
      {open && lines.length > 1 ? (
        <Form
          setup={setup}
          disabled={disabled}
          total={total}
          onCancel={() => setOpen(false)}
          onSave={(next) => {
            onSave(next);
            setOpen(false);
          }}
        />
      ) : (
        <>
          <p className="mt-1 max-w-prose text-sm text-muted-foreground" data-testid="speed-setup">
            {speed
              ? `${speed.distance_m} m between ${lines[speed.first]?.name} and ${lines[speed.second]?.name}. Moving either line removes this.`
              : lines.length < 2
                ? "Optional. Draw two lines across the same road, then enter the distance between them. Without a measured distance there is no speed."
                : "Optional. Enter the real distance between two of your lines. The camera must stay still."}
            {speed && zero}
          </p>
          <div className="mt-3 flex flex-wrap gap-2">
            <Button
              variant="outline"
              className={BUTTON}
              disabled={disabled || lines.length < 2}
              onClick={() => setOpen(true)}
            >
              {speed ? <PencilIcon aria-hidden="true" /> : <RulerIcon aria-hidden="true" />}
              {speed ? "Change distance" : "Enter distance"}
            </Button>
            {speed && (
              <Button
                variant="ghost"
                className={BUTTON}
                disabled={disabled}
                onClick={() => onSave(null)}
              >
                <Trash2Icon aria-hidden="true" /> Remove distance
              </Button>
            )}
          </div>
        </>
      )}
    </section>
  );
}

function Form({
  setup: { lines, speed },
  onSave,
  onCancel,
  disabled,
  total,
}: Props & { onCancel(): void }) {
  const [first, setFirst] = useState(speed?.first ?? 0);
  const [second, setSecond] = useState(speed?.second ?? 1);
  const [distance, setDistance] = useState(speed ? String(speed.distance_m) : "");
  const next = { first, second, distance_m: distance.trim() === "" ? NaN : Number(distance) };
  const problem = speedProblem(next, lines);
  // An empty field is unfinished, not a mistake.
  const shown = distance.trim() === "" ? speedProblem({ ...next, distance_m: 20 }, lines) : problem;

  const choice = (id: string, label: string, value: number, set: (index: number) => void) => (
    <Field id={id} label={label}>
      <NativeSelect
        id={id}
        className="[&_select]:h-11"
        value={value}
        onChange={(event) => set(Number(event.target.value))}
      >
        {lines.map((line, index) => (
          <NativeSelectOption key={index} value={index}>
            {line.name}
          </NativeSelectOption>
        ))}
      </NativeSelect>
    </Field>
  );

  return (
    <form
      className="mt-2"
      onSubmit={(event) => {
        event.preventDefault();
        if (!problem && !disabled) onSave(next);
      }}
    >
      <p id="speed-help" className="max-w-prose text-sm text-muted-foreground">
        Measure along the road, where vehicles drive, for example on a map. Both lines should cross
        the road at a right angle. An error of 10% in the distance is an error of 10% in the speed.
      </p>
      <div className="mt-4 flex flex-wrap items-end gap-4">
        {choice("speed-first", "First line", first, setFirst)}
        {choice("speed-second", "Second line", second, setSecond)}
        <Field id="speed-distance" label="Distance in metres">
          <input
            id="speed-distance"
            className="h-11 w-32 rounded-lg border border-input bg-background px-3 text-base outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 md:text-sm"
            inputMode="decimal"
            autoComplete="off"
            maxLength={7}
            aria-describedby="speed-help speed-problem"
            value={distance}
            onChange={(event) => setDistance(event.target.value.replace(",", "."))}
          />
        </Field>
      </div>
      <p id="speed-problem" role="status" className="mt-3 min-h-5 text-sm text-destructive">
        {shown}
      </p>
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <Button type="submit" className={BUTTON} disabled={disabled || problem !== null}>
          Save distance
        </Button>
        <Button variant="outline" className={BUTTON} onClick={onCancel}>
          Cancel
        </Button>
        {total > 0 && (
          <span className="text-sm text-muted-foreground">Saving returns all counts to zero.</span>
        )}
      </div>
    </form>
  );
}
