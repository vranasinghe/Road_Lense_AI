"""A throw-away PostgreSQL for tests: its own data folder and port, deleted afterwards.

It never touches a PostgreSQL that already runs as a service. It listens on this computer only, and
holds only test data, so it needs no password.

    python ../scripts/private_postgres.py python -m app     run a command with an empty database
"""

import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


def find_binaries() -> Path | None:
    if found := shutil.which("initdb"):
        return Path(found).parent
    roots = [Path(os.environ.get("PROGRAMFILES", "C:/Program Files")) / "PostgreSQL"]
    roots.append(Path("/usr/lib/postgresql"))
    versions = [p for root in roots if root.is_dir() for p in root.glob("*/bin")]
    versions = [p for p in versions if p.parent.name.isdigit()]
    return max(versions, key=lambda p: int(p.parent.name), default=None)


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


@contextmanager
def private_postgres(folder: Path | None = None) -> Iterator[str]:
    """Yields its address. Raises FileNotFoundError if PostgreSQL is not installed.

    A folder of its own is emptied first, in case an earlier run was killed before it could.
    """
    binaries = find_binaries()
    if binaries is None:
        raise FileNotFoundError("PostgreSQL is not installed")
    if folder is None:
        folder = Path(tempfile.mkdtemp(prefix="roadlens-test-db-"))
    else:
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir()
    data, port = folder / "data", free_port()

    def run(program: str, *arguments: str) -> None:
        # Output goes to a file: on Windows the server would inherit a pipe and hold it open.
        with (folder / "log.txt").open("ab") as log:
            command = [str(binaries / program), *arguments]
            subprocess.run(command, check=True, stdout=log, stderr=log)  # noqa: S603

    try:
        run("initdb", "-D", str(data), "-U", "roadlens", "-A", "trust", "-E", "UTF8", "--no-sync")
        options = ["listen_addresses=127.0.0.1", "fsync=off", "max_connections=50"]
        if os.name != "nt":
            options.append(f"unix_socket_directories={folder}")
        command = [str(binaries / "postgres"), "-D", str(data), "-p", str(port)]
        for option in options:
            command += ["-c", option]
        # A child of this process, not of pg_ctl, so that killing this one leaves nothing behind.
        with (folder / "server.txt").open("wb") as log:
            server = subprocess.Popen(command, stdout=log, stderr=log)  # noqa: S603
        try:
            for _ in range(300):
                probe = [str(binaries / "pg_isready"), "-q", "-h", "127.0.0.1", "-p", str(port)]
                if subprocess.run(probe, check=False).returncode == 0:  # noqa: S603
                    break
                if server.poll() is not None:
                    raise RuntimeError((folder / "server.txt").read_text(errors="replace"))
                time.sleep(0.1)
            else:
                raise TimeoutError("PostgreSQL did not start")
            yield f"postgresql://roadlens@127.0.0.1:{port}/postgres"
        finally:
            if server.poll() is None:
                run("pg_ctl", "-D", str(data), "-w", "-m", "immediate", "stop")
            server.wait(10)
    finally:
        shutil.rmtree(folder, ignore_errors=True)


if __name__ == "__main__":
    with private_postgres(Path(tempfile.gettempdir()) / "roadlens-e2e-db") as url:
        environment = {**os.environ, "ROADLENS_DATABASE_URL": url}
        subprocess.run(  # noqa: S603
            [sys.executable, "-m", "alembic", "upgrade", "head"], check=True, env=environment
        )
        try:
            command = [sys.executable if sys.argv[1] == "python" else sys.argv[1], *sys.argv[2:]]
            code = subprocess.run(command, env=environment).returncode  # noqa: S603, PLW1510
        except KeyboardInterrupt:
            code = 0
    sys.exit(code)
