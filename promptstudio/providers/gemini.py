"""Official Google GenAI (Gemini) provider implementation."""

import asyncio
import random
import re
import time
from typing import Any, AsyncIterator, Dict, Optional, Tuple

from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from promptstudio.core.config import compute_cost_usd
from promptstudio.providers.base import (
    ModelProvider,
    ModelRequest,
    ModelResponse,
    ProviderConfigError,
    ProviderError,
    ProviderMalformedOutputError,
    ProviderTimeoutError,
    RateLimitError,
    StreamChunk,
    UsageStats,
)


def _is_retryable_exception(exc: Exception) -> Tuple[bool, str]:
    if isinstance(exc, (asyncio.TimeoutError, TimeoutError)):
        return True, "timeout"
    if isinstance(exc, genai_errors.APIError):
        code = getattr(exc, "code", None)
        if code == 429:
            return True, "rate_limit"
        if code in (500, 502, 503, 504):
            return True, "server_error"
        return False, "api_error"
    msg = str(exc).lower()
    if "429" in msg or "resource_exhausted" in msg or "rate limit" in msg:
        return True, "rate_limit"
    if "503" in msg or "unavailable" in msg or "timed out" in msg or "connection" in msg:
        return True, "transient"
    return False, "unknown"


_RETRY_AFTER_RE = re.compile(r"(?:retry\s+in\s+|retryDelay['\":\s]+)(\d+(?:\.\d+)?)s", re.IGNORECASE)


def _compute_retry_delay_s(
    *,
    attempt: int,
    kind: str,
    exc: Exception,
    base_backoff_s: float,
    max_backoff_s: float,
) -> float:
    delay = min(max_backoff_s, base_backoff_s * (2**attempt))
    delay += random.uniform(0.0, 0.25 * delay)
    if kind == "rate_limit":
        m = _RETRY_AFTER_RE.search(str(exc))
        if m:
            hinted = float(m.group(1))
            delay = max(delay, min(65.0, hinted + 1.0))
    return delay


def _extract_text_and_thinking(response: Any) -> Tuple[str, str, Optional[str]]:
    text_parts: list[str] = []
    thinking_parts: list[str] = []
    finish_reason: Optional[str] = None

    candidates = getattr(response, "candidates", None) or []
    if candidates:
        cand = candidates[0]
        fr = getattr(cand, "finish_reason", None)
        finish_reason = str(fr) if fr is not None else None
        content = getattr(cand, "content", None)
        parts = getattr(content, "parts", None) or []
        for part in parts:
            part_text = getattr(part, "text", None)
            if not part_text:
                continue
            if getattr(part, "thought", False):
                thinking_parts.append(part_text)
            else:
                text_parts.append(part_text)

    if not text_parts:
        fallback = getattr(response, "text", None)
        if isinstance(fallback, str):
            text_parts.append(fallback)

    return "".join(text_parts), "".join(thinking_parts), finish_reason


def _extract_usage(model_id: str, usage_meta: Any) -> UsageStats:
    if usage_meta is None:
        return UsageStats()
    input_tokens = getattr(usage_meta, "prompt_token_count", None)
    output_tokens = getattr(usage_meta, "candidates_token_count", None)
    thinking_tokens = getattr(usage_meta, "thoughts_token_count", None)
    cached_tokens = getattr(usage_meta, "cached_content_token_count", None)
    total_tokens = getattr(usage_meta, "total_token_count", None)
    # Gemini bills thinking tokens as part of output tokens
    billable_output = (output_tokens or 0) + (thinking_tokens or 0) if output_tokens is not None else None
    cost = compute_cost_usd(
        model_id=model_id,
        input_tokens=input_tokens,
        output_tokens=billable_output,
        cached_tokens=cached_tokens,
    )
    return UsageStats(
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        thinking_tokens=thinking_tokens,
        cached_tokens=cached_tokens,
        total_tokens=total_tokens,
        estimated_cost_usd=cost,
    )


class GeminiProvider(ModelProvider):
    provider_name = "gemini"
    is_fake = False

    def __init__(
        self,
        api_key: Optional[str],
        max_retries: int = 3,
        base_backoff_s: float = 0.8,
        max_backoff_s: float = 8.0,
    ) -> None:
        if not api_key or not api_key.strip():
            raise ProviderConfigError(
                "GEMINI_API_KEY is not configured. Add it to .env to run real Gemini calls."
            )
        self._client = genai.Client(api_key=api_key.strip())
        self._max_retries = max_retries
        self._base_backoff_s = base_backoff_s
        self._max_backoff_s = max_backoff_s

    def _build_config(self, request: ModelRequest) -> types.GenerateContentConfig:
        kwargs: Dict[str, Any] = {}
        if request.system_prompt.strip():
            kwargs["system_instruction"] = request.system_prompt
        if request.temperature is not None:
            kwargs["temperature"] = request.temperature
        if request.max_output_tokens is not None:
            kwargs["max_output_tokens"] = request.max_output_tokens
        if request.response_schema is not None:
            kwargs["response_mime_type"] = "application/json"
            kwargs["response_json_schema"] = request.response_schema
        if request.thinking_level:
            level = types.ThinkingLevel(request.thinking_level.upper())
            kwargs["thinking_config"] = types.ThinkingConfig(
                thinking_level=level,
                include_thoughts=True,
            )
        return types.GenerateContentConfig(**kwargs)

    async def generate(self, request: ModelRequest) -> ModelResponse:
        config = self._build_config(request)
        last_exc: Optional[Exception] = None

        for attempt in range(self._max_retries + 1):
            start = time.perf_counter()
            try:
                resp = await asyncio.wait_for(
                    self._client.aio.models.generate_content(
                        model=request.model_id,
                        contents=request.user_prompt,
                        config=config,
                    ),
                    timeout=request.timeout_s,
                )
                latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
                text, thinking_text, finish_reason = _extract_text_and_thinking(resp)
                if not text and not thinking_text:
                    raise ProviderMalformedOutputError(
                        f"Model '{request.model_id}' returned an empty response (finish_reason={finish_reason})."
                    )
                usage = _extract_usage(request.model_id, getattr(resp, "usage_metadata", None))
                return ModelResponse(
                    provider=self.provider_name,
                    model_id=request.model_id,
                    text=text,
                    thinking_text=thinking_text,
                    usage=usage,
                    latency_ms=latency_ms,
                    finish_reason=finish_reason,
                    is_fake=False,
                )
            except ProviderMalformedOutputError:
                raise
            except Exception as exc:
                last_exc = exc
                retryable, kind = _is_retryable_exception(exc)
                if not retryable or attempt >= self._max_retries:
                    if kind == "timeout":
                        raise ProviderTimeoutError(
                            f"Gemini request timed out after {request.timeout_s}s."
                        ) from exc
                    if kind == "rate_limit":
                        raise RateLimitError(f"Gemini rate limit exceeded: {exc}") from exc
                    raise ProviderError(f"Gemini request failed: {exc}") from exc

                delay = _compute_retry_delay_s(
                    attempt=attempt,
                    kind=kind,
                    exc=exc,
                    base_backoff_s=self._base_backoff_s,
                    max_backoff_s=self._max_backoff_s,
                )
                await asyncio.sleep(delay)

        raise ProviderError(f"Gemini request failed after retries: {last_exc}")

    async def stream(self, request: ModelRequest) -> AsyncIterator[StreamChunk]:
        config = self._build_config(request)
        last_exc: Optional[Exception] = None

        for attempt in range(self._max_retries + 1):
            start = time.perf_counter()
            emitted_any = False
            text_chunks: list[str] = []
            thinking_chunks: list[str] = []
            final_usage_meta: Any = None
            finish_reason: Optional[str] = None

            try:
                stream_iter = await asyncio.wait_for(
                    self._client.aio.models.generate_content_stream(
                        model=request.model_id,
                        contents=request.user_prompt,
                        config=config,
                    ),
                    timeout=request.timeout_s,
                )
                async for chunk in stream_iter:
                    delta_text, delta_thinking, fr = _extract_text_and_thinking(chunk)
                    if fr is not None:
                        finish_reason = fr
                    if getattr(chunk, "usage_metadata", None) is not None:
                        final_usage_meta = chunk.usage_metadata
                    if delta_text or delta_thinking:
                        emitted_any = True
                        if delta_text:
                            text_chunks.append(delta_text)
                        if delta_thinking:
                            thinking_chunks.append(delta_thinking)
                        yield StreamChunk(delta_text=delta_text, delta_thinking=delta_thinking)

                latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
                full_text = "".join(text_chunks)
                full_thinking = "".join(thinking_chunks)
                if not full_text and not full_thinking:
                    raise ProviderMalformedOutputError(
                        f"Model '{request.model_id}' streamed no content (finish_reason={finish_reason})."
                    )
                usage = _extract_usage(request.model_id, final_usage_meta)
                yield StreamChunk(
                    done=True,
                    response=ModelResponse(
                        provider=self.provider_name,
                        model_id=request.model_id,
                        text=full_text,
                        thinking_text=full_thinking,
                        usage=usage,
                        latency_ms=latency_ms,
                        finish_reason=finish_reason,
                        is_fake=False,
                    ),
                )
                return
            except ProviderMalformedOutputError:
                raise
            except Exception as exc:
                last_exc = exc
                retryable, kind = _is_retryable_exception(exc)
                # Only retry before chunks have been emitted to the client
                if emitted_any or not retryable or attempt >= self._max_retries:
                    if kind == "timeout":
                        raise ProviderTimeoutError(
                            f"Gemini stream timed out after {request.timeout_s}s."
                        ) from exc
                    if kind == "rate_limit":
                        raise RateLimitError(f"Gemini rate limit exceeded: {exc}") from exc
                    raise ProviderError(f"Gemini stream failed: {exc}") from exc

                delay = _compute_retry_delay_s(
                    attempt=attempt,
                    kind=kind,
                    exc=exc,
                    base_backoff_s=self._base_backoff_s,
                    max_backoff_s=self._max_backoff_s,
                )
                await asyncio.sleep(delay)

        raise ProviderError(f"Gemini stream failed after retries: {last_exc}")

    async def count_tokens(
        self,
        model_id: str,
        system_prompt: str,
        user_prompt: str,
    ) -> Optional[int]:
        combined = f"{system_prompt}\n\n{user_prompt}".strip() if system_prompt.strip() else user_prompt
        if not combined:
            return 0
        resp = await asyncio.wait_for(
            self._client.aio.models.count_tokens(model=model_id, contents=combined),
            timeout=15.0,
        )
        return getattr(resp, "total_tokens", None)
