"""API tests for Prompt Versioning, Datasets CSV/JSONL import, and Evaluations."""

from pathlib import Path

from fastapi.testclient import TestClient

from promptstudio.api.main import create_app
from promptstudio.core.config import Settings


def _client(tmp_path: Path, *, max_cost: float = 5.0) -> TestClient:
    cfg = Settings(
        _env_file=None,
        PROMPTSTUDIO_DB_PATH=str(tmp_path / "api_p2.db"),
        PROMPTSTUDIO_ENABLE_FAKE_PROVIDER=True,
        PROMPTSTUDIO_MAX_COST_USD=max_cost,
    )
    return TestClient(create_app(settings=cfg))


def test_prompts_versions_and_diff_api(tmp_path: Path):
    with _client(tmp_path) as client:
        r1 = client.post(
            "/api/prompts/versions",
            json={
                "name": "sql-helper",
                "system_prompt": "Write SQL",
                "user_prompt": "Query: {{question}}",
                "model_id": "gemini-3.8-flash",
                "notes": "v1",
            },
        )
        assert r1.status_code == 200
        v1 = r1.json()["version"]

        r2 = client.post(
            "/api/prompts/versions",
            json={
                "name": "sql-helper",
                "system_prompt": "Write SQLite SELECT only",
                "user_prompt": "Schema: {{schema}}\nQuery: {{question}}",
                "model_id": "gemini-3.8-flash",
                "notes": "v2",
            },
        )
        assert r2.status_code == 200
        v2 = r2.json()["version"]
        assert v2["version_number"] == 2

        diff = client.get(f"/api/prompts/diff?a={v1['id']}&b={v2['id']}")
        assert diff.status_code == 200
        assert "+Schema: {{schema}}" in diff.json()["user_diff"]


def test_datasets_seed_and_csv_jsonl_import_api(tmp_path: Path):
    with _client(tmp_path) as client:
        # Startup lifespan seeds the 4 datasets automatically
        listed = client.get("/api/datasets").json()["datasets"]
        names = {d["name"]: d["case_count"] for d in listed}
        assert names["sentiment_sarcasm"] == 22
        assert names["entity_extraction"] == 22
        assert names["nl_to_sql"] == 22
        assert names["multi_step_reasoning"] == 22

        # Import JSONL
        jsonl = '{"input_vars": {"text": "fast"}, "expected": "LITERAL_POSITIVE", "grader_type": "normalized_label"}\n'
        imp_j = client.post(
            "/api/datasets/import",
            json={"name": "custom-jsonl", "format": "jsonl", "content": jsonl},
        )
        assert imp_j.status_code == 200
        assert len(imp_j.json()["dataset"]["cases"]) == 1

        # Import CSV
        csv_data = "text,expected,grader_type\nslow app,LITERAL_NEGATIVE,normalized_label\n"
        imp_c = client.post(
            "/api/datasets/import",
            json={"name": "custom-csv", "format": "csv", "content": csv_data},
        )
        assert imp_c.status_code == 200
        assert imp_c.json()["dataset"]["cases"][0]["input_vars"] == {"text": "slow app"}


def test_eval_run_and_cost_confirmation_api(tmp_path: Path):
    with _client(tmp_path, max_cost=0.00001) as client:
        ds = client.post(
            "/api/datasets",
            json={
                "name": "tiny-eval",
                "cases": [
                    {"input_vars": {"x": "1"}, "expected": "NOPE", "grader_type": "exact_match"}
                ],
            },
        ).json()["dataset"]

        # Exceeds tiny max_cost -> requires confirmation
        blocked = client.post(
            "/api/evals/run",
            json={
                "dataset_id": ds["id"],
                "provider": "fake",
                "model_id": "gemini-4-carbon",
                "user_prompt": "Answer {{x}}",
                "repeats": 2,
            },
        )
        assert blocked.status_code == 200
        assert blocked.json()["requires_confirmation"] is True

        # Confirmed run proceeds
        confirmed = client.post(
            "/api/evals/run",
            json={
                "dataset_id": ds["id"],
                "provider": "fake",
                "model_id": "gemini-4-carbon",
                "user_prompt": "Answer {{x}}",
                "repeats": 2,
                "confirm_over_limit": True,
            },
        )
        assert confirmed.status_code == 200
        assert confirmed.json()["requires_confirmation"] is False
        run = confirmed.json()["run"]
        assert len(run["results"]) == 2
        assert run["summary"]["is_fake"] is True
