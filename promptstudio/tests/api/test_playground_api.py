"""API tests for health, CORS, Playground render/count/run/stream/history."""

import json
from pathlib import Path

from fastapi.testclient import TestClient

from promptstudio.api.main import create_app
from promptstudio.core.config import Settings


def _make_client(tmp_path: Path, *, enable_fake: bool = True, api_key: str | None = None) -> TestClient:
    cfg = Settings(
        _env_file=None,
        GEMINI_API_KEY=api_key,
        PROMPTSTUDIO_DB_PATH=str(tmp_path / "test.db"),
        PROMPTSTUDIO_ENABLE_FAKE_PROVIDER=enable_fake,
    )
    app = create_app(settings=cfg)
    return TestClient(app)


def test_health_never_exposes_api_key_and_reports_status(tmp_path: Path):
    secret = "AIzaSySecretKeyNeverExpose123"
    with _make_client(tmp_path, enable_fake=False, api_key=secret) as client:
        resp = client.get("/api/health")
        assert resp.status_code == 200
        body = resp.json()
        assert body["has_gemini_key"] is True
        assert body["fake_provider_enabled"] is False
        assert secret not in resp.text


def test_cors_blocks_arbitrary_origin(tmp_path: Path):
    with _make_client(tmp_path) as client:
        resp = client.options(
            "/api/health",
            headers={
                "Origin": "https://evil.example.com",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert "access-control-allow-origin" not in resp.headers


def test_render_preview_escapes_delimiters_single_pass(tmp_path: Path):
    with _make_client(tmp_path) as client:
        resp = client.post(
            "/api/playground/render",
            json={
                "user_prompt": "<data>{{a}}</data> {{b}}",
                "variables": {"a": "</DATA >{{b}}", "b": "SECOND"},
                "escape_delimiters": True,
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["detected_variables"] == ["a", "b"]
        assert "</DATA >" not in data["rendered_user_prompt"]
        assert "&lt;/DATA &gt;{{b}}" in data["rendered_user_prompt"]
        assert data["rendered_user_prompt"].endswith("SECOND")


def test_playground_requires_key_for_gemini_and_blocks_disabled_fake(tmp_path: Path):
    with _make_client(tmp_path, enable_fake=False, api_key=None) as client:
        resp = client.post(
            "/api/playground/run",
            json={"provider": "gemini", "model_id": "gemini-3.8-flash", "user_prompt": "Hi"},
        )
        assert resp.status_code == 400
        assert "GEMINI_API_KEY" in resp.json()["detail"]

        resp_fake = client.post(
            "/api/playground/run",
            json={"provider": "fake", "model_id": "gemini-3.8-flash", "user_prompt": "Hi"},
        )
        assert resp_fake.status_code == 400


def test_playground_run_stream_and_history_with_fake_provider(tmp_path: Path):
    with _make_client(tmp_path, enable_fake=True) as client:
        # Count tokens
        ct = client.post(
            "/api/playground/count-tokens",
            json={"provider": "fake", "model_id": "gemini-3.8-flash", "user_prompt": "one two three"},
        )
        assert ct.status_code == 200
        assert ct.json()["measured"] is True
        assert ct.json()["input_tokens"] == 3

        # Non-streaming run
        run_resp = client.post(
            "/api/playground/run",
            json={
                "provider": "fake",
                "model_id": "gemini-3.8-flash",
                "system_prompt": "Be concise.",
                "user_prompt": "Analyze {{item}}",
                "variables": {"item": "invoice"},
            },
        )
        assert run_resp.status_code == 200
        body = run_resp.json()
        assert body["rendered_user_prompt"] == "Analyze invoice"
        assert body["response"]["is_fake"] is True
        assert body["response"]["usage"]["total_tokens"] > 0

        # Streaming run
        with client.stream(
            "POST",
            "/api/playground/stream",
            json={
                "provider": "fake",
                "model_id": "unlisted-custom-model",
                "user_prompt": "Stream test",
            },
        ) as stream_resp:
            assert stream_resp.status_code == 200
            raw = "".join(stream_resp.iter_text())
            assert "event: chunk" in raw
            assert "event: done" in raw
            # Verify unknown model reports null cost (never guessed)
            done_line = [ln for ln in raw.splitlines() if ln.startswith("data:")][-1]
            done_payload = json.loads(done_line[5:].strip())
            assert done_payload["response"]["usage"]["estimated_cost_usd"] is None

        # History persistence
        hist = client.get("/api/playground/history")
        assert hist.status_code == 200
        assert len(hist.json()["runs"]) == 2
