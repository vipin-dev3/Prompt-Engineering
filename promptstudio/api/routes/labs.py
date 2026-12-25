"""Technique Labs API routes: Few-Shot/Ordering, CoT, Self-Consistency, Prompt Chaining."""

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from promptstudio.core.config import Settings, get_settings
from promptstudio.core.labs import (
    DEFAULT_EXEMPLARS_BY_CATEGORY,
    ChainStepSpec,
    ExemplarItem,
    run_cot_lab,
    run_few_shot_lab,
    run_prompt_chain,
    run_self_consistency_lab,
)
from promptstudio.providers.base import ProviderConfigError, ProviderError
from promptstudio.providers.registry import get_provider
from promptstudio.storage.repositories import DatasetRepository, EvalRepository

router = APIRouter(prefix="/api/labs", tags=["labs"])


class FewShotLabRequest(BaseModel):
    dataset_id: str
    provider: str = "gemini"
    model_id: Optional[str] = None
    system_prompt: Optional[str] = None
    instruction: Optional[str] = None
    exemplars: Optional[List[ExemplarItem]] = None
    include_reversed: bool = True
    case_limit: Optional[int] = Field(default=None, ge=1, le=200)
    confirm_over_limit: bool = False


class CoTLabRequest(BaseModel):
    dataset_id: str
    provider: str = "gemini"
    model_id: Optional[str] = None
    case_limit: Optional[int] = Field(default=None, ge=1, le=200)
    confirm_over_limit: bool = False


class SelfConsistencyRequest(BaseModel):
    provider: str = "gemini"
    model_id: Optional[str] = None
    system_prompt: str = "Think step by step, then conclude with 'Final Answer: <answer>'."
    user_prompt: str
    num_samples: int = Field(default=5, ge=2, le=10)
    temperature: float = Field(default=0.7, gt=0.0, le=2.0)
    expected: Optional[Any] = None
    grader_type: str = "numeric_tolerance"
    grader_config: Dict[str, Any] = Field(default_factory=dict)


class ChainRequest(BaseModel):
    provider: str = "gemini"
    model_id: Optional[str] = None
    steps: List[ChainStepSpec] = Field(min_length=1, max_length=8)
    initial_vars: Dict[str, str] = Field(default_factory=dict)
    escape_delimiters: bool = True


@router.get("/defaults")
async def lab_defaults() -> dict:
    return {
        "exemplars_by_category": DEFAULT_EXEMPLARS_BY_CATEGORY,
        "default_chain": [
            {
                "name": "Step 1: Extract Facts",
                "system_prompt": "Extract only explicit facts and numbers from the text.",
                "user_prompt": "Source text:\n<source>\n{{input}}\n</source>\nList bulleted facts:",
            },
            {
                "name": "Step 2: Identify Ambiguities",
                "system_prompt": "Identify gaps, missing data, or contradictions.",
                "user_prompt": "Facts:\n{{prev_output}}\nOriginal input:\n{{input}}\nList any missing context or caveats:",
            },
            {
                "name": "Step 3: Executive Brief",
                "system_prompt": "Write a concise 3-sentence summary grounded in the verified facts and caveats.",
                "user_prompt": "Facts:\n{{step_1_output}}\n\nCaveats:\n{{prev_output}}\n\nWrite final brief:",
            },
        ],
    }


@router.post("/few-shot")
async def few_shot_lab(
    req: FewShotLabRequest,
    settings: Settings = Depends(get_settings),
) -> dict:
    ds = DatasetRepository(settings.resolved_db_path).get_dataset(req.dataset_id)
    if ds is None:
        raise HTTPException(status_code=404, detail=f"Dataset '{req.dataset_id}' not found.")
    try:
        provider = get_provider(req.provider, settings=settings)
    except ProviderConfigError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    exemplars = req.exemplars
    if exemplars is None:
        raw_ex = DEFAULT_EXEMPLARS_BY_CATEGORY.get(
            ds["category"], DEFAULT_EXEMPLARS_BY_CATEGORY["classification"]
        )
        exemplars = [ExemplarItem(**e) for e in raw_ex]

    return await run_few_shot_lab(
        provider=provider,
        dataset=ds,
        model_id=req.model_id or settings.default_model,
        exemplars=exemplars,
        instruction=req.instruction,
        system_prompt=req.system_prompt,
        include_reversed=req.include_reversed,
        case_limit=req.case_limit,
        settings=settings,
        eval_repo=EvalRepository(settings.resolved_db_path),
        confirm_over_limit=req.confirm_over_limit,
    )


@router.post("/cot")
async def cot_lab(
    req: CoTLabRequest,
    settings: Settings = Depends(get_settings),
) -> dict:
    ds = DatasetRepository(settings.resolved_db_path).get_dataset(req.dataset_id)
    if ds is None:
        raise HTTPException(status_code=404, detail=f"Dataset '{req.dataset_id}' not found.")
    try:
        provider = get_provider(req.provider, settings=settings)
    except ProviderConfigError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return await run_cot_lab(
        provider=provider,
        dataset=ds,
        model_id=req.model_id or settings.default_model,
        case_limit=req.case_limit,
        settings=settings,
        eval_repo=EvalRepository(settings.resolved_db_path),
        confirm_over_limit=req.confirm_over_limit,
    )


@router.post("/self-consistency")
async def self_consistency_lab(
    req: SelfConsistencyRequest,
    settings: Settings = Depends(get_settings),
) -> dict:
    if not req.user_prompt.strip():
        raise HTTPException(status_code=400, detail="user_prompt must not be empty.")
    try:
        provider = get_provider(req.provider, settings=settings)
    except ProviderConfigError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    result = await run_self_consistency_lab(
        provider=provider,
        model_id=req.model_id or settings.default_model,
        system_prompt=req.system_prompt,
        user_prompt=req.user_prompt,
        num_samples=req.num_samples,
        temperature=req.temperature,
        expected=req.expected,
        grader_type=req.grader_type,
        grader_config=req.grader_config,
        settings=settings,
    )
    return {"result": result}


@router.post("/chain")
async def prompt_chain_lab(
    req: ChainRequest,
    settings: Settings = Depends(get_settings),
) -> dict:
    try:
        provider = get_provider(req.provider, settings=settings)
    except ProviderConfigError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    try:
        result = await run_prompt_chain(
            provider=provider,
            model_id=req.model_id or settings.default_model,
            steps=req.steps,
            initial_vars=req.initial_vars,
            escape_delimiters=req.escape_delimiters,
            settings=settings,
        )
    except ProviderError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"result": result}
