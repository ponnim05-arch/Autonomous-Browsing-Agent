"""The dashboard's figures agree with each other."""

import asyncio

import pytest

import server
from agent_framework.config import AgentConfig
from agent_framework.modules.logger import ExperimentLogger


@pytest.mark.asyncio
async def test_top_figures_cover_the_same_runs_as_the_comparison(tmp_path, monkeypatch):
    config = AgentConfig(storage_backend="sqlite", db_path=str(tmp_path / "m.db"),
                         log_dir=str(tmp_path), export_csv_on_complete=False)
    monkeypatch.setattr(server, "default_config", config)
    log = ExperimentLogger(config)

    async def run(strategy, status, tokens, seconds, retries):
        run_id = await log.start_run("g", strategy)
        if status:
            await log.end_run(run_id=run_id, status=status, total_actions=1,
                              total_retries=retries, total_tokens=tokens,
                              completion_time_sec=seconds)

    await run("dynamic", "success", 100, 10.0, 0)
    await run("dynamic", "partial", 200, 20.0, 1)
    await run("static", "success", 600, 60.0, 2)
    await run("static", "cancelled", 9999, 999.0, 9)
    await run("static", None, 0, 0.0, 0)  # still running

    overview = (await server.get_metrics())["overview"]

    assert overview == {"total_runs": 3, "overall_success_rate": 66.7,
                        "avg_completion_time_sec": 30.0, "avg_tokens": 300,
                        "avg_retries": 1.0}
