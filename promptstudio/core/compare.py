"""Multi-run comparison engine with per-case wins/regressions and sample-size warnings."""

import math
from typing import Any, Dict, List, Optional


def mcnemar_exact_p(wins: int, regressions: int) -> Optional[float]:
    """Two-sided exact binomial McNemar p-value on discordant pairs (wins vs regressions)."""
    n = wins + regressions
    if n == 0:
        return 1.0
    k = min(wins, regressions)
    tail = sum(math.comb(n, i) for i in range(0, k + 1)) / (2**n)
    return min(1.0, round(2.0 * tail, 6))


def compare_eval_runs(runs: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Compare 2+ persisted eval runs on the same dataset."""
    if len(runs) < 2:
        raise ValueError("At least two evaluation runs are required for comparison.")

    dataset_ids = {r["dataset_id"] for r in runs}
    if len(dataset_ids) > 1:
        raise ValueError("All compared runs must belong to the same dataset.")

    baseline = runs[0]
    base_summary = baseline.get("summary") or {}
    base_per_case = {c["case_id"]: c for c in base_summary.get("per_case", [])}

    # Aggregate raw results per (run_id, case_id) for quick lookup
    case_meta: Dict[str, Dict[str, Any]] = {}
    for r in runs:
        for res in r.get("results", []):
            cid = res["case_id"]
            if cid not in case_meta:
                raw_idx = res.get("case_index")
                case_meta[cid] = {
                    "case_id": cid,
                    "case_index": raw_idx if raw_idx is not None else 0,
                    "input_vars": res.get("input_vars", {}),
                    "expected": res.get("expected"),
                    "grader_type": res.get("grader_type", ""),
                }

    ordered_case_ids = [
        c["case_id"]
        for c in sorted(
            case_meta.values(), key=lambda x: x["case_index"] if x["case_index"] is not None else 0
        )
    ]
    if not ordered_case_ids:
        ordered_case_ids = [c["case_id"] for c in base_summary.get("per_case", [])]

    total_cases = len(ordered_case_ids)
    pairwise_summaries: List[Dict[str, Any]] = []

    for idx, target in enumerate(runs[1:], start=1):
        t_summary = target.get("summary") or {}
        t_per_case = {c["case_id"]: c for c in t_summary.get("per_case", [])}

        wins = 0
        regressions = 0
        ties_pass = 0
        ties_fail = 0

        for cid in ordered_case_ids:
            b_case = base_per_case.get(cid, {})
            t_case = t_per_case.get(cid, {})
            b_pass = float(b_case.get("pass_rate", 0.0)) >= 0.5
            t_pass = float(t_case.get("pass_rate", 0.0)) >= 0.5
            if not b_pass and t_pass:
                wins += 1
            elif b_pass and not t_pass:
                regressions += 1
            elif b_pass and t_pass:
                ties_pass += 1
            else:
                ties_fail += 1

        p_val = mcnemar_exact_p(wins, regressions)
        warnings: List[str] = []
        if set(base_per_case.keys()) != set(t_per_case.keys()):
            warnings.append(
                "Baseline and target have mismatched case IDs (dataset may have been modified or re-seeded between runs). Re-run both on the current dataset for exact per-case pairing."
            )
        if total_cases < 20:
            warnings.append(
                f"Sample too small (N={total_cases} < 20 cases) to draw reliable general conclusions."
            )
        discordant = wins + regressions
        if discordant < 6:
            warnings.append(
                f"Only {discordant} discordant case(s) between baseline and target; difference may be noise."
            )
        elif p_val is not None and p_val >= 0.05:
            warnings.append(
                f"Difference is not statistically significant (McNemar exact p={p_val:.4f} >= 0.05)."
            )

        b_pr = base_summary.get("overall_pass_rate")
        t_pr = t_summary.get("overall_pass_rate")
        b_lat = base_summary.get("p50_latency_ms")
        t_lat = t_summary.get("p50_latency_ms")
        b_cost = base_summary.get("total_cost_usd")
        t_cost = t_summary.get("total_cost_usd")

        pairwise_summaries.append(
            {
                "target_index": idx,
                "target_run_id": target["id"],
                "target_label": f"{target['prompt_name']} ({target['model_id']})",
                "wins": wins,
                "regressions": regressions,
                "ties_pass": ties_pass,
                "ties_fail": ties_fail,
                "pass_rate_delta": round(t_pr - b_pr, 4) if b_pr is not None and t_pr is not None else None,
                "mean_score_delta": (
                    round(t_summary["mean_score"] - base_summary["mean_score"], 4)
                    if "mean_score" in t_summary and "mean_score" in base_summary
                    else None
                ),
                "p50_latency_delta_ms": (
                    round(t_lat - b_lat, 2) if b_lat is not None and t_lat is not None else None
                ),
                "total_cost_delta_usd": (
                    round(t_cost - b_cost, 8) if b_cost is not None and t_cost is not None else None
                ),
                "mcnemar_p_value": p_val,
                "statistically_conclusive": total_cases >= 20
                and discordant >= 6
                and (p_val is not None and p_val < 0.05),
                "warnings": warnings,
            }
        )

    # Build per-case comparison matrix across all runs
    run_case_lookup = {}
    for r in runs:
        per_case_map = {c["case_id"]: c for c in (r.get("summary") or {}).get("per_case", [])}
        first_raw_by_case: Dict[str, Dict[str, Any]] = {}
        for res in r.get("results", []):
            first_raw_by_case.setdefault(res["case_id"], res)
        run_case_lookup[r["id"]] = (per_case_map, first_raw_by_case)

    case_matrix: List[Dict[str, Any]] = []
    for cid in ordered_case_ids:
        meta = case_meta.get(
            cid, {"case_id": cid, "case_index": 0, "input_vars": {}, "expected": None, "grader_type": ""}
        )
        base_stats = run_case_lookup[baseline["id"]][0].get(cid, {})
        base_pass = float(base_stats.get("pass_rate", 0.0)) >= 0.5

        cells = []
        for r_idx, r in enumerate(runs):
            pc_map, raw_map = run_case_lookup[r["id"]]
            cs = pc_map.get(cid, {})
            rr = raw_map.get(cid, {})
            r_pass = float(cs.get("pass_rate", 0.0)) >= 0.5
            if r_idx == 0:
                outcome = "baseline"
            elif not base_pass and r_pass:
                outcome = "win"
            elif base_pass and not r_pass:
                outcome = "regression"
            elif r_pass:
                outcome = "tie_pass"
            else:
                outcome = "tie_fail"

            cells.append(
                {
                    "run_id": r["id"],
                    "pass_rate": cs.get("pass_rate", 0.0),
                    "mean_score": cs.get("mean_score", 0.0),
                    "outcome": outcome,
                    "sample_output": rr.get("raw_output", ""),
                    "reason": rr.get("reason", ""),
                }
            )

        case_matrix.append({**meta, "cells": cells})

    targets_overview = [
        {
            "run_id": r["id"],
            "label": f"{r['prompt_name']} ({r['model_id']})",
            "provider": r["provider"],
            "model_id": r["model_id"],
            "created_at": r.get("created_at"),
            "repeats": r["repeats"],
            "summary": r.get("summary", {}),
        }
        for r in runs
    ]

    return {
        "dataset_id": baseline["dataset_id"],
        "dataset_name": baseline.get("dataset_name", ""),
        "total_cases": total_cases,
        "sample_too_small": total_cases < 20,
        "targets": targets_overview,
        "pairwise": pairwise_summaries,
        "cases": case_matrix,
    }
