"""Prompt Optimizer API routes: 7-step rewrite, sample catalog, Prove-It comparison, and history."""

from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from promptstudio.core.config import Settings, get_settings
from promptstudio.core.optimizer import optimize_prompt, prove_it_run_both
from promptstudio.providers.base import (
    ProviderConfigError,
    ProviderError,
    ProviderMalformedOutputError,
    ProviderTimeoutError,
    RateLimitError,
)
from promptstudio.providers.registry import get_provider
from promptstudio.storage.repositories import OptimizerRepository

router = APIRouter(prefix="/api/optimizer", tags=["optimizer"])

_SAMPLES_PATH = Path(__file__).resolve().parent.parent.parent / "data" / "sample_prompts_20.yaml"


class OptimizePromptRequest(BaseModel):
    prompt: str
    provider: Optional[str] = "gemini"
    model_id: Optional[str] = None
    conflict_answer: str = ""
    required_details: Optional[List[str]] = None


class ProveItRunBothRequest(BaseModel):
    original_prompt: str
    rewritten_prompt: str
    provider: Optional[str] = "gemini"
    model_id: Optional[str] = None
    system_prompt: str = ""
    variables: Dict[str, str] = Field(default_factory=dict)
    temperature: Optional[float] = Field(default=None, ge=0.0, le=2.0)
    max_output_tokens: Optional[int] = Field(default=None, ge=1, le=65536)
    thinking_level: Optional[str] = None
    optimizer_run_id: Optional[str] = None


def _get_repo(settings: Settings = Depends(get_settings)) -> OptimizerRepository:
    return OptimizerRepository(settings.resolved_db_path)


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


def load_sample_prompts() -> List[Dict[str, Any]]:
    if not _SAMPLES_PATH.exists():
        return []
    raw = yaml.safe_load(_SAMPLES_PATH.read_text(encoding="utf-8")) or {}
    return list(raw.get("samples", []))


@router.get("/samples")
async def get_samples() -> dict:
    return {"samples": load_sample_prompts()}


@router.post("/optimize")
async def run_optimizer(
    req: OptimizePromptRequest,
    settings: Settings = Depends(get_settings),
    repo: OptimizerRepository = Depends(_get_repo),
) -> dict:
    if not req.prompt.strip():
        raise HTTPException(status_code=400, detail="Prompt text must not be empty.")

    try:
        provider = get_provider(req.provider, settings=settings)
    except ProviderConfigError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    model_id = (req.model_id or settings.default_model).strip()
    try:
        result = await optimize_prompt(
            provider=provider,
            model_id=model_id,
            original_prompt=req.prompt,
            conflict_answer=req.conflict_answer,
            required_details=req.required_details,
            timeout_s=settings.request_timeout_s,
        )
    except ProviderError as exc:
        raise _map_provider_error(exc) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    run_id = repo.save_run(result)
    return {"run_id": run_id, **result}


@router.post("/run-both")
async def run_both_prompts(
    req: ProveItRunBothRequest,
    settings: Settings = Depends(get_settings),
    repo: OptimizerRepository = Depends(_get_repo),
) -> dict:
    if not req.original_prompt.strip() or not req.rewritten_prompt.strip():
        raise HTTPException(status_code=400, detail="Both original and rewritten prompts must be non-empty.")

    try:
        provider = get_provider(req.provider, settings=settings)
    except ProviderConfigError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    model_id = (req.model_id or settings.default_model).strip()
    try:
        result = await prove_it_run_both(
            provider=provider,
            model_id=model_id,
            original_prompt=req.original_prompt,
            rewritten_prompt=req.rewritten_prompt,
            system_prompt=req.system_prompt,
            variables=req.variables,
            temperature=req.temperature,
            max_output_tokens=req.max_output_tokens,
            thinking_level=req.thinking_level,
            timeout_s=settings.request_timeout_s,
        )
    except ProviderError as exc:
        raise _map_provider_error(exc) from exc

    if req.optimizer_run_id:
        repo.attach_prove_it(req.optimizer_run_id, result)
    return result


@router.get("/history")
async def get_optimizer_history(
    limit: int = 20,
    repo: OptimizerRepository = Depends(_get_repo),
) -> dict:
    capped = max(1, min(limit, 100))
    return {"runs": repo.list_recent(limit=capped)}


@router.get("/history/{run_id}")
async def get_optimizer_run(
    run_id: str,
    repo: OptimizerRepository = Depends(_get_repo),
) -> dict:
    run = repo.get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"Optimizer run '{run_id}' not found.")
    return {"run": run}
