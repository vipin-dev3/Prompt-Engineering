# AGENTS.md — PromptStudio Engineering Guide

## Overriding Rule
**Never display a number, output, or verdict that was not actually measured or computed.**
- No hardcoded model outputs, accuracy scores, format-compliance percentages, latencies, or confidence scores.
- If a metric cannot be measured (e.g., `GEMINI_API_KEY` missing, model pricing not in `config/pricing.yaml`, sample size too small), display `"unknown"` or an explicit status message in the UI and API response.
- `FakeProvider` is for automated tests and explicitly opted-in dev testing only; when active, it must be visibly labeled in the UI and API payloads (`provider: "fake"`).

## Stack & Layout
- **Runtime:** Python 3.11+ (tested on 3.12), FastAPI, Pydantic v2, SQLite (`sqlite3`), PyYAML.
- **LLM SDK:** `google-genai` (`from google import genai`) wrapped behind `providers/base.py` (`ModelProvider`).
- **Frontend:** Vanilla ES modules (`web/static/js/`), locally built CSS (`web/static/css/app.css` via Tailwind CSS CLI — no external CDNs).
- **Layers:** `api/`, `core/`, `providers/`, `storage/`, `cli/`, `web/`, `data/`, `config/`, `tests/`.
- **Original prototype:** Root files (`app.py`, `prompt_engine/`, `templates/`, `static/`, etc.) must remain untouched. All new code lives in `promptstudio/`.

## Commands (run inside `promptstudio/`)
- Setup venv: `python -m venv .venv` and install deps `.venv\Scripts\pip install -e ".[dev]"`
- Build CSS: `npm run build:css`
- Run dev server: `.venv\Scripts\uvicorn promptstudio.api.main:app --host 127.0.0.1 --port 8110 --reload`
- Run unit/API tests (no network): `.venv\Scripts\pytest tests/ -m "not e2e"`
- Run browser E2E test: `.venv\Scripts\pytest tests/e2e/ -m e2e`
- Run CLI eval: `.venv\Scripts\promptstudio eval --prompt <name-or-id> --dataset <name-or-id> --threshold 0.8`

## Conventions
- Bind server to `127.0.0.1` by default; restrict CORS to explicit localhost origins.
- Never send API keys to the browser or log them (`GEMINI_API_KEY` stays server-side in `.env`).
- Never insert model outputs, prompt inputs, or dataset payloads via `innerHTML`; always use `textContent` and `document.createElement`.
- Never use browser `alert()`, `confirm()`, or `prompt()`; use accessible inline UI banners or modal dialogs.
- Single-pass `{{variable}}` rendering with delimiter escaping; no recursive variable expansion.
- Prompt versions are immutable once saved; edits create a new version.
- Record non-trivial architectural choices in `docs/DECISIONS.md`.
