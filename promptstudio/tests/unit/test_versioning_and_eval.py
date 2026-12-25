"""Tests for immutable versioning, diffing, eval runner, and CLI exit codes."""

from pathlib import Path

import pytest
from promptstudio.cli.main import main as cli_main
from promptstudio.core.config import Settings
from promptstudio.core.eval_runner import EvalRunConfig, estimate_eval_cost, execute_eval
from promptstudio.data.seed_datasets import ensure_seed_datasets
from promptstudio.providers.fake import FakeProvider
from promptstudio.storage.db import init_db
from promptstudio.storage.repositories import DatasetRepository, EvalRepository, PromptRepository


def test_immutable_versions_and_diff(tmp_path: Path):
    db_path = tmp_path / "ver.db"
    init_db(db_path)
    repo = PromptRepository(db_path)

    v1 = repo.create_or_add_version(
        name="classifier",
        system_prompt="Classify text.",
        user_prompt="Classify: {{message}}",
        model_id="gemini-3.8-flash",
        notes="initial",
    )
    v2 = repo.create_or_add_version(
        name="classifier",
        system_prompt="Classify text strictly into LITERAL_POSITIVE, LITERAL_NEGATIVE, or SARCASTIC_NEGATIVE.",
        user_prompt="Message:\n{{message}}\nLabel:",
        model_id="gemini-3.8-flash",
        notes="added strict labels",
    )

    assert v1["version_number"] == 1
    assert v2["version_number"] == 2
    # v1 remains untouched
    v1_fetched = repo.get_version(v1["id"])
    assert v1_fetched is not None
    assert v1_fetched["user_prompt"] == "Classify: {{message}}"

    diff = repo.diff_versions(v1["id"], v2["id"])
    assert "-Classify: {{message}}" in diff["user_diff"]
    assert "+Message:" in diff["user_diff"]


@pytest.mark.asyncio
async def test_bad_prompt_scores_lower_than_good_prompt_and_repeats_measure_spread(tmp_path: Path):
    db_path = tmp_path / "eval.db"
    init_db(db_path)
    ds_repo = DatasetRepository(db_path)
    eval_repo = EvalRepository(db_path)
    settings = Settings(_env_file=None, PROMPTSTUDIO_DB_PATH=str(db_path), PROMPTSTUDIO_MAX_COST_USD=5.0)

    ds = ds_repo.create_dataset(
        name="mini_sentiment",
        cases=[
            {
                "input_vars": {"message": "Great product!"},
                "expected": "LITERAL_POSITIVE",
                "grader_type": "normalized_label",
            },
            {
                "input_vars": {"message": "Oh great, delayed 4 hours."},
                "expected": "SARCASTIC_NEGATIVE",
                "grader_type": "normalized_label",
            },
            {
                "input_vars": {"message": "Broken on arrival."},
                "expected": "LITERAL_NEGATIVE",
                "grader_type": "normalized_label",
            },
        ],
    )

    # FakeProvider inspects the prompt: a good prompt with explicit allowed labels scores 100%;
    # a deliberately vague/bad prompt yields conversational rambling that fails normalized_label.
    def smart_vs_vague_responder(req):
        if "SARCASTIC_NEGATIVE" not in req.system_prompt:
            return "The user seems unhappy or maybe okay depending on context."
        if "delayed 4 hours" in req.user_prompt:
            return "SARCASTIC_NEGATIVE"
        if "Broken" in req.user_prompt:
            return "LITERAL_NEGATIVE"
        return "LITERAL_POSITIVE"

    provider = FakeProvider(responder=smart_vs_vague_responder)

    bad_run = await execute_eval(
        provider=provider,
        config=EvalRunConfig(
            prompt_name="bad_prompt",
            system_prompt="Tell me what you think.",
            user_prompt="{{message}}",
            dataset_id=ds["id"],
            provider_name="fake",
            model_id="gemini-3.8-flash",
            repeats=2,
        ),
        cases=ds["cases"],
        settings=settings,
        eval_repo=eval_repo,
    )
    good_run = await execute_eval(
        provider=provider,
        config=EvalRunConfig(
            prompt_name="good_prompt",
            system_prompt="Output ONLY one of: LITERAL_POSITIVE, LITERAL_NEGATIVE, SARCASTIC_NEGATIVE.",
            user_prompt="{{message}}",
            dataset_id=ds["id"],
            provider_name="fake",
            model_id="gemini-3.8-flash",
            repeats=2,
        ),
        cases=ds["cases"],
        settings=settings,
        eval_repo=eval_repo,
    )

    assert bad_run["summary"]["overall_pass_rate"] == 0.0
    assert good_run["summary"]["overall_pass_rate"] == 1.0
    assert bad_run["summary"]["overall_pass_rate"] < good_run["summary"]["overall_pass_rate"]
    assert len(good_run["results"]) == 6
    assert good_run["summary"]["per_case"][0]["repeats"] == 2


@pytest.mark.asyncio
async def test_cost_estimate_flags_over_limit(tmp_path: Path):
    db_path = tmp_path / "cost.db"
    init_db(db_path)
    seeded = ensure_seed_datasets(db_path)
    ds = seeded[0]
    settings = Settings(_env_file=None, PROMPTSTUDIO_DB_PATH=str(db_path), PROMPTSTUDIO_MAX_COST_USD=0.00001)

    est = await estimate_eval_cost(
        provider=FakeProvider(),
        config=EvalRunConfig(
            user_prompt="{{message}}",
            dataset_id=ds["id"],
            provider_name="fake",
            model_id="gemini-4-carbon",
            repeats=2,
        ),
        cases=ds["cases"],
        settings=settings,
    )
    assert est.exceeds_limit is True
    assert est.estimated_max_cost_usd is not None
    assert est.estimated_max_cost_usd > 0.00001


def test_cli_eval_exit_codes(tmp_path: Path, capsys):
    db_path = tmp_path / "cli.db"
    init_db(db_path)
    prompt_repo = PromptRepository(db_path)
    ds_repo = DatasetRepository(db_path)

    prompt_repo.create_or_add_version(
        name="cli-bad",
        system_prompt="Vague prompt",
        user_prompt="Say hello to {{name}}",
        model_id="gemini-3.8-flash",
    )
    ds_repo.create_dataset(
        name="cli-ds",
        cases=[
            {"input_vars": {"name": "Alice"}, "expected": "EXACT_TOKEN_XYZ", "grader_type": "exact_match"}
        ],
    )

    cfg = Settings(
        _env_file=None,
        PROMPTSTUDIO_DB_PATH=str(db_path),
        PROMPTSTUDIO_ENABLE_FAKE_PROVIDER=True,
        PROMPTSTUDIO_MAX_COST_USD=10.0,
    )

    # Bad prompt fails threshold 0.8 -> exit code 1
    rc_fail = cli_main(
        ["eval", "--prompt", "cli-bad", "--dataset", "cli-ds", "--provider", "fake", "--threshold", "0.8"],
        settings=cfg,
    )
    assert rc_fail == 1
    out = capsys.readouterr().out
    assert "Pass Rate  : 0.0%" in out

    # Threshold 0.0 -> exit code 0
    rc_pass = cli_main(
        ["eval", "--prompt", "cli-bad", "--dataset", "cli-ds", "--provider", "fake", "--threshold", "0.0"],
        settings=cfg,
    )
    assert rc_pass == 0
