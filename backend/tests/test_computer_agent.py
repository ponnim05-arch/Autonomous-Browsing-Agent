"""An agent works until every part of the task is proven done, and says so honestly when it is not."""

import asyncio

import pytest

from agent_framework.system_automation.computer import NeedsApproval, ToolError
from agent_framework.system_automation.computer_agent import describe, parse_action, work
from agent_framework.system_automation.understanding import Task


class Model:
    def __init__(self, *answers):
        self.answers, self.prompts = list(answers), []

    async def complete(self, prompt, temperature=None):
        self.prompts.append(prompt)
        return self.answers.pop(0), 10

    complete_fast = complete


class PC:
    """Runs scripted results. A string starting with "?" is a question for the user."""

    folders = {"Documents": "/home/me/Documents"}

    def __init__(self, **results):
        self.results, self.ran = results, []

    def run(self, tool, args, *, approved=False):
        result = self.results.get(tool, f"{tool} ok")
        if isinstance(result, Exception):
            raise result
        if result.startswith("?") and not approved:
            raise NeedsApproval(result[1:])
        self.ran.append((tool, args))
        return result.lstrip("?")


TASK = Task("computer", ["open Spotify", "play my favourite songs"], "open spotify and play my favourite songs")


async def _work(model, pc=None, task=TASK, allow=True, stop=lambda: False):
    asked, seen = [], []

    async def ask(question):
        asked.append(question)
        return allow

    async def report(entry):
        seen.append(entry)

    result = await work(task, pc or PC(), model, ask=ask, report=report, stopped=stop)
    result.asked, result.seen = asked, seen
    return result


@pytest.mark.asyncio
async def test_goes_on_until_every_part_is_done():
    pc = PC()
    model = Model("PART: 1\nTOOL: open_app\nname: Spotify", "PART: 2\nTOOL: click\nnumber: 4",
                  "TOOL: finish\nmessage: Your liked songs are playing.", "DONE")
    result = await _work(model, pc)
    assert (result.status, result.message) == ("success", "Your liked songs are playing.")
    assert pc.ran == [("open_app", {"name": "Spotify"}), ("click", {"number": "4"})]
    assert [entry.part for entry in result.steps] == [1, 2]


@pytest.mark.asyncio
async def test_opening_the_app_alone_is_not_accepted_as_done():
    """This is what went wrong: "Launched spotify" counted as success."""
    model = Model("PART: 1\nTOOL: open_app\nname: Spotify", "TOOL: finish\nmessage: Launched spotify",
                  "MISSING: play my favourite songs - nothing was played",
                  "PART: 2\nTOOL: click\nnumber: 4", "TOOL: finish\nmessage: Playing.", "DONE")
    result = await _work(model)
    assert result.status == "success"
    assert "nothing was played" in model.prompts[3]


@pytest.mark.asyncio
async def test_an_app_the_user_wants_open_must_really_be_opened():
    """The file was saved, Notepad never appeared, and the model's check let it pass every second time."""
    task = Task("computer", ["open Notepad", "type hi sunny in a new file", "save it in Documents"])
    model = Model("PART: 1\nTOOL: write_file\npath: hi.txt\ntext: hi sunny", "TOOL: finish\nmessage: Saved.",
                  "PART: 1\nTOOL: open\npath: hi.txt", "TOOL: finish\nmessage: Saved and open.", "VERDICT: DONE")
    result = await _work(model, task=task)
    assert result.status == "success" and [s.tool for s in result.steps] == ["write_file", "open"]
    assert 'part 1 "open Notepad" - nothing was opened' in model.prompts[2]


@pytest.mark.asyncio
async def test_an_unfinished_task_never_ends_as_success():
    finish = ["TOOL: finish\nmessage: All done!", "MISSING: play my favourite songs - nothing was played"]
    result = await _work(Model("PART: 1\nTOOL: open_app\nname: Spotify", *finish * 3))
    assert result.status == "partial"
    assert "play my favourite songs" in result.message
    assert "All done" not in result.message


@pytest.mark.asyncio
async def test_the_user_is_asked_and_a_yes_lets_it_happen():
    pc = PC(delete="?Move notes.txt to the Recycle Bin?")
    model = Model("PART: 1\nTOOL: delete\npath: notes.txt", "TOOL: finish\nmessage: Deleted.", "DONE")
    result = await _work(model, pc, Task("computer", ["delete notes.txt"]))
    assert result.asked == ["Move notes.txt to the Recycle Bin?"]
    assert pc.ran and result.status == "success"


@pytest.mark.asyncio
async def test_a_no_is_final():
    pc = PC(delete="?Delete notes.txt?")
    again = "PART: 1\nTOOL: delete\npath: notes.txt"
    result = await _work(Model(again, again, "TOOL: give_up\nmessage: You did not allow it."), pc,
                         Task("computer", ["delete notes.txt"]), allow=False)
    assert pc.ran == []
    assert len(result.asked) == 1  # not asked twice for the same thing
    assert result.status == "failed" and "allow" in result.message


@pytest.mark.asyncio
async def test_a_failed_action_is_told_to_the_model():
    model = Model("PART: 1\nTOOL: open_app\nname: Spotfy", "TOOL: give_up\nmessage: Spotify is not installed.")
    result = await _work(model, PC(open_app=ToolError("No installed app is called Spotfy")))
    assert "No installed app is called Spotfy" in model.prompts[1]
    assert (result.status, result.message) == ("failed", "Spotify is not installed.")
    assert not result.steps[0].ok


@pytest.mark.asyncio
async def test_going_in_circles_is_stopped():
    result = await _work(Model(*["PART: 1\nTOOL: open_app\nname: X"] * 10), PC(open_app=ToolError("no")))
    assert result.status == "failed"
    assert len(result.steps) <= 4


@pytest.mark.asyncio
async def test_answers_without_an_action_are_stopped_too():
    result = await _work(Model(*["I am not sure."] * 10))
    assert result.status == "failed"


@pytest.mark.asyncio
async def test_the_user_can_stop_it():
    result = await _work(Model("PART: 1\nTOOL: open_app\nname: X"), stop=lambda: True)
    assert result.status == "cancelled" and result.steps == []


@pytest.mark.asyncio
async def test_what_worked_is_never_done_twice():
    """The real model asked four times to shut down the computer."""
    pc = PC(power="?Shut down?")
    again = "PART: 1\nTOOL: power\naction: shutdown"
    result = await _work(Model(again, again, "TOOL: finish\nmessage: Shutting down.", "DONE"), pc, Task("computer", ["shut down"]))
    assert len(result.asked) == len(pc.ran) == 1
    assert result.status == "success"


@pytest.mark.asyncio
async def test_the_log_says_what_is_new_in_the_window():
    """Without this the model could not tell that its typing had worked."""
    class Calculator(PC):
        def run(self, tool, args, **_):
            shown = "540" if tool == "type_text" else "0"
            return f'{tool} ok\nWindow: "Calculator" (calc.exe)\ntext "Display is {shown}"\n[{1 if shown == "0" else 2}] button "One"'

    model = Model("TOOL: open_app\nname: Calculator", "TOOL: type_text\ntext: 45*12=", "TOOL: finish\nmessage: 540", "DONE")
    result = await _work(model, Calculator(), Task("computer", ["multiply 45 by 12"]))
    assert 'New in the window: text "Display is 540"' in result.steps[1].result
    assert "One" not in result.steps[1].result  # only its number changed
    assert "Display is 540" in model.prompts[3]  # the final check sees the proof


@pytest.mark.asyncio
async def test_the_same_button_may_be_pressed_again_when_the_window_changed():
    class Pages(PC):
        def run(self, tool, args, **_):
            self.ran.append(tool)
            return f'Clicked "Next".\nWindow: "Page {len(self.ran)}" (x.exe)'

    pc, click = Pages(), "PART: 1\nTOOL: click\nnumber: 1"
    await _work(Model(click, click, click, "TOOL: finish\nmessage: ok", "DONE"), pc)
    assert len(pc.ran) == 3


@pytest.mark.asyncio
async def test_stop_works_at_once_while_the_model_is_busy():
    """Waiting for a busy provider can take minutes, and nobody else can use the computer meanwhile."""
    class Busy(Model):
        async def complete(self, prompt, temperature=None):
            await asyncio.sleep(60)

    stop = asyncio.Event()
    asyncio.get_running_loop().call_later(0.1, stop.set)
    result = await asyncio.wait_for(_work(Busy(), stop=stop.is_set), 3)
    assert result.status == "cancelled"


def test_reads_windows_paths_and_long_texts_as_they_are():
    part, tool, args = parse_action(
        'PART: 2\nTOOL: write_file\npath: C:\\Users\\new\\"a".txt\ntext:\n<<<\nHe said "hi": ok\n\nEND: {x}\n>>>')
    assert (part, tool) == (2, "write_file")
    assert args == {"path": 'C:\\Users\\new\\"a".txt', "text": 'He said "hi": ok\n\nEND: {x}'}


@pytest.mark.parametrize("answer", [
    "```\nPART: 1\nTOOL: open_app\nname: Notepad\n```", "**PART:** 1\n**TOOL:** open_app\nname: Notepad",
    "I will open it.\nPART: 1\nTOOL: open_app\nname: Notepad", "PART: 1\nTOOL: open_app(name: Notepad)\nname: Notepad",
])
def test_small_differences_in_form_do_not_matter(answer):
    assert parse_action(answer) == (1, "open_app", {"name": "Notepad"})


@pytest.mark.parametrize("answer, args", [
    ("<<<PART: 1\nTOOL: open_app\nargument: Notepad>>>", {"name": "Notepad"}),
    ("TOOL: open\nargument: spotify:collection:tracks", {"path": "spotify:collection:tracks"}),
    ("TOOL: move\nargument: path: C:\\a b.txt\nargument: to: C:\\c.txt>>>", {"path": "C:\\a b.txt", "to": "C:\\c.txt"}),
    ("TOOL: write_file\npath: a.txt\nargument: text: one\ntwo: 2", {"path": "a.txt", "text": "one\ntwo: 2"}),
    ("TOOL: finish\nmessage: Done.>>>\n<<<PART: 1\nTOOL: finish\nmessage: Done.", {"message": "Done."}),
    ("TOOL: open\npath: https://a.test/x?y=1", {"path": "https://a.test/x?y=1"}),
    ("TOOL: system_info", {}),
    ("TOOL: type_text\ntext: hi sunny\nnumber: 3", {"text": "hi sunny", "number": "3"}),
    ("TOOL: type_text\ntext: Documents\npress_keys: enter", {"text": "Documents"}),
    ("TOOL: write_file\ntext: a\nb\npath: x.txt\nappend: yes", {"text": "a\nb", "path": "x.txt", "append": "yes"}),
])
def test_the_forms_the_real_model_used_are_understood(answer, args):
    assert parse_action(answer)[2] == args


def test_a_text_without_marks_is_taken_to_its_end():
    assert parse_action("TOOL: type_text\ntext: Dear Sir,\nI am ill.")[2] == {"text": "Dear Sir,\nI am ill."}


def test_steps_are_described_in_plain_words():
    assert describe("open_app", {"name": "Spotify"}) == "Open Spotify"
    assert describe("delete", {"path": r"C:\a\notes.txt"}) == "Delete notes.txt"
    assert describe("type_text", {"text": "x" * 200}).endswith("…”")
    assert describe("click", {"number": "5"}, 'Clicked "Play Liked Songs".') == "Click “Play Liked Songs”"
    assert describe("open", {"path": "spotify:collection:tracks"}) == "Open your liked songs in Spotify"
    assert describe("open", {"path": "ms-settings:network-wifi"}) == "Open Settings: network wifi"
