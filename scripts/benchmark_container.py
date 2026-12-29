"""Measure the server's container with the processors and memory of small hosts.

    cd backend && uv run python ../scripts/benchmark_container.py --output ../out.json

Every host size gets a fresh container of the same image. Visitors behave like the browser: one
frame in flight, then the newest one. Input is SYNTHETIC motion over one real photo, 1280x720, at
640 px and 30 FPS, with four lines, a region and speed. It measures speed, never accuracy.

A limit of 2 processors here means 2 of this computer's, which are faster than most rented ones.
"""

import argparse
import asyncio
import json
import os
import platform
import re
import subprocess
import time
import urllib.request
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

import benchmark_live
from benchmark import panned_jpegs
from benchmark_live import HEADER, PORT, percentiles, post, visitor
from websockets.asyncio.client import connect

NAME = "roadlens-benchmark"
SIZES = [(1, "2g"), (2, "2g"), (2, "4g"), (4, "4g")]
CLIP = Path(__file__).resolve().parents[1] / "frontend/public/demo/road.webm"


def docker(*arguments: str) -> str:
    return subprocess.run(  # noqa: S603
        ["docker", *arguments],  # noqa: S607
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    ).stdout.strip()


def inside(command: str) -> str:
    return docker("exec", NAME, "sh", "-c", command)


def megabytes(file: str = "memory.current") -> int:
    used = int(inside(f"cat /sys/fs/cgroup/{file}"))
    if file == "memory.current":  # file cache can be freed at any time
        used -= int(inside("grep '^inactive_file ' /sys/fs/cgroup/memory.stat").split()[1])
    return round(used / 1e6)


@contextmanager
def container(image: str, cpus: float, memory: str) -> Iterator[float]:
    settings = {
        "ROADLENS_ENVIRONMENT": "testing",
        "ROADLENS_MAX_LIVE_SESSIONS": "8",
        "ROADLENS_MAX_VIDEOS": "8",
        "ROADLENS_MAX_SESSIONS_PER_VISITOR": "8",
        "ROADLENS_LIVE_TIME_LIMIT_S": "3600",
        "ROADLENS_WORKSPACES_PER_MINUTE": "1000",
    }
    environment = [part for k, v in settings.items() for part in ("-e", f"{k}={v}")]
    limits = ("--cpus", str(cpus), "--memory", memory, "--memory-swap", memory)
    port = ("-p", f"127.0.0.1:{PORT}:8000")
    safe = ("--read-only", "-v", "/uploads", "--tmpfs", "/tmp", "--cap-drop", "ALL")  # noqa: S108
    started = time.perf_counter()
    docker("run", "-d", "--rm", "--name", NAME, *limits, *port, *safe, *environment, image)
    try:
        while True:
            try:
                with urllib.request.urlopen(
                    f"http://{benchmark_live.BASE}/health/ready", timeout=1
                ):
                    break
            except OSError:
                if time.perf_counter() - started > 120:
                    raise RuntimeError(docker("logs", NAME)[-1500:]) from None
                time.sleep(0.05)
        yield time.perf_counter() - started
    finally:
        docker("stop", "--time", "20", NAME)
        while NAME in docker("ps", "-a", "--format", "{{.Names}}").split():
            time.sleep(0.1)


async def crowd(jpegs: list[bytes], count: int, seconds: float) -> list[dict]:
    return await asyncio.gather(*(visitor(jpegs, 640, seconds, 2) for _ in range(count)))


def analyse_clip() -> dict[str, float]:
    token = post("/api/v1/workspaces")["token"]
    line = {"name": "Line", "a": {"x": 0.25, "y": 0.75}, "b": {"x": 0.72, "y": 0.75}}
    session = post("/api/v1/sessions", token, {"source": "upload", "lines": [line]})["id"]
    address = f"http://{benchmark_live.BASE}/api/v1/sessions/{session}/video"
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "video/webm"}
    started = time.perf_counter()
    upload = urllib.request.Request(address, CLIP.read_bytes(), headers)  # noqa: S310
    urllib.request.urlopen(upload, timeout=120).close()  # noqa: S310
    peak = 0
    while True:
        question = urllib.request.Request(address, headers=headers)  # noqa: S310
        with urllib.request.urlopen(question, timeout=30) as answer:  # noqa: S310
            state = json.load(answer)
        peak = max(peak, megabytes())
        if state["stage"] == "finished":
            break
        time.sleep(0.5)
    seconds = time.perf_counter() - started
    if state["status"] != "completed":
        raise RuntimeError(state["reason"])
    return {
        "clip_seconds": round(state["duration_ms"] / 1e3, 1),
        "analysis_seconds": round(seconds, 1),
        "frames_per_second": round(state["analysed_frames"] / seconds, 1),
        "memory_mb_max": peak,
        "crossings": state["counting"]["total"],
        "files_left": int(inside("ls /uploads | wc -l")),
    }


def measure(image: str, cpus: float, memory: str, counts: list[int], seconds: float) -> dict:
    jpegs = panned_jpegs(150)
    with container(image, cpus, memory) as start:
        threads = re.search(r'"processors": (\d+)', docker("logs", NAME))
        row: dict = {
            "processors": cpus,
            "memory_limit": memory,
            "threads": int(threads[1]) if threads else None,
            "start_to_ready_s": round(start, 1),
            "memory_mb_idle": megabytes(),
            "sessions": [],
        }
        for count in counts:
            runs = asyncio.run(crowd(jpegs, count, seconds))
            rates = [run["fps"] for run in runs]
            row["sessions"].append(
                {
                    "count": count,
                    "fps_each": [round(rate, 1) for rate in rates],
                    "inference_ms": percentiles([v for run in runs for v in run["inference"]]),
                    "round_trip_ms": percentiles([v for run in runs for v in run["round_trip"]]),
                    "memory_mb_after": megabytes(),
                }
            )
            if min(rates) < 4:  # one more visitor can only be worse
                break
        row["upload"] = analyse_clip()
        row["memory_mb_peak_with_file_cache"] = megabytes("memory.peak")
        row["killed_for_memory"] = int(
            inside("grep '^oom_kill ' /sys/fs/cgroup/memory.events").split()[1]
        )
    return row


async def soak(jpegs: list[bytes], minutes: float) -> dict:
    """Two visitors for a long time, while a third connects and drops out without a goodbye."""
    memory = [megabytes()]
    drops = 0
    visitors = asyncio.gather(*(visitor(jpegs, 640, minutes * 60, 2) for _ in range(2)))
    token = post("/api/v1/workspaces")["token"]
    while not visitors.done():
        session = post("/api/v1/sessions", token)["id"]
        async with connect(f"ws://{benchmark_live.BASE}/api/v1/ws/live/{session}") as ws:
            await ws.send(json.dumps({"type": "start", "version": 2, "token": token}))
            await ws.recv()
            await ws.send(HEADER.pack(0, 0) + jpegs[0])
            await ws.recv()
            ws.transport.abort()
        drops += 1
        await asyncio.sleep(max(4, minutes * 60 / 150))
        if drops % 10 == 0:
            memory.append(await asyncio.to_thread(megabytes))
    return {
        "minutes": minutes,
        "frames": sum(len(run["round_trip"]) for run in await visitors),
        "dropped_connections": drops,
        "memory_mb": [*memory, megabytes()],
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", default="roadlens-backend:local")
    parser.add_argument("--seconds", type=float, default=8)
    parser.add_argument("--sessions", type=int, nargs="+", default=[1, 2, 3, 4])
    parser.add_argument("--size", nargs=2, metavar=("PROCESSORS", "MEMORY"))
    parser.add_argument("--soak", type=float, metavar="MINUTES")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    sizes = [(float(args.size[0]), args.size[1])] if args.size else SIZES
    results = []
    if args.soak:
        with container(args.image, 2, "2g"):
            results.append(asyncio.run(soak(panned_jpegs(150), args.soak)))
        sizes = []
    for cpus, memory in sizes:
        results.append(measure(args.image, cpus, memory, args.sessions, args.seconds))
        print(json.dumps(results[-1]), flush=True)
    report = {
        "measured_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "input": "SYNTHETIC pan, 1280x720 JPEG at 30 FPS, analysed at 640 px; not accuracy",
        "image": docker("image", "inspect", "-f", "{{.Id}} {{.Size}}", args.image),
        "computer": {
            "processor": platform.processor(),
            "logical_processors": os.cpu_count(),
            "docker": docker("version", "-f", "{{.Server.Version}}"),
        },
        "results": results,
    }
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
