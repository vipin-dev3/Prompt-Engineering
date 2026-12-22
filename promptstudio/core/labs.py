"""Real-model Technique Labs: Few-Shot/Ordering, CoT, Self-Consistency, and Prompt Chaining."""

import asyncio
import json
import re
from collections import Counter
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from promptstudio.core.compare import compare_eval_runs
from promptstudio.core.config import Settings, compute_cost_usd
from promptstudio.core.eval_runner import EvalRunConfig, estimate_eval_cost, execute_eval
from promptstudio.core.graders import _extract_number, _normalize_label_text, grade_case
from promptstudio.core.templates import extract_variables, render_single_pass
from promptstudio.providers.base import ModelProvider, ModelRequest
from promptstudio.storage.repositories import EvalRepository


class ExemplarItem(BaseModel):
    input_text: str
    output_text: str


class ChainStepSpec(BaseModel):
    name: str
    system_prompt: str = ""
    user_prompt: str
    temperature: Optional[float] = Field(default=None, ge=0.0, le=2.0)
    max_output_tokens: Optional[int] = Field(default=None, ge=1, le=65536)


DEFAULT_EXEMPLARS_BY_CATEGORY: Dict[str, List[Dict[str, str]]] = {
    "classification": [
        {
            "input_text": "Battery lasted all day with zero fan noise.",
            "output_text": "LITERAL_POSITIVE",
        },
        {
            "input_text": "Arrived broken and refund took forever.",
            "output_text": "LITERAL_NEGATIVE",
        },
        {
            "input_text": "Sure, waiting 3 hours on hold was the highlight of my week!",
            "output_text": "SARCASTIC_NEGATIVE",
        },
    ],
    "extraction": [
        {
            "input_text": "Globex Corp signed a Q1 contract for $12,000; status ACTIVE, tags: saas.",
            "output_text": '{"org_name": "Globex Corp", "quarter": "Q1", "amount_usd": 12000, "status": "ACTIVE", "tags": ["saas"]}',
        },
        {
            "input_text": "Anonymous trial cancelled in Q2 with no fee; status CANCELLED, tags: trial.",
            "output_text": '{"org_name": null, "quarter": "Q2", "amount_usd": null, "status": "CANCELLED", "tags": ["trial"]}',
        },
    ],
    "sql": [
        {
            "input_text": "Count total customers in Canada.",
            "output_text": "SELECT COUNT(*) FROM customers WHERE country = 'Canada';",
        },
        {
            "input_text": "List product names with in_stock > 20.",
            "output_text": "SELECT name FROM products WHERE in_stock > 20;",
        },
    ],
    "reasoning": [
        {
            "input_text": "A store has 100 apples, sells 20% on Monday, and receives 10 on Tuesday. How many remain?",
            "output_text": "Step 1: 100 * 0.20 = 20 sold, 80 left. Step 2: 80 + 10 = 90. Final Answer: 90",
        },
        {
            "input_text": "A job runs 4 instances for 2 hours at $0.50/hour. What is total cost?",
            "output_text": "Step 1: 4 * 2 = 8 instance-hours. Step 2: 8 * 0.50 = 4.00. Final Answer: 4",
        },
    ],
}


def build_few_shot_prompt(
    *,
    instruction: str,
    input_var_name: str,
    exemplars: List[ExemplarItem],
    extra_vars: Optional[List[str]] = None,
) -> str:
    sections = [instruction.strip()]
    if exemplars:
        demo_lines = ["### EXAMPLES"]
        for i, ex in enumerate(exemplars, start=1):
            demo_lines.append(f"Example {i}\nInput: {ex.input_text}\nOutput: {ex.output_text}")
        sections.append("\n\n".join(demo_lines))

    task_lines = ["### TASK"]
    if extra_vars:
        for v in extra_vars:
            if v != input_var_name:
                task_lines.append(f"{v}: {{{{{v}}}}}")
    task_lines.append(f"Input: <input_data>\n{{{{{input_var_name}}}}}\n</input_data>")
    task_lines.append("Output:")
    sections.append("\n".join(task_lines))
    return "\n\n".join(sections)


def _infer_primary_input_var(cases: List[Dict[str, Any]]) -> tuple[str, List[str]]:
    if not cases:
        return "input", []
    keys = list(cases[0].get("input_vars", {}).keys())
    if not keys:
        return "input", []
    # Prefer message / record / question / problem over auxiliary schema text
    for preferred in ("message", "record", "question", "problem", "input", "text"):
        if preferred in keys:
            return preferred, keys
    return keys[0], keys


def _default_instruction_for_dataset(dataset: Dict[str, Any]) -> tuple[str, str]:
    cat = dataset.get("category", "")
    if cat == "classification":
        return (
            "You are a precise text classifier.",
            "Classify the input strictly into one of: LITERAL_POSITIVE, LITERAL_NEGATIVE, SARCASTIC_NEGATIVE, NEUTRAL_MIXED. Output ONLY the label.",
        )
    if cat == "extraction":
        return (
            "You are a strict JSON extraction engine.",
            'Extract fields into valid JSON matching keys: {"org_name": string|null, "quarter": string|null, "amount_usd": number|null, "status": "ACTIVE|PENDING|RESOLVED|CANCELLED", "tags": string[]}. Output JSON only.',
        )
    if cat == "sql":
        return (
            "You are a SQLite query generator.",
            "Write a single read-only SQLite SELECT query answering the question using the provided schema. Output SQL only.",
        )
    return (
        "You are a rigorous problem solver.",
        "Solve the problem accurately and conclude with 'Final Answer: <value>'.",
    )


async def run_few_shot_lab(
    *,
    provider: ModelProvider,
    dataset: Dict[str, Any],
    model_id: str,
    exemplars: List[ExemplarItem],
    instruction: Optional[str],
    system_prompt: Optional[str],
    include_reversed: bool,
    case_limit: Optional[int],
    settings: Settings,
    eval_repo: EvalRepository,
    confirm_over_limit: bool,
) -> Dict[str, Any]:
    cases = dataset["cases"][:case_limit] if case_limit else dataset["cases"]
    primary_var, all_vars = _infer_primary_input_var(cases)
    def_sys, def_instr = _default_instruction_for_dataset(dataset)
    sys_p = system_prompt if system_prompt is not None and system_prompt.strip() else def_sys
    instr_p = instruction if instruction is not None and instruction.strip() else def_instr

    variants: List[tuple[str, List[ExemplarItem]]] = [
        ("zero_shot", []),
        ("one_shot", exemplars[:1]),
        ("few_shot", exemplars),
    ]
    if include_reversed and len(exemplars) >= 2:
        variants.append(("few_shot_reversed", list(reversed(exemplars))))

    # Pre-flight combined cost check
    if not confirm_over_limit:
        total_est_cost = 0.0
        any_unknown = False
        total_calls = 0
        for label, ex_list in variants:
            user_tpl = build_few_shot_prompt(
                instruction=instr_p,
                input_var_name=primary_var,
                exemplars=ex_list,
                extra_vars=all_vars,
            )
            est = await estimate_eval_cost(
                provider=provider,
                config=EvalRunConfig(
                    prompt_name=f"lab:{label}",
                    system_prompt=sys_p,
                    user_prompt=user_tpl,
                    dataset_id=dataset["id"],
                    provider_name=provider.provider_name,
                    model_id=model_id,
                ),
                cases=cases,
                settings=settings,
            )
            total_calls += est.total_calls
            if est.estimated_max_cost_usd is None:
                any_unknown = True
            else:
                total_est_cost += est.estimated_max_cost_usd

        if not any_unknown and total_est_cost > settings.max_cost_usd:
            return {
                "requires_confirmation": True,
                "estimate": {
                    "total_calls": total_calls,
                    "estimated_max_cost_usd": round(total_est_cost, 6),
                    "max_cost_limit_usd": settings.max_cost_usd,
                },
            }

    runs = []
    for label, ex_list in variants:
        user_tpl = build_few_shot_prompt(
            instruction=instr_p,
            input_var_name=primary_var,
            exemplars=ex_list,
            extra_vars=all_vars,
        )
        run = await execute_eval(
            provider=provider,
            config=EvalRunConfig(
                prompt_name=f"few_shot_lab:{label}",
                system_prompt=sys_p,
                user_prompt=user_tpl,
                dataset_id=dataset["id"],
                provider_name=provider.provider_name,
                model_id=model_id,
                temperature=0.0,
            ),
            cases=cases,
            settings=settings,
            eval_repo=eval_repo,
        )
        runs.append(run)

    comparison = compare_eval_runs(runs)
    return {
        "requires_confirmation": False,
        "lab_type": "few_shot",
        "dataset_name": dataset["name"],
        "case_count": len(cases),
        "variants": [r["prompt_name"] for r in runs],
        "comparison": comparison,
        "note": "All pass rates, latencies, and token costs above were measured from this run.",
    }


async def run_cot_lab(
    *,
    provider: ModelProvider,
    dataset: Dict[str, Any],
    model_id: str,
    case_limit: Optional[int],
    settings: Settings,
    eval_repo: EvalRepository,
    confirm_over_limit: bool,
) -> Dict[str, Any]:
    cases = dataset["cases"][:case_limit] if case_limit else dataset["cases"]
    primary_var, all_vars = _infer_primary_input_var(cases)
    extra_lines = "\n".join(f"{v}: {{{{{v}}}}}" for v in all_vars if v != primary_var)
    prefix = f"{extra_lines}\n" if extra_lines else ""

    direct_user = (
        f"{prefix}Answer the problem directly with ONLY the final answer (no explanation):\n"
        f"<problem>\n{{{{{primary_var}}}}}\n</problem>\nFinal Answer:"
    )
    cot_user = (
        f"{prefix}Solve the problem carefully. Write your reasoning step by step, then finish with 'Final Answer: <answer>'.\n"
        f"<problem>\n{{{{{primary_var}}}}}\n</problem>\nStep-by-step reasoning:"
    )

    configs = [
        ("direct", "Reply concisely with only the final answer.", direct_user),
        ("step_by_step", "Think step by step and show intermediate calculations before stating Final Answer.", cot_user),
    ]

    if not confirm_over_limit:
        total_est_cost = 0.0
        any_unknown = False
        total_calls = 0
        for label, sys_p, usr_p in configs:
            est = await estimate_eval_cost(
                provider=provider,
                config=EvalRunConfig(
                    prompt_name=f"cot_lab:{label}",
                    system_prompt=sys_p,
                    user_prompt=usr_p,
                    dataset_id=dataset["id"],
                    provider_name=provider.provider_name,
                    model_id=model_id,
                ),
                cases=cases,
                settings=settings,
            )
            total_calls += est.total_calls
            if est.estimated_max_cost_usd is None:
                any_unknown = True
            else:
                total_est_cost += est.estimated_max_cost_usd
        if not any_unknown and total_est_cost > settings.max_cost_usd:
            return {
                "requires_confirmation": True,
                "estimate": {
                    "total_calls": total_calls,
                    "estimated_max_cost_usd": round(total_est_cost, 6),
                    "max_cost_limit_usd": settings.max_cost_usd,
                },
            }

    runs = []
    for label, sys_p, usr_p in configs:
        run = await execute_eval(
            provider=provider,
            config=EvalRunConfig(
                prompt_name=f"cot_lab:{label}",
                system_prompt=sys_p,
                user_prompt=usr_p,
                dataset_id=dataset["id"],
                provider_name=provider.provider_name,
                model_id=model_id,
                temperature=0.0,
            ),
            cases=cases,
            settings=settings,
            eval_repo=eval_repo,
        )
        runs.append(run)

    comparison = compare_eval_runs(runs)
    return {
        "requires_confirmation": False,
        "lab_type": "cot",
        "dataset_name": dataset["name"],
        "case_count": len(cases),
        "comparison": comparison,
        "note": (
            "Some current models perform internal reasoning by default, so explicit step-by-step "
            "prompting may show no accuracy gain or higher output token cost. Judge solely from the measured numbers above."
        ),
    }


def _extract_consensus_key(text: str, grader_type: str) -> str:
    if grader_type == "numeric_tolerance":
        try:
            num = _extract_number(text)
            return str(int(num)) if num.is_integer() else f"{num:.6g}"
        except Exception:
            pass
    if grader_type == "normalized_label":
        return _normalize_label_text(text) or text.strip()
    m = re.search(r"final\s+answer\s*[:=]\s*(.+)$", text.strip(), re.IGNORECASE | re.MULTILINE)
    if m:
        return m.group(1).strip()
    lines = [ln.strip() for ln in text.strip().splitlines() if ln.strip()]
    return lines[-1] if lines else ""


async def run_self_consistency_lab(
    *,
    provider: ModelProvider,
    model_id: str,
    system_prompt: str,
    user_prompt: str,
    num_samples: int,
    temperature: float,
    expected: Optional[Any],
    grader_type: str,
    grader_config: Dict[str, Any],
    settings: Settings,
) -> Dict[str, Any]:
    sem = asyncio.Semaphore(max(1, settings.max_concurrency))

    async def _sample_one(idx: int) -> Dict[str, Any]:
        req = ModelRequest(
            model_id=model_id,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            temperature=temperature,
            timeout_s=settings.request_timeout_s,
        )
        async with sem:
            try:
                resp = await provider.generate(req)
                ans_key = _extract_consensus_key(resp.text, grader_type)
                return {
                    "sample_index": idx + 1,
                    "raw_output": resp.text,
                    "extracted_answer": ans_key,
                    "input_tokens": resp.usage.input_tokens,
                    "output_tokens": resp.usage.output_tokens,
                    "thinking_tokens": resp.usage.thinking_tokens,
                    "latency_ms": resp.latency_ms,
                    "cost_usd": resp.usage.estimated_cost_usd,
                    "error": None,
                }
            except Exception as exc:
                return {
                    "sample_index": idx + 1,
                    "raw_output": "",
                    "extracted_answer": "",
                    "input_tokens": None,
                    "output_tokens": None,
                    "thinking_tokens": None,
                    "latency_ms": None,
                    "cost_usd": None,
                    "error": str(exc),
                }

    samples = await asyncio.gather(*[_sample_one(i) for i in range(num_samples)])
    valid_answers = [s["extracted_answer"] for s in samples if not s["error"] and s["extracted_answer"]]

    if valid_answers:
        counts = Counter(valid_answers)
        winner_answer, winner_votes = counts.most_common(1)[0]
        agreement_ratio = round(winner_votes / len(samples), 4)
        vote_tally = [{"answer": ans, "votes": cnt} for ans, cnt in counts.most_common()]
    else:
        winner_answer, winner_votes, agreement_ratio, vote_tally = "", 0, 0.0, []

    baseline_grade = None
    consensus_grade = None
    if expected is not None and str(expected).strip() != "":
        if samples and not samples[0]["error"]:
            g_base = await grade_case(
                grader_type=grader_type,
                output=samples[0]["raw_output"],
                expected=expected,
                grader_config=grader_config,
            )
            baseline_grade = g_base.model_dump()
        if winner_answer:
            g_cons = await grade_case(
                grader_type=grader_type,
                output=winner_answer,
                expected=expected,
                grader_config=grader_config,
            )
            consensus_grade = g_cons.model_dump()

    costs = [s["cost_usd"] for s in samples if s["cost_usd"] is not None]
    total_cost = round(sum(costs), 8) if len(costs) == len(samples) and costs else None
    lats = [s["latency_ms"] for s in samples if s["latency_ms"] is not None]
    total_in = sum(s["input_tokens"] for s in samples if s["input_tokens"] is not None)
    total_out = sum(s["output_tokens"] for s in samples if s["output_tokens"] is not None)

    return {
        "lab_type": "self_consistency",
        "is_fake": provider.is_fake,
        "provider": provider.provider_name,
        "model_id": model_id,
        "num_samples": num_samples,
        "temperature": temperature,
        "winner_answer": winner_answer,
        "winner_votes": winner_votes,
        "agreement_ratio": agreement_ratio,
        "vote_tally": vote_tally,
        "baseline_sample_grade": baseline_grade,
        "consensus_grade": consensus_grade,
        "total_input_tokens": total_in,
        "total_output_tokens": total_out,
        "total_cost_usd": total_cost,
        "mean_latency_ms": round(sum(lats) / len(lats), 2) if lats else None,
        "samples": samples,
    }


async def run_prompt_chain(
    *,
    provider: ModelProvider,
    model_id: str,
    steps: List[ChainStepSpec],
    initial_vars: Dict[str, str],
    escape_delimiters: bool,
    settings: Settings,
) -> Dict[str, Any]:
    if not steps:
        raise ValueError("Prompt chain must contain at least one step.")

    context_vars: Dict[str, str] = dict(initial_vars)
    step_outputs: List[Dict[str, Any]] = []
    total_in = 0
    total_out = 0
    total_latency = 0.0
    costs: List[Optional[float]] = []

    for idx, step in enumerate(steps, start=1):
        rendered_user = render_single_pass(
            step.user_prompt,
            context_vars,
            escape_delimiters=escape_delimiters,
        )
        req = ModelRequest(
            model_id=model_id,
            system_prompt=step.system_prompt,
            user_prompt=rendered_user,
            temperature=step.temperature,
            max_output_tokens=step.max_output_tokens,
            timeout_s=settings.request_timeout_s,
        )
        resp = await provider.generate(req)
        context_vars["prev_output"] = resp.text
        context_vars[f"step_{idx}_output"] = resp.text

        if resp.usage.input_tokens is not None:
            total_in += resp.usage.input_tokens
        if resp.usage.output_tokens is not None:
            total_out += resp.usage.output_tokens
        total_latency += resp.latency_ms
        costs.append(resp.usage.estimated_cost_usd)

        step_outputs.append(
            {
                "step_index": idx,
                "name": step.name,
                "rendered_user_prompt": rendered_user,
                "output_text": resp.text,
                "usage": resp.usage.model_dump(),
                "latency_ms": resp.latency_ms,
            }
        )

    all_cost_known = all(c is not None for c in costs)
    total_cost = round(sum(c for c in costs if c is not None), 8) if all_cost_known and costs else None

    return {
        "lab_type": "prompt_chain",
        "is_fake": provider.is_fake,
        "provider": provider.provider_name,
        "model_id": model_id,
        "steps": step_outputs,
        "final_output": step_outputs[-1]["output_text"],
        "total_input_tokens": total_in,
        "total_output_tokens": total_out,
        "total_latency_ms": round(total_latency, 2),
        "total_cost_usd": total_cost,
    }
