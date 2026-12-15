"""Tests with local mock upstreams. Run: python -m unittest discover -s tests -v"""

import json
import threading
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from freeroute.config import ProviderConfig, RouterConfig
from freeroute.router import NoProviderAvailable, Router
from freeroute.server import make_handler


def mock_upstream(behavior):
    """Start a fake OpenAI-compatible upstream.

    behavior: dict with optional keys
      status: HTTP status to return (default 200)
      stream: return SSE chunks
      name:   echoed in the reply content so tests can see who answered
    Returns (base_url, server).
    """

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            length = int(self.headers.get("Content-Length") or 0)
            payload = json.loads(self.rfile.read(length) or b"{}")
            status = behavior.get("status", 200)
            if status != 200:
                body = json.dumps({"error": {"message": "mock failure"}}).encode()
                self.send_response(status)
                if behavior.get("retry_after"):
                    self.send_header("Retry-After", str(behavior["retry_after"]))
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if payload.get("stream"):
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                for word in ("hello", " from", f" {behavior['name']}"):
                    chunk = {"choices": [{"delta": {"content": word}}]}
                    self.wfile.write(f"data: {json.dumps(chunk)}\n\n".encode())
                usage = {"choices": [], "usage": {"total_tokens": 7}}
                self.wfile.write(f"data: {json.dumps(usage)}\n\n".encode())
                self.wfile.write(b"data: [DONE]\n\n")
                return
            body = json.dumps(
                {
                    "id": "chatcmpl-mock",
                    "model": payload.get("model"),
                    "choices": [
                        {"message": {"role": "assistant",
                                     "content": f"hi from {behavior['name']}"}}
                    ],
                    "usage": {"prompt_tokens": 3, "completion_tokens": 4,
                              "total_tokens": 7},
                }
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{server.server_address[1]}/v1", server


def provider(name, base_url, priority=10, **kw):
    return ProviderConfig(
        name=name, base_url=base_url, api_key="test-key",
        models=[f"{name}-model"], tags=["fast"], priority=priority, **kw,
    )


class RouterTest(unittest.TestCase):
    def setUp(self):
        self.servers = []

    def tearDown(self):
        for s in self.servers:
            s.shutdown()
            s.server_close()

    def upstream(self, behavior):
        url, server = mock_upstream(behavior)
        self.servers.append(server)
        return url

    def test_normal_forward_and_stats(self):
        url = self.upstream({"name": "alpha"})
        router = Router(RouterConfig(providers=[provider("alpha", url)]))
        result = router.chat({"model": "auto", "messages": [{"role": "user", "content": "hi"}]})
        self.assertEqual(result.status, 200)
        self.assertEqual(result.provider, "alpha")
        self.assertIn(b"hi from alpha", result.body)
        stats = router.stats()["providers"]["alpha"]
        self.assertEqual(stats["requests_today"], 1)
        self.assertEqual(stats["tokens_today"], 7)

    def test_429_fails_over_and_cools_down(self):
        bad = self.upstream({"name": "bad", "status": 429, "retry_after": 30})
        good = self.upstream({"name": "good"})
        router = Router(RouterConfig(providers=[
            provider("bad", bad, priority=10),
            provider("good", good, priority=20),
        ]))
        result = router.chat({"model": "auto", "messages": []})
        self.assertEqual(result.provider, "good")
        stats = router.stats()["providers"]
        self.assertGreater(stats["bad"]["cooldown_remaining_seconds"], 0)
        # Second call goes straight to good (bad is cooling down).
        self.assertEqual(router.chat({"model": "auto", "messages": []}).provider, "good")

    def test_5xx_fails_over(self):
        bad = self.upstream({"name": "bad", "status": 503})
        good = self.upstream({"name": "good"})
        router = Router(RouterConfig(providers=[
            provider("bad", bad, priority=10), provider("good", good, priority=20)]))
        self.assertEqual(router.chat({"model": "free:fast", "messages": []}).provider, "good")

    def test_quota_exhausted_is_skipped(self):
        a = self.upstream({"name": "a"})
        b = self.upstream({"name": "b"})
        router = Router(RouterConfig(providers=[
            provider("a", a, priority=10, daily_request_limit=1),
            provider("b", b, priority=20),
        ]))
        self.assertEqual(router.chat({"model": "auto", "messages": []}).provider, "a")
        self.assertEqual(router.chat({"model": "auto", "messages": []}).provider, "b")

    def test_token_quota_exhausted_is_skipped(self):
        a = self.upstream({"name": "a"})
        b = self.upstream({"name": "b"})
        router = Router(RouterConfig(providers=[
            provider("a", a, priority=10, daily_token_limit=7),
            provider("b", b, priority=20),
        ]))
        router.chat({"model": "auto", "messages": []})  # uses 7 tokens
        self.assertEqual(router.chat({"model": "auto", "messages": []}).provider, "b")

    def test_no_key_no_provider(self):
        url = self.upstream({"name": "alpha"})
        p = provider("alpha", url)
        p.api_key = ""
        router = Router(RouterConfig(providers=[p]))
        with self.assertRaises(NoProviderAvailable):
            router.chat({"model": "auto", "messages": []})

    def test_streaming_passthrough(self):
        url = self.upstream({"name": "alpha"})
        router = Router(RouterConfig(providers=[provider("alpha", url)]))
        name, model, chunks = router.chat_stream(
            {"model": "auto", "messages": [], "stream": True})
        body = b"".join(chunks)
        self.assertEqual(name, "alpha")
        self.assertIn(b"hello", body)
        self.assertIn(b"[DONE]", body)
        self.assertEqual(router.stats()["providers"]["alpha"]["tokens_today"], 7)

    def test_models_aggregation(self):
        a = self.upstream({"name": "a"})
        b = self.upstream({"name": "b"})
        router = Router(RouterConfig(providers=[provider("a", a), provider("b", b)]))
        ids = [m["id"] for m in router.models()]
        self.assertIn("auto", ids)
        self.assertIn("free:fast", ids)
        self.assertIn("a-model", ids)
        self.assertIn("b-model", ids)


class ServerTest(unittest.TestCase):
    def test_http_endpoints(self):
        url, upstream = mock_upstream({"name": "alpha"})
        config = RouterConfig(providers=[provider("alpha", url)])
        httpd = ThreadingHTTPServer(("127.0.0.1", 0),
                                    make_handler(Router(config), config))
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{httpd.server_address[1]}"
        try:
            with urllib.request.urlopen(base + "/health") as r:
                self.assertEqual(json.load(r)["status"], "ok")
            with urllib.request.urlopen(base + "/v1/models") as r:
                self.assertTrue(json.load(r)["data"])
            req = urllib.request.Request(
                base + "/v1/chat/completions",
                data=json.dumps({"model": "auto", "messages": [
                    {"role": "user", "content": "hi"}]}).encode(),
                headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req) as r:
                self.assertEqual(r.headers["X-FreeRoute-Provider"], "alpha")
                self.assertIn(b"hi from alpha", r.read())
            with urllib.request.urlopen(base + "/stats") as r:
                self.assertEqual(
                    json.load(r)["providers"]["alpha"]["requests_today"], 1)
        finally:
            httpd.shutdown()
            httpd.server_close()
            upstream.shutdown()
            upstream.server_close()


if __name__ == "__main__":
    unittest.main()
