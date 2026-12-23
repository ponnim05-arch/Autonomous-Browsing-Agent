"""The repair engine's correction must reach the model on the retry."""

import pytest

from agent_framework.models import GoalObject, PageState, PromptContext, StrategyContext, SubTask
from agent_framework.modules.prompt_generator import PromptGenerator

CORRECTION = "Use the magnifier icon instead of pressing Enter"


def _context(strategy_id, repair_notes):
    return PromptContext(
        goal=GoalObject(task_type="product_search", domain="mice"),
        sub_task=SubTask(step=1, type="search", goal="click result"),
        page_state=PageState(url="https://example.com", title="t"),
        strategy=StrategyContext(strategy_id=strategy_id, retry_count=1),
        repair_notes=repair_notes,
    )


def test_static_baseline_prompt_never_changes_on_retry():
    generate = PromptGenerator().generate
    assert generate(_context("static", CORRECTION)) == generate(_context("static", None))


@pytest.mark.parametrize("strategy_id", ["dynamic", "self_reflective", "failure_recovery"])
def test_retry_prompt_contains_the_repair_correction(strategy_id):
    prompt = PromptGenerator().generate(_context(strategy_id, CORRECTION))
    assert CORRECTION in prompt


@pytest.mark.parametrize("strategy_id", ["static", "dynamic", "self_reflective", "failure_recovery"])
def test_first_attempt_prompt_has_no_repair_block(strategy_id):
    prompt = PromptGenerator().generate(_context(strategy_id, None))
    assert "REPAIR INSTRUCTION" not in prompt
