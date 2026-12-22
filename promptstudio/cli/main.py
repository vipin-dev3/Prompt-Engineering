"""PromptStudio CLI: `promptstudio eval --prompt X --dataset Y` and `promptstudio seed`."""

import argparse
import asyncio
import json
import sys
from typing import List, Optional

from promptstudio.core.config import Settings, get_settings
from promptstudio.core.eval_runner import EvalRunConfig, estimate_eval_cost, execute_eval
from promptstudio.data.seed_datasets import ensure_seed_datasets
from promptstudio.providers.base import ProviderConfigError
from promptstudio.providers.registry import get_provider
from promptstudio.storage.db import init_db
from promptstudio.storage.repositories import DatasetRepository, EvalRepository, PromptRepository


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="promptstudio", description="PromptStudio CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("seed", help="Initialize SQLite DB and populate curated seed datasets.")

    ev = sub.add_parser("eval", help="Evaluate a saved prompt version against a dataset.")
    ev.add_argument("--prompt", required=True, help="Prompt name or ID.")
    ev.add_argument("--version", type=int, default=None, help="Prompt version number (defaults to latest).")
    ev.add_argument("--dataset", required=True, help="Dataset name or ID.")
    ev.add_argument("--provider", default="gemini", help="Provider name (gemini or fake).")
    ev.add_argument("--model", default=None, help="Override model ID.")
    ev.add_argument("--repeats", type=int, default=1, help="Number of repeats per case (default: 1).")
    ev.add_argument("--threshold", type=float, default=0.8, help="Minimum pass rate [0..1] for exit code 0.")
    ev.add_argument("--yes", action="store_true", help="Proceed automatically if estimated cost exceeds limit.")
    ev.add_argument("--output", choices=("text", "json"), default="text", help="Output format.")
    return parser


async def _run_eval_cli(args: argparse.Namespace, settings: Settings) -> int:
    init_db(settings.resolved_db_path)
    prompt_repo = PromptRepository(settings.resolved_db_path)
    dataset_repo = DatasetRepository(settings.resolved_db_path)
    eval_repo = EvalRepository(settings.resolved_db_path)

    version = prompt_repo.get_version_by_number(args.prompt, args.version)
    if version is None:
        print(f"Error: Prompt '{args.prompt}' (version={args.version or 'latest'}) not found.", file=sys.stderr)
        return 2

    dataset = dataset_repo.get_dataset(args.dataset)
    if dataset is None:
        print(f"Error: Dataset '{args.dataset}' not found.", file=sys.stderr)
        return 2
    if not dataset["cases"]:
        print(f"Error: Dataset '{dataset['name']}' has no cases.", file=sys.stderr)
        return 2

    try:
        provider = get_provider(args.provider, settings=settings)
    except ProviderConfigError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    cfg = EvalRunConfig(
        prompt_version_id=version["id"],
        prompt_name=f"{version['prompt_name']} v{version['version_number']}",
        system_prompt=version["system_prompt"],
        user_prompt=version["user_prompt"],
        dataset_id=dataset["id"],
        provider_name=args.provider,
        model_id=args.model or version["model_id"],
        repeats=args.repeats,
        temperature=version["params"].get("temperature"),
        max_output_tokens=version["params"].get("max_output_tokens"),
        thinking_level=version["params"].get("thinking_level"),
        confirm_over_limit=args.yes,
    )

    if not args.yes:
        est = await estimate_eval_cost(
            provider=provider,
            config=cfg,
            cases=dataset["cases"],
            settings=settings,
        )
        if est.exceeds_limit:
            print(
                f"Estimated max cost ${est.estimated_max_cost_usd:.4f} exceeds limit "
                f"${est.max_cost_limit_usd:.4f}. Re-run with --yes to confirm.",
                file=sys.stderr,
            )
            return 2

    run = await execute_eval(
        provider=provider,
        config=cfg,
        cases=dataset["cases"],
        settings=settings,
        eval_repo=eval_repo,
    )
    summary = run["summary"]
    pass_rate = float(summary.get("overall_pass_rate", 0.0))

    if args.output == "json":
        print(json.dumps(run, indent=2))
    else:
        cost_str = (
            f"${summary['total_cost_usd']:.6f}"
            if summary.get("total_cost_usd") is not None
            else "unknown"
        )
        lat_str = (
            f"{summary['p50_latency_ms']} ms"
            if summary.get("p50_latency_ms") is not None
            else "unknown"
        )
        print(f"Eval Run   : {run['id']}")
        print(f"Prompt     : {cfg.prompt_name}")
        print(f"Dataset    : {dataset['name']} ({summary['total_cases']} cases x {args.repeats} repeats)")
        print(f"Provider   : {run['provider']} / {run['model_id']}")
        print(f"Pass Rate  : {pass_rate * 100:.1f}% ({summary['passed_executions']}/{summary['total_executions']})")
        print(f"Mean Score : {summary['mean_score']:.4f} (stddev {summary['score_stddev']:.4f})")
        print(f"p50 Latency: {lat_str}")
        print(f"Total Cost : {cost_str}")
        print(f"Threshold  : {args.threshold * 100:.1f}%")

    return 0 if pass_rate >= args.threshold else 1


def main(argv: Optional[List[str]] = None, settings: Optional[Settings] = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    cfg = settings or get_settings()

    if args.command == "seed":
        init_db(cfg.resolved_db_path)
        seeded = ensure_seed_datasets(cfg.resolved_db_path)
        for ds in seeded:
            print(f"Seeded {ds['name']}: {len(ds['cases'])} cases")
        return 0

    if args.command == "eval":
        return asyncio.run(_run_eval_cli(args, cfg))

    return 2


if __name__ == "__main__":
    sys.exit(main())
