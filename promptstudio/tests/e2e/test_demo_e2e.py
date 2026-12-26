"""Browser E2E tests for read-only APP_MODE=demo portfolio UI and /about page."""

import socket
import threading
import time
from pathlib import Path

import pytest
import uvicorn
from playwright.sync_api import sync_playwright
from promptstudio.api.main import create_app
from promptstudio.core.config import Settings


@pytest.mark.e2e
def test_demo_mode_browser_ui_and_about_page(tmp_path: Path):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        port = int(s.getsockname()[1])

    repo_demo_data = Path(__file__).resolve().parents[3] / "demo_data"
    cfg = Settings(
        _env_file=None,
        APP_MODE="demo",
        PROMPTSTUDIO_HOST="127.0.0.1",
        PROMPTSTUDIO_PORT=port,
        PROMPTSTUDIO_DB_PATH=str(tmp_path / "demo_ui.db"),
        PROMPTSTUDIO_DEMO_DATA_DIR=str(repo_demo_data),
    )
    server = uvicorn.Server(uvicorn.Config(create_app(cfg), host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 10.0
    while not server.started and time.time() < deadline:
        time.sleep(0.05)
    assert server.started

    console_errors: list[str] = []
    page_errors: list[str] = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 1280, "height": 840})
            page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
            page.on("pageerror", lambda e: page_errors.append(str(e)))

            page.goto(f"http://127.0.0.1:{port}", wait_until="networkidle")
            page.wait_for_function(
                "() => document.querySelector('#provider-mode-badge')?.textContent === 'PUBLIC DEMO'"
            )
            page.wait_for_selector("#opt-results-box:not(.hidden)")
            assert page.locator("#opt-btn-run").is_disabled()
            assert "Recorded run" in page.locator("#opt-history-list").inner_text()
            assert "Run locally to try this with your own key" in page.locator("#opt-lbl-status").inner_text()

            page.click("button[data-nav='evals']")
            page.wait_for_selector("#eval-run-detail >> text=Recorded run")
            assert page.locator("#btn-run-eval").is_disabled()

            page.click("button[data-nav='compare']")
            page.wait_for_selector("#compare-results-container >> text=Baseline:")
            assert page.locator("#btn-run-compare").is_disabled()

            page.goto(f"http://127.0.0.1:{port}/about", wait_until="networkidle")
            page.wait_for_selector("#view-about:not(.hidden)")
            assert page.locator("#view-about svg").is_visible()
            assert "github.com/vipin-dev3/Prompt-Engineering" in page.locator("#view-about").inner_html()
            browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=5)

    assert console_errors == []
    assert page_errors == []
