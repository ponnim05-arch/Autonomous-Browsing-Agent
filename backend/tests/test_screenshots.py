"""Step screenshots are sent to the app after every step, so their size matters."""

import base64

import pytest

import server
from agent_framework.config import AgentConfig
from agent_framework.models import PageState
from agent_framework.modules.browser_executor import BrowserExecutor, async_playwright

JPEG = b"\xff\xd8\xff"


@pytest.mark.asyncio
async def test_a_step_screenshot_is_saved_and_sent_as_jpeg(tmp_path, monkeypatch):
    if async_playwright is None:
        pytest.skip("playwright is not installed")
    monkeypatch.setattr(server, "RUNS_DIR", tmp_path)
    async with async_playwright() as pw:
        try:
            browser = await pw.chromium.launch()
        except Exception as exc:
            pytest.skip(f"no browser available: {exc}")
        executor = BrowserExecutor(AgentConfig(log_dir=str(tmp_path)))
        executor._page = await browser.new_page()
        await executor._page.set_content("<h1>hello</h1>")
        path = await executor._save_screenshot("run1", 1)
        await browser.close()

    rel, data_url = await server._encode_screenshot(
        PageState(url="x", title="x", screenshot_path=path), "run1")
    latest = await server.get_latest_screenshot("run1")

    assert rel == "/screenshots/run1/step_001.jpg"
    for url in (data_url, latest["screenshot_base64"]):
        header, payload = url.split(",", 1)
        assert header == "data:image/jpeg;base64"
        assert base64.b64decode(payload).startswith(JPEG)
