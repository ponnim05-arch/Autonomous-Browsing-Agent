"""Who may use the API: this computer, or a caller holding the access token."""

import base64

import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

import server

TOKEN = "test-token?>~+/="
LOCAL = "127.0.0.1:8000"
EVIL = "https://evil.example"


@pytest.fixture(autouse=True)
def settings(monkeypatch, tmp_path):
    for name in ("API_TOKEN", "RENDER", "IS_SERVER", "CORS_ORIGINS"):
        monkeypatch.delenv(name, raising=False)
    # Saving keys must never touch the real .env, and must be undone afterwards
    monkeypatch.setenv("APP_DATA_DIR", str(tmp_path))
    for name in ("NVIDIA_API_KEY", "NVIDIA_FAST_API_KEY", "NVIDIA_REASONING_API_KEY"):
        monkeypatch.setenv(name, "")


def client(address="127.0.0.1", host=LOCAL):
    return TestClient(server.app, base_url=f"http://{host}", client=(address, 50000))


def socket(caller, host=LOCAL, origin=None, **kwargs):
    headers = {"host": host, **({"origin": origin} if origin else {})}
    return caller.websocket_connect("/ws/agent/no-such-run", headers=headers, **kwargs)


def protocols(token):
    return ["access-token", base64.urlsafe_b64encode(token.encode()).decode().rstrip("=")]


# ── No token: this computer only ─────────────────────────────────────────────

@pytest.mark.parametrize("origin", [None, "http://127.0.0.1:8000", "http://localhost:5173"])
def test_this_computer_needs_no_token(origin):
    headers = {"origin": origin} if origin else {}
    assert client().get("/api/config", headers=headers).status_code == 200


@pytest.mark.parametrize("origin", [EVIL, "null"])
def test_another_websites_page_is_refused(origin):
    assert client().get("/api/settings/keys", headers={"origin": origin}).status_code == 403
    assert client().post("/api/shutdown", headers={"origin": origin}).status_code == 403
    assert client().get("/screenshots/a.png", headers={"origin": origin}).status_code == 403


def test_a_domain_pointed_at_this_computer_is_refused():
    assert client(host="evil.example:8000").get("/api/config").status_code == 403


def test_another_computer_is_refused_even_if_it_claims_a_local_address():
    assert client(address="203.0.113.5").get("/api/config").status_code == 403


def test_a_listed_origin_is_allowed_but_a_wildcard_is_not(monkeypatch):
    monkeypatch.setenv("CORS_ORIGINS", "*")
    assert client().get("/api/config", headers={"origin": EVIL}).status_code == 403
    monkeypatch.setenv("CORS_ORIGINS", "https://mine.example")
    assert client().get("/api/config", headers={"origin": "https://mine.example"}).status_code == 200


def test_live_stream_is_open_to_this_computer_only():
    with socket(client(), origin="http://localhost:5173") as ws:
        assert ws.receive_json()["type"] == "run_cleared"
    with pytest.raises(WebSocketDisconnect):
        with socket(client(), origin=EVIL):
            pass


# ── Hosted servers ───────────────────────────────────────────────────────────

@pytest.mark.parametrize("name,value", [("RENDER", "true"), ("IS_SERVER", "true")])
def test_a_hosted_server_without_a_token_serves_only_health(monkeypatch, name, value):
    monkeypatch.setenv(name, value)
    response = client().get("/api/config")
    assert response.status_code == 503
    assert "API_TOKEN" in response.json()["detail"]
    assert client().get("/api/health").status_code == 200


# ── With a token ─────────────────────────────────────────────────────────────

def test_the_token_is_required_and_works_from_anywhere(monkeypatch):
    monkeypatch.setenv("API_TOKEN", TOKEN)
    remote = client(address="203.0.113.5", host="api.example.com")
    assert client().get("/api/config").status_code == 401
    assert remote.get("/api/config", headers={"authorization": "Bearer wrong"}).status_code == 401
    good = {"authorization": f"Bearer {TOKEN}", "origin": "https://mine.example"}
    assert remote.get("/api/config", headers=good).status_code == 200


def test_the_web_app_can_read_a_refusal_and_send_its_preflight(monkeypatch):
    monkeypatch.setenv("API_TOKEN", TOKEN)
    refused = client().get("/api/config", headers={"origin": "https://mine.example"})
    assert refused.status_code == 401
    assert "access-control-allow-origin" in refused.headers
    preflight = client().options("/api/run", headers={
        "origin": "https://mine.example",
        "access-control-request-method": "POST",
        "access-control-request-headers": "authorization,content-type",
    })
    assert preflight.status_code == 200


def test_live_stream_takes_the_token_as_a_subprotocol(monkeypatch):
    monkeypatch.setenv("API_TOKEN", TOKEN)
    with socket(client(), subprotocols=protocols(TOKEN)) as ws:
        assert ws.accepted_subprotocol == "access-token"
        assert ws.receive_json()["type"] == "run_cleared"
    for offered in (None, protocols("wrong"), ["access-token", "!!"]):
        with pytest.raises(WebSocketDisconnect):
            with socket(client(), subprotocols=offered):
                pass


def test_desktop_shutdown_keeps_its_own_secret(monkeypatch):
    monkeypatch.setenv("API_TOKEN", TOKEN)
    monkeypatch.setenv("DESKTOP_CONTROL_TOKEN", "desktop-secret")
    response = client().post("/api/desktop/shutdown", headers={"x-desktop-control-token": "desktop-secret"})
    # Passed both checks; there is simply no desktop server to stop here
    assert response.status_code == 503


# ── Saving keys ──────────────────────────────────────────────────────────────

@pytest.mark.parametrize("break_", ["\n", "\r\n", "\u2028", "\x00"])
def test_a_key_cannot_add_lines_to_the_env_file(tmp_path, break_):
    response = client().put("/api/settings/keys", json={"nvidia_api_key": f"abc{break_}API_TOKEN=mine"})
    assert response.status_code == 400
    env_file = tmp_path / ".env"
    assert not env_file.exists() or "API_TOKEN" not in env_file.read_text(encoding="utf-8")


def test_a_normal_key_is_saved(tmp_path):
    response = client().put("/api/settings/keys", json={"nvidia_api_key": " nvapi-abc_123 \n"})
    assert response.status_code == 200
    assert "NVIDIA_API_KEY=nvapi-abc_123\n" in (tmp_path / ".env").read_text(encoding="utf-8")
