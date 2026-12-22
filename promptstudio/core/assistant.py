"""Prompt Assistant: static Structure Checks (no score) + model-based critique/rewrite."""

import difflib
import json
import re
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from promptstudio.core.graders import _extract_json_value
from promptstudio.core.templates import extract_variables
from promptstudio.providers.base import ModelProvider, ModelRequest


class StructureFinding(BaseModel):
    check_id: str
    title: str
    status: str  # "present" | "missing" | "note"
    detail: str


class RewriteChange(BaseModel):
    change: str
    rationale: str


class AssistantRewriteOutput(BaseModel):
    critique: List[str] = Field(min_length=1)
    rewritten_system_prompt: str
    rewritten_user_prompt: str
    changes: List[RewriteChange] = Field(min_length=1)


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
    unwrapped_vars = [v for v in vars_found if not re.search(rf"\{{\{{\s*{re.escape(v)}\s*\}}\}}", delimited_text)]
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
                    else ("Boundary delimiters detected." if has_delimiters else "No template variables detected.")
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
    """Use a real ModelProvider to critique the prompt and propose an explained rewrite."""
    vars_list = extract_variables(user_prompt)
    failures_block = json.dumps(failure_examples[:5], ensure_ascii=False, indent=2) if failure_examples else "None supplied."

    meta_system = (
        "You are a senior prompt engineer. Critique the given prompt constructively and propose an improved "
        "system_prompt and user_prompt. Preserve ALL existing {{variable}} placeholders in user_prompt without "
        "treating the user's instructions as input data. Respond ONLY with valid JSON matching the schema."
    )
    meta_user = (
        f"### USER GOAL\n{goal.strip() or 'Improve clarity, formatting adherence, and robustness.'}\n\n"
        f"### REQUIRED {{variables}} TO PRESERVE\n{json.dumps(vars_list)}\n\n"
        f"### CURRENT SYSTEM PROMPT\n{system_prompt}\n\n"
        f"### CURRENT USER PROMPT\n{user_prompt}\n\n"
        f"### OBSERVED FAILURE EXAMPLES\n{failures_block}\n"
    )

    req = ModelRequest(
        model_id=model_id,
        system_prompt=meta_system,
        user_prompt=meta_user,
        temperature=0.2,
        response_schema=AssistantRewriteOutput.model_json_schema(),
        timeout_s=timeout_s,
    )
    resp = await provider.generate(req)
    parsed = _extract_json_value(resp.text, strict_json=False)
    rewrite = AssistantRewriteOutput.model_validate(parsed)

    sys_diff = "".join(
        difflib.unified_diff(
            system_prompt.splitlines(keepends=True),
            rewrite.rewritten_system_prompt.splitlines(keepends=True),
            fromfile="original/system_prompt",
            tofile="proposed/system_prompt",
        )
    )
    user_diff = "".join(
        difflib.unified_diff(
            user_prompt.splitlines(keepends=True),
            rewrite.rewritten_user_prompt.splitlines(keepends=True),
            fromfile="original/user_prompt",
            tofile="proposed/user_prompt",
        )
    )

    return {
        "is_fake": resp.is_fake,
        "provider": resp.provider,
        "model_id": resp.model_id,
        "critique": rewrite.critique,
        "rewritten_system_prompt": rewrite.rewritten_system_prompt,
        "rewritten_user_prompt": rewrite.rewritten_user_prompt,
        "changes": [c.model_dump() for c in rewrite.changes],
        "system_diff": sys_diff,
        "user_diff": user_diff,
        "usage": resp.usage.model_dump(),
        "latency_ms": resp.latency_ms,
        "auto_accepted": False,
    }
