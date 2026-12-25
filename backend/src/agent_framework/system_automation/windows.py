"""Windows itself: its apps, windows, keys, sound and power.

Only `computer.py` calls this, after its safety check. All calls of one run must
come from the same thread, because the accessibility interface needs that.
"""

from __future__ import annotations

import ctypes
import difflib
import io
import json
import os
import re
import subprocess
import sys
import time
from functools import lru_cache
from pathlib import Path
from typing import Any

AVAILABLE = sys.platform == "win32"

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_OPEN_WAIT = 12.0  # seconds for a started app to show its window
_MAX_ITEMS = 150

_OTHER_NAMES = {
    "vscode": "visual studio code", "vs code": "visual studio code", "code": "visual studio code",
    "winword": "word", "ms word": "word", "microsoft word": "word", "ms excel": "excel", "microsoft excel": "excel",
    "ms powerpoint": "powerpoint", "microsoft powerpoint": "powerpoint", "powerpnt": "powerpoint",
    "calc": "calculator", "mspaint": "paint", "ms paint": "paint", "cmd": "command prompt",
    "explorer": "file explorer", "my computer": "file explorer", "this pc": "file explorer",
    "chrome": "google chrome", "edge": "microsoft edge", "vlc": "vlc media player",
}

_KEYS = {
    "enter": "{ENTER}", "return": "{ENTER}", "esc": "{ESC}", "escape": "{ESC}", "tab": "{TAB}", "space": "{SPACE}",
    "delete": "{DELETE}", "del": "{DELETE}", "backspace": "{BACKSPACE}", "insert": "{INSERT}", "home": "{HOME}",
    "end": "{END}", "pageup": "{PGUP}", "pagedown": "{PGDN}", "up": "{UP}", "down": "{DOWN}", "left": "{LEFT}",
    "right": "{RIGHT}", "printscreen": "{PRTSC}", **{f"f{n}": f"{{F{n}}}" for n in range(1, 13)},
}
_WINDOW_PARTS = {"Line up", "Line down", "Page up", "Page down", "Column left", "Column right", "Page left", "Page right",
                 "Minimize", "Maximize", "Restore", "System"}
_MODIFIERS = {"ctrl": "^", "control": "^", "alt": "%", "shift": "+"}
_MEDIA = {"mute": 0xAD, "volumemute": 0xAD, "volumedown": 0xAE, "volumeup": 0xAF, "nexttrack": 0xB0,
          "previoustrack": 0xB1, "stop": 0xB2, "playpause": 0xB3, "play": 0xB3, "pause": 0xB3}


# ── Works on any computer ─────────────────────────────────────────────────────

def find_app(said: str, apps: Any) -> str | None:
    """The installed app a person means, or None. Never a wild guess."""
    said = re.sub(r"\.exe$", "", said.lower().strip())
    said = _OTHER_NAMES.get(said, said)
    names = {name.lower(): name for name in apps}
    if said in names:
        return names[said]
    if len(said) < 3:
        return None
    whole = re.compile(rf"\b{re.escape(said)}\b")
    holding = [n for n in names if whole.search(n) and not re.search(r"\b(uninstall|help|readme|website)\b", n)]
    if holding:
        return names[min(holding, key=len)]
    close = difflib.get_close_matches(said, names, n=1, cutoff=0.8)
    return names[close[0]] if close else None


def keys_to_press(keys: str) -> list[str | int]:
    """ "ctrl+a, delete" as pywinauto writes it. A number is a media key."""
    pressed: list[str | int] = []
    for combination in re.split(r"\s*,\s*", keys.strip().lower()):
        compact = re.sub(r"[\s_-]", "", combination) if len(combination) > 1 else combination
        if compact in _MEDIA:
            pressed.append(_MEDIA[compact])
            continue
        names = [*compact[:-1].strip("+").split("+"), "+"] if compact.endswith("+") else compact.split("+")
        names = [n for n in names if n]
        before, after = "", ""
        for name in names[:-1]:
            if name in ("win", "windows"):
                before, after = "{VK_LWIN down}" + before, after + "{VK_LWIN up}"
            elif name in _MODIFIERS:
                before += _MODIFIERS[name]
            else:
                raise ValueError(f"There is no key called {name}.")
        last = names[-1]
        if last in ("win", "windows"):
            key = "{VK_LWIN}"
        elif last in _KEYS:
            key = _KEYS[last]
        elif len(last) == 1:
            key = text_to_type(last)
        else:
            raise ValueError(f"There is no key called {last}.")
        pressed.append(before + key + after)
    return pressed


def only_media(keys: str) -> bool:
    """Sound and playback keys go to Windows, not into the open window."""
    try:
        return all(isinstance(key, int) for key in keys_to_press(keys))
    except ValueError:
        return False


def text_to_type(text: str) -> str:
    """Text as pywinauto writes it, so that no character acts as a shortcut."""
    return re.sub(r"([+^%~(){}\[\]])", r"{\1}", text)


def is_own_window(title: str, process: str) -> bool:
    return title.startswith("Browser Agent") or process.lower() == "autonomous browser agent.exe"


# ── Needs Windows ─────────────────────────────────────────────────────────────

def _powershell(command: str, timeout: float = 120) -> tuple[int, str]:
    done = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command",
         "[Console]::OutputEncoding=[Text.Encoding]::UTF8; " + command],
        capture_output=True, timeout=timeout, creationflags=_NO_WINDOW, stdin=subprocess.DEVNULL)
    return done.returncode, (done.stdout + done.stderr).decode("utf-8", "replace").strip()


@lru_cache(maxsize=1)
def installed_apps() -> dict[str, str]:
    """Every app in the Start menu, also those from the Microsoft Store: name -> id."""
    if not AVAILABLE:
        return {}
    code, text = _powershell("ConvertTo-Json -Compress @(Get-StartApps | Select-Object Name, AppID)", 30)
    try:
        return {app["Name"]: app["AppID"] for app in json.loads(text)} if code == 0 else {}
    except (ValueError, KeyError, TypeError):
        return {}


def is_app(name: str) -> bool:
    """True for the exact name of an installed app."""
    found = find_app(name, installed_apps())
    return bool(found) and found.lower() == _OTHER_NAMES.get(name.lower(), name.lower())


def known_folders() -> dict[str, Path]:
    """The user's folders, wherever they are (OneDrive often moves them)."""
    names = {"Desktop": "Desktop", "Documents": "Personal", "Downloads": "{374DE290-123F-4565-9164-39C4925E467B}",
             "Pictures": "My Pictures", "Music": "My Music", "Videos": "My Video"}
    folders = {name: Path.home() / name for name in names}
    if AVAILABLE:
        import winreg

        path = r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
            for name, value in names.items():
                try:
                    folders[name] = Path(os.path.expandvars(winreg.QueryValueEx(key, value)[0]))
                except OSError:
                    pass  # not set: the usual place
    return folders


class Desktop:
    """The screen of this computer, as one run sees it."""

    def __init__(self) -> None:
        self.target = 0  # the window the run is working in
        self.controls: dict[int, dict[str, Any]] = {}
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)  # else clicks miss on a scaled screen
        except (AttributeError, OSError):
            pass

    @staticmethod
    def _fail(text: str) -> Exception:
        from .computer import ToolError

        return ToolError(text)

    # ── Windows on the screen ─────────────────────────────────────────────────

    def windows(self) -> list[dict[str, Any]]:
        """Open windows, the one in front first. Not this assistant's own."""
        import psutil
        import win32gui
        import win32process

        found: list[dict[str, Any]] = []

        def look(handle: int, _: Any) -> bool:
            title = win32gui.GetWindowText(handle)
            if not title or not win32gui.IsWindowVisible(handle) or title == "Program Manager":
                return True
            hidden = ctypes.c_int(0)  # Store apps keep invisible windows around
            ctypes.windll.dwmapi.DwmGetWindowAttribute(handle, 14, ctypes.byref(hidden), 4)
            if hidden.value:
                return True
            pid = win32process.GetWindowThreadProcessId(handle)[1]
            try:
                process = psutil.Process(pid).name()
            except psutil.Error:
                process = ""
            if process.lower() not in ("textinputhost.exe",) and not is_own_window(title, process):
                found.append({"handle": handle, "title": title, "process": process, "pid": pid, "own": False})
            return True

        win32gui.EnumWindows(look, None)
        return found

    def current(self) -> dict[str, Any]:
        """The window the run works in. Follows a dialog that it opened."""
        import win32gui

        front = win32gui.GetForegroundWindow()
        windows = self.windows()
        known = {w["handle"]: w for w in windows}
        target = known.get(self.target)
        if front in known and front != self.target and target:
            other = known[front]
            if other["pid"] == target["pid"] or win32gui.GetWindow(front, 4) == self.target or other["process"].lower() == "pickerhost.exe":
                target = other
        if target is None:
            target = known.get(front) or (windows[0] if windows else None)
        self.target = target["handle"] if target else 0
        return target or {"handle": 0, "title": "", "process": "", "pid": 0, "own": False}

    def _focus(self) -> dict[str, Any]:
        """Bring the window to the front and make sure that it is there."""
        import win32gui
        from pywinauto.controls.hwndwrapper import HwndWrapper

        window = self.current()
        if not window["handle"]:
            raise self._fail("No window is open. Open an app first.")
        for _ in range(3):
            if win32gui.GetForegroundWindow() == window["handle"]:
                return window
            if win32gui.IsIconic(window["handle"]):
                win32gui.ShowWindow(window["handle"], 9)
            try:
                HwndWrapper(window["handle"]).set_focus()
            except Exception:  # Windows sometimes refuses the first time
                pass
            time.sleep(0.3)
        raise self._fail(f'"{window["title"]}" could not be brought to the front.')

    def _pick(self, title: str) -> dict[str, Any]:
        wanted = title.lower().strip("\"' ")
        for window in self.windows():
            if wanted in window["title"].lower() or wanted in window["process"].lower():
                return window
        names = ", ".join(f'"{w["title"]}"' for w in self.windows()[:12]) or "none"
        raise self._fail(f'No open window is called "{title}". Open windows: {names}.')

    def _wait_for_window(self, before: set[int], hint: str) -> dict[str, Any] | None:
        """The window that appeared, or the one already open that came to the front."""
        import win32gui

        hint, started = hint.lower(), time.time()
        while time.time() - started < _OPEN_WAIT:
            time.sleep(0.3)
            windows = self.windows()
            new = [w for w in windows if w["handle"] not in before]
            if new:
                time.sleep(1.0)  # a start picture may be replaced by the real window
                windows = self.windows()
                new = [w for w in windows if w["handle"] not in before] or new
            front = win32gui.GetForegroundWindow()
            same = [w for w in windows if hint and (hint in w["title"].lower() or hint in w["process"].lower())]
            if not new and (not same or time.time() - started < 3):
                continue
            choice = next((w for w in new + same if w["handle"] == front), (new + same)[0])
            self.target = choice["handle"]
            return choice
        return None

    # ── Reading ───────────────────────────────────────────────────────────────

    def read_window(self, title: str = "") -> str:
        if title:
            self.target = self._pick(title)["handle"]
        self._focus()
        return self._describe()

    def _describe(self) -> str:
        """What the window shows, as text. Numbers can be clicked."""
        window = self.current()
        others = [w["title"] for w in self.windows() if w["handle"] != window["handle"]][:8]
        lines = [f'Window: "{window["title"]}" ({window["process"]})']
        items = self._items(window["handle"]) if window["handle"] else []
        for _ in range(3):
            if len(items) >= 8 or not self._wake(window["handle"]):
                break
            time.sleep(1.2)
            items = self._items(window["handle"])
        self.controls = {}
        for item in items:
            text = item["text"]
            if item["clickable"]:
                self.controls[len(self.controls) + 1] = item
                text = f"[{len(self.controls)}] {text}"
            lines.append(text)
        if not items:
            lines.append("(This window does not tell what it shows. Use keys.)")
        if others:
            lines.append("Other open windows: " + " | ".join(others))
        return "\n".join(lines)

    @staticmethod
    def _wake(handle: int) -> bool:
        """Apps built on Chromium (Spotify, Discord, WhatsApp, browsers) show what they
        hold only after a screen reader has asked. True when this is such an app."""
        import win32gui

        inner: list[int] = []

        def look(child: int, _: Any) -> bool:
            if win32gui.GetClassName(child) == "Chrome_RenderWidgetHostHWND":
                inner.append(child)
            return True

        if not handle:
            return False
        try:
            win32gui.EnumChildWindows(handle, look, None)
        except Exception:  # no children is reported as an error
            pass
        for child in inner:
            ctypes.windll.user32.SendMessageTimeoutW(child, 0x003D, 0, 1, 2, 1000, None)  # WM_GETOBJECT, as a screen reader
            found = ctypes.c_void_p()
            iid = (ctypes.c_byte * 16)(*bytes.fromhex("e03687613d3ccf11810c00aa00389b71"))  # IID_IAccessible
            ctypes.oledll.oleacc.AccessibleObjectFromWindow(child, 0xFFFFFFFC, ctypes.byref(iid), ctypes.byref(found))
        return bool(inner) or win32gui.GetClassName(handle).startswith("Chrome_WidgetWin")

    def _items(self, handle: int) -> list[dict[str, Any]]:
        from pywinauto.uia_defines import IUIA

        uia, api = IUIA().iuia, IUIA().UIA_dll
        clickable = ["Button", "CheckBox", "ComboBox", "Edit", "Hyperlink", "ListItem", "MenuItem", "RadioButton",
                     "TabItem", "TreeItem", "DataItem", "Slider", "SplitButton", "Document"]
        kinds = {getattr(api, f"UIA_{name}ControlTypeId"): name for name in [*clickable, "Text"]}
        cache = uia.CreateCacheRequest()
        for name in ("Name", "ControlType", "BoundingRectangle", "IsEnabled", "HasKeyboardFocus", "ValueValue", "ToggleToggleState"):
            cache.AddProperty(getattr(api, f"UIA_{name}PropertyId"))
        wanted = uia.CreateAndCondition(
            uia.CreatePropertyCondition(api.UIA_IsOffscreenPropertyId, False),
            uia.CreateOrConditionFromArray([uia.CreatePropertyCondition(api.UIA_ControlTypePropertyId, k) for k in kinds]))
        try:
            found = uia.ElementFromHandle(handle).FindAllBuildCache(api.TreeScope_Descendants, wanted, cache)
        except Exception:  # the window closed or does not answer
            return []
        items: list[dict[str, Any]] = []
        seen: set[str] = set()
        for i in range(min(found.Length, 1500)):
            element = found.GetElement(i)
            kind = kinds.get(element.CachedControlType, "")
            name = re.sub(r"\s+", " ", element.CachedName or "").strip()[:120]
            box = element.CachedBoundingRectangle
            if box.right <= box.left or box.bottom <= box.top or (name in _WINDOW_PARTS and kind in ("Button", "MenuItem")):
                continue
            if kind == "Text":
                if name and name not in seen:  # a button's label is listed with the button
                    items.append({"text": f'text "{name}"', "clickable": False, "name": name, "row": False})
                    seen.add(name)
            else:
                value = element.GetCachedPropertyValue(api.UIA_ValueValuePropertyId) if kind in ("Edit", "ComboBox", "Document") else ""
                if not name and not value and kind not in ("Edit", "Document"):
                    continue
                text = f'{kind.lower()} "{name}"'
                if value:
                    text += f' holds "{re.sub(chr(13), "", str(value))[:400]}"'
                if kind in ("CheckBox", "Button"):
                    state = element.GetCachedPropertyValue(api.UIA_ToggleToggleStatePropertyId)
                    if state in (0, 1) and (kind == "CheckBox" or state):
                        text += " is on" if state else " is off"
                if element.CachedHasKeyboardFocus:
                    text += " (typing goes here)"
                if not element.CachedIsEnabled:
                    text += " (cannot be used now)"
                seen.add(name)
                items.append({"text": text, "clickable": True, "name": name or kind, "kind": kind, "x": (box.left + box.right) // 2,
                              "y": (box.top + box.bottom) // 2, "row": kind in ("ListItem", "DataItem", "TreeItem")})
        # A long list must not push out the box or button below it
        room = max(_MAX_ITEMS - sum(not item["row"] for item in items), 30)
        rows = [item for item in items if item["row"]][:room]
        return [item for item in items if not item["row"] or item in rows][:2 * _MAX_ITEMS]

    def control_name(self, number: int) -> str:
        if number not in self.controls:
            raise self._fail(f"There is no number {number} in the window. Read the window again.")
        return self.controls[number]["name"]

    def is_field(self, number: int) -> bool:
        """True where text can be typed, so not a button."""
        self.control_name(number)
        return self.controls[number]["kind"] in ("Edit", "Document", "ComboBox", "DataItem")

    def screenshot(self) -> bytes:
        """A small picture of the screen for the live view."""
        from PIL import ImageGrab

        picture = ImageGrab.grab()
        picture.thumbnail((1366, 1366))
        out = io.BytesIO()
        picture.convert("RGB").save(out, "JPEG", quality=60)
        return out.getvalue()

    # ── Acting ────────────────────────────────────────────────────────────────

    def open_app(self, name: str) -> str:
        apps = installed_apps()
        app = find_app(name, apps)
        before = {w["handle"] for w in self.windows()}
        if app:
            os.startfile(f"shell:AppsFolder\\{apps[app]}")
        elif re.fullmatch(r"[\w .+-]+", name) and not name.lower().endswith((".bat", ".cmd", ".ps1", ".vbs", ".js", ".reg")):
            try:
                os.startfile(name)  # an app Windows knows that is not in the Start menu
            except OSError:
                close = difflib.get_close_matches(name.lower(), [a.lower() for a in apps], n=5, cutoff=0.4)
                raise self._fail(f'No installed app is called "{name}".' + (f" Similar: {', '.join(close)}." if close else "")) from None
        else:
            raise self._fail(f'"{name}" is not the name of an app.')
        window = self._wait_for_window(before, (app or name).split()[-1])
        if not window:
            return f"{app or name} was started, but no window has appeared yet."
        return f'{app or name} is open.\n{self._describe()}'

    def open_path(self, path: Path) -> str:
        return self._open(str(path), path.stem)

    def open_link(self, link: str) -> str:
        return self._open(link, link.split(":")[0] if not link.startswith("http") else "")

    def _open(self, target: str, hint: str) -> str:
        before = {w["handle"] for w in self.windows()}
        try:
            os.startfile(target)
        except OSError as e:
            raise self._fail(f"{target} could not be opened: {e.strerror or e}") from e
        window = self._wait_for_window(before, hint)
        return f"Opened {target}.\n{self._describe()}" if window else f"{target} was opened, but no window has appeared yet."

    def _after(self, done: str) -> str:
        time.sleep(0.8)
        return f"{done}\n{self._describe()}"

    def click(self, number: int, double: bool = False) -> str:
        from pywinauto import mouse

        name = self.control_name(number)
        control = self.controls[number]
        self._focus()
        (mouse.double_click if double else mouse.click)(coords=(control["x"], control["y"]))
        return self._after(f'Clicked "{name}".')

    def type_text(self, text: str, number: int | None = None) -> str:
        from pywinauto.keyboard import send_keys

        if number is not None:
            self.click(number)
        self._focus()
        # In UTF-16 units, so that an emoji is two of them, as Windows wants it
        units = text.replace("\r\n", "\n").encode("utf-16-le")
        plain = "".join(chr(int.from_bytes(units[i:i + 2], "little")) for i in range(0, len(units), 2))
        send_keys(text_to_type(plain), pause=0.005, with_spaces=True, with_tabs=True, with_newlines=True)
        return self._after(f"Typed {len(text)} characters.")

    def press_keys(self, keys: str, times: int = 1) -> str:
        from pywinauto.keyboard import send_keys

        try:
            pressed = keys_to_press(keys)
        except ValueError as e:
            raise self._fail(str(e)) from e
        for _ in range(times):
            for key in pressed:
                if isinstance(key, int):
                    self._media_key(key)
                else:
                    if "LWIN" not in key:
                        self._focus()
                    send_keys(key, pause=0.02)
                time.sleep(0.05)
        return self._after(f"Pressed {keys}" + (f" {times} times." if times > 1 else "."))

    @staticmethod
    def _media_key(code: int) -> None:
        ctypes.windll.user32.keybd_event(code, 0, 0, 0)
        ctypes.windll.user32.keybd_event(code, 0, 2, 0)

    def set_volume(self, percent: int) -> str:
        for _ in range(50):  # each press is 2 %
            self._media_key(_MEDIA["volumedown"])
        for _ in range(round(percent / 2)):
            self._media_key(_MEDIA["volumeup"])
        return f"The volume is at {percent} %."

    def close_window(self, title: str = "") -> str:
        import win32gui

        window = self._pick(title) if title else self.current()
        if not window["handle"]:
            raise self._fail("No window is open.")
        self.target = window["handle"]
        win32gui.PostMessage(window["handle"], 0x0010, 0, 0)  # WM_CLOSE, the same as its X button
        for _ in range(10):
            time.sleep(0.3)
            if not win32gui.IsWindow(window["handle"]) or not win32gui.IsWindowVisible(window["handle"]):
                self.target = 0
                return f'Closed "{window["title"]}".'
        return f'"{window["title"]}" is still open. It may be asking something.\n{self._describe()}'

    def show_own_window(self) -> None:
        """Bring this assistant forward when it asks the user something."""
        import win32gui
        from pywinauto.controls.hwndwrapper import HwndWrapper

        def look(handle: int, _: Any) -> bool:
            if win32gui.IsWindowVisible(handle) and is_own_window(win32gui.GetWindowText(handle), ""):
                HwndWrapper(handle).set_focus()
                return False
            return True

        try:
            win32gui.EnumWindows(look, None)
        except Exception:  # stopping early is reported as an error
            pass

    # ── The computer ──────────────────────────────────────────────────────────

    def power(self, action: str, minutes: int = 0) -> str:
        wait = max(minutes * 60, 30)  # enough to save this run and to change one's mind
        when = f"in {minutes} minutes" if minutes else "in 30 seconds"
        if action in ("shutdown", "restart"):
            done = subprocess.run(["shutdown", "/s" if action == "shutdown" else "/r", "/t", str(wait)],
                                  capture_output=True, creationflags=_NO_WINDOW)
            if done.returncode:
                raise self._fail(done.stderr.decode(errors="replace").strip() or "Windows refused.")
            return f"The computer will {'shut down' if action == 'shutdown' else 'restart'} {when}."
        if action == "cancel":
            done = subprocess.run(["shutdown", "/a"], capture_output=True, creationflags=_NO_WINDOW)
            return "The planned shutdown was stopped." if done.returncode == 0 else "No shutdown was planned."
        if action == "lock":
            if not ctypes.windll.user32.LockWorkStation():
                raise self._fail("Windows did not lock.")
            return "The computer is locked."
        later = {"sleep": "rundll32.exe powrprof.dll,SetSuspendState 0,1,0", "sign_out": "shutdown /l"}.get(action)
        if not later:
            raise self._fail(f'"{action}" is not one of shutdown, restart, sign_out, sleep, lock, cancel.')
        wait = max(minutes * 60, 10)
        subprocess.Popen(f'cmd /c "ping -n {wait + 1} 127.0.0.1 >nul & {later}"', creationflags=_NO_WINDOW)
        return f"The computer will {'go to sleep' if action == 'sleep' else 'sign you out'} in {wait} seconds."

    def system_info(self) -> str:
        import psutil

        lines = [time.strftime("Time: %A %d %B %Y, %H:%M")]
        for part in psutil.disk_partitions():
            try:
                use = psutil.disk_usage(part.mountpoint)
                lines.append(f"Drive {part.mountpoint} {use.free / 1e9:.0f} GB free of {use.total / 1e9:.0f} GB")
            except OSError:
                continue  # an empty card reader
        memory = psutil.virtual_memory()
        lines.append(f"Memory: {memory.available / 1e9:.1f} GB free of {memory.total / 1e9:.1f} GB")
        battery = psutil.sensors_battery()
        if battery:
            lines.append(f"Battery: {battery.percent:.0f} %, {'charging' if battery.power_plugged else 'not charging'}")
        _, network = _powershell("Get-NetConnectionProfile | ForEach-Object { $_.Name + ' (' + $_.InterfaceAlias + '), ' + $_.IPv4Connectivity }", 20)
        lines.append(f"Network: {network or 'not connected'}")
        return "\n".join(lines)

    def run_command(self, command: str) -> str:
        try:
            code, text = _powershell(command)
        except subprocess.TimeoutExpired:
            raise self._fail("The command did not finish in 2 minutes.") from None
        if code:
            raise self._fail(f"The command failed ({code}): {text[:3000]}")
        return f"The command finished.\n{text[:4000]}"

    def wait(self, seconds: int) -> str:
        time.sleep(seconds)
        return self._describe()
