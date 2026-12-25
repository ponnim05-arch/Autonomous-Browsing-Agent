"""A computer task from the API to the history. Only the model and Windows are faked."""

import asyncio
import json
import sqlite3

import pytest
from starlette.testclient import TestClient

import server
from agent_framework.config import AgentConfig
from agent_framework.llm_client import LLMClient, LLMError
from agent_framework.modules.logger import ExperimentLogger
from agent_framework.system_automation.computer import NeedsApproval

GOAL = "open spotify and play my favourite songs"
UNDERSTOOD = "PLACE: computer\n1. open Spotify\n2. play my favourite songs"
OPEN = "PART: 1\nTOOL: open_app\nname: Spotify"
PLAY = "PART: 2\nTOOL: click\nnumber: 4"
FINISH = "PART: 2\nTOOL: finish\nmessage: Your songs are playing."


class FakeComputer:
    folders = {"Documents": "C:/Documents"}
    question = None
    ran = []

    def __init__(self, goal):
        self.desktop = self

    def run(self, tool, args, *, approved=False):
        if self.question and not approved:
            raise NeedsApproval(self.question)
        FakeComputer.ran.append(tool)
        return f"{tool} ok"

    def screenshot(self):
        return b"\xff\xd8picture"

    def show_own_window(self):
        pass


@pytest.fixture
def answers(monkeypatch):
    """What the model says, in order."""
    script = []

    async def call(client, prompt, *args, **kwargs):
        await asyncio.sleep(0)
        answer = script.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer, 10

    for name in ("_call_nvidia", "_call_nvidia_model"):
        monkeypatch.setattr(LLMClient, name, call)
    monkeypatch.setattr(server, "Computer", FakeComputer)
    monkeypatch.setattr(server, "can_use_computer", lambda: True)
    monkeypatch.setattr(server, "ws_manager", server.ConnectionManager())
    FakeComputer.question, FakeComputer.ran = None, []
    return script


@pytest.fixture
def events(answers, monkeypatch):
    seen = []
    original = server.ConnectionManager.broadcast

    async def broadcast(manager, run_id, kind, data):
        seen.append((kind, data))
        await original(manager, run_id, kind, data)

    monkeypatch.setattr(server.ConnectionManager, "broadcast", broadcast)
    return seen


async def _run(tmp_path, goal=GOAL, plan=None, cancel=None):
    config = AgentConfig(storage_backend="sqlite", db_path=str(tmp_path / "a.db"), log_dir=str(tmp_path / "logs"))
    run_id = await ExperimentLogger(config).start_run(goal, "plan_then_execute")
    cancel = server.ws_manager.run_cancel_events[run_id] = cancel or asyncio.Event()
    await server.execute_agent_run(run_id, goal, "plan_then_execute", config, plan, cancel)
    with sqlite3.connect(config.db_path) as db:
        db.row_factory = sqlite3.Row
        run = dict(db.execute("SELECT * FROM experiment_runs WHERE run_id=?", (run_id,)).fetchone())
        steps = [dict(r) for r in db.execute("SELECT * FROM action_steps WHERE run_id=? ORDER BY step_index", (run_id,))]
    return run, steps


def _last(events, kind):
    return [data for name, data in events if name == kind][-1]


@pytest.mark.asyncio
async def test_the_whole_task_is_done_and_recorded(tmp_path, answers, events):
    answers += [UNDERSTOOD, OPEN, PLAY, FINISH, "DONE"]
    run, steps = await _run(tmp_path)
    assert run["status"] == "success"
    assert run["total_tokens"] == 50 and run["total_actions"] == 2 and run["completion_time_sec"] > 0
    assert [json.loads(s["action_taken"])["value"] for s in steps] == ["Open Spotify", "Click number 4"]
    assert {s["verification_status"] for s in steps} == {"success"}
    assert [s["description"] for s in _last(events, "plan_ready")["steps"]] == ["open Spotify", "play my favourite songs"]
    assert _last(events, "run_finished")["message"] == "Your songs are playing."
    assert _last(events, "viewport_frame")["frame"].startswith("data:image/jpeg;base64,")


@pytest.mark.asyncio
async def test_only_opening_the_app_is_not_reported_as_done(tmp_path, answers, events):
    lazy = [FINISH, "MISSING: part 2 - nothing was played"]
    answers += [UNDERSTOOD, OPEN, *lazy * 3]
    run, _ = await _run(tmp_path)
    assert run["status"] == "partial"
    done = _last(events, "run_finished")
    assert "nothing was played" in done["message"]
    assert [s["done"] for s in done["steps"]] == [True, False]


@pytest.mark.asyncio
async def test_a_run_leaves_nothing_behind(tmp_path, answers):
    """Computer runs used to stay "active" for ever, with their memory guard."""
    answers += [UNDERSTOOD, OPEN, FINISH, "DONE"]
    await _run(tmp_path)
    assert server.ws_manager.run_cancel_events == {}
    assert server.ws_manager.questions == {}


@pytest.mark.asyncio
@pytest.mark.parametrize("allowed, status", [(True, "success"), (False, "failed")])
async def test_the_user_decides(tmp_path, answers, events, allowed, status):
    FakeComputer.question = "Delete notes.txt?"
    answers += ["PLACE: computer\n1. delete notes.txt", "TOOL: delete\npath: notes.txt",
                *([FINISH, "DONE"] if allowed else ["TOOL: give_up\nmessage: no"])]

    async def user():
        while not server.ws_manager.questions:
            await asyncio.sleep(0.01)
        run_id, (question_id, question, _) = next(iter(server.ws_manager.questions.items()))
        assert question == "Delete notes.txt?"
        server.answer_question(run_id, "another id", True)  # an old answer changes nothing
        await asyncio.sleep(0.02)
        assert FakeComputer.ran == []
        server.answer_question(run_id, question_id, allowed)

    (run, _), _ = await asyncio.gather(_run(tmp_path, "delete notes.txt"), user())
    assert run["status"] == status
    assert FakeComputer.ran == (["delete"] if allowed else [])
    assert _last(events, "confirm_request")["question"] == "Delete notes.txt?"
    assert any(kind == "confirm_closed" for kind, _ in events)


@pytest.mark.asyncio
async def test_no_answer_means_no(tmp_path, answers, monkeypatch):
    monkeypatch.setattr(server, "ANSWER_SECONDS", 0.05)
    FakeComputer.question = "Delete notes.txt?"
    answers += ["PLACE: computer\n1. delete notes.txt", "TOOL: delete\npath: notes.txt", "TOOL: give_up\nmessage: no"]
    run, _ = await _run(tmp_path)
    assert run["status"] == "failed" and FakeComputer.ran == []


@pytest.mark.asyncio
async def test_stopping_while_a_question_is_open(tmp_path, answers):
    FakeComputer.question = "Delete notes.txt?"
    answers += ["PLACE: computer\n1. delete notes.txt", "TOOL: delete\npath: notes.txt", "TOOL: give_up\nmessage: no"]
    cancel = asyncio.Event()
    asyncio.get_running_loop().call_later(0.1, cancel.set)
    run, _ = await asyncio.wait_for(_run(tmp_path, cancel=cancel), 5)
    assert run["status"] == "cancelled" and FakeComputer.ran == []


def test_a_page_that_connects_late_still_gets_the_question(answers, monkeypatch):
    for name in ("API_TOKEN", "RENDER", "IS_SERVER", "CORS_ORIGINS"):
        monkeypatch.delenv(name, raising=False)

    class Answer:
        given = None

        def done(self):
            return self.given is not None

        def set_result(self, value):
            self.given = value

    answer = Answer()
    server.ws_manager.run_cancel_events["r"] = asyncio.Event()
    server.ws_manager.questions["r"] = ("q1", "Delete notes.txt?", answer)
    caller = TestClient(server.app, client=("127.0.0.1", 50000))
    with caller.websocket_connect("/ws/agent/r", headers={"host": "127.0.0.1:8000"}) as socket:
        event = socket.receive_json()
        assert (event["type"], event["data"]) == ("confirm_request", {"id": "q1", "question": "Delete notes.txt?"})
        socket.send_json({"action": "confirm", "id": "q1", "allowed": "yes"})  # only a real true is a yes
        socket.send_json({"action": "stop"})
    assert answer.given is False


@pytest.mark.asyncio
async def test_a_server_somewhere_else_says_so_instead_of_pretending(tmp_path, answers, events, monkeypatch):
    monkeypatch.setattr(server, "can_use_computer", lambda: False)
    answers += ["PLACE: computer\n1. shut down the computer"]
    run, _ = await _run(tmp_path, "shut down my computer")
    assert run["status"] == "failed"
    assert "Windows app" in _last(events, "run_finished")["message"]


@pytest.mark.asyncio
async def test_a_refused_key_is_explained(tmp_path, answers, events):
    answers += [LLMError("NVIDIA refused the API key (error 403).")] * 2
    run, _ = await _run(tmp_path)
    assert run["status"] == "failed"
    assert "NVIDIA refused the API key" in _last(events, "run_finished")["message"]


@pytest.mark.asyncio
async def test_a_previewed_plan_is_used_as_it_was_shown(tmp_path, answers):
    answers += [OPEN, PLAY, FINISH, "DONE"]  # not understood a second time
    plan = {"place": "computer", "tokens": 7, "steps": [{"description": "open Spotify"}, {"description": "play"}]}
    run, _ = await _run(tmp_path, plan=plan)
    assert run["status"] == "success" and run["total_tokens"] == 47


@pytest.mark.asyncio
async def test_the_preview_of_a_computer_task_lists_its_parts(answers):
    answers += [UNDERSTOOD]
    plan = await server.generate_plan(server.PlanRequest(goal=GOAL))
    assert plan["place"] == "computer"
    assert [s["description"] for s in plan["steps"]] == ["open Spotify", "play my favourite songs"]
