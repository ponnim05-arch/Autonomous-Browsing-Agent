"""How long finding (or not finding) an element takes, in a real browser."""

import time
from contextlib import asynccontextmanager

import pytest

from agent_framework.config import AgentConfig
from agent_framework.modules.browser_executor import BrowserExecutor, async_playwright


@asynccontextmanager
async def lookup_on(html: str, **config):
    if async_playwright is None:
        pytest.skip("playwright is not installed")
    async with async_playwright() as pw:
        try:
            browser = await pw.chromium.launch()
        except Exception as exc:
            pytest.skip(f"no browser available: {exc}")
        page = await browser.new_page()
        await page.set_content(html)
        executor = BrowserExecutor(AgentConfig(**config))
        executor._page, executor._context = page, page.context

        async def no_model(*args, **kwargs):
            return None

        executor._llm_discover_element = no_model
        yield executor
        await browser.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("selector", ["first_video", "chat_input", "Sign in button"])
async def test_a_missing_element_is_given_up_quickly(selector):
    # Each of dozens of guesses used to wait its own 1-3s: up to 37s in total.
    async with lookup_on("<p>nothing to act on</p>", element_lookup_timeout_ms=1000) as executor:
        started = time.monotonic()
        assert await executor._resolve_element(selector, 10000) is None
        assert time.monotonic() - started < 6


@pytest.mark.asyncio
async def test_an_element_that_shows_up_late_is_still_found():
    late = """<div id="box"></div><script>setTimeout(() =>
        document.getElementById('box').innerHTML = '<button>Go now</button>', 800)</script>"""
    async with lookup_on(late) as executor:
        assert await executor._resolve_element("text=Go now", 10000) is not None


@pytest.mark.asyncio
async def test_a_present_element_is_found_after_the_time_is_used_up():
    html = "<a href='#' aria-label='Checkout'>basket</a>"
    async with lookup_on(html, element_lookup_timeout_ms=1) as executor:
        assert await executor._resolve_element("Checkout", 10000) is not None
