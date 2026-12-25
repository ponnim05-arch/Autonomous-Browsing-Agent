"""Real apps, windows, keys and the real Recycle Bin. Runs on GitHub's Windows machine.

These tests move the mouse and type, so they only run when DESKTOP_TESTS is set.
"""

import os
import sys
import time
import uuid

import pytest

pytestmark = pytest.mark.skipif(
    sys.platform != "win32" or not os.getenv("DESKTOP_TESTS"), reason="needs a Windows desktop of its own"
)

if sys.platform == "win32":
    from agent_framework.system_automation import windows
    from agent_framework.system_automation.computer import Computer, NeedsApproval, ToolError
    from agent_framework.system_automation.permissions import SystemPermissions

PLAYER = """<!doctype html><title>Liked Songs</title><body style="background:#121212;color:#fff">
<h1>Liked Songs</h1><button aria-label="Shuffle">S</button>
<button aria-label="Play" onclick="document.title='Ed Sheeran - Shape of You';this.ariaLabel='Pause'">P</button>
<input aria-label="Search">"""


@pytest.fixture
def pc(tmp_path):
    computer = Computer("test", permissions=SystemPermissions(store_path=tmp_path / "permissions.json"))
    yield computer
    for name in ("notepad", "liked songs", "shape of you", "calc"):
        os.system(f'taskkill /f /fi "WINDOWTITLE eq *{name}*" >nul 2>&1')
    os.system("taskkill /f /im notepad.exe >nul 2>&1 & taskkill /f /im msedge.exe >nul 2>&1")
    time.sleep(1)


def _number(shown: str, words: str) -> str:
    line = next(line for line in shown.splitlines() if line.startswith("[") and words in line)
    return line[1:line.index("]")]


def test_knows_the_installed_apps_and_folders():
    apps = windows.installed_apps()
    print(sorted(apps))
    assert windows.find_app("notepad", apps)
    assert windows.is_app("notepad") and not windows.is_app("photoshop")
    for name, folder in windows.known_folders().items():
        assert folder.is_dir(), name


def test_opens_notepad_types_and_saves_like_a_person(pc):
    """The task that failed: open notepad, type hi sunny in a new file, save it in Documents."""
    name = f"hi sunny {uuid.uuid4().hex[:6]}.txt"
    target = pc.folders["Documents"] / name
    shown = pc.run("open_app", {"name": "notepad"})
    print(shown)
    assert "otepad" in shown.splitlines()[1]
    shown = pc.run("type_text", {"text": "hi sunny (100%) + ok"})
    print(shown)
    assert "hi sunny (100%) + ok" in shown
    shown = pc.run("press_keys", {"keys": "ctrl+s"})
    print(shown)
    pc.run("type_text", {"text": str(target)})
    pc.run("press_keys", {"keys": "enter"})
    time.sleep(1)
    assert target.read_text(encoding="utf-8-sig") == "hi sunny (100%) + ok"
    target.unlink()


def test_types_any_language(pc):
    pc.run("open_app", {"name": "notepad"})
    shown = pc.run("type_text", {"text": "నమస్తే हैलो 🎉"})
    print(shown.encode("unicode_escape"))
    assert "నమస్తే हैलो 🎉" in shown


def test_opens_a_document_in_its_app(pc):
    path = pc.folders["Documents"] / f"letter {uuid.uuid4().hex[:6]}.txt"
    pc.run("write_file", {"path": str(path), "text": "Dear Sir"})
    shown = pc.run("open", {"path": str(path)})
    print(shown)
    assert "Dear Sir" in shown
    path.unlink()


def test_presses_a_button_in_an_app_built_like_spotify(pc, tmp_path):
    page = tmp_path / "player.html"
    page.write_text(PLAYER)
    code, where = windows._powershell("(Get-ItemProperty 'HKLM:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\App Paths\\msedge.exe').'(default)'")
    assert code == 0, where
    import subprocess
    subprocess.Popen([where, f"--app={page.as_uri()}", "--no-first-run", f"--user-data-dir={tmp_path / 'edge'}"])
    time.sleep(6)
    shown = pc.run("read_window", {"window": "Liked Songs"})
    print(shown)
    with pytest.raises(ToolError, match="not a text field"):
        pc.run("type_text", {"number": _number(shown, '"Play"'), "text": "x"})
    assert 'holds "perfect"' in pc.run("type_text", {"number": _number(shown, '"Search"'), "text": "perfect"})
    shown = pc.run("click", {"number": _number(shown, '"Play"')})
    print(shown)
    assert "Shape of You" in shown and '"Pause"' in shown


def test_deleting_really_uses_the_recycle_bin(pc):
    path = pc.folders["Desktop"] / f"notes {uuid.uuid4().hex[:6]}.txt"
    path.write_text("important")
    with pytest.raises(NeedsApproval):
        pc.run("delete", {"path": str(path)})
    pc.run("delete", {"path": str(path)}, approved=True)
    assert not path.exists()
    _, names = windows._powershell("(New-Object -ComObject Shell.Application).Namespace(10).Items() | ForEach-Object { $_.Name }")
    assert path.stem in names


def test_closes_a_window(pc):
    pc.run("open_app", {"name": "notepad"})
    assert "Closed" in pc.run("close_window", {"window": "notepad"})


def test_plans_and_stops_a_shutdown(pc):
    try:
        assert "60 minutes" in pc.run("power", {"action": "shutdown", "minutes": "60"}, approved=True)
    finally:
        assert "was stopped" in pc.run("power", {"action": "cancel"})


def test_answers_about_the_computer(pc):
    shown = pc.run("system_info", {})
    print(shown)
    assert "GB free" in shown and "Memory" in shown
    assert "hello" in pc.run("run_command", {"command": "Write-Output hello"}, approved=True)


def test_media_keys_need_no_window(pc):
    pc.run("press_keys", {"keys": "playpause"})
    assert "40 %" in pc.run("set_volume", {"percent": "40"})


def test_the_screen_can_be_shown(pc):
    assert pc.desktop.screenshot()[:2] == b"\xff\xd8"


def test_windows_folders_are_protected_here_too(pc):
    for path in (r"C:\Windows\win.ini", r"c:/windows/win.ini", r"C:\Windows\..\Windows\win.ini", r"C:\PROGRA~1\x", "C:\\", str(pc.folders["Documents"])):
        with pytest.raises(ToolError):
            pc.run("delete", {"path": path}, approved=True)
