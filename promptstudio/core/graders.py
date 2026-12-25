"""Deterministic and LLM-judge graders for PromptStudio evaluations."""

import json
import math
import re
from typing import Any, Dict, Optional

import jsonschema
from pydantic import BaseModel, Field

from promptstudio.core.sql_sandbox import DEFAULT_ECOMMERCE_SEED_SQL, execute_sandboxed_sql
from promptstudio.providers.base import ModelProvider, ModelRequest, UsageStats


class GradeResult(BaseModel):
    passed: bool
    score: float = Field(ge=0.0, le=1.0)
    reason: str
    grader_type: str
    judge_usage: Optional[UsageStats] = None
    judge_latency_ms: Optional[float] = None


class _JudgeOutput(BaseModel):
    passed: bool
    score: float = Field(ge=0.0, le=1.0)
    reason: str


def _strip_markdown_fences(raw: str) -> str:
    text = raw.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL | re.IGNORECASE)
    if fence:
        return fence.group(1).strip()
    return text


def _extract_json_value(raw: str, *, strict_json: bool = False) -> Any:
    text = raw.strip() if strict_json else _strip_markdown_fences(raw)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        if strict_json:
            raise
        # Try locating first JSON object or array substring
        start_obj = text.find("{")
        start_arr = text.find("[")
        starts = [idx for idx in (start_obj, start_arr) if idx != -1]
        if not starts:
            raise
        start = min(starts)
        end_char = "}" if text[start] == "{" else "]"
        end = text.rfind(end_char)
        if end == -1 or end <= start:
            raise
        return json.loads(text[start : end + 1])


def _normalize_label_text(val: str) -> str:
    cleaned = re.sub(r"[\s\-]+", "_", val.strip().upper())
    cleaned = re.sub(r"[^A-Z0-9_]", "", cleaned)
    return cleaned.strip("_")


def _extract_number(raw: str) -> float:
    text = raw.strip()
    # 1) Try JSON object with numeric field
    try:
        parsed = _extract_json_value(text, strict_json=False)
        if isinstance(parsed, (int, float)) and not isinstance(parsed, bool):
            return float(parsed)
        if isinstance(parsed, dict):
            for key in ("answer", "final_answer", "value", "result"):
                if (
                    key in parsed
                    and isinstance(parsed[key], (int, float))
                    and not isinstance(parsed[key], bool)
                ):
                    return float(parsed[key])
                if key in parsed and isinstance(parsed[key], str):
                    text = parsed[key]
                    break
    except Exception:
        pass

    # 2) Prefer explicit final-answer markers
    marker = re.search(
        r"(?:final\s+answer|answer|result|####)\s*[:=]?\s*\$?\s*(-?[\d,]+(?:\.\d+)?)",
        text,
        re.IGNORECASE,
    )
    if marker:
        return float(marker.group(1).replace(",", ""))

    # 3) Fallback to last number in text
    nums = re.findall(r"-?[\d,]+(?:\.\d+)?", text)
    valid_nums = [n for n in nums if any(ch.isdigit() for ch in n)]
    if not valid_nums:
        raise ValueError("No numeric value found in model output.")
    return float(valid_nums[-1].replace(",", ""))


def _check_expected_subset(actual: Any, expected: Any, path: str = "$") -> Optional[str]:
    if isinstance(expected, dict):
        if not isinstance(actual, dict):
            return f"Expected object at {path}, got {type(actual).__name__}."
        for k, v in expected.items():
            if k not in actual:
                return f"Missing expected key '{path}.{k}'."
            err = _check_expected_subset(actual[k], v, path=f"{path}.{k}")
            if err:
                return err
        return None
    if isinstance(expected, list):
        if not isinstance(actual, list):
            return f"Expected list at {path}, got {type(actual).__name__}."
        if len(actual) != len(expected):
            return f"Length mismatch at {path}: expected {len(expected)}, got {len(actual)}."
        # Order-insensitive comparison for lists of strings/dicts where helpful
        if all(isinstance(x, str) for x in expected) and all(isinstance(y, str) for y in actual):
            if sorted(x.strip().lower() for x in actual) != sorted(x.strip().lower() for x in expected):
                return f"List values mismatch at {path}: expected {expected}, got {actual}."
            return None
        for idx, (a_item, e_item) in enumerate(zip(actual, expected)):
            err = _check_expected_subset(a_item, e_item, path=f"{path}[{idx}]")
            if err:
                return err
        return None
    if isinstance(expected, str):
        if not isinstance(actual, str) or actual.strip().lower() != expected.strip().lower():
            return f"Mismatch at {path}: expected '{expected}', got '{actual}'."
        return None
    if isinstance(expected, (int, float)) and not isinstance(expected, bool):
        if not isinstance(actual, (int, float)) or isinstance(actual, bool):
            return f"Expected number at {path}, got '{actual}'."
        if not math.isclose(float(actual), float(expected), rel_tol=1e-4, abs_tol=1e-4):
            return f"Numeric mismatch at {path}: expected {expected}, got {actual}."
        return None
    if actual != expected:
        return f"Mismatch at {path}: expected {expected!r}, got {actual!r}."
    return None


def grade_exact_match(
    output: str,
    expected: Any,
    config: Dict[str, Any],
) -> GradeResult:
    strip = config.get("strip", True)
    case_sensitive = config.get("case_sensitive", True)
    exp_str = str(expected)
    act_str = output
    if strip:
        exp_str = exp_str.strip()
        act_str = act_str.strip()
    if not case_sensitive:
        exp_str = exp_str.lower()
        act_str = act_str.lower()
    ok = act_str == exp_str
    return GradeResult(
        passed=ok,
        score=1.0 if ok else 0.0,
        reason="Exact match." if ok else f"Expected {exp_str!r}, got {act_str!r}.",
        grader_type="exact_match",
    )


def grade_normalized_label(
    output: str,
    expected: Any,
    config: Dict[str, Any],
) -> GradeResult:
    candidate_raw = output.strip()
    # Extract from JSON {"label": "..."} if JSON output was produced
    try:
        parsed = _extract_json_value(candidate_raw, strict_json=False)
        if isinstance(parsed, dict):
            for key in ("label", "classification", "category", "answer"):
                if key in parsed and isinstance(parsed[key], str):
                    candidate_raw = parsed[key]
                    break
    except Exception:
        # Handle "Label: SARCASTIC_NEGATIVE"
        m = re.search(
            r"(?:label|category|classification|answer)\s*[:=]\s*([A-Za-z0-9_\- ]+)", candidate_raw, re.I
        )
        if m:
            candidate_raw = m.group(1)

    norm_actual = _normalize_label_text(candidate_raw)
    allowed = [_normalize_label_text(str(expected))]
    for alias in config.get("allowed_aliases", []):
        allowed.append(_normalize_label_text(str(alias)))

    ok = norm_actual in allowed and norm_actual != ""
    return GradeResult(
        passed=ok,
        score=1.0 if ok else 0.0,
        reason=(
            f"Normalized label '{norm_actual}' matched expected."
            if ok
            else f"Normalized label '{norm_actual}' did not match expected {allowed[0]!r}."
        ),
        grader_type="normalized_label",
    )


def grade_regex(
    output: str,
    expected: Any,
    config: Dict[str, Any],
) -> GradeResult:
    pattern = str(config.get("pattern") or expected)
    flags = 0
    if config.get("ignore_case", True):
        flags |= re.IGNORECASE
    if config.get("multiline", False):
        flags |= re.MULTILINE
    if config.get("dotall", False):
        flags |= re.DOTALL

    fullmatch = bool(config.get("fullmatch", False))
    matched = re.fullmatch(pattern, output.strip(), flags) if fullmatch else re.search(pattern, output, flags)
    ok = matched is not None
    return GradeResult(
        passed=ok,
        score=1.0 if ok else 0.0,
        reason=f"Matched regex /{pattern}/." if ok else f"Output did not match regex /{pattern}/.",
        grader_type="regex",
    )


def grade_json_schema(
    output: str,
    expected: Any,
    config: Dict[str, Any],
) -> GradeResult:
    strict_json = bool(config.get("strict_json", False))
    try:
        parsed = _extract_json_value(output, strict_json=strict_json)
    except Exception as exc:
        return GradeResult(
            passed=False,
            score=0.0,
            reason=f"Invalid JSON output: {exc}",
            grader_type="json_schema",
        )

    schema = config.get("schema")
    if schema:
        try:
            jsonschema.validate(instance=parsed, schema=schema)
        except jsonschema.ValidationError as exc:
            return GradeResult(
                passed=False,
                score=0.0,
                reason=f"JSON Schema validation failed: {exc.message}",
                grader_type="json_schema",
            )

    if expected is not None and config.get("check_expected", True):
        err = _check_expected_subset(parsed, expected)
        if err:
            return GradeResult(
                passed=False,
                score=0.5 if schema else 0.0,
                reason=f"JSON Schema valid, but content mismatch: {err}",
                grader_type="json_schema",
            )

    return GradeResult(
        passed=True,
        score=1.0,
        reason="Valid JSON matching schema and expected fields.",
        grader_type="json_schema",
    )


def grade_numeric_tolerance(
    output: str,
    expected: Any,
    config: Dict[str, Any],
) -> GradeResult:
    try:
        exp_val = float(expected)
        act_val = _extract_number(output)
    except Exception as exc:
        return GradeResult(
            passed=False,
            score=0.0,
            reason=f"Numeric extraction failed: {exc}",
            grader_type="numeric_tolerance",
        )

    abs_tol = float(config.get("abs_tol", 1e-6))
    rel_tol = float(config.get("rel_tol", 0.0))
    ok = math.isclose(act_val, exp_val, rel_tol=rel_tol, abs_tol=abs_tol)
    diff = abs(act_val - exp_val)
    return GradeResult(
        passed=ok,
        score=1.0 if ok else 0.0,
        reason=(
            f"Numeric match: {act_val} ≈ {exp_val} (diff={diff:.6g})."
            if ok
            else f"Numeric mismatch: expected {exp_val}, extracted {act_val} (diff={diff:.6g}, tol={abs_tol})."
        ),
        grader_type="numeric_tolerance",
    )


def grade_sql_result(
    output: str,
    expected: Any,
    config: Dict[str, Any],
) -> GradeResult:
    seed_sql = str(config.get("seed_sql") or DEFAULT_ECOMMERCE_SEED_SQL)
    timeout_s = float(config.get("timeout_s", 0.5))
    order_sensitive = bool(config.get("order_sensitive", False))

    try:
        exp_cols, exp_rows = execute_sandboxed_sql(str(expected), seed_sql=seed_sql, timeout_s=timeout_s)
    except Exception as exc:
        return GradeResult(
            passed=False,
            score=0.0,
            reason=f"Reference SQL failed in sandbox: {exc}",
            grader_type="sql_result",
        )

    try:
        act_cols, act_rows = execute_sandboxed_sql(output, seed_sql=seed_sql, timeout_s=timeout_s)
    except Exception as exc:
        return GradeResult(
            passed=False,
            score=0.0,
            reason=f"Candidate SQL rejected/failed: {exc}",
            grader_type="sql_result",
        )

    if len(act_cols) != len(exp_cols):
        return GradeResult(
            passed=False,
            score=0.0,
            reason=f"Column count mismatch: expected {len(exp_cols)} ({exp_cols}), got {len(act_cols)} ({act_cols}).",
            grader_type="sql_result",
        )

    if order_sensitive:
        ok = act_rows == exp_rows
    else:

        def sort_key(row: tuple[Any, ...]) -> tuple[str, ...]:
            return tuple("" if v is None else f"{type(v).__name__}:{v}" for v in row)

        ok = sorted(act_rows, key=sort_key) == sorted(exp_rows, key=sort_key)

    return GradeResult(
        passed=ok,
        score=1.0 if ok else 0.0,
        reason=(
            f"SQL results matched ({len(act_rows)} rows)."
            if ok
            else f"SQL result rows differed: expected {len(exp_rows)} rows {exp_rows[:3]}, got {len(act_rows)} rows {act_rows[:3]}."
        ),
        grader_type="sql_result",
    )


async def grade_llm_judge(
    output: str,
    expected: Any,
    config: Dict[str, Any],
    *,
    judge_provider: Optional[ModelProvider],
    judge_model_id: str,
    input_vars: Optional[Dict[str, Any]] = None,
) -> GradeResult:
    if judge_provider is None:
        return GradeResult(
            passed=False,
            score=0.0,
            reason="LLM judge grader requires an active ModelProvider.",
            grader_type="llm_judge",
        )

    rubric = str(config.get("rubric") or "Evaluate correctness, completeness, and adherence to instructions.")
    judge_system = (
        "You are an impartial evaluation grader. Grade the candidate model output strictly against "
        "the rubric and reference answer (if provided). Respond ONLY with valid JSON matching the schema."
    )
    judge_user = (
        f"### RUBRIC\n{rubric}\n\n"
        f"### INPUT VARIABLES\n{json.dumps(input_vars or {}, ensure_ascii=False)}\n\n"
        f"### REFERENCE EXPECTED\n{json.dumps(expected, ensure_ascii=False)}\n\n"
        f"### CANDIDATE OUTPUT\n{output}\n"
    )
    req = ModelRequest(
        model_id=judge_model_id,
        system_prompt=judge_system,
        user_prompt=judge_user,
        temperature=0.0,
        response_schema=_JudgeOutput.model_json_schema(),
    )
    try:
        resp = await judge_provider.generate(req)
        parsed = _extract_json_value(resp.text, strict_json=False)
        judge_obj = _JudgeOutput.model_validate(parsed)
        return GradeResult(
            passed=judge_obj.passed,
            score=max(0.0, min(1.0, float(judge_obj.score))),
            reason=judge_obj.reason,
            grader_type="llm_judge",
            judge_usage=resp.usage,
            judge_latency_ms=resp.latency_ms,
        )
    except Exception as exc:
        return GradeResult(
            passed=False,
            score=0.0,
            reason=f"LLM judge failed to grade output: {exc}",
            grader_type="llm_judge",
        )


async def grade_case(
    *,
    grader_type: str,
    output: str,
    expected: Any,
    grader_config: Dict[str, Any],
    input_vars: Optional[Dict[str, Any]] = None,
    judge_provider: Optional[ModelProvider] = None,
    judge_model_id: str = "gemini-3.8-flash",
) -> GradeResult:
    gtype = grader_type.strip().lower()
    if gtype == "exact_match":
        return grade_exact_match(output, expected, grader_config)
    if gtype == "normalized_label":
        return grade_normalized_label(output, expected, grader_config)
    if gtype == "regex":
        return grade_regex(output, expected, grader_config)
    if gtype == "json_schema":
        return grade_json_schema(output, expected, grader_config)
    if gtype == "numeric_tolerance":
        return grade_numeric_tolerance(output, expected, grader_config)
    if gtype == "sql_result":
        return grade_sql_result(output, expected, grader_config)
    if gtype == "llm_judge":
        return await grade_llm_judge(
            output,
            expected,
            grader_config,
            judge_provider=judge_provider,
            judge_model_id=judge_model_id,
            input_vars=input_vars,
        )
    return GradeResult(
        passed=False,
        score=0.0,
        reason=f"Unsupported grader_type '{grader_type}'.",
        grader_type=gtype,
    )
