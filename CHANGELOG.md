# Changelog

All notable changes to **PromptStudio** are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0] - 2026-12-25

### Added
- **Prompt Optimizer (`optimize`):** 7-step analysis, intent extraction, filler/contradiction rewriting, separate verification call + deterministic literal preservation checks, token delta reporting via provider `count_tokens`, and side-by-side "Run Both" comparisons across CLI, API, and UI.
- **Playground & Versioning:** Single-pass `{{var}}` rendering with XML delimiter escaping, SSE streaming output, JSON Schema constraints, thinking-level controls, and immutable version storage with diffs in SQLite.
- **Benchmarks & Graders:** 4 curated 22-case datasets (`sentiment_sarcasm`, `entity_extraction`, `nl_to_sql`, `multi_step_reasoning`), CSV/JSONL import, pre-flight cost estimation gate, and 7 graders including a read-only SQLite sandbox.
- **Compare & Technique Labs:** Side-by-side multi-target comparison matrix with McNemar exact *p*-values, zero/one/few-shot labs, Chain-of-Thought, self-consistency voting, and prompt chains.
- **Assistant & Injection Lab:** Structure checklist analyzer, Optimizer-backed rewrites, heuristic injection scanner, and attack suite grader alongside reusable YAML template blueprints.
- **Editorial Web UI & Accessibility:** Self-hosted `Inter` and `JetBrains Mono` fonts, dark/light themes, collapsible sidebar, mobile drawer, `Ctrl/Cmd+K` command palette, `GZipMiddleware`, and cache headers.
- **Engineering & Release Setup:** MIT `LICENSE`, `CONTRIBUTING.md`, `SECURITY.md`, `.editorconfig`, `.pre-commit-config.yaml`, `ruff`, `mypy`, `pytest-cov` (`85%` coverage, 56 tests passing), Dependabot, GitHub Actions CI & tag release workflows, and reproducible Playwright asset generator in `docs/scripts/capture_demo_assets.py`.
