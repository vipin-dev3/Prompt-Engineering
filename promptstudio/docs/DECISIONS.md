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
