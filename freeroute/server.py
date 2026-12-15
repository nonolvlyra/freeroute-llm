"""HTTP server exposing an OpenAI-compatible API.

Endpoints:
- POST /v1/chat/completions   (streaming supported)
- GET  /v1/models
- GET  /health
- GET  /stats
"""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from .config import RouterConfig
from .router import NoProviderAvailable, Router


def make_handler(router: Router, config: RouterConfig) -> type[BaseHTTPRequestHandler]:
    """Build a request-handler class bound to one router instance."""

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version = "FreeRoute/0.1"

        # Quieter logging: one line per request to stderr is enough.
        def log_message(self, fmt: str, *args: Any) -> None:
            print(f"{self.address_string()} - {fmt % args}")

        def _send_json(self, status: int, payload: dict[str, Any]) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _error(self, status: int, message: str, code: str = "router_error") -> None:
            self._send_json(
                status,
                {"error": {"message": message, "type": code, "code": code}},
            )

        def _authorized(self) -> bool:
            if not config.server_api_key:
                return True
            return self.headers.get("Authorization") == f"Bearer {config.server_api_key}"

        def do_GET(self) -> None:  # noqa: N802 (http.server naming)
            if not self._authorized():
                return self._error(401, "missing or wrong Bearer token", "unauthorized")
            if self.path == "/health":
                stats = router.stats()["providers"]
                usable = [n for n, s in stats.items() if s["has_key"]]
                self._send_json(
                    200,
                    {"status": "ok", "providers_with_keys": usable},
                )
            elif self.path == "/stats":
                self._send_json(200, router.stats())
            elif self.path.rstrip("/") == "/v1/models":
                self._send_json(200, {"object": "list", "data": router.models()})
            else:
                self._error(404, f"unknown path {self.path}", "not_found")

        def do_POST(self) -> None:  # noqa: N802
            if not self._authorized():
                return self._error(401, "missing or wrong Bearer token", "unauthorized")
            if self.path.rstrip("/") != "/v1/chat/completions":
                return self._error(404, f"unknown path {self.path}", "not_found")
            try:
                length = int(self.headers.get("Content-Length") or 0)
                payload = json.loads(self.rfile.read(length) or b"{}")
            except (ValueError, TypeError):
                return self._error(400, "request body must be JSON", "bad_request")
            if not isinstance(payload, dict) or "messages" not in payload:
                return self._error(
                    400, "expected an OpenAI-style body with 'messages'", "bad_request"
                )
            try:
                if payload.get("stream"):
                    self._stream(payload)
                else:
                    result = router.chat(payload)
                    self.send_response(result.status)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(result.body)))
                    self.send_header("X-FreeRoute-Provider", result.provider)
                    self.send_header("X-FreeRoute-Model", result.model)
                    self.end_headers()
                    self.wfile.write(result.body)
            except NoProviderAvailable as exc:
                self._error(
                    503,
                    "no free provider available right now: " + "; ".join(exc.reasons),
                    "no_provider_available",
                )

        def _stream(self, payload: dict[str, Any]) -> None:
            provider, model, chunks = router.chat_stream(payload)
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("X-FreeRoute-Provider", provider)
            self.send_header("X-FreeRoute-Model", model)
            self.end_headers()
            for chunk in chunks:
                self.wfile.write(chunk)
                self.wfile.flush()

    return Handler


def serve(config: RouterConfig) -> None:
    """Run the server until interrupted."""
    router = Router(config)
    httpd = ThreadingHTTPServer((config.host, config.port), make_handler(router, config))
    ready = [p.name for p in config.providers if p.api_key]
    print(f"FreeRoute listening on http://{config.host}:{config.port}")
    print(f"Providers with keys: {', '.join(ready) or '(none - set an API key env var)'}")
    print("Try: curl http://127.0.0.1:%d/health" % config.port)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nbye")
