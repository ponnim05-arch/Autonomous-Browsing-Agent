"""What the client sends to the model server, checked against a local stand-in."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from agent_framework.config import AgentConfig
from agent_framework.llm_client import LLMClient


class _ModelServer(ThreadingHTTPServer):
    def __init__(self):
        super().__init__(("127.0.0.1", 0), _Handler)
        self.bodies: list[dict] = []
        self.status = 200


class _Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        self.server.bodies.append(json.loads(body))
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
        self.wfile.write(data)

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
