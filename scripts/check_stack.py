# ruff: noqa: S101, S608  (it only asserts, and its queries hold only its own IDs)
"""Check the running containers from outside, as a visitor and as an operator.

    docker compose up --build --wait
    cd backend && uv run python ../scripts/check_stack.py --output ../stack.json

It restarts, stops and kills RoadLens' own containers, and replaces its database by a backup. So it
refuses to run against anything but the testing environment on this computer. All input is
SYNTHETIC. It needs three-second waits for saving, so it takes a few minutes.
"""

import argparse
import json
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path
from typing import ClassVar

from benchmark import crossing_jpegs, panned_jpegs
from websockets.exceptions import ConnectionClosed, InvalidStatus
from websockets.sync.client import connect

from app.services.frames import HEADER

ROOT = Path(__file__).resolve().parents[1]
HOST = "127.0.0.1:8080"  # not localhost: Windows tries IPv6 first, for two seconds
DONE = ("completed", "failed")
TOOL = ("run", "--rm", "-T", "--entrypoint")
LINE = {"name": "Line", "a": {"x": 0.5, "y": 0.05}, "b": {"x": 0.5, "y": 0.95}}
VIDEO = ROOT / "backend/tests/fixtures"
checks: list[tuple[str, Callable[[], object]]] = []


def check(function: Callable[[], object]) -> Callable[[], object]:
    checks.append((function.__name__.replace("_", " "), function))
    return function


def compose(*arguments: str, ok: bool = True) -> str:
    done = subprocess.run(  # noqa: S603
        ["docker", "compose", *arguments],  # noqa: S607
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if ok and done.returncode:
        raise AssertionError(f"{' '.join(arguments)}: {done.stderr[-800:]}")
    return done.stdout + done.stderr


def sql(query: str) -> str:
    command = ("exec", "-T", "db", "psql", "-U", "postgres", "-d", "roadlens", "-Atc", query)
    return compose(*command).strip()


def call(
    method: str,
    path: str,
    token: str | None = None,
    body: object = None,
    data: bytes | None = None,
    **headers: str,
) -> tuple[int, dict[str, str], bytes]:
    if body is not None:
        data, headers = json.dumps(body).encode(), {"Content-Type": "application/json", **headers}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    headers = {name.replace("_", "-"): value for name, value in headers.items()}
    request = urllib.request.Request(  # noqa: S310
        f"http://{HOST}{path}", data=data, method=method, headers=headers
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as answer:  # noqa: S310
            return answer.status, {k.lower(): v for k, v in answer.headers.items()}, answer.read()
    except urllib.error.HTTPError as error:
        return error.code, {k.lower(): v for k, v in error.headers.items()}, error.read()


def workspace() -> str:
    while (answer := call("POST", "/api/v1/workspaces"))[0] == 429:
        time.sleep(2)  # ten a minute for each visitor
    status, _, body = answer
    assert status == 201, body
    return json.loads(body)["token"]


def session(token: str, **body: object) -> str:
    status, _, answer = call("POST", "/api/v1/sessions", token, {"lines": [LINE], **body})
    assert status == 201, answer
    return json.loads(answer)["id"]


def read_session(token: str, session_id: str) -> dict:
    status, _, body = call("GET", f"/api/v1/sessions/{session_id}", token)
    assert status == 200, body
    return json.loads(body)


def wait_until(what: str, true: Callable[[], bool], seconds: float = 60) -> float:
    started = time.monotonic()
    while time.monotonic() - started < seconds:
        try:
            if true():
                return round(time.monotonic() - started, 1)
        except (OSError, AssertionError, ValueError, TypeError):  # such as a page saying 502
            pass
        time.sleep(0.25)
    raise AssertionError(f"not within {seconds} s: {what}")


def ready() -> dict:
    return json.loads(call("GET", "/health/ready")[2])


class Live:
    """One camera session that behaves like the browser."""

    open: ClassVar[list["Live"]] = []

    def __init__(self, token: str, session_id: str, origin: str = f"http://{HOST}") -> None:
        address = f"ws://{HOST}/api/v1/ws/live/{session_id}"
        self.socket = connect(address, origin=origin, compression=None).__enter__()  # type: ignore[arg-type]
        self.socket.send(json.dumps({"type": "start", "version": 2, "token": token}))
        self.first = json.loads(self.socket.recv(10))
        self.next = self.first.get("next_frame_id", 0)
        self.due = time.monotonic()
        Live.open.append(self)

    def frame(self, jpeg: bytes) -> dict:
        # The server refuses more than 30 frames a second, and a fast computer can answer sooner.
        time.sleep(max(0, self.due - time.monotonic()))
        self.due = time.monotonic() + 1 / 28
        self.socket.send(HEADER.pack(self.next, self.next * 1000 / 30) + jpeg)
        self.next += 1
        return json.loads(self.socket.recv(20))

    def stop(self) -> dict:
        Live.open.remove(self)
        self.socket.send(json.dumps({"type": "stop", "dropped_frames": 0}))
        while (message := json.loads(self.socket.recv(20)))["type"] != "ended":
            pass
        self.socket.close()
        return message


def counted_session(token: str, frames: int = 260) -> tuple[str, dict]:
    session_id = session(token)
    live = Live(token, session_id)
    pictures = crossing_jpegs()
    for i in range(frames):
        assert live.frame(pictures[i % len(pictures)])["type"] == "result"
    return session_id, live.stop()


def backup() -> str:
    found = re.search(
        r"^roadlens-\d{8}T\d{6}Z\.sql\.gz$", compose("run", "--rm", "-T", "backup"), re.M
    )
    assert found, "no backup file was named"
    return found[0]


def totals() -> str:
    """Everything that is saved, as one comparable text."""
    tables = sql(
        "select string_agg(relname || '=' || (xpath('/row/n/text()', query_to_xml("
        "format('select md5(string_agg(t::text, chr(10) order by t::text)) || count(*) as n "
        "from %I t', relname), false, true, '')))[1]::text, chr(10) order by relname) "
        "from pg_class where relkind = 'r' and relnamespace = 'public'::regnamespace"
    )
    assert tables.count("\n") >= 3, tables
    return tables


@check
def only_the_web_port_is_open() -> object:
    rows = [json.loads(line) for line in compose("ps", "--format", "json").splitlines()]
    open_ports = {
        row["Service"]: [p["PublishedPort"] for p in row["Publishers"] or [] if p["PublishedPort"]]
        for row in rows
    }
    assert {name for name, ports in open_ports.items() if ports} == {"web"}, open_ports
    return open_ports


@check
def containers_have_no_special_rights() -> object:
    found = {}
    for name in ("backend", "web", "db"):
        container = compose("ps", "-q", name).strip()
        raw = subprocess.run(  # noqa: S603
            ["docker", "inspect", container],  # noqa: S607
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        state = json.loads(raw)[0]
        host = state["HostConfig"]
        assert host["ReadonlyRootfs"] and host["CapDrop"] == ["ALL"], name
        assert host["Memory"] > 0 and host["PidsLimit"] > 0, name
        user = compose("exec", "-T", name, "id", "-u").strip()
        assert user != "0", name
        found[name] = f"user {user}"
    blocked = compose("exec", "-T", "backend", "sh", "-c", "touch /app/x", ok=False)
    assert "Read-only" in blocked, blocked
    code = "import socket; socket.create_connection(('1.1.1.1', 443), 3)"
    assert "Error" in compose("exec", "-T", "backend", "python", "-c", code, ok=False)
    return found


@check
def pages_have_a_strict_policy() -> object:
    for path in ("/", "/video", "/history", "/about"):
        status, headers, body = call("GET", path)
        policy = headers["content-security-policy"]
        scripts = policy.split("script-src")[1].split(";")[0]
        assert status == 200 and b"RoadLens" in body, path
        assert "unsafe-inline" not in scripts and "sha256-" in scripts, policy
        assert "frame-ancestors 'none'" in policy
        assert headers["x-content-type-options"] == "nosniff"
        assert headers["permissions-policy"].startswith("camera=(self)")
        assert "server" not in headers, headers
    assert call("GET", "/history/")[0] == 200, "an address with a slash at the end"
    status, headers, _ = call("GET", "/nowhere")
    assert status == 404 and "content-security-policy" in headers
    return "4 pages and the 404 page"


@check
def private_parts_are_not_reachable() -> object:
    for path in ("/metrics", "/docs", "/openapi.json", "/api/v1/openapi.json", "/.env"):
        assert call("GET", path)[0] == 404, path
    assert call("POST", "/api/v1/detections", data=b"x", Content_Type="image/jpeg")[0] == 404
    return "metrics, API pages, settings and the picture endpoint answer 404"


@check
def other_websites_cannot_open_the_stream() -> object:
    token = workspace()
    try:
        Live(token, session(token), origin="https://elsewhere.example")
    except InvalidStatus as error:
        assert error.response.status_code == 403
        return "HTTP 403"
    raise AssertionError("accepted")


@check
def a_live_session_counts_and_is_saved() -> object:
    token = workspace()
    session_id, ended = counted_session(token)
    assert ended["counting"]["total"] == 2, ended["counting"]["total"]
    wait_until(
        "saved",
        lambda: sql(f"select count(*) from monitoring_sessions where id='{session_id}'") == "1",
    )
    compose("restart", "backend")
    seconds = wait_until("ready again", lambda: ready()["history"] == "available")
    kept = json.loads(call("GET", "/api/v1/history/sessions", token)[2])
    assert session_id in json.dumps(kept)
    return {"crossings": 2, "restart_to_ready_s": seconds}


@check
def a_second_session_from_the_same_visitor_waits() -> object:
    token, other = workspace(), workspace()
    live = Live(token, session(token))
    try:
        try:
            second = Live(other, session(other))
            raise AssertionError(second.first)
        except ConnectionClosed as closed:
            assert closed.rcvd is not None and closed.rcvd.code == 4430, closed
    finally:
        live.stop()
    return "close code 4430"


def upload(token: str, name: str, kind: str) -> tuple[str, int, bytes]:
    session_id = session(token, source="upload")
    data = (VIDEO / name).read_bytes()
    path = f"/api/v1/sessions/{session_id}/video"
    status, _, body = call("POST", path, token, data=data, Content_Type=kind)
    return session_id, status, body


def held_files() -> str:
    return compose("exec", "-T", "backend", "ls", "/uploads").strip()


@check
def an_uploaded_video_is_analysed_and_deleted() -> object:
    results = {}
    for file in sorted(VIDEO.glob("*.mp4")):
        token = workspace()
        session_id, status, body = upload(token, file.name, "video/mp4")
        if status == 202:
            path = f"/api/v1/sessions/{session_id}/video"
            wait_until("analysed", lambda p=path, t=token: status_of(p, t) in DONE)
            results[file.name] = status_of(path, token)
        else:
            results[file.name] = json.loads(body)["code"]
        assert held_files() == "", file.name
    assert "completed" in results.values(), results
    token = workspace()
    session_id = session(token, source="upload")
    path = f"/api/v1/sessions/{session_id}/video"
    status, _, body = call("POST", path, token, data=b"\0" * 5000, Content_Type="video/mp4")
    assert (status, json.loads(body)["code"]) == (415, "unsupported_video")
    return results


def status_of(path: str, token: str) -> str:
    return json.loads(call("GET", path, token)[2])["status"]


@check
def the_video_decoder_cannot_take_all_memory() -> object:
    code = (
        "from app.vision.video_decoder import confine; confine();"
        "print(open('/proc/self/oom_score_adj').read()); bytearray(2 * 10**9)"
    )
    answer = compose("exec", "-T", "backend", "python", "-c", code, ok=False)
    assert "1000" in answer and "MemoryError" in answer, answer
    return "2 GB refused; it is stopped before the server"


@check
def too_much_data_is_refused() -> object:
    token = workspace()
    big = call("POST", "/api/v1/sessions", token, data=b"x" * 70_000)
    assert big[0] == 413, big
    return "HTTP 413"


@check
def a_kill_during_a_session_loses_little_and_leaves_no_file() -> object:
    token = workspace()
    session_id = session(token)
    live = Live(token, session_id)
    pictures = crossing_jpegs()
    started = time.monotonic()
    count = 0
    while time.monotonic() - started < 14:  # long enough for a crossing and a save
        live.frame(pictures[count % len(pictures)])
        count += 1
    compose("exec", "-T", "backend", "sh", "-c", "echo leftover > /uploads/video-left")
    compose("kill", "-s", "KILL", "backend")
    page = call("GET", "/")[0]
    answer = call("GET", "/health/ready")[0]
    compose("up", "-d", "--no-build", "backend")
    seconds = wait_until("ready again", lambda: ready()["history"] == "available")
    row = sql(
        f"select status, processed_frames from monitoring_sessions where id='{session_id}'"
    ).split("|")
    assert row[0] == "interrupted", row
    assert held_files() == ""
    assert page == 200 and answer >= 500
    return {"frames_sent": count, "frames_saved": int(row[1]), "restart_to_ready_s": seconds}


@check
def the_database_can_go_away_and_come_back() -> object:
    token = workspace()
    session_id = session(token)
    live = Live(token, session_id)
    pictures = crossing_jpegs()
    for i in range(30):
        live.frame(pictures[i])
    compose("stop", "db")
    for i in range(30, 260):  # monitoring goes on
        assert live.frame(pictures[i % len(pictures)])["type"] == "result"
    wait_until("reported", lambda: ready()["history"] == "unavailable")
    assert ready()["status"] == "ready"
    ended = live.stop()
    compose("start", "db")
    seconds = wait_until("back", lambda: ready()["history"] == "available")
    frames = f"select processed_frames from monitoring_sessions where id='{session_id}'"
    wait_until("saved late", lambda: sql(frames) == "260")
    return {"crossings": ended["counting"]["total"], "back_after_s": seconds}


@check
def a_backup_restores_the_same_totals() -> object:
    before = totals()
    name = backup()
    token = workspace()
    counted_session(token, 130)
    wait_until("changed", lambda: totals() != before)
    damaged = compose("run", "--rm", "-T", "restore", "roadlens-missing.sql.gz", ok=False)
    assert "Restored" not in damaged
    compose("stop", "backend")
    changed = totals()
    assert changed != before
    assert f"Restored {name}" in compose("run", "--rm", "-T", "restore", name)
    assert totals() == before
    compose("up", "-d", "--no-build", "backend")
    wait_until("ready again", lambda: ready()["history"] == "available")
    rows = {line.split("=")[0]: int(line[line.index("=") + 33 :]) for line in before.splitlines()}
    return {"file": name, "rows": rows, "identical": True}


@check
def a_backup_cannot_follow_a_running_vehicle() -> object:
    token = workspace()
    live = Live(token, session(token))
    pictures = crossing_jpegs()
    for i in range(150):
        live.frame(pictures[i])
    numbers = "select count(*) from crossing_events where track_id is not null"
    wait_until("a crossing is saved", lambda: sql(numbers) != "0")
    name = backup()
    live.stop()
    wait_until("erased at the end", lambda: sql(numbers) == "0")
    compose("stop", "backend")
    compose("run", "--rm", "-T", "restore", name)
    assert sql(numbers) == "0"
    assert sql("select count(*) from crossing_events") != "0"
    compose("up", "-d", "--no-build", "backend")
    wait_until("ready again", lambda: ready()["history"] == "available")
    return "crossings are in the backup, temporary vehicle numbers are not"


@check
def a_restore_does_not_bring_back_what_visitors_deleted() -> object:
    token, leaver = workspace(), workspace()
    kept, deleted = counted_session(token, 90)[0], counted_session(token, 90)[0]
    gone = counted_session(leaver, 90)[0]
    stored = f"select count(*) from monitoring_sessions where id in ('{kept}','{deleted}','{gone}')"
    wait_until("saved", lambda: sql(stored) == "3")
    name = backup()
    inside = f"gunzip -c /backups/{name} | grep -c -e '^{deleted}' -e '^{gone}'"
    found = re.search(r"^(\d+)$", compose(*TOOL, "sh", "backup", "-c", inside), re.M)
    assert found and int(found[1]) >= 2
    assert call("DELETE", f"/api/v1/sessions/{deleted}", token)[0] == 204
    assert call("DELETE", "/api/v1/workspaces/current", leaver)[0] == 204

    def restored() -> None:
        assert f"Restored {name}" in compose("run", "--rm", "-T", "restore", name)
        assert sql(stored) == "1"
        for part in ("crossing_events", "traffic_aggregates", "source_configurations"):
            left = f"select count(*) from {part} where session_id in ('{deleted}','{gone}')"
            assert sql(left) == "0", part

    compose("stop", "backend")
    restored()
    restored()  # the restored database still knows
    # A new database, as after losing the server, knows nothing by itself.
    lost = "rm -f /backups/deletions.tsv; echo another >/backups/$0.database"
    compose("run", "--rm", "-T", "deletions")
    compose(*TOOL, "sh", "backup", "-c", "cp /backups/deletions.tsv /backups/copied")
    compose(*TOOL, "sh", "backup", "-c", lost, name)
    sql("truncate deletions")
    refused = compose("run", "--rm", "-T", "restore", name, ok=False)
    assert "could bring that back" in refused and "Restored" not in refused, refused
    assert sql(stored) == "1"
    compose(*TOOL, "sh", "backup", "-c", "mv /backups/copied /backups/deletions.tsv")
    restored()
    compose("up", "-d", "--no-build", "backend")
    wait_until("ready again", lambda: ready()["history"] == "available")
    assert call("GET", f"/api/v1/history/sessions/{deleted}", token)[0] == 404
    listed = call("GET", "/api/v1/history/sessions", token)[2].decode()
    assert kept in listed and deleted not in listed
    assert call("GET", "/api/v1/history/sessions", leaver)[0] == 401
    return "deleted session and workspace stay deleted; without a record the restore is refused"


@check
def a_polite_stop_is_quick_and_clean() -> object:
    token = workspace()
    live = Live(token, session(token))
    live.frame(panned_jpegs(2)[0])
    started = time.monotonic()
    compose("stop", "backend")
    seconds = round(time.monotonic() - started, 1)
    log = compose("logs", "--no-log-prefix", "--tail", "20", "backend")
    assert '"event": "service_stopped"' in log, log[-600:]
    assert "history_lost" not in log
    compose("up", "-d", "--no-build", "backend")
    wait_until("ready again", lambda: ready()["status"] == "ready")
    return {"seconds": seconds}


@check
def logs_are_json_without_addresses_or_tokens() -> object:
    token = workspace()
    counted_session(token, 5)
    lines = compose("logs", "--no-log-prefix", "backend").splitlines()
    for line in lines:
        json.loads(line)
    text = "\n".join(lines) + compose("logs", "--no-log-prefix", "web")
    assert token not in text
    assert "10.203.57." not in text and "Bearer" not in text
    assert "remote_ip" not in text
    return {"server_lines": len(lines)}


UNSAFE = {
    "unapproved model": {
        "ROADLENS_MODEL": "roadlens7s-1.0",
        "ROADLENS_ALLOW_UNAPPROVED_MODEL": "true",
    },
    "own weights": {"ROADLENS_WEIGHTS_PATH": "/tmp/x.pt", "ROADLENS_WEIGHTS_SHA256": "0" * 64},  # noqa: S108
    "http address": {"ROADLENS_ALLOWED_ORIGINS": '["http://roadlens.example"]'},
    "all proxies": {"ROADLENS_TRUSTED_PROXIES": '["0.0.0.0/0"]'},
    "production without a commit": {"ROADLENS_ENVIRONMENT": "production", "ROADLENS_COMMIT": ""},
}


@check
def unsafe_settings_do_not_start() -> object:
    results: dict[str, str] = {}

    def attempt(name: str, settings: dict[str, str]) -> None:
        values = [part for k, v in settings.items() for part in ("-e", f"{k}={v}")]
        results[name] = compose("run", "--rm", "-T", "--no-deps", *values, "backend", ok=False)

    threads = [threading.Thread(target=attempt, args=item) for item in UNSAFE.items()]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    for name in UNSAFE:
        assert "RoadLens did not start" in results[name], (name, results[name][-400:])
        assert "service_starting" not in results[name]
    return list(UNSAFE)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path)
    parser.add_argument("--only", help="run the checks whose name contains this")
    args = parser.parse_args()
    environment = compose("exec", "-T", "backend", "printenv", "ROADLENS_ENVIRONMENT").strip()
    if environment != "testing":
        sys.exit("This would damage a real server. Start docker-compose.yml alone first.")
    results, failed = {}, 0
    for name, function in checks:
        if args.only and args.only not in name:
            continue
        started = time.monotonic()
        try:
            outcome = {"status": "PASS", "detail": function()}
        except Exception as error:
            failed += 1
            outcome = {"status": "FAIL", "detail": f"{type(error).__name__}: {error}"[:1500]}
            compose("up", "-d", "--no-build", "--wait", "db", "backend", ok=False)
            for live in list(Live.open):  # or the next checks would be refused as well
                with suppress(Exception):
                    live.stop()
        outcome["seconds"] = round(time.monotonic() - started, 1)
        results[name] = outcome
        print(
            f"{outcome['status']} {name} ({outcome['seconds']} s): {outcome['detail']}", flush=True
        )
    if args.output:
        args.output.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
