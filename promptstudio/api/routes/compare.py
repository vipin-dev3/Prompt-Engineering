"""Compare API routes: compare existing eval runs or launch new runs to compare."""

from typing import List, Optional, Tuple

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from promptstudio.core.compare import compare_eval_runs
from promptstudio.core.config import Settings, get_settings
from promptstudio.core.eval_runner import EvalRunConfig, estimate_eval_cost, execute_eval
from promptstudio.providers.base import ModelProvider, ProviderConfigError
from promptstudio.providers.registry import get_provider
from promptstudio.storage.repositories import DatasetRepository, EvalRepository, PromptRepository

router = APIRouter(prefix="/api/compare", tags=["compare"])


class CompareRunsRequest(BaseModel):
    run_ids: List[str] = Field(min_length=2)


class CompareTargetSpec(BaseModel):
    prompt_version_id: Optional[str] = None
    system_prompt: str = ""
    user_prompt: Optional[str] = None
    provider: str = "gemini"
    model_id: Optional[str] = None
    label: Optional[str] = None


class RunAndCompareRequest(BaseModel):
    dataset_id: str
    targets: List[CompareTargetSpec] = Field(min_length=2)
    repeats: int = Field(default=1, ge=1, le=10)
    confirm_over_limit: bool = False


@router.get("/runs")
async def compare_existing_runs_get(
    run_ids: List[str] = Query(..., min_length=2),
    settings: Settings = Depends(get_settings),
) -> dict:
    return await compare_existing_runs(CompareRunsRequest(run_ids=run_ids), settings=settings)


@router.post("/runs")
async def compare_existing_runs(
    req: CompareRunsRequest,
    settings: Settings = Depends(get_settings),
) -> dict:
    eval_repo = EvalRepository(settings.resolved_db_path)
    runs = []
    for rid in req.run_ids:
        r = eval_repo.get_run(rid)
        if r is None:
            raise HTTPException(status_code=404, detail=f"Eval run '{rid}' not found.")
        runs.append(r)

    try:
        report = compare_eval_runs(runs)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"comparison": report}


@router.post("/execute")
async def run_and_compare(
    req: RunAndCompareRequest,
    settings: Settings = Depends(get_settings),
) -> dict:
    ds_repo = DatasetRepository(settings.resolved_db_path)
    prompt_repo = PromptRepository(settings.resolved_db_path)
    eval_repo = EvalRepository(settings.resolved_db_path)

    ds = ds_repo.get_dataset(req.dataset_id)
    if ds is None:
        raise HTTPException(status_code=404, detail=f"Dataset '{req.dataset_id}' not found.")
    if not ds["cases"]:
        raise HTTPException(status_code=400, detail=f"Dataset '{ds['name']}' has no cases.")

    resolved_configs: List[Tuple[EvalRunConfig, ModelProvider]] = []
    for idx, t in enumerate(req.targets):
        sys_p = t.system_prompt
        usr_p = t.user_prompt
        model_id = t.model_id or settings.default_model
        p_name = t.label or f"target_{idx + 1}"
        temp = None
        max_tok = None
        thinking = None

        if t.prompt_version_id:
            ver = prompt_repo.get_version(t.prompt_version_id)
            if ver is None:
                raise HTTPException(
                    status_code=404, detail=f"Prompt version '{t.prompt_version_id}' not found."
                )
            p_name = t.label or f"{ver['prompt_name']} v{ver['version_number']}"
            sys_p = ver["system_prompt"]
            usr_p = ver["user_prompt"]
            model_id = t.model_id or ver["model_id"]
            temp = ver["params"].get("temperature")
            max_tok = ver["params"].get("max_output_tokens")
            thinking = ver["params"].get("thinking_level")

        if not usr_p or not usr_p.strip():
            raise HTTPException(
                status_code=400, detail=f"Target {idx + 1} requires a prompt_version_id or user_prompt."
            )

        try:
            provider = get_provider(t.provider, settings=settings)
        except ProviderConfigError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        cfg = EvalRunConfig(
            prompt_version_id=t.prompt_version_id,
            prompt_name=p_name,
            system_prompt=sys_p,
            user_prompt=usr_p,
            dataset_id=ds["id"],
            provider_name=t.provider,
            model_id=model_id,
            repeats=req.repeats,
            temperature=temp,
            max_output_tokens=max_tok,
            thinking_level=thinking,
            confirm_over_limit=req.confirm_over_limit,
        )
        resolved_configs.append((cfg, provider))

    if not req.confirm_over_limit:
        total_est = 0.0
        any_unknown = False
        total_calls = 0
        for cfg, provider in resolved_configs:
            est = await estimate_eval_cost(
                provider=provider,
                config=cfg,
                cases=ds["cases"],
                settings=settings,
            )
            total_calls += est.total_calls
            if est.estimated_max_cost_usd is None:
                any_unknown = True
            else:
                total_est += est.estimated_max_cost_usd

        if not any_unknown and total_est > settings.max_cost_usd:
            return {
                "requires_confirmation": True,
                "estimate": {
                    "total_calls": total_calls,
                    "estimated_max_cost_usd": round(total_est, 6),
                    "max_cost_limit_usd": settings.max_cost_usd,
                },
                "comparison": None,
            }

    runs = []
    for cfg, provider in resolved_configs:
        run = await execute_eval(
            provider=provider,
            config=cfg,
            cases=ds["cases"],
            settings=settings,
            eval_repo=eval_repo,
        )
        runs.append(run)

    return {
        "requires_confirmation": False,
        "comparison": compare_eval_runs(runs),
    }
