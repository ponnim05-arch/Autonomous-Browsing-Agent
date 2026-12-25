"""
Tests for the system_automation filesystem add-on:
- approved-root path validation (traversal / symlink / protected dirs)
- file search (exact, partial, category, extension)
- tool registry dispatch (security rejections)
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from agent_framework.system_automation import (
    SystemAutomationRouter,
    SystemPermissions,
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


def test_category_alias():
    assert normalize_category_request("movies") == "video"
    assert normalize_category_request("pdfs") == "pdf"
    assert normalize_category_request("bogus") is None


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
