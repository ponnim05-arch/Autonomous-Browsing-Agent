"""
system_router.py — Environment router and tool registry for local system tasks.
==============================================================================
Exposes filesystem tools with strict argument validation. The LLM may select a
tool and supply arguments, but every path is validated against approved roots
here — the model can never bypass the permission layer.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from .file_metadata import file_metadata
from .file_operations import FileOperations
from .file_search import FileSearchEngine
from .permissions import SystemPermissions, get_permissions

logger = logging.getLogger(__name__)


class SystemAutomationRouter:
    """Routes validated filesystem tool calls to their implementations."""

    def __init__(self, permissions: SystemPermissions | None = None):
        self.permissions = permissions or get_permissions()
        self.search_engine = FileSearchEngine(self.permissions)
        self.file_ops = FileOperations(self.permissions)

    # ── Tool registry (strict schemas for LLM selection) ───────────────────

    def tool_registry(self) -> list[dict[str, Any]]:
        return [
            {
                "name": "search_local_files",
                "description": "Search user-approved local folders by filename, category, extension, date or size.",
                "parameters": {
                    "query": "str (optional): all or part of the filename",
                    "category": "str (optional): video|image|audio|document|spreadsheet|pdf|archive|code|executable",
                    "extensions": "list[str] (optional): e.g. ['.mp4', '.pdf']",
                    "folder_scope": "str (optional): restrict search to this approved folder",
                    "limit": "int (optional, default 50)",
                },
            },
            {
                "name": "get_file_metadata",
                "description": "Return metadata (size, dates, category) for an approved file.",
                "parameters": {"path": "str: approved absolute path"},
            },
            {
                "name": "open_local_file",
                "description": "Open an approved file with its default application.",
                "parameters": {"path": "str: approved absolute path"},
            },
            {
                "name": "open_local_folder",
                "description": "Open an approved folder in File Explorer.",
                "parameters": {"path": "str: approved absolute path"},
            },
            {
                "name": "reveal_file_in_explorer",
                "description": "Open File Explorer with the approved file selected.",
                "parameters": {"path": "str: approved absolute path"},
            },
            {
                "name": "launch_app",
                "description": "Launch a Windows desktop application from the allowlist registry (notepad, calc, paint, cmd, ...) — never a web page.",
                "parameters": {"alias": "str: application alias (e.g. 'notepad', 'calculator', 'paint')"},
            },
            {
                "name": "launch_and_type",
                "description": "Launch a Windows desktop application and type text into its window.",
                "parameters": {
                    "alias": "str: application alias (e.g. 'notepad')",
                    "text": "str: text to type after the app window is focused",
                },
            },
        ]

    # ── Status / drives / permissions ──────────────────────────────────────

    def get_status(self) -> dict[str, Any]:
        return {
            "platform": "windows" if Path("C:/").exists() else "other",
            "approved_roots": [str(r) for r in self.permissions.roots],
            "tools": [t["name"] for t in self.tool_registry()],
            "file_search_enabled": True,
            "desktop_engine_enabled": True,
        }

    def list_drives(self) -> list[dict[str, Any]]:
        """Enumerate fixed/removable drives and mark which are approved."""
        import string

        drives: list[dict[str, Any]] = []
        for letter in string.ascii_uppercase:
            root = Path(f"{letter}:/")
            if not root.exists():
                continue
            approved = any(str(r).upper().startswith(f"{letter}:") for r in self.permissions.roots)
            drives.append({"drive": f"{letter}:", "path": str(root), "approved": approved})
        return drives

    def get_permissions_state(self) -> dict[str, Any]:
        return {"approved_roots": self.permissions.approved_roots()}

    def update_permissions(
        self,
        add_roots: list[str] | None = None,
        remove_roots: list[str] | None = None,
    ) -> dict[str, Any]:
        out: dict[str, Any] = {"added": [], "removed": [], "errors": []}
        for r in add_roots or []:
            res = self.permissions.add_root(r)
            if res.get("success"):
                out["added"].append(r)
            else:
                out["errors"].append({"path": r, "error": res.get("error")})
        for r in remove_roots or []:
            res = self.permissions.remove_root(r)
            if res.get("success"):
                out["removed"].append(r)
            else:
                out["errors"].append({"path": r, "error": res.get("error")})
        return out

    # ── Filesystem tools ───────────────────────────────────────────────────

    def search_files(self, args: dict[str, Any]) -> dict[str, Any]:
        return self.search_engine.search(
            query=str(args.get("query") or ""),
            category=args.get("category"),
            extensions=args.get("extensions"),
            folder_scope=args.get("folder_scope"),
            modified_after=args.get("modified_after"),
            modified_before=args.get("modified_before"),
            min_size_bytes=args.get("min_size_bytes"),
            max_size_bytes=args.get("max_size_bytes"),
            limit=int(args.get("limit") or 50),
        )

    def get_file_metadata(self, args: dict[str, Any]) -> dict[str, Any]:
        path = args.get("path", "")
        try:
            approved = self.permissions.require_approved(path)
        except PermissionError as e:
            return {"success": False, "error": str(e)}
        if not approved.exists():
            return {"success": False, "error": f"Path not found: {approved}"}
        return {"success": True, "metadata": file_metadata(approved)}

    def open_file(self, args: dict[str, Any]) -> dict[str, Any]:
        return self.file_ops.open_file(args.get("path", ""))

    def open_folder(self, args: dict[str, Any]) -> dict[str, Any]:
        return self.file_ops.open_folder(args.get("path", ""))

    def reveal_file(self, args: dict[str, Any]) -> dict[str, Any]:
        return self.file_ops.reveal_file(args.get("path", ""))

    # ── Desktop app tools ─────────────────────────────────────────────────

    def launch_app_tool(self, args: dict[str, Any]) -> dict[str, Any]:
        """Launch a desktop application (lazy-imported to keep tests import-light)."""
        from .app_launcher import launch_app

        return launch_app(str(args.get("alias") or ""))

    def launch_and_type_tool(self, args: dict[str, Any]) -> dict[str, Any]:
        """Launch a desktop application and type text into its window."""
        from .app_launcher import launch_and_type

        text = args.get("text")
        return launch_and_type(str(args.get("alias") or ""), None if text in (None, "") else str(text))

    # ── Dispatch ───────────────────────────────────────────────────────────

    def execute_tool(self, tool: str, args: dict[str, Any]) -> dict[str, Any]:
        handlers = {
            "search_local_files": self.search_files,
            "get_file_metadata": self.get_file_metadata,
            "open_local_file": self.open_file,
            "open_local_folder": self.open_folder,
            "reveal_file_in_explorer": self.reveal_file,
            "launch_app": self.launch_app_tool,
            "launch_and_type": self.launch_and_type_tool,
        }
        handler = handlers.get(tool)
        if handler is None:
            return {"success": False, "error": f"Unknown tool: {tool}"}
        return handler(args)


_singleton: SystemAutomationRouter | None = None


def get_system_router() -> SystemAutomationRouter:
    global _singleton
    if _singleton is None:
        _singleton = SystemAutomationRouter()
    return _singleton
