"""The parts of the Windows layer that can be checked on any computer."""

import pytest

from agent_framework.system_automation.windows import find_app, is_own_window, keys_to_press, text_to_type

APPS = {"Notepad": "np", "WordPad": "wp", "Word": "w", "Google Chrome": "c", "Uninstall Google Chrome": "x",
        "Visual Studio Code": "vs", "Visual Studio 2022": "v22", "Calculator": "calc", "Spotify": "sp",
        "File Explorer": "fe", "Command Prompt": "cmd", "Microsoft Edge": "me", "PowerPoint": "pp"}


@pytest.mark.parametrize("said, app", [
    ("notepad", "Notepad"), ("Word", "Word"), ("ms word", "Word"), ("winword", "Word"), ("microsoft word", "Word"),
    ("chrome", "Google Chrome"), ("vs code", "Visual Studio Code"), ("vscode", "Visual Studio Code"),
    ("calc", "Calculator"), ("spotify", "Spotify"), ("cmd", "Command Prompt"), ("my computer", "File Explorer"),
    ("edge", "Microsoft Edge"), ("spotfy", "Spotify"), ("notepad.exe", "Notepad"),
])
def test_finds_the_app_a_person_means(said, app):
    assert find_app(said, APPS) == app


@pytest.mark.parametrize("said", ["photoshop", "", "x"])
def test_an_app_that_is_not_installed_is_not_guessed(said):
    assert find_app(said, APPS) is None


@pytest.mark.parametrize("keys, sent", [
    ("enter", ["{ENTER}"]), ("ctrl+s", ["^s"]), ("Ctrl + Shift + S", ["^+s"]), ("alt+f4", ["%{F4}"]),
    ("ctrl+a, delete", ["^a", "{DELETE}"]), ("win+d", ["{VK_LWIN down}d{VK_LWIN up}"]), ("ctrl++", ["^{+}"]),
    ("page down", ["{PGDN}"]), ("a", ["a"]), ("ctrl+enter", ["^{ENTER}"]),
])
def test_key_names_become_key_presses(keys, sent):
    assert keys_to_press(keys) == sent


@pytest.mark.parametrize("keys, code", [("playpause", 0xB3), ("volume up", 0xAF), ("next track", 0xB0), ("mute", 0xAD)])
def test_media_keys_work_without_a_window(keys, code):
    assert keys_to_press(keys) == [code]


def test_an_unknown_key_is_refused():
    with pytest.raises(ValueError, match="banana"):
        keys_to_press("ctrl+banana")


def test_typed_text_is_never_read_as_a_shortcut():
    assert text_to_type("50% (a+b) ^c ~{x} [y]") == "50{%} {(}a{+}b{)} {^}c {~}{{}x{}} {[}y{]}"


@pytest.mark.parametrize("title, process, own", [
    ("Browser Agent", "Autonomous Browser Agent.exe", True), ("Browser Agent - Google Chrome", "chrome.exe", True),
    ("Untitled - Notepad", "notepad.exe", False), ("How to build a Browser Agent - Google Chrome", "chrome.exe", False),
])
def test_knows_its_own_window(title, process, own):
    assert is_own_window(title, process) is own
