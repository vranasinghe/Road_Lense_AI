"""How much do missed detections, box jitter and low frame rates affect counts?

Everything here is SYNTHETIC: scripted vehicles become detections, which go through the real tracker
and counter. No images and no detection model are involved. It shows how the counting logic behaves
under controlled faults. It does not measure accuracy on real traffic.
"""

import argparse
import json
import random
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from multiprocessing import get_context
from pathlib import Path

import numpy as np

from app.analytics.counting.counter import Direction, LineCounter, observe
from app.analytics.counting.geometry import Line, Point
from app.tracking.tracker import SessionTracker
from app.vision.types import Detection, VehicleClass
from matching import Event, score

W, H = 1280, 720
LINE = Line(Point(0.05, 0.6), Point(0.95, 0.6))


@dataclass(frozen=True)
class Case:
    name: str
    fps: float = 15
    missed: float = 0.0  # share of detections lost at random
    hidden: float = 0.0  # share of vehicles hidden for 0.3 to 1.5 s at the line
    jitter: float = 0.01  # standard deviation of each box edge, as a share of box size
    dead_band: float = 0.01
    vehicles: int = 400


@dataclass
class Vehicle:
    start_ms: float
    lane: int
    speed: float  # picture heights per second
    size: float
    kind: VehicleClass
    hidden_ms: tuple[float, float] | None = None

    @property
    def down(self) -> bool:
        return self.lane < 2

    def ground(self, now: float) -> float:
        moved = (now - self.start_ms) / 1000 * self.speed
        return 0.15 + moved if self.down else 1.05 - moved

    @property
    def crosses_ms(self) -> float:
        distance = LINE.a.y - 0.15 if self.down else 1.05 - LINE.a.y
        return self.start_ms + distance / self.speed * 1000


def traffic(case: Case, rng: random.Random) -> list[Vehicle]:
    free = [0.0] * 4
    vehicles = []
    for _ in range(case.vehicles):
        lane = rng.randrange(4)
        speed, size = rng.uniform(0.15, 0.6), rng.uniform(0.08, 0.2)
        start = free[lane] + rng.expovariate(1 / 1500)
        free[lane] = start + 0.95 / speed * 1000  # one vehicle per lane, so none overlap
        vehicle = Vehicle(start, lane, speed, size, rng.choice(list(VehicleClass)))
        if rng.random() < case.hidden:
            length = rng.uniform(300, 1500)
            begin = vehicle.crosses_ms - rng.random() * length
            vehicle.hidden_ms = (begin, begin + length)
        vehicles.append(vehicle)
    return vehicles


def run(case: Case, seed: int = 7) -> dict[str, object]:
    rng = random.Random(seed)  # noqa: S311
    vehicles = traffic(case, rng)
    tracker, counter = SessionTracker(), LineCounter([LINE], case.dead_band)
    counted: list[Event] = []
    ids: set[int] = set()
    waiting = sorted(vehicles, key=lambda v: v.start_ms)
    active: list[Vehicle] = []
    now = 0.0
    while waiting or active:
        now += 1000 / case.fps
        while waiting and waiting[0].start_ms <= now:
            active.append(waiting.pop(0))
        active = [v for v in active if 0.1 < v.ground(now) < 1.1]
        detections = []
        for v in active:
            if rng.random() < case.missed:
                continue
            if v.hidden_ms and v.hidden_ms[0] <= now <= v.hidden_ms[1]:
                continue
            x, bottom = 0.14 + v.lane * 0.24, v.ground(now)
            width, height = v.size * 1.3 * H, v.size * H
            noise = [rng.gauss(0, case.jitter) for _ in range(4)]
            box = (
                x * W - width / 2 + noise[0] * width,
                bottom * H - height + noise[1] * height,
                x * W + width / 2 + noise[2] * width,
                min(bottom * H + noise[3] * height, H),
            )
            kind = v.kind if rng.random() > 0.2 else rng.choice(list(VehicleClass))
            detections.append(Detection(box, rng.uniform(0.4, 0.95), kind))
        tracked = tracker.update(detections, (H, W), now)
        ids |= {t.track_id for t in tracked}
        for c in counter.update(now, observe(tracked, W, H), W / H):
            counted.append(Event(now, c.line, c.direction, c.vehicle_class))
    truth = [
        Event(v.crosses_ms, 0, Direction.FORWARD if v.down else Direction.REVERSE, v.kind)
        for v in vehicles
    ]
    result = score(counted, truth)
    return {
        **asdict(case),
        "counted": result.counted,
        "false_positives": result.false_positives,
        "false_negatives": result.false_negatives,
        "precision": round(result.precision or 0, 4),
        "recall": round(result.recall or 0, 4),
        "count_error": round(result.count_error or 0, 4),
        "class_accuracy": round(result.class_accuracy or 0, 4),
        "track_ids_per_vehicle": round(len(ids) / case.vehicles, 3),
    }


CASES = [
    Case("clean", jitter=0),
    Case("jitter 1%"),
    Case("jitter 5%", jitter=0.05),
    Case("jitter 5%, no dead band", jitter=0.05, dead_band=0),
    Case("20% missed", missed=0.2),
    Case("40% missed", missed=0.4),
    Case("60% missed", missed=0.6),
    Case("half hidden at the line", hidden=0.5),
    Case("30 FPS", fps=30),
    Case("20 FPS", fps=20),
    Case("12 FPS", fps=12),
    Case("10 FPS", fps=10),
    Case("8 FPS", fps=8),
    Case("5 FPS", fps=5),
    Case("2 FPS", fps=2),
    Case("5 FPS, 20% missed", fps=5, missed=0.2),
    Case("dead band 0.03", dead_band=0.03),
]


def stopped_near_the_line(case: tuple[float, float]) -> dict[str, object]:
    """Vehicles wait for 30 s just short of the line and never cross, so every count is false."""
    jitter, dead_band = case
    rng = random.Random(3)  # noqa: S311
    false = 0
    for _ in range(100):
        tracker, counter = SessionTracker(), LineCounter([LINE], dead_band)
        size = rng.uniform(0.08, 0.2)
        stop = LINE.a.y - rng.uniform(0, 0.03)
        for frame in range(450):
            bottom = min(stop, stop - 0.2 + frame * 0.01)
            noise = [rng.gauss(0, jitter) * size for _ in range(2)]
            box = (600.0, (bottom - size + noise[0]) * H, 700.0, (bottom + noise[1]) * H)
            tracked = tracker.update([Detection(box, 0.9, VehicleClass.CAR)], (H, W), frame * 66.7)
            false += len(counter.update(frame * 66.7, observe(tracked, W, H), W / H))
    return {"jitter": jitter, "dead_band": dead_band, "vehicles": 100, "false_counts": false}


def counting_cost() -> dict[str, object]:
    """Time for one frame of counting alone: 20 vehicles and 4 lines."""
    from app.analytics.traffic import TrafficAnalytics

    lines = [Line(Point(0.1, y), Point(0.9, y)) for y in (0.3, 0.45, 0.6, 0.75)]
    counter, analytics = LineCounter(lines, 0.01), TrafficAnalytics()
    from app.vision.types import TrackedVehicle

    times = []
    for frame in range(5000):
        y = (frame % 60) / 60 * H
        tracked = [
            TrackedVehicle(
                n + frame // 60 * 20, Detection(box, 0.9, VehicleClass.CAR), path_box=box
            )
            for n, box in enumerate((n * 60, y - 60, n * 60 + 50, y) for n in range(20))
        ]
        started = time.perf_counter()
        crossings = counter.update(frame * 66.0, observe(tracked, W, H), W / H)
        analytics.update(frame * 66.0, len(tracked), crossings)
        times.append((time.perf_counter() - started) * 1e3)
    return {
        "vehicles": 20,
        "lines": 4,
        "frames": len(times),
        "p50_ms": round(float(np.percentile(times, 50)), 3),
        "p95_ms": round(float(np.percentile(times, 95)), 3),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    cost = counting_cost()  # before the other processes compete for the CPU
    # Not "fork", the default on Linux: a copy of a process with OpenCV's threads can wait forever.
    with ProcessPoolExecutor(max_workers=6, mp_context=get_context("spawn")) as pool:
        results = list(pool.map(run, CASES))
        bands = [(j, band) for j in (0.01, 0.03, 0.05) for band in (0.0, 0.01, 0.02, 0.03)]
        stopped = list(pool.map(stopped_near_the_line, bands))
    report = {
        "measured_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "input": "SYNTHETIC detections through the real tracker and counter; not accuracy",
        "counting_cost": cost,
        "cases": results,
        "stopped_near_the_line": stopped,
    }
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(cost))
    for row in results:
        print({k: row[k] for k in ("name", "precision", "recall", "track_ids_per_vehicle")})
    for row in stopped:
        print(row)


if __name__ == "__main__":
    main()
