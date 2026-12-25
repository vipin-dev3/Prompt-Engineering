"""PromptStudio CLI: `promptstudio optimize`, `promptstudio eval`, and `promptstudio seed`."""

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from promptstudio.api.routes.optimizer import load_sample_prompts
from promptstudio.core.config import Settings, get_settings
from promptstudio.core.eval_runner import EvalRunConfig, estimate_eval_cost, execute_eval
from promptstudio.core.optimizer import optimize_prompt, prove_it_run_both
from promptstudio.data.seed_datasets import ensure_seed_datasets
from promptstudio.providers.base import ProviderConfigError, ProviderError
from promptstudio.providers.registry import get_provider
from promptstudio.storage.db import init_db
from promptstudio.storage.repositories import (
    DatasetRepository,
    EvalRepository,
    OptimizerRepository,
    PromptRepository,
)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="promptstudio", description="PromptStudio CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("seed", help="Initialize SQLite DB and populate curated seed datasets.")

    opt = sub.add_parser("optimize", help="Analyze, rewrite, verify, and measure a prompt.")
    src_group = opt.add_mutually_exclusive_group(required=True)
    src_group.add_argument("--prompt", help="Raw prompt text to optimize.")
    src_group.add_argument("--file", help="Path to a text file containing the prompt.")
    src_group.add_argument(
        "--benchmark-20",
        action="store_true",
        help="Run the optimizer across all 20 curated messy sample prompts and report results.",
    )
    opt.add_argument("--provider", default="gemini", help="Provider name (gemini or fake).")
    opt.add_argument("--model", default=None, help="Override model ID.")
    opt.add_argument(
        "--conflict-answer", default="", help="Optional answer resolving a prompt contradiction."
    )
    opt.add_argument(
        "--run-both", action="store_true", help="Also run original and rewrite on the same model."
    )
    opt.add_argument("--vars", default="{}", help="JSON dict of template variables for --run-both.")
    opt.add_argument("--output", choices=("text", "json"), default="text", help="Output format.")

    ev = sub.add_parser("eval", help="Evaluate a saved prompt version against a dataset.")
    ev.add_argument("--prompt", required=True, help="Prompt name or ID.")
    ev.add_argument("--version", type=int, default=None, help="Prompt version number (defaults to latest).")
    ev.add_argument("--dataset", required=True, help="Dataset name or ID.")
    ev.add_argument("--provider", default="gemini", help="Provider name (gemini or fake).")
    ev.add_argument("--model", default=None, help="Override model ID.")
    ev.add_argument("--repeats", type=int, default=1, help="Number of repeats per case (default: 1).")
    ev.add_argument("--threshold", type=float, default=0.8, help="Minimum pass rate [0..1] for exit code 0.")
    ev.add_argument(
        "--yes", action="store_true", help="Proceed automatically if estimated cost exceeds limit."
    )
    ev.add_argument("--output", choices=("text", "json"), default="text", help="Output format.")
    return parser


async def _run_eval_cli(args: argparse.Namespace, settings: Settings) -> int:
    init_db(settings.resolved_db_path)
    prompt_repo = PromptRepository(settings.resolved_db_path)
    dataset_repo = DatasetRepository(settings.resolved_db_path)
    eval_repo = EvalRepository(settings.resolved_db_path)

    version = prompt_repo.get_version_by_number(args.prompt, args.version)
    if version is None:
        print(
            f"Error: Prompt '{args.prompt}' (version={args.version or 'latest'}) not found.", file=sys.stderr
        )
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
            f"${summary['total_cost_usd']:.6f}" if summary.get("total_cost_usd") is not None else "unknown"
        )
        lat_str = (
            f"{summary['p50_latency_ms']} ms" if summary.get("p50_latency_ms") is not None else "unknown"
        )
        print(f"Eval Run   : {run['id']}")
        print(f"Prompt     : {cfg.prompt_name}")
        print(f"Dataset    : {dataset['name']} ({summary['total_cases']} cases x {args.repeats} repeats)")
        print(f"Provider   : {run['provider']} / {run['model_id']}")
        print(
            f"Pass Rate  : {pass_rate * 100:.1f}% ({summary['passed_executions']}/{summary['total_executions']})"
        )
        print(f"Mean Score : {summary['mean_score']:.4f} (stddev {summary['score_stddev']:.4f})")
        print(f"p50 Latency: {lat_str}")
        print(f"Total Cost : {cost_str}")
        print(f"Threshold  : {args.threshold * 100:.1f}%")

    return 0 if pass_rate >= args.threshold else 1


async def _run_optimize_cli(args: argparse.Namespace, settings: Settings) -> int:
    init_db(settings.resolved_db_path)
    opt_repo = OptimizerRepository(settings.resolved_db_path)

    try:
        provider = get_provider(args.provider, settings=settings)
    except ProviderConfigError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    model_id = (args.model or settings.default_model).strip()

    if args.benchmark_20:
        samples = load_sample_prompts()
        if not samples:
            print("Error: data/sample_prompts_20.yaml not found or empty.", file=sys.stderr)
            return 2
        results: List[Dict[str, Any]] = []
        failed_count = 0
        for sample in samples:
            res = await optimize_prompt(
                provider=provider,
                model_id=model_id,
                original_prompt=sample["prompt"],
                required_details=sample.get("required_details"),
                timeout_s=settings.request_timeout_s,
            )
            opt_repo.save_run(res)
            passed = bool(res["verification"]["passed"])
            if not passed:
                failed_count += 1
            results.append(
                {
                    "id": sample["id"],
                    "title": sample["title"],
                    "unchanged": res["unchanged"],
                    "verification_passed": passed,
                    "token_report": res["token_report"],
                    "optimizer_total_tokens": res["optimizer_usage"]["total_tokens"],
                }
            )
        if args.output == "json":
            print(
                json.dumps(
                    {"model_id": model_id, "provider": provider.provider_name, "results": results}, indent=2
                )
            )
        else:
            print(f"PromptStudio 20-Sample Benchmark ({provider.provider_name} / {model_id})")
            print("-" * 86)
            for item in results:
                tr = item["token_report"]
                orig_t = tr["original_input_tokens"]
                new_t = tr["rewritten_input_tokens"]
                pct = f"{tr['token_change_pct']:+.1f}%" if tr["token_change_pct"] is not None else "unknown"
                status = "PASS" if item["verification_passed"] else "FAIL"
                tag = "unchanged" if item["unchanged"] else pct
                print(
                    f"[{status}] {item['id']:<28} {orig_t} -> {new_t} tokens ({tag}) | opt_tok={item['optimizer_total_tokens']}"
                )
            print("-" * 86)
            print(f"Verified preserved: {len(results) - failed_count}/{len(results)}")
        return 0 if failed_count == 0 else 1

    raw_prompt = args.prompt
    if args.file:
        p = Path(args.file)
        if not p.exists():
            print(f"Error: File not found: {p}", file=sys.stderr)
            return 2
        raw_prompt = p.read_text(encoding="utf-8")

    try:
        variables = json.loads(args.vars) if args.vars else {}
        if not isinstance(variables, dict):
            raise ValueError("--vars must be a JSON object.")
    except Exception as exc:
        print(f"Error parsing --vars: {exc}", file=sys.stderr)
        return 2

    try:
        result = await optimize_prompt(
            provider=provider,
            model_id=model_id,
            original_prompt=raw_prompt or "",
            conflict_answer=args.conflict_answer,
            timeout_s=settings.request_timeout_s,
        )
        run_id = opt_repo.save_run(result)
        prove_res = None
        if args.run_both:
            prove_res = await prove_it_run_both(
                provider=provider,
                model_id=model_id,
                original_prompt=result["original_prompt"],
                rewritten_prompt=result["rewritten_prompt"],
                variables=variables,
                timeout_s=settings.request_timeout_s,
            )
            opt_repo.attach_prove_it(run_id, prove_res)
    except (ProviderError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    if args.output == "json":
        print(json.dumps({"run_id": run_id, **result, "prove_it": prove_res}, indent=2))
    else:
        tr = result["token_report"]
        usage = result["optimizer_usage"]
        pct_str = f"{tr['token_change_pct']:+.1f}%" if tr["token_change_pct"] is not None else "unknown"
        opt_cost = (
            f"${usage['estimated_cost_usd']:.6f}" if usage["estimated_cost_usd"] is not None else "unknown"
        )
        print(f"Optimizer Run : {run_id} ({result['provider']} / {result['model_id']})")
        print(
            f"Input Tokens  : {tr['original_input_tokens']} -> {tr['rewritten_input_tokens']} ({pct_str}, via {tr['counted_by']})"
        )
        print(f"Optimizer Cost: {usage['total_tokens']} tokens | {usage['total_latency_ms']} ms | {opt_cost}")
        print(
            f"Verification  : {'PASSED' if result['verification']['passed'] else 'FAILED'} (attempts={result['verification']['attempts']})"
        )
        if result["clarifying_question"]:
            print(f"Question      : {result['clarifying_question']}")
        if result["assumptions"]:
            print(f"Assumptions   : {'; '.join(result['assumptions'])}")
        print(f"Note          : {result['explanation_note']}")
        print("\n--- Rewritten Prompt ---\n" + result["rewritten_prompt"])
        if result["diff"]:
            print("\n--- Diff ---\n" + result["diff"])
        if prove_res:
            print(
                f"\n--- Run Both ---\n"
                f"Original : out={prove_res['original']['output_tokens']} think={prove_res['original']['thinking_tokens']} lat={prove_res['original']['latency_ms']}ms\n"
                f"Rewrite  : out={prove_res['rewritten']['output_tokens']} think={prove_res['rewritten']['thinking_tokens']} lat={prove_res['rewritten']['latency_ms']}ms"
            )
    return 0 if result["verification"]["passed"] else 1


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

    if args.command == "optimize":
        return asyncio.run(_run_optimize_cli(args, cfg))

    if args.command == "eval":
        return asyncio.run(_run_eval_cli(args, cfg))

    return 2


if __name__ == "__main__":
    sys.exit(main())
