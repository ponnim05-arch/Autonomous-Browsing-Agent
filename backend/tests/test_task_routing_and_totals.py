"""Web tasks stay in the browser, and the dashboard's figures agree with each other."""

import asyncio

import pytest

import server
from agent_framework.config import AgentConfig
from agent_framework.modules.logger import ExperimentLogger
from agent_framework.system_automation.task_classifier import detect_filesystem_intent


@pytest.mark.parametrize("goal", [
    "show me the latest news",
    "find the latest iPhone price",
    "Go to https://example.com and list the latest photos",
    "what are the newest reviews of the Pixel",
])
def test_a_web_question_is_not_a_file_search(goal):
    assert not detect_filesystem_intent(goal).matched


@pytest.mark.parametrize("goal", [
    "open the latest pdf",
    "find the newest video",
    "show the latest file",
    "open my latest report",
])
def test_a_request_for_a_recent_file_is_still_a_file_search(goal):
    assert detect_filesystem_intent(goal).matched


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
