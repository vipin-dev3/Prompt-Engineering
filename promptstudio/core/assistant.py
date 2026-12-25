"""Prompt Assistant: static Structure Checks (no score) + Prompt Optimizer reuse."""

import difflib
import re
from typing import Any, Dict, List, Optional

from pydantic import BaseModel

from promptstudio.core.optimizer import optimize_prompt
from promptstudio.core.templates import extract_variables
from promptstudio.providers.base import ModelProvider


class StructureFinding(BaseModel):
    check_id: str
    title: str
    status: str  # "present" | "missing" | "note"
    detail: str


def run_structure_checks(system_prompt: str, user_prompt: str) -> Dict[str, Any]:
    """Deterministic static structure checks returning findings only (never a reliability score)."""
    combined = f"{system_prompt}\n{user_prompt}".strip()
    findings: List[StructureFinding] = []

    if not combined:
        return {
            "findings": [
                StructureFinding(
                    check_id="non_empty",
                    title="Prompt Content",
                    status="missing",
                    detail="Both system and user prompts are empty.",
                ).model_dump()
            ],
            "note": "Structure checks inspect static layout only and never assign a reliability score.",
        }

    # 1. System / Role separation
    has_system = bool(system_prompt.strip())
    has_role_phrase = bool(re.search(r"\b(you are|act as|role:|persona:)\b", combined, re.I))
    findings.append(
        StructureFinding(
            check_id="role_separation",
            title="System Role / Boundary",
            status="present" if (has_system or has_role_phrase) else "missing",
            detail=(
                "System instructions or explicit role framing detected."
                if (has_system or has_role_phrase)
                else "Consider putting invariant role/rules in the System Prompt separate from User data."
            ),
        )
    )

    # 2. Task specificity (imperative verb + multi-word context)
    has_task = bool(
        re.search(
            r"\b(extract|classify|analyze|summarize|translate|generate|calculate|evaluate|convert|write|answer|solve)\b\s+\S+",
            combined,
            re.I,
        )
    )
    findings.append(
        StructureFinding(
            check_id="task_instruction",
            title="Explicit Task Instruction",
            status="present" if has_task else "missing",
            detail=(
                "Action verb with target object detected."
                if has_task
                else "State an explicit action verb and target (e.g., 'Classify the message into...')."
            ),
        )
    )

    # 3. Constraints & fallback behavior
    has_constraints = bool(
        re.search(
            r"\b(do not|must not|never|only|strictly|if unknown|if missing|null|maximum|at most|constraints?:)\b",
            combined,
            re.I,
        )
    )
    findings.append(
        StructureFinding(
            check_id="constraints_fallback",
            title="Constraints & Fallback Rules",
            status="present" if has_constraints else "missing",
            detail=(
                "Constraint or fallback rule phrasing detected."
                if has_constraints
                else "Add negative constraints and an explicit fallback for missing/ambiguous inputs."
            ),
        )
    )

    # 4. Variable isolation / delimiters
    vars_found = extract_variables(user_prompt)
    delimited_blocks = re.findall(
        r"<([a-zA-Z0-9_\-]+)>(.*?)</\1>|```[^\n]*\n(.*?)```",
        user_prompt,
        re.DOTALL,
    )
    delimited_text = "\n".join(b[1] or b[2] for b in delimited_blocks)
    unwrapped_vars = [
        v for v in vars_found if not re.search(rf"\{{\{{\s*{re.escape(v)}\s*\}}\}}", delimited_text)
    ]
    has_delimiters = bool(delimited_blocks)
    if unwrapped_vars:
        findings.append(
            StructureFinding(
                check_id="input_delimiters",
                title="Input Boundary Delimiters",
                status="missing",
                detail=(
                    f"Template variable(s) {', '.join(unwrapped_vars)} are not wrapped inside XML/code delimiters. "
                    "Wrap untrusted variables in tags like <input_data>{{var}}</input_data>."
                ),
            )
        )
    else:
        findings.append(
            StructureFinding(
                check_id="input_delimiters",
                title="Input Boundary Delimiters",
                status="present" if has_delimiters else "note",
                detail=(
                    "All template variables are enclosed inside boundary delimiters."
                    if (has_delimiters and vars_found)
                    else (
                        "Boundary delimiters detected."
                        if has_delimiters
                        else "No template variables detected."
                    )
                ),
            )
        )

    # 5. Output contract
    has_contract = bool(
        re.search(
            r"\b(json|yaml|csv|markdown|schema|exact format|output only|reply with|final answer:)\b",
            combined,
            re.I,
        )
    )
    findings.append(
        StructureFinding(
            check_id="output_contract",
            title="Output Contract",
            status="present" if has_contract else "missing",
            detail=(
                "Explicit output format or marker detected."
                if has_contract
                else "Specify the exact output format (e.g., JSON keys, label set, or 'Final Answer: <value>')."
            ),
        )
    )

    # 6. Ambiguity anti-patterns
    if re.search(r"\b(etc\.?|and so on|as best as you can|anything else)\b", combined, re.I):
        findings.append(
            StructureFinding(
                check_id="ambiguity_phrase",
                title="Open-Ended Phrasing",
                status="note",
                detail="Found open-ended phrasing ('etc.', 'and so on', or 'as best as you can'); replace with explicit criteria.",
            )
        )

    return {
        "findings": [f.model_dump() for f in findings],
        "note": "Static structure checks report structural observations only — run an evaluation to measure actual accuracy.",
    }


async def critique_and_rewrite_prompt(
    *,
    provider: ModelProvider,
    model_id: str,
    system_prompt: str,
    user_prompt: str,
    goal: str = "",
    failure_examples: Optional[List[Dict[str, Any]]] = None,
    timeout_s: float = 60.0,
) -> Dict[str, Any]:
    """Reuse the 7-step Prompt Optimizer for rewrites, critique findings, and verification."""
    effective_goal = goal.strip()
    if system_prompt.strip():
        sys_note = f"Keep compatibility with system_prompt context: {system_prompt.strip()}"
        effective_goal = f"{effective_goal}\n{sys_note}".strip()

    opt = await optimize_prompt(
        provider=provider,
        model_id=model_id,
        original_prompt=user_prompt,
        goal=effective_goal,
        failure_examples=failure_examples,
        timeout_s=timeout_s,
    )

    analysis = opt.get("analysis") or {}
    critique: List[str] = []
    for label, key in (
        ("Filler", "filler"),
        ("Repetition", "repetition"),
        ("Vague wording", "vague_wording"),
        ("Contradictions", "contradictions"),
        ("Missing info", "missing_information"),
    ):
        items = analysis.get(key) or []
        if items:
            critique.append(f"{label}: {'; '.join(items)}")
    if opt.get("clarifying_question"):
        critique.append(f"Open question: {opt['clarifying_question']}")
    if not critique:
        critique.append(opt.get("explanation_note") or "Prompt analyzed via Prompt Optimizer.")

    changes: List[Dict[str, str]] = []
    if opt.get("structure_rationale"):
        changes.append({"change": "Clarity & structure", "rationale": opt["structure_rationale"]})
    for a in opt.get("assumptions") or []:
        changes.append({"change": "Open assumption", "rationale": a})
    mv = (opt.get("verification") or {}).get("model_verify") or {}
    if mv.get("verdict_summary"):
        changes.append({"change": "Meaning verification", "rationale": mv["verdict_summary"]})
    if not changes:
        changes.append(
            {
                "change": "Token & intent check",
                "rationale": opt.get("explanation_note", "No changes required."),
            }
        )

    rewritten_sys = system_prompt
    rewritten_user = opt["rewritten_prompt"]

    sys_diff = "".join(
        difflib.unified_diff(
            system_prompt.splitlines(keepends=True),
            rewritten_sys.splitlines(keepends=True),
            fromfile="original/system_prompt",
            tofile="proposed/system_prompt",
        )
    )
    user_diff = opt.get("diff") or "".join(
        difflib.unified_diff(
            user_prompt.splitlines(keepends=True),
            rewritten_user.splitlines(keepends=True),
            fromfile="original/user_prompt",
            tofile="proposed/user_prompt",
        )
    )

    usage = opt.get("optimizer_usage") or {}
    return {
        "is_fake": opt["is_fake"],
        "provider": opt["provider"],
        "model_id": opt["model_id"],
        "critique": critique,
        "rewritten_system_prompt": rewritten_sys,
        "rewritten_user_prompt": rewritten_user,
        "changes": changes,
        "system_diff": sys_diff,
        "user_diff": user_diff,
        "usage": {
            "input_tokens": usage.get("input_tokens"),
            "output_tokens": usage.get("output_tokens"),
            "thinking_tokens": usage.get("thinking_tokens"),
            "total_tokens": usage.get("total_tokens"),
            "estimated_cost_usd": usage.get("estimated_cost_usd"),
        },
        "latency_ms": usage.get("total_latency_ms"),
        "token_report": opt.get("token_report"),
        "verification": opt.get("verification"),
        "unchanged": opt.get("unchanged", False),
        "explanation_note": opt.get("explanation_note", ""),
        "auto_accepted": False,
    }
