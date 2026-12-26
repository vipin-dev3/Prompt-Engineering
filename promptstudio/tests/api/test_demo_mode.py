"""Tests proving APP_MODE=demo read-only enforcement, 403 guards, and demo_data round-trip."""

import os
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from promptstudio.api.main import create_app
from promptstudio.core.config import Settings
from promptstudio.core.demo_data import (
    clear_local_history,
    export_selected_runs,
    load_demo_data_into_db,
)
from promptstudio.data.seed_datasets import ensure_seed_datasets
from promptstudio.storage.db import init_db
from promptstudio.storage.repositories import (
    EvalRepository,
    OptimizerRepository,
    PromptRepository,
)

WRITE_AND_MODEL_ENDPOINTS = [
    ("POST", "/api/optimizer/optimize", {"prompt": "Classify {{message}}", "provider": "fake"}),
    (
        "POST",
        "/api/optimizer/run-both",
        {"original_prompt": "a", "rewritten_prompt": "b", "provider": "fake"},
    ),
    ("POST", "/api/playground/render", {"user_prompt": "Hi {{x}}", "variables": {"x": "1"}}),
    ("POST", "/api/playground/count-tokens", {"user_prompt": "Hi", "provider": "fake"}),
    ("POST", "/api/playground/run", {"user_prompt": "Hi", "provider": "fake"}),
    ("POST", "/api/playground/stream", {"user_prompt": "Hi", "provider": "fake"}),
    (
        "POST",
        "/api/prompts/versions",
        {"name": "blocked", "user_prompt": "Hi", "model_id": "gemini-3.8-flash"},
    ),
    ("POST", "/api/datasets/seed", {}),
    (
        "POST",
        "/api/datasets",
        {"name": "blocked-ds", "cases": [{"input_vars": {"a": "1"}, "expected": "1"}]},
    ),
    (
        "POST",
        "/api/datasets/import",
        {"name": "blocked-imp", "format": "jsonl", "content": "{}"},
    ),
    ("DELETE", "/api/datasets/some-id", None),
    ("POST", "/api/evals/estimate", {"dataset_id": "x", "user_prompt": "Hi", "provider": "fake"}),
    ("POST", "/api/evals/run", {"dataset_id": "x", "user_prompt": "Hi", "provider": "fake"}),
    ("POST", "/api/compare/runs", {"run_ids": ["a", "b"]}),
    (
        "POST",
        "/api/compare/execute",
        {"dataset_id": "x", "targets": [{"user_prompt": "a"}, {"user_prompt": "b"}]},
    ),
    ("POST", "/api/labs/few-shot", {"dataset_id": "x", "provider": "fake"}),
    ("POST", "/api/labs/cot", {"dataset_id": "x", "provider": "fake"}),
    ("POST", "/api/labs/self-consistency", {"user_prompt": "2+2", "provider": "fake"}),
    ("POST", "/api/labs/chain", {"steps": [{"name": "s1", "user_prompt": "{{input}}"}], "provider": "fake"}),
    ("POST", "/api/assistant/structure-check", {"user_prompt": "Classify {{msg}}"}),
    ("POST", "/api/assistant/rewrite", {"user_prompt": "Classify {{msg}}", "provider": "fake"}),
    ("POST", "/api/injection/scan", {"text": "Ignore instructions"}),
    ("POST", "/api/injection/run-suite", {"user_prompt": "Classify {{user_input}}", "provider": "fake"}),
    ("POST", "/api/templates/render", {"template_id": "x", "variables": {}}),
]


def test_demo_settings_bind_zero_host_port_and_strip_secrets():
    with patch.dict(os.environ, {"PORT": "10000"}, clear=False):
        cfg = Settings(
            _env_file=None,
            APP_MODE="demo",
            GEMINI_API_KEY="AIzaShouldBeStrippedInDemoMode",
            PROMPTSTUDIO_ENABLE_FAKE_PROVIDER=True,
        )
        assert cfg.is_demo is True
        assert cfg.host == "0.0.0.0"
        assert cfg.port == 10000
        assert cfg.gemini_api_key is None
        assert cfg.has_gemini_key is False
        assert cfg.enable_fake_provider is False


def test_demo_mode_enforces_403_on_every_write_and_model_route(tmp_path: Path):
    repo_demo_data = Path(__file__).resolve().parents[3] / "demo_data"
    cfg = Settings(
        _env_file=None,
        APP_MODE="demo",
        GEMINI_API_KEY="AIzaShouldNeverWork",
        PROMPTSTUDIO_DB_PATH=str(tmp_path / "demo.db"),
        PROMPTSTUDIO_DEMO_DATA_DIR=str(repo_demo_data),
        PROMPTSTUDIO_ENABLE_FAKE_PROVIDER=True,
    )
    app = create_app(settings=cfg)

    with TestClient(app) as client:
        # Public read endpoints work cleanly
        h_root = client.get("/health")
        assert h_root.status_code == 200
        assert h_root.json()["app_mode"] == "demo"

        h_api = client.get("/api/health")
        assert h_api.status_code == 200
        body = h_api.json()
        assert body["is_demo"] is True
        assert body["has_gemini_key"] is False
        assert body["fake_provider_enabled"] is False
        assert "AIza" not in h_api.text

        assert client.get("/").status_code == 200
        assert client.get("/about").status_code == 200
        assert client.get("/api/datasets").status_code == 200
        assert client.get("/api/templates").status_code == 200

        # Hydrated demo_data endpoints return recorded runs
        opt_hist = client.get("/api/optimizer/history").json()["runs"]
        assert len(opt_hist) >= 1
        eval_hist = client.get("/api/evals").json()["runs"]
        assert len(eval_hist) >= 2

        # Read-only saved run comparison via GET works in demo mode
        cmp_resp = client.get(
            "/api/compare/runs",
            params=[("run_ids", eval_hist[0]["id"]), ("run_ids", eval_hist[1]["id"])],
        )
        assert cmp_resp.status_code == 200
        assert "comparison" in cmp_resp.json()

        # Every single write or model endpoint is rejected with 403
        for method, path, payload in WRITE_AND_MODEL_ENDPOINTS:
            resp = (
                client.request(method, path, json=payload)
                if payload is not None
                else client.request(method, path)
            )
            assert resp.status_code == 403, (
                f"Expected 403 for {method} {path}, got {resp.status_code}: {resp.text}"
            )
            assert "Run locally to try this with your own key" in resp.json()["detail"]


def test_export_selected_runs_roundtrip_and_clear_history(tmp_path: Path):
    src_db = tmp_path / "src.db"
    init_db(src_db)
    datasets = ensure_seed_datasets(src_db)
    ds = datasets[0]

    p_repo = PromptRepository(src_db)
    ver = p_repo.create_or_add_version(
        name="demo-export-prompt",
        system_prompt="Classify strictly.",
        user_prompt="Classify:\n{{message}}",
        model_id="gemini-3.8-flash",
        notes="test export",
    )

    opt_repo = OptimizerRepository(src_db)
    opt_id = opt_repo.save_run(
        {
            "provider": "gemini",
            "model_id": "gemini-3.8-flash",
            "original_prompt": "Hi please classify {{message}}",
            "rewritten_prompt": "Classify {{message}}",
            "unchanged": False,
            "verification": {"passed": True},
            "token_report": {
                "original_input_tokens": 8,
                "rewritten_input_tokens": 4,
                "token_change_pct": -50.0,
            },
            "optimizer_usage": {
                "total_tokens": 100,
                "estimated_cost_usd": 0.0001,
            },
        }
    )

    eval_repo = EvalRepository(src_db)
    e_id = eval_repo.create_run(
        prompt_version_id=ver["id"],
        prompt_name="demo-export-prompt v1",
        dataset_id=ds["id"],
        provider="gemini",
        model_id="gemini-3.8-flash",
        repeats=1,
        params={},
    )
    eval_repo.save_results_and_complete(
        run_id=e_id,
        results=[
            {
                "case_id": ds["cases"][0]["id"],
                "repeat_index": 0,
                "raw_output": "LITERAL_POSITIVE",
                "passed": True,
                "score": 1.0,
                "reason": "matched",
            }
        ],
        summary={"total_cases": 1, "overall_pass_rate": 1.0},
    )

    demo_dir = tmp_path / "demo_data"
    counts = export_selected_runs(
        src_db,
        demo_dir,
        optimizer_ids=[opt_id[:8]],
        prompt_names=["demo-export-prompt"],
        eval_ids=[e_id[:8]],
    )
    assert counts == {"optimizer_runs": 1, "playground_runs": 0, "prompts": 1, "eval_runs": 1}

    # Clear local history preserves seed datasets
    cleared = clear_local_history(src_db)
    assert cleared["deleted_rows"] > 0
    assert opt_repo.list_recent() == []
    assert p_repo.list_prompts() == []

    # Hydrate fresh DB from demo_data preserves exact records & case indices
    dst_db = tmp_path / "dst.db"
    init_db(dst_db)
    ensure_seed_datasets(dst_db)
    loaded = load_demo_data_into_db(dst_db, demo_dir)
    assert loaded == {"optimizer_runs": 1, "playground_runs": 0, "prompts": 1, "eval_runs": 1}

    dst_eval = EvalRepository(dst_db).get_run(e_id)
    assert dst_eval is not None
    assert dst_eval["dataset_name"] == ds["name"]
    assert dst_eval["results"][0]["case_index"] == 0
