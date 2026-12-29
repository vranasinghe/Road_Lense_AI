import { describe, expect, it } from "vitest";
import { byClass } from "@/lib/counting";
import { shownTypes, typeName, VEHICLE_CLASSES } from "@/lib/protocol";

describe("which vehicle types get a row", () => {
  it("leaves out types that the model cannot recognise, instead of showing 0", () => {
    expect(shownTypes(["car", "bus"])).toEqual(["car", "bus"]);
    expect(shownTypes()).not.toContain("van");
    expect(shownTypes()).toHaveLength(5);
  });

  it("shows 0 for a type that the model knows", () => {
    expect(shownTypes(VEHICLE_CLASSES)).toEqual([...VEHICLE_CLASSES]);
  });

  it("never hides a type that was counted", () => {
    const state = {
      totals: [{ line: 0, direction: "forward", vehicle_class: "three_wheeler", count: 2 }],
    } as unknown as Parameters<typeof byClass>[0];
    expect(byClass(state)).toContainEqual({ kind: "three_wheeler", count: 2 });
    expect(byClass(state, ["car"])).toEqual([
      { kind: "car", count: 0 },
      { kind: "three_wheeler", count: 2 },
    ]);
  });

  it("writes three-wheeler the usual way", () => {
    expect(typeName("three_wheeler")).toBe("three-wheeler");
  });
});
