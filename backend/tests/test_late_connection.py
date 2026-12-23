"""A run can end before the page that started it has connected to its live view."""

import asyncio

import pytest
from starlette.testclient import TestClient

import server


@pytest.fixture
def manager(monkeypatch):
    for name in ("API_TOKEN", "RENDER", "IS_SERVER", "CORS_ORIGINS"):
        monkeypatch.delenv(name, raising=False)
    fresh = server.ConnectionManager()
    monkeypatch.setattr(server, "ws_manager", fresh)
    return fresh


def _first_event(run_id: str) -> dict:
    caller = TestClient(server.app, client=("127.0.0.1", 50000))
    with caller.websocket_connect(f"/ws/agent/{run_id}", headers={"host": "127.0.0.1:8000"}) as socket:
        return socket.receive_json()


def _finish(manager, run_id: str) -> None:
    asyncio.run(manager.broadcast(run_id, "run_finished", {"status": "failed", "message": "No key"}))


def test_a_page_that_connects_late_is_told_how_the_run_ended(manager):
    _finish(manager, "quick")
    event = _first_event("quick")
    assert event["type"] == "run_finished"
    assert event["data"]["message"] == "No key"


def test_an_unknown_run_is_still_cleared(manager):
    assert _first_event("never-ran")["type"] == "run_cleared"


def test_a_cleared_run_does_not_come_back(manager):
    _finish(manager, "quick")
    asyncio.run(manager.broadcast("quick", "run_cleared", {"run_id": "quick"}))
    assert _first_event("quick")["type"] == "run_cleared"


def test_only_recent_endings_are_kept(manager):
    for n in range(50):
        _finish(manager, f"run{n}")
    assert _first_event("run49")["type"] == "run_finished"
    assert _first_event("run0")["type"] == "run_cleared"
