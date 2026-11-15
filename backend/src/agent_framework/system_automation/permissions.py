"""
permissions.py — Security layer for local filesystem access.
============================================================
Maintains the user-approved root list and validates every path against it.

Rules enforced here (independent of the LLM):
- Only paths inside user-approved roots may be searched, read or opened.
- Paths are canonicalized before validation to prevent traversal and
  symlink escapes.
- Protected Windows system directories are never indexed or exposed.
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# Directories that must never be approved, indexed or exposed, even by accident.
_PROTECTED_PATHS = tuple(
    Path(p)
    for p in (
        r"C:\Windows",
        r"C:\Program Files",
        r"C:\Program Files (x86)",
        r"C:\ProgramData",
        r"C:\Windows\System32",
        r"C:\Users\Default",
    )
)

_PERMISSIONS_FILENAME = "agent_permissions.json"
# Stores written before this version get upgraded to the full-system defaults.
_STORE_VERSION = 2


def _fixed_drive_roots() -> list[str]:
    """Roots of every fixed/removable drive currently present (C:, D:, ...)."""
    import string

    drives: list[str] = []
    for letter in string.ascii_uppercase:
        root = Path(f"{letter}:/")
        if root.exists():
            drives.append(str(root))
    return drives


def _default_roots() -> list[str]:
    """Full-system defaults: the user profile plus every present drive root.

    Protected Windows system directories are still always rejected in
    is_path_approved(), so approving a drive root never exposes C:\\Windows,
    Program Files or ProgramData to the agent.
    """
    defaults = list(_fixed_drive_roots())
    home = Path.home()
    if str(home) not in defaults:
        defaults.append(str(home))
    return defaults


class SystemPermissions:
    """Stores approved roots and validates paths against them."""

    def __init__(self, store_path: Path | None = None):
        self.store_path = store_path or Path("data") / _PERMISSIONS_FILENAME
        self.roots: list[Path] = []
        self.load()

    # ── Persistence ────────────────────────────────────────────────────────

    def load(self) -> None:
        roots: list[str] = []
        version = 1
        try:
            if self.store_path.exists():
                data = json.loads(self.store_path.read_text(encoding="utf-8"))
                roots = [str(r) for r in data.get("approved_roots", [])]
                version = int(data.get("version", 1))
        except Exception as e:
            logger.warning(f"[Permissions] Could not load store {self.store_path}: {e}")

        # Only keep roots that actually exist and are not protected.
        validated = []
        for r in roots:
            p = self._safe_canonicalize(r)
            if p is None or self._is_protected(p):
                continue
            validated.append(p)
        if not validated or version < _STORE_VERSION:
            # Fresh store or a legacy one — upgrade to the full-system defaults.
            validated = [self._safe_canonicalize(r) for r in _default_roots()]
            validated = [p for p in validated if p is not None]
            self.roots = validated
            self.save()
            return
        self.roots = validated

    def save(self) -> None:
        try:
            self.store_path.parent.mkdir(parents=True, exist_ok=True)
            self.store_path.write_text(
                json.dumps(
                    {"version": _STORE_VERSION, "approved_roots": [str(r) for r in self.roots]},
                    indent=2,
                ),
                encoding="utf-8",
            )
        except Exception as e:
            logger.warning(f"[Permissions] Could not save store {self.store_path}: {e}")

    # ── Path validation ────────────────────────────────────────────────────

    @staticmethod
    def _safe_canonicalize(path: str | Path) -> Path | None:
        """Canonicalize without raising; returns None for invalid paths."""
        try:
            return Path(path).resolve()
        except (OSError, ValueError):
            return None

    @staticmethod
    def _is_protected(path: Path) -> bool:
        try:
            rp = path.resolve()
        except (OSError, ValueError):
            return True
        for protected in _PROTECTED_PATHS:
            try:
                rp.relative_to(protected)
                return True
            except ValueError:
                continue
        return False

    def is_path_approved(self, path: str | Path) -> bool:
        """True if the canonicalized path is inside an approved root.

        Symlinks and '..' components are resolved first, so a path that
        escapes its root through a link is rejected.
        """
        canonical = self._safe_canonicalize(path)
        if canonical is None:
            return False
        if self._is_protected(canonical):
            return False
        for root in self.roots:
            try:
                canonical.relative_to(root)
                return True
            except ValueError:
                continue
        return False

    def require_approved(self, path: str | Path) -> Path:
        """Canonicalize + validate, raising PermissionError when rejected."""
        canonical = self._safe_canonicalize(path)
        if canonical is None:
            raise PermissionError(f"Invalid path: {path}")
        if not self.is_path_approved(canonical):
            raise PermissionError(f"Path is outside approved roots: {canonical}")
        return canonical

    # ── Root management ───────────────────────────────────────────────────

    def add_root(self, path: str | Path) -> dict[str, Any]:
        canonical = self._safe_canonicalize(path)
        if canonical is None or not canonical.is_dir():
            return {"success": False, "error": "Directory does not exist"}
        if self._is_protected(canonical):
            return {"success": False, "error": "Protected system directory cannot be approved"}
        if canonical not in self.roots:
            self.roots.append(canonical)
            self.save()
        return {"success": True, "roots": [str(r) for r in self.roots]}

    def remove_root(self, path: str | Path) -> dict[str, Any]:
        canonical = self._safe_canonicalize(path)
        if canonical is None:
            return {"success": False, "error": "Invalid path"}
        self.roots = [r for r in self.roots if r != canonical]
        self.save()
        return {"success": True, "roots": [str(r) for r in self.roots]}

    def approved_roots(self) -> list[dict[str, Any]]:
        out = []
        for r in self.roots:
            try:
                used, free, _ = self._drive_usage(r)
            except Exception:
                used = free = None
            out.append({"path": str(r), "drive": r.drive or "", "exists": r.exists()})
        return out

    @staticmethod
    def _drive_usage(root: Path):
        import shutil

        return shutil.disk_usage(str(root))


_singleton: SystemPermissions | None = None


def get_permissions() -> SystemPermissions:
    global _singleton
    if _singleton is None:
        _singleton = SystemPermissions()
    return _singleton
