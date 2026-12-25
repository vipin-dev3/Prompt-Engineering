"""End-to-end browser test: write -> run -> evaluate -> compare (with FakeProvider)."""

import socket
import threading
import time
from pathlib import Path

import pytest
import uvicorn
from playwright.sync_api import expect, sync_playwright
from promptstudio.api.main import create_app
from promptstudio.core.config import Settings


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.mark.e2e
def test_write_run_evaluate_compare_e2e(tmp_path: Path):
    port = _free_port()
    cfg = Settings(
        _env_file=None,
        PROMPTSTUDIO_HOST="127.0.0.1",
        PROMPTSTUDIO_PORT=port,
        PROMPTSTUDIO_DB_PATH=str(tmp_path / "e2e.db"),
        PROMPTSTUDIO_ENABLE_FAKE_PROVIDER=True,
        PROMPTSTUDIO_MAX_COST_USD=5.0,
    )
    app = create_app(settings=cfg)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    # Wait until server is ready
    deadline = time.time() + 10.0
    while not server.started and time.time() < deadline:
        time.sleep(0.05)
    assert server.started, "Uvicorn E2E server failed to start"

    console_errors: list[str] = []
    page_errors: list[str] = []

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(viewport={"width": 1280, "height": 840})
            page = context.new_page()
            page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
            page.on("pageerror", lambda exc: page_errors.append(str(exc)))

            page.goto(f"http://127.0.0.1:{port}", wait_until="networkidle")

            # Verify FakeProvider badge is visibly shown
            badge = page.locator("#provider-mode-badge")
            assert badge.is_visible()
            expect(badge).to_contain_text("FAKE PROVIDER")

            # 0. HOME SCREEN (OPTIMIZER): Optimize a messy prompt, run both, send to Playground
            page.fill("#opt-txt-prompt", "Hi there, please kindly classify {{message}} cleanly.")
            page.click("#opt-btn-run")
            page.wait_for_selector("#opt-results-box:not(.hidden)")
            assert "VERIFIED" in page.locator("#opt-verify-badge").inner_text()
            page.click("#opt-btn-run-both")
            page.wait_for_selector("#opt-prove-results:not(.hidden)")
            assert "Original Output" in page.locator("#opt-prove-results").inner_text()

            # Switch to Playground
            page.click("button[data-nav='playground']")

            # 1. WRITE: Save immutable v1 and v2, then diff them
            page.fill("#txt-system-prompt", "Classify sentiment cleanly.")
            page.fill("#txt-user-prompt", "Classify message:\n<msg>\n{{message}}\n</msg>")
            page.fill("#inp-save-prompt-name", "e2e-sentiment")
            page.fill("#inp-save-version-notes", "initial draft")
            page.click("#btn-save-version")
            page.wait_for_selector("#prompt-versions-list >> text=v1")

            page.fill(
                "#txt-system-prompt",
                "Classify strictly into LITERAL_POSITIVE, LITERAL_NEGATIVE, or SARCASTIC_NEGATIVE.",
            )
            page.fill("#inp-save-version-notes", "strict labels")
            page.click("#btn-save-version")
            page.wait_for_selector("#prompt-versions-list >> text=v2")

            page.click("#btn-run-diff")
            page.wait_for_selector("#pre-version-diff:not(.hidden)")
            diff_text = page.locator("#pre-version-diff").inner_text()
            assert "+Classify strictly into LITERAL_POSITIVE" in diff_text

            # 2. RUN: Stream prompt in Playground and verify real usage metrics render
            page.click("#btn-run-stream")
            page.wait_for_function(
                "() => document.getElementById('lbl-run-state').textContent.includes('Done')"
            )
            assert "FakeProvider" in page.locator("#pre-model-output").inner_text()
            assert page.locator("#metric-total-tokens").inner_text() not in ("—", "")

            # Toggle theme and verify class flips
            page.click("#btn-theme-toggle")
            assert not page.evaluate("() => document.documentElement.classList.contains('dark')")
            page.click("#btn-theme-toggle")
            assert page.evaluate("() => document.documentElement.classList.contains('dark')")

            # 3. EVALUATE: Switch to Evaluations tab, run v1 against sentiment_sarcasm
            page.click("button[data-nav='evals']")
            page.wait_for_selector("#eval-sel-prompt option:has-text('e2e-sentiment — v1')", state="attached")
            v1_val = page.locator("#eval-sel-prompt option:has-text('e2e-sentiment — v1')").get_attribute(
                "value"
            )
            page.select_option("#eval-sel-prompt", v1_val)
            ds_val = page.locator("#eval-sel-dataset option:has-text('sentiment_sarcasm')").get_attribute(
                "value"
            )
            page.select_option("#eval-sel-dataset", ds_val)
            page.click("#btn-run-eval")
            page.wait_for_selector("#eval-run-detail >> text=Case #22")

            # 4. COMPARE: Switch to Compare tab, compare v1 vs v2 on sentiment_sarcasm
            page.click("button[data-nav='compare']")
            page.wait_for_selector("#cmp-sel-version-a option:has-text('e2e-sentiment v1')", state="attached")
            cmp_a = page.locator("#cmp-sel-version-a option:has-text('e2e-sentiment v1')").get_attribute(
                "value"
            )
            cmp_b = page.locator("#cmp-sel-version-b option:has-text('e2e-sentiment v2')").get_attribute(
                "value"
            )
            cmp_ds = page.locator("#cmp-sel-dataset option:has-text('sentiment_sarcasm')").get_attribute(
                "value"
            )
            page.select_option("#cmp-sel-dataset", cmp_ds)
            page.select_option("#cmp-sel-version-a", cmp_a)
            page.select_option("#cmp-sel-version-b", cmp_b)
            page.click("#btn-run-compare")
            page.wait_for_selector("#compare-results-container >> text=Baseline:")
            assert "Case #22" in page.locator("#compare-results-container").inner_text()

            # Verify Command Palette opens with Ctrl+K and closes with Escape
            page.keyboard.press("Control+k")
            page.wait_for_selector("#cmd-palette-dialog:not(.hidden)")
            page.fill("#cmd-palette-input", "Playground")
            page.keyboard.press("Enter")
            page.wait_for_selector("#view-playground:not(.hidden)")
            page.click("button[data-nav='optimizer']")

            # Multi-viewport responsive check (360x800, 390x844, 768x1024) + bottom tabbar + touch sizing
            for vw, vh in ((360, 800), (390, 844), (768, 1024)):
                page.set_viewport_size({"width": vw, "height": vh})
                if vw < 768:
                    # Verify mobile bottom tabbar navigation and active indicator
                    assert page.locator("#mobile-bottom-nav").is_visible()
                    page.click("button[data-mobile-nav='playground']")
                    assert page.locator("#view-playground").is_visible()
                    # Verify wrap toggle on Model Output code box
                    wrap_btn = page.locator("button[data-wrap-target='pre-model-output']")
                    wrap_btn.click()
                    assert wrap_btn.get_attribute("aria-pressed") == "false"
                    wrap_btn.click()
                    assert wrap_btn.get_attribute("aria-pressed") == "true"
                    # Verify mobile touch target height >= 44px and input font-size >= 16px
                    run_box = page.locator("#btn-run-stream").bounding_box()
                    assert run_box is not None and run_box["height"] >= 44, (
                        f"Touch target height {run_box} < 44px at {vw}px"
                    )
                    inp_fs = page.evaluate(
                        "() => parseFloat(getComputedStyle(document.getElementById('inp-save-prompt-name')).fontSize)"
                    )
                    assert inp_fs >= 16, f"Input font-size {inp_fs}px < 16px at {vw}px"

                for nav_name in (
                    "optimizer",
                    "playground",
                    "datasets",
                    "evals",
                    "compare",
                    "labs",
                    "assistant",
                    "injection",
                    "templates",
                    "history",
                ):
                    if vw < 768:
                        page.click("#btn-mobile-drawer")
                        page.wait_for_selector("#app-sidebar.is-drawer-open")
                    page.click(f"button[data-nav='{nav_name}']")
                    overflow = page.evaluate("() => document.documentElement.scrollWidth > window.innerWidth")
                    assert overflow is False, f"Horizontal overflow detected on {vw}x{vh} view: {nav_name}"

            # Reset to desktop and test keyboard tablist navigation
            page.set_viewport_size({"width": 1440, "height": 900})
            opt_tab = page.locator("button[data-nav='optimizer']")
            opt_tab.focus()
            page.keyboard.press("ArrowRight")
            assert page.locator("button[data-nav='playground']").get_attribute("aria-selected") == "true"

            browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=5)

    assert console_errors == [], f"Console errors: {console_errors}"
    assert page_errors == [], f"Page errors: {page_errors}"
