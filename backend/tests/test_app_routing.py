"""
Tests for desktop-app routing:
- detect_app_intent classifies desktop-app goals ("open notepad and type hello")
- web goals, filesystem goals and unknown apps fall through to the browser engine
- launch_app / launch_and_type resolve registry aliases with launch fallbacks
- permissions full-system defaults expose every user file
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from agent_framework.system_automation import (
    AppIntent,
    SystemPermissions,
    detect_app_intent,
    detect_filesystem_intent,
)
from agent_framework.system_automation import app_launcher
from agent_framework.system_automation.app_discovery import resolve_alias
from agent_framework.system_automation.system_router import SystemAutomationRouter


class TestAppClassifier:
    def test_notepad_with_type(self):
        intent = detect_app_intent("open notepad and type hello")
        assert intent.matched
        assert intent.app == "notepad"
        assert intent.text == "hello"

    def test_notepad_without_type(self):
        intent = detect_app_intent("open notepad")
        assert intent.matched
        assert intent.app == "notepad"
        assert intent.text is None

    def test_multiword_app(self):
        intent = detect_app_intent("launch the task manager")
        assert intent.matched
        assert intent.app == "task manager"

    def test_typed_phrase(self):
        intent = detect_app_intent("open notepad and type hello world")
        assert intent.matched
        assert intent.text == "hello world"

    def test_web_goal_not_matched(self):
        intent = detect_app_intent("Search Google for movies to watch")
        assert not intent.matched

    def test_url_goal_not_matched(self):
        intent = detect_app_intent("open chrome and go to youtube.com")
        assert not intent.matched

    def test_filesystem_goal_wins(self):
        intent = detect_app_intent("open the calculator.py file on my computer")
        assert not intent.matched
        assert detect_filesystem_intent("open the calculator.py file on my computer").matched

    def test_unknown_app_not_matched(self):
        intent = detect_app_intent("open totallyunknownappxyz123")
        assert not intent.matched


class TestAppLauncher:
    def test_unknown_alias_rejected(self):
        res = app_launcher.launch_app("totallyunknownappxyz123")
        assert not res["success"]
        assert "known_apps" in res

    def test_launch_candidates_for_system_app(self):
        entry = resolve_alias("notepad")
        assert entry is not None
        candidates = app_launcher._launch_candidates("notepad", entry)
        assert candidates[0][0] == "exe:notepad.exe"
        assert any(desc.startswith("shell:") for desc, _ in candidates)

    def test_focus_window_accepts_callback_returned_window(self, mocker):
        window = mocker.Mock()
        window.window_text.return_value = "Untitled - Notepad"
        desktop = mocker.Mock()
        desktop.windows.return_value = [window]
        mocker.patch("pywinauto.Desktop", return_value=desktop)
        mocker.patch(
            "pywinauto.timings.wait_until_passes",
            side_effect=lambda *args: args[2](),
        )
        mocker.patch(
            "pywinauto.timings.wait_until",
            side_effect=AssertionError("wait_until compares callback results to True"),
        )

        res = app_launcher._focus_window("notepad", alias_hint="notepad", timeout=1)

        assert res == {"success": True, "window_title": "Untitled - Notepad"}
        window.set_focus.assert_called_once_with()

    def test_launch_and_type_dispatch(self, mocker):
        mocker.patch.object(
            app_launcher, "launch_and_type",
            return_value={"success": True, "app": "notepad", "typed": "hello"},
        )
        perms = SystemPermissions(store_path=Path("data") / "test_router_perm.json")
        router = SystemAutomationRouter(perms)
        res = router.execute_tool("launch_and_type", {"alias": "notepad", "text": "hello"})
        assert res["success"] is True
        assert res["typed"] == "hello"

    def test_launch_app_dispatch_unknown(self):
        perms = SystemPermissions(store_path=Path("data") / "test_router_perm.json")
        router = SystemAutomationRouter(perms)
        res = router.execute_tool("launch_app", {"alias": "totallyunknownappxyz123"})
        assert not res["success"]


class TestFullSystemPermissions:
    def test_default_roots_cover_user_profile(self, tmp_path):
        perms = SystemPermissions(store_path=tmp_path / "perm.json")
        paths = [str(r) for r in perms.roots]
        assert str(Path.home()) in paths

    def test_protected_dirs_still_rejected_with_drive_roots(self, tmp_path):
        perms = SystemPermissions(store_path=tmp_path / "perm.json")
        assert not perms.is_path_approved(r"C:\Windows\System32\drivers\etc\hosts")
        assert not perms.is_path_approved(r"C:\Program Files\Foo\bar.txt")
        assert perms.is_path_approved(str(Path.home() / "Documents" / "anything.txt"))
