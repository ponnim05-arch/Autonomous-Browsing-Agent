"""
Tests for the system_automation filesystem add-on:
- approved-root path validation (traversal / symlink / protected dirs)
- file search (exact, partial, category, extension)
- task classifier intent detection
- tool registry dispatch (security rejections)
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from agent_framework.system_automation import (
    FilesystemIntent,
    SystemAutomationRouter,
    SystemPermissions,
    detect_filesystem_intent,
)
from agent_framework.system_automation.file_classifier import normalize_category_request


@pytest.fixture
def approved_env(tmp_path):
    """Create a temp tree and approve only its 'docs' subfolder."""
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "vacation_movie.mp4").write_text("v")
    (docs / "report.pdf").write_text("p")
    (docs / "notes.txt").write_text("n")
    (docs / "calc.py").write_text("x=1")

    secret = tmp_path / "secret"
    secret.mkdir()
    (secret / "wallet.txt").write_text("s")

    perms = SystemPermissions(store_path=tmp_path / "perm.json")
    perms.roots = [docs]
    return perms, docs, secret


class TestPermissions:
    def test_approved_path_passes(self, approved_env):
        perms, docs, _ = approved_env
        assert perms.is_path_approved(docs / "notes.txt")

    def test_unapproved_path_rejected(self, approved_env):
        perms, _, secret = approved_env
        assert not perms.is_path_approved(secret / "wallet.txt")
        with pytest.raises(PermissionError):
            perms.require_approved(secret / "wallet.txt")

    def test_traversal_rejected(self, approved_env):
        perms, docs, _ = approved_env
        # .. inside an approved root escapes it — must be rejected
        assert not perms.is_path_approved(docs / ".." / "secret" / "wallet.txt")

    def test_protected_dir_rejected(self, approved_env):
        perms, _, _ = approved_env
        assert not perms.is_path_approved(r"C:\Windows\System32\drivers\etc\hosts")
        res = perms.add_root(r"C:\Windows")
        assert not res["success"]

    def test_nonexistent_file_open_rejected(self, approved_env):
        perms, docs, _ = approved_env
        router = SystemAutomationRouter(perms)
        res = router.execute_tool("open_local_file", {"path": str(docs / "does_not_exist.bin")})
        assert not res["success"]


class TestSearch:
    def test_partial_match(self, approved_env):
        perms, _, _ = approved_env
        engine = SystemAutomationRouter(perms)
        res = engine.search_files({"query": "vacation"})
        names = [r["name"] for r in res["results"]]
        assert "vacation_movie.mp4" in names

    def test_category_filter(self, approved_env):
        perms, _, _ = approved_env
        engine = SystemAutomationRouter(perms)
        res = engine.search_files({"query": "", "category": "video"})
        assert [r["name"] for r in res["results"]] == ["vacation_movie.mp4"]

    def test_extension_filter(self, approved_env):
        perms, _, _ = approved_env
        engine = SystemAutomationRouter(perms)
        res = engine.search_files({"query": "", "extensions": [".py"]})
        assert [r["name"] for r in res["results"]] == ["calc.py"]

    def test_no_results_outside_roots(self, approved_env):
        perms, _, _ = approved_env
        engine = SystemAutomationRouter(perms)
        res = engine.search_files({"query": "wallet"})
        assert res["results"] == []


class TestToolRegistry:
    def test_metadata_unapproved_rejected(self, approved_env):
        perms, _, secret = approved_env
        router = SystemAutomationRouter(perms)
        res = router.execute_tool("get_file_metadata", {"path": str(secret / "wallet.txt")})
        assert not res["success"]

    def test_metadata_approved(self, approved_env):
        perms, docs, _ = approved_env
        router = SystemAutomationRouter(perms)
        res = router.execute_tool("get_file_metadata", {"path": str(docs / "report.pdf")})
        assert res["success"]
        assert res["metadata"]["category"] == "pdf"

    def test_unknown_tool(self, approved_env):
        perms, _, _ = approved_env
        router = SystemAutomationRouter(perms)
        res = router.execute_tool("delete_file", {"path": "anything"})
        assert not res["success"]


class TestClassifier:
    def test_movies_task(self):
        intent = detect_filesystem_intent("Find all movies on my laptop")
        assert intent.matched
        assert intent.category == "video"
        assert intent.action == "search"

    def test_downloads_open_task(self):
        intent = detect_filesystem_intent("open my downloads")
        assert intent.matched
        assert intent.folder_scope is not None and "Downloads" in intent.folder_scope

    def test_web_task_not_matched(self):
        intent = detect_filesystem_intent("Search Google for movies to watch")
        assert not intent.matched

    def test_generic_browser_task_not_matched(self):
        intent = detect_filesystem_intent("Open ChatGPT and ask about quantum computing")
        assert not intent.matched

    def test_local_file_open_task(self):
        intent = detect_filesystem_intent("open the calculator.py file on my computer")
        assert intent.matched
        assert intent.action in ("open", "search")

    def test_category_alias(self):
        assert normalize_category_request("movies") == "video"
        assert normalize_category_request("pdfs") == "pdf"
        assert normalize_category_request("bogus") is None
