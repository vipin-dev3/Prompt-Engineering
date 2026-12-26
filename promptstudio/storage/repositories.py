"""SQLite repositories for Prompts, Immutable Versions, Datasets, and Eval Runs."""

import difflib
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from promptstudio.storage.db import get_connection


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class PlaygroundRepository:
    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path

    def save_run(
        self,
        *,
        provider: str,
        model_id: str,
        system_prompt: str,
        user_prompt: str,
        rendered_user_prompt: str,
        variables: Dict[str, str],
        params: Dict[str, Any],
        output_text: str,
        thinking_text: str,
        input_tokens: Optional[int],
        output_tokens: Optional[int],
        thinking_tokens: Optional[int],
        total_tokens: Optional[int],
        latency_ms: Optional[float],
        estimated_cost_usd: Optional[float],
        status: str,
        error_message: Optional[str] = None,
        prompt_version_id: Optional[str] = None,
    ) -> str:
        run_id = str(uuid.uuid4())
        created_at = utc_now_iso()
        with get_connection(self._db_path) as conn:
            conn.execute(
                """
                INSERT INTO playground_runs (
                    id, prompt_version_id, provider, model_id,
                    system_prompt, user_prompt, rendered_user_prompt,
                    variables_json, params_json, output_text, thinking_text,
                    input_tokens, output_tokens, thinking_tokens, total_tokens,
                    latency_ms, estimated_cost_usd, status, error_message, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    prompt_version_id,
                    provider,
                    model_id,
                    system_prompt,
                    user_prompt,
                    rendered_user_prompt,
                    json.dumps(variables),
                    json.dumps(params),
                    output_text,
                    thinking_text,
                    input_tokens,
                    output_tokens,
                    thinking_tokens,
                    total_tokens,
                    latency_ms,
                    estimated_cost_usd,
                    status,
                    error_message,
                    created_at,
                ),
            )
        return run_id

    def list_recent(self, limit: int = 20) -> List[Dict[str, Any]]:
        with get_connection(self._db_path) as conn:
            rows = conn.execute(
                """
                SELECT id, provider, model_id, system_prompt, user_prompt,
                       rendered_user_prompt, output_text, thinking_text,
                       input_tokens, output_tokens, thinking_tokens, total_tokens,
                       latency_ms, estimated_cost_usd, status, error_message, created_at
                FROM playground_runs
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]


class PromptRepository:
    """Manages named Prompts and their immutable PromptVersions."""

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path

    def create_or_add_version(
        self,
        *,
        name: str,
        description: str = "",
        system_prompt: str = "",
        user_prompt: str,
        model_id: str,
        params: Optional[Dict[str, Any]] = None,
        notes: str = "",
    ) -> Dict[str, Any]:
        clean_name = name.strip()
        if not clean_name:
            raise ValueError("Prompt name must not be empty.")
        if not user_prompt.strip():
            raise ValueError("User prompt must not be empty.")

        now = utc_now_iso()
        params_json = json.dumps(params or {})

        with get_connection(self._db_path) as conn:
            row = conn.execute(
                "SELECT id, name, description, created_at FROM prompts WHERE name = ?",
                (clean_name,),
            ).fetchone()
            if row is None:
                prompt_id = str(uuid.uuid4())
                conn.execute(
                    """
                    INSERT INTO prompts (id, name, description, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (prompt_id, clean_name, description, now, now),
                )
                next_ver = 1
            else:
                prompt_id = row["id"]
                if description:
                    conn.execute(
                        "UPDATE prompts SET description = ?, updated_at = ? WHERE id = ?",
                        (description, now, prompt_id),
                    )
                else:
                    conn.execute(
                        "UPDATE prompts SET updated_at = ? WHERE id = ?",
                        (now, prompt_id),
                    )
                max_row = conn.execute(
                    "SELECT COALESCE(MAX(version_number), 0) AS max_v FROM prompt_versions WHERE prompt_id = ?",
                    (prompt_id,),
                ).fetchone()
                next_ver = int(max_row["max_v"]) + 1

            version_id = str(uuid.uuid4())
            conn.execute(
                """
                INSERT INTO prompt_versions (
                    id, prompt_id, version_number, system_prompt, user_prompt,
                    model_id, params_json, notes, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    version_id,
                    prompt_id,
                    next_ver,
                    system_prompt,
                    user_prompt,
                    model_id,
                    params_json,
                    notes,
                    now,
                ),
            )

        return self.get_version(version_id)  # type: ignore[return-value]

    def list_prompts(self) -> List[Dict[str, Any]]:
        with get_connection(self._db_path) as conn:
            rows = conn.execute(
                """
                SELECT p.id, p.name, p.description, p.created_at, p.updated_at,
                       COUNT(v.id) AS version_count,
                       COALESCE(MAX(v.version_number), 0) AS latest_version
                FROM prompts p
                LEFT JOIN prompt_versions v ON p.id = v.prompt_id
                GROUP BY p.id
                ORDER BY p.updated_at DESC
                """
            ).fetchall()
        return [dict(r) for r in rows]

    def get_prompt_by_id_or_name(self, identifier: str) -> Optional[Dict[str, Any]]:
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                "SELECT * FROM prompts WHERE id = ? OR name = ?",
                (identifier, identifier),
            ).fetchone()
            if row is None:
                return None
            versions = conn.execute(
                """
                SELECT id, prompt_id, version_number, system_prompt, user_prompt,
                       model_id, params_json, notes, created_at
                FROM prompt_versions
                WHERE prompt_id = ?
                ORDER BY version_number DESC
                """,
                (row["id"],),
            ).fetchall()
        result = dict(row)
        hydrated_versions = []
        for v in versions:
            hv = self._hydrate_version(dict(v))
            hv["prompt_name"] = row["name"]
            hydrated_versions.append(hv)
        result["versions"] = hydrated_versions
        return result

    def get_version(self, version_id: str) -> Optional[Dict[str, Any]]:
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                """
                SELECT v.*, p.name AS prompt_name
                FROM prompt_versions v
                JOIN prompts p ON p.id = v.prompt_id
                WHERE v.id = ?
                """,
                (version_id,),
            ).fetchone()
        return self._hydrate_version(dict(row)) if row else None

    def get_version_by_number(
        self, prompt_identifier: str, version_number: Optional[int] = None
    ) -> Optional[Dict[str, Any]]:
        prompt = self.get_prompt_by_id_or_name(prompt_identifier)
        if not prompt or not prompt["versions"]:
            return None
        if version_number is None:
            return prompt["versions"][0]
        for v in prompt["versions"]:
            if v["version_number"] == version_number:
                return v
        return None

    def diff_versions(self, version_a_id: str, version_b_id: str) -> Dict[str, Any]:
        va = self.get_version(version_a_id)
        vb = self.get_version(version_b_id)
        if not va or not vb:
            raise ValueError("One or both prompt versions do not exist.")

        sys_diff = list(
            difflib.unified_diff(
                va["system_prompt"].splitlines(keepends=True),
                vb["system_prompt"].splitlines(keepends=True),
                fromfile=f"{va['prompt_name']} v{va['version_number']} (system)",
                tofile=f"{vb['prompt_name']} v{vb['version_number']} (system)",
                lineterm="",
            )
        )
        user_diff = list(
            difflib.unified_diff(
                va["user_prompt"].splitlines(keepends=True),
                vb["user_prompt"].splitlines(keepends=True),
                fromfile=f"{va['prompt_name']} v{va['version_number']} (user)",
                tofile=f"{vb['prompt_name']} v{vb['version_number']} (user)",
                lineterm="",
            )
        )
        return {
            "version_a": va,
            "version_b": vb,
            "system_diff": "".join(sys_diff),
            "user_diff": "".join(user_diff),
            "model_changed": va["model_id"] != vb["model_id"],
            "params_changed": va["params"] != vb["params"],
        }

    @staticmethod
    def _hydrate_version(v: Dict[str, Any]) -> Dict[str, Any]:
        v["params"] = json.loads(v.pop("params_json", "{}") or "{}")
        return v


class DatasetRepository:
    """Manages evaluation datasets and test cases."""

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path

    def create_dataset(
        self,
        *,
        name: str,
        description: str = "",
        category: str = "custom",
        is_seed: bool = False,
        cases: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        clean_name = name.strip()
        if not clean_name:
            raise ValueError("Dataset name must not be empty.")
        dataset_id = str(uuid.uuid4())
        now = utc_now_iso()
        with get_connection(self._db_path) as conn:
            conn.execute(
                """
                INSERT INTO datasets (id, name, description, category, is_seed, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (dataset_id, clean_name, description, category, 1 if is_seed else 0, now),
            )
            if cases:
                self._insert_cases(conn, dataset_id, cases)
        return self.get_dataset(dataset_id)  # type: ignore[return-value]

    def replace_seed_dataset(
        self,
        *,
        name: str,
        description: str,
        category: str,
        cases: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        # Assign deterministic seed case IDs so restarts / `seed` never orphan eval_results
        stable_cases = [
            {**case, "id": case.get("id") or f"seed:{name}:{idx}"} for idx, case in enumerate(cases)
        ]
        with get_connection(self._db_path) as conn:
            existing = conn.execute("SELECT id FROM datasets WHERE name = ?", (name,)).fetchone()
            if existing:
                dataset_id = existing["id"]
                conn.execute(
                    "UPDATE datasets SET description = ?, category = ?, is_seed = 1 WHERE id = ?",
                    (description, category, dataset_id),
                )
                conn.execute("DELETE FROM dataset_cases WHERE dataset_id = ?", (dataset_id,))
                self._insert_cases(conn, dataset_id, stable_cases)
                return self.get_dataset(dataset_id)  # type: ignore[return-value]
        return self.create_dataset(
            name=name,
            description=description,
            category=category,
            is_seed=True,
            cases=stable_cases,
        )

    def add_cases(self, dataset_id: str, cases: List[Dict[str, Any]]) -> int:
        with get_connection(self._db_path) as conn:
            ds = conn.execute("SELECT id FROM datasets WHERE id = ?", (dataset_id,)).fetchone()
            if ds is None:
                raise ValueError(f"Dataset '{dataset_id}' not found.")
            max_idx_row = conn.execute(
                "SELECT COALESCE(MAX(case_index), -1) AS max_i FROM dataset_cases WHERE dataset_id = ?",
                (dataset_id,),
            ).fetchone()
            start_idx = int(max_idx_row["max_i"]) + 1
            self._insert_cases(conn, dataset_id, cases, start_index=start_idx)
        return len(cases)

    def list_datasets(self) -> List[Dict[str, Any]]:
        with get_connection(self._db_path) as conn:
            rows = conn.execute(
                """
                SELECT d.id, d.name, d.description, d.category, d.is_seed, d.created_at,
                       COUNT(c.id) AS case_count
                FROM datasets d
                LEFT JOIN dataset_cases c ON c.dataset_id = d.id
                GROUP BY d.id
                ORDER BY d.is_seed DESC, d.created_at DESC
                """
            ).fetchall()
        res = []
        for r in rows:
            item = dict(r)
            item["is_seed"] = bool(item["is_seed"])
            res.append(item)
        return res

    def get_dataset(self, identifier: str) -> Optional[Dict[str, Any]]:
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                "SELECT * FROM datasets WHERE id = ? OR name = ?",
                (identifier, identifier),
            ).fetchone()
            if row is None:
                return None
            case_rows = conn.execute(
                """
                SELECT id, dataset_id, case_index, input_vars_json, expected_json,
                       grader_type, grader_config_json, tags_json
                FROM dataset_cases
                WHERE dataset_id = ?
                ORDER BY case_index ASC
                """,
                (row["id"],),
            ).fetchall()
        ds = dict(row)
        ds["is_seed"] = bool(ds["is_seed"])
        ds["cases"] = [self._hydrate_case(dict(c)) for c in case_rows]
        return ds

    def delete_dataset(self, dataset_id: str) -> bool:
        with get_connection(self._db_path) as conn:
            cur = conn.execute("DELETE FROM datasets WHERE id = ?", (dataset_id,))
            return cur.rowcount > 0

    @staticmethod
    def _insert_cases(
        conn: Any,
        dataset_id: str,
        cases: List[Dict[str, Any]],
        start_index: int = 0,
    ) -> None:
        for offset, case in enumerate(cases):
            case_id = case.get("id") or str(uuid.uuid4())
            conn.execute(
                """
                INSERT INTO dataset_cases (
                    id, dataset_id, case_index, input_vars_json, expected_json,
                    grader_type, grader_config_json, tags_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    case_id,
                    dataset_id,
                    start_index + offset,
                    json.dumps(case.get("input_vars", {})),
                    json.dumps(case.get("expected")),
                    case["grader_type"],
                    json.dumps(case.get("grader_config", {})),
                    json.dumps(case.get("tags", [])),
                ),
            )

    @staticmethod
    def _hydrate_case(c: Dict[str, Any]) -> Dict[str, Any]:
        c["input_vars"] = json.loads(c.pop("input_vars_json"))
        c["expected"] = json.loads(c.pop("expected_json"))
        c["grader_config"] = json.loads(c.pop("grader_config_json"))
        c["tags"] = json.loads(c.pop("tags_json"))
        return c


class EvalRepository:
    """Persists evaluation runs and per-case/per-repeat results."""

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path

    def create_run(
        self,
        *,
        prompt_version_id: Optional[str],
        prompt_name: str,
        dataset_id: str,
        provider: str,
        model_id: str,
        repeats: int,
        params: Dict[str, Any],
    ) -> str:
        run_id = str(uuid.uuid4())
        now = utc_now_iso()
        with get_connection(self._db_path) as conn:
            conn.execute(
                """
                INSERT INTO eval_runs (
                    id, prompt_version_id, prompt_name, dataset_id, provider,
                    model_id, repeats, params_json, summary_json, status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, '{}', 'running', ?)
                """,
                (
                    run_id,
                    prompt_version_id,
                    prompt_name,
                    dataset_id,
                    provider,
                    model_id,
                    repeats,
                    json.dumps(params),
                    now,
                ),
            )
        return run_id

    def save_results_and_complete(
        self,
        *,
        run_id: str,
        results: List[Dict[str, Any]],
        summary: Dict[str, Any],
        status: str = "completed",
        error_message: Optional[str] = None,
    ) -> None:
        now = utc_now_iso()
        with get_connection(self._db_path) as conn:
            for r in results:
                conn.execute(
                    """
                    INSERT INTO eval_results (
                        id, eval_run_id, case_id, repeat_index, raw_output,
                        passed, score, reason, input_tokens, output_tokens,
                        thinking_tokens, latency_ms, cost_usd, error_message
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(uuid.uuid4()),
                        run_id,
                        r["case_id"],
                        r["repeat_index"],
                        r.get("raw_output", ""),
                        1 if r["passed"] else 0,
                        float(r["score"]),
                        r.get("reason", ""),
                        r.get("input_tokens"),
                        r.get("output_tokens"),
                        r.get("thinking_tokens"),
                        r.get("latency_ms"),
                        r.get("cost_usd"),
                        r.get("error_message"),
                    ),
                )
            conn.execute(
                """
                UPDATE eval_runs
                SET summary_json = ?, status = ?, error_message = ?, completed_at = ?
                WHERE id = ?
                """,
                (json.dumps(summary), status, error_message, now, run_id),
            )

    def list_runs(self, limit: int = 30) -> List[Dict[str, Any]]:
        with get_connection(self._db_path) as conn:
            rows = conn.execute(
                """
                SELECT e.*, d.name AS dataset_name
                FROM eval_runs e
                LEFT JOIN datasets d ON d.id = e.dataset_id
                ORDER BY e.created_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        out = []
        for r in rows:
            item = dict(r)
            item["params"] = json.loads(item.pop("params_json", "{}") or "{}")
            item["summary"] = json.loads(item.pop("summary_json", "{}") or "{}")
            out.append(item)
        return out

    def get_run(self, run_id: str) -> Optional[Dict[str, Any]]:
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                """
                SELECT e.*, d.name AS dataset_name
                FROM eval_runs e
                LEFT JOIN datasets d ON d.id = e.dataset_id
                WHERE e.id = ?
                """,
                (run_id,),
            ).fetchone()
            if row is None:
                return None
            result_rows = conn.execute(
                """
                SELECT r.*, c.case_index, c.input_vars_json, c.expected_json,
                       c.grader_type, c.tags_json
                FROM eval_results r
                LEFT JOIN dataset_cases c ON c.id = r.case_id
                WHERE r.eval_run_id = ?
                ORDER BY c.case_index ASC, r.repeat_index ASC
                """,
                (run_id,),
            ).fetchall()

        run = dict(row)
        run["params"] = json.loads(run.pop("params_json", "{}") or "{}")
        run["summary"] = json.loads(run.pop("summary_json", "{}") or "{}")
        hydrated_results = []
        for rr in result_rows:
            item = dict(rr)
            item["passed"] = bool(item["passed"])
            item["input_vars"] = json.loads(item.pop("input_vars_json") or "{}")
            item["expected"] = json.loads(item.pop("expected_json") or "null")
            item["tags"] = json.loads(item.pop("tags_json") or "[]")
            hydrated_results.append(item)
        run["results"] = hydrated_results
        return run


class OptimizerRepository:
    """Persists Prompt Optimizer runs and optional Prove-It comparisons."""

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path

    def save_run(self, result: Dict[str, Any]) -> str:
        run_id = str(uuid.uuid4())
        created_at = utc_now_iso()
        token_report = result.get("token_report") or {}
        usage = result.get("optimizer_usage") or {}
        verification = result.get("verification") or {}
        with get_connection(self._db_path) as conn:
            conn.execute(
                """
                INSERT INTO optimizer_runs (
                    id, provider, model_id, original_prompt, rewritten_prompt,
                    unchanged, verification_passed, original_input_tokens,
                    rewritten_input_tokens, token_change_pct,
                    optimizer_total_tokens, optimizer_cost_usd,
                    result_json, prove_it_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    result.get("provider", ""),
                    result.get("model_id", ""),
                    result.get("original_prompt", ""),
                    result.get("rewritten_prompt", ""),
                    1 if result.get("unchanged") else 0,
                    1 if verification.get("passed") else 0,
                    token_report.get("original_input_tokens"),
                    token_report.get("rewritten_input_tokens"),
                    token_report.get("token_change_pct"),
                    usage.get("total_tokens"),
                    usage.get("estimated_cost_usd"),
                    json.dumps(result),
                    None,
                    created_at,
                ),
            )
        return run_id

    def attach_prove_it(self, run_id: str, prove_it_result: Dict[str, Any]) -> None:
        with get_connection(self._db_path) as conn:
            conn.execute(
                "UPDATE optimizer_runs SET prove_it_json = ? WHERE id = ?",
                (json.dumps(prove_it_result), run_id),
            )

    def list_recent(self, limit: int = 20) -> List[Dict[str, Any]]:
        with get_connection(self._db_path) as conn:
            rows = conn.execute(
                """
                SELECT id, provider, model_id, original_prompt, rewritten_prompt,
                       unchanged, verification_passed, original_input_tokens,
                       rewritten_input_tokens, token_change_pct,
                       optimizer_total_tokens, optimizer_cost_usd, created_at
                FROM optimizer_runs
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        out = []
        for r in rows:
            item = dict(r)
            item["unchanged"] = bool(item["unchanged"])
            item["verification_passed"] = bool(item["verification_passed"])
            out.append(item)
        return out

    def get_run(self, run_id: str) -> Optional[Dict[str, Any]]:
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                "SELECT * FROM optimizer_runs WHERE id = ?",
                (run_id,),
            ).fetchone()
        if row is None:
            return None
        item = dict(row)
        item["unchanged"] = bool(item["unchanged"])
        item["verification_passed"] = bool(item["verification_passed"])
        item["result"] = json.loads(item.pop("result_json", "{}") or "{}")
        raw_prove = item.pop("prove_it_json", None)
        item["prove_it"] = json.loads(raw_prove) if raw_prove else None
        return item
