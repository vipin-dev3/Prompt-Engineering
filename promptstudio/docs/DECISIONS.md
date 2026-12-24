# Architecture & Engineering Decisions

## ADR-001: Separate `promptstudio/` Package Leaving Root Prototype Untouched
- **Decision:** Build the rebuilt workbench under `promptstudio/` and keep all original prototype files in the workspace root unmodified.
- **Reason:** Preserves the baseline for defect verification and side-by-side comparison.

## ADR-002: Official `google-genai` SDK Behind `ModelProvider` Protocol
- **Decision:** Use `google-genai` (`genai.Client` + `client.aio.models`) behind an abstract `ModelProvider` interface (`providers/base.py`), with `FakeProvider` reserved for automated tests and explicit opt-in dev checks (`PROMPTSTUDIO_ENABLE_FAKE_PROVIDER=true`).
- **Reason:** Decouples prompt evaluation logic from Gemini SDK specifics, allows zero-network unit/API/E2E testing, and guarantees `FakeProvider` cannot masquerade as real model output.

## ADR-003: Single-Pass `{{variable}}` Rendering with Case/Whitespace-Insensitive Delimiter Escaping
- **Decision:** Replace `str.replace()` loops and `</tag>` exact matches with a single-pass `re.sub` for `{{var}}` and regex escaping for `<\s*/\s*tag\s*>`.
- **Reason:** Prevents recursive variable expansion (`{{a}}` expanding into `{{b}}`) and XML tag breakouts like `</USER_INPUT >`.

## ADR-004: Locally Built Tailwind CSS v4 + Vanilla ES Modules
- **Decision:** Build `web/static/css/app.css` locally via `@tailwindcss/cli` during development/build and serve vanilla ES modules with zero external CDN dependencies.
- **Reason:** Eliminates external runtime CDN dependencies (`cdn.tailwindcss.com`, `chart.js`, FontAwesome), enables reliable offline/local execution, and keeps UI rendering strictly DOM-based (`textContent` / `createElement`) to prevent XSS from model outputs.

## ADR-005: Verified Active Gemini Model IDs & Explicit `"unknown"` Cost Policy
- **Decision:** Default to `gemini-3.8-flash` and configure active Gemini 3/4 models in `config/pricing.yaml`; return `None` (`"unknown"` in UI) for any unlisted model or unmeasured token count.
- **Reason:** `gemini-2.5-*` and `gemini-3.5-flash` are deprecated as of late 2026; pricing must never be fabricated or guessed.

## ADR-006: 7-Step Prompt Optimizer With Separate Verification Call & Deterministic Retention Check
- **Decision:** Implement Prompt Optimizer (`core/optimizer.py`) as the UI home screen (`Optimize`) and `promptstudio optimize` CLI command using distinct `analyze_and_extract`, `rewrite`, and independent `verify_meaning` calls plus deterministic retention checks (`{{variables}}`, URLs, numbers, quoted/proper names, fenced code blocks) with a single automatic retry before reporting failure.
- **Reason:** Separating rewriting from verification prevents self-grading bias, while deterministic checks catch silent token drops that semantic paraphrases might gloss over.

## ADR-007: Assistant Reuses Prompt Optimizer Without Auto-Accept
- **Decision:** Rewire `core/assistant.py` (`critique_and_rewrite_prompt`) to invoke `optimize_prompt()` with optional `goal` and `failure_examples`, pairing static Structure Checks (zero numeric score) with verified diffs and "Run Both on Your Dataset".
- **Reason:** Eliminates duplicated rewrite logic and ensures Assistant rewrites uphold the same detail-preservation, verification, and `count_tokens` guarantees as the home Optimizer.

## ADR-008: Deterministic Seed Case IDs & Server `retryDelay` Recovery
- **Decision:** Assign deterministic `seed:<dataset>:<index>` IDs in `replace_seed_dataset()` (`storage/repositories.py`) and parse server `retryDelay` hints on `429 RESOURCE_EXHAUSTED` in `GeminiProvider` (capped at `65s`), while alerting on mismatched `case_id` sets in `compare_eval_runs()`.
- **Reason:** Prevents server restarts or `promptstudio seed` from orphaning historical `eval_results`, allows 22-case evaluations to complete reliably on Free Tier 15 RPM limits, and prevents mismatched runs from skewing comparison counts.
