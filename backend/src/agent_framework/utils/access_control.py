"""Who may use the API.

Without API_TOKEN the API is for this computer only: the caller, the address it
used and the web page it came from must all be local. Neither another machine
nor a website open in the browser can use it. With API_TOKEN every request must
carry the token. A hosted server refuses everything until a token is set.
"""

from __future__ import annotations

import base64
import binascii
import hmac
import ipaddress
import os
from urllib.parse import urlsplit

from starlette.datastructures import Headers
from starlette.responses import JSONResponse

# A browser cannot set headers on a WebSocket, so it offers the token as a
# second subprotocol (base64url), and the server answers with the first.
TOKEN_PROTOCOL = "access-token"

_PROTECTED = ("/api", "/ws", "/screenshots", "/data", "/docs", "/redoc", "/openapi.json")
# The health check reveals nothing; desktop shutdown has its own secret
_OPEN = ("/api/health", "/api/desktop/shutdown")


def is_hosted() -> bool:
    """True when the server is deliberately deployed for others to reach."""
    return bool(os.getenv("RENDER")) or os.getenv("IS_SERVER", "").lower() in ("1", "true")


def _is_local(host: str | None) -> bool:
    if host == "localhost":
        return True
    try:
        address = ipaddress.ip_address(host or "")
    except ValueError:
        return False
    return (getattr(address, "ipv4_mapped", None) or address).is_loopback


def _hostname(url: str) -> str | None:
    try:
        return urlsplit(url).hostname
    except ValueError:
        return None


def _listed_origins() -> set[str]:
    """Origins named in CORS_ORIGINS. A wildcard is not a name."""
    names = (o.strip().rstrip("/") for o in os.getenv("CORS_ORIGINS", "").split(","))
    return {name for name in names if name not in ("", "*")}


def _from_this_computer(scope, headers: Headers) -> bool:
    client = scope.get("client")
    origin = headers.get("origin")
    return (
        bool(client)
        and _is_local(client[0])
        and _is_local(_hostname("//" + headers.get("host", "")))
        and (origin is None or _is_local(_hostname(origin)) or origin in _listed_origins())
    )


def _supplied_token(scope, headers: Headers) -> str:
    if scope["type"] == "websocket":
        offered = scope.get("subprotocols") or []
        if len(offered) != 2 or offered[0] != TOKEN_PROTOCOL:
            return ""
        try:
            return base64.urlsafe_b64decode(offered[1] + "=" * (-len(offered[1]) % 4)).decode()
        except (binascii.Error, ValueError):
            return ""
    scheme, _, value = headers.get("authorization", "").partition(" ")
    return value.strip() if scheme.lower() == "bearer" else ""


def _refusal(scope) -> tuple[int, str] | None:
    path = scope.get("path", "")
    if scope["type"] == "http" and (
        scope["method"] == "OPTIONS" or path in _OPEN or not path.startswith(_PROTECTED)
    ):
        return None

    headers = Headers(scope=scope)
    token = os.getenv("API_TOKEN", "").strip()
    if token:
        if hmac.compare_digest(_supplied_token(scope, headers).encode(), token.encode()):
            return None
        return 401, "This server needs its access token. Enter it in Settings."
    if is_hosted():
        return 503, "This server has no access token yet. Set API_TOKEN on the server."
    if _from_this_computer(scope, headers):
        return None
    return 403, "Without API_TOKEN the server only accepts requests from its own computer."


class AccessControl:
    """ASGI middleware, so that it covers WebSockets and static files too."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)

        refusal = _refusal(scope)
        if refusal:
            status, detail = refusal
            if scope["type"] == "websocket":
                return await send({"type": "websocket.close", "code": 1008})
            return await JSONResponse({"detail": detail}, status_code=status)(scope, receive, send)

        if TOKEN_PROTOCOL not in (scope.get("subprotocols") or []):
            return await self.app(scope, receive, send)

        async def select_protocol(message):
            # A browser drops a socket whose offered subprotocols are all ignored
            if message["type"] == "websocket.accept":
                message = {**message, "subprotocol": TOKEN_PROTOCOL}
            await send(message)

        await self.app(scope, receive, select_protocol)
