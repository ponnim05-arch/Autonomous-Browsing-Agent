"""Read the whole task before anything is done, and check it when it is done.

Keyword rules used to pick one action out of a sentence and drop the rest, so
"open spotify and play my favourite songs" only opened Spotify. The model now
splits every task into its parts, and a run counts as done only when a second
look finds proof for each part.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Callable

_UNDERSTAND = """You are the first step of an assistant that can use this Windows computer (its files, installed apps, windows, settings and power) and a web browser. Read the user's task and split it up.

First line: PLACE: computer or PLACE: browser
- computer: the task needs an installed app such as Notepad, Spotify or Calculator, a window that is open, a note or file or folder on this computer, a Windows setting, the sound, or the power.
- browser: the task can be done on websites. That includes a named website or web mail, a named browser that should show a page, and anything to find out, buy, watch or listen to when no installed app is named. "Search for documents needed for ..." is a question for the web; "find my documents" is about this computer.

Then a numbered list of everything the user asked for, in order, one thing per line, and nothing they did not ask for. Keep their names and texts exactly. When a wish is vague, say what it most likely means in that app.

Example task: open paint and draw a circle
PLACE: computer
1. open Paint
2. draw a circle

Task: {goal}
PLACE:"""

_CHECK = """You check the work of an assistant that uses a Windows computer. Be strict: trust only what the log proves, not what the assistant claims.

The user asked: {goal}
Parts:
{parts}

Log of what was done, with the result of each action:
{log}

What the assistant tells the user at the end: "{message}"
This text finishes a part that asks to be told something (an answer, a summary) when it agrees with the log. It proves nothing else.

Rules:
- The result must be the right one: the right file, name, text and number. Work out sums yourself.
- An app, file or folder the user wants open must have been opened: open_app, or open with a file, which opens it in its app.
- How the rest was reached does not matter: typing instead of clicking, or writing a file directly, is fine.
- "Opened ..." is reported by Windows and proves that this file, folder or link was opened.
- Opening an app does not prove that anything was done in it.
- A file in the Recycle Bin counts as deleted, and a planned shutdown or restart counts as done.
- If the user refused an action, the part it belongs to is not done.

First write one short line for each part: what the right result is, what the log shows, and whether they agree.
Then the last line, exactly one of these:
VERDICT: DONE
VERDICT: MISSING: the part that is not done - why"""

# "open notepad" and nothing more. A rule may only take a task it explains completely.
_ONLY_OPEN = re.compile(
    r"^\s*(?:please\s+)?(?:open|launch|start)\s+(?:up\s+)?(?:the\s+|my\s+)?(?P<app>.+?)(?:\s+app(?:lication)?)?\s*[.!]?\s*$",
    re.IGNORECASE,
)


@dataclass
class Task:
    place: str  # "computer" or "browser"
    parts: list[str]
    goal: str = ""

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Task) and (self.place, self.parts) == (other.place, other.parts)


def _parse(answer: str) -> tuple[str, list[str]] | None:
    answer = answer.replace("**", "")
    # The prompt ends with "PLACE:", so the answer may start with the word itself
    place = re.search(r"(?:^|PLACE:)\s*(computer|browser)\b", answer, re.IGNORECASE)
    parts = re.findall(r"^\s*(?:\d+[.)]|[-•])\s+(.+?)\s*$", answer, re.MULTILINE)
    return (place[1].lower(), parts) if place and parts else None


async def understand(goal: str, llm: Any, is_app: Callable[[str], bool] = lambda name: False) -> Task:
    """Where the task belongs and everything it asks for. Raises LLMError without a working model."""
    alone = _ONLY_OPEN.match(goal)
    if alone and is_app(alone["app"].lower()):
        return Task("computer", [f"open {alone['app'].lower()}"], goal)
    for _ in range(2):
        answer, _tokens = await llm.complete_fast(_UNDERSTAND.format(goal=goal))
        if parsed := _parse(answer):
            return Task(*parsed, goal)
    return Task("browser", [goal], goal)


async def unfinished(task: Task, log: str, llm: Any, message: str = "") -> str | None:
    """What is still missing according to the log, or None when every part is done."""
    prompt = _CHECK.format(goal=task.goal or ", ".join(task.parts), log=log, message=message,
                           parts="\n".join(f"{i}. {part}" for i, part in enumerate(task.parts, 1)))
    for _ in range(2):
        answer, _tokens = await llm.complete_fast(prompt)
        answer = answer.replace("**", "").strip()
        verdict = answer.rpartition("VERDICT:")[2].strip()
        if missing := re.match(r"MISSING:?\s*(.+)", verdict):
            return missing[1].strip()
        if re.match(r"DONE\b", verdict, re.IGNORECASE):
            return None
    return "The result could not be checked."
