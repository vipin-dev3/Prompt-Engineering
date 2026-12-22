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
.venv\Scripts\pip install -e ".[dev]"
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
.venv\Scripts\uvicorn promptstudio.api.main:app --host 127.0.0.1 --port 8110
```
Open **http://127.0.0.1:8110** in your browser.

---

## CLI Usage

Seed or refresh the curated datasets (`sentiment_sarcasm`, `entity_extraction`, `nl_to_sql`, `multi_step_reasoning`):
```powershell
.venv\Scripts\promptstudio seed
```

Evaluate a saved prompt version against a dataset (exits non-zero if pass rate is below `--threshold`):
```powershell
.venv\Scripts\promptstudio eval --prompt my-prompt --dataset sentiment_sarcasm --threshold 0.8
```

Optional flags: `--version N`, `--model <id>`, `--repeats 3`, `--yes` (confirm cost above `PROMPTSTUDIO_MAX_COST_USD`), `--output json`.

---

## Tests

Run unit and API tests (no network calls):
```powershell
.venv\Scripts\pytest tests/ -m "not e2e" -v
```

Run the browser end-to-end test (`write -> run -> evaluate -> compare`):
```powershell
.venv\Scripts\playwright install chromium
.venv\Scripts\pytest tests/e2e/ -m e2e -v
```

---

## Architecture

- `api/` — FastAPI app (`127.0.0.1` binding, localhost-only CORS), SSE streaming, and REST routers.
- `core/` — Single-pass `{{var}}` rendering + delimiter escaping, 7 graders, read-only SQLite sandbox, eval runner, McNemar comparison, technique labs, assistant, injection suite, YAML template catalog.
- `providers/` — `ModelProvider` interface, `GeminiProvider` (`google-genai` with bounded retries/backoff), and test-only `FakeProvider`.
- `storage/` — SQLite persistence (`prompts`, immutable `prompt_versions`, `playground_runs`, `datasets`, `dataset_cases`, `eval_runs`, `eval_results`).
- `web/` — Accessible dark/light SPA built with vanilla ES modules (`textContent` / DOM creation only; zero `innerHTML` with untrusted content).
- `config/pricing.yaml` — Token rate table per 1M tokens (unlisted models report cost as `"unknown"`).

---

## Limitations

1. **Prompt Injection Defenses Are Not Foolproof:** The pattern filter in Injection Lab is explicitly a weak regex pre-filter easily bypassed by paraphrasing or encoding, and XML delimiter escaping (`</tag>` neutralization) reduces breakout risk but does **not** prevent prompt injection in the model itself.
2. **Pre-Flight Token Counting Scope:** In the Gemini Developer API, `models.count_tokens` measures the `contents` payload; combined `system_instruction + user_prompt` pre-flight counts are approximations, while post-call `usage_metadata` reflects actual billed tokens (`input`, `output`, and `thinking` tokens).
3. **Small-Sample Evaluations:** Datasets under 20 cases (or comparisons with fewer than 6 discordant pairs) cannot establish statistical significance; the Compare view flags these with McNemar exact p-value warnings rather than declaring a winner.
4. **LLM-as-Judge Bias:** The `llm_judge` grader inherits the biases, formatting sensitivity, and non-determinism of the chosen judge model, and adds judge token cost.
5. **Reasoning Prompt Sensitivity:** Newer reasoning models perform internal thinking regardless of prompt wording, so explicit "think step by step" prompts may show zero accuracy gain or higher token cost compared to direct prompts.
6. **Local Single-User Scope:** Designed for `127.0.0.1` single-user local usage with no user authentication, multi-tenancy, or cloud deployment hardening.
