"""What this process may use. In a container that is less than the computer has.

Python and PyTorch both count the computer's processors, so with two of 32 allowed they would start
far too many threads and become several times slower.
"""

import os
from dataclasses import dataclass
from math import floor
from pathlib import Path

CGROUP = Path("/sys/fs/cgroup")  # version 2, as in current Docker and Linux


@dataclass(frozen=True, slots=True)
class Memory:
    used: int  # bytes that cannot simply be freed
    limit: int

    @property
    def share(self) -> float:
        return self.used / self.limit


def cpu_limit(group: Path = CGROUP) -> int | None:
    """Whole processors allowed, at least 1. None without a limit."""
    try:
        quota, period = (group / "cpu.max").read_text().split()
    except (OSError, ValueError):
        return None
    if quota == "max":
        return None
    return min(max(1, floor(int(quota) / int(period))), os.cpu_count() or 1)


def memory(group: Path = CGROUP) -> Memory | None:
    """None without a limit. File cache is left out, because Linux frees it when needed."""
    try:
        limit = (group / "memory.max").read_text().strip()
        if limit == "max":
            return None
        used = int((group / "memory.current").read_text())
        for line in (group / "memory.stat").read_text().splitlines():
            if line.startswith("inactive_file "):
                used -= int(line.split()[1])
    except (OSError, ValueError):
        return None
    return Memory(max(used, 0), int(limit))
