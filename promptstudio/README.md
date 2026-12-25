# PromptStudio

An evidence-based local prompt engineering workbench built on FastAPI, SQLite, vanilla ES modules, self-hosted Tailwind CSS v4, and the official `google-genai` SDK.

> **Main Repository Overview:** See the [root README](../README.md) for architecture diagrams, UI screenshots, endpoint tables, dependency justifications, and roadmap.

## Quick Setup (`promptstudio/`)

Requires Python 3.11+.

```powershell
cd promptstudio
python -m venv .venv
.venv\Scripts\pip.exe install -e ".[dev]"
copy .env.example .env
.venv\Scripts\uvicorn.exe promptstudio.api.main:app --host 127.0.0.1 --port 8110
```

Open **http://127.0.0.1:8110**.

## CLI Quick Reference

```powershell
# Initialize database and seed 4 curated 22-case datasets
.venv\Scripts\promptstudio.exe seed

# Analyze, rewrite, verify, and measure input tokens
.venv\Scripts\promptstudio.exe optimize --prompt "Hi please classify {{message}} cleanly!" --run-both --vars '{"message": "Arrived broken."}'

# Evaluate a saved prompt version against a dataset threshold
.venv\Scripts\promptstudio.exe eval --prompt my-prompt --dataset sentiment_sarcasm --threshold 0.8
```

## Checks & Tests

```powershell
.venv\Scripts\ruff.exe check .
.venv\Scripts\ruff.exe format --check .
.venv\Scripts\mypy.exe --config-file pyproject.toml
.venv\Scripts\pytest.exe tests/ --cov=promptstudio --cov-report=term-missing -v
```
