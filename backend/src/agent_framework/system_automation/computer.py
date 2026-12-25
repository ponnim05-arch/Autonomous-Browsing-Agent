"""The tools an agent has on this computer, and the questions it must ask first.

Every tool goes through `Computer.run`, and that is where the safety rules are:
whatever the model decides, an action that cannot simply be undone raises
`NeedsApproval` until the user has allowed exactly that action. Windows itself
(apps, windows, keys, power) is reached through `desktop`, see windows.py.
"""

from __future__ import annotations

import os
import re
import shutil
import zipfile
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from xml.sax.saxutils import escape

from .file_classifier import classify, normalize_category_request
from .file_search import FileSearchEngine
from .permissions import SystemPermissions, get_permissions
from .windows import known_folders, only_media

TOOLS = """open_app: name - start an installed app, or bring it to the front
open: path - open a file, a folder, a web link (https://...) or an app link (spotify:..., ms-settings:...)
find_files: name, kind, folder, newest - look for files. Every argument is optional; kind is image, video, audio, document, spreadsheet, pdf, archive or code; newest: yes puts the latest first
list_folder: path
read_file: path - the text of a text or Word file
write_file: path, append, text - make a text or Word (.docx) file with this text. append: yes adds to the end instead
make_folder: path
copy: path, to, kind
move: path, to, kind - also renames. path may hold * ("Downloads\\*.zip"); path a folder with kind: images takes every image in it
delete: path, kind - to the Recycle Bin
read_window: window - what the open window shows, with numbers to click. window (part of a title) switches to another window
click: number - click that numbered thing. double: yes for a double click
type_text: number, text - type into the window. number is optional: the text field to click first
press_keys: keys, times - such as enter, ctrl+s, alt+f4, tab, playpause, nexttrack, volumeup
close_window: window
set_volume: percent
power: action, minutes - action is shutdown, restart, sign_out, sleep, lock, or cancel to stop a planned shutdown
system_info: - time, disk space, battery, memory, network
run_command: command - a PowerShell command, for what no other tool can do
wait: seconds"""

_TEXT_LIMIT = 6000
_MANY_FILES = 10
# Office and other formats that are not plain text; the app itself must make them
_NOT_TEXT = {".xlsx", ".xls", ".pptx", ".ppt", ".doc", ".pdf", ".zip", ".rar", ".7z", ".exe", ".msi",
             ".jpg", ".jpeg", ".png", ".gif", ".bmp", ".mp3", ".mp4", ".mkv", ".wav"}
_RUNS_CODE = {".exe", ".msi", ".bat", ".cmd", ".com", ".ps1", ".vbs", ".vbe", ".js", ".jse", ".wsf",
              ".hta", ".scr", ".reg", ".lnk", ".url", ".pif", ".cpl", ".msc", ".jar", ".py"}
_PRIVATE = re.compile(r"(^|[\\/])(\.env|\.ssh|\.aws|\.gnupg|id_rsa|id_ed25519)|password|credential|\.(pem|key|pfx|kdbx)$", re.I)
_RISKY_BUTTON = re.compile(
    r"\b(delete|remove|erase|uninstall|format|reset|send|post|publish|submit|share|pay|buy|purchase|order|"
    r"transfer|sign out|log ?out|shut ?down|restart|empty|don.?t save|discard|replace|overwrite|allow|yes)\b", re.I)
_TERMINALS = {"cmd.exe", "powershell.exe", "pwsh.exe", "windowsterminal.exe", "conhost.exe", "openconsole.exe", "wt.exe",
              "powershell_ise.exe", "mintty.exe", "bash.exe", "wsl.exe", "ubuntu.exe", "alacritty.exe", "regedit.exe"}
_CHATS = {"whatsapp.exe", "whatsapp.root.exe", "telegram.exe", "slack.exe", "discord.exe", "ms-teams.exe", "teams.exe",
          "signal.exe", "olk.exe", "outlook.exe"}
_SAFE_LINKS = {"http", "https", "mailto", "spotify", "ms-settings"}


class ToolError(Exception):
    """The action did not work; the text tells the model why."""


class NeedsApproval(Exception):
    """The user must allow this first; the text is the question for them."""


def _yes(value: Any) -> bool:
    return str(value or "").strip().lower() in ("yes", "true", "1")


def _count(paths: list[Path]) -> str:
    return f'"{paths[0].name}"' if len(paths) == 1 else f"{len(paths)} files"


class Computer:
    def __init__(self, goal: str, *, desktop: Any = None, permissions: SystemPermissions | None = None,
                 folders: dict[str, Path] | None = None):
        if desktop is None:
            from .windows import Desktop

            desktop = Desktop()
        self.goal = goal
        self.desktop = desktop
        self.permissions = permissions or get_permissions()
        self.folders = folders if folders is not None else known_folders()
        self.has_read = False  # something not written by the user is now in the conversation
        self.names = [line.split(":")[0] for line in TOOLS.splitlines()]

    # ── The one way in ────────────────────────────────────────────────────────

    def run(self, tool: str, args: dict[str, str], *, approved: bool = False) -> str:
        """Do it and say what happened. Raises ToolError or NeedsApproval."""
        if tool not in self.names:
            raise ToolError(f'There is no tool "{tool}".')
        if tool in ("click", "type_text", "press_keys") and self.desktop.current()["own"]:
            raise ToolError("That is this assistant's own window. Open or read the right window first.")
        question = self._question(tool, args)
        if question and not approved:
            raise NeedsApproval(question)
        try:
            return getattr(self, "_" + tool)(args)
        except (OSError, shutil.Error) as e:
            raise ToolError(str(e)) from e

    def _question(self, tool: str, args: dict[str, str]) -> str | None:
        """What to ask the user before this action, or None when it is harmless."""
        if tool == "delete":
            paths = [self._changeable(path) for path in self._select(args, change=True)]
            where = paths[0].parent
            inside = sum(1 for p in paths if p.is_dir())
            extra = " with everything in it" if inside and len(paths) == 1 else ""
            names = "".join(f"\n{p.name}" for p in paths[:20]) if len(paths) > 1 else ""
            more = f"\nand {len(paths) - 20} more" if len(paths) > 20 else ""
            return f"Move {_count(paths)}{extra} from {where} to the Recycle Bin?{names}{more}"
        if tool == "write_file":
            path = self._changeable(self._path(args))
            if self._starts_with_windows(path):
                return f'Let "{path.name}" run every time you sign in to Windows?'
            if path.exists() and _yes(args.get("append")) and path.suffix.lower() in _RUNS_CODE:
                return f'Change the program "{path.name}" in {path.parent}?'
            if path.exists() and not _yes(args.get("append")):
                return f'Replace "{path.name}" in {path.parent}? The old version goes to the Recycle Bin.'
        if tool in ("move", "copy"):
            pairs = self._pairs(tool, args)
            if pairs and self._starts_with_windows(pairs[0][1]):
                return f'Let "{pairs[0][1].name}" run every time you sign in to Windows?'
            taken = [to for _, to in pairs if to.exists()]
            if taken:
                return f"Replace {_count(taken)} in {taken[0].parent}? The old version goes to the Recycle Bin."
            if tool == "move" and len(pairs) > _MANY_FILES:
                return f"Move {len(pairs)} files from {pairs[0][0].parent} to {pairs[0][1].parent}?"
        if tool == "power" and args.get("action") in ("shutdown", "restart", "sign_out"):
            words = {"shutdown": "Shut down", "restart": "Restart", "sign_out": "Sign out of"}[args["action"]]
            minutes = self._minutes(args)
            return f"{words} this computer{f' in {minutes} minutes' if minutes else ''}? Save your open work first."
        if tool == "run_command":
            return f"Run this command?\n{self._need(args, 'command')}"
        if tool == "read_file" and _PRIVATE.search(str(self._path(args))):
            return f'Read "{self._path(args).name}"? It may hold secrets, and its text is sent to the AI model.'
        if tool == "open":
            return self._question_open(self._need(args, "path"))
        if tool == "press_keys" and only_media(self._need(args, "keys")):
            return None
        window = self.desktop.current() if tool in ("click", "type_text", "press_keys") else {}
        process, title = window.get("process", "").lower(), window.get("title", "")
        if tool == "click":
            name = self.desktop.control_name(self._number(args))
            if _RISKY_BUTTON.search(name):
                return f'Click "{name}" in {title}?'
        if tool in ("type_text", "press_keys") and (process in _TERMINALS or title.lower() == "run"):
            return f"Type this into {title}?\n{args.get('text') or args.get('keys')}"
        if tool == "press_keys":
            keys = self._need(args, "keys").lower()
            if process == "explorer.exe" and re.search(r"\b(delete|del)\b", keys):
                return f"Press {keys} in {title}? It deletes what is selected."
            if process in _CHATS and "enter" in keys:
                return f"Send what is typed in {title}?"
            if _RISKY_BUTTON.search(title) and re.search(r"\b(enter|space|alt|y)\b", keys):
                return f'Press {keys} in "{title}"?'
        return None

    def _question_open(self, target: str) -> str | None:
        scheme = self._scheme(target)
        if scheme:
            if scheme not in _SAFE_LINKS:
                return f"Open this link?\n{target}"
            host = urlsplit(target).hostname or ""
            named = [n.removeprefix("www.") for n in re.findall(r"[\w-]+(?:\.[\w-]+)+", self.goal.lower())]
            theirs = any(host == n or host.endswith("." + n) for n in named)
            if scheme.startswith("http") and self.has_read and not theirs:
                return f"Open this web page?\n{target}"
            return None
        path = self._path({"path": target})
        return f'Run "{path.name}" from {path.parent}?' if path.suffix.lower() in _RUNS_CODE else None

    @staticmethod
    def _starts_with_windows(path: Path) -> bool:
        return "startup" in (part.lower() for part in path.parent.parts)

    # ── Reading arguments ─────────────────────────────────────────────────────

    @staticmethod
    def _need(args: dict[str, str], name: str) -> str:
        value = str(args.get(name) or "").strip()
        if not value:
            raise ToolError(f"The argument {name} is missing.")
        return value

    def _number(self, args: dict[str, str]) -> int:
        found = re.search(r"\d+", self._need(args, "number"))
        if not found:
            raise ToolError("number must be one of the numbers shown in the window.")
        return int(found[0])

    @staticmethod
    def _minutes(args: dict[str, str]) -> int:
        found = re.search(r"\d+", str(args.get("minutes") or ""))
        return int(found[0]) if found else 0

    @staticmethod
    def _scheme(target: str) -> str:
        found = re.match(r"([a-z][a-z0-9+.-]+):", target, re.I)  # two letters or more, so not C:
        return found[1].lower() if found else ""

    def _path(self, args: dict[str, str], name: str = "path") -> Path:
        """A full path from what the model wrote: "Documents\\a.txt", "~/a.txt" or "C:\\a.txt"."""
        text = os.path.expandvars(os.path.expanduser(self._need(args, name).strip("\"'")))
        path = Path(text)
        if not path.is_absolute() and not re.match(r"[A-Za-z]:[\\/]", text):
            first, *rest = re.split(r"[\\/]", text)
            known = {key.lower(): folder for key, folder in self.folders.items()}
            base = known.get(first.lower())
            path = base.joinpath(*rest) if base else self.folders["Documents"].joinpath(first, *rest)
        return path

    def _allowed(self, path: Path) -> Path:
        full = self.permissions._safe_canonicalize(path)
        if full is None or not (self.permissions.is_path_approved(full) or self.permissions._is_protected(path)):
            raise ToolError(f"{path} is outside the folders this assistant may use.")
        return full

    def _not_windows(self, path: Path) -> None:
        if self.permissions._is_protected(path) or re.match(r"[a-z]:[\\/](windows|program files|programdata)", str(path), re.I):
            raise ToolError("Files of Windows and of installed programs are never changed by this assistant.")

    def _changeable(self, path: Path) -> Path:
        """Refuses to change Windows, installed programs, or a whole user folder."""
        self._not_windows(path)
        full = self._allowed(path)
        whole = {full.anchor and Path(full.anchor), *(f.resolve() for f in self.folders.values()),
                 *(f.resolve().parent for f in self.folders.values())}
        if full in whole:
            raise ToolError(f"{full} is a whole user folder; it is never deleted, moved or replaced.")
        return full

    def _exists(self, path: Path) -> Path:
        full = self._allowed(path)
        if not full.exists():
            raise ToolError(f"{path} was not found.")
        return full

    def _select(self, args: dict[str, str], *, change: bool) -> list[Path]:
        """The files meant by path (which may hold *) and kind."""
        path = self._path(args)
        if change:
            self._not_windows(path)
        kind = normalize_category_request(args.get("kind"))
        if "*" in path.name or "?" in path.name:
            found = sorted(self._allowed(path.parent).glob(path.name))
        elif kind and path.is_dir():
            found = sorted(p for p in self._allowed(path).iterdir() if p.is_file())
        else:
            return [self._exists(path)]
        if kind:
            found = [p for p in found if classify(p.name) == kind]
        if not found:
            raise ToolError(f"No matching files were found in {path if path.is_dir() else path.parent}.")
        return found

    def _pairs(self, tool: str, args: dict[str, str]) -> list[tuple[Path, Path]]:
        sources = self._select(args, change=tool == "move")
        to = self._path(args, "to")
        self._changeable(to / "x")
        into = to.is_dir() or len(sources) > 1 or str(args["to"]).rstrip().endswith(("/", "\\"))
        if tool == "move":
            for source in sources:
                self._changeable(source)
        pairs = [(source, to / source.name if into else to) for source in sources]
        return [(a, b) for a, b in pairs if a != b]

    @staticmethod
    def _to_bin(path: Path) -> None:
        from send2trash import send2trash

        send2trash(str(path))
        if path.exists():
            raise ToolError(f"{path} could not be moved to the Recycle Bin.")

    # ── Files ─────────────────────────────────────────────────────────────────

    def _find_files(self, args: dict[str, str]) -> str:
        engine = FileSearchEngine(self.permissions)
        name = str(args.get("name") or "").strip("\"' ")
        kind, extension = args.get("kind"), None
        if ending := re.fullmatch(r"\*?(\.\w+)", name):  # "*.pdf"
            name, extension = "", [ending[1]]
        name = name.replace("*", " ").strip()
        if normalize_category_request(kind) is None:
            kind = None
        folder = args.get("folder")
        places = [[self._exists(self._path(args, "folder"))]] if folder else [
            [f for f in dict.fromkeys(self.folders.values()) if f.is_dir()], list(self.permissions.roots)]
        for roots in places:
            found: list[dict] = []
            for root in roots:
                found += engine.search(name, category=kind, extensions=extension,
                                       folder_scope=str(root), limit=100_000)["results"]
            if found:
                break
        else:
            return "No files were found. Try fewer arguments: only kind, or only one word of the name."
        if _yes(args.get("newest")):
            found.sort(key=lambda f: -f["modified_time"])
        else:
            found.sort(key=lambda f: -f["match_score"])
        lines = [f"{f['path']} ({f['size_bytes']:,} bytes)" for f in found[:30]]
        return f"{len(found)} files" + (", the first 30" if len(found) > 30 else "") + ":\n" + "\n".join(lines)

    def _list_folder(self, args: dict[str, str]) -> str:
        folder = self._exists(self._path(args))
        items = sorted(folder.iterdir(), key=lambda p: (p.is_file(), p.name.lower()))
        lines = [p.name + ("" if p.is_file() else os.sep) for p in items[:100]]
        return f"{folder} holds {len(items)} items:\n" + "\n".join(lines) if items else f"{folder} is empty."

    def _read_file(self, args: dict[str, str]) -> str:
        path = self._exists(self._path(args))
        if path.suffix.lower() == ".docx":
            with zipfile.ZipFile(path) as doc:
                xml = doc.read("word/document.xml").decode("utf-8")
            text = re.sub(r"<[^>]+>", "", re.sub(r"</w:p>", "\n", xml))
            text = text.replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"').replace("&amp;", "&").strip()
        else:
            data = path.read_bytes()[:4 * _TEXT_LIMIT]
            if path.suffix.lower() in _NOT_TEXT or (b"\0" in data and not data.startswith((b"\xff\xfe", b"\xfe\xff"))):
                raise ToolError(f"{path.name} is not a text file. Open it instead.")
            for encoding in ("utf-16" if data.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig", "cp1252"):
                try:
                    text = data.decode(encoding)
                    break
                except UnicodeDecodeError:
                    continue
            else:
                text = data.decode("utf-8", "replace")
        self.has_read = True
        return f"Text of {path}:\n{text[:_TEXT_LIMIT]}" + ("\n(the rest is left out)" if len(text) > _TEXT_LIMIT else "")

    def _write_file(self, args: dict[str, str]) -> str:
        path = self._changeable(self._path(args))
        text = str(args.get("text") or "")
        suffix = path.suffix.lower()
        if suffix in _NOT_TEXT:
            raise ToolError(f"A {suffix} file cannot be written as text. Use .txt, .docx or .csv, or make it in its own app.")
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            if _yes(args.get("append")):
                old = path.read_text(encoding="utf-8")
                path.write_text(old + ("" if old.endswith("\n") or not old else "\n") + text, encoding="utf-8")
                return f"Added {len(text)} characters to {path}."
            self._to_bin(path)
        if suffix == ".docx":
            _write_docx(path, text)
        else:
            path.write_text(text, encoding="utf-8")
        return f"Saved {path} ({path.stat().st_size:,} bytes)."

    def _make_folder(self, args: dict[str, str]) -> str:
        path = self._allowed(self._path(args))
        path.mkdir(parents=True, exist_ok=True)
        return f"The folder {path} is there."

    def _move(self, args: dict[str, str]) -> str:
        return self._transfer("move", args)

    def _copy(self, args: dict[str, str]) -> str:
        return self._transfer("copy", args)

    def _transfer(self, tool: str, args: dict[str, str]) -> str:
        pairs = self._pairs(tool, args)
        for source, to in pairs:
            to.parent.mkdir(parents=True, exist_ok=True)
            if to.exists():
                self._to_bin(to)
            if tool == "move":
                shutil.move(source, to)
            elif source.is_dir():
                shutil.copytree(source, to)
            else:
                shutil.copy2(source, to)
            if not to.exists():
                raise ToolError(f"{to} was not made.")
        if not pairs:
            return "It is already there."
        done = "Moved" if tool == "move" else "Copied"
        return f"{done} {pairs[0][0]} to {pairs[0][1]}." if len(pairs) == 1 else f"{done} {len(pairs)} files to {pairs[0][1].parent}."

    def _delete(self, args: dict[str, str]) -> str:
        paths = [self._changeable(path) for path in self._select(args, change=True)]
        for path in paths:
            self._to_bin(path)
        return f"Deleted {_count(paths)} from {paths[0].parent}. It can be restored from the Recycle Bin."

    # ── Windows ───────────────────────────────────────────────────────────────

    def _open(self, args: dict[str, str]) -> str:
        target = self._need(args, "path").strip("\"'")
        if self._scheme(target):
            return self.desktop.open_link(target)
        return self.desktop.open_path(self._exists(self._path({"path": target})))

    def _open_app(self, args: dict[str, str]) -> str:
        return self.desktop.open_app(self._need(args, "name"))

    def _read_window(self, args: dict[str, str]) -> str:
        self.has_read = True
        return self.desktop.read_window(args.get("window") or "")

    def _click(self, args: dict[str, str]) -> str:
        return self.desktop.click(self._number(args), _yes(args.get("double")))

    def _type_text(self, args: dict[str, str]) -> str:
        text = str(args.get("text") or "")
        if not text:
            raise ToolError("The argument text is missing.")
        number = self._number(args) if args.get("number") else None
        if number is not None and not self.desktop.is_field(number):
            raise ToolError(f'"{self.desktop.control_name(number)}" is not a text field. Leave out number to type into the window.')
        return self.desktop.type_text(text, number)

    def _press_keys(self, args: dict[str, str]) -> str:
        found = re.search(r"\d+", str(args.get("times") or "1"))
        return self.desktop.press_keys(self._need(args, "keys"), min(int(found[0]) if found else 1, 50))

    def _close_window(self, args: dict[str, str]) -> str:
        return self.desktop.close_window(args.get("window") or "")

    def _set_volume(self, args: dict[str, str]) -> str:
        found = re.search(r"\d+", self._need(args, "percent"))
        return self.desktop.set_volume(min(int(found[0]) if found else 50, 100))

    def _power(self, args: dict[str, str]) -> str:
        action = self._need(args, "action").lower().replace(" ", "_")
        return self.desktop.power(action, self._minutes(args))

    def _system_info(self, args: dict[str, str]) -> str:
        return self.desktop.system_info()

    def _run_command(self, args: dict[str, str]) -> str:
        self.has_read = True
        return self.desktop.run_command(self._need(args, "command"))

    def _wait(self, args: dict[str, str]) -> str:
        found = re.search(r"\d+", str(args.get("seconds") or "2"))
        return self.desktop.wait(min(int(found[0]) if found else 2, 15))


def _write_docx(path: Path, text: str) -> None:
    """The smallest file Word opens: one paragraph for each line."""
    lines = "".join(f'<w:p><w:r><w:t xml:space="preserve">{escape(line)}</w:t></w:r></w:p>' for line in text.split("\n"))
    head = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    kind = "http://schemas.openxmlformats.org"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as doc:
        doc.writestr("[Content_Types].xml", f'{head}<Types xmlns="{kind}/package/2006/content-types">'
                     '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                     '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.'
                     'wordprocessingml.document.main+xml"/></Types>')
        doc.writestr("_rels/.rels", f'{head}<Relationships xmlns="{kind}/package/2006/relationships">'
                     f'<Relationship Id="rId1" Type="{kind}/officeDocument/2006/relationships/officeDocument" '
                     'Target="word/document.xml"/></Relationships>')
        doc.writestr("word/document.xml", f'{head}<w:document xmlns:w="{kind}/wordprocessingml/2006/main">'
                     f"<w:body>{lines}</w:body></w:document>")
