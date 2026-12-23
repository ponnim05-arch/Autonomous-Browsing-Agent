"""The agent must see the elements on a real page and act on the IDs it is shown."""

import os

import pytest
from playwright.async_api import async_playwright

from agent_framework.config import AgentConfig
from agent_framework.modules.browser_executor import BrowserExecutor
from agent_framework.modules.page_observer import PageObserver
from agent_framework.utils.dom_pruner import elements_to_compact

_SYSTEM_CHROMIUM = "/opt/pw-browsers/chromium"

PAGE = """<title>Probe</title>
<input aria-label="Search" value="old">
<button onclick="document.title='first'">Go</button>
<button onclick="document.title='second'">Go</button>
<a href="#p"><h2>Wireless Mouse</h2></a>
<select aria-label="Size"><option>Small</option><option>Large</option></select>
<iframe srcdoc="<button>Inside</button>"></iframe>
"""


async def _run(check):
    async with async_playwright() as p:
        kwargs = {}
        if os.path.exists(_SYSTEM_CHROMIUM):
            kwargs = {"executable_path": _SYSTEM_CHROMIUM, "args": ["--no-sandbox"]}
        browser = await p.chromium.launch(**kwargs)
        try:
            page = await browser.new_page()
            await page.set_content(PAGE)
            executor = BrowserExecutor(AgentConfig())
            executor._page = page
            executor._context = page.context
            raw = await executor._capture_state("probe", 1, False)
            state = PageObserver(AgentConfig()).observe(raw)
            await check(page, executor, state)
        finally:
            await browser.close()


def _ids(state, role, label):
    return [e.id for e in state.interactive_elements if e.role == role and e.label.startswith(label)]


@pytest.mark.asyncio
async def test_observer_lists_the_elements_on_the_page():
    async def check(page, executor, state):
        seen = elements_to_compact(state.interactive_elements)
        for expected in ('textbox "Search"', 'button "Go"', 'link "Wireless Mouse"', 'button "Inside"'):
            assert expected in seen
        assert "Small" in seen and "Large" in seen
        ids = [e.id for e in state.interactive_elements]
        assert len(ids) == len(set(ids))

    await _run(check)


@pytest.mark.asyncio
async def test_listed_id_resolves_to_that_exact_element():
    async def check(page, executor, state):
        second_go = _ids(state, "button", "Go")[1]
        element = await executor._resolve_element(second_go, 2000)
        await element.click()
        assert await page.title() == "second"

        inside = await executor._resolve_element(f"[{_ids(state, 'button', 'Inside')[0]}]", 2000)
        assert await inside.inner_text() == "Inside"

    await _run(check)


@pytest.mark.asyncio
async def test_stale_id_resolves_to_nothing_instead_of_matching_text():
    async def check(page, executor, state):
        stale = _ids(state, "button", "Go")[0]
        await page.set_content(f"<button>{stale}</button>")
        assert await executor._resolve_element(stale, 1000) is None

    await _run(check)
