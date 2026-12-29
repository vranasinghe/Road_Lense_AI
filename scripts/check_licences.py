"""Fail if a dependency's licence has not been looked at. The AGPL-3.0 must allow every one.

cd backend && uv run python ../scripts/check_licences.py   (after npm ci in frontend)
"""

import json
import re
import sys
from importlib.metadata import distributions
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# docs/LICENSING.md explains these. Add a name only after reading its licence.
ALLOWED = {
    "0BSD",
    "AGPL-3.0",
    "AGPL-3.0-only",
    "Apache 2.0",
    "Apache Software License",
    "Apache-2.0",
    "BlueOak-1.0.0",
    "BSD",
    "BSD License",
    "BSD-2-Clause",
    "BSD-3-Clause",
    "BSL-1.0",
    "CC-BY-4.0",
    "CC0-1.0",
    "GNU Affero General Public License v3 or later (AGPLv3+)",
    "ISC",
    "LLVM-exception",
    "LGPL-3.0-only",
    "LGPL-3.0-or-later",
    "GNU Lesser General Public License v3 (LGPLv3)",
    "MIT",
    "MIT License",
    "MIT-0",
    "MIT-CMU",
    "Mozilla Public License 2.0 (MPL 2.0)",
    "MPL-2.0",
    "PSF-2.0",
    "Python-2.0",
    "Python Software Foundation License",
    "Unlicense",
    "Zlib",
}
# Those whose own metadata does not say it in a usable way: read by a person in the package.
READ: dict[str, str] = {}


def words(expression: str) -> list[str]:
    parts = re.split(r"\b(?:AND|OR|WITH)\b|;", expression)
    # The outer brackets of an expression, but not those that belong to a name
    return [re.sub(r"^\(+|(?<!2\.0)(?<!v3)(?<!\+)\)+$", "", p.strip()) for p in parts if p.strip()]


def python_packages() -> dict[str, str]:
    found = {}
    for package in distributions():
        meta = package.metadata
        kinds = [c.split(" :: ")[-1] for c in meta.get_all("Classifier", []) if "License ::" in c]
        kinds = [k for k in kinds if k != "OSI Approved"]
        text = meta.get("License-Expression") or "; ".join(kinds) or meta.get("License") or ""
        name = meta["Name"].lower()
        found[f"{name} {package.version}"] = READ.get(name, text)
    return found


def node_packages() -> dict[str, str]:
    lock = json.loads((ROOT / "frontend/package-lock.json").read_text(encoding="utf-8"))
    return {
        f"{folder.split('node_modules/')[-1]} {entry['version']}": str(entry.get("license", ""))
        for folder, entry in lock["packages"].items()
        if folder
    }


def main() -> None:
    unknown = [
        f"{name}: {text[:100]!r}"
        for name, text in sorted({**python_packages(), **node_packages()}.items())
        if not words(text) or not all(word in ALLOWED for word in words(text))
    ]
    print("\n".join(unknown) or "Every licence is on the list.")
    sys.exit(bool(unknown))


if __name__ == "__main__":
    main()
