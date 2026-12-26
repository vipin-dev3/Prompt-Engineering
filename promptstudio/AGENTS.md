# AGENTS.md — PromptStudio Engineering Guide

## Overriding Rule
**Never display a number, output, or verdict that was not actually measured or computed.**
- No hardcoded model outputs, accuracy scores, format-compliance percentages, latencies, or confidence scores.
- If a metric cannot be measured (e.g., `GEMINI_API_KEY` missing, model pricing not in `config/pricing.yaml`, sample size too small), display `"unknown"` or an explicit error/status message in the UI and API response.
- `FakeProvider` is for automated tests and explicitly opted-in dev testing only; when enabled, it must be visibly labeled in the UI and API payloads (`provider: "fake"`).

## Stack & Layout
- **Runtime:** Python 3.11+ (tested on 3.12), FastAPI, Pydantic v2, SQLite (`sqlite3`), PyYAML.
- **LLM SDK:** Official `google-genai` (`from google import genai`, `from google.genai import types`) behind `providers/base.py` (`ModelProvider`).
- **Frontend:** Vanilla ES modules (`web/static/js/`), locally built CSS (`web/static/css/app.css` via Tailwind CSS CLI — no external CDNs).
- **Layers:** `api/`, `core/`, `providers/`, `storage/`, `cli/`, `web/`, `data/`, `config/`, `tests/`.
- **Original prototype:** Root files (`app.py`, `demo_cli.py`, `prompt_engine/`, `templates/`, `static/`, `requirements.txt`, `run.sh`) must remain untouched. All new code lives in `promptstudio/`.

## Commands (run inside `promptstudio/`)
- Setup venv: `python -m venv .venv` and install deps: `.venv\Scripts\pip.exe install -e ".[dev]"`
- Build CSS: `npm run build:css`
- Run server: `.venv\Scripts\uvicorn.exe promptstudio.api.main:app --host 127.0.0.1 --port 8110 --reload`
- CLI optimize: `.venv\Scripts\promptstudio.exe optimize --prompt "..."` (or `--file <path>`)
- CLI seed & eval: `.venv\Scripts\promptstudio.exe seed` and `.venv\Scripts\promptstudio.exe eval --prompt <name-or-id> --dataset <name-or-id> --threshold 0.8`
- Unit & API tests (no network): `.venv\Scripts\pytest.exe tests/ -m "not e2e" -v`
- Browser E2E test: `.venv\Scripts\pytest.exe tests/e2e/ -m e2e -v`

## Conventions
- Bind server to `127.0.0.1:8110` in `APP_MODE=local` (`0.0.0.0:$PORT` in `APP_MODE=demo`); restrict CORS to configured origins.
- Never send API keys to the browser or log them (`GEMINI_API_KEY` stays server-side in `.env`, stripped in `APP_MODE=demo`).
- In `APP_MODE=demo`, enforce read-only strictly on the server (every write/model route returns `403`).
- Never insert model outputs, prompt inputs, or dataset payloads via `innerHTML`; always use `textContent` and `document.createElement`.
- Never use browser `alert()`, `confirm()`, or `prompt()`; use inline UI banners or accessible dialogs.
- Single-pass `{{variable}}` substitution with case/whitespace-insensitive XML closing-tag escaping; never recursively expand variable values.
- Prompt versions are immutable once saved; edits create a new version.
- Record non-trivial choices in `docs/DECISIONS.md`.
