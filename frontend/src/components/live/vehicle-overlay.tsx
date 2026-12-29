import { boxStyle } from "@/lib/geometry";
import { typeName, type Vehicle } from "@/lib/protocol";

/** Decorative for screen readers: the same data is in the vehicle table. */
export function VehicleOverlay({ vehicles }: { vehicles: Vehicle[] }) {
  return (
    <div className="pointer-events-none absolute inset-0 overflow-hidden" aria-hidden="true">
      {vehicles.map((vehicle) => (
        <div
          key={vehicle.id}
          data-testid="vehicle-box"
          data-class={vehicle.class}
          data-outside={!vehicle.in_region || undefined}
          className="vehicle-box absolute data-outside:opacity-45"
          style={boxStyle(vehicle.box)}
        >
          <span
            className={`vehicle-tag absolute left-0 px-1.5 py-0.5 text-xs leading-tight font-semibold whitespace-nowrap tabular-nums ${
              vehicle.box[1] < 0.07 ? "top-0" : "bottom-full"
            }`}
          >
            {typeName(vehicle.class)} #{vehicle.id} {Math.round(vehicle.confidence * 100)}%
          </span>
        </div>
      ))}
    </div>
  );
}
