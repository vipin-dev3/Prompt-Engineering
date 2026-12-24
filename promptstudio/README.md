# PromptStudio

A local, single-user prompt engineering workbench built on FastAPI, SQLite, vanilla ES modules, locally built Tailwind CSS, and the official `google-genai` SDK.

**Core rule:** PromptStudio never fabricates model outputs, accuracy scores, token counts, latencies, or confidence metrics. Every number and verdict displayed in the UI, API, or CLI is measured from an actual run or deterministic computation; when a prerequisite is missing (e.g. `GEMINI_API_KEY` unset or model not listed in `config/pricing.yaml`), it reports `"unknown"` or an explicit error.

---

## Setup

### 1. Python Environment
Requires Python 3.11+.

```powershell
cd promptstudio
python -m venv .venv
.venv\Scripts\pip.exe install -e ".[dev]"
```

### 2. Local CSS Build (Optional if modifying styles)
`web/static/css/app.css` is compiled locally (no runtime CDN dependencies):

```powershell
npm install
npm run build:css
```

### 3. Environment Configuration
Copy `.env.example` to `.env` and add your Gemini API key:

```powershell
copy .env.example .env
```

Edit `promptstudio/.env`:
- `GEMINI_API_KEY=...` — kept strictly server-side; never sent to the browser or logged.
- `PROMPTSTUDIO_DEFAULT_MODEL=gemini-3.8-flash`
- `PROMPTSTUDIO_MAX_COST_USD=0.50` — confirmation gate threshold for eval and comparison runs.
- `PROMPTSTUDIO_MAX_CONCURRENCY=4` — bounded async semaphore for batch runs.
- `PROMPTSTUDIO_ENABLE_FAKE_PROVIDER=false` — keep `false` for real use; set `true` only for offline UI testing (visibly labeled `FAKE PROVIDER` in UI and API).

### 4. Run the Workbench
```powershell
.venv\Scripts\uvicorn.exe promptstudio.api.main:app --host 127.0.0.1 --port 8110
```
Open **http://127.0.0.1:8110** in your browser (starts on the **Optimize** home screen).

---

## CLI Usage

### Prompt Optimizer (`promptstudio optimize`)
Analyze filler/contradictions, extract intent, rewrite clearly, verify meaning in a separate call + deterministic check, measure real `count_tokens`, and optionally run both versions side-by-side:
```powershell
.venv\Scripts\promptstudio.exe optimize --prompt "Hi please classify {{message}} cleanly!" --run-both --vars '{\"message\": \"Arrived broken.\"}'
```
Other options:
- `--file path\to\prompt.txt` — optimize from a file.
- `--conflict-answer "..."` — answer an open contradiction/gap question and re-optimize.
- `--model <id>` / `--provider gemini|fake` / `--output json`.
- `--benchmark-20` — run the optimizer across all 20 curated sample prompts in `data/sample_prompts_20.yaml`.

### Seed & Evaluate (`promptstudio seed`, `promptstudio eval`)
Seed or refresh the curated datasets (`sentiment_sarcasm`, `entity_extraction`, `nl_to_sql`, `multi_step_reasoning`):
```powershell
.venv\Scripts\promptstudio.exe seed
```

Evaluate a saved prompt version against a dataset (exits non-zero if pass rate is below `--threshold`):
```powershell
.venv\Scripts\promptstudio.exe eval --prompt my-prompt --dataset sentiment_sarcasm --threshold 0.8
```

Optional flags: `--version N`, `--model <id>`, `--repeats 3`, `--yes` (confirm cost above `PROMPTSTUDIO_MAX_COST_USD`), `--output json`.

---

## Tests

Run unit and API tests (no network calls):
```powershell
.venv\Scripts\pytest.exe tests/ -m "not e2e" -v
```

Run the browser end-to-end test (`optimize -> run both -> write -> run -> evaluate -> compare`):
```powershell
.venv\Scripts\playwright.exe install chromium
.venv\Scripts\pytest.exe tests/e2e/ -m e2e -v
```

---

## Architecture

- `api/` — FastAPI app (`127.0.0.1` binding, localhost-only CORS), SSE streaming, and REST routers (`optimizer`, `playground`, `prompts`, `datasets`, `evals`, `compare`, `labs`, `assistant`, `injection`, `templates`).
- `core/` — 7-step Prompt Optimizer (`optimizer.py`), single-pass `{{var}}` rendering + delimiter escaping (`templates.py`), 7 graders (`graders.py`), read-only SQLite sandbox (`sql_sandbox.py`), eval runner (`eval_runner.py`), McNemar comparison (`compare.py`), technique labs (`labs.py`), Assistant reusing Optimizer + static structure checks (`assistant.py`), injection suite (`injection.py`), YAML template catalog (`template_catalog.py`).
- `providers/` — `ModelProvider` interface, `GeminiProvider` (`google-genai` with bounded retries, exponential backoff, and `429` `retryDelay` recovery), and test-only `FakeProvider`.
- `storage/` — SQLite persistence (`prompts`, immutable `prompt_versions`, `optimizer_runs`, `playground_runs`, `datasets`, `dataset_cases`, `eval_runs`, `eval_results`).
- `web/` — Accessible dark/light responsive SPA (`Ctrl/Cmd+Enter` run/optimize, arrow-key `tablist` navigation, `Escape` banner dismiss) built with vanilla ES modules (`textContent` / DOM creation only; zero `innerHTML` with untrusted content; zero `alert()`/`confirm()`/`prompt()`).
- `config/pricing.yaml` — Token rate table per 1M tokens (unlisted models report cost as `"unknown"`).

---

## Limitations

1. **Prompt Injection Defenses Are Not Foolproof:** The pattern filter in Injection Lab is explicitly a weak regex pre-filter easily bypassed by paraphrasing or encoding, and XML delimiter escaping (`</tag>` neutralization) reduces breakout risk but does **not** prevent prompt injection in the model itself.
2. **Pre-Flight Token Counting Scope:** In the Gemini Developer API, `models.count_tokens` measures the `contents` payload; combined `system_instruction + user_prompt` pre-flight counts combine both strings into `contents`, while post-call `usage_metadata` reflects actual billed tokens (`input`, `output`, and `thinking` tokens).
3. **Small-Sample Evaluations:** Datasets under 20 cases (or comparisons with fewer than 6 discordant pairs) cannot establish statistical significance; the Compare view flags these with McNemar exact p-value warnings rather than declaring a winner.
4. **LLM-as-Judge Bias:** The `llm_judge` grader inherits the biases, formatting sensitivity, and non-determinism of the chosen judge model, and adds judge token cost.
5. **Reasoning Prompt Sensitivity:** Newer reasoning models perform internal thinking regardless of prompt wording, so explicit "think step by step" prompts may show zero accuracy gain or higher token cost compared to direct prompts.
6. **Free-Tier Rate Limits & Model Availability:** Gemini Developer API Free Tier quotas (e.g. 15 RPM on `gemini-3.5-flash-lite`) or temporary `503 UNAVAILABLE` spikes (observed on `gemini-3.8-flash`) can slow 22-case benchmarks when `GeminiProvider` waits for `retryDelay` resets.
7. **Local Single-User Scope:** Designed for `127.0.0.1` single-user local usage with no user authentication, multi-tenancy, or cloud deployment hardening.
