"""CLI entry point: ``python -m freeroute [--config config.json]``."""

from __future__ import annotations

import argparse
import sys

from .config import load_config
from .server import serve


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="freeroute",
        description="Quota-aware router across free LLM API tiers. "
        "Zero dependencies; keys come from environment variables.",
    )
    parser.add_argument("--config", help="path to config JSON (default: all no-card presets)")
    parser.add_argument("--host", help="override listen host")
    parser.add_argument("--port", type=int, help="override listen port")
    args = parser.parse_args(argv)
    try:
        config = load_config(args.config)
    except (OSError, ValueError) as exc:
        print(f"config error: {exc}", file=sys.stderr)
        return 2
    if args.host:
        config.host = args.host
    if args.port:
        config.port = args.port
    serve(config)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
