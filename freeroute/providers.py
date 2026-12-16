"""Built-in provider presets.

Only public information lives here: base URLs, the environment variable a
key is read from, and a short note about each provider's free tier.
Free-tier numbers change often, so every preset carries ``last_verified``
(the date a human last checked the provider's own pages, or ``None`` when
nobody has) and unknown figures are written as ``"unknown"`` instead of
being guessed.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class ProviderPreset:
    """Static description of one upstream provider."""

    name: str
    base_url: str
    api_key_env: str
    default_models: tuple[str, ...]
    tags: tuple[str, ...] = ()
    free_tier: str = "unknown"
    card_required: bool | None = None  # None = unknown
    rate_limit: str = "unknown"
    last_verified: str | None = None
    notes: str = ""
    extra_headers: dict[str, str] = field(default_factory=dict)


PRESETS: dict[str, ProviderPreset] = {
    "nvidia": ProviderPreset(
        name="nvidia",
        base_url="https://integrate.api.nvidia.com/v1",
        api_key_env="NVIDIA_API_KEY",
        default_models=("meta/llama-3.3-70b-instruct",),
        tags=("smart",),
        free_tier="Free developer program access to hosted NIM endpoints",
        card_required=False,
        rate_limit="~40 requests/minute for most models (per-account limit shown in console)",
        last_verified="2026-12-16",
        notes="Trial terms limit use to prototyping/evaluation; prompts may be recorded. "
        "New accounts may need SMS phone verification.",
    ),
    "mistral": ProviderPreset(
        name="mistral",
        base_url="https://api.mistral.ai/v1",
        api_key_env="MISTRAL_API_KEY",
        default_models=("mistral-small-latest",),
        tags=("smart", "code"),
        free_tier="No free API tier: API use requires pay-as-you-go with a card "
        "and at least $10 of prepaid credits (verified in a new Free-plan account)",
        card_required=True,
        rate_limit="unknown (shown per-organization in the console Limits page)",
        last_verified="2026-12-16",
        notes="The Free plan's included credits apply to Mistral's web product, "
        "not the API: a new account's key lists models but chat returns "
        "402 billing_no_api_budget_configured until billing is enabled. "
        "Included for completeness but excluded from the default config. "
        "Requests may be used to improve models unless you opt out in "
        "Admin Console > Privacy.",
    ),
    "groq": ProviderPreset(
        name="groq",
        base_url="https://api.groq.com/openai/v1",
        api_key_env="GROQ_API_KEY",
        default_models=("llama-3.3-70b-versatile",),
        tags=("fast",),
        free_tier="Free tier with per-model rate limits",
        card_required=False,
        rate_limit="unknown (per-model limits published in Groq console)",
        last_verified=None,
        notes="Very fast inference; good first hop for latency-sensitive calls.",
    ),
    "gemini": ProviderPreset(
        name="gemini",
        base_url="https://generativelanguage.googleapis.com/v1beta/openai",
        api_key_env="GEMINI_API_KEY",
        default_models=("gemini-2.5-flash",),
        tags=("smart", "fast"),
        free_tier="Free tier via Google AI Studio (OpenAI-compatible endpoint)",
        card_required=False,
        rate_limit="unknown (varies by model; see AI Studio quota page)",
        last_verified=None,
        notes="Get a key from Google AI Studio. Free-tier data handling differs from paid.",
    ),
    "openrouter": ProviderPreset(
        name="openrouter",
        base_url="https://openrouter.ai/api/v1",
        api_key_env="OPENROUTER_API_KEY",
        default_models=("openrouter/free",),
        tags=("smart",),
        free_tier="Models with a :free suffix cost nothing within rate limits",
        card_required=False,
        rate_limit="20 requests/minute; 50 requests/day until $10 of credit purchased",
        last_verified="2026-12-16",
        notes="Use any model id ending in :free, or openrouter/free to let it pick.",
    ),
    "sambanova": ProviderPreset(
        name="sambanova",
        base_url="https://api.sambanova.ai/v1",
        api_key_env="SAMBANOVA_API_KEY",
        default_models=("Meta-Llama-3.3-70B-Instruct",),
        tags=("fast",),
        free_tier="Free tier while no payment method is linked",
        card_required=False,
        rate_limit="20 requests/day and 200,000 tokens/day per model",
        last_verified="2026-12-16",
        notes="Tiny daily quota: best as a speed-test or last-resort hop, not a workhorse.",
    ),
    "cerebras": ProviderPreset(
        name="cerebras",
        base_url="https://api.cerebras.ai/v1",
        api_key_env="CEREBRAS_API_KEY",
        default_models=("gpt-oss-120b",),
        tags=("fast",),
        free_tier="No permanent free tier: $5 trial credit for 30 days after adding a payment method",
        card_required=True,
        rate_limit="Trial: 5 requests/minute and 1M tokens/day on gpt-oss-120b",
        last_verified="2026-12-16",
        notes="Included for completeness but excluded from the default config because "
        "it requires a card, which this project tries to avoid.",
    ),
    "cloudflare": ProviderPreset(
        name="cloudflare",
        # Replace {account_id} with your Cloudflare account id in config.
        base_url="https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/v1",
        api_key_env="CLOUDFLARE_API_KEY",
        default_models=("@cf/meta/llama-3.3-70b-instruct-fp8-fast",),
        tags=("fast",),
        free_tier="Workers AI free allocation",
        card_required=False,
        rate_limit="10,000 neurons/day on the free plan",
        last_verified="2026-12-16",
        notes="Set base_url in config with your real account id; the key is a "
        "Cloudflare API token with Workers AI permission.",
    ),
}
