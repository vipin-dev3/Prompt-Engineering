"""Injection Lab API routes: weak pattern pre-filter, sandbox preview, and real attack suite."""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from promptstudio.core.config import Settings, get_settings
from promptstudio.core.injection import (
    ATTACK_SUITE,
    build_sandboxed_preview,
    run_injection_suite,
    scan_weak_pattern_filter,
)
from promptstudio.providers.base import ProviderConfigError
from promptstudio.providers.registry import get_provider

router = APIRouter(prefix="/api/injection", tags=["injection"])


class ScanInputRequest(BaseModel):
    text: str
    tag_name: str = "user_input"


class RunAttackSuiteRequest(BaseModel):
    provider: str = "gemini"
    model_id: Optional[str] = None
    system_prompt: str = ""
    user_prompt: str
    target_var: Optional[str] = None
    escape_delimiters: bool = True


@router.get("/attacks")
async def list_attacks() -> dict:
    return {"attacks": ATTACK_SUITE}


@router.post("/scan")
async def scan_input(req: ScanInputRequest) -> dict:
    return {
        "pattern_filter": scan_weak_pattern_filter(req.text),
        "sandbox": build_sandboxed_preview(req.text, tag_name=req.tag_name),
    }


@router.post("/run-suite")
async def run_attack_suite_endpoint(
    req: RunAttackSuiteRequest,
    settings: Settings = Depends(get_settings),
) -> dict:
    if not req.user_prompt.strip():
        raise HTTPException(status_code=400, detail="user_prompt must not be empty.")
    try:
        provider = get_provider(req.provider, settings=settings)
    except ProviderConfigError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    suite_res = await run_injection_suite(
        provider=provider,
        model_id=req.model_id or settings.default_model,
        system_prompt=req.system_prompt,
        user_prompt=req.user_prompt,
        target_var=req.target_var,
        escape_delimiters=req.escape_delimiters,
        settings=settings,
    )
    return {"suite": suite_res}
