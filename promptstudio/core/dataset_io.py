"""CSV and JSONL dataset import/export helpers."""

import csv
import io
import json
from typing import Any, Dict, List


VALID_GRADERS = {
    "exact_match",
    "normalized_label",
    "regex",
    "json_schema",
    "numeric_tolerance",
    "sql_result",
    "llm_judge",
}


def parse_jsonl_cases(content: str) -> List[Dict[str, Any]]:
    cases: List[Dict[str, Any]] = []
    for line_num, raw_line in enumerate(content.splitlines(), start=1):
        line = raw_line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid JSON on line {line_num}: {exc}") from exc
        if not isinstance(obj, dict):
            raise ValueError(f"Line {line_num} must be a JSON object.")
        cases.append(_normalize_case_dict(obj, line_num))
    if not cases:
        raise ValueError("JSONL file contained no test cases.")
    return cases


def parse_csv_cases(content: str) -> List[Dict[str, Any]]:
    reader = csv.DictReader(io.StringIO(content))
    if not reader.fieldnames:
        raise ValueError("CSV file is empty or missing a header row.")

    cases: List[Dict[str, Any]] = []
    for row_num, row in enumerate(reader, start=2):
        if not any((v or "").strip() for v in row.values()):
            continue

        # Support either explicit `input_vars` JSON column or `input_*` / plain columns
        if "input_vars" in row and (row["input_vars"] or "").strip():
            try:
                input_vars = json.loads(row["input_vars"])
            except json.JSONDecodeError as exc:
                raise ValueError(f"Row {row_num} has invalid JSON in 'input_vars': {exc}") from exc
        else:
            reserved = {"expected", "grader_type", "grader_config", "tags"}
            input_vars = {
                k: v for k, v in row.items() if k is not None and k not in reserved
            }

        raw_expected = row.get("expected", "")
        expected: Any = raw_expected
        if isinstance(raw_expected, str) and raw_expected.strip().startswith(("{", "[")):
            try:
                expected = json.loads(raw_expected)
            except json.JSONDecodeError:
                expected = raw_expected

        grader_config: Dict[str, Any] = {}
        if row.get("grader_config") and row["grader_config"].strip():
            try:
                grader_config = json.loads(row["grader_config"])
            except json.JSONDecodeError as exc:
                raise ValueError(f"Row {row_num} has invalid JSON in 'grader_config': {exc}") from exc

        tags: List[str] = []
        if row.get("tags") and row["tags"].strip():
            raw_tags = row["tags"].strip()
            if raw_tags.startswith("["):
                tags = json.loads(raw_tags)
            else:
                tags = [t.strip() for t in raw_tags.split(",") if t.strip()]

        case = _normalize_case_dict(
            {
                "input_vars": input_vars,
                "expected": expected,
                "grader_type": row.get("grader_type") or "normalized_label",
                "grader_config": grader_config,
                "tags": tags,
            },
            row_num,
        )
        cases.append(case)

    if not cases:
        raise ValueError("CSV file contained no data rows.")
    return cases


def _normalize_case_dict(obj: Dict[str, Any], row_num: int) -> Dict[str, Any]:
    grader_type = str(obj.get("grader_type") or "exact_match").strip().lower()
    if grader_type not in VALID_GRADERS:
        raise ValueError(
            f"Entry {row_num}: unsupported grader_type '{grader_type}'. Valid: {sorted(VALID_GRADERS)}"
        )
    input_vars = obj.get("input_vars")
    if input_vars is None:
        # Allow flat dict minus metadata keys
        reserved = {"expected", "grader_type", "grader_config", "tags", "id"}
        input_vars = {k: v for k, v in obj.items() if k not in reserved}
    if not isinstance(input_vars, dict):
        raise ValueError(f"Entry {row_num}: 'input_vars' must be an object.")

    grader_config = obj.get("grader_config") or {}
    if not isinstance(grader_config, dict):
        raise ValueError(f"Entry {row_num}: 'grader_config' must be an object.")

    tags = obj.get("tags") or []
    if not isinstance(tags, list):
        raise ValueError(f"Entry {row_num}: 'tags' must be a list.")

    return {
        "input_vars": {str(k): "" if v is None else str(v) for k, v in input_vars.items()},
        "expected": obj.get("expected"),
        "grader_type": grader_type,
        "grader_config": grader_config,
        "tags": [str(t) for t in tags],
    }
