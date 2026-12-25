"""
directory_scanner.py — Recursive scanning of approved roots.
============================================================
Uses os.scandir with per-entry error handling. Never follows directory
symlinks and never descends into protected or inaccessible folders.
"""

from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Callable, Iterator

from .file_classifier import extension_category
from .file_metadata import file_metadata

# In lower case. Windows' own folders hold more files than a whole search may read.
SKIP_DIR_NAMES = {
    "$recycle.bin", "system volume information", "node_modules",
    "__pycache__", ".git", ".venv", "venv", ".hg", ".svn",
    "windows", "program files", "program files (x86)", "programdata", "appdata",
}


def iter_files(
    roots: list[Path],
    max_depth: int = 6,
    max_files: int = 50_000,
    progress_cb: Callable[[int], None] | None = None,
) -> Iterator[dict]:
    """Yield metadata dicts for every regular file under the approved roots."""
    scanned = 0
    for root in roots:
        if not root.is_dir():
            continue
        for meta in _walk(root, root, 0, max_depth, lambda n: scanned):
            yield meta
            scanned += 1
            if progress_cb and scanned % 500 == 0:
                progress_cb(scanned)
            if scanned >= max_files:
                return


def _walk(base: Path, current: Path, depth: int, max_depth: int, _scanned_fn) -> Iterator[dict]:
    if depth > max_depth:
        return
    try:
        with os.scandir(current) as it:
            for entry in it:
                try:
                    if entry.is_symlink():
                        continue
                    if entry.is_file():
                        p = Path(entry.path)
                        meta = {
                            "name": entry.name,
                            "path": entry.path,
                            "extension": p.suffix.lower(),
                            "category": extension_category(p.suffix),
                            "size_bytes": entry.stat().st_size,
                            "modified_time": entry.stat().st_mtime,
                            "is_file": True,
                            "is_dir": False,
                        }
                        yield meta
                    elif entry.is_dir():
                        if entry.name.lower() in SKIP_DIR_NAMES:
                            continue
                        yield from _walk(base, Path(entry.path), depth + 1, max_depth, _scanned_fn)
                except (OSError, PermissionError):
                    # Inaccessible entry — skip silently, keep scanning.
                    continue
    except (OSError, PermissionError):
        return


def scan_folder(folder: Path, max_depth: int = 6) -> list[dict]:
    """Scan one approved folder (used for folder-scoped direct searches)."""
    return list(iter_files([folder], max_depth=max_depth))
