"""Export user-selected local runs to demo_data/ for read-only portfolio deployments.

Examples (run from promptstudio/):
    # 1. Inspect local recorded runs
    .venv/Scripts/python.exe scripts/export_demo_data.py --list

    # 2. Export specific selected IDs / prompt names to ../demo_data
    .venv/Scripts/python.exe scripts/export_demo_data.py ^
        --optimizer-id c6f517eb d9b292db ^
        --prompt-name phase2-sarcasm-demo ^
        --eval-id 53dbdebf 59bfdc1f 326b1af8 27989bbc

    # 3. Clear local SQLite history after exporting (keeps seed datasets intact)
    .venv/Scripts/python.exe scripts/export_demo_data.py --clear-local-history
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from promptstudio.core.config import get_settings
from promptstudio.core.demo_data import (
    clear_local_history,
    default_demo_data_dir,
    export_selected_runs,
    list_exportable_runs,
)


def main() -> int:
    cfg = get_settings()
    parser = argparse.ArgumentParser(description="Export selected PromptStudio runs to demo_data/.")
    parser.add_argument("--db", default=str(cfg.resolved_db_path), help="Path to local SQLite DB.")
    parser.add_argument(
        "--out",
        default=str(default_demo_data_dir(Path(__file__).resolve().parent.parent)),
        help="Destination demo_data directory.",
    )
    parser.add_argument("--list", action="store_true", help="List available runs in the local DB.")
    parser.add_argument("--optimizer-id", nargs="*", default=[], help="Optimizer run IDs (or prefixes).")
    parser.add_argument("--playground-id", nargs="*", default=[], help="Playground run IDs (or prefixes).")
    parser.add_argument("--eval-id", nargs="*", default=[], help="Eval run IDs (or prefixes).")
    parser.add_argument("--prompt-name", nargs="*", default=[], help="Saved prompt names or IDs.")
    parser.add_argument(
        "--clear-local-history",
        action="store_true",
        help="Wipe local user run history and custom prompts from SQLite after exporting.",
    )
    args = parser.parse_args()

    db_path = Path(args.db)
    out_dir = Path(args.out)

    if args.list:
        print(json.dumps(list_exportable_runs(db_path), indent=2))
        return 0

    if any([args.optimizer_id, args.playground_id, args.eval_id, args.prompt_name]):
        counts = export_selected_runs(
            db_path,
            out_dir,
            optimizer_ids=args.optimizer_id,
            playground_ids=args.playground_id,
            eval_ids=args.eval_id,
            prompt_names=args.prompt_name,
        )
        print(f"Exported verbatim runs to {out_dir}: {counts}")

    if args.clear_local_history:
        res = clear_local_history(db_path)
        print(f"Cleared local SQLite history ({res['deleted_rows']} rows removed; seed datasets kept).")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
