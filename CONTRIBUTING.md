# Contributing to PromptStudio

Thank you for helping improve **PromptStudio**.

## Ground Rules

1. **No fabricated measurements:** Never hardcode model outputs, token counts, latencies, or pass rates in UI, API, CLI, or docs. Tests requiring offline repeatability must use the explicitly flagged `FakeProvider`.
2. **Scope boundary:** All active application code lives under `promptstudio/`. Leave legacy root files (`app.py`, `prompt_engine/`, `templates/`, `static/`, `demo_cli.py`, `requirements.txt`, `run.sh`) untouched unless an issue explicitly targets them.
3. **Browser DOM safety:** Never inject model outputs, prompts, datasets, or errors via `innerHTML`. Use `textContent` and `document.createElement`. Avoid `alert()`, `confirm()`, and `prompt()`.
4. **Windows & cross-platform paths:** Use `pathlib.Path` rather than POSIX-only shell calls or hardcoded forward-slash assumptions.

## Local Development Setup

```powershell
cd promptstudio
python -m venv .venv
.venv\Scripts\pip.exe install -e ".[dev]"
copy .env.example .env
```

Optional frontend CSS rebuild (when editing `promptstudio/web/static/css/input.css`, JS, or `index.html`):

```powershell
npm install
npm run build:css
```

## Verification Checks Before Submitting a PR

Run these checks from `promptstudio/`:

```powershell
# Lint & format check
.venv\Scripts\ruff.exe check .
.venv\Scripts\ruff.exe format --check .

# Static type check
.venv\Scripts\mypy.exe .

# Unit + API tests (no network)
.venv\Scripts\pytest.exe tests/ -m "not e2e" --cov=promptstudio --cov-report=term-missing -v

# Browser E2E tests (requires Chromium once: .venv\Scripts\playwright.exe install chromium)
.venv\Scripts\pytest.exe tests/e2e/ -m e2e -v
```

Optional pre-commit hooks (from repo root):

```powershell
pip install pre-commit
pre-commit install
```

## Commit Style & History Policy

Use **Conventional Commits** (`feat:`, `fix:`, `docs:`, `test:`, `ci:`, `build:`, `chore:`):

- Keep each commit focused on a single logical change.
- Explain **why** the change is needed in the commit message or PR description.
- Pull requests are squash-merged or rebased into `main` using a Conventional Commit title.
