"""What the client sends to the model server, checked against a local stand-in."""

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from tenacity import wait_none

from agent_framework.config import AgentConfig
from agent_framework.llm_client import LLMClient, LLMError


class _ModelServer(ThreadingHTTPServer):
    def __init__(self):
        super().__init__(("127.0.0.1", 0), _Handler)
        self.bodies: list[dict] = []
        self.status = 200
        self.delay = 0.0


class _Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        self.server.bodies.append(json.loads(body))
        time.sleep(self.server.delay)
        reply = {
            "id": "x", "object": "chat.completion", "created": 0, "model": "m",
            "choices": [{"index": 0, "finish_reason": "stop",
                         "message": {"role": "assistant", "content": "ok"}}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        }
        data = json.dumps(reply if self.server.status == 200 else {"error": "no"}).encode()
        self.send_response(self.server.status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        try:
            self.wfile.write(data)
        except BrokenPipeError:
            pass  # the client gave up waiting

    def log_message(self, *args):
        pass


@pytest.fixture
def server(monkeypatch):
    srv = _ModelServer()
    monkeypatch.setenv("NVIDIA_API_KEY", "test-key")
    monkeypatch.setenv("NVIDIA_BASE_URL", f"http://127.0.0.1:{srv.server_port}/v1")
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv
    srv.shutdown()
    srv.server_close()


def _client(**overrides) -> LLMClient:
    return LLMClient(AgentConfig(llm_provider="nvidia", **overrides))


@pytest.mark.asyncio
@pytest.mark.parametrize("call", ["complete", "complete_fast", "complete_reasoning"])
async def test_reasoning_is_switched_off_unless_asked_for(server, call):
    # Leaving the option out means "on" at the server, which is several times
    # slower and can use up max_tokens before any answer is written.
    await getattr(_client(llm_thinking=False), call)("hi")

    options = server.bodies[0]["chat_template_kwargs"]
    assert options == {"thinking": False, "enable_thinking": False}


@pytest.mark.asyncio
async def test_reasoning_can_still_be_switched_on(server):
    await _client(llm_thinking=True).complete("hi")

    options = server.bodies[0]["chat_template_kwargs"]
    assert options["thinking"] is True
    assert options["enable_thinking"] is True
    assert server.bodies[0]["top_p"] == 0.95


@pytest.fixture
def no_backoff(monkeypatch):
    for method in (LLMClient._call_nvidia, LLMClient._call_nvidia_model):
        monkeypatch.setattr(method.retry, "wait", wait_none())


@pytest.mark.asyncio
@pytest.mark.parametrize("call", ["complete", "complete_fast"])
async def test_a_failing_server_is_tried_three_times_in_total(server, no_backoff, call):
    # The SDK retried twice inside each of the app's three attempts (9 requests),
    # and the fast tier then started over on the same model.
    server.status = 500

    with pytest.raises(LLMError):
        await getattr(_client(), call)("hi")

    assert len(server.bodies) == 3


@pytest.mark.asyncio
async def test_a_rejected_key_is_not_retried(server, no_backoff):
    server.status = 401

    with pytest.raises(LLMError):
        await _client().complete("hi")

    assert len(server.bodies) == 1


@pytest.mark.asyncio
async def test_a_different_fast_model_still_falls_back_to_the_main_model(server, no_backoff):
    server.status = 500

    with pytest.raises(LLMError):
        await _client(fast_model="small", llm_model="main").complete_fast("hi")

    assert [b["model"] for b in server.bodies] == ["small"] * 3 + ["main"] * 3


@pytest.mark.asyncio
async def test_a_silent_server_is_given_up_after_the_configured_time(server, no_backoff):
    server.delay = 1.0

    with pytest.raises(LLMError):
        await _client(llm_timeout_sec=0.2).complete("hi")

    assert len(server.bodies) == 3


@pytest.mark.parametrize("status", [401, 403])
@pytest.mark.parametrize("method", ["complete", "complete_fast", "complete_reasoning"])
@pytest.mark.asyncio
async def test_a_refused_key_is_explained(server, status, method):
    server.status = status
    with pytest.raises(LLMError, match=rf"NVIDIA refused the API key \(error {status}\).*Settings"):
        await getattr(_client(), method)("hi")


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [429, 502, 503])
async def test_a_busy_provider_is_given_time_and_then_explained(server, monkeypatch, status):
    """NVIDIA's shared models refuse some requests and take the next one a few seconds later."""
    waits = []

    async def sleep(seconds):
        waits.append(seconds)

    for method in (LLMClient._call_nvidia, LLMClient._call_nvidia_model):
        monkeypatch.setattr(method.retry, "sleep", sleep)
    server.status = status
    with pytest.raises(LLMError, match="busy.*Wait a few minutes"):
        await _client().complete("hi")
    assert len(server.bodies) == 10
    assert waits[0] <= 2 and 100 <= sum(waits) <= 120


@pytest.mark.asyncio
async def test_other_errors_are_still_retried_quickly(server, monkeypatch):
    waits = []

    async def sleep(seconds):
        waits.append(seconds)

    monkeypatch.setattr(LLMClient._call_nvidia.retry, "sleep", sleep)
    server.status = 500
    with pytest.raises(LLMError):
        await _client().complete("hi")
    assert sum(waits) <= 10
