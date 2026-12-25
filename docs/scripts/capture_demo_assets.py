"""Regenerate PromptStudio documentation screenshots and sample CLI/API outputs.

Starts an isolated ephemeral uvicorn instance backed by a temporary SQLite database
with FakeProvider enabled, captures responsive UI screenshots into docs/assets/, and
prints real CLI and HTTP API outputs for documentation verification.

Usage (from promptstudio/):
    .venv/Scripts/python.exe ../docs/scripts/capture_demo_assets.py
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import httpx
import uvicorn
from playwright.sync_api import sync_playwright

REPO_ROOT = Path(__file__).resolve().parents[2]
PROMPTSTUDIO_DIR = REPO_ROOT / "promptstudio"
ASSETS_DIR = REPO_ROOT / "docs" / "assets"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def main() -> int:
    # Ensure promptstudio package resolves cleanly from repo root or promptstudio/
    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))

    from promptstudio.api.main import create_app
    from promptstudio.core.config import Settings

    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    port = _free_port()

    with tempfile.TemporaryDirectory() as tmp:
        db_file = Path(tmp) / "demo.db"
        cfg = Settings(
            _env_file=None,
            PROMPTSTUDIO_HOST="127.0.0.1",
            PROMPTSTUDIO_PORT=port,
            PROMPTSTUDIO_DB_PATH=str(db_file),
            PROMPTSTUDIO_ENABLE_FAKE_PROVIDER=True,
            PROMPTSTUDIO_MAX_COST_USD=5.0,
        )
        app = create_app(settings=cfg)
        server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()

        deadline = time.time() + 10.0
        while not server.started and time.time() < deadline:
            time.sleep(0.05)
        if not server.started:
            raise RuntimeError("Demo server failed to start.")

        base_url = f"http://127.0.0.1:{port}"
        overflows: list[tuple[int, str, str]] = []
        console_errors: list[str] = []

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)

            page.goto(base_url, wait_until="networkidle")
            page.wait_for_function("() => document.querySelector('#provider-mode-badge')?.textContent !== 'Checking…'")

            # 1. Optimizer with a real FakeProvider rewrite + diff + verification
            page.fill(
                "#opt-txt-prompt",
                "Hi there, please kindly classify {{message}} into LITERAL_POSITIVE, "
                "LITERAL_NEGATIVE, or SARCASTIC_NEGATIVE cleanly without extra text.",
            )
            page.click("#opt-btn-run")
            page.wait_for_selector("#opt-results-box:not(.hidden)")
            page.click("#opt-btn-run-both")
            page.wait_for_selector("#opt-prove-results:not(.hidden)")
            page.screenshot(path=str(ASSETS_DIR / "optimizer-dark.png"), full_page=True)

            # Command palette screenshot
            page.keyboard.press("Control+k")
            page.wait_for_selector("#cmd-palette-dialog:not(.hidden)")
            page.screenshot(path=str(ASSETS_DIR / "command-palette.png"), full_page=False)
            page.keyboard.press("Escape")

            # 2. Playground: save v1 & v2, diff, and stream prompt completion
            page.click('button[data-nav="playground"]')
            page.fill("#txt-system-prompt", "Classify customer sentiment strictly by label.")
            page.fill("#txt-user-prompt", "Classify:\n<message>\n{{message}}\n</message>")
            page.fill("#inp-save-prompt-name", "demo-sarcasm")
            page.fill("#inp-save-version-notes", "XML delimited draft")
            page.click("#btn-save-version")
            page.wait_for_selector("#prompt-versions-list >> text=v1")

            page.fill(
                "#txt-system-prompt",
                "Classify strictly into LITERAL_POSITIVE, LITERAL_NEGATIVE, or SARCASTIC_NEGATIVE.",
            )
            page.fill("#inp-save-version-notes", "explicit label list")
            page.click("#btn-save-version")
            page.wait_for_selector("#prompt-versions-list >> text=v2")
            page.click("#btn-run-diff")
            page.wait_for_selector("#pre-version-diff:not(.hidden)")

            page.click("#btn-run-stream")
            page.wait_for_function(
                "() => document.getElementById('lbl-run-state')?.textContent?.includes('Done')"
            )
            page.screenshot(path=str(ASSETS_DIR / "playground-dark.png"), full_page=True)

            # 3. Evaluations
            page.click('button[data-nav="evals"]')
            page.wait_for_selector("#eval-sel-prompt option:has-text('demo-sarcasm — v1')", state="attached")
            v1_val = page.locator("#eval-sel-prompt option:has-text('demo-sarcasm — v1')").get_attribute("value")
            ds_val = page.locator("#eval-sel-dataset option:has-text('sentiment_sarcasm')").get_attribute("value")
            page.select_option("#eval-sel-prompt", v1_val)
            page.select_option("#eval-sel-dataset", ds_val)
            page.click("#btn-run-eval")
            page.wait_for_selector("#eval-run-detail >> text=Case #22")
            page.evaluate("() => document.getElementById('ps-toast-stack')?.replaceChildren()")
            page.screenshot(path=str(ASSETS_DIR / "evals-dark.png"), full_page=True)

            # 4. Compare v1 vs v2
            page.click('button[data-nav="compare"]')
            page.wait_for_selector("#cmp-sel-version-a option:has-text('demo-sarcasm v1')", state="attached")
            cmp_a = page.locator("#cmp-sel-version-a option:has-text('demo-sarcasm v1')").get_attribute("value")
            cmp_b = page.locator("#cmp-sel-version-b option:has-text('demo-sarcasm v2')").get_attribute("value")
            cmp_ds = page.locator("#cmp-sel-dataset option:has-text('sentiment_sarcasm')").get_attribute("value")
            page.select_option("#cmp-sel-dataset", cmp_ds)
            page.select_option("#cmp-sel-version-a", cmp_a)
            page.select_option("#cmp-sel-version-b", cmp_b)
            page.click("#btn-run-compare")
            page.wait_for_selector("#compare-results-container >> text=Baseline:")
            page.evaluate("() => document.getElementById('ps-toast-stack')?.replaceChildren()")
            page.screenshot(path=str(ASSETS_DIR / "compare-dark.png"), full_page=True)

            # 5. Light theme screenshot on Optimizer
            page.click('button[data-nav="optimizer"]')
            page.click("#btn-theme-toggle")
            page.wait_for_timeout(200)
            page.screenshot(path=str(ASSETS_DIR / "optimizer-light.png"), full_page=True)

            # 6. Mobile 375px dark screenshot
            page.click("#btn-theme-toggle")
            page.set_viewport_size({"width": 375, "height": 812})
            page.wait_for_timeout(200)
            if page.evaluate("() => document.documentElement.scrollWidth > window.innerWidth"):
                overflows.append((375, "dark", "optimizer"))
            page.screenshot(path=str(ASSETS_DIR / "mobile-375-dark.png"), full_page=True)
            browser.close()

        # Real HTTP API sample calls against the running server
        health_resp = httpx.get(f"{base_url}/api/health", timeout=5.0).json()
        opt_resp = httpx.post(
            f"{base_url}/api/optimizer/optimize",
            json={
                "prompt": "Hi please kindly classify {{message}} cleanly without filler.",
                "provider": "fake",
            },
            timeout=10.0,
        ).json()

        # Real CLI output capture against the same temporary SQLite DB
        cli_env = dict(os.environ)
        cli_env["PROMPTSTUDIO_DB_PATH"] = str(db_file)
        cli_env["PROMPTSTUDIO_ENABLE_FAKE_PROVIDER"] = "true"
        cli_res = subprocess.run(
            [
                sys.executable,
                "-m",
                "promptstudio.cli.main",
                "optimize",
                "--prompt",
                "Hi please kindly classify {{message}} cleanly without filler.",
                "--provider",
                "fake",
            ],
            cwd=str(REPO_ROOT),
            env=cli_env,
            capture_output=True,
            text=True,
            check=False,
        )

        server.should_exit = True
        thread.join(timeout=2.0)

    print("ASSETS_WRITTEN:", len(list(ASSETS_DIR.glob("*.png"))))
    print("OVERFLOWS:", overflows)
    print("CONSOLE_ERRORS:", console_errors)
    print("=== SAMPLE HEALTH RESPONSE ===")
    print(json.dumps(health_resp, indent=2))
    print("=== SAMPLE OPTIMIZE API SUMMARY ===")
    print(
        json.dumps(
            {
                "run_id": opt_resp.get("run_id"),
                "rewritten_prompt": opt_resp.get("rewritten_prompt"),
                "verification_passed": (opt_resp.get("verification") or {}).get("passed"),
                "token_metrics": opt_resp.get("token_metrics"),
            },
            indent=2,
        )
    )
    print("=== SAMPLE CLI OUTPUT ===")
    print(cli_res.stdout.strip())
    return 1 if (overflows or console_errors or cli_res.returncode != 0) else 0


if __name__ == "__main__":
    raise SystemExit(main())
