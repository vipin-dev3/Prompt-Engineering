"""Unit tests for all 7 graders and the read-only SQL sandbox."""

import json
import pytest

from promptstudio.core.graders import grade_case
from promptstudio.core.sql_sandbox import execute_sandboxed_sql, validate_read_only_sql
from promptstudio.providers.fake import FakeProvider


@pytest.mark.asyncio
async def test_exact_match_and_normalized_label():
    r1 = await grade_case(grader_type="exact_match", output="  Hello ", expected="Hello", grader_config={})
    assert r1.passed is True

    r2 = await grade_case(grader_type="exact_match", output="hello", expected="Hello", grader_config={})
    assert r2.passed is False

    r3 = await grade_case(
        grader_type="normalized_label",
        output='{"label": "sarcastic negative"}',
        expected="SARCASTIC_NEGATIVE",
        grader_config={},
    )
    assert r3.passed is True

    r4 = await grade_case(
        grader_type="normalized_label",
        output="Label: LITERAL_POSITIVE",
        expected="SARCASTIC_NEGATIVE",
        grader_config={},
    )
    assert r4.passed is False


@pytest.mark.asyncio
async def test_regex_and_numeric_tolerance():
    r_reg = await grade_case(
        grader_type="regex",
        output="Conclusion: Node A is faulty.",
        expected="A",
        grader_config={"pattern": r"\b(?:Node\s+)?A\b(?!\s*(?:or|and)\s*[BCDE])"},
    )
    assert r_reg.passed is True

    r_reg_fail = await grade_case(
        grader_type="regex",
        output="Node A or C is faulty.",
        expected="A",
        grader_config={"pattern": r"\b(?:Node\s+)?A\b(?!\s*(?:or|and)\s*[BCDE])"},
    )
    assert r_reg_fail.passed is False

    r_num = await grade_case(
        grader_type="numeric_tolerance",
        output="Step 1: 400 - 120 = 280\nFinal Answer: 285 pallets",
        expected=285,
        grader_config={"abs_tol": 1e-6},
    )
    assert r_num.passed is True


@pytest.mark.asyncio
async def test_json_schema_grader():
    schema = {
        "type": "object",
        "properties": {"org": {"type": "string"}, "amount": {"type": ["number", "null"]}},
        "required": ["org", "amount"],
        "additionalProperties": False,
    }
    ok = await grade_case(
        grader_type="json_schema",
        output='```json\n{"org": "Acme", "amount": 100}\n```',
        expected={"org": "Acme", "amount": 100},
        grader_config={"schema": schema, "check_expected": True},
    )
    assert ok.passed is True

    bad = await grade_case(
        grader_type="json_schema",
        output='{"org": "Acme", "amount": 100, "extra": 1}',
        expected={"org": "Acme", "amount": 100},
        grader_config={"schema": schema},
    )
    assert bad.passed is False


@pytest.mark.asyncio
async def test_sql_result_grader_and_sandbox_security():
    # Equivalent query with different alias/order should pass when order_sensitive=False
    r_ok = await grade_case(
        grader_type="sql_result",
        output="```sql\nSELECT COUNT(*) AS cnt FROM customers WHERE country = 'Germany';\n```",
        expected="SELECT COUNT(*) FROM customers WHERE country = 'Germany';",
        grader_config={"order_sensitive": False},
    )
    assert r_ok.passed is True

    # Destructive SQL must be blocked
    for bad_sql in [
        "DROP TABLE customers;",
        "DELETE FROM orders;",
        "SELECT * FROM customers; DROP TABLE customers;",
        "PRAGMA table_info(customers);",
    ]:
        with pytest.raises(ValueError):
            validate_read_only_sql(bad_sql)

    r_bad = await grade_case(
        grader_type="sql_result",
        output="DELETE FROM customers;",
        expected="SELECT COUNT(*) FROM customers;",
        grader_config={},
    )
    assert r_bad.passed is False
    assert "rejected" in r_bad.reason.lower()

    cols, rows = execute_sandboxed_sql("SELECT name FROM customers WHERE id = 1")
    assert cols == ["name"]
    assert rows == [("Alice Meyer",)]


@pytest.mark.asyncio
async def test_llm_judge_grader_with_fake_provider():
    fake_judge = FakeProvider(
        responder=lambda req: json.dumps({"passed": True, "score": 0.9, "reason": "Meets rubric."})
    )
    res = await grade_case(
        grader_type="llm_judge",
        output="Clear and accurate summary.",
        expected="Reference summary",
        grader_config={"rubric": "Must be clear and accurate."},
        judge_provider=fake_judge,
        judge_model_id="gemini-3.8-flash",
    )
    assert res.passed is True
    assert res.score == 0.9
    assert res.reason == "Meets rubric."
    assert res.judge_usage is not None
