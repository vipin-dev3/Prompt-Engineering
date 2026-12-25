"""Deterministic FakeProvider for automated tests and explicit offline UI testing."""

import asyncio
import json
import re
import time
from typing import AsyncIterator, Callable, Optional

from promptstudio.core.config import compute_cost_usd
from promptstudio.core.templates import extract_variables
from promptstudio.providers.base import (
    ModelProvider,
    ModelRequest,
    ModelResponse,
    StreamChunk,
    UsageStats,
)


def _count_words_plus_punct(text: str) -> int:
    if not text.strip():
        return 0
    return max(1, len(text.split()))


def _fake_optimizer_json(request: ModelRequest) -> Optional[str]:
    """Deterministic schema-compatible responses for offline UI/API tests when no custom responder is given."""
    schema = request.response_schema or {}
    props = schema.get("properties") or {}

    if "analysis" in props and "intent" in props:
        match = re.search(r"<original_prompt>\n(.*?)\n</original_prompt>", request.user_prompt, re.DOTALL)
        orig = match.group(1) if match else request.user_prompt
        filler_hits = re.findall(
            r"\b(?:please|kindly|basically|hey|hi there|um|so like|i hope your day is going well)\b",
            orig,
            re.I,
        )
        vague_hits = re.findall(r"\b(?:etc\.?|nicely|weird fluff|whatever|or not)\b", orig, re.I)
        already_clear = (
            (not filler_hits) and (not vague_hits) and len(orig.split()) <= 30 and "<" in orig and ">" in orig
        )
        return json.dumps(
            {
                "analysis": {
                    "already_clear": already_clear,
                    "filler": list(dict.fromkeys(filler_hits)),
                    "repetition": [],
                    "vague_wording": list(dict.fromkeys(vague_hits)),
                    "contradictions": [],
                    "missing_information": ["Output criteria unspecified"]
                    if len(orig.split()) < 16 and not already_clear
                    else [],
                },
                "intent": {
                    "language": "English",
                    "task": orig.strip().splitlines()[0][:120] if orig.strip() else "Execute task",
                    "inputs": extract_variables(orig),
                    "constraints": [],
                    "output_format": "JSON" if "json" in orig.lower() else "Plain text",
                    "names": [],
                    "numbers": re.findall(r"\b\d+(?:\.\d+)?%?\b", orig),
                    "dates": re.findall(r"\b\d{4}-\d{2}-\d{2}\b", orig),
                    "negations": re.findall(r"\b(?:do not|don't|never|avoid)\b[^.\n]*", orig, re.I),
                    "examples": [],
                    "urls": re.findall(r"https?://[^\s<>\"'`\)\]]+", orig),
                    "variables": extract_variables(orig),
                    "preserved_data_or_code": [],
                },
            }
        )

    if "rewritten_prompt" in props and "clarifying_question" in props:
        try:
            payload = json.loads(request.user_prompt)
            orig = payload.get("original_prompt", "")
        except Exception:
            orig = request.user_prompt
        analysis = payload.get("analysis", {}) if isinstance(locals().get("payload"), dict) else {}
        if analysis.get("already_clear"):
            return json.dumps(
                {
                    "unchanged": True,
                    "rewritten_prompt": orig,
                    "clarifying_question": None,
                    "assumptions": [],
                    "longer_reason": None,
                    "structure_rationale": "Already concise and unambiguous.",
                }
            )
        # Strip conversational filler prefixes while keeping all details/code/variables intact
        cleaned = re.sub(
            r"\b(?:Hi there!?|Hey assistant,?|I hope your day is going well!?|Please kindly|if you don't mind\.?|Basically what I want you to do is|Please|kindly|Um so basically)\s*",
            "",
            orig,
            flags=re.I,
        ).strip()
        return json.dumps(
            {
                "unchanged": False,
                "rewritten_prompt": cleaned or orig,
                "clarifying_question": None,
                "assumptions": [
                    "Preserved all variables, numbers, names, URLs, and code blocks verbatim (FakeProvider)."
                ],
                "longer_reason": None,
                "structure_rationale": "Removed conversational filler while keeping instructions and constraints intact.",
            }
        )

    if "meaning_preserved" in props and "lost_items" in props:
        return json.dumps(
            {
                "meaning_preserved": True,
                "lost_items": [],
                "changed_items": [],
                "added_requirements": [],
                "verdict_summary": "Verified by FakeProvider: all extracted intent items preserved.",
            }
        )
    return None


class FakeProvider(ModelProvider):
    """Test-only deterministic provider. Always sets ``is_fake=True``."""

    provider_name = "fake"
    is_fake = True

    def __init__(
        self,
        responder: Optional[Callable[[ModelRequest], str]] = None,
        chunk_delay_s: float = 0.0,
    ) -> None:
        self._responder = responder
        self._chunk_delay_s = chunk_delay_s

    def _default_reply(self, request: ModelRequest) -> str:
        if self._responder is not None:
            return self._responder(request)
        if request.response_schema is not None:
            opt_json = _fake_optimizer_json(request)
            if opt_json is not None:
                return opt_json
            return '{"status": "fake_response", "note": "Generated by FakeProvider for testing"}'
        return (
            f"[FakeProvider:{request.model_id}] Received {len(request.user_prompt)} chars "
            f"(system={len(request.system_prompt)} chars). Output is deterministic test data."
        )

    async def generate(self, request: ModelRequest) -> ModelResponse:
        start = time.perf_counter()
        if self._chunk_delay_s > 0:
            await asyncio.sleep(self._chunk_delay_s)
        text = self._default_reply(request)
        in_tok = _count_words_plus_punct(request.system_prompt) + _count_words_plus_punct(request.user_prompt)
        out_tok = _count_words_plus_punct(text)
        cost = compute_cost_usd(request.model_id, in_tok, out_tok)
        latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
        return ModelResponse(
            provider=self.provider_name,
            model_id=request.model_id,
            text=text,
            thinking_text="",
            usage=UsageStats(
                input_tokens=in_tok,
                output_tokens=out_tok,
                thinking_tokens=0,
                cached_tokens=0,
                total_tokens=in_tok + out_tok,
                estimated_cost_usd=cost,
            ),
            latency_ms=latency_ms,
            finish_reason="STOP",
            is_fake=True,
        )

    async def stream(self, request: ModelRequest) -> AsyncIterator[StreamChunk]:
        start = time.perf_counter()
        full_text = self._default_reply(request)
        words = full_text.split(" ")
        for i, word in enumerate(words):
            if self._chunk_delay_s > 0:
                await asyncio.sleep(self._chunk_delay_s)
            piece = word if i == len(words) - 1 else word + " "
            yield StreamChunk(delta_text=piece)
        in_tok = _count_words_plus_punct(request.system_prompt) + _count_words_plus_punct(request.user_prompt)
        out_tok = _count_words_plus_punct(full_text)
        cost = compute_cost_usd(request.model_id, in_tok, out_tok)
        latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
        yield StreamChunk(
            done=True,
            response=ModelResponse(
                provider=self.provider_name,
                model_id=request.model_id,
                text=full_text,
                thinking_text="",
                usage=UsageStats(
                    input_tokens=in_tok,
                    output_tokens=out_tok,
                    thinking_tokens=0,
                    cached_tokens=0,
                    total_tokens=in_tok + out_tok,
                    estimated_cost_usd=cost,
                ),
                latency_ms=latency_ms,
                finish_reason="STOP",
                is_fake=True,
            ),
        )

    async def count_tokens(
        self,
        model_id: str,
        system_prompt: str,
        user_prompt: str,
    ) -> Optional[int]:
        return _count_words_plus_punct(system_prompt) + _count_words_plus_punct(user_prompt)
