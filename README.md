# FreeRoute LLM

**One OpenAI-compatible endpoint that routes across free LLM API tiers — quota-aware, automatic failover, zero dependencies.**

[中文简介](README.zh-CN.md)

Free tiers are generous but fragmented: each provider gives you a slice,
rate-limits you at a different moment, and goes down at the worst time.
FreeRoute pools the slices. Point your existing OpenAI client at it, ask
for `model="auto"`, and it picks a provider that still has quota, fails
over on 429/5xx, cools down unhealthy providers, and tracks daily usage
so exhausted free tiers are skipped instead of erroring.

- **Zero dependencies** — Python 3.10+ standard library only. No `pip install`.
- **No-card first** — presets only include genuinely free tiers that don't
  require a credit card (card-required trials are marked and excluded by default).
- **Quota-aware** — per-provider daily request/token counters; exhausted
  providers are skipped before the call, not after a 429.
- **Failover + cooldown** — 429/5xx/timeouts move to the next provider and
  park the failing one (honoring `Retry-After`).
- **Aliases** — `auto`, `free:fast`, `free:smart`, `free:code`, or a concrete model id.
- **Streaming** pass-through, aggregated `/v1/models`, `/health`, `/stats`.

## Quick start (1 minute)

```bash
git clone https://github.com/nonolvlyra/freeroute-llm.git && cd freeroute-llm

# 1. Get a free key from any provider below and export it
export GROQ_API_KEY="..."        # and/or NVIDIA_API_KEY, MISTRAL_API_KEY, ...

# 2. Run (no install step)
python -m freeroute

# 3. Call it like OpenAI
curl http://127.0.0.1:8787/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{"model":"auto","messages":[{"role":"user","content":"Say hi in one word."}]}'
```

With the official SDK: `OpenAI(base_url="http://127.0.0.1:8787/v1", api_key="anything")`.
More examples in [`examples/`](examples/).

## Configuration

Without a config file, all no-card presets are enabled and whichever keys
exist in the environment are used. For control over order, quotas and
strategy, copy [`config.example.json`](config.example.json) to `config.json`:

```bash
cp config.example.json config.json
python -m freeroute --config config.json
```

Keys are **only** read from environment variables (`api_key_env` names the
variable), never from the config file — so `config.json` is safe to share.
Strategies: `priority` (default), `round_robin`, `least_used`.
Set `FREEROUTE_API_KEY` to require a Bearer token from your clients.

## Providers

Free-tier terms change often; `last_verified` in
[`freeroute/providers.py`](freeroute/providers.py) records when each row
was last checked against the provider's own pages. Corrections welcome —
that's the most useful contribution you can make.

| Provider | Free tier | Card required | Rate limit (free) | Key env var |
|---|---|---|---|---|
| NVIDIA NIM | Developer program, hosted endpoints | No (SMS may be required) | ~40 req/min most models | `NVIDIA_API_KEY` |
| Mistral | Free mode / Experiment, monthly usage included | No (phone verify) | Per-org, see console | `MISTRAL_API_KEY` |
| Groq | Free tier, per-model limits | No | Per-model, see console | `GROQ_API_KEY` |
| Google Gemini | AI Studio free tier | No | Varies by model | `GEMINI_API_KEY` |
| OpenRouter | `:free` models | No | 20/min, 50/day before $10 credit | `OPENROUTER_API_KEY` |
| SambaNova | Free while no payment method linked | No | 20 req/day, 200k tok/day per model | `SAMBANOVA_API_KEY` |
| Cloudflare Workers AI | Free allocation | No | 10,000 neurons/day | `CLOUDFLARE_API_KEY` |
| Cerebras | $5 trial credit, 30 days | **Yes** — excluded by default | Trial: 5/min, 1M tok/day | `CEREBRAS_API_KEY` |

Any other OpenAI-compatible endpoint can be added as a custom provider in
config (see the example).

## How it works

```
your app ──▶ FreeRoute ──▶ Groq        (priority 10, quota left? ──▶ call)
                │    └────▶ NVIDIA      (429? cool down, try next)
                │    └────▶ Mistral     (quota exhausted? skipped)
                └─ /stats shows usage + cooldowns per provider
```

`freeroute/router.py` holds the routing core (candidate resolution,
quota/cooldown state, failover), `freeroute/providers.py` the presets,
`freeroute/server.py` a thin `http.server` front end. Responses carry
`X-FreeRoute-Provider` / `X-FreeRoute-Model` headers so you can see who
actually answered.

## FAQ

**Why only no-card free tiers?**
Because "free trial that needs your card" is how surprise bills happen.
If a provider requires a payment method, it's marked `card_required` and
left out of the default config. You can still enable it explicitly.

**Is this against providers' terms?**
FreeRoute calls each provider with *your* key, at *your* rate, through
their official API. It doesn't pool other people's keys, rotate accounts,
or evade limits — when a quota is exhausted it stops using that provider
for the day. Some free tiers restrict use to prototyping/evaluation
(e.g. NVIDIA's trial terms) or may train on inputs unless you opt out
(e.g. Mistral free mode): read each provider's terms and don't send
secrets to free tiers.

**How is this different from LiteLLM?**
LiteLLM is a full-featured gateway for paid providers: 100+ integrations,
spend tracking, virtual keys. FreeRoute is the opposite end — a single
zero-dependency file-set you can read in an afternoon, focused only on
squeezing free tiers safely. If you outgrow it, LiteLLM is the upgrade path.

**Where do my keys live?**
In your environment variables. They are never written to disk, logged, or
sent anywhere except the provider they belong to.

**What happens when everything is exhausted?**
You get a `503` with a per-provider explanation (cooling down / quota
exhausted / no key), and `/stats` shows exactly where each provider stands.

## Development

```bash
python -m unittest discover -s tests -v   # mock upstreams, no keys needed
```

## License

MIT
