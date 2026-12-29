"""Looks after a RoadLens server: every five minutes, on the server itself, without extra services.

Prints one line of JSON, and tells the owner when a problem begins or ends. It needs only Python and
Docker. A server that is down cannot report itself, so ROADLENS_PING_URL is called after every look:
a free outside service such as healthchecks.io then notices when the calls stop.

No visitor's address, session or token is read or sent.
"""

import json
import os
import re
import shutil
import socket
import ssl
import subprocess
import sys
import time
import urllib.request
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

STATE = Path(os.environ.get("STATE_DIRECTORY", Path.home() / ".local/state/roadlens"))
PROJECT = os.environ.get("ROADLENS_PROJECT", "roadlens")
HOUR = 3600

# Name: (limit, True if more is worse, what to say). The two for frames follow from the five frames
# a second that one session needs. Set them again from the server's own measurements.
LIMITS: dict[str, tuple[float, bool, str]] = {
    "disk_free_gb": (4, False, "GB of disk left. Remove old images"),
    "memory_free_mb": (300, False, "MB of memory left on the server"),
    "backend_memory_share": (0.9, True, "of the server program's memory limit is used"),
    "frame_p95_ms": (200, True, "ms for 95% of live frames"),
    "session_fps": (5, False, "analysed frames a second for each live session"),
    "errors": (0, True, "unexpected errors since the last look"),
    "restarts": (0, True, "container restarts since the last look"),
    "certificate_days": (14, False, "days until the certificate ends. It should have been renewed"),
    "backup_hours": (26, True, "hours since the last backup"),
    "offsite_hours": (26, True, "hours since a backup last left the server"),
    "deletions_hours": (3, True, "hours since the list of deletions last left the server"),
}
SAMPLE = re.compile(r"^(\w+)(?:\{(.*)\})? (\S+)$", re.M)


def parse(text: str) -> dict[str, float]:
    """Prometheus text, as {name{labels}: value}."""
    return {
        f"{name}{{{labels}}}" if labels else name: float(value)
        for name, labels, value in SAMPLE.findall(text)
    }


def total(samples: Mapping[str, float], name: str) -> float:
    return sum(v for k, v in samples.items() if k.split("{")[0] == name)


def quantile(now: Mapping[str, float], before: Mapping[str, float], name: str, q: float) -> float:
    """The upper edge of the bucket that holds this quantile, for what came since the last look."""
    buckets = []
    for key, value in now.items():
        if key.startswith(f"{name}_bucket{{"):
            edge = re.search(r'le="([^"]+)"', key)
            assert edge is not None  # noqa: S101
            buckets.append((float(edge[1]), value - before.get(key, 0)))
    buckets.sort()
    if not buckets or buckets[-1][1] <= 0:
        return 0
    return next(edge for edge, count in buckets if count >= q * buckets[-1][1])


def rates(
    now: Mapping[str, float], before: Mapping[str, float], seconds: float
) -> dict[str, float]:
    """What the metrics say about the time between two looks. Totals begin at 0 after a restart."""
    if total(now, "process_start_time_seconds") != total(before, "process_start_time_seconds"):
        before = {}
        seconds = min(seconds, time.time() - total(now, "process_start_time_seconds"))
    name = "roadlens_live_frame_ms"
    frames = total(now, f"{name}_count") - total(before, f"{name}_count")
    found = {
        "live_sessions": total(now, "roadlens_live_sessions"),
        "frames": frames,
        "errors": total(now, "roadlens_unexpected_errors_total")
        - total(before, "roadlens_unexpected_errors_total"),
        "refused": total(now, "roadlens_refused_total") - total(before, "roadlens_refused_total"),
        "frames_dropped": total(now, "roadlens_live_frames_dropped_total")
        - total(before, "roadlens_live_frames_dropped_total"),
    }
    if frames >= 100:  # noqa: PLR2004  (fewer say little)
        found["frame_p95_ms"] = quantile(now, before, name, 0.95)
        found["inference_p95_ms"] = quantile(now, before, "roadlens_inference_ms", 0.95)
    was, is_now = total(before, "roadlens_live_sessions"), found["live_sessions"]
    if was == is_now > 0 and seconds > 0:  # a session that began in between says nothing on speed
        found["session_fps"] = round(frames / seconds / is_now, 1)
    return found


def judge(values: Mapping[str, float], broken: list[str]) -> dict[str, str]:
    problems = dict.fromkeys(broken, "")
    for name, (limit, more_is_worse, words) in LIMITS.items():
        value = values.get(name)
        if value is not None and (value > limit if more_is_worse else value < limit):
            problems[name] = f"{value:g} {words}"
    return problems


def run(*command: str) -> str:
    return subprocess.run(  # noqa: S603
        command, capture_output=True, text=True, check=True, timeout=30
    ).stdout


def containers() -> tuple[dict[str, dict[str, Any]], list[str]]:
    ids = run("docker", "ps", "-aq", "--filter", f"label=com.docker.compose.project={PROJECT}")
    found, broken = {}, []
    for item in json.loads(run("docker", "inspect", *ids.split())) if ids.split() else []:
        found[item["Config"]["Labels"]["com.docker.compose.service"]] = item
    for name in ("web", "backend", "db"):
        state = found.get(name, {}).get("State", {})
        if state.get("Health", {}).get("Status") not in ("healthy", "starting"):
            broken.append(f"{name} is {state.get('Health', state).get('Status', 'missing')}")
    return found, broken


METRICS = """
import os, urllib.request as u
key = {'Authorization': 'Bearer ' + os.environ['ROADLENS_METRICS_TOKEN']}
print(u.urlopen(u.Request('http://127.0.0.1:8000/metrics', headers=key), timeout=5).read().decode())
"""


def public(domain: str) -> dict[str, Any]:
    """What a visitor gets: the page's own server status, and how long the certificate lasts."""
    with urllib.request.urlopen(f"https://{domain}/health/ready", timeout=10) as answer:  # noqa: S310
        body = json.load(answer)
    context = ssl.create_default_context()
    with (
        socket.create_connection((domain, 443), 10) as plain,
        context.wrap_socket(plain, server_hostname=domain) as secure,
    ):
        ends = ssl.cert_time_to_seconds(secure.getpeercert()["notAfter"])  # type: ignore[index, arg-type]
    return {"history": body["history"], "certificate_days": round((ends - time.time()) / 86400, 1)}


def look(before: dict[str, Any]) -> tuple[dict[str, Any], list[str], dict[str, float]]:
    values: dict[str, Any] = {"disk_free_gb": round(shutil.disk_usage("/").free / 1e9, 1)}
    broken: list[str] = []
    metrics: dict[str, float] = {}

    def attempt(what: str, part: Callable[[], None]) -> None:
        try:
            part()
        except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
            broken.append(f"{what} ({type(error).__name__})")

    def memory() -> None:
        lines = dict(re.findall(r"(\w+):\s+(\d+)", Path("/proc/meminfo").read_text()))
        values["memory_free_mb"] = int(lines["MemAvailable"]) // 1024
        values["load_1m"] = float(Path("/proc/loadavg").read_text().split()[0])

    def docker() -> None:
        found, bad = containers()
        broken.extend(bad)
        # A new version makes new containers, which begin at 0 again.
        restarts = {c["Id"][:12]: c["RestartCount"] for c in found.values()}
        old = before.get("restarts", {})
        values["restart_counts"] = restarts
        values["restarts"] = sum(max(0, n - old.get(i, 0)) for i, n in restarts.items())
        if "backend" in found:
            inside = run("docker", "exec", found["backend"]["Id"], "cat", *CGROUP).split()
            values["backend_memory_mb"] = round(int(inside[0]) / 2**20)
            values["backend_memory_share"] = round(int(inside[0]) / int(inside[1]), 2)
            environment = " ".join(found["backend"]["Config"]["Env"])
            if "ROADLENS_METRICS_TOKEN=" in environment:
                text = run("docker", "exec", found["backend"]["Id"], "python", "-c", METRICS)
                metrics.update(parse(text))
                seconds = time.time() - before.get("time", 0)
                values.update(rates(metrics, before.get("metrics", {}), seconds))
            else:
                broken.append("ROADLENS_METRICS_TOKEN is not set, so nothing measures speed")

    def visitor() -> None:
        values.update(public(os.environ["ROADLENS_DOMAIN"]))
        if values.pop("history") != "available":
            broken.append("history is unavailable")

    def backups() -> None:
        for name in ("backup", "offsite", "deletions"):
            file = STATE / name
            if file.exists():
                values[f"{name}_hours"] = round((time.time() - file.stat().st_mtime) / HOUR, 1)
            else:
                broken.append(f"{name} never succeeded")

    attempt("memory cannot be read", memory)
    attempt("Docker does not answer", docker)
    if os.environ.get("ROADLENS_DOMAIN"):
        attempt("the public address does not answer", visitor)
    attempt("backups cannot be checked", backups)
    return values, broken, metrics


CGROUP = ("/sys/fs/cgroup/memory.current", "/sys/fs/cgroup/memory.max")


def tell(text: str) -> None:
    address = os.environ.get("ROADLENS_ALERT_URL")
    if address:
        request = urllib.request.Request(address, data=text.encode(), method="POST")  # noqa: S310
        urllib.request.urlopen(request, timeout=10).close()  # noqa: S310


def news(before: Mapping[str, str], now: Mapping[str, str]) -> str:
    """Only what changed, so that a long problem is not reported every five minutes."""
    began = [f"PROBLEM {name}: {now[name]}".rstrip(": ") for name in now if name not in before]
    ended = [f"OK again: {name}" for name in before if name not in now]
    return "\n".join(began + ended)


def main() -> None:
    if sys.argv[1:2] == ["tell"]:  # from systemd, when another job fails
        tell("RoadLens: " + " ".join(sys.argv[2:]))
        return
    STATE.mkdir(parents=True, exist_ok=True)
    file = STATE / "monitor.json"
    before = json.loads(file.read_text()) if file.exists() else {}
    values, broken, metrics = look(before)
    problems = judge(values, broken)
    restarts = values.pop("restart_counts", before.get("restarts", {}))
    print(json.dumps({**values, "problems": problems}))
    changed = news(before.get("problems", {}), problems)
    told = problems
    failed = None
    if changed:
        try:
            tell("RoadLens\n" + changed)
        except OSError as error:  # the same news is sent again after the next look
            told, failed = before.get("problems", {}), error
    state = {"time": time.time(), "metrics": metrics, "restarts": restarts, "problems": told}
    part = file.with_suffix(".part")
    part.write_text(json.dumps(state))
    part.replace(file)
    if failed:
        raise SystemExit(f"The alert could not be sent: {type(failed).__name__}")
    if os.environ.get("ROADLENS_PING_URL"):
        urllib.request.urlopen(os.environ["ROADLENS_PING_URL"], timeout=10).close()  # noqa: S310


if __name__ == "__main__":
    main()
