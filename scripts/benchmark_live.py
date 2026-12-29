"""Benchmark the real server process over WebSockets, with one or more isolated sessions.

Each simulated visitor behaves like the browser: one frame in flight, then the newest frame.
Input is SYNTHETIC motion over one real photo. This measures speed, never accuracy.
Every session counts across four lines, the most allowed. The soak uses a scene with a known number
of crossings. Clients run on the same machine, so their own CPU use slightly lowers the results.
"""

import argparse
import asyncio
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from typing import IO

import numpy as np
import psutil
from benchmark import crossing_jpegs, panned_jpegs
from websockets.asyncio.client import connect

from app.services.frames import HEADER

PORT = 8019
BASE = f"127.0.0.1:{PORT}"
CAMERA_FPS = 30
LINES = [
    {"name": f"Line {i}", "a": {"x": x, "y": 0.05}, "b": {"x": x, "y": 0.95}}
    for i, x in enumerate((0.5, 0.3, 0.6, 0.7), start=1)
]

# Two of the lines and a region, so that every traffic calculation runs.
SETUP = {
    "lines": LINES,
    "regions": [
        {
            "points": [
                {"x": x, "y": y}
                for x, y in ((0.02, 0.05), (0.98, 0.05), (0.98, 0.98), (0.02, 0.98))
            ]
        }
    ],
    "speed": {"first": 1, "second": 3, "distance_m": 20},
}


def post(path: str, token: str = "", body: dict | None = None) -> dict:
    request = urllib.request.Request(  # noqa: S310
        f"http://{BASE}{path}",
        method="POST",
        data=json.dumps(body or {}).encode(),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
    )
    with urllib.request.urlopen(request, timeout=10) as response:  # noqa: S310
        return json.load(response)


async def visitor(jpegs: list[bytes], size: int, seconds: float, warmup: float) -> dict:
    token = post("/api/v1/workspaces")["token"]
    session = post("/api/v1/sessions", token, {"image_size": size, **SETUP})["id"]
    round_trip, inference, processing, finished = [], [], [], []
    ids: set[int] = set()
    async with connect(f"ws://{BASE}/api/v1/ws/live/{session}", compression=None) as ws:
        await ws.send(json.dumps({"type": "start", "version": 2, "token": token}))
        await ws.recv()
        begin = time.perf_counter()
        frame_id, last_camera_frame = 0, -1
        while (now := time.perf_counter() - begin) < warmup + seconds:
            camera_frame = int(now * CAMERA_FPS)
            if camera_frame == last_camera_frame:  # wait for a new camera frame
                await asyncio.sleep((camera_frame + 1) / CAMERA_FPS - now)
                continue
            last_camera_frame = camera_frame
            sent = time.perf_counter()
            await ws.send(HEADER.pack(frame_id, now * 1e3) + jpegs[camera_frame % len(jpegs)])
            result = json.loads(await ws.recv())
            done = time.perf_counter()
            if result["type"] != "result" or result["frame_id"] != frame_id:
                raise RuntimeError(f"unexpected reply: {result}")
            frame_id += 1
            ids |= {v["id"] for v in result["vehicles"]}
            if now >= warmup:
                round_trip.append((done - sent) * 1e3)
                inference.append(result["inference_ms"])
                processing.append(result["processing_ms"])
                finished.append(done - begin)
        await ws.send(json.dumps({"type": "stop"}))
        counting = json.loads(await ws.recv())["counting"]
    return {
        "counting": counting,
        "round_trip": round_trip,
        "inference": inference,
        "processing": processing,
        "finished": finished,
        "fps": len(round_trip) / seconds,
        "unique_ids": len(ids),
    }


async def cycle_memory(process: psutil.Process, jpegs: list[bytes], cycles: int) -> dict:
    """Connect, stream 30 frames and drop the connection without a goodbye, repeatedly."""
    token = post("/api/v1/workspaces")["token"]
    rss = []
    for _ in range(cycles + 1):
        session = post("/api/v1/sessions", token, {"image_size": 640, **SETUP})["id"]
        ws = await connect(f"ws://{BASE}/api/v1/ws/live/{session}", compression=None)
        await ws.send(json.dumps({"type": "start", "version": 2, "token": token}))
        await ws.recv()
        for i in range(30):
            await ws.send(HEADER.pack(i, i * 33.0) + jpegs[i % len(jpegs)])
            await ws.recv()
        ws.transport.abort()
        await asyncio.sleep(0.3)
        rss.append(round(process.memory_info().rss / 1e6, 1))
    return {
        "cycles": cycles,
        "frames_per_cycle": 30,
        "rss_mb_after_first_connection": rss[0],
        "rss_mb_after_each_cycle": rss[1:],
        "growth_percent": round((rss[-1] / rss[0] - 1) * 100, 1),
    }


class Monitor(threading.Thread):
    """Sample the server process and, if present, the NVIDIA GPU."""

    def __init__(self, process: psutil.Process, gpu: bool) -> None:
        super().__init__(daemon=True)
        self.process, self.gpu = process, gpu
        self.cpu: list[float] = []
        self.rss: list[float] = []
        self.gpu_use: list[float] = []
        self.gpu_memory: list[float] = []
        self.done = threading.Event()

    def run(self) -> None:
        smi = shutil.which("nvidia-smi") or r"C:\Windows\System32\nvidia-smi.exe"
        self.process.cpu_percent()
        while not self.done.wait(1):
            self.cpu.append(self.process.cpu_percent())
            self.rss.append(self.process.memory_info().rss / 1e6)
            if self.gpu:
                query = "--query-gpu=utilization.gpu,memory.used"
                line = subprocess.run(  # noqa: S603
                    [smi, query, "--format=csv,noheader,nounits"],
                    capture_output=True,
                    text=True,
                    check=True,
                ).stdout
                use, memory = line.splitlines()[0].split(",")
                self.gpu_use.append(float(use))
                self.gpu_memory.append(float(memory))


def percentiles(values: list[float]) -> dict[str, float]:
    return {f"p{q}": round(float(np.percentile(values, q)), 1) for q in (50, 95)}


def server_process(pid: int) -> psutil.Process:
    """On Windows a virtual environment's python.exe starts the real interpreter as a child."""
    parent = psutil.Process(pid)
    return max([parent, *parent.children(recursive=True)], key=lambda p: p.memory_info().rss)


def measure(
    process: psutil.Process, gpu: bool, jpegs: list[bytes], size: int, count: int, seconds: float
) -> dict:
    warmup = 2.0
    monitor = Monitor(process, gpu)

    async def scenario() -> list[dict]:
        visitors = [
            asyncio.create_task(visitor(jpegs, size, seconds, warmup)) for _ in range(count)
        ]
        await asyncio.sleep(warmup)
        monitor.start()
        return await asyncio.gather(*visitors)

    runs = asyncio.run(scenario())
    monitor.done.set()
    monitor.join()

    def merged(key: str) -> list[float]:
        return [value for run in runs for value in run[key]]

    row = {
        "image_size": size,
        "sessions": count,
        "seconds": seconds,
        "frames": len(merged("round_trip")),
        "fps_per_session": [round(run["fps"], 1) for run in runs],
        "fps_total": round(sum(run["fps"] for run in runs), 1),
        "inference_ms": percentiles(merged("inference")),
        "server_processing_ms": percentiles(merged("processing")),
        "round_trip_ms": percentiles(merged("round_trip")),
        "server_cpu_percent_of_machine": round(
            float(np.mean(monitor.cpu)) / (os.cpu_count() or 1), 1
        ),
        "server_rss_mb_max": round(max(monitor.rss)),
        "unique_ids_per_session": [run["unique_ids"] for run in runs],
    }
    if gpu:
        row["gpu_percent_mean"] = round(float(np.mean(monitor.gpu_use)), 1)
        row["gpu_memory_mb_max_whole_gpu"] = round(max(monitor.gpu_memory))
    if seconds >= 300:
        # The bus is past the middle of the picture from frame 60, and then every 180 frames.
        last_frame = int((warmup + seconds) * CAMERA_FPS) - 1
        counting = runs[0]["counting"]
        first_line = [r for r in counting["totals"] if r["line"] == 0]
        row["counting"] = {
            "expected_on_line_1": (last_frame - 60) // 180 + 1,
            "counted_on_line_1": sum(r["count"] for r in first_line),
            "line_1": first_line,
            "total_all_lines": counting["total"],
            "sum_of_minutes": sum(m["forward"] + m["reverse"] for m in counting["minutes"]),
            "observed_ms": counting["observed_ms"],
            "uncertain_types": counting["uncertain_types"],
        }
        trips, times = np.array(merged("round_trip")), np.array(merged("finished"))
        first, last = times < warmup + 60, times >= warmup + seconds - 60
        row["soak"] = {
            "round_trip_p50_first_minute": round(float(np.median(trips[first])), 1),
            "round_trip_p50_last_minute": round(float(np.median(trips[last])), 1),
            "round_trip_p95_first_minute": round(float(np.percentile(trips[first], 95)), 1),
            "round_trip_p95_last_minute": round(float(np.percentile(trips[last], 95)), 1),
            "fps_by_minute": [
                round(
                    float(((times >= warmup + m * 60) & (times < warmup + m * 60 + 60)).sum() / 60),
                    1,
                )
                for m in range(int(seconds // 60))
            ],
            "rss_mb_by_minute": [round(v) for v in monitor.rss[::60]],
        }
    return row


@contextmanager
def running_server(device: str, **settings: str) -> Iterator[tuple[subprocess.Popen, IO, float]]:
    """The real server in a process of its own, its log, and the seconds it took to be ready."""
    log = tempfile.TemporaryFile("w+")  # noqa: SIM115
    environment = {
        **os.environ,
        "ROADLENS_PORT": str(PORT),
        "ROADLENS_DEVICE": device,
        "ROADLENS_MAX_LIVE_SESSIONS": "4",
        "ROADLENS_WORKSPACES_PER_MINUTE": "1000",
        **settings,
    }
    started = time.perf_counter()
    server = subprocess.Popen(  # noqa: S603
        [sys.executable, "-m", "app"], env=environment, stdout=log, stderr=log
    )
    try:
        while True:
            try:
                with urllib.request.urlopen(f"http://{BASE}/health/ready", timeout=1):  # noqa: S310
                    break
            except OSError:
                if server.poll() is not None or time.perf_counter() - started > 60:
                    log.seek(0)
                    raise RuntimeError(f"server did not start: {log.read()[-2000:]}") from None
                time.sleep(0.05)
        yield server, log, time.perf_counter() - started
    finally:
        if server.poll() is None:
            for child in psutil.Process(server.pid).children(recursive=True):
                child.terminate()
            server.terminate()
            server.wait()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    parser.add_argument("--seconds", type=float, default=8)
    parser.add_argument("--soak", type=float, help="one 640 px session for this many seconds")
    parser.add_argument("--cycles", type=int, help="measure memory over this many reconnects")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    jpegs = panned_jpegs(150)
    with running_server(args.device) as (server, log, start_to_ready):
        process = server_process(server.pid)
        gpu = args.device == "cuda"
        plan = [(320, 1), (480, 1), (640, 1), (640, 2), (640, 4)]
        if args.cycles:
            results = [asyncio.run(cycle_memory(process, jpegs, args.cycles))]
        elif args.soak:
            results = [measure(process, gpu, crossing_jpegs(), 640, 1, args.soak)]
        else:
            results = [measure(process, gpu, jpegs, size, n, args.seconds) for size, n in plan]
        memory = process.memory_info()
        peak = getattr(memory, "peak_wset", None)
        log.seek(0)
        loaded = next(json.loads(line) for line in log if '"model_loaded"' in line)
    report = {
        "measured_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "input": f"SYNTHETIC {'crossing' if args.soak else 'pan'}, 1280x720 JPEG at 30 FPS, "
        "4 lines; localhost; not real-world accuracy",
        "environment": {
            "os": platform.platform(),
            "cpu": platform.processor(),
            "logical_cpus": os.cpu_count(),
            **{p: version(p) for p in ("torch", "ultralytics", "opencv-python-headless", "numpy")},
        },
        "device": loaded["device"],
        "model_load_and_warmup_ms": loaded["load_ms"],
        "process_start_to_ready_ms": round(start_to_ready * 1e3),
        "server_peak_rss_mb": round(peak / 1e6) if peak else None,
        "results": results,
    }
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k not in ("environment", "results")}))
    for row in results:
        print(json.dumps(row))


if __name__ == "__main__":
    main()
