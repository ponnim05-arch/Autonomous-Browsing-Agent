"""
app_launcher.py — Windows desktop application launcher / text-input engine.
===========================================================================
Launches applications from the app_discovery registry (allowlist — the LLM can
only name an alias, never an executable path) and optionally types text into
the focused application window.

Fallback launch order for a resolved registry entry:
  1. System executable (notepad.exe, calc.exe, ...) via CreateProcess.
  2. Start-Menu shortcut (.lnk) via os.startfile.
  3. "start <alias>" shell fallback (resolves Store apps / PATH executables).

Window interaction uses pywinauto (UIA) with a pyautogui fallback, so typing
works even for apps without a clean accessibility tree.
"""

from __future__ import annotations

import logging
import os
import subprocess
import sys
import time
from typing import Any, Callable

from .app_discovery import discover_applications, resolve_alias

logger = logging.getLogger(__name__)

# Wait for the launched process's main window to appear (seconds).
WINDOW_WAIT_SECONDS = 10.0
# Extra settle time after window focus before typing (seconds).
TYPE_SETTLE_SECONDS = 0.6


def _launch_candidates(alias: str, entry: dict[str, Any]) -> list[tuple[str, Callable[[], None]]]:
    """Build ordered (description, launcher) pairs for a registry entry."""
    candidates: list[tuple[str, Callable[[], None]]] = []

    if entry.get("exe"):
        exe = entry["exe"]

        def _exe_launch(exe: str = exe) -> None:
            subprocess.Popen([exe], creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)  # noqa: S603

        candidates.append((f"exe:{exe}", _exe_launch))

    if entry.get("lnk"):
        lnk = entry["lnk"]

        def _lnk_launch(lnk: str = lnk) -> None:
            os.startfile(lnk)  # noqa: S606 — validated Start Menu shortcut

        candidates.append((f"lnk:{lnk}", _lnk_launch))

    def _start_shell() -> None:
        # "start" resolves Store apps (calc) and PATH executables that
        # CreateProcess misses. Uses cmd start with the alias only.
        subprocess.Popen(
            ["cmd", "/c", "start", "", alias],
            creationflags=subprocess.CREATE_NO_WINDOW,
        )  # noqa: S603

    candidates.append((f"shell:{alias}", _start_shell))
    return candidates


def launch_app(alias: str) -> dict[str, Any]:
    """Launch an application by its registry alias (allowlist lookup)."""
    if not sys.platform.startswith("win"):
        return {"success": False, "error": "Desktop app launch requires Windows."}

    entry = resolve_alias(alias)
    if entry is None:
        registry = discover_applications()
        return {
            "success": False,
            "error": f"Application '{alias}' is not in the launch registry.",
            "known_apps": sorted(set(registry.keys()))[:40],
        }

    errors: list[str] = []
    for description, launch in _launch_candidates(alias, entry):
        try:
            launch()
            logger.info(f"[AppLauncher] Launched '{alias}' via {description}")
            return {
                "success": True,
                "app": alias,
                "launched_via": description,
                "process_hint": entry.get("process_hint", ""),
            }
        except FileNotFoundError:
            # Executable/shortcut missing — try the next candidate.
            errors.append(f"{description}: not found")
        except OSError as e:
            errors.append(f"{description}: {e}")

    return {"success": False, "app": alias, "error": "; ".join(errors) or "launch failed"}


def _focus_window(process_hint: str, alias_hint: str = "", timeout: float = WINDOW_WAIT_SECONDS) -> dict[str, Any]:
    """Wait for and focus the launched app's window. Returns window info."""
    try:
        from pywinauto import Desktop
        from pywinauto.timings import wait_until_passes

        def _find_window():
            windows = Desktop(backend="uia").windows()
            for win in windows:
                try:
                    title = (win.window_text() or "").lower()
                except Exception:
                    continue
                if process_hint and process_hint in title:
                    return win
                if alias_hint and alias_hint in title:
                    return win
            raise LookupError("window not visible yet")

        window = wait_until_passes(timeout, 0.4, _find_window)
        window.set_focus()
        return {
            "success": True,
            "window_title": window.window_text() or "",
        }
    except ImportError:
        logger.warning("[AppLauncher] pywinauto unavailable — relying on foreground focus.")
        return {"success": True, "window_title": None, "fallback": True}
    except TimeoutError as e:
        original_error = getattr(e, "original_exception", None)
        return {"success": False, "error": f"Window not found: {original_error or e}"}
    except Exception as e:
        return {"success": False, "error": f"Window not found: {e}"}


def type_into_app(text: str) -> dict[str, Any]:
    """Type text into the currently focused window."""
    if not text:
        return {"success": True, "typed": ""}
    try:
        import pyautogui

        time.sleep(TYPE_SETTLE_SECONDS)
        pyautogui.typewrite(text, interval=0.02)
        return {"success": True, "typed": text}
    except ImportError:
        return {"success": False, "error": "pyautogui is not installed."}
    except Exception as e:
        return {"success": False, "error": f"Could not type: {e}"}


def launch_and_type(alias: str, text: str | None = None) -> dict[str, Any]:
    """Launch an app, wait for its window, focus it and optionally type text."""
    launch_res = launch_app(alias)
    if not launch_res.get("success"):
        return launch_res

    time.sleep(1.0)
    focus = _focus_window(launch_res.get("process_hint", ""), alias_hint=alias)
    if not focus.get("success"):
        launch_res["success"] = False
        launch_res["error"] = f"App launched but window was not found: {focus.get('error')}"
        return launch_res

    launch_res["window_title"] = focus.get("window_title")
    if text:
        typed = type_into_app(text)
        if not typed.get("success"):
            launch_res["success"] = False
            launch_res["error"] = typed.get("error")
            return launch_res
        launch_res["typed"] = text
    return launch_res
