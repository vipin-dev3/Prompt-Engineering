## Summary
Why is this change needed and what does it change?

## Scope
- [ ] Only modifies `promptstudio/` or docs/CI (legacy root prototype files untouched)
- [ ] No hardcoded or fabricated model outputs, scores, token counts, or costs
- [ ] No `innerHTML` or native `alert()`/`confirm()`/`prompt()` introduced in UI code

## Verification
- [ ] `.venv\Scripts\ruff.exe check .` & `.venv\Scripts\ruff.exe format --check .`
- [ ] `.venv\Scripts\mypy.exe --config-file pyproject.toml`
- [ ] `.venv\Scripts\pytest.exe tests/ --cov=promptstudio --cov-report=term-missing -v`
