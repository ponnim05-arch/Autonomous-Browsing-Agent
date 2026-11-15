"""
file_operations.py — File open / reveal operations.
==================================================
Every operation re-validates the path against approved roots immediately
before execution (TOCTOU mitigation) and never accepts unapproved paths.
"""

from __future__ import annotations

import logging
import os
import subprocess
from pathlib import Path
from typing import Any

from .permissions import SystemPermissions

logger = logging.getLogger(__name__)


class FileOperations:
    """Open files/folders and reveal them in Windows File Explorer."""

    def __init__(self, permissions: SystemPermissions):
        self.permissions = permissions

    def open_file(self, path: str | Path) -> dict[str, Any]:
        """Open a file with its associated application (os.startfile)."""
        try:
            target = self.permissions.require_approved(path)
        except PermissionError as e:
            return {"success": False, "error": str(e)}
        if not target.is_file():
            return {"success": False, "error": f"File not found: {target}"}
        try:
            os.startfile(str(target))  # noqa: S606 — shell association launch, path validated
            logger.info(f"[FileOps] Opened file: {target}")
            return {"success": True, "opened_path": str(target)}
        except OSError as e:
            logger.warning(f"[FileOps] open_file failed: {e}")
            return {"success": False, "error": f"Could not open file: {e}"}

    def open_folder(self, path: str | Path) -> dict[str, Any]:
        """Open a folder in File Explorer."""
        try:
            target = self.permissions.require_approved(path)
        except PermissionError as e:
            return {"success": False, "error": str(e)}
        if not target.is_dir():
            return {"success": False, "error": f"Folder not found: {target}"}
        try:
            subprocess.Popen(["explorer.exe", str(target)])  # noqa: S603, S607
            logger.info(f"[FileOps] Opened folder: {target}")
            return {"success": True, "opened_path": str(target)}
        except OSError as e:
            return {"success": False, "error": f"Could not open folder: {e}"}

    def reveal_file(self, path: str | Path) -> dict[str, Any]:
        """Open Explorer with the file pre-selected."""
        try:
            target = self.permissions.require_approved(path)
        except PermissionError as e:
            return {"success": False, "error": str(e)}
        if not target.exists():
            return {"success": False, "error": f"Path not found: {target}"}
        try:
            subprocess.Popen(["explorer.exe", f"/select,{target}"])  # noqa: S603, S607
            logger.info(f"[FileOps] Revealed in Explorer: {target}")
            return {"success": True, "selected_path": str(target)}
        except OSError as e:
            return {"success": False, "error": f"Could not reveal file: {e}"}
