"""Unit tests for FakeProvider and GeminiProvider error/retry/usage handling."""

from types import SimpleNamespace

import pytest
from promptstudio.providers.base import (
    ModelRequest,
    ProviderConfigError,
    ProviderMalformedOutputError,
    ProviderTimeoutError,
)
from promptstudio.providers.fake import FakeProvider
from promptstudio.providers.gemini import GeminiProvider


@pytest.mark.asyncio
async def test_fake_provider_marks_is_fake_and_streams():
    provider = FakeProvider()
    req = ModelRequest(model_id="gemini-3.8-flash", user_prompt="Hello world")

    resp = await provider.generate(req)
    assert resp.is_fake is True
    assert resp.provider == "fake"
    assert resp.usage.input_tokens and resp.usage.input_tokens > 0
    assert resp.usage.output_tokens and resp.usage.output_tokens > 0
    assert resp.usage.estimated_cost_usd is not None

    chunks = []
    final_resp = None
    async for ch in provider.stream(req):
        if ch.delta_text:
            chunks.append(ch.delta_text)
        if ch.done:
            final_resp = ch.response
    assert final_resp is not None
    assert "".join(chunks) == final_resp.text
    assert final_resp.is_fake is True


def test_gemini_provider_requires_api_key():
    with pytest.raises(ProviderConfigError):
        GeminiProvider(api_key=None)
    with pytest.raises(ProviderConfigError):
        GeminiProvider(api_key="   ")


@pytest.mark.asyncio
async def test_gemini_provider_retries_transient_error_and_extracts_usage():
    calls = {"n": 0}

    async def fake_generate_content(**kwargs):
        calls["n"] += 1
        if calls["n"] < 2:
            raise TimeoutError("transient timeout")
        part = SimpleNamespace(text="Final real text", thought=False)
        thought_part = SimpleNamespace(text="Internal step", thought=True)
        cand = SimpleNamespace(
            finish_reason="STOP",
            content=SimpleNamespace(parts=[thought_part, part]),
        )
        usage = SimpleNamespace(
            prompt_token_count=100,
            candidates_token_count=20,
            thoughts_token_count=10,
            cached_content_token_count=0,
            total_token_count=130,
        )
        return SimpleNamespace(candidates=[cand], usage_metadata=usage, text="Final real text")

    provider = GeminiProvider(api_key="test-key-not-used", max_retries=2, base_backoff_s=0.01)
    setattr(
        provider,
        "_client",
        SimpleNamespace(aio=SimpleNamespace(models=SimpleNamespace(generate_content=fake_generate_content))),
    )

    resp = await provider.generate(ModelRequest(model_id="gemini-3.8-flash", user_prompt="Hi"))
    assert calls["n"] == 2
    assert resp.is_fake is False
    assert resp.text == "Final real text"
    assert resp.thinking_text == "Internal step"
    assert resp.usage.input_tokens == 100
    assert resp.usage.output_tokens == 20
    assert resp.usage.thinking_tokens == 10
    assert resp.usage.total_tokens == 130
    assert resp.usage.estimated_cost_usd is not None


@pytest.mark.asyncio
async def test_gemini_provider_raises_on_empty_response():
    async def empty_gen(**kwargs):
        return SimpleNamespace(candidates=[], usage_metadata=None, text="")

    provider = GeminiProvider(api_key="test-key", max_retries=0)
    setattr(
        provider,
        "_client",
        SimpleNamespace(aio=SimpleNamespace(models=SimpleNamespace(generate_content=empty_gen))),
    )

    with pytest.raises(ProviderMalformedOutputError):
        await provider.generate(ModelRequest(model_id="gemini-3.8-flash", user_prompt="Hi"))


@pytest.mark.asyncio
async def test_gemini_provider_timeout_exhausted():
    async def always_timeout(**kwargs):
        raise TimeoutError("timed out")

    provider = GeminiProvider(api_key="test-key", max_retries=1, base_backoff_s=0.01)
    setattr(
        provider,
        "_client",
        SimpleNamespace(aio=SimpleNamespace(models=SimpleNamespace(generate_content=always_timeout))),
    )

    with pytest.raises(ProviderTimeoutError):
        await provider.generate(ModelRequest(model_id="gemini-3.8-flash", user_prompt="Hi"))


def test_gemini_retry_delay_parses_rate_limit_hint():
    from promptstudio.providers.gemini import _compute_retry_delay_s

    d = _compute_retry_delay_s(
        attempt=0,
        kind="rate_limit",
        exc=RuntimeError("429 RESOURCE_EXHAUSTED. Please retry in 18.5s."),
        base_backoff_s=0.8,
        max_backoff_s=8.0,
    )
    assert 19.5 <= d <= 65.0
