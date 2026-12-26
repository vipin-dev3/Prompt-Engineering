"""Export selected real runs into demo_data/ and load them read-only in APP_MODE=demo."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional

from promptstudio.storage.db import get_connection
from promptstudio.storage.repositories import utc_now_iso


def default_demo_data_dir(project_root: Path) -> Path:
    """Resolve committed demo_data/ at repo root or package root."""
    repo_candidate = project_root.parent / "demo_data"
    pkg_candidate = project_root / "demo_data"
    if repo_candidate.exists():
        return repo_candidate
    if pkg_candidate.exists():
        return pkg_candidate
    return repo_candidate


def list_exportable_runs(db_path: Path) -> Dict[str, List[Dict[str, Any]]]:
    """Return compact metadata for local runs so users can pick IDs to export."""
    if not db_path.exists():
        return {"optimizer_runs": [], "playground_runs": [], "prompts": [], "eval_runs": []}
    with get_connection(db_path) as conn:
        opt = [
            dict(r)
            for r in conn.execute(
                "SELECT id, provider, model_id, substr(original_prompt, 1, 70) AS preview, "
                "verification_passed, created_at FROM optimizer_runs ORDER BY created_at DESC"
            ).fetchall()
        ]
        pg = [
            dict(r)
            for r in conn.execute(
                "SELECT id, provider, model_id, substr(user_prompt, 1, 70) AS preview, "
                "status, created_at FROM playground_runs ORDER BY created_at DESC"
            ).fetchall()
        ]
        prompts = [
            dict(r)
            for r in conn.execute(
                "SELECT p.id, p.name, COUNT(v.id) AS version_count, p.updated_at "
                "FROM prompts p LEFT JOIN prompt_versions v ON v.prompt_id = p.id "
                "GROUP BY p.id ORDER BY p.updated_at DESC"
            ).fetchall()
        ]
        evals = [
            dict(r)
            for r in conn.execute(
                "SELECT e.id, e.prompt_name, d.name AS dataset_name, e.provider, e.model_id, e.created_at "
                "FROM eval_runs e LEFT JOIN datasets d ON d.id = e.dataset_id ORDER BY e.created_at DESC"
            ).fetchall()
        ]
    return {
        "optimizer_runs": opt,
        "playground_runs": pg,
        "prompts": prompts,
        "eval_runs": evals,
    }


def _match_prefix(candidates: List[sqlite3.Row], requested_ids: List[str]) -> List[sqlite3.Row]:
    if not requested_ids:
        return []
    matched = []
    seen = set()
    for row in candidates:
        rid = str(row["id"])
        if any(rid == req or rid.startswith(req) for req in requested_ids):
            if rid not in seen:
                matched.append(row)
                seen.add(rid)
    return matched


def export_selected_runs(
    db_path: Path,
    out_dir: Path,
    *,
    optimizer_ids: Optional[List[str]] = None,
    playground_ids: Optional[List[str]] = None,
    eval_ids: Optional[List[str]] = None,
    prompt_names: Optional[List[str]] = None,
) -> Dict[str, int]:
    """Copy selected verbatim SQLite records to JSON files in demo_data/."""
    out_dir.mkdir(parents=True, exist_ok=True)
    opt_req = optimizer_ids or []
    pg_req = playground_ids or []
    eval_req = eval_ids or []
    prompt_req = prompt_names or []

    exported_opt: List[Dict[str, Any]] = []
    exported_pg: List[Dict[str, Any]] = []
    exported_prompts: List[Dict[str, Any]] = []
    exported_evals: List[Dict[str, Any]] = []

    with get_connection(db_path) as conn:
        if opt_req:
            rows = conn.execute("SELECT * FROM optimizer_runs ORDER BY created_at DESC").fetchall()
            for r in _match_prefix(rows, opt_req):
                exported_opt.append(dict(r))

        if pg_req:
            rows = conn.execute("SELECT * FROM playground_runs ORDER BY created_at DESC").fetchall()
            for r in _match_prefix(rows, pg_req):
                exported_pg.append(dict(r))

        if prompt_req:
            p_rows = conn.execute("SELECT * FROM prompts ORDER BY updated_at DESC").fetchall()
            for p in p_rows:
                if p["name"] in prompt_req or any(p["id"] == x or p["id"].startswith(x) for x in prompt_req):
                    v_rows = conn.execute(
                        "SELECT * FROM prompt_versions WHERE prompt_id = ? ORDER BY version_number ASC",
                        (p["id"],),
                    ).fetchall()
                    p_dict = dict(p)
                    p_dict["versions"] = [dict(v) for v in v_rows]
                    exported_prompts.append(p_dict)

        if eval_req:
            e_rows = conn.execute(
                "SELECT e.*, d.name AS dataset_name FROM eval_runs e "
                "LEFT JOIN datasets d ON d.id = e.dataset_id ORDER BY e.created_at DESC"
            ).fetchall()
            for e in _match_prefix(e_rows, eval_req):
                res_rows = conn.execute(
                    "SELECT r.*, c.case_index FROM eval_results r "
                    "LEFT JOIN dataset_cases c ON c.id = r.case_id "
                    "WHERE r.eval_run_id = ? ORDER BY c.case_index ASC, r.repeat_index ASC",
                    (e["id"],),
                ).fetchall()
                e_dict = dict(e)
                e_dict["results"] = [dict(rr) for rr in res_rows]
                exported_evals.append(e_dict)

    manifest = {
        "exported_at": utc_now_iso(),
        "source": "promptstudio_local_sqlite",
        "counts": {
            "optimizer_runs": len(exported_opt),
            "playground_runs": len(exported_pg),
            "prompts": len(exported_prompts),
            "eval_runs": len(exported_evals),
        },
    }

    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    (out_dir / "optimizer_runs.json").write_text(json.dumps(exported_opt, indent=2), encoding="utf-8")
    (out_dir / "playground_runs.json").write_text(json.dumps(exported_pg, indent=2), encoding="utf-8")
    (out_dir / "prompts.json").write_text(json.dumps(exported_prompts, indent=2), encoding="utf-8")
    (out_dir / "eval_runs.json").write_text(json.dumps(exported_evals, indent=2), encoding="utf-8")
    return manifest["counts"]  # type: ignore[return-value]


def clear_local_history(db_path: Path) -> Dict[str, int]:
    """Delete recorded user runs, custom prompts, and custom datasets; keep seed datasets intact."""
    if not db_path.exists():
        return {"deleted_rows": 0}
    deleted = 0
    with get_connection(db_path) as conn:
        for tbl in (
            "eval_results",
            "eval_runs",
            "playground_runs",
            "optimizer_runs",
            "prompt_versions",
            "prompts",
        ):
            cur = conn.execute(f"DELETE FROM {tbl}")
            deleted += cur.rowcount if cur.rowcount > 0 else 0
        cur_ds = conn.execute("DELETE FROM datasets WHERE is_seed = 0")
        deleted += cur_ds.rowcount if cur_ds.rowcount > 0 else 0
    return {"deleted_rows": deleted}


def load_demo_data_into_db(db_path: Path, demo_dir: Path) -> Dict[str, int]:
    """Idempotently hydrate SQLite from committed demo_data/ JSON files."""
    if not demo_dir.exists():
        return {"optimizer_runs": 0, "playground_runs": 0, "prompts": 0, "eval_runs": 0}

    def _read_list(filename: str) -> List[Dict[str, Any]]:
        path = demo_dir / filename
        if not path.exists():
            return []
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []

    opt_runs = _read_list("optimizer_runs.json")
    pg_runs = _read_list("playground_runs.json")
    prompts = _read_list("prompts.json")
    eval_runs = _read_list("eval_runs.json")

    counts = {"optimizer_runs": 0, "playground_runs": 0, "prompts": 0, "eval_runs": 0}

    with get_connection(db_path) as conn:
        for r in opt_runs:
            conn.execute(
                """
                INSERT OR IGNORE INTO optimizer_runs (
                    id, provider, model_id, original_prompt, rewritten_prompt,
                    unchanged, verification_passed, original_input_tokens,
                    rewritten_input_tokens, token_change_pct, optimizer_total_tokens,
                    optimizer_cost_usd, result_json, prove_it_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    r["id"],
                    r["provider"],
                    r["model_id"],
                    r["original_prompt"],
                    r["rewritten_prompt"],
                    int(r.get("unchanged", 0)),
                    int(r.get("verification_passed", 0)),
                    r.get("original_input_tokens"),
                    r.get("rewritten_input_tokens"),
                    r.get("token_change_pct"),
                    r.get("optimizer_total_tokens"),
                    r.get("optimizer_cost_usd"),
                    r["result_json"],
                    r.get("prove_it_json"),
                    r["created_at"],
                ),
            )
            counts["optimizer_runs"] += 1

        for r in pg_runs:
            conn.execute(
                """
                INSERT OR IGNORE INTO playground_runs (
                    id, prompt_version_id, provider, model_id, system_prompt,
                    user_prompt, rendered_user_prompt, variables_json, params_json,
                    output_text, thinking_text, input_tokens, output_tokens,
                    thinking_tokens, total_tokens, latency_ms, estimated_cost_usd,
                    status, error_message, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    r["id"],
                    r.get("prompt_version_id"),
                    r["provider"],
                    r["model_id"],
                    r.get("system_prompt", ""),
                    r.get("user_prompt", ""),
                    r.get("rendered_user_prompt", ""),
                    r.get("variables_json", "{}"),
                    r.get("params_json", "{}"),
                    r.get("output_text", ""),
                    r.get("thinking_text", ""),
                    r.get("input_tokens"),
                    r.get("output_tokens"),
                    r.get("thinking_tokens"),
                    r.get("total_tokens"),
                    r.get("latency_ms"),
                    r.get("estimated_cost_usd"),
                    r["status"],
                    r.get("error_message"),
                    r["created_at"],
                ),
            )
            counts["playground_runs"] += 1

        for p in prompts:
            conn.execute(
                """
                INSERT OR IGNORE INTO prompts (id, name, description, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (p["id"], p["name"], p.get("description", ""), p["created_at"], p["updated_at"]),
            )
            for v in p.get("versions", []):
                conn.execute(
                    """
                    INSERT OR IGNORE INTO prompt_versions (
                        id, prompt_id, version_number, system_prompt, user_prompt,
                        model_id, params_json, notes, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        v["id"],
                        v["prompt_id"],
                        int(v["version_number"]),
                        v.get("system_prompt", ""),
                        v.get("user_prompt", ""),
                        v["model_id"],
                        v.get("params_json", "{}"),
                        v.get("notes", ""),
                        v["created_at"],
                    ),
                )
            counts["prompts"] += 1

        # Build lookup of seeded dataset names -> (dataset_id, {case_index: case_id})
        ds_lookup: Dict[str, tuple[str, Dict[int, str]]] = {}
        for ds_row in conn.execute("SELECT id, name FROM datasets").fetchall():
            case_map = {
                int(c["case_index"]): str(c["id"])
                for c in conn.execute(
                    "SELECT id, case_index FROM dataset_cases WHERE dataset_id = ?",
                    (ds_row["id"],),
                ).fetchall()
            }
            ds_lookup[str(ds_row["name"])] = (str(ds_row["id"]), case_map)

        for e in eval_runs:
            ds_name = e.get("dataset_name")
            resolved_ds_id = e["dataset_id"]
            case_index_map: Dict[int, str] = {}
            if ds_name and ds_name in ds_lookup:
                resolved_ds_id, case_index_map = ds_lookup[ds_name]

            existing = conn.execute("SELECT 1 FROM eval_runs WHERE id = ?", (e["id"],)).fetchone()
            if existing is None:
                conn.execute(
                    """
                    INSERT INTO eval_runs (
                        id, prompt_version_id, prompt_name, dataset_id, provider,
                        model_id, repeats, params_json, summary_json, status,
                        error_message, created_at, completed_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        e["id"],
                        e.get("prompt_version_id"),
                        e.get("prompt_name", ""),
                        resolved_ds_id,
                        e["provider"],
                        e["model_id"],
                        int(e.get("repeats", 1)),
                        e.get("params_json", "{}"),
                        e.get("summary_json", "{}"),
                        e.get("status", "completed"),
                        e.get("error_message"),
                        e["created_at"],
                        e.get("completed_at"),
                    ),
                )
                for rr in e.get("results", []):
                    c_idx = rr.get("case_index")
                    resolved_case_id = (
                        case_index_map.get(int(c_idx), rr["case_id"]) if c_idx is not None else rr["case_id"]
                    )
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO eval_results (
                            id, eval_run_id, case_id, repeat_index, raw_output,
                            passed, score, reason, input_tokens, output_tokens,
                            thinking_tokens, latency_ms, cost_usd, error_message
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            rr["id"],
                            e["id"],
                            resolved_case_id,
                            int(rr["repeat_index"]),
                            rr.get("raw_output", ""),
                            int(rr["passed"]),
                            float(rr["score"]),
                            rr.get("reason", ""),
                            rr.get("input_tokens"),
                            rr.get("output_tokens"),
                            rr.get("thinking_tokens"),
                            rr.get("latency_ms"),
                            rr.get("cost_usd"),
                            rr.get("error_message"),
                        ),
                    )
            counts["eval_runs"] += 1

    return counts
