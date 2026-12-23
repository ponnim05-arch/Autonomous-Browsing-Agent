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
    assert history == []


@pytest.mark.asyncio
async def test_averages_cover_finished_runs_and_skip_missing_values(no_database):
    import aiosqlite

    await server.get_metrics()  # creates the tables
    async with aiosqlite.connect(server.default_config.db_path) as db:
        for run_id, status, seconds in (("a", "success", 10.0), ("b", "failed", None), ("c", "running", 99.0)):
            await db.execute(
                "INSERT INTO experiment_runs (run_id, task_goal, strategy, status, started_at, completion_time_sec) VALUES (?, 'g', 'dynamic', ?, '2026-01-01', ?)",
                (run_id, status, seconds),
            )
        await db.commit()

    metrics = await server.get_metrics()
    assert metrics["overview"]["total_runs"] == 2
    assert metrics["overview"]["overall_success_rate"] == 50.0
    assert metrics["overview"]["avg_completion_time_sec"] == 10.0
    assert len(metrics["recent_runs"]) == 3
