"""
app_discovery.py — Windows application discovery.
=================================================
Builds an alias → launch-target registry from:
1. Known system executables (notepad, calc, mspaint, cmd, ...).
2. Start Menu shortcuts (.lnk files) for installed apps (VLC, VS Code, ...).

The LLM never supplies executable paths — it may only name an alias from this
registry (application allowlist).
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# Well-known executables resolvable directly (System32 / PATH).
SYSTEM_APPS: dict[str, dict[str, str]] = {
    "notepad": {"exe": "notepad.exe", "process_hint": "notepad"},
    "calculator": {"exe": "calc.exe", "process_hint": "calc"},
    "calc": {"exe": "calc.exe", "process_hint": "calc"},
    "paint": {"exe": "mspaint.exe", "process_hint": "mspaint"},
    "mspaint": {"exe": "mspaint.exe", "process_hint": "mspaint"},
    "cmd": {"exe": "cmd.exe", "process_hint": "cmd"},
    "command prompt": {"exe": "cmd.exe", "process_hint": "cmd"},
    "terminal": {"exe": "wt.exe", "process_hint": "windowsterminal"},
    "task manager": {"exe": "taskmgr.exe", "process_hint": "taskmgr"},
    "control panel": {"exe": "control.exe", "process_hint": "control"},
    "explorer": {"exe": "explorer.exe", "process_hint": "explorer"},
    "file explorer": {"exe": "explorer.exe", "process_hint": "explorer"},
    "word": {"exe": None, "process_hint": "winword"},
    "excel": {"exe": None, "process_hint": "excel"},
    "powerpoint": {"exe": None, "process_hint": "powerpnt"},
    "vscode": {"exe": None, "process_hint": "code"},
    "vs code": {"exe": None, "process_hint": "code"},
    "code": {"exe": None, "process_hint": "code"},
    "vlc": {"exe": None, "process_hint": "vlc"},
    "chrome": {"exe": None, "process_hint": "chrome"},
    "google chrome": {"exe": None, "process_hint": "chrome"},
    "edge": {"exe": None, "process_hint": "msedge"},
    "firefox": {"exe": None, "process_hint": "firefox"},
    "spotify": {"exe": None, "process_hint": "spotify"},
    "discord": {"exe": None, "process_hint": "discord"},
    "whatsapp": {"exe": None, "process_hint": "whatsapp"},
    "slack": {"exe": None, "process_hint": "slack"},
    "zoom": {"exe": None, "process_hint": "zoom"},
    "teams": {"exe": None, "process_hint": "teams"},
    "steam": {"exe": None, "process_hint": "steam"},
}

_START_MENU_DIRS = (
    Path(os.getenv("ProgramData", r"C:\ProgramData")) / "Microsoft" / "Windows" / "Start Menu" / "Programs",
    Path(os.getenv("AppData", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs",
)

# Skip these shortcut names when building aliases.
_LNK_BLACKLIST = {"uninstall", "documentation", "readme", "website", "license", "help", "release notes"}


def _start_menu_shortcuts() -> list[Path]:
    links: list[Path] = []
    for base in _START_MENU_DIRS:
        if not base.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = [d for d in dirnames if not d.startswith(".")]
            for fn in filenames:
                if fn.lower().endswith(".lnk"):
                    links.append(Path(dirpath) / fn)
    return links


def _alias_matches(shortcut_stem: str, alias: str) -> bool:
    stem = shortcut_stem.lower().strip()
    alias = alias.lower().strip()
    if stem == alias:
        return True
    # "Visual Studio Code" matches "vscode"/"vs code"; also match containment.
    return alias in stem or stem in alias and len(stem) >= len(alias)


def discover_applications() -> dict[str, dict[str, Any]]:
    """Return the merged application registry: alias → launch info."""
    registry: dict[str, dict[str, Any]] = {}
    for alias, info in SYSTEM_APPS.items():
        registry[alias] = {
            "alias": alias,
            "exe": info["exe"],
            "process_hint": info["process_hint"],
            "source": "system",
        }

    for lnk in _start_menu_shortcuts():
        stem = lnk.stem
        low = stem.lower()
        if any(b in low for b in _LNK_BLACKLIST):
            continue
        entry = {
            "alias": stem.lower(),
            "lnk": str(lnk),
            "process_hint": stem.split()[0].lower() if stem else "",
            "source": "start_menu",
        }
        registry.setdefault(stem.lower(), entry)
        # Also register a compact alias without spaces for robust lookup
        # (e.g. "Visual Studio Code" also matches "visualstudiocode").
        compact = stem.lower().replace(" ", "")
        if compact and compact not in registry:
            registry[compact] = entry

    # WindowsApps (Store apps like Calculator) may not resolve via Start Menu
    # .lnk for aliases already in SYSTEM_APPS with exe=None — the launcher will
    # fall back to shell: URIs / start commands for those.
    return registry


def resolve_alias(name: str) -> dict[str, Any] | None:
    """Resolve a natural app name to a registry entry."""
    if not name:
        return None
    reg = discover_applications()
    key = name.lower().strip()
    if key in reg:
        return reg[key]
    compact = key.replace(" ", "")
    if compact in reg:
        return reg[compact]
    for alias, entry in reg.items():
        if _alias_matches(alias, key):
            return entry
    return None
