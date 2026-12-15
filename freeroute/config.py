"""Configuration loading.

Config is a JSON file (see ``config.example.json``). API keys are never
read from the config file itself: each provider names an environment
variable (``api_key_env``) and the key is taken from the process
environment at startup, so config files are safe to commit and share.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .providers import PRESETS


@dataclass
class ProviderConfig:
    """One upstream provider, ready to route to."""

    name: str
    base_url: str
    api_key: str = ""
    models: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    priority: int = 100
    daily_request_limit: int | None = None
    daily_token_limit: int | None = None
    cooldown_seconds: float = 60.0
    timeout_seconds: float = 120.0
    extra_headers: dict[str, str] = field(default_factory=dict)

    @property
    def default_model(self) -> str | None:
        return self.models[0] if self.models else None


@dataclass
class RouterConfig:
    """Whole-router configuration."""

    host: str = "127.0.0.1"
    port: int = 8787
    strategy: str = "priority"  # priority | round_robin | least_used
    server_api_key: str = ""  # optional Bearer token clients must present
    providers: list[ProviderConfig] = field(default_factory=list)


def _provider_from_entry(entry: dict[str, Any]) -> ProviderConfig:
    """Build a ProviderConfig from one JSON entry, applying preset defaults."""
    if not isinstance(entry, dict):
        raise ValueError(f"provider entry must be an object, got {type(entry).__name__}")
    preset_name = entry.get("preset") or entry.get("name")
    preset = PRESETS.get(preset_name) if preset_name else None
    if preset is None and "base_url" not in entry:
        known = ", ".join(sorted(PRESETS))
        raise ValueError(
            f"unknown provider {preset_name!r}: use a preset ({known}) "
            "or give an explicit base_url for a custom provider"
        )
    name = entry.get("name") or (preset.name if preset else "custom")
    base_url = (entry.get("base_url") or (preset.base_url if preset else "")).rstrip("/")
    api_key_env = entry.get("api_key_env") or (preset.api_key_env if preset else "")
    api_key = os.environ.get(api_key_env, "") if api_key_env else ""
    models = entry.get("models") or (list(preset.default_models) if preset else [])
    tags = entry.get("tags") or (list(preset.tags) if preset else [])
    return ProviderConfig(
        name=name,
        base_url=base_url,
        api_key=api_key,
        models=list(models),
        tags=list(tags),
        priority=int(entry.get("priority", 100)),
        daily_request_limit=entry.get("daily_request_limit"),
        daily_token_limit=entry.get("daily_token_limit"),
        cooldown_seconds=float(entry.get("cooldown_seconds", 60)),
        timeout_seconds=float(entry.get("timeout_seconds", 120)),
        extra_headers=dict(entry.get("extra_headers") or {}),
    )


def load_config(path: str | Path | None = None) -> RouterConfig:
    """Load config from ``path``; without a file, enable every preset.

    With no config file the router enables all no-card presets and picks up
    whichever API keys are present in the environment, so
    ``NVIDIA_API_KEY=... python -m freeroute`` just works.
    """
    if path is None:
        providers = [
            _provider_from_entry({"preset": name, "priority": (i + 1) * 10})
            for i, name in enumerate(PRESETS)
            if PRESETS[name].card_required is not True
            and "{account_id}" not in PRESETS[name].base_url
        ]
        return RouterConfig(
            host=os.environ.get("FREEROUTE_HOST", "127.0.0.1"),
            port=int(os.environ.get("FREEROUTE_PORT", "8787")),
            server_api_key=os.environ.get("FREEROUTE_API_KEY", ""),
            providers=providers,
        )

    data = json.loads(Path(path).read_text(encoding="utf-8"))
    server = data.get("server", {})
    server_key_env = server.get("api_key_env", "FREEROUTE_API_KEY")
    providers = [_provider_from_entry(e) for e in data.get("providers", [])]
    if not providers:
        raise ValueError(f"{path}: no providers configured")
    return RouterConfig(
        host=server.get("host", "127.0.0.1"),
        port=int(server.get("port", 8787)),
        strategy=data.get("strategy", "priority"),
        server_api_key=os.environ.get(server_key_env, "") if server_key_env else "",
        providers=providers,
    )
