"""The whole sentence must be understood before anything is done.

Keyword rules used to pick one action out of a task and drop the rest: "open
spotify and play my favourite songs" only opened Spotify.
"""

import pytest

from agent_framework.llm_client import LLMError
from agent_framework.system_automation.understanding import Task, understand, unfinished


class Model:
    """Answers with the given texts, in order."""

    def __init__(self, *answers):
        self.answers, self.prompts = list(answers), []

    async def complete_fast(self, prompt, temperature=0.1):
        self.prompts.append(prompt)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer, 10


@pytest.mark.asyncio
async def test_every_part_of_the_task_is_kept():
    model = Model("PLACE: computer\n1. open Spotify\n2. play my favourite songs")
    task = await understand("open spotify and play my favourite songs", model)
    assert task == Task("computer", ["open Spotify", "play my favourite songs"])
    assert "open spotify and play my favourite songs" in model.prompts[0]


@pytest.mark.asyncio
async def test_a_web_task_goes_to_the_browser():
    task = await understand("search google for laptops", Model("PLACE: browser\n1. search google for laptops"))
    assert task.place == "browser"


@pytest.mark.asyncio
@pytest.mark.parametrize("answer", ["**PLACE:** Computer\n\n1) open Word\n2) write a letter", "PLACE: computer\n- open Word\n- write a letter"])
async def test_small_differences_in_the_answer_do_not_matter(answer):
    assert await understand("open word and write a letter", Model(answer)) == Task("computer", ["open Word", "write a letter"])


@pytest.mark.asyncio
async def test_an_unusable_answer_is_asked_for_again():
    model = Model("Sure, I can help!", "PLACE: computer\n1. lock the laptop")
    assert (await understand("lock my laptop", model)).parts == ["lock the laptop"]


@pytest.mark.asyncio
async def test_two_unusable_answers_leave_the_task_whole():
    assert await understand("do it", Model("Sure!", "Sure!")) == Task("browser", ["do it"])


@pytest.mark.asyncio
@pytest.mark.parametrize("goal", ["open notepad", "Please open the Notepad app.", "launch notepad"])
async def test_opening_one_app_needs_no_model(goal):
    assert (await understand(goal, Model(), is_app=lambda name: name == "notepad")).parts == ["open notepad"]


@pytest.mark.asyncio
@pytest.mark.parametrize("goal", ["open notepad and type hi", "open notepad file", "open spotify and play my favourite songs"])
async def test_a_rule_never_takes_a_task_it_does_not_fully_explain(goal):
    model = Model("PLACE: computer\n1. first\n2. second")
    task = await understand(goal, model, is_app=lambda name: name in ("notepad", "spotify"))
    assert task.parts == ["first", "second"]


@pytest.mark.asyncio
async def test_a_refused_key_is_reported_not_guessed_around():
    with pytest.raises(LLMError):
        await understand("open spotify and play music", Model(LLMError("NVIDIA refused the API key")))


@pytest.mark.asyncio
async def test_the_final_check_names_what_is_missing():
    model = Model("MISSING: play my favourite songs - nothing was played")
    missing = await unfinished(Task("computer", ["open Spotify", "play my favourite songs"]), "1. open_app Spotify -> opened", model)
    assert missing == "play my favourite songs - nothing was played"
    assert "opened" in model.prompts[0]


@pytest.mark.asyncio
async def test_the_verdict_counts_not_the_thinking_before_it():
    """One word was not enough: without writing it out, the model let 45 x 12 = 1740 pass."""
    model = Model("1. opened: DONE\n2. 45 x 12 is 540, the log shows 1740\nVERDICT: MISSING: part 2 - 1740 is wrong")
    assert await unfinished(Task("computer", ["open", "multiply"]), "", model) == "part 2 - 1740 is wrong"


@pytest.mark.asyncio
@pytest.mark.parametrize("answer", ["DONE", "**DONE**", "Done.", "1. locked, the log shows it. Nothing is MISSING: yes\n**VERDICT:** DONE"])
async def test_the_final_check_accepts_a_finished_task(answer):
    assert await unfinished(Task("computer", ["lock the laptop"]), "locked", Model(answer)) is None


@pytest.mark.asyncio
async def test_a_check_that_says_nothing_clear_does_not_pass_the_task():
    assert await unfinished(Task("computer", ["lock the laptop"]), "", Model("Hmm.", "Hmm."))
