"""Evaluation runner with bounded concurrency, repeats, spread metrics, and cost gate."""

import asyncio
import math
import statistics
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from promptstudio.core.config import Settings, compute_cost_usd
from promptstudio.core.graders import grade_case
from promptstudio.core.templates import render_single_pass
from promptstudio.providers.base import ModelProvider, ModelRequest
from promptstudio.storage.repositories import EvalRepository


class EvalCostEstimate(BaseModel):
    total_calls: int
    measured_input_tokens: Optional[int] = None
    assumed_output_tokens_per_call: int
    estimated_max_cost_usd: Optional[float] = None
    exceeds_limit: bool = False
    max_cost_limit_usd: float


class EvalRunConfig(BaseModel):
    prompt_version_id: Optional[str] = None
    prompt_name: str = "inline_draft"
    system_prompt: str = ""
    user_prompt: str
    dataset_id: str
    provider_name: str = "gemini"
    model_id: str
    judge_model_id: Optional[str] = None
    repeats: int = Field(default=1, ge=1, le=20)
    temperature: Optional[float] = Field(default=None, ge=0.0, le=2.0)
    max_output_tokens: Optional[int] = Field(default=None, ge=1, le=65536)
    thinking_level: Optional[str] = None
    escape_delimiters: bool = True
    confirm_over_limit: bool = False


def _percentile(sorted_vals: List[float], pct: float) -> Optional[float]:
    if not sorted_vals:
        return None
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    k = (len(sorted_vals) - 1) * pct
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return sorted_vals[int(k)]
    return sorted_vals[f] * (c - k) + sorted_vals[c] * (k - f)


async def estimate_eval_cost(
    *,
    provider: ModelProvider,
    config: EvalRunConfig,
    cases: List[Dict[str, Any]],
    settings: Settings,
) -> EvalCostEstimate:
    total_calls = len(cases) * config.repeats
    assumed_out = config.max_output_tokens or 512

    if not cases:
        return EvalCostEstimate(
            total_calls=0,
            measured_input_tokens=0,
            assumed_output_tokens_per_call=assumed_out,
            estimated_max_cost_usd=0.0,
            exceeds_limit=False,
            max_cost_limit_usd=settings.max_cost_usd,
        )

    # Measure input tokens across all rendered prompts using provider.count_tokens concurrently
    sem = asyncio.Semaphore(max(1, settings.max_concurrency))

    async def _count_one(case: Dict[str, Any]) -> Optional[int]:
        rendered = render_single_pass(
            config.user_prompt,
            case.get("input_vars", {}),
            escape_delimiters=config.escape_delimiters,
        )
        async with sem:
            try:
                return await provider.count_tokens(config.model_id, config.system_prompt, rendered)
            except Exception:
                return None

    per_case_tokens = await asyncio.gather(*[_count_one(c) for c in cases])
    if any(t is None for t in per_case_tokens):
        return EvalCostEstimate(
            total_calls=total_calls,
            measured_input_tokens=None,
            assumed_output_tokens_per_call=assumed_out,
            estimated_max_cost_usd=None,
            exceeds_limit=False,
            max_cost_limit_usd=settings.max_cost_usd,
        )

    total_in = sum(t for t in per_case_tokens if t is not None) * config.repeats
    total_out = total_calls * assumed_out
    max_cost = compute_cost_usd(config.model_id, total_in, total_out)

    # Add upper-bound estimate for LLM judge calls if dataset contains llm_judge cases
    judge_cases = sum(1 for c in cases if c.get("grader_type") == "llm_judge")
    if judge_cases > 0 and max_cost is not None:
        j_model = config.judge_model_id or config.model_id
        j_cost = compute_cost_usd(
            j_model, judge_cases * config.repeats * 500, judge_cases * config.repeats * 200
        )
        if j_cost is not None:
            max_cost = round(max_cost + j_cost, 8)

    exceeds = max_cost is not None and max_cost > settings.max_cost_usd
    return EvalCostEstimate(
        total_calls=total_calls,
        measured_input_tokens=total_in,
        assumed_output_tokens_per_call=assumed_out,
        estimated_max_cost_usd=max_cost,
        exceeds_limit=exceeds,
        max_cost_limit_usd=settings.max_cost_usd,
    )


async def execute_eval(
    *,
    provider: ModelProvider,
    config: EvalRunConfig,
    cases: List[Dict[str, Any]],
    settings: Settings,
    eval_repo: EvalRepository,
) -> Dict[str, Any]:
    """Run all (case, repeat) evaluations with bounded concurrency and persist results."""
    params_dict = {
        "temperature": config.temperature,
        "max_output_tokens": config.max_output_tokens,
        "thinking_level": config.thinking_level,
        "escape_delimiters": config.escape_delimiters,
        "judge_model_id": config.judge_model_id,
    }
    run_id = eval_repo.create_run(
        prompt_version_id=config.prompt_version_id,
        prompt_name=config.prompt_name,
        dataset_id=config.dataset_id,
        provider=provider.provider_name,
        model_id=config.model_id,
        repeats=config.repeats,
        params=params_dict,
    )

    sem = asyncio.Semaphore(max(1, settings.max_concurrency))
    judge_model = config.judge_model_id or config.model_id

    async def _eval_single(case: Dict[str, Any], repeat_idx: int) -> Dict[str, Any]:
        rendered_user = render_single_pass(
            config.user_prompt,
            case.get("input_vars", {}),
            escape_delimiters=config.escape_delimiters,
        )
        req = ModelRequest(
            model_id=config.model_id,
            system_prompt=config.system_prompt,
            user_prompt=rendered_user,
            temperature=config.temperature,
            max_output_tokens=config.max_output_tokens,
            thinking_level=config.thinking_level or None,
            timeout_s=settings.request_timeout_s,
        )

        async with sem:
            try:
                resp = await provider.generate(req)
            except Exception as exc:
                return {
                    "case_id": case["id"],
                    "case_index": case["case_index"],
                    "repeat_index": repeat_idx,
                    "raw_output": "",
                    "passed": False,
                    "score": 0.0,
                    "reason": f"Provider call failed: {exc}",
                    "input_tokens": None,
                    "output_tokens": None,
                    "thinking_tokens": None,
                    "latency_ms": None,
                    "cost_usd": None,
                    "error_message": str(exc),
                }

        grade = await grade_case(
            grader_type=case["grader_type"],
            output=resp.text,
            expected=case["expected"],
            grader_config=case.get("grader_config", {}),
            input_vars=case.get("input_vars", {}),
            judge_provider=provider if case["grader_type"] == "llm_judge" else None,
            judge_model_id=judge_model,
        )

        total_cost = resp.usage.estimated_cost_usd
        if case["grader_type"] == "llm_judge":
            if grade.judge_usage is None or grade.judge_usage.estimated_cost_usd is None:
                total_cost = None
            elif total_cost is not None:
                total_cost = round(total_cost + grade.judge_usage.estimated_cost_usd, 8)

        return {
            "case_id": case["id"],
            "case_index": case["case_index"],
            "repeat_index": repeat_idx,
            "raw_output": resp.text,
            "passed": grade.passed,
            "score": grade.score,
            "reason": grade.reason,
            "input_tokens": resp.usage.input_tokens,
            "output_tokens": resp.usage.output_tokens,
            "thinking_tokens": resp.usage.thinking_tokens,
            "latency_ms": resp.latency_ms,
            "cost_usd": total_cost,
            "error_message": None,
        }

    tasks = [_eval_single(case, rep) for case in cases for rep in range(config.repeats)]
    raw_results = await asyncio.gather(*tasks)
    raw_results.sort(key=lambda r: (r["case_index"], r["repeat_index"]))

    summary = _compute_summary(
        cases=cases, results=raw_results, repeats=config.repeats, is_fake=provider.is_fake
    )
    eval_repo.save_results_and_complete(
        run_id=run_id,
        results=raw_results,
        summary=summary,
        status="completed",
    )
    return eval_repo.get_run(run_id)  # type: ignore[return-value]


def _compute_summary(
    *,
    cases: List[Dict[str, Any]],
    results: List[Dict[str, Any]],
    repeats: int,
    is_fake: bool,
) -> Dict[str, Any]:
    total_exec = len(results)
    passed_exec = sum(1 for r in results if r["passed"])
    scores = [float(r["score"]) for r in results]
    latencies = sorted(float(r["latency_ms"]) for r in results if r["latency_ms"] is not None)

    in_tokens = [r["input_tokens"] for r in results if r["input_tokens"] is not None]
    out_tokens = [r["output_tokens"] for r in results if r["output_tokens"] is not None]
    think_tokens = [r["thinking_tokens"] for r in results if r["thinking_tokens"] is not None]
    costs = [r["cost_usd"] for r in results if r["cost_usd"] is not None]
    cost_unknown_count = sum(1 for r in results if r["cost_usd"] is None)

    by_case: Dict[str, List[Dict[str, Any]]] = {}
    for r in results:
        by_case.setdefault(r["case_id"], []).append(r)

    per_case_summary = []
    for c in cases:
        c_res = by_case.get(c["id"], [])
        c_scores = [float(x["score"]) for x in c_res]
        c_passes = sum(1 for x in c_res if x["passed"])
        c_lats = [float(x["latency_ms"]) for x in c_res if x["latency_ms"] is not None]
        per_case_summary.append(
            {
                "case_id": c["id"],
                "case_index": c["case_index"],
                "grader_type": c["grader_type"],
                "repeats": len(c_res),
                "pass_count": c_passes,
                "pass_rate": round(c_passes / len(c_res), 4) if c_res else 0.0,
                "min_score": min(c_scores) if c_scores else 0.0,
                "max_score": max(c_scores) if c_scores else 0.0,
                "mean_score": round(statistics.mean(c_scores), 4) if c_scores else 0.0,
                "stddev_score": round(statistics.pstdev(c_scores), 4) if len(c_scores) > 1 else 0.0,
                "mean_latency_ms": round(statistics.mean(c_lats), 2) if c_lats else None,
            }
        )

    p50_latency = _percentile(latencies, 0.50)
    p95_latency = _percentile(latencies, 0.95)

    return {
        "is_fake": is_fake,
        "total_cases": len(cases),
        "repeats": repeats,
        "total_executions": total_exec,
        "passed_executions": passed_exec,
        "overall_pass_rate": round(passed_exec / total_exec, 4) if total_exec else 0.0,
        "mean_score": round(statistics.mean(scores), 4) if scores else 0.0,
        "score_stddev": round(statistics.pstdev(scores), 4) if len(scores) > 1 else 0.0,
        "p50_latency_ms": round(p50_latency, 2) if p50_latency is not None else None,
        "p95_latency_ms": round(p95_latency, 2) if p95_latency is not None else None,
        "total_input_tokens": sum(in_tokens) if in_tokens else None,
        "total_output_tokens": sum(out_tokens) if out_tokens else None,
        "total_thinking_tokens": sum(think_tokens) if think_tokens else None,
        "total_cost_usd": round(sum(costs), 8) if costs and cost_unknown_count == 0 else None,
        "cost_unknown_count": cost_unknown_count,
        "per_case": per_case_summary,
    }
