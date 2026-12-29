"""Check the documents: links, JSON examples and requirement numbers. Needs only Python."""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REQUIREMENT = r"N?FR-[A-Z]+-\d+"


def main() -> None:
    files = [*ROOT.glob("*.md"), *sorted((ROOT / "docs").rglob("*.md"))]
    texts = {file: file.read_text(encoding="utf-8") for file in files}
    problems = []
    known = re.findall(rf"^\| ({REQUIREMENT}) \|", texts[ROOT / "docs/SRS.md"], re.M)
    problems += [f"docs/SRS.md: {i} appears twice" for i in set(known) if known.count(i) > 1]
    for file, text in texts.items():
        name = file.relative_to(ROOT).as_posix()
        for link in re.findall(r"\]\(([^)#\s]+)", text):
            if not re.match(r"[a-z]+:", link) and not (file.parent / link).exists():
                problems.append(f"{name}: broken link {link}")
        for block in re.findall(r"```json\n(.*?)```", text, re.S):
            try:
                json.loads(block)
            except ValueError as error:
                problems.append(f"{name}: JSON example: {error}")
        for number in set(re.findall(rf"\b{REQUIREMENT}", text)) - set(known):
            problems.append(f"{name}: unknown requirement {number}")
    print("\n".join(problems) or f"{len(files)} documents, {len(known)} requirements: no problems")
    sys.exit(bool(problems))


if __name__ == "__main__":
    main()
