"""Unit tests for configuration, pricing, and unknown cost handling."""

from promptstudio.core.config import Settings, compute_cost_usd, load_pricing


def test_pricing_loads_known_models():
    pricing = load_pricing()
    assert "gemini-3.8-flash" in pricing
    assert pricing["gemini-3.8-flash"].input_per_1m == 0.75
    assert pricing["gemini-3.8-flash"].output_per_1m == 3.75


def test_compute_cost_usd_known_and_unknown_models():
    # 1,000,000 input + 1,000,000 output on gemini-3.8-flash => $0.75 + $3.75 = $4.50
    cost = compute_cost_usd("gemini-3.8-flash", input_tokens=1_000_000, output_tokens=1_000_000)
    assert cost == 4.50

    # Unknown model must return None (never guessed)
    assert compute_cost_usd("unlisted-model-xyz", input_tokens=100, output_tokens=100) is None

    # Missing token counts must return None
    assert compute_cost_usd("gemini-3.8-flash", input_tokens=None, output_tokens=100) is None
    assert compute_cost_usd("gemini-3.8-flash", input_tokens=100, output_tokens=None) is None


def test_settings_defaults_bind_localhost():
    cfg = Settings(_env_file=None)
    assert cfg.host == "127.0.0.1"
    assert cfg.port == 8110
    assert cfg.enable_fake_provider is False
