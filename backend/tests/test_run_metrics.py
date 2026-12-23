"""The saved run record must hold the tokens spent and the retries made.

Only the two outside boundaries are faked: the model provider and the browser.
"""

import asyncio
import json
import sqlite3

import pytest

import server
from agent_framework.config import AgentConfig
from agent_framework.llm_client import LLMClient
from agent_framework.modules.logger import ExperimentLogger

GOAL = "open the mouse product page"


class FakeModel:
    """Stands in for the provider; every call costs `cost` tokens."""

    def __init__(self, cost=10):
        self.cost = cost
        self.calls = 0
        self.subtasks = 1

    async def reply(self, client, prompt, *args, **kwargs):
        self.calls += 1
        await asyncio.sleep(0)
        low = prompt.lower()
        if "repair specialist" in low:
            data = {"amendment_type": "selector_repair", "corrective_instruction": "retry",
                    "new_strategy": "dynamic", "retry_count": 1}
        elif "sub-tasks:" in low:
            data = [{"step": n + 1, "type": "search", "goal": "g"} for n in range(self.subtasks)]
        elif '"selector"' in prompt and "elements" in low:
            data = {"action": "click", "selector": "e2"}
        elif "browser automation planner" in low or '"steps"' in prompt:
            data = {"task_type": "search", "domain": "x.com",
                    "steps": [{"action": "click", "target": "e2"}]}
        else:
            data = {"task_type": "search", "domain": "x", "success_criteria": "ok",
                    "status": "success", "reason": "ok", "confidence_score": 0.9}
        return json.dumps(data), self.cost


class FakeBrowser:
    """Fails the first `failures` real actions, then succeeds."""

    failures = 1
    on_action = None
    title = "Mouse"

    def __init__(self, *args, **kwargs):
        self.left = type(self).failures

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def execute(self, action, **kwargs):
        ok = True
        if action.action != "wait":
            if self.left:
                self.left -= 1
                ok = False
            if type(self).on_action:
                type(self).on_action()
        return {"url": "http://x.test/", "title": type(self).title, "accessibility_tree": {},
                "action_success": ok, "action_error": None if ok else "not found"}


@pytest.fixture
def model(monkeypatch):
    fake = FakeModel()
    for name in ("_call_nvidia", "_call_nvidia_model"):
        async def call(client, prompt, *args, **kwargs):
            return await fake.reply(client, prompt)
        monkeypatch.setattr(LLMClient, name, call)
    monkeypatch.setattr(server, "BrowserExecutor", FakeBrowser)
    FakeBrowser.failures = 1
    FakeBrowser.on_action = None
    FakeBrowser.title = "Mouse"
    return fake


async def _run(tmp_path, strategy, plan=None, cancel=None, goal=GOAL, name="a"):
    config = AgentConfig(
        llm_provider="nvidia", storage_backend="sqlite", export_csv_on_complete=False,
        experiment_strategy=strategy,  # as POST /api/run does
        db_path=str(tmp_path / f"{name}.db"), log_dir=str(tmp_path / f"{name}-logs"),
    )
    run_id = await ExperimentLogger(config).start_run(goal, strategy)
    await server.execute_agent_run(run_id, goal, strategy, config, plan, cancel or asyncio.Event())
    with sqlite3.connect(config.db_path) as db:
        db.row_factory = sqlite3.Row
        return dict(db.execute("SELECT * FROM experiment_runs WHERE run_id=?", (run_id,)).fetchone())


def _plan(**extra):
    return {"steps": [{"action": "click", "target": "e2"}], **extra}


@pytest.mark.asyncio
async def test_agentic_run_records_every_model_call_and_the_retry(tmp_path, model):
    row = await _run(tmp_path, "dynamic")
    assert model.calls >= 5  # parse, decompose, action, repair, action
    assert row["total_tokens"] == model.calls * model.cost
    assert row["total_retries"] == 1


@pytest.mark.asyncio
async def test_first_time_success_records_no_retries(tmp_path, model):
    FakeBrowser.failures = 0
    row = await _run(tmp_path, "dynamic")
    assert row["total_retries"] == 0


@pytest.mark.asyncio
async def test_planned_run_counts_the_previewed_plan_and_action_retries(tmp_path, model):
    FakeBrowser.failures = 2
    row = await _run(tmp_path, "plan_then_execute", plan=_plan(tokens=500))
    assert row["total_tokens"] == 500 + model.calls * model.cost
    assert row["total_retries"] == 2


@pytest.mark.asyncio
async def test_planned_run_counts_planning_done_during_the_run(tmp_path, model):
    row = await _run(tmp_path, "plan_then_execute")
    assert model.calls >= 1
    assert row["total_tokens"] == model.calls * model.cost


@pytest.mark.asyncio
@pytest.mark.parametrize("strategy", ["dynamic", "plan_then_execute"])
async def test_cancelled_run_keeps_its_status_and_tokens(tmp_path, model, strategy):
    cancel = asyncio.Event()
    FakeBrowser.failures = 0
    FakeBrowser.on_action = cancel.set
    plan = {"steps": [{"action": "click", "target": "e2"}] * 2, "tokens": 7}
    model.subtasks = 2
    row = await _run(tmp_path, strategy, plan=plan, cancel=cancel)
    assert row["status"] == "cancelled"
    assert row["total_tokens"] > 0


@pytest.mark.asyncio
async def test_concurrent_runs_do_not_share_counts(tmp_path, model):
    FakeBrowser.failures = 0
    alone = await _run(tmp_path, "dynamic", name="alone")
    first, second = await asyncio.gather(
        asyncio.create_task(_run(tmp_path, "dynamic", name="b")),
        asyncio.create_task(_run(tmp_path, "dynamic", name="c")),
    )
    assert alone["total_tokens"] > 0
    assert first["total_tokens"] == second["total_tokens"] == alone["total_tokens"]
