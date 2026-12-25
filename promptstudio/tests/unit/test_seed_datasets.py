"""Programmatic verification of all 4 curated seed datasets."""

import math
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

    # 1. Verify every entity_extraction expected object satisfies ENTITY_SCHEMA and source-text presence
    for c in by_name["entity_extraction"]["cases"]:
        exp = c["expected"]
        txt = c["input_vars"]["record"]
        jsonschema.validate(instance=exp, schema=ENTITY_SCHEMA)
        if exp["org_name"] is not None:
            assert exp["org_name"] in txt
        if exp["quarter"] is not None:
            assert exp["quarter"] in txt
        assert exp["status"] in txt
        for tag in exp["tags"]:
            assert tag.lower() in txt.lower()

    # 2. Execute every nl_to_sql reference query in the read-only sandbox
    for c in by_name["nl_to_sql"]["cases"]:
        cols, rows = execute_sandboxed_sql(c["expected"], timeout_s=0.5)
        assert len(cols) >= 1
        assert len(rows) >= 1

    # 3. Verify stable deterministic IDs across re-seeding
    seeded_again = ensure_seed_datasets(db_path)
    by_name_again = {d["name"]: d for d in seeded_again}
    for name in by_name:
        ids_1 = [c["id"] for c in by_name[name]["cases"]]
        ids_2 = [c["id"] for c in by_name_again[name]["cases"]]
        assert ids_1 == ids_2

    # 4. Verify all 22 multi_step_reasoning answers programmatically
    r_cases = by_name["multi_step_reasoning"]["cases"]
    expected_computed = [
        int(((400 * 0.70) + 120) * 0.75 - 15),
        solve_node_fault_puzzle(),
        50 + 2 * 10,
        round(12 * 3.5 * 0.08 * 0.85, 4),
        (240 * 60) + (480 * 60) + (360 * 60),
        160 * 1.25 * 0.80,
        36 / (4 * (18 / (3 * 6))),
        round((80 * 0.75) / (110 - 80) * 60, 4),
        int(1200 * 0.85 * 2 / 3),
        1 / (1 / 4 + 1 / 6 - 1 / 12),
        round(10000 * ((350 / 1_000_000) * 1.0 + (120 / 1_000_000) * 4.0), 4),
        0.9 * 0.9 * 100,
        48 + 12,
        min(50, 0.8 * 50 + 7 * 2) - 14,
        (500 - 50) * 1.08,
        40 - (24 + 18 - 8),
        0.8 * 2 + 0.2 * 52,
        ((12 / 40) + (12 / 60)) * 60,
        (7 * 15 * 0.6 * 200) / 1000,
        4 + (6 / 2) + (5 * 0.8),
        30 / (1.5 + 1.0 + 0.5),
        90000 * (0.6 * 0.7 + 0.4),
    ]
    assert len(r_cases) == len(expected_computed)
    for case, computed in zip(r_cases, expected_computed):
        if isinstance(computed, str):
            assert case["expected"] == computed
        else:
            expected_val = case["expected"]
            assert isinstance(expected_val, (int, float, str))
            assert isinstance(computed, (int, float))
            assert math.isclose(float(expected_val), float(computed), rel_tol=1e-6, abs_tol=1e-6)
