"""Speed of saved history, and what a killed server loses. Uses a private, temporary PostgreSQL.

    python ../scripts/benchmark_history.py --output ../docs/evidence/history.json

The history is INVENTED: 100 sessions of three hours. The live part streams SYNTHETIC frames to the
real server and model, kills the server without warning, starts it again and compares.
"""

import argparse
import asyncio
import dataclasses
import json
import time
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import psutil
from benchmark import crossing_jpegs, panned_jpegs
from benchmark_live import BASE, SETUP, percentiles, post, running_server, visitor
from private_postgres import private_postgres
from sqlalchemy import text
from websockets.asyncio.client import connect

from app.repositories.database import alembic_config, make_engine
from app.repositories.history import HistoryStore
from app.services.frames import HEADER
from app.services.registry import hash_token
from app.services.sample import make_sample

SESSIONS = 100
REPEATS = 40


def migrate(url: str) -> None:
    from alembic import command

    engine = make_engine(url)
    config = alembic_config()
    with engine.connect() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "head")
        connection.commit()
    engine.dispose()


def get(path: str, token: str) -> bytes:
    request = urllib.request.Request(  # noqa: S310
        f"http://{BASE}/api/v1/history{path}", headers={"Authorization": f"Bearer {token}"}
    )
    with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310
        return response.read()


def fill(store: HistoryStore, workspace: dict) -> tuple[str, list[float]]:
    """Returns the newest session, and how long each save took."""
    token_hash = hash_token(workspace["token"])

    def save(n: int) -> tuple[str, float]:
        batch = make_sample(workspace["id"], token_hash, datetime.now(UTC) - timedelta(hours=4 * n))
        new = str(uuid.uuid4())
        events = [
            dataclasses.replace(e, event_id=e.event_id.replace(batch.id, new)) for e in batch.events
        ]
        batch = dataclasses.replace(batch, id=new, events=events)
        started = time.perf_counter()
        store.save(batch)
        return new, (time.perf_counter() - started) * 1e3

    # Time the first ones alone, then add the rest together to save time.
    timed = [save(n) for n in range(20)]
    with ThreadPoolExecutor(6) as pool:
        list(pool.map(save, range(20, SESSIONS)))
    with store.engine.connect() as connection:
        connection.execution_options(isolation_level="AUTOCOMMIT").execute(text("ANALYZE"))
    return timed[0][0], [ms for _, ms in timed]


def reading(token: str, session_id: str) -> dict:
    one = f"/sessions/{session_id}"
    paths = {
        "list_100_sessions": "/sessions?limit=100",
        "details": one,
        "summary": f"{one}/summary",
        "volume_1m": f"{one}/volume?interval=1m",
        "volume_1h_colombo": f"{one}/volume?interval=1h&timezone=Asia/Colombo",
        "vehicles": f"{one}/vehicles",
        "directions": f"{one}/directions",
        "congestion_5m": f"{one}/congestion",
        "csv_1m": f"{one}/export.csv",
    }
    found = {}
    for name, path in paths.items():
        size, times = len(get(path, token)), []
        for _ in range(REPEATS):
            started = time.perf_counter()
            get(path, token)
            times.append((time.perf_counter() - started) * 1e3)
        found[name] = {**percentiles(times), "kb": round(size / 1e3, 1)}
    return found


async def stream(session: str, token: str, seconds: float, server: psutil.Process) -> dict:
    """Stream, then kill the server while it is counting."""
    jpegs, seen = crossing_jpegs(), []
    async with connect(f"ws://{BASE}/api/v1/ws/live/{session}", compression=None) as ws:
        await ws.send(json.dumps({"type": "start", "version": 2, "token": token}))
        await ws.recv()
        begin, frame, shown = time.perf_counter(), 0, -1
        while (now := time.perf_counter() - begin) < seconds:
            if int(now * 30) <= shown:  # wait for a new camera frame, as a browser does
                await asyncio.sleep(0.002)
                continue
            shown = int(now * 30)
            await ws.send(HEADER.pack(frame, now * 1e3) + jpegs[int(now * 30) % len(jpegs)])
            result = json.loads(await ws.recv())
            seen.append((now, result["counting"]["total"], result["counting"]["observed_ms"]))
            frame += 1
        for process in [*server.children(recursive=True), server]:
            process.kill()
    return {"crossings": seen[-1][1], "observed_ms": round(seen[-1][2])}


def crash(url: str) -> dict:
    with running_server("cpu", ROADLENS_DATABASE_URL=url) as (server, _, _):
        workspace = post("/api/v1/workspaces")
        token = workspace["token"]
        session = post("/api/v1/sessions", token, {"image_size": 320, **SETUP})["id"]
        try:
            shown = asyncio.run(stream(session, token, 13, psutil.Process(server.pid)))
        except psutil.NoSuchProcess as error:
            raise RuntimeError("the server ended by itself") from error
        server.wait()
        with running_server("cpu", ROADLENS_DATABASE_URL=url):
            item = json.loads(get("/sessions", token))["sessions"][0]
            summary = json.loads(get(f"/sessions/{session}/summary", token))
        engine = make_engine(url)
        with engine.connect() as connection:
            ids, events = connection.execute(
                text("SELECT count(track_id), count(*) FROM crossing_events WHERE session_id = :s"),
                {"s": session},
            ).one()
        engine.dispose()
    return {
        "last_shown_before_the_kill": shown,
        "found_after_restart": {
            "status": item["status"],
            "crossings": summary["crossings"],
            "observed_ms": summary["observed_ms"],
            "events": events,
            "temporary_ids": ids,
        },
        "observed_time_lost_s": round((shown["observed_ms"] - summary["observed_ms"]) / 1000, 2),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    jpegs, live = panned_jpegs(150), {}

    def speed() -> dict:
        run = asyncio.run(visitor(jpegs, 640, 6, 2))
        return {"fps": round(run["fps"], 1), "round_trip_ms": percentiles(run["round_trip"])}

    with running_server("cpu"):
        live["without_database"] = speed()
    with private_postgres() as url:
        migrate(url)
        store = HistoryStore(url)
        with running_server("cpu", ROADLENS_DATABASE_URL=url):
            live["with_database"] = speed()
            workspace = post("/api/v1/workspaces")
            session_id, saves = fill(store, workspace)
            reads = reading(workspace["token"], session_id)
        with store.engine.connect() as connection:
            rows = {
                name: connection.scalar(text(f"SELECT count(*) FROM {name}"))  # noqa: S608
                for name in ("monitoring_sessions", "traffic_aggregates", "crossing_events")
            }
            size = connection.scalar(text("SELECT pg_database_size(current_database())"))
            version = connection.scalar(text("SHOW server_version"))
        store.close()
        report = {
            "measured_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "input": "INVENTED history and SYNTHETIC frames; localhost; durable writes off, so "
            "saves are faster than on a normal server",
            "postgresql": version,
            "rows": rows,
            "database_mb": round(size / 1e6, 1),
            "save_whole_3_hour_session_ms": percentiles(saves),
            "read_ms": reads,
            "live": live,
            "killed_server": crash(url),
        }
    slowest = max(row["p95"] for row in reads.values())
    report["slowest_read_p95_ms"] = float(np.round(slowest, 1))
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
