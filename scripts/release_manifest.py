"""Print what a release consists of, as JSON. Needs only Python, Git and Docker with built images.

ROADLENS_TAG names the images, as for docker compose.
"""

import json
import os
import re
import subprocess
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run(*command: str) -> str:
    done = subprocess.run(command, cwd=ROOT, check=True, capture_output=True, text=True)  # noqa: S603
    return done.stdout.strip()


def image(name: str) -> dict[str, object]:
    full = f"{os.environ.get('ROADLENS_IMAGES', 'roadlens')}-{name}"
    full += f":{os.environ.get('ROADLENS_TAG', 'local')}"
    found = json.loads(run("docker", "image", "inspect", full))[0]
    labels = found["Config"]["Labels"]
    return {
        "name": full,
        "id": found["Id"],
        "size_bytes": found["Size"],
        "commit": labels["org.opencontainers.image.revision"],
    }


def main() -> None:
    server = re.search(r'"(.+)"', (ROOT / "backend/app/__init__.py").read_text().split("=")[-1])
    website = json.loads((ROOT / "frontend/package.json").read_text())["version"]
    if server is None or server[1] != website:
        raise SystemExit("Server and website have different versions")
    text = (ROOT / "backend/app/vision/models.json").read_text(encoding="utf-8")
    approved = [m for m in json.loads(text)["models"] if m["approved"]]
    commit = run("git", "rev-parse", "HEAD")
    images = [image("backend"), image("web")]
    print(
        json.dumps(
            {
                "version": website,
                "commit": commit,
                "folder_is_clean": not run("git", "status", "--porcelain"),
                "made_at": datetime.now(UTC).isoformat(timespec="seconds"),
                "images": images,
                "images_match_commit": all(i["commit"] == commit for i in images),
                "approved_models": [{k: m[k] for k in ("version", "sha256")} for m in approved],
                "last_migration": max(
                    p.stem for p in (ROOT / "backend/migrations/versions").glob("[0-9]*.py")
                ),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
