"""On a small server the app must stop a run that is too big, not go down with it."""

import asyncio
import subprocess
import sys
from pathlib import Path

import pytest
from starlette.testclient import TestClient

import server
from agent_framework.config import AgentConfig
from agent_framework.modules import browser_executor
from agent_framework.modules.browser_executor import BrowserExecutor
from agent_framework.utils import memory

MB = 1024 * 1024


# ── Reading the memory limit ──────────────────────────────────────────────────

@pytest.fixture
def cgroup(tmp_path, monkeypatch):
    monkeypatch.delenv("MEMORY_LIMIT_MB", raising=False)
    monkeypatch.setattr(memory, "CGROUP", tmp_path)
    return tmp_path


def _v2(root, limit, used, reclaimable):
    (root / "memory.max").write_text(f"{limit}\n")
    (root / "memory.current").write_text(f"{used}\n")
    (root / "memory.stat").write_text(f"anon 5\ninactive_file {reclaimable}\n")


def test_reads_the_limit_and_what_is_really_used(cgroup):
    _v2(cgroup, 512 * MB, 400 * MB, 100 * MB)
    assert memory.limit_bytes() == 512 * MB
    assert memory.used_bytes() == 300 * MB
    assert not memory.is_nearly_full()


def test_reads_the_older_layout(cgroup):
    old = cgroup / "memory"
    old.mkdir()
    (old / "memory.limit_in_bytes").write_text(str(512 * MB))
    (old / "memory.usage_in_bytes").write_text(str(500 * MB))
    (old / "memory.stat").write_text(f"inactive_file 1\ntotal_inactive_file {4 * MB}\n")
    assert memory.used_bytes() == 496 * MB
    assert memory.is_nearly_full()


@pytest.mark.parametrize("limit", ["max", str(9223372036854771712)])
def test_no_limit_means_never_full(cgroup, limit):
    _v2(cgroup, limit, 400 * MB, 0)
    assert memory.limit_bytes() is None
    assert not memory.is_nearly_full()


def test_a_computer_without_cgroups_is_never_full(cgroup):
    assert not memory.is_nearly_full()


# ── Stopping the run ──────────────────────────────────────────────────────────

class _Logger:
    ended = None

    async def end_run(self, **kwargs):
        self.ended = kwargs


@pytest.fixture
def manager(monkeypatch):
    fresh = server.ConnectionManager()
    monkeypatch.setattr(server, "ws_manager", fresh)
    return fresh


def test_a_run_that_fills_the_memory_is_stopped_with_a_reason(manager, monkeypatch):
    closed = []

    async def close():
        closed.append(True)

    monkeypatch.setattr(server, "_close_browser_sessions", close)
    monkeypatch.setattr(server.memory, "is_nearly_full", lambda: True)
    monkeypatch.setattr(server, "MEMORY_CHECK_SECONDS", 0)
    log = _Logger()

    async def scenario():
        manager.run_cancel_events["big"] = asyncio.Event()
        await asyncio.wait_for(server._guard_memory("big"), 5)
        assert manager.run_cancel_events["big"].is_set()
        metrics = server.MetricsCollector()
        metrics.start()
        await server._end_cancelled_run("big", log, metrics)

    asyncio.run(scenario())
    assert closed
    assert log.ended["status"] == "failed"
    assert manager.run_outcomes["big"]["status"] == "failed"
    assert "memory" in manager.run_outcomes["big"]["message"]


def test_the_reason_wins_over_the_error_it_causes(manager):
    manager.stop_reasons["big"] = "Out of memory."
    asyncio.run(manager.broadcast("big", "run_finished", {"status": "partial", "message": "Target closed"}))
    assert manager.run_outcomes["big"]["message"] == "Out of memory."
    assert manager.run_outcomes["big"]["status"] == "failed"


def test_one_short_peak_does_not_stop_a_run(manager, monkeypatch):
    readings = iter([True, False, True, False])

    def nearly_full():
        try:
            return next(readings)
        except StopIteration:
            manager.run_cancel_events.pop("ok", None)
            return False

    monkeypatch.setattr(server.memory, "is_nearly_full", nearly_full)
    monkeypatch.setattr(server.memory, "limit_bytes", lambda: 512 * MB)
    monkeypatch.setattr(server, "MEMORY_CHECK_SECONDS", 0)

    async def scenario():
        event = manager.run_cancel_events["ok"] = asyncio.Event()
        await asyncio.wait_for(server._guard_memory("ok"), 5)
        assert not event.is_set()

    asyncio.run(scenario())


def test_a_run_the_server_no_longer_knows_is_reported_as_lost(manager, monkeypatch):
    for name in ("API_TOKEN", "RENDER", "IS_SERVER", "CORS_ORIGINS"):
        monkeypatch.delenv(name, raising=False)
    caller = TestClient(server.app, client=("127.0.0.1", 50000))
    with caller.websocket_connect("/ws/agent/gone", headers={"host": "127.0.0.1:8000"}) as socket:
        event = socket.receive_json()
    assert event["type"] == "run_cleared"
    assert event["data"]["lost"] is True


# ── Using less ────────────────────────────────────────────────────────────────

class _Page:
    url = "about:blank"

    def is_closed(self):
        return False

    async def bring_to_front(self):
        pass

    async def close(self):
        pass


class _Context:
    def __init__(self):
        self.listener = None
        self.popups = 0

    async def add_init_script(self, script):
        pass

    def on(self, event, listener):
        self.listener = listener

    async def new_page(self):
        if self.listener:
            self.popups += 1
        return _Page()

    async def close(self):
        pass


class _Browser:
    def __init__(self):
        self.open = True

    def is_connected(self):
        return self.open

    async def new_context(self, **kwargs):
        return _Context()

    async def close(self):
        self.open = False


def _executor(monkeypatch, on_server):
    monkeypatch.setattr(browser_executor, "IS_SERVER", on_server, raising=False)
    executor = BrowserExecutor(AgentConfig(), reuse_session=True)
    executor._browser = _Browser()
    executor._is_started = True
    return executor


@pytest.mark.parametrize("on_server", [True, False])
def test_only_a_server_closes_the_browser_after_a_run(monkeypatch, on_server):
    executor = _executor(monkeypatch, on_server)
    browser = executor._browser
    asyncio.run(executor.stop())
    assert browser.open is not on_server


def test_a_browser_that_another_run_is_using_stays_open(monkeypatch):
    executor = _executor(monkeypatch, True)
    browser = executor._browser
    monkeypatch.setattr(BrowserExecutor, "_in_use", {id(executor), 12345})
    asyncio.run(executor.stop())
    assert browser.open


def test_the_first_page_is_not_taken_for_a_popup(monkeypatch):
    """It was, so every run streamed the same page twice."""
    executor = BrowserExecutor(AgentConfig(), reuse_session=True)

    async def launch(*args):
        return _Browser()

    monkeypatch.setattr(executor, "_launch_browser_resiliently", launch)
    asyncio.run(executor._start_playwright())
    assert executor._context.popups == 0
    assert executor._context.listener


def test_the_server_starts_without_pandas():
    """It took 40 MB to hold rows that SQLite had already returned."""
    backend = Path(server.__file__).parent
    done = subprocess.run(
        [sys.executable, "-c", "import sys, server; print('pandas' in sys.modules)"],
        cwd=backend, capture_output=True, text=True, timeout=60,
    )
    assert done.stdout.strip().endswith("False"), done.stderr[-500:]
