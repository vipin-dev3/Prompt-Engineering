"""Assistant API routes: static structure checks + model-based critique/rewrite."""

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from promptstudio.core.assistant import critique_and_rewrite_prompt, run_structure_checks
from promptstudio.core.config import Settings, get_settings
from promptstudio.providers.base import ProviderConfigError, ProviderError
from promptstudio.providers.registry import get_provider

router = APIRouter(prefix="/api/assistant", tags=["assistant"])


class StructureCheckRequest(BaseModel):
    system_prompt: str = ""
    user_prompt: str = ""


class RewriteRequest(BaseModel):
    provider: str = "gemini"
    model_id: Optional[str] = None
    system_prompt: str = ""
    user_prompt: str
    goal: str = ""
    failure_examples: Optional[List[Dict[str, Any]]] = Field(default=None)


@router.post("/structure-check")
async def structure_check(req: StructureCheckRequest) -> dict:
    return run_structure_checks(req.system_prompt, req.user_prompt)


@router.post("/rewrite")
async def rewrite_prompt(
    req: RewriteRequest,
    settings: Settings = Depends(get_settings),
) -> dict:
    if not req.user_prompt.strip():
        raise HTTPException(status_code=400, detail="user_prompt must not be empty.")
    try:
        provider = get_provider(req.provider, settings=settings)
    except ProviderConfigError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    try:
        result = await critique_and_rewrite_prompt(
            provider=provider,
            model_id=req.model_id or settings.default_model,
            system_prompt=req.system_prompt,
            user_prompt=req.user_prompt,
            goal=req.goal,
            failure_examples=req.failure_examples,
            timeout_s=settings.request_timeout_s,
        )
    except ProviderError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=502, detail=f"Model critique output could not be parsed: {exc}"
        ) from exc

    return {"rewrite": result}
