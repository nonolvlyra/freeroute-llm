"""Routing core: quota-aware provider selection with automatic failover.

The router is transport-agnostic. ``server.py`` feeds it parsed requests;
tests can drive it directly. Upstream calls use ``urllib`` from the
standard library, so the whole project has zero dependencies.
"""

from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Callable, Iterator

from .config import ProviderConfig, RouterConfig

# Status codes that mean "this provider is unhealthy right now, try the next".
FAILOVER_STATUSES = {401, 403, 408, 429, 500, 502, 503, 504}


@dataclass
class ProviderState:
    """Mutable runtime state for one provider (usage, cooldown, health)."""

    day: str = ""
    requests_today: int = 0
    tokens_today: int = 0
    successes: int = 0
    failures: int = 0
    cooldown_until: float = 0.0
    last_error: str = ""

    def roll_day(self, today: str) -> None:
        if self.day != today:
            self.day = today
            self.requests_today = 0
            self.tokens_today = 0


@dataclass
class UpstreamResult:
    """A completed (non-streaming) upstream response."""

    status: int
    body: bytes
    headers: dict[str, str]
    provider: str
    model: str


class NoProviderAvailable(Exception):
    """Raised when every candidate provider is cooling down or out of quota."""

    def __init__(self, reasons: list[str]):
        self.reasons = reasons
        super().__init__("; ".join(reasons) or "no providers configured")


@dataclass
class _Candidate:
    provider: ProviderConfig
    model: str


class Router:
    """Pick a provider per request, fail over on 429/5xx, track quotas."""

    def __init__(self, config: RouterConfig, opener: Callable | None = None):
        self.config = config
        self._opener = opener or urllib.request.urlopen
        self._lock = threading.Lock()
        self._states: dict[str, ProviderState] = {
            p.name: ProviderState() for p in config.providers
        }
        self._rr_index = 0

    # -- model resolution -------------------------------------------------

    def _candidates(self, requested_model: str) -> list[_Candidate]:
        """Map a requested model name to ordered (provider, model) pairs.

        Supported forms:
        - ``auto``            -> any provider, its default model
        - ``free:<tag>``      -> providers carrying <tag> (fast/smart/code)
        - ``<provider>:<model>`` -> that provider with that exact model
        - ``<model>``         -> providers that list that model
        """
        providers = self.config.providers
        if requested_model == "auto":
            pairs = [_Candidate(p, p.default_model) for p in providers if p.default_model]
        elif requested_model.startswith("free:"):
            tag = requested_model.split(":", 1)[1]
            pairs = [
                _Candidate(p, p.default_model)
                for p in providers
                if tag in p.tags and p.default_model
            ]
        elif ":" in requested_model and requested_model.split(":", 1)[0] in {
            p.name for p in providers
        }:
            name, model = requested_model.split(":", 1)
            pairs = [_Candidate(p, model) for p in providers if p.name == name]
        else:
            pairs = [
                _Candidate(p, requested_model)
                for p in providers
                if requested_model in p.models
            ]
        return self._order(pairs)

    def _order(self, pairs: list[_Candidate]) -> list[_Candidate]:
        strategy = self.config.strategy
        if strategy == "least_used":
            def used_ratio(c: _Candidate) -> float:
                state = self._states[c.provider.name]
                limit = c.provider.daily_request_limit
                return state.requests_today / limit if limit else float(state.requests_today)

            return sorted(pairs, key=lambda c: (used_ratio(c), c.provider.priority))
        ordered = sorted(pairs, key=lambda c: c.provider.priority)
        if strategy == "round_robin" and ordered:
            with self._lock:
                start = self._rr_index % len(ordered)
                self._rr_index += 1
            ordered = ordered[start:] + ordered[:start]
        return ordered

    # -- availability ------------------------------------------------------

    def _skip_reason(self, provider: ProviderConfig, now: float) -> str | None:
        """Return why a provider cannot serve now, or None if it can."""
        if not provider.api_key:
            return f"{provider.name}: no API key in environment"
        state = self._states[provider.name]
        state.roll_day(date.today().isoformat())
        if state.cooldown_until > now:
            return f"{provider.name}: cooling down for {state.cooldown_until - now:.0f}s"
        if (
            provider.daily_request_limit is not None
            and state.requests_today >= provider.daily_request_limit
        ):
            return f"{provider.name}: daily request quota exhausted"
        if (
            provider.daily_token_limit is not None
            and state.tokens_today >= provider.daily_token_limit
        ):
            return f"{provider.name}: daily token quota exhausted"
        return None

    def _record_success(self, provider: ProviderConfig, tokens: int) -> None:
        with self._lock:
            state = self._states[provider.name]
            state.roll_day(date.today().isoformat())
            state.requests_today += 1
            state.tokens_today += max(tokens, 0)
            state.successes += 1
            state.last_error = ""

    def _record_failure(self, provider: ProviderConfig, error: str, cooldown: float) -> None:
        with self._lock:
            state = self._states[provider.name]
            state.failures += 1
            state.last_error = error
            state.cooldown_until = max(state.cooldown_until, time.time() + cooldown)

    # -- upstream calls ----------------------------------------------------

    def _build_request(
        self, provider: ProviderConfig, payload: dict[str, Any]
    ) -> urllib.request.Request:
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {provider.api_key}",
            **provider.extra_headers,
        }
        return urllib.request.Request(
            f"{provider.base_url}/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )

    @staticmethod
    def _retry_after(headers: Any, default: float) -> float:
        try:
            value = headers.get("Retry-After") if headers else None
            return float(value) if value else default
        except (TypeError, ValueError):
            return default

    @staticmethod
    def _usage_tokens(body: bytes) -> int:
        try:
            usage = json.loads(body).get("usage") or {}
            return int(usage.get("total_tokens") or 0)
        except (ValueError, AttributeError, TypeError):
            return 0

    def chat(self, payload: dict[str, Any]) -> UpstreamResult:
        """Non-streaming chat completion with failover across providers."""
        requested = str(payload.get("model") or "auto")
        reasons: list[str] = []
        for cand in self._candidates(requested):
            provider = cand.provider
            reason = self._skip_reason(provider, time.time())
            if reason:
                reasons.append(reason)
                continue
            body_payload = {**payload, "model": cand.model, "stream": False}
            try:
                with self._opener(
                    self._build_request(provider, body_payload),
                    timeout=provider.timeout_seconds,
                ) as resp:
                    body = resp.read()
                    status, headers = resp.status, dict(resp.headers)
            except urllib.error.HTTPError as exc:
                body, status, headers = exc.read(), exc.code, dict(exc.headers or {})
                if status in FAILOVER_STATUSES:
                    cooldown = self._retry_after(headers, provider.cooldown_seconds)
                    self._record_failure(provider, f"HTTP {status}", cooldown)
                    reasons.append(f"{provider.name}: HTTP {status}")
                    continue
                # Client error (bad request etc.): failover won't help.
                return UpstreamResult(status, body, headers, provider.name, cand.model)
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                self._record_failure(provider, str(exc), provider.cooldown_seconds)
                reasons.append(f"{provider.name}: {exc}")
                continue
            self._record_success(provider, self._usage_tokens(body))
            return UpstreamResult(status, body, headers, provider.name, cand.model)
        raise NoProviderAvailable(reasons or [f"no provider serves model {requested!r}"])

    def chat_stream(
        self, payload: dict[str, Any]
    ) -> tuple[str, str, Iterator[bytes]]:
        """Streaming chat completion. Returns (provider, model, chunk iterator).

        Failover happens only before the first byte is streamed; once chunks
        flow, errors propagate to the client (there is no safe way to replay
        a half-sent stream from another provider).
        """
        requested = str(payload.get("model") or "auto")
        reasons: list[str] = []
        for cand in self._candidates(requested):
            provider = cand.provider
            reason = self._skip_reason(provider, time.time())
            if reason:
                reasons.append(reason)
                continue
            body_payload = {**payload, "model": cand.model, "stream": True}
            try:
                resp = self._opener(
                    self._build_request(provider, body_payload),
                    timeout=provider.timeout_seconds,
                )
            except urllib.error.HTTPError as exc:
                exc.read()
                if exc.code in FAILOVER_STATUSES:
                    cooldown = self._retry_after(exc.headers, provider.cooldown_seconds)
                    self._record_failure(provider, f"HTTP {exc.code}", cooldown)
                    reasons.append(f"{provider.name}: HTTP {exc.code}")
                    continue
                raise
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                self._record_failure(provider, str(exc), provider.cooldown_seconds)
                reasons.append(f"{provider.name}: {exc}")
                continue

            def chunks() -> Iterator[bytes]:
                tokens = 0
                try:
                    while True:
                        chunk = resp.read(8192)
                        if not chunk:
                            break
                        tokens = max(tokens, self._stream_usage_tokens(chunk))
                        yield chunk
                finally:
                    resp.close()
                    self._record_success(provider, tokens)

            return provider.name, cand.model, chunks()
        raise NoProviderAvailable(reasons or [f"no provider serves model {requested!r}"])

    @staticmethod
    def _stream_usage_tokens(chunk: bytes) -> int:
        """Best-effort usage extraction from an SSE chunk."""
        tokens = 0
        for line in chunk.splitlines():
            if line.startswith(b"data:") and b'"usage"' in line:
                try:
                    usage = json.loads(line[5:]).get("usage") or {}
                    tokens = max(tokens, int(usage.get("total_tokens") or 0))
                except (ValueError, AttributeError, TypeError):
                    pass
        return tokens

    # -- introspection ------------------------------------------------------

    def models(self) -> list[dict[str, Any]]:
        """Aggregated model list: aliases first, then every provider model."""
        now = int(time.time())
        out: list[dict[str, Any]] = [
            {"id": "auto", "object": "model", "created": now, "owned_by": "freeroute"}
        ]
        tags = sorted({tag for p in self.config.providers for tag in p.tags})
        out += [
            {"id": f"free:{tag}", "object": "model", "created": now, "owned_by": "freeroute"}
            for tag in tags
        ]
        seen: set[str] = set()
        for provider in self.config.providers:
            for model in provider.models:
                if model not in seen:
                    seen.add(model)
                    out.append(
                        {
                            "id": model,
                            "object": "model",
                            "created": now,
                            "owned_by": provider.name,
                        }
                    )
        return out

    def stats(self) -> dict[str, Any]:
        """Per-provider usage and cooldown state for GET /stats."""
        now = time.time()
        providers = {}
        for provider in self.config.providers:
            state = self._states[provider.name]
            state.roll_day(date.today().isoformat())
            providers[provider.name] = {
                "has_key": bool(provider.api_key),
                "priority": provider.priority,
                "models": provider.models,
                "requests_today": state.requests_today,
                "daily_request_limit": provider.daily_request_limit,
                "tokens_today": state.tokens_today,
                "daily_token_limit": provider.daily_token_limit,
                "successes": state.successes,
                "failures": state.failures,
                "cooldown_remaining_seconds": max(0, round(state.cooldown_until - now, 1)),
                "last_error": state.last_error,
            }
        return {"strategy": self.config.strategy, "providers": providers}
