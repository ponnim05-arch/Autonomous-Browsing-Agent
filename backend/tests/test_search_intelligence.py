"""
test_search_intelligence.py — Search Intelligence Layer routing tests

Validates the acceptance criteria from the GSDP specification:
  1. "Open ChatGPT"            -> direct navigation, NOT a Google search
  2. "Open ChatGPT and ..."    -> navigation + interaction, NO web search
  3. "Search for X"            -> web search with a clean query
  4. "Open YouTube and search" -> website-specific search with only the subject
"""

import asyncio
import json
from unittest.mock import AsyncMock, patch

import pytest

from agent_framework.modules.search_intelligence import SearchIntelligence
from agent_framework.modules.unified_planner import UnifiedPlanner


@pytest.fixture
def si():
    return SearchIntelligence()


# ── Intent / strategy classification ──────────────────────────────────────────

def test_open_chatgpt_is_pure_navigation(si):
    rep = si.analyze("Open ChatGPT")
    assert "DIRECT_NAVIGATION" in rep.intents
    assert rep.search_strategy == "NONE"
    assert rep.search_required is False
    assert rep.web_search_query == ""
    assert rep.destination.url == "https://chatgpt.com/"


def test_open_chatgpt_and_create_calculator_has_no_web_search(si):
    rep = si.analyze("Open ChatGPT and create a Python calculator application")
    assert rep.destination.url == "https://chatgpt.com/"
    assert "DIRECT_NAVIGATION" in rep.intents
    assert "WEBSITE_INTERACTION" in rep.intents
    assert "CONTENT_CREATION" in rep.intents
    assert rep.search_strategy != "WEB_SEARCH"
    assert rep.web_search_query == ""
    assert rep.interaction_prompt.startswith("create")


def test_web_search_gets_clean_query(si):
    rep = si.analyze("Search for the latest AI developments")
    assert rep.search_strategy == "WEB_SEARCH"
    assert rep.web_search_query == "the latest AI developments"
    assert rep.web_search_query != rep.raw_instruction


def test_find_news_is_web_search_not_news_navigation(si):
    rep = si.analyze("Find the latest AI news")
    assert rep.search_strategy == "WEB_SEARCH"
    assert "latest AI news" in rep.web_search_query


def test_youtube_website_search_uses_subject_only(si):
    rep = si.analyze("Open YouTube and search for beginner Python tutorials")
    assert rep.destination.url == "https://www.youtube.com/"
    assert rep.search_strategy == "WEBSITE_SEARCH"
    assert rep.website_search_subject == "beginner Python tutorials"
    assert rep.website_search_subject != rep.raw_instruction


def test_github_repo_creation_routes_to_interaction(si):
    rep = si.analyze("Open GitHub and create a repository named AI-Calculator")
    assert rep.destination.url == "https://github.com/"
    assert rep.search_strategy != "WEB_SEARCH"
    assert rep.website_search_subject == ""


def test_bare_search_term_defaults_to_web_search(si):
    rep = si.analyze("python tutorials")
    assert rep.search_strategy == "WEB_SEARCH"
    assert rep.web_search_query == "python tutorials"


def test_routing_hint_mentions_direct_navigation(si):
    rep = si.analyze("Open ChatGPT and create a calculator")
    hint = rep.routing_hint()
    assert "chatgpt.com" in hint
    assert "NEVER navigate to Google" in hint


def test_no_invented_urls(si):
    for instruction in [
        "open my favorite obscure blog and do stuff",
        "create a chat widget with python",
    ]:
        rep = si.analyze(instruction)
        if rep.destination.name == "":
            assert rep.destination.url == ""


# ── Fallback plans (no LLM) must never Google-search the whole instruction ────

def test_fallback_open_chatgpt_navigates_directly():
    plan = UnifiedPlanner._fallback_plan("Open ChatGPT")
    assert plan.steps[0].action == "navigate"
    assert plan.steps[0].value == "https://chatgpt.com/"
    values = [s.value for s in plan.steps]
    assert "Open ChatGPT" not in values
    assert "https://www.google.com" not in values


def test_fallback_calculator_task_no_google_search():
    task = "Open ChatGPT and create a Python calculator application"
    plan = UnifiedPlanner._fallback_plan(task)
    first = plan.steps[0]
    assert first.action == "navigate" and "chatgpt.com" in first.value
    assert not any(
        s.target and "search_input" in s.target.lower() and s.value == task
        for s in plan.steps
    )
    assert plan.steps[-1].checkpoint is True


def test_fallback_web_search_uses_clean_query():
    plan = UnifiedPlanner._fallback_plan("search headphones")
    assert len(plan.steps) >= 3
    fill = next(s for s in plan.steps if s.action == "fill")
    assert fill.value == "headphones"
    assert plan.steps[-1].checkpoint is True


def test_fallback_youtube_search_subject_only():
    task = "Open YouTube and search for beginner Python tutorials"
    plan = UnifiedPlanner._fallback_plan(task)
    assert plan.steps[0].value == "https://www.youtube.com/"
    fill = next(s for s in plan.steps if s.action == "fill")
    assert fill.value == "beginner Python tutorials"
    assert fill.value != task


# ── LLM plan enforcement ──────────────────────────────────────────────────────

_BAD_GOOGLE_PLAN = json.dumps({
    "task_type": "other",
    "domain": "general",
    "success_criteria": "done",
    "steps": [
        {"action": "navigate", "target": "", "value": "https://www.google.com",
         "checkpoint": False, "description": "Go to Google"},
        {"action": "fill", "target": "search_input",
         "value": "PLACEHOLDER_FULL_INSTRUCTION", "checkpoint": False,
         "description": "Search"},
        {"action": "click", "target": "search button", "value": "",
         "checkpoint": True, "description": "Submit search"},
    ],
})


def _bad_plan_with(instruction: str) -> str:
    return _BAD_GOOGLE_PLAN.replace("PLACEHOLDER_FULL_INSTRUCTION", instruction)


@pytest.mark.asyncio
async def test_enforcement_redirects_google_to_chatgpt():
    planner = UnifiedPlanner()
    task = "Open ChatGPT and create a Python calculator application"
    with patch.object(
        planner.llm, "complete_fast",
        AsyncMock(return_value=(_bad_plan_with(task), 100)),
    ):
        plan, _ = await planner.plan(task)
    assert "chatgpt.com" in plan.steps[0].value
    assert "google.com" not in plan.steps[0].value


@pytest.mark.asyncio
async def test_enforcement_replaces_full_instruction_fill():
    planner = UnifiedPlanner()
    task = "Open ChatGPT and create a Python calculator application"
    with patch.object(
        planner.llm, "complete_fast",
        AsyncMock(return_value=(_bad_plan_with(task), 100)),
    ):
        plan, _ = await planner.plan(task)
    fill_steps = [s for s in plan.steps if s.action in ("fill", "type")]
    assert all(s.value != task for s in fill_steps)
    assert any("create" in s.value for s in fill_steps)


@pytest.mark.asyncio
async def test_enforcement_website_search_subject_only():
    planner = UnifiedPlanner()
    task = "Open YouTube and search for beginner Python tutorials"
    with patch.object(
        planner.llm, "complete_fast",
        AsyncMock(return_value=(_bad_plan_with(task), 100)),
    ):
        plan, _ = await planner.plan(task)
    assert "youtube.com" in plan.steps[0].value
    fill = next(s for s in plan.steps if s.action in ("fill", "type"))
    assert fill.value == "beginner Python tutorials"


@pytest.mark.asyncio
async def test_enforcement_keeps_legit_web_search_query():
    planner = UnifiedPlanner()
    task = "laptop under 60000 16GB ram"
    plan_json = json.dumps({
        "task_type": "product_search",
        "domain": "laptops",
        "success_criteria": "results",
        "steps": [
            {"action": "navigate", "target": "", "value": "https://www.google.com",
             "checkpoint": False, "description": "Go to Google"},
            {"action": "fill", "target": "search_input",
             "value": "laptop under 60000 16GB ram", "checkpoint": False,
             "description": "Search"},
            {"action": "click", "target": "search button", "value": "",
             "checkpoint": True, "description": "Submit"},
        ],
    })
    with patch.object(
        planner.llm, "complete_fast",
        AsyncMock(return_value=(plan_json, 100)),
    ):
        plan, _ = await planner.plan(task)
    fill = next(s for s in plan.steps if s.action in ("fill", "type"))
    assert fill.value == "laptop under 60000 16GB ram"


@pytest.mark.parametrize("task", [
    "Go to https://books.toscrape.com, open the Travel category, and tell me "
    "the title and price of the first book listed there.",
    "Open GitHub and tell me the license of the source code",
    "Go to https://example.com and check the page design",
    "Open Amazon and show me the best buy among kettles",
    "Go to https://code.visualstudio.com and read the heading",
])
def test_a_noun_that_looks_like_a_verb_is_not_an_instruction(si, task):
    rep = si.analyze(task)
    assert rep.interaction_prompt == ""
    assert "WEBSITE_INTERACTION" not in rep.intents


@pytest.mark.parametrize("task, start", [
    ("Go to makemytrip.com and book a flight to Delhi", "book a flight"),
    ("Open Gmail, then send a mail to Sam", "send a mail"),
    ("I want to login on https://github.com", "login"),
    ("Open ChatGPT. Design a logo", "Design a logo"),
])
def test_a_verb_in_command_position_is_still_an_instruction(si, task, start):
    assert si.analyze(task).interaction_prompt.startswith(start)
