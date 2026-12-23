"""How much of the server's memory is in use.

Hosting services give a container a fixed amount of memory and kill the whole
server when it needs more. One heavy page in a browser is enough for that, so a
run is stopped shortly before (see `_guard_memory` in server.py).
"""

from __future__ import annotations

import os
from pathlib import Path

CGROUP = Path("/sys/fs/cgroup")
NEARLY_FULL = 0.92


def _read_int(path: Path) -> int | None:
    try:
        return int(path.read_text())
    except (OSError, ValueError):  # missing, or "max"
        return None


def _reclaimable(stat: Path, key: str) -> int:
    """File copies the system drops by itself when it needs the room."""
    try:
        for line in stat.read_text().splitlines():
            name, _, value = line.partition(" ")
            if name == key:
                return int(value)
    except (OSError, ValueError):
        pass
    return 0


def _process_tree_bytes() -> int | None:
    try:
        import psutil

        me = psutil.Process()
        total = 0
        for process in [me, *me.children(recursive=True)]:
            try:
                info = process.memory_info()
                total += info.rss - getattr(info, "shared", 0)
            except psutil.Error:
                continue
        return total
    except Exception:
        return None


def kill_own_browsers() -> None:
    """Free the memory at once when a browser no longer closes by itself."""
    import psutil

    for process in psutil.Process().children(recursive=True):
        try:
            if "chrom" in process.name().lower() or "headless" in process.name().lower():
                process.kill()
        except psutil.Error:
            continue


def limit_bytes() -> int | None:
    """The memory this server may use, or None when there is no limit."""
    try:
        return int(os.environ["MEMORY_LIMIT_MB"]) * 1024 * 1024
    except (KeyError, ValueError):
        pass
    limit = _read_int(CGROUP / "memory.max")
    if limit is None:
        limit = _read_int(CGROUP / "memory" / "memory.limit_in_bytes")
    # The older layout writes "no limit" as an enormous number
    return limit if limit and limit < 1 << 50 else None


def used_bytes() -> int | None:
    used = _read_int(CGROUP / "memory.current")
    if used is not None:
        return used - _reclaimable(CGROUP / "memory.stat", "inactive_file")
    old = CGROUP / "memory"
    used = _read_int(old / "memory.usage_in_bytes")
    if used is not None:
        return used - _reclaimable(old / "memory.stat", "total_inactive_file")
    return _process_tree_bytes()


def is_nearly_full() -> bool:
    limit = limit_bytes()
    if not limit:
        return False
    return (used_bytes() or 0) > limit * NEARLY_FULL
