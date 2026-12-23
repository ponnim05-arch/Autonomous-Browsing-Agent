"""Results used to compare strategies must be honest.

Only the model provider and the browser are faked (see test_run_metrics).
"""

import pytest

import server
from agent_framework.config import AgentConfig
from agent_framework.models import SubTask, VerificationResult
from agent_framework.modules.strategy_selector import StrategySelector

from tests.test_run_metrics import FakeBrowser, _run, model  # noqa: F401  (fixture)

# The fake browser always ends on x.test, so this goal is never reached.
UNREACHED_GOAL = "open the mouse product page on amazon"


@pytest.mark.asyncio
@pytest.mark.parametrize("strategy", ["dynamic", "static", "plan_then_execute"])
async def test_run_that_fails_the_goal_check_is_not_a_success(tmp_path, model, strategy):
    FakeBrowser.failures = 0
    row = await _run(tmp_path, strategy, goal=UNREACHED_GOAL)
    assert row["status"] == "failed"


@pytest.mark.asyncio
async def test_step_recovered_by_a_retry_does_not_fail_the_goal_check(tmp_path, model):
    FakeBrowser.failures = 1
    row = await _run(tmp_path, "dynamic")
    assert row["total_retries"] == 1
    assert row["status"] == "success"


@pytest.mark.parametrize("retry_count", [1, 2, 3])
@pytest.mark.parametrize("auto_escalate", [True, False])
def test_static_baseline_never_switches_strategy(retry_count, auto_escalate):
    config = AgentConfig(experiment_strategy="static", auto_escalate_on_retry=auto_escalate)
    failed = VerificationResult(status="failure", reason="not found", confidence_score=0.9)
    context = StrategySelector(config).select(
        SubTask(step=1, type="search", goal="g"),
        retry_count=retry_count,
        last_verification=failed,
    )
    assert context.strategy_id == "static"


@pytest.mark.asyncio
async def test_static_run_uses_the_static_strategy_on_retries(tmp_path, model, monkeypatch):
    used = []

    async def broadcast(run_id, event, payload):
        if event == "step_start":
            used.append(payload["strategy"])

    monkeypatch.setattr(server.ws_manager, "broadcast", broadcast)
    FakeBrowser.title = "404 not found"  # the verifier rejects every step
    await _run(tmp_path, "static")
    assert len(used) >= 3  # first attempt plus two retries
    assert set(used) == {"static"}
