"""Programmatic verification of all 4 curated seed datasets."""

from pathlib import Path
import jsonschema

from promptstudio.core.sql_sandbox import execute_sandboxed_sql
from promptstudio.data.seed_datasets import (
    ENTITY_SCHEMA,
    ensure_seed_datasets,
    solve_node_fault_puzzle,
)
from promptstudio.storage.db import init_db


def test_seed_datasets_counts_and_reference_verification(tmp_path: Path):
    db_path = tmp_path / "seed_test.db"
    init_db(db_path)
    seeded = ensure_seed_datasets(db_path)
    by_name = {d["name"]: d for d in seeded}

    assert set(by_name.keys()) == {
        "sentiment_sarcasm",
        "entity_extraction",
        "nl_to_sql",
        "multi_step_reasoning",
    }

    for name, ds in by_name.items():
        assert len(ds["cases"]) >= 20, f"{name} has fewer than 20 cases"

    # 1. Verify every entity_extraction expected object satisfies ENTITY_SCHEMA
    for c in by_name["entity_extraction"]["cases"]:
        jsonschema.validate(instance=c["expected"], schema=ENTITY_SCHEMA)

    # 2. Execute every nl_to_sql reference query in the read-only sandbox
    for c in by_name["nl_to_sql"]["cases"]:
        cols, rows = execute_sandboxed_sql(c["expected"], timeout_s=0.5)
        assert len(cols) >= 1
        assert isinstance(rows, list)

    # 3. Verify node fault puzzle exhaustive solver & integer warehouse arithmetic
    assert solve_node_fault_puzzle() == "A"
    warehouse_case = by_name["multi_step_reasoning"]["cases"][0]
    assert warehouse_case["expected"] == 285
