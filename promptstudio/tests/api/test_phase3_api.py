"""API tests for Compare and Technique Labs endpoints."""

from pathlib import Path

from fastapi.testclient import TestClient

from promptstudio.api.main import create_app
from promptstudio.core.config import Settings


def _client(tmp_path: Path) -> TestClient:
    cfg = Settings(
        _env_file=None,
        PROMPTSTUDIO_DB_PATH=str(tmp_path / "api_p3.db"),
        PROMPTSTUDIO_ENABLE_FAKE_PROVIDER=True,
        PROMPTSTUDIO_MAX_COST_USD=5.0,
    )
    return TestClient(create_app(settings=cfg))


def test_compare_execute_and_saved_runs_api(tmp_path: Path):
    with _client(tmp_path) as client:
        ds = client.post(
            "/api/datasets",
            json={
                "name": "cmp-mini",
                "cases": [
                    {"input_vars": {"x": "a"}, "expected": "OK", "grader_type": "exact_match"},
                    {"input_vars": {"x": "b"}, "expected": "OK", "grader_type": "exact_match"},
                ],
            },
        ).json()["dataset"]

        v1 = client.post(
            "/api/prompts/versions",
            json={"name": "cmp-p", "user_prompt": "V1 {{x}}", "model_id": "gemini-3.8-flash"},
        ).json()["version"]
        v2 = client.post(
            "/api/prompts/versions",
            json={"name": "cmp-p", "user_prompt": "V2 {{x}}", "model_id": "gemini-3.5-flash-lite"},
        ).json()["version"]

        res = client.post(
            "/api/compare/execute",
            json={
                "dataset_id": ds["id"],
                "targets": [
                    {"prompt_version_id": v1["id"], "provider": "fake", "model_id": "gemini-3.8-flash"},
                    {"prompt_version_id": v2["id"], "provider": "fake", "model_id": "gemini-3.5-flash-lite"},
                ],
            },
        )
        assert res.status_code == 200
        cmp = res.json()["comparison"]
        assert cmp["sample_too_small"] is True
        assert len(cmp["targets"]) == 2
        assert len(cmp["cases"]) == 2

        run_ids = [t["run_id"] for t in cmp["targets"]]
        saved = client.post("/api/compare/runs", json={"run_ids": run_ids})
        assert saved.status_code == 200
        assert saved.json()["comparison"]["total_cases"] == 2


def test_technique_labs_api_endpoints(tmp_path: Path):
    with _client(tmp_path) as client:
        # Few-shot & CoT labs on 3 cases of seed datasets
        fs = client.post(
            "/api/labs/few-shot",
            json={"dataset_id": "sentiment_sarcasm", "provider": "fake", "case_limit": 3},
        )
        assert fs.status_code == 200
        assert len(fs.json()["comparison"]["targets"]) == 4  # zero, one, few, few_reversed

        cot = client.post(
            "/api/labs/cot",
            json={"dataset_id": "multi_step_reasoning", "provider": "fake", "case_limit": 3},
        )
        assert cot.status_code == 200
        assert len(cot.json()["comparison"]["targets"]) == 2  # direct, step_by_step
        assert "internal reasoning" in cot.json()["note"].lower()

        sc = client.post(
            "/api/labs/self-consistency",
            json={
                "provider": "fake",
                "user_prompt": "Solve 2+2",
                "num_samples": 3,
                "temperature": 0.7,
            },
        )
        assert sc.status_code == 200
        assert len(sc.json()["result"]["samples"]) == 3

        ch = client.post(
            "/api/labs/chain",
            json={
                "provider": "fake",
                "steps": [
                    {"name": "First", "user_prompt": "Analyze {{input}}"},
                    {"name": "Second", "user_prompt": "Summarize {{prev_output}}"},
                ],
                "initial_vars": {"input": "data"},
            },
        )
        assert ch.status_code == 200
        assert len(ch.json()["result"]["steps"]) == 2
