"""Evaluation execution and history routes."""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from promptstudio.core.config import Settings, get_settings
from promptstudio.core.eval_runner import EvalRunConfig, estimate_eval_cost, execute_eval
from promptstudio.providers.base import ProviderConfigError
from promptstudio.providers.registry import get_provider
from promptstudio.storage.repositories import DatasetRepository, EvalRepository, PromptRepository

router = APIRouter(prefix="/api/evals", tags=["evals"])


class RunEvalRequest(BaseModel):
    prompt_version_id: Optional[str] = None
    system_prompt: str = ""
    user_prompt: Optional[str] = None
    dataset_id: str
    provider: Optional[str] = "gemini"
    model_id: Optional[str] = None
    judge_model_id: Optional[str] = None
    repeats: int = Field(default=1, ge=1, le=20)
    temperature: Optional[float] = Field(default=None, ge=0.0, le=2.0)
    max_output_tokens: Optional[int] = Field(default=None, ge=1, le=65536)
    thinking_level: Optional[str] = None
    escape_delimiters: bool = True
    confirm_over_limit: bool = False


def _resolve_prompt_and_dataset(
    req: RunEvalRequest,
    settings: Settings,
) -> tuple[EvalRunConfig, list]:
    prompt_repo = PromptRepository(settings.resolved_db_path)
    dataset_repo = DatasetRepository(settings.resolved_db_path)

    ds = dataset_repo.get_dataset(req.dataset_id)
    if ds is None:
        raise HTTPException(status_code=404, detail=f"Dataset '{req.dataset_id}' not found.")
    if not ds["cases"]:
        raise HTTPException(status_code=400, detail=f"Dataset '{ds['name']}' has no test cases.")

    prompt_name = "inline_draft"
    system_prompt = req.system_prompt
    user_prompt = req.user_prompt
    model_id = req.model_id or settings.default_model
    temp = req.temperature
    max_tok = req.max_output_tokens
    thinking = req.thinking_level

    if req.prompt_version_id:
        ver = prompt_repo.get_version(req.prompt_version_id)
        if ver is None:
            raise HTTPException(
                status_code=404, detail=f"Prompt version '{req.prompt_version_id}' not found."
            )
        prompt_name = f"{ver['prompt_name']} v{ver['version_number']}"
        system_prompt = ver["system_prompt"]
        user_prompt = ver["user_prompt"]
        model_id = req.model_id or ver["model_id"]
        if temp is None:
            temp = ver["params"].get("temperature")
        if max_tok is None:
            max_tok = ver["params"].get("max_output_tokens")
        if thinking is None:
            thinking = ver["params"].get("thinking_level")

    if not user_prompt or not user_prompt.strip():
        raise HTTPException(
            status_code=400, detail="Either prompt_version_id or non-empty user_prompt is required."
        )

    cfg = EvalRunConfig(
        prompt_version_id=req.prompt_version_id,
        prompt_name=prompt_name,
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        dataset_id=ds["id"],
        provider_name=req.provider or "gemini",
        model_id=model_id,
        judge_model_id=req.judge_model_id,
        repeats=req.repeats,
        temperature=temp,
        max_output_tokens=max_tok,
        thinking_level=thinking,
        escape_delimiters=req.escape_delimiters,
        confirm_over_limit=req.confirm_over_limit,
    )
    return cfg, ds["cases"]


@router.get("")
async def list_eval_runs(
    limit: int = 30,
    settings: Settings = Depends(get_settings),
) -> dict:
    repo = EvalRepository(settings.resolved_db_path)
    return {"runs": repo.list_runs(limit=max(1, min(limit, 100)))}


@router.get("/{run_id}")
async def get_eval_run(
    run_id: str,
    settings: Settings = Depends(get_settings),
) -> dict:
    repo = EvalRepository(settings.resolved_db_path)
    run = repo.get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"Evaluation run '{run_id}' not found.")
    return {"run": run}


@router.post("/estimate")
async def estimate_eval(
    req: RunEvalRequest,
    settings: Settings = Depends(get_settings),
) -> dict:
    cfg, cases = _resolve_prompt_and_dataset(req, settings)
    try:
        provider = get_provider(cfg.provider_name, settings=settings)
    except ProviderConfigError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    estimate = await estimate_eval_cost(provider=provider, config=cfg, cases=cases, settings=settings)
    return {"estimate": estimate.model_dump()}


@router.post("/run")
async def run_eval_endpoint(
    req: RunEvalRequest,
    settings: Settings = Depends(get_settings),
) -> dict:
    cfg, cases = _resolve_prompt_and_dataset(req, settings)
    try:
        provider = get_provider(cfg.provider_name, settings=settings)
    except ProviderConfigError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if not cfg.confirm_over_limit:
        estimate = await estimate_eval_cost(provider=provider, config=cfg, cases=cases, settings=settings)
        if estimate.exceeds_limit:
            return {
                "requires_confirmation": True,
                "estimate": estimate.model_dump(),
                "run": None,
            }

    eval_repo = EvalRepository(settings.resolved_db_path)
    run = await execute_eval(
        provider=provider,
        config=cfg,
        cases=cases,
        settings=settings,
        eval_repo=eval_repo,
    )
    return {
        "requires_confirmation": False,
        "run": run,
    }
