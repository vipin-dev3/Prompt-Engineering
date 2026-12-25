"""Unit tests for comparison engine (wins/regressions/McNemar/small-sample warnings) and Technique Labs."""

from pathlib import Path

import pytest
from promptstudio.core.compare import compare_eval_runs, mcnemar_exact_p
from promptstudio.core.config import Settings
from promptstudio.core.labs import ChainStepSpec, run_prompt_chain, run_self_consistency_lab
from promptstudio.providers.fake import FakeProvider


def _fake_eval_run(run_id: str, label: str, pass_flags: list[bool]) -> dict:
    per_case = []
    results = []
    for idx, passed in enumerate(pass_flags):
        cid = f"case-{idx}"
        per_case.append(
            {
                "case_id": cid,
                "case_index": idx,
                "grader_type": "normalized_label",
                "repeats": 1,
                "pass_count": 1 if passed else 0,
                "pass_rate": 1.0 if passed else 0.0,
                "min_score": 1.0 if passed else 0.0,
                "max_score": 1.0 if passed else 0.0,
                "mean_score": 1.0 if passed else 0.0,
                "stddev_score": 0.0,
                "mean_latency_ms": 10.0,
            }
        )
        results.append(
            {
                "case_id": cid,
                "case_index": idx,
                "repeat_index": 0,
                "raw_output": "OK" if passed else "BAD",
                "passed": passed,
                "score": 1.0 if passed else 0.0,
                "reason": "matched" if passed else "mismatch",
                "input_vars": {"x": str(idx)},
                "expected": "OK",
                "grader_type": "normalized_label",
            }
        )
    pass_rate = sum(pass_flags) / len(pass_flags)
    return {
        "id": run_id,
        "dataset_id": "ds-1",
        "dataset_name": "test-ds",
        "prompt_name": label,
        "provider": "fake",
        "model_id": "gemini-3.8-flash",
        "repeats": 1,
        "summary": {
            "overall_pass_rate": pass_rate,
            "mean_score": pass_rate,
            "p50_latency_ms": 10.0,
            "total_cost_usd": 0.001,
            "per_case": per_case,
        },
        "results": results,
    }


def test_compare_flags_small_sample_and_counts_wins_regressions():
    base = _fake_eval_run("r1", "v1", [True, False, False, True, False])
    cand = _fake_eval_run("r2", "v2", [True, True, True, False, False])

    cmp = compare_eval_runs([base, cand])
    assert cmp["sample_too_small"] is True
    pw = cmp["pairwise"][0]
    assert pw["wins"] == 2
    assert pw["regressions"] == 1
    assert pw["ties_pass"] == 1
    assert pw["ties_fail"] == 1
    assert pw["statistically_conclusive"] is False
    assert any("Sample too small" in w for w in pw["warnings"])


def test_mcnemar_exact_p_conclusive_on_large_discordant_split():
    # 10 wins, 0 regressions -> 2 * (1 / 1024) = 0.001953
    p = mcnemar_exact_p(10, 0)
    assert p is not None and p < 0.01

    base = _fake_eval_run("r1", "v1", [False] * 12 + [True] * 10)
    cand = _fake_eval_run("r2", "v2", [True] * 12 + [True] * 10)
    cmp = compare_eval_runs([base, cand])
    assert cmp["sample_too_small"] is False
    assert cmp["pairwise"][0]["statistically_conclusive"] is True
    assert cmp["pairwise"][0]["warnings"] == []


def test_compare_supports_three_targets_and_none_case_index():
    r1 = _fake_eval_run("r1", "v1", [True, False, False])
    r2 = _fake_eval_run("r2", "v2", [True, True, False])
    r3 = _fake_eval_run("r3", "v3", [True, True, True])
    for res in r1["results"]:
        res["case_index"] = None
    cmp = compare_eval_runs([r1, r2, r3])
    assert len(cmp["targets"]) == 3
    assert len(cmp["pairwise"]) == 2
    assert cmp["pairwise"][1]["wins"] == 2
    assert cmp["pairwise"][1]["regressions"] == 0


def test_compare_warns_on_mismatched_case_ids():
    r1 = _fake_eval_run("r1", "v1", [False, False, False])
    r2 = _fake_eval_run("r2", "v2", [True, True, True])
    # Simulate stale run with different case IDs
    for idx, c in enumerate(r1["summary"]["per_case"]):
        c["case_id"] = f"old-{idx}"
    for idx, res in enumerate(r1["results"]):
        res["case_id"] = f"old-{idx}"
    cmp = compare_eval_runs([r1, r2])
    assert any("mismatched case IDs" in w for w in cmp["pairwise"][0]["warnings"])


@pytest.mark.asyncio
async def test_self_consistency_lab_real_majority_vote(tmp_path: Path):
    calls = {"i": 0}
    answers = ["Final Answer: 285", "Final Answer: 290", "Final Answer: 285", "Final Answer: 285"]

    def responder(req):
        idx = calls["i"]
        calls["i"] += 1
        return answers[idx % len(answers)]

    res = await run_self_consistency_lab(
        provider=FakeProvider(responder=responder),
        model_id="gemini-3.8-flash",
        system_prompt="Solve",
        user_prompt="How many?",
        num_samples=4,
        temperature=0.7,
        expected=285,
        grader_type="numeric_tolerance",
        grader_config={"abs_tol": 1e-6},
        settings=Settings(_env_file=None, PROMPTSTUDIO_DB_PATH=str(tmp_path / "sc.db")),
    )
    assert res["winner_answer"] == "285"
    assert res["winner_votes"] == 3
    assert res["agreement_ratio"] == 0.75
    assert res["consensus_grade"]["passed"] is True


@pytest.mark.asyncio
async def test_prompt_chain_passes_prev_and_step_outputs(tmp_path: Path):
    provider = FakeProvider(responder=lambda req: f"OUT[{req.user_prompt}]")
    res = await run_prompt_chain(
        provider=provider,
        model_id="gemini-3.8-flash",
        steps=[
            ChainStepSpec(name="S1", user_prompt="Input={{input}}"),
            ChainStepSpec(name="S2", user_prompt="Prev={{prev_output}}"),
            ChainStepSpec(name="S3", user_prompt="First={{step_1_output}}"),
        ],
        initial_vars={"input": "hello"},
        escape_delimiters=True,
        settings=Settings(_env_file=None, PROMPTSTUDIO_DB_PATH=str(tmp_path / "chain.db")),
    )
    assert len(res["steps"]) == 3
    assert res["steps"][0]["output_text"] == "OUT[Input=hello]"
    assert res["steps"][1]["rendered_user_prompt"] == "Prev=OUT[Input=hello]"
    assert res["steps"][2]["rendered_user_prompt"] == "First=OUT[Input=hello]"
