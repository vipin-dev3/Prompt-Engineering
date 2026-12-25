"""Unit tests for the 7-step Prompt Optimizer and 20 messy sample prompts."""

import json

import pytest
from promptstudio.api.routes.optimizer import load_sample_prompts
from promptstudio.cli.main import main as cli_main
from promptstudio.core.config import Settings
from promptstudio.core.optimizer import (
    optimize_prompt,
    prove_it_run_both,
    verify_deterministic_preservation,
)
from promptstudio.providers.fake import FakeProvider


def test_deterministic_preservation_checks_all_protected_tokens():
    orig = (
        "Contact Alice Johnson (alice@acme.example) at https://status.acme.example/v2 "
        "within 48 hours for {{ticket_id}}.\n```python\ndef run(x):\n    return x + 1\n```"
    )
    good = (
        "Reply to Alice Johnson (alice@acme.example) using https://status.acme.example/v2 "
        "within 48 hours regarding {{ticket_id}}.\n```python\ndef run(x):\n    return x + 1\n```"
    )
    ok = verify_deterministic_preservation(orig, good)
    assert ok["passed"] is True

    bad = (
        "Reply to Sarah within 24 hours at https://wrong.example.\n"
        "```python\ndef run(x):\n    return x + 2\n```"
    )
    fail = verify_deterministic_preservation(orig, bad)
    assert fail["passed"] is False
    assert "ticket_id" in fail["missing_variables"]
    assert "48" in fail["missing_numbers"]
    assert any("status.acme.example" in u for u in fail["missing_urls"])
    assert any("Alice Johnson" in n for n in fail["missing_names"])
    assert len(fail["missing_code_blocks"]) == 1


@pytest.mark.asyncio
async def test_optimizer_runs_all_20_messy_samples_preserving_details():
    samples = load_sample_prompts()
    assert len(samples) == 20

    provider = FakeProvider()
    for sample in samples:
        res = await optimize_prompt(
            provider=provider,
            model_id="gemini-3.8-flash",
            original_prompt=sample["prompt"],
            required_details=sample["required_details"],
        )
        assert res["verification"]["passed"] is True, f"Failed sample {sample['id']}: {res['verification']}"
        tr = res["token_report"]
        assert tr["original_input_tokens"] is not None
        assert tr["rewritten_input_tokens"] is not None
        assert tr["token_change_pct"] is not None
        assert res["optimizer_usage"]["call_count"] >= 1
        assert res["optimizer_usage"]["total_tokens"] > 0
        if sample["id"] == "messy_19_already_clear":
            assert res["unchanged"] is True
            assert res["rewritten_prompt"] == sample["prompt"]
            assert tr["token_delta"] == 0


@pytest.mark.asyncio
async def test_optimizer_retries_once_on_verification_failure_and_recovers():
    rewrite_attempts = 0
    verify_calls = 0

    def responder(req):
        nonlocal rewrite_attempts, verify_calls
        props = (req.response_schema or {}).get("properties") or {}
        if "analysis" in props:
            return json.dumps(
                {
                    "analysis": {
                        "already_clear": False,
                        "filler": ["Please"],
                        "repetition": [],
                        "vague_wording": [],
                        "contradictions": [],
                        "missing_information": [],
                    },
                    "intent": {
                        "language": "English",
                        "task": "Reply within 48 hours",
                        "inputs": ["{{ticket}}"],
                        "constraints": ["Never promise refunds"],
                        "output_format": "Plain text",
                        "names": ["Acme Billing"],
                        "numbers": ["48"],
                        "dates": [],
                        "negations": ["never promise refunds"],
                        "examples": [],
                        "urls": ["https://acme.example/help"],
                        "variables": ["ticket"],
                        "preserved_data_or_code": [],
                    },
                }
            )
        if "rewritten_prompt" in props:
            rewrite_attempts += 1
            if rewrite_attempts == 1:
                # First rewrite accidentally drops 48 and URL
                return json.dumps(
                    {
                        "unchanged": False,
                        "rewritten_prompt": "Reply to {{ticket}} for Acme Billing. Never promise refunds.",
                        "clarifying_question": None,
                        "assumptions": [],
                        "longer_reason": None,
                        "structure_rationale": "Shortened.",
                    }
                )
            # Second attempt fixes missing number & URL
            return json.dumps(
                {
                    "unchanged": False,
                    "rewritten_prompt": "Reply to {{ticket}} for Acme Billing within 48 hours (https://acme.example/help). Never promise refunds.",
                    "clarifying_question": None,
                    "assumptions": [],
                    "longer_reason": None,
                    "structure_rationale": "Restored 48 and URL.",
                }
            )
        if "meaning_preserved" in props:
            verify_calls += 1
            if verify_calls == 1:
                return json.dumps(
                    {
                        "meaning_preserved": False,
                        "lost_items": ["48 hours", "https://acme.example/help"],
                        "changed_items": [],
                        "added_requirements": [],
                        "verdict_summary": "Missing 48 and URL.",
                    }
                )
            return json.dumps(
                {
                    "meaning_preserved": True,
                    "lost_items": [],
                    "changed_items": [],
                    "added_requirements": [],
                    "verdict_summary": "All items preserved on retry.",
                }
            )
        return "{}"

    provider = FakeProvider(responder=responder)
    res = await optimize_prompt(
        provider=provider,
        model_id="gemini-3.8-flash",
        original_prompt="Please reply for Acme Billing within 48 hours using https://acme.example/help. Never promise refunds. {{ticket}}",
    )
    assert rewrite_attempts == 2
    assert verify_calls == 2
    assert res["verification"]["retried"] is True
    assert res["verification"]["attempts"] == 2
    assert res["verification"]["passed"] is True
    assert "48" in res["rewritten_prompt"]
    assert "https://acme.example/help" in res["rewritten_prompt"]


@pytest.mark.asyncio
async def test_optimizer_surfaces_failure_after_single_retry():
    def responder(req):
        props = (req.response_schema or {}).get("properties") or {}
        if "analysis" in props:
            return json.dumps(
                {
                    "analysis": {
                        "already_clear": False,
                        "filler": ["Hi"],
                        "repetition": [],
                        "vague_wording": [],
                        "contradictions": [],
                        "missing_information": [],
                    },
                    "intent": {
                        "language": "English",
                        "task": "Extract totals",
                        "inputs": ["{{doc}}"],
                        "constraints": [],
                        "output_format": "JSON",
                        "names": [],
                        "numbers": ["99"],
                        "dates": [],
                        "negations": [],
                        "examples": [],
                        "urls": [],
                        "variables": ["doc"],
                        "preserved_data_or_code": [],
                    },
                }
            )
        if "rewritten_prompt" in props:
            # Persistently omits '99'
            return json.dumps(
                {
                    "unchanged": False,
                    "rewritten_prompt": "Extract totals from {{doc}} as JSON.",
                    "clarifying_question": None,
                    "assumptions": [],
                    "longer_reason": None,
                    "structure_rationale": "Plain",
                }
            )
        if "meaning_preserved" in props:
            return json.dumps(
                {
                    "meaning_preserved": False,
                    "lost_items": ["limit 99"],
                    "changed_items": [],
                    "added_requirements": [],
                    "verdict_summary": "Dropped 99.",
                }
            )
        return "{}"

    provider = FakeProvider(responder=responder)
    res = await optimize_prompt(
        provider=provider,
        model_id="gemini-3.8-flash",
        original_prompt="Hi please extract top 99 totals from {{doc}} in JSON.",
    )
    assert res["verification"]["retried"] is True
    assert res["verification"]["attempts"] == 2
    assert res["verification"]["passed"] is False
    assert "99" in res["verification"]["deterministic"]["missing_numbers"]


@pytest.mark.asyncio
async def test_optimizer_conflict_question_and_longer_rewrite_note_and_prove_it():
    def responder(req):
        props = (req.response_schema or {}).get("properties") or {}
        if "analysis" in props:
            return json.dumps(
                {
                    "analysis": {
                        "already_clear": False,
                        "filler": [],
                        "repetition": [],
                        "vague_wording": ["good"],
                        "contradictions": ["1-sentence summary vs exhaustive details"],
                        "missing_information": ["Output target audience"],
                    },
                    "intent": {
                        "language": "English",
                        "task": "Summarize report",
                        "inputs": ["{{report}}"],
                        "constraints": [],
                        "output_format": "Summary",
                        "names": [],
                        "numbers": [],
                        "dates": [],
                        "negations": [],
                        "examples": [],
                        "urls": [],
                        "variables": ["report"],
                        "preserved_data_or_code": [],
                    },
                }
            )
        if "rewritten_prompt" in props:
            return json.dumps(
                {
                    "unchanged": False,
                    "rewritten_prompt": (
                        "Summarize {{report}} for an executive reader. Keep the executive takeaway to 1 sentence, "
                        "followed by concise bullet points covering metrics, risks, and next steps."
                    ),
                    "clarifying_question": "Do you prefer strictly 1 sentence overall or a 1-sentence headline plus detail bullets?",
                    "assumptions": [
                        "Assumed 1-sentence headline plus short detail bullets resolves the length contradiction."
                    ],
                    "longer_reason": "Expanded slightly to separate headline length from detailed breakdown and target audience.",
                    "structure_rationale": "Clarified contradictory length requests.",
                }
            )
        if "meaning_preserved" in props:
            return json.dumps(
                {
                    "meaning_preserved": True,
                    "lost_items": [],
                    "changed_items": [],
                    "added_requirements": [],
                    "verdict_summary": "Meaning preserved cleanly.",
                }
            )
        return f"OUTPUT_FOR:{req.user_prompt}"

    provider = FakeProvider(responder=responder)
    res = await optimize_prompt(
        provider=provider,
        model_id="gemini-3.8-flash",
        original_prompt="Short good summary of {{report}}.",
    )
    assert res["clarifying_question"] is not None
    assert len(res["assumptions"]) == 1
    assert res["token_report"]["token_delta"] > 0
    assert "Rewrite is longer" in res["explanation_note"]

    prove = await prove_it_run_both(
        provider=provider,
        model_id="gemini-3.8-flash",
        original_prompt=res["original_prompt"],
        rewritten_prompt=res["rewritten_prompt"],
        variables={"report": "Q3 revenue rose 12%"},
    )
    assert "Q3 revenue rose 12%" in prove["original"]["rendered_prompt"]
    assert "Q3 revenue rose 12%" in prove["rewritten"]["rendered_prompt"]
    assert prove["deltas"]["output_tokens"] is not None


def test_cli_optimize_and_benchmark_20(tmp_path, capsys):
    cfg = Settings(
        _env_file=None,
        PROMPTSTUDIO_DB_PATH=str(tmp_path / "cli_opt.db"),
        PROMPTSTUDIO_ENABLE_FAKE_PROVIDER=True,
    )
    rc = cli_main(
        [
            "optimize",
            "--prompt",
            "Hi there, please kindly classify {{msg}} into OK or BAD.",
            "--provider",
            "fake",
            "--run-both",
            "--vars",
            '{"msg": "Works great"}',
        ],
        settings=cfg,
    )
    assert rc == 0
    out = capsys.readouterr().out
    assert "Verification  : PASSED" in out
    assert "--- Run Both ---" in out

    rc2 = cli_main(
        ["optimize", "--benchmark-20", "--provider", "fake"],
        settings=cfg,
    )
    assert rc2 == 0
    out2 = capsys.readouterr().out
    assert "Verified preserved: 20/20" in out2
