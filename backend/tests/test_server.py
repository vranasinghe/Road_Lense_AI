"""The real server process over a real socket, started exactly as in production."""

import json
import os
import socket
import subprocess
import sys
import time
import urllib.request

import pytest
from conftest import packet
from websockets.exceptions import ConnectionClosed
from websockets.sync.client import connect

from app.core.config import Settings

pytestmark = [
    pytest.mark.model,
    pytest.mark.skipif(
        not Settings().weights_path.is_file(), reason="run scripts/fetch_weights.py"
    ),
]


def test_real_server_streams_limits_and_keeps_addresses_out_of_logs():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    process = subprocess.Popen(  # noqa: S603
        [sys.executable, "-m", "app"],
        env={**os.environ, "ROADLENS_PORT": str(port), "ROADLENS_DEVICE": "cpu"},
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )

    def call(method, path, token=None, body=None):
        request = urllib.request.Request(  # noqa: S310
            f"http://127.0.0.1:{port}{path}",
            method=method,
            data=json.dumps(body).encode() if body is not None else None,
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
        )
        with urllib.request.urlopen(request, timeout=5) as response:  # noqa: S310
            return json.load(response)

    try:
        for _ in range(120):
            try:
                call("GET", "/health/ready")
                break
            except OSError:
                time.sleep(0.25)
        token = call("POST", "/api/v1/workspaces")["token"]
        session_id = call("POST", "/api/v1/sessions", token, {})["id"]
        url = f"ws://127.0.0.1:{port}/api/v1/ws/live/{session_id}"
        start = json.dumps({"type": "start", "version": 2, "token": token})
        with connect(url) as ws:
            ws.send(start)
            assert json.loads(ws.recv(5))["type"] == "ready"
            ws.send(packet(0))
            assert json.loads(ws.recv(5))["type"] == "result"
            # The server refuses from the size alone, so the connection can end while still sending.
            with pytest.raises(ConnectionClosed):
                ws.send(b"\x00" * (2 * 1024 * 1024))  # over the server's hard limit
                ws.recv(5)
        with connect(url) as ws:  # the session survives and can be resumed
            ws.send(start)
            assert json.loads(ws.recv(5))["resumed"] is True
    finally:
        process.terminate()
        output, _ = process.communicate(timeout=15)
    assert session_id in output
    # Checked here because the reset can reach the client before the close code does.
    assert '"close_code": 1009' in output
    assert "127.0.0.1" not in output
    assert token not in output
