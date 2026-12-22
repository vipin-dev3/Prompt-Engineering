"""Playground API routes: template preview, token counting, run, stream, history."""

import json
from typing import Any, AsyncIterator, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from promptstudio.core.config import Settings, compute_cost_usd, get_settings
from promptstudio.core.templates import extract_variables, render_single_pass
from promptstudio.providers.base import (
    ModelRequest,
    ProviderConfigError,
    ProviderError,
    ProviderMalformedOutputError,
    ProviderTimeoutError,
    RateLimitError,
)
from promptstudio.providers.registry import get_provider
from promptstudio.storage.repositories import PlaygroundRepository

router = APIRouter(prefix="/api/playground", tags=["playground"])


class RenderPreviewRequest(BaseModel):
    user_prompt: str
    variables: Dict[str, str] = Field(default_factory=dict)
    escape_delimiters: bool = True


class CountTokensRequest(BaseModel):
    provider: Optional[str] = "gemini"
    model_id: str
    system_prompt: str = ""
    user_prompt: str = ""
    variables: Dict[str, str] = Field(default_factory=dict)
    escape_delimiters: bool = True


class PlaygroundRunRequest(BaseModel):
    provider: Optional[str] = "gemini"
    model_id: str
    system_prompt: str = ""
    user_prompt: str
    variables: Dict[str, str] = Field(default_factory=dict)
    escape_delimiters: bool = True
    temperature: Optional[float] = Field(default=None, ge=0.0, le=2.0)
    max_output_tokens: Optional[int] = Field(default=None, ge=1, le=65536)
    thinking_level: Optional[str] = None
    response_schema: Optional[Dict[str, Any]] = None


def _get_repo(settings: Settings = Depends(get_settings)) -> PlaygroundRepository:
    return PlaygroundRepository(settings.resolved_db_path)


def _sse_event(event: str, payload: Dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(payload)}\n\n"


def _map_provider_error(exc: ProviderError) -> HTTPException:
    if isinstance(exc, ProviderConfigError):
        return HTTPException(status_code=400, detail=str(exc))
    if isinstance(exc, RateLimitError):
        return HTTPException(status_code=429, detail=str(exc))
    if isinstance(exc, ProviderTimeoutError):
        return HTTPException(status_code=504, detail=str(exc))
    if isinstance(exc, ProviderMalformedOutputError):
        return HTTPException(status_code=502, detail=str(exc))
    return HTTPException(status_code=502, detail=str(exc))


@router.post("/render")
async def render_preview(req: RenderPreviewRequest) -> dict:
    detected = extract_variables(req.user_prompt)
    rendered = render_single_pass(
        req.user_prompt,
        req.variables,
        escape_delimiters=req.escape_delimiters,
    )
    return {
        "detected_variables": detected,
        "rendered_user_prompt": rendered,
        "escaped_delimiters": req.escape_delimiters,
    }


@router.post("/count-tokens")
async def count_tokens(
    req: CountTokensRequest,
    settings: Settings = Depends(get_settings),
) -> dict:
    rendered_user = render_single_pass(
        req.user_prompt,
        req.variables,
        escape_delimiters=req.escape_delimiters,
    )
    try:
        provider = get_provider(req.provider, settings=settings)
    except ProviderConfigError as exc:
        return {
            "measured": False,
            "input_tokens": None,
            "estimated_input_cost_usd": None,
            "reason": str(exc),
        }

    try:
        tokens = await provider.count_tokens(req.model_id, req.system_prompt, rendered_user)
    except Exception as exc:
        return {
            "measured": False,
            "input_tokens": None,
            "estimated_input_cost_usd": None,
            "reason": f"Token count unavailable: {exc}",
        }

    est_input_cost = compute_cost_usd(req.model_id, tokens, 0) if tokens is not None else None
    note = (
        "Measured via provider count_tokens on combined system + rendered user prompt."
        if not provider.is_fake
        else "Estimated by FakeProvider (offline test mode only)."
    )
    return {
        "measured": tokens is not None,
        "is_fake": provider.is_fake,
        "input_tokens": tokens,
        "estimated_input_cost_usd": est_input_cost,
        "note": note,
    }


@router.post("/run")
async def run_playground(
    req: PlaygroundRunRequest,
    settings: Settings = Depends(get_settings),
    repo: PlaygroundRepository = Depends(_get_repo),
) -> dict:
    if not req.user_prompt.strip():
        raise HTTPException(status_code=400, detail="User prompt must not be empty.")

    rendered_user = render_single_pass(
        req.user_prompt,
        req.variables,
        escape_delimiters=req.escape_delimiters,
    )

    try:
        provider = get_provider(req.provider, settings=settings)
    except ProviderConfigError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    model_req = ModelRequest(
        model_id=req.model_id,
        system_prompt=req.system_prompt,
        user_prompt=rendered_user,
        temperature=req.temperature,
        max_output_tokens=req.max_output_tokens,
        thinking_level=req.thinking_level or None,
        response_schema=req.response_schema,
        timeout_s=settings.request_timeout_s,
    )

    params_dict = {
        "temperature": req.temperature,
        "max_output_tokens": req.max_output_tokens,
        "thinking_level": req.thinking_level,
        "escape_delimiters": req.escape_delimiters,
        "has_response_schema": req.response_schema is not None,
    }

    try:
        resp = await provider.generate(model_req)
    except ProviderError as exc:
        repo.save_run(
            provider=provider.provider_name,
            model_id=req.model_id,
            system_prompt=req.system_prompt,
            user_prompt=req.user_prompt,
            rendered_user_prompt=rendered_user,
            variables=req.variables,
            params=params_dict,
            output_text="",
            thinking_text="",
            input_tokens=None,
            output_tokens=None,
            thinking_tokens=None,
            total_tokens=None,
            latency_ms=None,
            estimated_cost_usd=None,
            status="error",
            error_message=str(exc),
        )
        raise _map_provider_error(exc) from exc

    run_id = repo.save_run(
        provider=resp.provider,
        model_id=resp.model_id,
        system_prompt=req.system_prompt,
        user_prompt=req.user_prompt,
        rendered_user_prompt=rendered_user,
        variables=req.variables,
        params=params_dict,
        output_text=resp.text,
        thinking_text=resp.thinking_text,
        input_tokens=resp.usage.input_tokens,
        output_tokens=resp.usage.output_tokens,
        thinking_tokens=resp.usage.thinking_tokens,
        total_tokens=resp.usage.total_tokens,
        latency_ms=resp.latency_ms,
        estimated_cost_usd=resp.usage.estimated_cost_usd,
        status="success",
    )

    return {
        "run_id": run_id,
        "rendered_user_prompt": rendered_user,
        "response": resp.model_dump(),
    }


@router.post("/stream")
async def stream_playground(
    req: PlaygroundRunRequest,
    settings: Settings = Depends(get_settings),
    repo: PlaygroundRepository = Depends(_get_repo),
) -> StreamingResponse:
    if not req.user_prompt.strip():
        raise HTTPException(status_code=400, detail="User prompt must not be empty.")

    rendered_user = render_single_pass(
        req.user_prompt,
        req.variables,
        escape_delimiters=req.escape_delimiters,
    )

    try:
        provider = get_provider(req.provider, settings=settings)
    except ProviderConfigError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    model_req = ModelRequest(
        model_id=req.model_id,
        system_prompt=req.system_prompt,
        user_prompt=rendered_user,
        temperature=req.temperature,
        max_output_tokens=req.max_output_tokens,
        thinking_level=req.thinking_level or None,
        response_schema=req.response_schema,
        timeout_s=settings.request_timeout_s,
    )
    params_dict = {
        "temperature": req.temperature,
        "max_output_tokens": req.max_output_tokens,
        "thinking_level": req.thinking_level,
        "escape_delimiters": req.escape_delimiters,
        "has_response_schema": req.response_schema is not None,
    }

    async def event_generator() -> AsyncIterator[str]:
        try:
            async for chunk in provider.stream(model_req):
                if chunk.delta_text or chunk.delta_thinking:
                    yield _sse_event(
                        "chunk",
                        {
                            "delta_text": chunk.delta_text,
                            "delta_thinking": chunk.delta_thinking,
                        },
                    )
                if chunk.done and chunk.response is not None:
                    resp = chunk.response
                    run_id = repo.save_run(
                        provider=resp.provider,
                        model_id=resp.model_id,
                        system_prompt=req.system_prompt,
                        user_prompt=req.user_prompt,
                        rendered_user_prompt=rendered_user,
                        variables=req.variables,
                        params=params_dict,
                        output_text=resp.text,
                        thinking_text=resp.thinking_text,
                        input_tokens=resp.usage.input_tokens,
                        output_tokens=resp.usage.output_tokens,
                        thinking_tokens=resp.usage.thinking_tokens,
                        total_tokens=resp.usage.total_tokens,
                        latency_ms=resp.latency_ms,
                        estimated_cost_usd=resp.usage.estimated_cost_usd,
                        status="success",
                    )
                    yield _sse_event(
                        "done",
                        {
                            "run_id": run_id,
                            "rendered_user_prompt": rendered_user,
                            "response": resp.model_dump(),
                        },
                    )
        except ProviderError as exc:
            repo.save_run(
                provider=provider.provider_name,
                model_id=req.model_id,
                system_prompt=req.system_prompt,
                user_prompt=req.user_prompt,
                rendered_user_prompt=rendered_user,
                variables=req.variables,
                params=params_dict,
                output_text="",
                thinking_text="",
                input_tokens=None,
                output_tokens=None,
                thinking_tokens=None,
                total_tokens=None,
                latency_ms=None,
                estimated_cost_usd=None,
                status="error",
                error_message=str(exc),
            )
            yield _sse_event("error", {"error": str(exc), "type": type(exc).__name__})

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/history")
async def get_history(
    limit: int = 20,
    repo: PlaygroundRepository = Depends(_get_repo),
) -> dict:
    capped = max(1, min(limit, 100))
    return {"runs": repo.list_recent(limit=capped)}
