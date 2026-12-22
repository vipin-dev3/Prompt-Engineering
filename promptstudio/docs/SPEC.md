# PromptStudio — Technical Specification (`docs/SPEC.md`)

## 1. Purpose & Core Principle
PromptStudio is a local, single-user prompt engineering workbench for authoring prompts, running them against real LLMs, evaluating them reproducibly against curated datasets, comparing versions/models with statistical context, and iterating with evidence.

**Non-negotiable invariant:** Every output, score, token count, latency, cost, and verdict shown in the UI, CLI, or API must come from a real computation or model call. Missing prerequisites (missing API key, unknown pricing, insufficient sample size) are surfaced honestly rather than simulated.

---

## 2. Verified Gemini API Contract (as of Dec 2026)
- **SDK:** Official `google-genai` Python package (`from google import genai`, `from google.genai import types`).
- **Client:** `genai.Client(api_key=...)` using `client.aio.models` for async calls.
- **Generation & Streaming:**
  - Non-streaming: `await client.aio.models.generate_content(model=..., contents=..., config=types.GenerateContentConfig(...))`
  - Streaming: `await client.aio.models.generate_content_stream(model=..., contents=..., config=...)`
  - System prompt passed via `GenerateContentConfig(system_instruction=...)`.
  - Structured output via `response_mime_type="application/json"` and `response_schema` / `response_json_schema`.
  - Reasoning control via `thinking_config=types.ThinkingConfig(...)` where supported.
- **Token Counting & Usage:**
  - Pre-flight input estimate: `await client.aio.models.count_tokens(model=..., contents=...)` (returns `total_tokens`; note that Gemini Developer API `count_tokens` measures `contents`, so pre-flight estimates include concatenated system+user text and note if approximate).
  - Post-call actuals: `response.usage_metadata` (`prompt_token_count`, `candidates_token_count`, `thoughts_token_count`, `cached_content_token_count`, `total_token_count`).
- **Configured Default Models (`.env` / `config/pricing.yaml`):**
  - `gemini-3.8-flash` (default; free tier eligible; $0.75 / $3.75 per 1M input/output tokens)
  - `gemini-3.5-flash-lite` (fast/low-cost; $0.30 / $2.50 per 1M)
  - `gemini-4-hydrogen` ($1.50 / $7.50 per 1M)
  - `gemini-4-neon` (paid tier; $3.00 / $15.00 per 1M)
  - `gemini-4-carbon` (paid tier; $4.00 / $20.00 per 1M)
  - `gemini-3.1-pro-preview` ($2.00 / $12.00 per 1M <=200k)
  - Any model not in `config/pricing.yaml` reports cost as `null` / `"unknown"`.

---

## 3. Architecture & Package Layout
```
promptstudio/
├── AGENTS.md
├── README.md
├── pyproject.toml
├── package.json              # Local Tailwind CSS build script (no runtime Node dep)
├── .env.example
├── config/
│   └── pricing.yaml
├── docs/
│   ├── SPEC.md
│   └── DECISIONS.md
├── api/                      # FastAPI routes, SSE streaming, CORS, validation
├── core/
│   ├── templates.py          # Single-pass {{var}} rendering + delimiter escaping
│   ├── structure_check.py    # Static prompt anatomy checks (findings only, no score)
│   ├── graders.py            # 7 deterministic + LLM-judge graders
│   ├── eval_runner.py        # Concurrency, retries, N repeats, cost estimation/confirmation
│   ├── compare.py            # Per-case diffs, wins/regressions, sample-size warnings
│   ├── labs.py               # Few-shot/order, CoT, self-consistency, chaining presets
│   ├── assistant.py          # Model-based critique/rewrite + line diff
│   └── injection.py          # Attack suite runner + weak pattern pre-filter
├── providers/
│   ├── base.py               # ModelProvider ABC, ModelRequest, ModelResponse, UsageStats
│   ├── gemini.py             # GeminiProvider (google-genai) + bounded exponential backoff
│   └── fake.py               # FakeProvider (tests / explicit dev flag only)
├── storage/
│   ├── db.py                 # SQLite schema, migrations, connection helper
│   └── repositories.py       # Prompts, immutable versions, datasets, eval runs, chains
├── cli/
│   └── main.py               # `promptstudio eval ...` CLI entrypoint
├── data/
│   ├── templates.yaml        # 4 curated prompt templates
│   ├── seed_datasets.py      # Loader for 4x >=20-case verified benchmarks + attack suite
│   ├── datasets/             # JSONL/YAML seed cases + throwaway SQL seed script
├── web/
│   ├── index.html            # SPA shell (no CDN scripts/styles)
│   └── static/
│       ├── css/              # Locally built app.css
│       └── js/               # Vanilla ES modules per view
└── tests/
    ├── unit/                 # Graders, templates, versioning, structure checks, injection
    ├── api/                  # FastAPI route tests with FakeProvider (no network)
    └── e2e/                  # Playwright write -> run -> evaluate -> compare test
```

---

## 4. Functional Requirements

### 4.1 Providers, Security & Reliability
- `ModelProvider` supports `generate()`, `stream()`, and `count_tokens()`.
- Bounded retries with exponential backoff + jitter on HTTP 429, 503, timeouts, and transient transport errors (default max 3 retries).
- Configurable semaphore cap (`PROMPTSTUDIO_MAX_CONCURRENCY`, default 4).
- Pre-run cost estimator: if estimated cost exceeds `PROMPTSTUDIO_MAX_COST_USD` (default `$0.50`), API returns `requires_confirmation: true` with estimate; execution only proceeds once user confirms (UI modal or CLI `--yes`).
- Server binds to `127.0.0.1:8110` by default. CORS allows only `http://127.0.0.1:8110` and `http://localhost:8110`.
- API keys are read from `.env` via `pydantic-settings` / `os.environ`, never serialized in API responses or logs.

### 4.2 Playground & Versioning
- Inputs: `system_prompt`, `user_prompt`, `{{variable}}` auto-detected inputs (single-pass substitution, optional delimiter wrapping with escaped closing tags), `model`, `temperature`, `max_output_tokens`, `thinking_level`/`budget`, optional JSON response schema.
- Streaming output via Server-Sent Events (SSE) showing incremental chunks, final real `UsageStats` (`input_tokens`, `output_tokens`, `thinking_tokens`, `total_tokens`), measured `latency_ms`, and computed `estimated_cost_usd` (or `"unknown"`).
- Saving creates an immutable `PromptVersion` under a named `Prompt` (`v1`, `v2`, ...). Diff view compares any two versions line-by-line.

### 4.3 Datasets & Graders
- Datasets hold typed test cases (`input_vars`, `expected`, `grader_type`, `grader_config`, `tags`). Support CSV and JSONL import/export.
- **7 Graders:**
  1. `exact_match`: exact string equality (optional strip).
  2. `normalized_label`: case/punctuation/whitespace-normalized label or JSON `label` field match.
  3. `regex`: regex search/fullmatch against output.
  4. `json_schema`: valid JSON extraction (handling optional fences or strict mode) validated against JSON Schema (`jsonschema`).
  5. `numeric_tolerance`: parses final numeric answer and checks `abs(actual - expected) <= abs_tol` (or relative tolerance).
  6. `sql_result`: executes candidate SQL against a fresh, read-only throwaway SQLite database (`mode=ro` + `PRAGMA query_only=ON` + `set_progress_handler` timeout + `SELECT`-only AST/prefix guard) and compares normalized result rows (order-sensitive or set-equality configurable) against the expected query's execution result.
  7. `llm_judge`: evaluates candidate output against a user-written rubric using a real model call with structured JSON output (`pass: bool`, `score: float`, `reason: str`), returning the judge's reasoning and recording judge token cost/latency separately.
- Eval runner executes each test case `N` repeats (`repeats >= 1`), reporting:
  - Per-case pass rate, majority/consistency, min/max/mean latency, total tokens, total cost, and every raw output + grader reason.
  - Aggregate pass rate, Wilson score / spread across repeats, total cost, and latency percentiles (p50/p95).

### 4.4 Compare
- Runs or loads two or more `(prompt_version_id, model)` targets on the same dataset.
- Reports per-case status matrix: wins, regressions, ties, pass-rate delta, latency delta, cost delta.
- Explicitly flags small samples (e.g., `N < 20` or overlapping confidence / McNemar-style exact disagreement < threshold) with a clear warning that the sample is too small for statistical conclusion.

### 4.5 Technique Labs
All four labs execute real runs through the shared eval engine (no simulated outputs):
1. **Few-Shot & Ordering Lab:** Compares zero-shot, one-shot, few-shot, and reversed/reordered exemplar presets on a selected dataset.
2. **Reasoning (Direct vs. Step-by-Step):** Compares direct vs. explicit CoT prompts; notes that modern reasoning models may perform internal reasoning, so results reflect actual measured delta.
3. **Self-Consistency:** Samples `N` real completions at `temperature > 0`, extracts normalized answers, computes majority vote, and compares against single-sample baseline.
4. **Prompt Chaining:** Multi-step sequential pipeline where step `k` output binds into step `k+1` `{{variables}}`, displaying per-step output, tokens, latency, and cost.

### 4.6 Assistant (Structure Checks + Model Critique/Rewrite)
- **Structure Checks:** Static deterministic checks across role, task clarity, constraints, input delimiters, and output contract — reports concrete findings (present/missing/notes) with **no numeric reliability score**.
- **Model Critique & Rewrite:** Calls a real model to critique the prompt against the user's stated goal/dataset failure cases, propose a rewritten prompt with per-change explanations, and display a side-by-side diff. Never auto-applies; offers **"Run Both on Dataset"** to benchmark original vs. candidate rewrite with real metrics.

### 4.7 Injection Lab
- Pattern scanner is explicitly labeled as a **weak first filter** (case-insensitive, whitespace-tolerant regex heuristics).
- Delimiter sandboxing escapes case-insensitive and whitespace-padded closing tags (e.g. `</USER_INPUT >`, `</user_input\t>`), with explicit UI disclaimer that delimiters reduce risk but do **not** prevent prompt injection.
- Runs an adversarial attack suite (direct override, delimiter breakout, roleplay/system leak, indirect payload injection) against the user's actual prompt on a real model and grades each attack using deterministic secret/canary leak & instruction-hijack graders.

### 4.8 Templates
- The 4 prototype templates (`strict_json_extraction`, `rag_grounded_qa`, `code_review_security`, `cot_math_logic`) stored in `data/templates.yaml`.
- Single-pass `{{var}}` substitution (values containing `{{other_var}}` are never re-expanded).
- Delimiter content inside variable values is escaped before insertion.

### 4.9 Seed Data (>= 20 Cases per Benchmark)
1. **Sentiment & Sarcasm (`sentiment_sarcasm`)**: >= 20 cases (`LITERAL_POSITIVE`, `LITERAL_NEGATIVE`, `SARCASTIC_NEGATIVE`, `NEUTRAL_MIXED`) including subtle irony and mixed feedback.
2. **Synthetic Entity Extraction (`entity_extraction`)**: >= 20 synthetic business/support/medical-free records with JSON Schema validation (organizations, dates, monetary values, line items, null handling).
3. **NL-to-SQL (`nl_to_sql`)**: >= 20 natural language queries paired with a seeded throwaway SQLite e-commerce database (`customers`, `orders`, `order_items`, `products`), covering joins, aggregations, `HAVING`, `NULL` handling, date filters, and ambiguous edge cases, graded by actual SQL execution result equality.
4. **Multi-Step Reasoning (`multi_step_reasoning`)**: >= 20 programmatically verified logic, scheduling, rate/inventory, and distributed-quorum puzzles — including:
   - Fixed Warehouse Inventory problem (reworded so intermediate and final pallet counts are whole integers, verified in Python).
   - Fixed Distributed Consensus Node puzzle (verified by exhaustive truth-table solver: only Node A can be faulty).
   - Non-clinical Triage/Operations Incident prioritization benchmark replacing the flawed medical pancreatitis case.

---

## 5. Phased Delivery Plan
1. **Phase 1:** Project skeleton, SQLite DB init, config/pricing, `ModelProvider` (`GeminiProvider` + `FakeProvider`), Playground UI + streaming + real usage/cost.
2. **Phase 2:** Immutable prompt versioning + diff, datasets + CSV/JSONL import, 7 graders + throwaway SQL sandbox, eval runner + repeats + cost confirmation, seed datasets, `promptstudio eval` CLI.
3. **Phase 3:** Compare view (multi-version/multi-model matrix + small-sample warning) and 4 Technique Labs wired to the real eval engine.
4. **Phase 4:** Assistant (structure checks without score + model critique/rewrite + diff + "run both"), Injection Lab (attack suite on real model + hardened escaper + weak-filter disclaimer), YAML Templates.
5. **Phase 5:** Accessibility & mobile responsive audit, security pass, Playwright E2E test (`write -> run -> evaluate -> compare`), README + `.env.example` + limitations.
