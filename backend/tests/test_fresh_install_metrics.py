"""A new install has no runs yet. That is an empty result, not an error."""

from dataclasses import replace

import pytest

import server


@pytest.fixture
def no_database(tmp_path, monkeypatch):
    config = replace(server.default_config, db_path=str(tmp_path / "data" / "none.db"), storage_backend="sqlite")
    monkeypatch.setattr(server, "default_config", config)


@pytest.mark.asyncio
async def test_metrics_report_zero_runs(no_database):
    metrics = await server.get_metrics()
    assert metrics["overview"]["total_runs"] == 0
    assert metrics["strategy_comparison"] == []


@pytest.mark.asyncio
async def test_run_history_reads_as_empty(no_database):
    history = await server.Evaluator(server.default_config).get_run_history()
    assert history.empty
