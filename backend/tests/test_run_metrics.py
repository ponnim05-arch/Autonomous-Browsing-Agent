"""The saved run record must hold the tokens spent, the retries made and an honest outcome.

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
        self.prompts = []
        self.found = True

    async def reply(self, client, prompt, *args, **kwargs):
        self.calls += 1
        self.prompts.append(prompt)
        await asyncio.sleep(0)
        low = prompt.lower()
        if "page text:" in low:
            # plain text: the live model often broke JSON when asked for a sentence
            return ("The mouse costs 9.99" if self.found else "NOT FOUND: No price is shown"), self.cost
        if "repair specialist" in low:
            data = {"amendment_type": "selector_repair", "corrective_instruction": "retry",
                    "new_strategy": "dynamic", "retry_count": 1}
        elif "sub-tasks:" in low:
            data = [{"step": n + 1, "type": "search", "goal": "g"} for n in range(self.subtasks)]
        elif '"selector"' in prompt and "ELEMENTS" in prompt:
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

    async def page_text(self):
        return "Mouse 9.99"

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
        return {"url": "http://x.test/", "title": "Mouse", "accessibility_tree": {},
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
    return fake


async def _run(tmp_path, strategy, plan=None, cancel=None, goal=GOAL, name="a"):
    config = AgentConfig(
        experiment_strategy=strategy, llm_provider="nvidia", storage_backend="sqlite", export_csv_on_complete=False,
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


@pytest.fixture
def events(monkeypatch):
    """Messages the server sends to the app while a run is going."""
    seen = {}

    async def broadcast(run_id, kind, data):
        seen[kind] = data

    monkeypatch.setattr(server.ws_manager, "broadcast", broadcast)
    return seen


@pytest.mark.asyncio
async def test_static_baseline_retries_with_the_same_prompt_and_no_repair(tmp_path, model):
    row = await _run(tmp_path, "static")
    actions = [p for p in model.prompts if "Choose ONE action" in p]
    assert len(actions) == 2  # attempt and its retry
    assert actions[0] == actions[1]
    assert not any("repair specialist" in p.lower() for p in model.prompts)
    assert row["total_retries"] == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("strategy", ["dynamic", "static"])
async def test_a_retry_that_succeeds_is_not_counted_against_the_run(tmp_path, model, events, strategy):
    row = await _run(tmp_path, strategy)
    assert row["status"] == "success"
    assert events["run_finished"]["steps_failed"] == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("strategy", ["dynamic", "plan_then_execute"])
async def test_failed_goal_check_is_not_recorded_as_success(tmp_path, model, events, strategy):
    FakeBrowser.failures = 0
    # every action works, but the browser never reaches the site the goal names
    row = await _run(tmp_path, strategy, plan=_plan(), goal="open a mouse on amazon")
    assert row["status"] == "partial"
    assert events["run_finished"]["status"] == "partial"


@pytest.mark.asyncio
async def test_agentic_run_with_an_unfinished_step_is_partial(tmp_path, model, events):
    model.subtasks = 2
    FakeBrowser.failures = 4  # first step fails every attempt, second works
    row = await _run(tmp_path, "dynamic")
    assert row["status"] == "partial"
    assert events["run_finished"]["steps_failed"] == 1


@pytest.mark.asyncio
async def test_planned_run_with_an_unfinished_step_is_partial(tmp_path, model):
    FakeBrowser.failures = 3  # first of three steps fails every attempt
    plan = {"steps": [{"action": "click", "target": "e2"}] * 3}
    row = await _run(tmp_path, "plan_then_execute", plan=plan)
    assert row["status"] == "partial"


@pytest.mark.asyncio
@pytest.mark.parametrize("strategy", ["dynamic", "plan_then_execute"])
async def test_run_where_nothing_works_is_failed(tmp_path, model, strategy):
    FakeBrowser.failures = 99
    row = await _run(tmp_path, strategy, plan=_plan())
    assert row["status"] == "failed"


QUESTION = "open the mouse page and tell me the price"


@pytest.mark.asyncio
@pytest.mark.parametrize("strategy", ["dynamic", "plan_then_execute"])
async def test_a_question_is_answered_in_the_final_message(tmp_path, model, events, strategy):
    FakeBrowser.failures = 0
    row = await _run(tmp_path, strategy, plan=_plan(), goal=QUESTION)
    assert events["run_finished"]["answer"] == "The mouse costs 9.99"
    assert "The mouse costs 9.99" in events["run_finished"]["message"]
    assert row["status"] == "success"
    assert row["total_tokens"] == model.calls * model.cost  # the answer call is counted


@pytest.mark.asyncio
@pytest.mark.parametrize("strategy", ["dynamic", "plan_then_execute"])
async def test_a_question_the_page_cannot_answer_is_not_a_success(tmp_path, model, events, strategy):
    FakeBrowser.failures = 0
    model.found = False
    row = await _run(tmp_path, strategy, plan=_plan(), goal=QUESTION)
    assert row["status"] == "partial"
    assert events["run_finished"]["answer"] == "No price is shown"
    assert "No price is shown" in events["run_finished"]["message"]


@pytest.mark.asyncio
async def test_an_instruction_is_not_sent_for_an_answer(tmp_path, model, events):
    FakeBrowser.failures = 0
    await _run(tmp_path, "dynamic")
    assert not any("page text:" in p.lower() for p in model.prompts)
    assert events["run_finished"].get("answer") is None


@pytest.mark.asyncio
async def test_no_browser_step_is_spent_on_verifying(tmp_path, model, events):
    # "wait" is all a browser can do for it, and it failed and repaired in a loop
    FakeBrowser.failures = 0
    row = await _run(tmp_path, "dynamic")
    assert [s["action"] for s in events["plan_ready"]["steps"]] == ["search"]
    assert row["total_actions"] == 1
