"""API tests for the Prompt Optimizer routes."""

from pathlib import Path

from fastapi.testclient import TestClient

from promptstudio.api.main import create_app
from promptstudio.core.config import Settings


def _make_client(tmp_path: Path, *, enable_fake: bool = True, api_key: str | None = None) -> TestClient:
    cfg = Settings(
        _env_file=None,
        GEMINI_API_KEY=api_key,
        PROMPTSTUDIO_DB_PATH=str(tmp_path / "opt_api.db"),
        PROMPTSTUDIO_ENABLE_FAKE_PROVIDER=enable_fake,
    )
    return TestClient(create_app(settings=cfg))


def test_optimizer_samples_and_full_flow(tmp_path: Path):
    with _make_client(tmp_path, enable_fake=True) as client:
        samples_resp = client.get("/api/optimizer/samples")
        assert samples_resp.status_code == 200
        samples = samples_resp.json()["samples"]
        assert len(samples) == 20

        first = samples[0]
        opt_resp = client.post(
            "/api/optimizer/optimize",
            json={
                "prompt": first["prompt"],
                "provider": "fake",
                "model_id": "gemini-3.8-flash",
                "required_details": first["required_details"],
            },
        )
        assert opt_resp.status_code == 200
        body = opt_resp.json()
        assert body["is_fake"] is True
        assert body["verification"]["passed"] is True
        assert body["token_report"]["original_input_tokens"] is not None
        assert body["optimizer_usage"]["total_tokens"] > 0

        both_resp = client.post(
            "/api/optimizer/run-both",
            json={
                "original_prompt": body["original_prompt"],
                "rewritten_prompt": body["rewritten_prompt"],
                "provider": "fake",
                "model_id": "gemini-3.8-flash",
                "variables": {"ticket": "I was double charged $49."},
                "optimizer_run_id": body["run_id"],
            },
        )
        assert both_resp.status_code == 200
        both = both_resp.json()
        assert "double charged" in both["original"]["rendered_prompt"]
        assert both["rewritten"]["output_tokens"] is not None

        hist_resp = client.get("/api/optimizer/history")
        assert hist_resp.status_code == 200
        assert len(hist_resp.json()["runs"]) == 1


def test_optimizer_blocks_missing_key_and_rejects_empty_prompt(tmp_path: Path):
    with _make_client(tmp_path, enable_fake=False, api_key=None) as client:
        empty_resp = client.post(
            "/api/optimizer/optimize",
            json={"prompt": "   ", "provider": "gemini"},
        )
        assert empty_resp.status_code == 400

        no_key = client.post(
            "/api/optimizer/optimize",
            json={"prompt": "Summarize {{text}}", "provider": "gemini"},
        )
        assert no_key.status_code == 400
        assert "GEMINI_API_KEY" in no_key.json()["detail"]
