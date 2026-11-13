# Provenance: adapted from YDating YDating/YGateway/http.py (commit 7279981); the operations and the body limit of YServerReddit y_server/gateway/http_app.py (commit efc237a).
# Changes: header X-YGateway-Token; the operations are register, state and act (POST /v1/<op>); token of at least 16 characters; names YDating -> YForum
"""Loopback HTTP transport of the human gateway (stdlib only).

Every request needs the per-run token in ``X-YGateway-Token``; the token is compared in constant time and never
logged. Bodies are JSON and limited to ``max_body`` bytes. The server binds a loopback address only: any other host is
refused. ``GET /v1/health`` answers ``{"ok": true}``; ``POST /v1/register``, ``/v1/state`` and ``/v1/act`` carry the
bodies of ``ForumHumanGateway`` (see docs/human-gateway.md).
"""

import hmac
import ipaddress
import json
import logging
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Optional

from .core import ForumHumanGateway

logger = logging.getLogger("YForum.Gateway")
TOKEN_HEADER = "X-YGateway-Token"
DEFAULT_MAX_BODY = 64 * 1024


def is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


class GatewayHTTPServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, gateway: ForumHumanGateway, token: str, max_body: int):
        super().__init__(address, _Handler)
        self.gateway, self.token, self.max_body = gateway, token, max_body


class _Handler(BaseHTTPRequestHandler):
    server: GatewayHTTPServer

    def log_message(self, fmt, *args):  # no access log
        return

    def _send(self, status: int, body: dict) -> None:
        raw = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _authorised(self) -> bool:
        got = self.headers.get(TOKEN_HEADER, "")
        return hmac.compare_digest(got.encode(), self.server.token.encode())

    def _body(self) -> Optional[dict]:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return None
        if length < 0 or length > self.server.max_body:
            return None
        try:
            data = json.loads(self.rfile.read(length) or b"{}")
        except (json.JSONDecodeError, UnicodeDecodeError):
            return None
        return data if isinstance(data, dict) else None

    def do_GET(self):  # noqa: N802
        if not self._authorised():
            return self._send(401, {"ok": False, "error": "unauthorised"})
        if self.path == "/v1/health":
            return self._send(200, {"ok": True})
        self._send(404, {"ok": False, "error": "not found"})

    def do_POST(self):  # noqa: N802
        if not self._authorised():
            return self._send(401, {"ok": False, "error": "unauthorised"})
        parts = [p for p in self.path.split("?")[0].split("/") if p]
        if len(parts) != 2 or parts[0] != "v1":
            return self._send(404, {"ok": False, "error": "not found"})
        body = self._body()
        if body is None:
            return self._send(400, {"ok": False, "error": "invalid request"})
        try:
            status, out = self.server.gateway.handle(parts[1], body)
        except Exception:  # a gateway bug must not kill the service
            logger.exception("gateway request failed")
            status, out = 500, {"ok": False, "error": "internal"}
        self._send(status, out)


def serve(
    gateway: ForumHumanGateway,
    token: str,
    host: str = "127.0.0.1",
    port: int = 0,
    max_body: int = DEFAULT_MAX_BODY,
) -> GatewayHTTPServer:
    """Start the gateway on a background thread and return the server (``server_address`` has the port)."""
    if len(token or "") < 16:
        raise ValueError("the gateway token must have at least 16 characters")
    if not is_loopback(host):
        raise ValueError("the gateway listens on a loopback address only")
    server = GatewayHTTPServer((host, port), gateway, token, max_body)
    threading.Thread(target=server.serve_forever, name="yforum-gateway", daemon=True).start()
    return server
