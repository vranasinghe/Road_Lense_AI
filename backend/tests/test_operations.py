"""The scripts that look after a public server: what they notice, and what they refuse."""

import os
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest

from app.core.metrics import Metrics

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "infrastructure"))
import monitor  # noqa: E402


def samples(metrics):
    return monitor.parse(metrics.text().decode())


def test_speed_is_measured_between_two_looks():
    metrics = Metrics()
    metrics.gauge("live_sessions", "x", lambda: 2)
    for _ in range(500):
        metrics.frame_ms.observe(1500)  # before the first look, so it must not count
    before = samples(metrics)
    for i in range(3000):
        metrics.frame_ms.observe(180 if i % 10 == 0 else 45)
        metrics.inference_ms.observe(35)
    metrics.errors.labels("live").inc()
    found = monitor.rates(samples(metrics), before, seconds=300)
    assert found["frames"] == 3000
    assert found["frame_p95_ms"] == 200  # the edge of the bucket that holds 180
    assert found["inference_p95_ms"] == 40
    assert found["session_fps"] == 5.0
    assert found["errors"] == 1


def test_few_frames_or_a_new_session_say_nothing_about_speed():
    metrics = Metrics()
    live = [0]
    metrics.gauge("live_sessions", "x", lambda: live[0])
    before = samples(metrics)
    live[0] = 1
    metrics.frame_ms.observe(4000)
    found = monitor.rates(samples(metrics), before, seconds=300)
    assert "frame_p95_ms" not in found
    assert "session_fps" not in found


def test_limits_are_reported_once_when_a_problem_begins_and_when_it_ends():
    bad = monitor.judge({"disk_free_gb": 2, "session_fps": 9, "backup_hours": 30}, ["db is exited"])
    assert set(bad) == {"disk_free_gb", "backup_hours", "db is exited"}
    first = monitor.news({}, bad)
    assert "PROBLEM db is exited" in first
    assert "2 GB of disk left" in first
    assert monitor.news(bad, bad) == ""
    # A changed number is not news either
    assert monitor.news(bad, {**bad, "disk_free_gb": "1.9 GB of disk left"}) == ""
    assert monitor.news(bad, {}).count("OK again") == 3


def test_every_limit_is_a_value_that_is_measured():
    source = (ROOT / "infrastructure/monitor.py").read_text(encoding="utf-8")
    for name in monitor.LIMITS:
        written = "{name}_hours" if name.endswith("_hours") else name
        assert source.count(f'"{written}"') >= 2 or written == "{name}_hours", name


def test_a_job_that_never_ran_is_a_problem(tmp_path, monkeypatch):
    monkeypatch.setattr(monitor, "STATE", tmp_path)
    monkeypatch.setattr(monitor, "containers", lambda: ({}, ["web is missing"]))
    monkeypatch.delenv("ROADLENS_DOMAIN", raising=False)
    old = tmp_path / "backup"
    old.touch()
    os.utime(old, (time.time() - 30 * 3600,) * 2)
    values, broken, _ = monitor.look({})
    assert values["backup_hours"] == 30
    assert {"offsite never succeeded", "deletions never succeeded", "web is missing"} <= set(broken)


def test_news_that_could_not_be_sent_is_sent_later(tmp_path, monkeypatch):
    sent = []

    def tell(text):
        if len(sent) == 0:
            sent.append("lost")
            raise OSError
        sent.append(text)

    monkeypatch.setattr(monitor, "STATE", tmp_path)
    monkeypatch.setattr(monitor, "look", lambda before: ({}, ["db is exited"], {"x": 1.0}))
    monkeypatch.setattr(monitor, "tell", tell)
    monkeypatch.setattr(sys, "argv", ["monitor.py"])
    monkeypatch.delenv("ROADLENS_PING_URL", raising=False)
    with pytest.raises(SystemExit, match="could not be sent"):
        monitor.main()
    monitor.main()
    monitor.main()
    assert sent == ["lost", "RoadLens\nPROBLEM db is exited"]


@pytest.mark.skipif(sys.platform == "win32", reason="needs a Linux shell")
@pytest.mark.parametrize(
    "command",
    [
        "",
        "bash",
        "cd roadlens && ./infrastructure/deploy.sh main",
        f"cd roadlens && ./infrastructure/deploy.sh {'a' * 40}; id",
        f"cd roadlens && ./infrastructure/deploy.sh {'a' * 40}\nid",
        f"x cd roadlens && ./infrastructure/deploy.sh {'a' * 40}",
    ],
)
def test_the_deploy_key_can_do_nothing_else(command):
    done = subprocess.run(  # noqa: S603
        ["/bin/bash", str(ROOT / "infrastructure/ssh-deploy.sh")],
        env={"SSH_ORIGINAL_COMMAND": command, "PATH": "/nowhere"},
        capture_output=True,
        text=True,
    )
    assert done.returncode == 1
    assert done.stderr == "This key can only deploy\n"


def test_the_deploy_key_accepts_exactly_what_the_workflow_sends():
    workflow = (ROOT / ".github/workflows/deploy.yml").read_text(encoding="utf-8")
    sent = re.search(r'"\$TARGET" "(.+) \$COMMIT"', workflow)
    assert sent is not None
    script = (ROOT / "infrastructure/ssh-deploy.sh").read_text(encoding="utf-8")
    pattern = re.search(r"=~ \^(.+?)\\ \(\[0-9a-f\]\{40\}\)\$ ", script)
    assert pattern is not None
    assert re.sub(r"\\(.)", r"\1", pattern[1]) == sent[1]
