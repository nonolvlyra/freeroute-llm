#!/usr/bin/env bash
# Start the router first:  GROQ_API_KEY=... python -m freeroute
set -euo pipefail
BASE="${FREEROUTE_BASE:-http://127.0.0.1:8787}"

curl -s "$BASE/health"; echo
curl -s "$BASE/v1/models"; echo

# model=auto lets the router pick; try free:fast or a concrete model too.
curl -s "$BASE/v1/chat/completions" \
  -H "Content-Type: application/json" \
  -d '{"model":"auto","messages":[{"role":"user","content":"Say hi in one word."}]}'
echo

# Streaming:
curl -s -N "$BASE/v1/chat/completions" \
  -H "Content-Type: application/json" \
  -d '{"model":"free:fast","stream":true,"messages":[{"role":"user","content":"Count to 5."}]}'
