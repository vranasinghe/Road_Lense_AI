"""Send real road clips to a real server as uploads, and check what comes back.

compare: the count must equal the evaluation's own count for the same clip and line.
load:    one clip three times, alone and beside a live camera session, watching for leftovers.

Needs the clips: scripts/fetch_samples.py --clips. Only counts and timings are written.
"""

import argparse
import asyncio
import json
import tempfile
import time
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

import psutil
from benchmark import panned_jpegs
from benchmark_live import BASE, percentiles, post, running_server, server_process, visitor

from ml.evaluation.evaluate_clips import CLIPS, LABELS, Line, Point, count, detect

CASES = {
    clip["file"]: clip["line"]
    for clip in json.loads(LABELS.read_text(encoding="utf-8"))["clips"]
    if clip["file"].endswith(".webm")  # uploads do not accept .ogv
}


def call(method: str, path: str, token: str, data: bytes | None = None, kind: str = "") -> dict:
    headers = {"Authorization": f"Bearer {token}", "Content-Type": kind}
    request = urllib.request.Request(  # noqa: S310
        f"http://{BASE}/api/v1/sessions/{path}", method=method, data=data, headers=headers
    )
    with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310
        return json.load(response)


def analyse(file: str) -> dict:
    (ax, ay), (bx, by) = CASES[file]
    line = {"name": "Line 1", "a": {"x": ax, "y": ay}, "b": {"x": bx, "y": by}}
    token = post("/api/v1/workspaces")["token"]
    session = post("/api/v1/sessions", token, {"source": "upload", "lines": [line]})["id"]
    started = time.perf_counter()
    call("POST", f"{session}/video", token, (CLIPS / file).read_bytes(), "video/webm")
    accepted = time.perf_counter()
    while (state := call("GET", f"{session}/video", token))["stage"] != "finished":
        time.sleep(0.25)
    seconds = time.perf_counter() - accepted
    if state["status"] != "completed":
        raise RuntimeError(state["reason"])
    return {
        "file": file,
        "total": state["counting"]["total"],
        "directions": {
            d: sum(c["count"] for c in state["counting"]["totals"] if c["direction"] == d)
            for d in ("forward", "reverse")
        },
        "analysed_frames": state["analysed_frames"],
        "skipped_frames": state["skipped_frames"],
        "video_seconds": round(state["position_ms"] / 1e3, 1),
        "seconds_to_accept": round(accepted - started, 2),
        "seconds_to_analyse": round(seconds, 1),
        "analysed_fps": round(state["analysed_frames"] / seconds, 1),
    }


def compare(uploaded: list[dict], device: str) -> list[dict]:
    from app.core.config import get_settings
    from app.vision.detector import VehicleDetector

    settings = get_settings()
    detector = VehicleDetector(settings.weights_path, settings.weights_sha256, device, 640)
    for row in uploaded:
        line = Line(*(Point(*p) for p in CASES[row["file"]]))
        events, _ = count(detect(detector, row["file"], 640), line, None)
        row["evaluation"] = {
            d: sum(e.direction == d for e in events) for d in ("forward", "reverse")
        }
        row["same"] = row["evaluation"] == row["directions"]
    return uploaded


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["compare", "load"])
    parser.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = {
        "input": "REAL road clips, ml/evaluation/clips.json",
        "measured_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "device": args.device,
    }
    with (
        tempfile.TemporaryDirectory() as folder,
        running_server(args.device, ROADLENS_UPLOAD_DIR=folder) as (server, _, _),
    ):
        if args.mode == "compare":
            report["clips"] = [analyse(file) for file in CASES]
        else:
            process = server_process(server.pid)
            jpegs = panned_jpegs(60)

            async def beside_live() -> tuple[dict, dict]:
                live = asyncio.create_task(visitor(jpegs, 640, 12, 1))
                return await asyncio.to_thread(analyse, "berlin-2.webm"), await live

            alone = [analyse("berlin-2.webm")]
            memory = [round(process.memory_info().rss / 1e6)]
            alone.append(analyse("berlin-2.webm"))
            memory.append(round(process.memory_info().rss / 1e6))
            shared, live = asyncio.run(beside_live())
            only = asyncio.run(visitor(jpegs, 640, 6, 1))
            memory.append(round(process.memory_info().rss / 1e6))
            time.sleep(0.5)
            report |= {
                "alone": alone,
                "beside_a_live_session": shared,
                "live_beside_a_video": {
                    "fps": round(live["fps"], 1),
                    "round_trip_ms": percentiles(live["round_trip"]),
                },
                "live_alone": {
                    "fps": round(only["fps"], 1),
                    "round_trip_ms": percentiles(only["round_trip"]),
                },
                "server_rss_mb_after_each_run": memory,
            }
            report["same_counts"] = len({str(r["directions"]) for r in [*alone, shared]}) == 1
        report["files_left"] = len(list(Path(folder).iterdir()))
        report["decoders_left"] = sum(
            "video_decoder" in " ".join(child.cmdline())
            for child in psutil.Process(server.pid).children(recursive=True)
        )
    if args.mode == "compare":
        compare(report["clips"], args.device)
    args.output.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
