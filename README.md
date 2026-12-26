# PromptStudio

[![CI](https://github.com/vipin-dev3/Prompt-Engineering/actions/workflows/ci.yml/badge.svg)](https://github.com/vipin-dev3/Prompt-Engineering/actions/workflows/ci.yml)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/downloads/)
[![Version v0.1.0](https://img.shields.io/badge/version-v0.1.0-4F56E0)](https://github.com/vipin-dev3/Prompt-Engineering/releases/tag/v0.1.0)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

**An evidence-based prompt engineering workbench for rewriting, versioning, evaluating, comparing, and hardening LLM prompts.**

Prompts degrade quickly: polite filler inflates input tokens, instructions contradict each other across edits, and subjective eyeball checks hide regressions. **PromptStudio** replaces guesswork with a two-pass optimizing rewriter, immutable SQLite versioning, 7 deterministic and model-graded evaluation suites, exact McNemar statistical comparisons, and adversarial injection testing — all with real measured token counts and cost tracking (zero fabricated scores or mock metrics).

> **Public Portfolio Demo (Render):** **https://promptstudio-demo.onrender.com** *(deployed via [`render.yaml`](render.yaml))*
>
> - **Cold Start:** Render's free web service spins down when idle and takes **about 1 minute to wake** on the first request.
> - **Read-Only Limitations (`APP_MODE=demo`):** No API keys are stored on the server and all model execution and database writes return `403 Forbidden`. You can browse pre-recorded real Gemini runs from `demo_data/`, compare saved evaluations, inspect unified diffs, explore seeded benchmarks, and view the [About & Architecture page](promptstudio/web/index.html) (`/about`). Run locally (`APP_MODE=local`) with your own `GEMINI_API_KEY` to optimize and evaluate new prompts.

![PromptStudio Prompt Optimizer in Dark Mode](docs/assets/optimizer-dark.png)

---

## Two Ways of Running

| Mode | Binding & Port | Data & API Key | Purpose |
| :--- | :--- | :--- | :--- |
| **`APP_MODE=local`** *(default)* | `127.0.0.1:8110` | Uses your `GEMINI_API_KEY` from `.env`; full read/write SQLite storage | Daily local prompt authoring, model runs, evaluations, and comparisons |
| **`APP_MODE=demo`** *(portfolio)* | `0.0.0.0:$PORT` | Zero API keys on server; loads verbatim runs from `demo_data/`; every write & model route returns `403` | Safe public portfolio hosting on Render (`render.yaml` + `Dockerfile`) |

---

## Features

- **7-Step Prompt Optimizer:** Detects filler, repetition, vague phrasing, and contradictions; states assumptions or asks one clarifying question; verifies preserved numbers, names, URLs, code blocks, and `{{variables}}` in a separate verification pass; reports real token deltas (`count_tokens`); and supports side-by-side "Run Both" comparisons.
- **Streaming Playground & Immutable Versions:** Single-pass `{{var}}` rendering with XML delimiter escaping, live Server-Sent Events (SSE) output streaming, JSON Schema output constraints, thinking-budget controls, and immutable v1/v2 diffs.
- **Evaluations & Curated Benchmarks:** 4 seeded 22-case datasets (`sentiment_sarcasm`, `entity_extraction`, `nl_to_sql`, `multi_step_reasoning`), CSV/JSONL import, pre-flight cost estimation gates, repeats per case for spread measurement, and 7 graders (including a read-only SQLite sandbox).
- **Statistical Compare:** Multi-target version/model matrix with wins, regressions, ties, and exact McNemar *p*-values plus small-sample caveats.
- **Technique Labs & Assistant:** Empirical zero/one/few-shot ordering tests, Chain-of-Thought comparisons, N-sample self-consistency majority voting, multi-step prompt chains, and deterministic structure checks reusing the Optimizer.
- **Adversarial Injection Lab & Templates:** Heuristic injection scanner plus attack test suites (canary leak / system prompt hijack grading) and reusable YAML blueprints.
- **Accessible Responsive UI & About Page:** Self-hosted `Inter` and `JetBrains Mono` typography, dark/light themes, keyboard arrow navigation, `Ctrl/Cmd+K` command palette, mobile bottom tab bar (`<768px`), and an `/about` portfolio architecture page.

---

## How It Works

```mermaid
flowchart LR
  UI["Browser SPA (Vanilla ES Modules + Tailwind CSS)"] -->|"REST + SSE (127.0.0.1:8110)"| API["FastAPI App & Routers"]
  CLI["promptstudio CLI (optimize / seed / eval)"] --> Core["Core Engine"]
  API --> Core
  Core -->|"Rewrite + Verify + Grade + McNemar"| Providers["ModelProvider Interface"]
  Providers -->|"LIVE API"| Gemini["GeminiProvider (google-genai)"]
  Providers -->|"OFFLINE TEST ONLY"| Fake["FakeProvider (Visibly Labeled)"]
  Core -->|"SQLite Read/Write"| DB[("promptstudio.db (Versions, Datasets, Runs)")]
  Sandbox["Read-Only SQLite Sandbox"] <-->|"NL-to-SQL Grading"| Core
```

1. **Author & Verify:** Prompts enter via the web UI or CLI, are checked deterministically (single-pass variable syntax, preserved literals, structural sections), and can optionally invoke a second independent verification call when optimizing.
2. **Execute & Persist:** Calls route through `ModelProvider` (`GeminiProvider` with bounded retries and `429 retryDelay` backoff, or opt-in offline `FakeProvider`) and persist every immutable prompt version, token count, latency, and cost (`config/pricing.yaml`) in SQLite.
3. **Measure & Compare:** Batch evaluations pre-estimate worst-case cost before running, execute cases under an async concurrency semaphore, and feed McNemar exact tests (`compare.py`) to separate real gains from small-sample noise.

---

## Quick Start (< 60 Seconds)

Requires **Python 3.11+**.

### Windows (PowerShell)

```powershell
git clone https://github.com/vipin-dev3/Prompt-Engineering.git
cd "Prompt-Engineering\promptstudio"
python -m venv .venv
.venv\Scripts\pip.exe install -e ".[dev]"
copy .env.example .env
# Add your GEMINI_API_KEY in .env (or set PROMPTSTUDIO_ENABLE_FAKE_PROVIDER=true for offline testing)
.venv\Scripts\uvicorn.exe promptstudio.api.main:app --host 127.0.0.1 --port 8110
```

### macOS / Zsh / Bash

```bash
git clone https://github.com/vipin-dev3/Prompt-Engineering.git
cd Prompt-Engineering/promptstudio
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
cp .env.example .env
# Add your GEMINI_API_KEY in .env (or set PROMPTSTUDIO_ENABLE_FAKE_PROVIDER=true for offline testing)
.venv/bin/uvicorn promptstudio.api.main:app --host 127.0.0.1 --port 8110
```

Open **http://127.0.0.1:8110** in your browser.

> Optional frontend rebuild (only needed if editing `promptstudio/web/static/css/input.css` or JS/HTML Tailwind classes):
> ```powershell
> cd promptstudio
> npm install
> npm run build:css
> ```

---

## Deploying to Render & Exporting Demo Runs

1. Select recorded local runs cleanly without inventing or editing results:
   ```powershell
   cd promptstudio
   .venv\Scripts\python.exe scripts/export_demo_data.py --list
   .venv\Scripts\python.exe scripts/export_demo_data.py --optimizer-id <id> --prompt-name <name> --eval-id <id>
   ```
2. Commit the updated `demo_data/` JSON files and deploy [`render.yaml`](render.yaml) on Render (**New -> Blueprint**).
   - Render builds the non-root `python:3.12-slim` image via [`Dockerfile`](Dockerfile), excludes `.env` and `*.db` via [`.dockerignore`](.dockerignore), verifies [`GET /health`](promptstudio/api/routes/health.py), and serves read-only `APP_MODE=demo` on `0.0.0.0:$PORT`.

---

## Sample Usage

### 1. CLI Optimizer (`promptstudio optimize`)

Measured offline run via `FakeProvider`:

```powershell
.venv\Scripts\promptstudio.exe optimize --prompt "Hi please kindly classify {{message}} cleanly without filler." --provider fake
```

```text
Optimizer Run : e1948959-8650-4a6c-b7f2-5b465393c68c (fake / gemini-3.8-flash)
Input Tokens  : 8 -> 6 (-25.0%, via FakeProvider)
Optimizer Cost: 587 tokens | 4.11 ms | $0.000749
Verification  : PASSED (attempts=1)
Assumptions   : Preserved all variables, numbers, names, URLs, and code blocks verbatim (FakeProvider).
Note          : Reduced input tokens by 2 (25.0% shorter) while preserving meaning.

--- Rewritten Prompt ---
Hi classify {{message}} cleanly without filler.

--- Diff ---
--- original
+++ optimized
@@ -1 +1 @@
-Hi please kindly classify {{message}} cleanly without filler.
+Hi classify {{message}} cleanly without filler.
```

### 2. HTTP API (`curl`)

```bash
curl -s http://127.0.0.1:8110/api/health
```

```json
{
  "status": "ok",
  "has_gemini_key": false,
  "default_model": "gemini-3.8-flash",
  "configured_models": [
    "gemini-3.8-flash",
    "gemini-3.5-flash-lite",
    "gemini-4-hydrogen",
    "gemini-4-neon",
    "gemini-4-carbon",
    "gemini-3.1-pro-preview"
  ],
  "fake_provider_enabled": true,
  "max_cost_usd": 5.0,
  "max_concurrency": 4
}
```

### 3. UI Views

| Playground & Versioning | Evaluations |
| :---: | :---: |
| ![Playground View](docs/assets/playground-dark.png) | ![Evaluations View](docs/assets/evals-dark.png) |

| Compare Matrix | Command Palette (`Ctrl+K`) |
| :---: | :---: |
| ![Compare View](docs/assets/compare-dark.png) | ![Command Palette](docs/assets/command-palette.png) |

| Light Theme | Mobile (`375px`) |
| :---: | :---: |
| ![Optimizer Light](docs/assets/optimizer-light.png) | ![Mobile 375px](docs/assets/mobile-375-dark.png) |

---

## Reference Tables

### CLI Commands (`promptstudio`)

| Command | Required Args | Optional Flags | Exit Behavior |
| :--- | :--- | :--- | :--- |
| `promptstudio seed` | — | — | Initializes SQLite & seeds 4 benchmark datasets (22 cases each) |
| `promptstudio optimize` | One of `--prompt TEXT`, `--file PATH`, `--benchmark-20` | `--provider gemini\|fake`, `--model ID`, `--conflict-answer TEXT`, `--run-both`, `--vars JSON`, `--output text\|json` | `0` on verified rewrite; `2` on provider config or validation error |
| `promptstudio eval` | `--prompt NAME\|ID`, `--dataset NAME\|ID` | `--version N`, `--provider gemini\|fake`, `--model ID`, `--repeats N`, `--threshold FLOAT` (default `0.8`), `--yes`, `--output text\|json` | `0` when pass rate >= `--threshold`; non-zero below threshold or if unconfirmed over cost cap |

### REST & SSE Endpoints

| Group | Prefix | Endpoints | Purpose |
| :--- | :--- | :--- | :--- |
| Health | `/health`, `/api` | `GET /health`, `GET /api/health` | Render health probe + provider status (never exposes `GEMINI_API_KEY`), `app_mode`, pricing |
| Optimizer | `/api/optimizer` | `GET /samples`, `POST /optimize`, `POST /run-both`, `GET /history` | Curated 20 samples, rewrite + verify pass, A/B run, past runs |
| Playground | `/api/playground` | `POST /render`, `POST /count-tokens`, `POST /run`, `POST /stream`, `GET /history` | Template preview, token pre-flight, non-streaming/SSE completions |
| Prompts | `/api/prompts` | `GET ""`, `POST /versions`, `GET /diff`, `GET /{id}`, `GET /versions/{vid}` | Immutable prompt versioning and unified line diffs |
| Datasets | `/api/datasets` | `GET ""`, `POST /seed`, `POST ""`, `POST /import`, `GET /{id}`, `DELETE /{id}` | Benchmark seeding, CSV/JSONL import, case inspection |
| Evaluations | `/api/evals` | `GET ""`, `GET /{run_id}`, `POST /estimate`, `POST /run` | Cost pre-estimation and batch dataset grading |
| Compare | `/api/compare` | `GET /runs`, `POST /runs`, `POST /execute` | Compare saved runs (`GET` works in demo) or execute targets with McNemar test |
| Labs | `/api/labs` | `GET /defaults`, `POST /few-shot`, `POST /cot`, `POST /self-consistency`, `POST /chain` | Few-shot, CoT, self-consistency voting, and chain labs |
| Assistant | `/api/assistant` | `POST /structure-check`, `POST /rewrite` | Static structural rules and Optimizer-backed rewrites |
| Injection | `/api/injection` | `GET /attacks`, `POST /scan`, `POST /run-suite` | Heuristic payload scan and adversarial attack grading |
| Templates | `/api/templates` | `GET ""`, `POST /render` | Load and render YAML prompt blueprints |

### Environment Variables ([`promptstudio/.env.example`](promptstudio/.env.example))

| Variable | Default | Description |
| :--- | :--- | :--- |
| `APP_MODE` | `local` | `local` (full read/write on `127.0.0.1`) or `demo` (read-only `403` guard on `0.0.0.0:$PORT`) |
| `GEMINI_API_KEY` | *(unset)* | Gemini API key kept strictly server-side; stripped and ignored when `APP_MODE=demo` |
| `PROMPTSTUDIO_DEFAULT_MODEL` | `gemini-3.8-flash` | Default model ID selected in UI and CLI |
| `PROMPTSTUDIO_MODELS` | `gemini-3.8-flash,...` | Comma-separated model IDs exposed in selectors |
| `PROMPTSTUDIO_HOST` | `127.0.0.1` | Bind host (`0.0.0.0` automatically in `APP_MODE=demo`) |
| `PROMPTSTUDIO_PORT` | `8110` | Bind port (reads Render's `$PORT` automatically in `APP_MODE=demo`) |
| `PROMPTSTUDIO_MAX_CONCURRENCY` | `4` | Async semaphore limit for parallel batch evaluations |
| `PROMPTSTUDIO_MAX_COST_USD` | `0.50` | Cost ceiling requiring confirmation before large eval/compare runs |
| `PROMPTSTUDIO_REQUEST_TIMEOUT_S` | `60` | Per-request Gemini timeout in seconds |
| `PROMPTSTUDIO_DB_PATH` | `data/promptstudio.db` | SQLite database path (relative paths resolve from `promptstudio/`) |
| `PROMPTSTUDIO_ENABLE_FAKE_PROVIDER` | `false` | Enables offline `FakeProvider` test fixture (disabled in `APP_MODE=demo`) |

---

## Folder Structure

```text
Prompt-Engineering/
├── .github/workflows/          # CI (tests, ruff, mypy, pip-audit) & tag-triggered release
├── demo_data/                  # Verbatim recorded runs exported for read-only APP_MODE=demo
├── Dockerfile                  # Non-root python:3.12-slim demo runtime image
├── .dockerignore               # Excludes .env, SQLite DBs, venvs, tests, caches
├── render.yaml                 # Render free web service Blueprint (healthCheckPath: /health)
├── docs/
│   ├── assets/                 # Checked-in UI screenshots regenerated via script
│   ├── scripts/                # capture_demo_assets.py (Playwright + ephemeral server)
│   └── demo.tape               # Reproducible Charmbracelet VHS CLI recording recipe
├── promptstudio/               # Primary PromptStudio package
│   ├── api/                    # FastAPI application entrypoint, middleware, and REST/SSE routes
│   ├── cli/                    # `promptstudio` CLI (`seed`, `optimize`, `eval`)
│   ├── config/                 # Token pricing table (`pricing.yaml`)
│   ├── core/                   # Optimizer, templates, graders, SQL sandbox, McNemar compare, labs
│   ├── data/                   # 20 optimizer test samples, YAML blueprints, seed dataset builders
│   ├── docs/                   # Design specification (`SPEC.md`) and ADRs (`DECISIONS.md`)
│   ├── providers/              # `ModelProvider` abstraction, `GeminiProvider`, `FakeProvider`
│   ├── scripts/                # `export_demo_data.py` CLI to export selected SQLite runs
│   ├── storage/                # SQLite schema (`db.py`) and repositories (`repositories.py`)
│   ├── tests/                  # Unit, API, demo-mode 403, and Playwright E2E test suites
│   └── web/                    # Single-page frontend (`index.html`, ES modules, Tailwind v4, WOFF2 fonts)
├── CONTRIBUTING.md
├── CHANGELOG.md
├── LICENSE
└── app.py / demo_cli.py / ...  # Legacy initial Flask prototype (kept untouched)
```

---

## Tech Stack & Dependencies

All direct dependencies are pinned in [`promptstudio/pyproject.toml`](promptstudio/pyproject.toml) and [`promptstudio/package.json`](promptstudio/package.json).

| Package | Version | Role & Justification |
| :--- | :--- | :--- |
| `fastapi` | `0.168.4` | Async REST and SSE endpoints with automatic OpenAPI schemas and dependency injection |
| `uvicorn[standard]` | `0.58.0` | Fast ASGI server for local execution on `127.0.0.1` |
| `pydantic` | `2.14.4` | Strict request, response, structured-output, and pricing validation |
| `pydantic-settings` | `2.16.4` | Typed `.env` loading with safe defaults and alias mapping |
| `google-genai` | `3.12.0` | Official Gemini SDK for generation, streaming, `count_tokens`, and thinking budgets |
| `pyyaml` | `6.0.5` | Loads `config/pricing.yaml`, prompt samples, and blueprint catalogs cleanly |
| `python-dotenv` | `1.2.4` | Local `.env` loading during CLI and server startup |
| `jsonschema` | `4.26.0` | Deterministic structured-output and entity-extraction grading |
| `tailwindcss` + `@tailwindcss/cli` | `4.3.5` | Offline CSS compilation with zero runtime CDN requests |
| `@fontsource/inter` & `jetbrains-mono` | `5.3.2` / `5.3.1` | Self-hosted WOFF2 sans and monospace fonts for offline reliability |

---

## Tests & Reproducible Demo Assets

Measured locally across **56 tests** (**85% statement coverage** across `2,828` Python statements) with `ruff`, `mypy`, and `pip-audit` passing:

```powershell
cd promptstudio
.venv\Scripts\ruff.exe check .
.venv\Scripts\ruff.exe format --check .
.venv\Scripts\mypy.exe --config-file pyproject.toml
.venv\Scripts\pytest.exe tests/ --cov=promptstudio --cov-report=term-missing -v
```

> **Coverage badge note:** A third-party coverage image badge (Codecov/Coveralls) is omitted so no unconfigured external badge breaks; GitHub Actions prints the live `pytest-cov` summary on every CI run.

Regenerate all README screenshots and verify sample CLI/API outputs cleanly from `repo root`:

```powershell
promptstudio\.venv\Scripts\python.exe docs\scripts\capture_demo_assets.py
```

---

## Roadmap

- [x] 7-step Prompt Optimizer with independent meaning verification and `count_tokens` delta
- [x] Streaming Playground, immutable versioning, unified diffs, and 4 seeded 22-case benchmarks
- [x] Statistical Compare (McNemar exact test), Technique Labs, Structure Assistant, and Injection Lab
- [x] Editorial dark/light UI redesign (`Ctrl+K` command palette, mobile drawer, Accessibility 100 / Performance 91)
- [ ] Optional OpenAI / Anthropic `ModelProvider` adapters using the existing interface
- [ ] Exportable HTML/JSON evaluation comparison reports

---

## Contributing & License

Contributions are welcome — see [CONTRIBUTING.md](CONTRIBUTING.md) for local setup, verification commands, and Conventional Commit guidelines. Report vulnerabilities privately per [SECURITY.md](SECURITY.md).

Licensed under the [MIT License](LICENSE).
