"""7-step Evidence-Based Prompt Optimizer:
1. Analyze (filler, repetition, vague wording, contradictions, missing info)
2. Extract intent (task, inputs, constraints, output format, specific details)
3. Rewrite (plain direct instructions, keep language, leave pasted code/data intact)
4. Resolve conflicts openly (ask one short question OR state explicit assumptions)
5. Verify meaning (separate model call + deterministic detail check + retry once)
6. Report (side-by-side diff, provider count_tokens, % change, optimizer tokens)
7. Prove it (optional "Run both" comparison on the same model)
"""

import difflib
import json
import re
from typing import Any, Dict, List, Optional, Tuple

from pydantic import BaseModel, Field

from promptstudio.core.config import compute_cost_usd
from promptstudio.core.graders import _extract_json_value
from promptstudio.core.templates import extract_variables, render_single_pass
from promptstudio.providers.base import ModelProvider, ModelRequest, ModelResponse

_URL_RE = re.compile(r"https?://[^\s<>\"'`\)\]]+")
_CODE_BLOCK_RE = re.compile(r"```[a-zA-Z0-9_\-]*\n(.*?)```", re.DOTALL)
_QUOTED_RE = re.compile(r"""(?:"([^"\n]{2,60})"|'([^'\n]{2,60})')""")
_NUMBER_RE = re.compile(r"(?<![A-Za-z_])(?:\$|€|£)?\d[\d,]*(?:\.\d+)?%?")
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")

# Multi-word capitalized names / proper identifiers (trimmed of leading sentence-starter verbs/determiners)
_PROPER_NAME_RE = re.compile(r"\b([A-Z][a-z]{1,25}(?:\s+[A-Z][a-z]{1,25})+)\b")
_SENTENCE_STARTER_WORDS = {
    "a",
    "an",
    "always",
    "analyze",
    "ask",
    "basically",
    "check",
    "classify",
    "compare",
    "contact",
    "convert",
    "do",
    "ensure",
    "explain",
    "extract",
    "for",
    "from",
    "hello",
    "hey",
    "hi",
    "if",
    "keep",
    "kindly",
    "let",
    "list",
    "make",
    "my",
    "never",
    "only",
    "our",
    "please",
    "read",
    "reply",
    "respond",
    "review",
    "send",
    "summarize",
    "tell",
    "thank",
    "that",
    "the",
    "this",
    "use",
    "using",
    "when",
    "with",
    "write",
    "you",
    "your",
}
_COMMON_PHRASE_STOPWORDS = {
    "Do Not",
    "Must Not",
    "Make Sure",
    "User Input",
    "Output Format",
    "Please Help",
    "Let Me",
    "Thank You",
    "Hello World",
    "Best Regards",
    "Step By",
}


def _clean_proper_name(phrase: str) -> Optional[str]:
    words = phrase.split()
    while len(words) >= 2 and words[0].lower() in _SENTENCE_STARTER_WORDS:
        words.pop(0)
    if len(words) < 2:
        return None
    cleaned = " ".join(words)
    if cleaned in _COMMON_PHRASE_STOPWORDS:
        return None
    return cleaned


class AnalysisReport(BaseModel):
    already_clear: bool = False
    filler: List[str] = Field(default_factory=list)
    repetition: List[str] = Field(default_factory=list)
    vague_wording: List[str] = Field(default_factory=list)
    contradictions: List[str] = Field(default_factory=list)
    missing_information: List[str] = Field(default_factory=list)


class IntentExtraction(BaseModel):
    language: str = "English"
    task: str
    inputs: List[str] = Field(default_factory=list)
    constraints: List[str] = Field(default_factory=list)
    output_format: str = "Unspecified"
    names: List[str] = Field(default_factory=list)
    numbers: List[str] = Field(default_factory=list)
    dates: List[str] = Field(default_factory=list)
    negations: List[str] = Field(default_factory=list)
    examples: List[str] = Field(default_factory=list)
    urls: List[str] = Field(default_factory=list)
    variables: List[str] = Field(default_factory=list)
    preserved_data_or_code: List[str] = Field(default_factory=list)


class AnalyzeAndExtractSchema(BaseModel):
    analysis: AnalysisReport
    intent: IntentExtraction


class RewriteSchema(BaseModel):
    unchanged: bool = False
    rewritten_prompt: str
    clarifying_question: Optional[str] = None
    assumptions: List[str] = Field(default_factory=list)
    longer_reason: Optional[str] = None
    structure_rationale: str = ""


class VerifyMeaningSchema(BaseModel):
    meaning_preserved: bool
    lost_items: List[str] = Field(default_factory=list)
    changed_items: List[str] = Field(default_factory=list)
    added_requirements: List[str] = Field(default_factory=list)
    verdict_summary: str


def extract_deterministic_details(
    text: str,
    required_details: Optional[List[str]] = None,
) -> Dict[str, List[str]]:
    """Extract variables, URLs, numbers, emails, quoted/proper names, and fenced code blocks."""
    variables = extract_variables(text)
    urls = sorted({m.group(0).rstrip(".,;:") for m in _URL_RE.finditer(text)})
    emails = sorted({m.group(0) for m in _EMAIL_RE.finditer(text)})

    # Strip variables and fenced code blocks temporarily when scanning numbers/names inside instructions,
    # while checking fenced code blocks verbatim separately.
    code_blocks = [m.group(1).strip("\r\n") for m in _CODE_BLOCK_RE.finditer(text) if m.group(1).strip()]

    text_without_urls = _URL_RE.sub(" ", text)
    numbers: List[str] = []
    seen_nums: set[str] = set()
    for m in _NUMBER_RE.finditer(text_without_urls):
        token = m.group(0)
        if token not in seen_nums:
            seen_nums.add(token)
            numbers.append(token)

    names: List[str] = []
    seen_names: set[str] = set()
    for em in emails:
        if em not in seen_names:
            seen_names.add(em)
            names.append(em)
    for m in _QUOTED_RE.finditer(text):
        q = (m.group(1) or m.group(2) or "").strip()
        if q and len(q) >= 2 and q not in seen_names and "{{" not in q:
            seen_names.add(q)
            names.append(q)
    for m in _PROPER_NAME_RE.finditer(text):
        pn = _clean_proper_name(m.group(1).strip())
        if pn and pn not in seen_names:
            seen_names.add(pn)
            names.append(pn)
    for req in required_details or []:
        r_clean = str(req).strip()
        if r_clean and r_clean not in seen_names:
            seen_names.add(r_clean)
            names.append(r_clean)

    return {
        "variables": variables,
        "urls": urls,
        "numbers": numbers,
        "names": names,
        "code_blocks": code_blocks,
    }


def _normalize_num_for_match(num_token: str) -> str:
    return num_token.replace(",", "")


def verify_deterministic_preservation(
    original: str,
    rewritten: str,
    required_details: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Verify variables, URLs, numbers, names/literals, and pasted code blocks survived."""
    extracted = extract_deterministic_details(original, required_details=required_details)
    rewritten_vars = set(extract_variables(rewritten))
    rewritten_norm_num = rewritten.replace(",", "")
    rewritten_lower = rewritten.lower()

    missing_vars = [v for v in extracted["variables"] if v not in rewritten_vars]
    missing_urls = [u for u in extracted["urls"] if u not in rewritten]
    missing_numbers = [
        n
        for n in extracted["numbers"]
        if n not in rewritten and _normalize_num_for_match(n) not in rewritten_norm_num
    ]
    missing_names = [nm for nm in extracted["names"] if nm.lower() not in rewritten_lower]
    missing_code_blocks = [cb for cb in extracted["code_blocks"] if cb not in rewritten]

    passed = not (missing_vars or missing_urls or missing_numbers or missing_names or missing_code_blocks)
    return {
        "passed": passed,
        "checked": extracted,
        "missing_variables": missing_vars,
        "missing_urls": missing_urls,
        "missing_numbers": missing_numbers,
        "missing_names": missing_names,
        "missing_code_blocks": missing_code_blocks,
    }


def _parse_schema_response(resp: ModelResponse, schema_cls: type[BaseModel]) -> Any:
    raw = resp.text.strip()
    try:
        return schema_cls.model_validate_json(raw)
    except Exception:
        parsed, err = _extract_json_value(raw)
        if err is not None:
            raise ValueError(f"Optimizer model call returned invalid JSON: {err}")
        return schema_cls.model_validate(parsed)


def _accumulate_usage(responses: List[Tuple[str, ModelResponse]], model_id: str) -> Dict[str, Any]:
    total_in = 0
    total_out = 0
    total_think = 0
    total_tokens = 0
    total_latency = 0.0
    has_in = False
    has_out = False
    has_think = False
    has_total = False

    steps = []
    for idx, (label, resp) in enumerate(responses, 1):
        u = resp.usage
        if u.input_tokens is not None:
            total_in += u.input_tokens
            has_in = True
        if u.output_tokens is not None:
            total_out += u.output_tokens
            has_out = True
        if u.thinking_tokens is not None:
            total_think += u.thinking_tokens
            has_think = True
        if u.total_tokens is not None:
            total_tokens += u.total_tokens
            has_total = True
        total_latency += resp.latency_ms
        steps.append(
            {
                "step": label,
                "call_index": idx,
                "model_id": resp.model_id,
                "input_tokens": u.input_tokens,
                "output_tokens": u.output_tokens,
                "thinking_tokens": u.thinking_tokens,
                "total_tokens": u.total_tokens,
                "latency_ms": resp.latency_ms,
                "estimated_cost_usd": u.estimated_cost_usd,
            }
        )

    eff_in = total_in if has_in else None
    eff_out = (total_out + total_think) if (has_out or has_think) else None
    total_cost = compute_cost_usd(model_id, eff_in, eff_out)

    return {
        "call_count": len(responses),
        "input_tokens": total_in if has_in else None,
        "output_tokens": total_out if has_out else None,
        "thinking_tokens": total_think if has_think else None,
        "total_tokens": total_tokens if has_total else None,
        "estimated_cost_usd": total_cost,
        "total_latency_ms": round(total_latency, 2),
        "calls": steps,
    }


def _build_line_diff(original: str, rewritten: str) -> str:
    return "\n".join(
        difflib.unified_diff(
            original.splitlines(),
            rewritten.splitlines(),
            fromfile="original",
            tofile="optimized",
            lineterm="",
        )
    )


async def optimize_prompt(
    *,
    provider: ModelProvider,
    model_id: str,
    original_prompt: str,
    conflict_answer: str = "",
    required_details: Optional[List[str]] = None,
    goal: str = "",
    failure_examples: Optional[List[Dict[str, Any]]] = None,
    timeout_s: float = 60.0,
) -> Dict[str, Any]:
    """Execute the 7-step Prompt Optimizer pipeline using real provider calls."""
    if not original_prompt.strip():
        raise ValueError("Prompt text must not be empty.")

    tracked_calls: List[Tuple[str, ModelResponse]] = []
    det_extracted = extract_deterministic_details(original_prompt, required_details=required_details)

    extra_context = ""
    if goal.strip():
        extra_context += f"\nOptimization Goal: {goal.strip()}"
    if failure_examples:
        extra_context += (
            f"\nObserved Failure Examples:\n{json.dumps(failure_examples[:5], ensure_ascii=False, indent=2)}"
        )

    # --- Steps 1 & 2: Analyze + Extract Intent ---
    analyze_sys = (
        "You are a prompt analysis and intent extraction engine. "
        "Do not rewrite the prompt yet. Carefully audit the prompt and extract all concrete requirements. "
        "Return strict JSON matching the requested schema."
    )
    analyze_user = (
        "Analyze the user's prompt below and extract every detail.\n\n"
        "Checklist:\n"
        "1. filler: conversational fluff, apologies, redundant pleasantries.\n"
        "2. repetition: instructions repeated in different words.\n"
        "3. vague_wording: subjective or ambiguous terms ('good', 'nice', 'etc.', 'a lot').\n"
        "4. contradictions: conflicting constraints (e.g., 'very short but exhaustive detail').\n"
        "5. missing_information: omitted format, audience, criteria, or bounds that would force guessing.\n"
        "6. already_clear: true ONLY if the prompt is already concise, unambiguous, free of fluff/contradictions, and needs no rewrite.\n"
        "7. intent: extract language, task, inputs, constraints, output_format, names, numbers, dates, negations, examples, urls, variables ({{var}}), and pasted data/code blocks that must remain verbatim.\n\n"
        f"{extra_context}\n\n"
        f"<original_prompt>\n{original_prompt}\n</original_prompt>"
    )
    analyze_resp = await provider.generate(
        ModelRequest(
            model_id=model_id,
            system_prompt=analyze_sys,
            user_prompt=analyze_user,
            temperature=0.0,
            response_schema=AnalyzeAndExtractSchema.model_json_schema(),
            timeout_s=timeout_s,
        )
    )
    tracked_calls.append(("analyze_and_extract", analyze_resp))
    analyzed: AnalyzeAndExtractSchema = _parse_schema_response(analyze_resp, AnalyzeAndExtractSchema)

    # Measure original token count cleanly using provider counter
    original_tokens = await provider.count_tokens(model_id, "", original_prompt)

    # Short-circuit cleanly if prompt is already clear (unless user passed a conflict resolution or issues exist)
    has_issues = any(
        [
            analyzed.analysis.filler,
            analyzed.analysis.repetition,
            analyzed.analysis.vague_wording,
            analyzed.analysis.contradictions,
            analyzed.analysis.missing_information,
        ]
    )
    if (
        analyzed.analysis.already_clear
        and not has_issues
        and not conflict_answer.strip()
        and not goal.strip()
        and not failure_examples
    ):
        det_check = verify_deterministic_preservation(
            original_prompt, original_prompt, required_details=required_details
        )
        usage_report = _accumulate_usage(tracked_calls, model_id)
        return {
            "provider": provider.provider_name,
            "is_fake": provider.is_fake,
            "model_id": model_id,
            "original_prompt": original_prompt,
            "rewritten_prompt": original_prompt,
            "unchanged": True,
            "analysis": analyzed.analysis.model_dump(),
            "intent": analyzed.intent.model_dump(),
            "clarifying_question": None,
            "assumptions": [],
            "longer_reason": None,
            "structure_rationale": "Original prompt is already clear and concise; returned unchanged.",
            "explanation_note": "Original prompt is already clear and direct, so no rewrite was applied.",
            "verification": {
                "passed": True,
                "retried": False,
                "attempts": 1,
                "deterministic": det_check,
                "model_verify": {
                    "meaning_preserved": True,
                    "lost_items": [],
                    "changed_items": [],
                    "added_requirements": [],
                    "verdict_summary": "Original prompt returned unchanged.",
                },
            },
            "diff": "",
            "token_report": {
                "original_input_tokens": original_tokens,
                "rewritten_input_tokens": original_tokens,
                "token_delta": 0 if original_tokens is not None else None,
                "token_change_pct": 0.0 if original_tokens is not None else None,
                "counted_by": "FakeProvider" if provider.is_fake else "provider.count_tokens",
            },
            "optimizer_usage": usage_report,
        }

    # --- Steps 3 & 4: Rewrite + Resolve Conflicts Openly ---
    async def _run_rewrite(retry_feedback: Optional[Dict[str, Any]] = None) -> RewriteSchema:
        rewrite_sys = (
            "You rewrite prompts so they mean the exact same thing in fewer tokens without losing detail.\n"
            "Rules:\n"
            "- Plain, direct instructions in the same language as the original.\n"
            "- Add structure (bullets/headers) ONLY when the prompt has multiple distinct parts where structure improves clarity.\n"
            "- Do NOT invent personas ('You are an expert...'), boilerplate, XML guardrails, or requirements the user never asked for.\n"
            "- Preserve ALL pasted data, examples, fenced code blocks, numbers, dates, names, negations, URLs, and {{variables}} verbatim.\n"
            "- If there is an unresolvable contradiction or critical gap that changes the output and no user answer was supplied, set clarifying_question to ONE short question and list any fallback assumption.\n"
            "- If minor ambiguity can be handled safely, keep clarifying_question null and list assumptions clearly.\n"
            "- If the prompt is already clear and cannot be shortened without losing meaning, set unchanged=true and copy original_prompt verbatim.\n"
            "- Return strict JSON matching the schema."
        )
        payload: Dict[str, Any] = {
            "original_prompt": original_prompt,
            "analysis": analyzed.analysis.model_dump(),
            "extracted_intent": analyzed.intent.model_dump(),
            "must_preserve_tokens": det_extracted,
        }
        if conflict_answer.strip():
            payload["user_conflict_resolution"] = conflict_answer.strip()
        if goal.strip():
            payload["optimization_goal"] = goal.strip()
        if failure_examples:
            payload["observed_failure_examples"] = failure_examples[:5]
        if retry_feedback is not None:
            payload["previous_verification_failure_fix_required"] = retry_feedback

        resp = await provider.generate(
            ModelRequest(
                model_id=model_id,
                system_prompt=rewrite_sys,
                user_prompt=json.dumps(payload, ensure_ascii=False, indent=2),
                temperature=0.0,
                response_schema=RewriteSchema.model_json_schema(),
                timeout_s=timeout_s,
            )
        )
        label = "rewrite_retry" if retry_feedback else "rewrite"
        tracked_calls.append((label, resp))
        return _parse_schema_response(resp, RewriteSchema)

    # --- Step 5: Verify Meaning (Separate Model Call + Deterministic Check) ---
    async def _run_verify(
        candidate_text: str, attempt_num: int
    ) -> Tuple[bool, VerifyMeaningSchema, Dict[str, Any]]:
        det_check = verify_deterministic_preservation(
            original_prompt, candidate_text, required_details=required_details
        )
        verify_sys = (
            "You are an independent prompt equivalence verifier. Compare the rewritten prompt against the "
            "original prompt and extracted intent. Report ANY item that was lost, altered in meaning, or "
            "added as an unrequested requirement (such as unrequested personas or rules). Be strict."
        )
        verify_payload = {
            "original_prompt": original_prompt,
            "extracted_intent": analyzed.intent.model_dump(),
            "rewritten_prompt": candidate_text,
            "user_conflict_resolution": conflict_answer.strip() or None,
        }
        verify_resp = await provider.generate(
            ModelRequest(
                model_id=model_id,
                system_prompt=verify_sys,
                user_prompt=json.dumps(verify_payload, ensure_ascii=False, indent=2),
                temperature=0.0,
                response_schema=VerifyMeaningSchema.model_json_schema(),
                timeout_s=timeout_s,
            )
        )
        tracked_calls.append((f"verify_attempt_{attempt_num}", verify_resp))
        model_verify: VerifyMeaningSchema = _parse_schema_response(verify_resp, VerifyMeaningSchema)
        passed = bool(det_check["passed"] and model_verify.meaning_preserved)
        return passed, model_verify, det_check

    rewrite_res = await _run_rewrite(retry_feedback=None)
    candidate = original_prompt if rewrite_res.unchanged else rewrite_res.rewritten_prompt
    verify_passed, model_verify, det_check = await _run_verify(candidate, attempt_num=1)

    retried = False
    attempts = 1
    if not verify_passed and not rewrite_res.unchanged:
        retried = True
        attempts = 2
        failure_feedback = {
            "model_verify": model_verify.model_dump(),
            "missing_variables": det_check["missing_variables"],
            "missing_urls": det_check["missing_urls"],
            "missing_numbers": det_check["missing_numbers"],
            "missing_names": det_check["missing_names"],
            "missing_code_blocks": det_check["missing_code_blocks"],
            "instruction": "Fix every lost/changed/missing item above and remove any unrequested additions.",
        }
        rewrite_res = await _run_rewrite(retry_feedback=failure_feedback)
        candidate = original_prompt if rewrite_res.unchanged else rewrite_res.rewritten_prompt
        verify_passed, model_verify, det_check = await _run_verify(candidate, attempt_num=2)

    unchanged = bool(rewrite_res.unchanged or candidate.strip() == original_prompt.strip())
    if unchanged:
        candidate = original_prompt

    # --- Step 6: Report ---
    rewritten_tokens = await provider.count_tokens(model_id, "", candidate)
    token_delta: Optional[int] = None
    token_change_pct: Optional[float] = None
    if original_tokens is not None and rewritten_tokens is not None:
        token_delta = rewritten_tokens - original_tokens
        if original_tokens > 0:
            token_change_pct = round((token_delta / original_tokens) * 100.0, 1)
        else:
            token_change_pct = 0.0

    longer_reason = rewrite_res.longer_reason
    explanation_parts: List[str] = []
    if unchanged:
        explanation_parts.append("Original prompt is already clear; returned unchanged.")
    elif token_delta is not None and token_delta > 0:
        reason_text = (
            longer_reason
            or "Added explicit disambiguation / resolved missing information required for reliable output."
        )
        longer_reason = reason_text
        explanation_parts.append(f"Rewrite is longer (+{token_delta} tokens): {reason_text}")
    elif token_delta is not None and token_delta < 0:
        explanation_parts.append(
            f"Reduced input tokens by {abs(token_delta)} ({abs(token_change_pct or 0.0):.1f}% shorter) while preserving meaning."
        )
    if not verify_passed:
        explanation_parts.append(
            "Warning: verification detected remaining differences even after 1 retry; review details before using."
        )

    usage_report = _accumulate_usage(tracked_calls, model_id)
    diff_text = "" if unchanged else _build_line_diff(original_prompt, candidate)

    return {
        "provider": provider.provider_name,
        "is_fake": provider.is_fake,
        "model_id": model_id,
        "original_prompt": original_prompt,
        "rewritten_prompt": candidate,
        "unchanged": unchanged,
        "analysis": analyzed.analysis.model_dump(),
        "intent": analyzed.intent.model_dump(),
        "clarifying_question": rewrite_res.clarifying_question,
        "assumptions": rewrite_res.assumptions,
        "longer_reason": longer_reason,
        "structure_rationale": rewrite_res.structure_rationale,
        "explanation_note": " ".join(explanation_parts)
        if explanation_parts
        else "Prompt rewritten for clarity and directness.",
        "verification": {
            "passed": verify_passed,
            "retried": retried,
            "attempts": attempts,
            "deterministic": det_check,
            "model_verify": model_verify.model_dump(),
        },
        "diff": diff_text,
        "token_report": {
            "original_input_tokens": original_tokens,
            "rewritten_input_tokens": rewritten_tokens,
            "token_delta": token_delta,
            "token_change_pct": token_change_pct,
            "counted_by": "FakeProvider" if provider.is_fake else "provider.count_tokens",
        },
        "optimizer_usage": usage_report,
    }


async def prove_it_run_both(
    *,
    provider: ModelProvider,
    model_id: str,
    original_prompt: str,
    rewritten_prompt: str,
    system_prompt: str = "",
    variables: Optional[Dict[str, str]] = None,
    temperature: Optional[float] = None,
    max_output_tokens: Optional[int] = None,
    thinking_level: Optional[str] = None,
    timeout_s: float = 60.0,
) -> Dict[str, Any]:
    """Step 7 (Prove it): execute original and rewritten prompts on the same model and compare."""
    var_map = variables or {}
    rendered_orig = render_single_pass(original_prompt, var_map, escape_delimiters=True)
    rendered_rew = render_single_pass(rewritten_prompt, var_map, escape_delimiters=True)

    async def _run_one(user_text: str) -> Dict[str, Any]:
        resp = await provider.generate(
            ModelRequest(
                model_id=model_id,
                system_prompt=system_prompt,
                user_prompt=user_text,
                temperature=temperature,
                max_output_tokens=max_output_tokens,
                thinking_level=thinking_level or None,
                timeout_s=timeout_s,
            )
        )
        return {
            "rendered_prompt": user_text,
            "output_text": resp.text,
            "thinking_text": resp.thinking_text,
            "input_tokens": resp.usage.input_tokens,
            "output_tokens": resp.usage.output_tokens,
            "thinking_tokens": resp.usage.thinking_tokens,
            "total_tokens": resp.usage.total_tokens,
            "latency_ms": resp.latency_ms,
            "estimated_cost_usd": resp.usage.estimated_cost_usd,
        }

    orig_res = await _run_one(rendered_orig)
    rew_res = await _run_one(rendered_rew)

    out_tok_delta: Optional[int] = None
    if orig_res["output_tokens"] is not None and rew_res["output_tokens"] is not None:
        out_tok_delta = rew_res["output_tokens"] - orig_res["output_tokens"]

    in_tok_delta: Optional[int] = None
    if orig_res["input_tokens"] is not None and rew_res["input_tokens"] is not None:
        in_tok_delta = rew_res["input_tokens"] - orig_res["input_tokens"]

    think_tok_delta: Optional[int] = None
    if orig_res["thinking_tokens"] is not None and rew_res["thinking_tokens"] is not None:
        think_tok_delta = rew_res["thinking_tokens"] - orig_res["thinking_tokens"]

    latency_delta_ms = round(rew_res["latency_ms"] - orig_res["latency_ms"], 2)

    return {
        "provider": provider.provider_name,
        "is_fake": provider.is_fake,
        "model_id": model_id,
        "original": orig_res,
        "rewritten": rew_res,
        "deltas": {
            "input_tokens": in_tok_delta,
            "output_tokens": out_tok_delta,
            "thinking_tokens": think_tok_delta,
            "latency_ms": latency_delta_ms,
        },
    }
