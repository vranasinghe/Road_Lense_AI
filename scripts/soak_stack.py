# ruff: noqa: S101
"""Keep the running containers busy for a long time, and watch what grows.

    $env:ROADLENS_MAX_SESSIONS_PER_VISITOR = 2; docker compose up --wait
    cd backend && uv run python ../scripts/soak_stack.py --minutes 60 --output ../soak.json

Two visitors monitor without a break, and start again when the ten minutes of a session are over. A
third is turned away every 20 seconds, and a video is uploaded every five minutes. All input is
SYNTHETIC. The setting is needed because all of them share this computer's address.
"""

import argparse
import json
import re
import statistics
import subprocess
import threading
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from benchmark import crossing_jpegs
from check_stack import DONE, Live, compose, held_files, session, sql, status_of, upload, workspace
from websockets.exceptions import ConnectionClosed

UNITS = {"B": 1e-6, "kB": 1e-3, "KiB": 1.024e-3, "MiB": 1.048576, "GiB": 1073.741824}


class Soak:
    def __init__(self, minutes: float) -> None:
        self.end = time.monotonic() + minutes * 60
        self.pictures = crossing_jpegs()
        self.events: Counter[str] = Counter()
        self.waits: list[tuple[float, float]] = []  # when, and the time for one frame in ms
        self.lock = threading.Lock()

    def note(self, what: str) -> None:
        with self.lock:
            self.events[what] += 1

    def running(self) -> bool:
        return time.monotonic() < self.end

    def visitor(self) -> None:
        while self.running():
            try:
                self.monitor()
            except ConnectionClosed as closed:
                self.note(f"visitor closed with {closed.rcvd.code if closed.rcvd else 'nothing'}")
            except (OSError, AssertionError, KeyError) as error:
                self.note(f"visitor {type(error).__name__}")
            time.sleep(1)

    def monitor(self) -> None:
        token = workspace()
        live = Live(token, session(token))
        self.note("sessions started")
        count = 0
        while self.running():
            started = time.monotonic()
            answer = live.frame(self.pictures[count % len(self.pictures)])
            if answer["type"] == "ended":
                self.note(f"sessions ended by the server: {answer.get('reason')}")
                Live.open.remove(live)
                return
            assert answer["type"] == "result", answer["type"]
            count += 1
            with self.lock:
                self.waits.append((started, (time.monotonic() - started) * 1000))
        live.stop()
        self.note("sessions stopped at the end")

    def refused(self) -> None:
        while self.running():
            time.sleep(20)
            with self.lock:
                if len(Live.open) < 2:  # noqa: PLR2004  (a place is free between two sessions)
                    continue
            try:
                token = workspace()
                live = Live(token, session(token))
                self.note("third visitor accepted")
                live.stop()
            except ConnectionClosed as closed:
                code = closed.rcvd.code if closed.rcvd else "nothing"
                self.note(f"third visitor turned away with {code}")
            except (OSError, AssertionError) as error:
                self.note(f"third visitor {type(error).__name__}")

    def uploads(self) -> None:
        while self.running():
            time.sleep(min(300, max(1, self.end - time.monotonic() - 60)))
            if self.end - time.monotonic() < 45:  # noqa: PLR2004
                return
            token = workspace()
            session_id, status, _ = upload(token, "sixty.mp4", "video/mp4")
            path = f"/api/v1/sessions/{session_id}/video"
            while status == 202 and status_of(path, token) not in DONE:  # noqa: PLR2004
                time.sleep(1)
            left = held_files()
            self.note(f"upload {status_of(path, token)}, files left: {len(left.split())}")

    def sample(self) -> dict[str, float]:
        names = ("backend", "db", "web")
        ids = [compose("ps", "-q", name).strip() for name in names]
        shown = subprocess.run(  # noqa: S603
            ["docker", "stats", "--no-stream", "--format", "{{.MemUsage}}|{{.CPUPerc}}", *ids],  # noqa: S607
            capture_output=True,
            text=True,
            check=True,
        ).stdout.splitlines()
        found: dict[str, float] = {}
        for name, line in zip(names, shown, strict=True):
            used = re.match(r"([\d.]+)(\w+)", line)
            assert used is not None
            found[f"{name}_mb"] = round(float(used[1]) * UNITS[used[2]], 1)
            found[f"{name}_cpu"] = float(line.split("|")[1].rstrip("%"))
        found["db_connections"] = int(
            sql("select count(*) from pg_stat_activity where usename='roadlens'")
        )
        found["database_size_mb"] = round(int(sql("select pg_database_size('roadlens')")) / 1e6, 2)
        return found


def restarts() -> dict[str, int]:
    return {
        name: int(
            subprocess.run(  # noqa: S603
                ["docker", "inspect", "-f", "{{.RestartCount}}", compose("ps", "-q", name).strip()],  # noqa: S607
                capture_output=True,
                text=True,
                check=True,
            ).stdout
        )
        for name in ("backend", "db", "web")
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--minutes", type=float, default=60)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    before = restarts()
    soak = Soak(args.minutes)
    began = time.monotonic()
    work = [soak.visitor, soak.visitor, soak.refused, soak.uploads]
    threads = [threading.Thread(target=one, daemon=True) for one in work]
    for thread in threads:
        thread.start()
    samples = []
    while soak.running():
        samples.append({"minute": round((time.monotonic() - began) / 60, 1), **soak.sample()})
        time.sleep(max(0, min(60, soak.end - time.monotonic())))
    for thread in threads:
        thread.join(60)
    log = compose("logs", "--no-log-prefix", "--since", f"{int(args.minutes) + 2}m", "backend")
    levels = Counter(json.loads(line).get("level") for line in log.splitlines() if line[:1] == "{")
    seconds = args.minutes * 60
    tenths = []
    for i in range(10):
        start = began + i * seconds / 10
        part = sorted(ms for at, ms in soak.waits if start <= at < start + seconds / 10)
        if part:
            tenths.append(
                {
                    "frames_per_second": round(len(part) / (seconds / 10), 1),
                    "p50_ms": round(statistics.median(part)),
                    "p95_ms": round(part[int(len(part) * 0.95)]),
                }
            )
    result = {
        "measured_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "input": "SYNTHETIC",
        "minutes": args.minutes,
        "frames": len(soak.waits),
        "events": dict(sorted(soak.events.items())),
        "restarts": {k: v - before[k] for k, v in restarts().items()},
        "server_log_levels": dict(levels),
        "both_visitors_together_by_tenth": tenths,
        "samples": samples,
    }
    args.output.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "samples"}, indent=1))


if __name__ == "__main__":
    main()
