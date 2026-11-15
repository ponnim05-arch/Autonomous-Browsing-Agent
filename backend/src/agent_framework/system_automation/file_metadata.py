"""
file_metadata.py — Metadata extraction for local files.
======================================================
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from .file_classifier import extension_category


def file_metadata(path: Path) -> dict[str, Any]:
    """Return safe metadata for a file or directory. Metadata only — never contents."""
    try:
        st = path.stat()
    except OSError as e:
        return {"path": str(path), "exists": False, "error": str(e)}
    name = path.name
    return {
        "name": name,
        "path": str(path),
        "extension": path.suffix.lower(),
        "category": extension_category(path.suffix) if path.is_file() else "folder",
        "size_bytes": st.st_size,
        "modified_time": st.st_mtime,
        "is_file": path.is_file(),
        "is_dir": path.is_dir(),
    }
