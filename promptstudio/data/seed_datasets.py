"""Curated seed datasets (>= 20 cases each across 4 prompt engineering benchmarks).

Every numeric/logic/SQL reference answer here is verified programmatically by tests.
"""

from pathlib import Path
from typing import Any, Dict, List, Tuple

from promptstudio.storage.repositories import DatasetRepository

ENTITY_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "org_name": {"type": ["string", "null"]},
        "quarter": {"type": ["string", "null"]},
        "amount_usd": {"type": ["number", "null"]},
        "status": {"type": "string", "enum": ["ACTIVE", "PENDING", "RESOLVED", "CANCELLED"]},
        "tags": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["org_name", "quarter", "amount_usd", "status", "tags"],
    "additionalProperties": False,
}

SQL_SCHEMA_TEXT = (
    "SQLite tables:\n"
    "- customers(id, name, email, country, tier, created_at)\n"
    "- products(id, sku, name, category, unit_price, in_stock)\n"
    "- orders(id, customer_id, status, order_date, discount_pct)\n"
    "- order_items(id, order_id, product_id, quantity, unit_price)\n"
    "- support_tickets(id, customer_id, priority, status, created_at, resolved_at)"
)


def solve_node_fault_puzzle() -> str:
    """Exhaustive truth-table verification for the 5-node cluster puzzle.

    Statements:
      A says: B is faulty (partitioned).
      B says: C is healthy.
      C says: A is lying (A is faulty).
    Constraint: at most one node in {A, B, C, D, E} is faulty; healthy nodes tell the truth.
    """
    nodes = ["A", "B", "C", "D", "E"]
    valid_faults: List[str] = []
    # Check 0 faults and 1 fault cases
    for faulty in [None] + nodes:
        healthy = {n: (n != faulty) for n in nodes}
        # If node is healthy, its statement must hold
        if healthy["A"] and not (not healthy["B"]):
            continue
        if healthy["B"] and not healthy["C"]:
            continue
        if healthy["C"] and not (not healthy["A"]):
            continue
        valid_faults.append(faulty or "NONE")
    assert valid_faults == ["A"], f"Expected unique fault ['A'], got {valid_faults}"
    return valid_faults[0]


def _sentiment_cases() -> List[Dict[str, Any]]:
    raw = [
        (
            "Battery comfortably lasts 11 hours on a single charge and runs silent.",
            "LITERAL_POSITIVE",
            ["clear"],
        ),
        (
            "The screen cracked on day one and support never replied to my ticket.",
            "LITERAL_NEGATIVE",
            ["clear"],
        ),
        (
            "Oh fantastic, my flight got delayed another 4 hours. Just what I needed today!",
            "SARCASTIC_NEGATIVE",
            ["sarcasm"],
        ),
        (
            "Brilliant! Customer support kept me on hold for 90 minutes. World-class service!",
            "SARCASTIC_NEGATIVE",
            ["sarcasm"],
        ),
        (
            "Delivery arrived two days early and every item was packed securely.",
            "LITERAL_POSITIVE",
            ["clear"],
        ),
        (
            "Sure, charging $25 for a 50KB PDF receipt is totally reasonable.",
            "SARCASTIC_NEGATIVE",
            ["sarcasm"],
        ),
        ("Setup took 3 minutes and the mobile app synced immediately.", "LITERAL_POSITIVE", ["clear"]),
        (
            "It works well overall, though the power brick gets quite warm under load.",
            "NEUTRAL_MIXED",
            ["mixed"],
        ),
        (
            "Nothing says luxury hotel like discovering cold shower water at 6 AM.",
            "SARCASTIC_NEGATIVE",
            ["sarcasm"],
        ),
        (
            "Complete waste of money; the hinge snapped within a week of normal use.",
            "LITERAL_NEGATIVE",
            ["clear"],
        ),
        (
            "The docs are clear, yet onboarding still requires three manual approval emails.",
            "NEUTRAL_MIXED",
            ["mixed"],
        ),
        (
            "Love how the update deleted my saved filters. Super helpful redesign!",
            "SARCASTIC_NEGATIVE",
            ["sarcasm"],
        ),
        ("Our team cut report generation time from 40 minutes to 2 minutes.", "LITERAL_POSITIVE", ["clear"]),
        (
            "Refund took six weeks to process and required four follow-up calls.",
            "LITERAL_NEGATIVE",
            ["clear"],
        ),
        (
            "Yeah, waiting in line for two hours to pick up an 'express' order was peak efficiency.",
            "SARCASTIC_NEGATIVE",
            ["sarcasm"],
        ),
        (
            "Audio quality is crisp, although the microphone picks up background keyboard clicks.",
            "NEUTRAL_MIXED",
            ["mixed"],
        ),
        (
            "Best technical workshop I have attended this year—practical labs from start to finish.",
            "LITERAL_POSITIVE",
            ["clear"],
        ),
        (
            "Thrilled that the 'zero-downtime' migration took our checkout offline for 45 minutes.",
            "SARCASTIC_NEGATIVE",
            ["sarcasm"],
        ),
        (
            "The API returns accurate results, though latency spikes during batch imports.",
            "NEUTRAL_MIXED",
            ["mixed"],
        ),
        (
            "App crashes immediately whenever I open the export dialog on Windows.",
            "LITERAL_NEGATIVE",
            ["clear"],
        ),
        (
            "How thoughtful of the airline to lose my luggage right before a winter trip.",
            "SARCASTIC_NEGATIVE",
            ["sarcasm"],
        ),
        (
            "Pricing is transparent and billing reconciled cleanly with our ERP.",
            "LITERAL_POSITIVE",
            ["clear"],
        ),
    ]
    return [
        {
            "input_vars": {"message": text},
            "expected": label,
            "grader_type": "normalized_label",
            "grader_config": {},
            "tags": tags,
        }
        for text, label, tags in raw
    ]


def _entity_cases() -> List[Dict[str, Any]]:
    records: List[Tuple[str, Dict[str, Any]]] = [
        (
            "Acme Robotics closed a Q3 renewal worth $42,500; status is ACTIVE under enterprise, automation.",
            {
                "org_name": "Acme Robotics",
                "quarter": "Q3",
                "amount_usd": 42500,
                "status": "ACTIVE",
                "tags": ["enterprise", "automation"],
            },
        ),
        (
            "Northwind Logistics contract for Q1 ($18,000) is marked PENDING; tags: shipping.",
            {
                "org_name": "Northwind Logistics",
                "quarter": "Q1",
                "amount_usd": 18000,
                "status": "PENDING",
                "tags": ["shipping"],
            },
        ),
        (
            "Summit Cloud resolved their Q4 billing dispute of $3,200 (status: RESOLVED). Tags: billing, cloud.",
            {
                "org_name": "Summit Cloud",
                "quarter": "Q4",
                "amount_usd": 3200,
                "status": "RESOLVED",
                "tags": ["billing", "cloud"],
            },
        ),
        (
            "Beacon Energy cancelled the Q2 pilot before invoicing; amount not specified. Status CANCELLED. Tags: pilot, energy.",
            {
                "org_name": "Beacon Energy",
                "quarter": "Q2",
                "amount_usd": None,
                "status": "CANCELLED",
                "tags": ["pilot", "energy"],
            },
        ),
        (
            "No organization named on the ticket; Q1 outage credit of $750 is PENDING. Tags: outage.",
            {"org_name": None, "quarter": "Q1", "amount_usd": 750, "status": "PENDING", "tags": ["outage"]},
        ),
        (
            "Helios Biotech expanded their ACTIVE subscription for $125,000; quarter unspecified. Tags: biotech, expansion.",
            {
                "org_name": "Helios Biotech",
                "quarter": None,
                "amount_usd": 125000,
                "status": "ACTIVE",
                "tags": ["biotech", "expansion"],
            },
        ),
        (
            "Cascade Retail flagged Q4 invoice for $9,450 as RESOLVED. Tags: retail, invoice.",
            {
                "org_name": "Cascade Retail",
                "quarter": "Q4",
                "amount_usd": 9450,
                "status": "RESOLVED",
                "tags": ["retail", "invoice"],
            },
        ),
        (
            "Vertex Media order cancelled for Q3 ($6,100); status CANCELLED, tags: media.",
            {
                "org_name": "Vertex Media",
                "quarter": "Q3",
                "amount_usd": 6100,
                "status": "CANCELLED",
                "tags": ["media"],
            },
        ),
        (
            "Atlas Freight renewed in Q2 for $54,000; currently ACTIVE. Tags: logistics, renewal.",
            {
                "org_name": "Atlas Freight",
                "quarter": "Q2",
                "amount_usd": 54000,
                "status": "ACTIVE",
                "tags": ["logistics", "renewal"],
            },
        ),
        (
            "Harbor Security audit fee ($12,750) for Q1 remains PENDING. Tags: security, audit.",
            {
                "org_name": "Harbor Security",
                "quarter": "Q1",
                "amount_usd": 12750,
                "status": "PENDING",
                "tags": ["security", "audit"],
            },
        ),
        (
            "Cobalt Grid archived their Q3 incident ticket; no dollar amount applies. Status RESOLVED, tags: incident.",
            {
                "org_name": "Cobalt Grid",
                "quarter": "Q3",
                "amount_usd": None,
                "status": "RESOLVED",
                "tags": ["incident"],
            },
        ),
        (
            "Orion Manufacturing quote of $89,000 is PENDING without a target quarter. Tags: manufacturing.",
            {
                "org_name": "Orion Manufacturing",
                "quarter": None,
                "amount_usd": 89000,
                "status": "PENDING",
                "tags": ["manufacturing"],
            },
        ),
        (
            "Cedar Analytics Q4 retainer ($15,000) is ACTIVE. Tags: analytics, retainer.",
            {
                "org_name": "Cedar Analytics",
                "quarter": "Q4",
                "amount_usd": 15000,
                "status": "ACTIVE",
                "tags": ["analytics", "retainer"],
            },
        ),
        (
            "Anonymous partner cancellation recorded in Q2; no fee charged. Status CANCELLED, tags: partner.",
            {
                "org_name": None,
                "quarter": "Q2",
                "amount_usd": None,
                "status": "CANCELLED",
                "tags": ["partner"],
            },
        ),
        (
            "Solstice Power Q1 grant of $31,200 is ACTIVE; tags: power, grant.",
            {
                "org_name": "Solstice Power",
                "quarter": "Q1",
                "amount_usd": 31200,
                "status": "ACTIVE",
                "tags": ["power", "grant"],
            },
        ),
        (
            "Kestrel Systems closed Q2 support escalation ($0.00 fee) as RESOLVED; tags: support.",
            {
                "org_name": "Kestrel Systems",
                "quarter": "Q2",
                "amount_usd": 0,
                "status": "RESOLVED",
                "tags": ["support"],
            },
        ),
        (
            "Meridian Transit cancelled Q4 expansion ($48,500) — status CANCELLED; tags: transit.",
            {
                "org_name": "Meridian Transit",
                "quarter": "Q4",
                "amount_usd": 48500,
                "status": "CANCELLED",
                "tags": ["transit"],
            },
        ),
        (
            "Redwood Packaging Q3 purchase order for $7,800 is ACTIVE; tags: packaging, po.",
            {
                "org_name": "Redwood Packaging",
                "quarter": "Q3",
                "amount_usd": 7800,
                "status": "ACTIVE",
                "tags": ["packaging", "po"],
            },
        ),
        (
            "Boreal Telecom Q1 SLA credit ($1,950) marked RESOLVED; tags: telecom, sla.",
            {
                "org_name": "Boreal Telecom",
                "quarter": "Q1",
                "amount_usd": 1950,
                "status": "RESOLVED",
                "tags": ["telecom", "sla"],
            },
        ),
        (
            "Pacific Maritime awaiting approval on $64,000 Q2 upgrade (status PENDING); tags: maritime, upgrade.",
            {
                "org_name": "Pacific Maritime",
                "quarter": "Q2",
                "amount_usd": 64000,
                "status": "PENDING",
                "tags": ["maritime", "upgrade"],
            },
        ),
        (
            "Silverline SaaS has an ACTIVE plan at $2,400; quarter not listed. Tags: saas.",
            {
                "org_name": "Silverline SaaS",
                "quarter": None,
                "amount_usd": 2400,
                "status": "ACTIVE",
                "tags": ["saas"],
            },
        ),
        (
            "Granite Construction settled Q3 change order for $27,300 (RESOLVED); tags: construction.",
            {
                "org_name": "Granite Construction",
                "quarter": "Q3",
                "amount_usd": 27300,
                "status": "RESOLVED",
                "tags": ["construction"],
            },
        ),
    ]
    return [
        {
            "input_vars": {"record": text},
            "expected": expected,
            "grader_type": "json_schema",
            "grader_config": {"schema": ENTITY_SCHEMA, "check_expected": True},
            "tags": ["synthetic", "null-handling"] if None in expected.values() else ["synthetic"],
        }
        for text, expected in records
    ]


def _nl_to_sql_cases() -> List[Dict[str, Any]]:
    pairs = [
        (
            "List the names and emails of all ENTERPRISE tier customers, ordered alphabetically by name.",
            "SELECT name, email FROM customers WHERE tier = 'ENTERPRISE' ORDER BY name ASC;",
            True,
        ),
        (
            "Count how many customers live in Germany.",
            "SELECT COUNT(*) FROM customers WHERE country = 'Germany';",
            False,
        ),
        (
            "List all out-of-stock products (in_stock = 0) showing sku and name.",
            "SELECT sku, name FROM products WHERE in_stock = 0;",
            False,
        ),
        (
            "List all PENDING orders with order id, customer_id, and order_date, sorted by order_date.",
            "SELECT id, customer_id, order_date FROM orders WHERE status = 'PENDING' ORDER BY order_date ASC;",
            True,
        ),
        (
            "Calculate the total gross line-item revenue (SUM(quantity * unit_price)) across all COMPLETED orders.",
            "SELECT SUM(oi.quantity * oi.unit_price) FROM order_items oi JOIN orders o ON o.id = oi.order_id WHERE o.status = 'COMPLETED';",
            False,
        ),
        (
            "Show customers in Germany whose COMPLETED orders have gross total > $1,000, returning customer name and gross total ordered highest first.",
            "SELECT c.name, SUM(oi.quantity * oi.unit_price) AS gross_total FROM customers c JOIN orders o ON c.id = o.customer_id JOIN order_items oi ON oi.order_id = o.id WHERE c.country = 'Germany' AND o.status = 'COMPLETED' GROUP BY c.id, c.name HAVING SUM(oi.quantity * oi.unit_price) > 1000 ORDER BY gross_total DESC;",
            True,
        ),
        (
            "Find the top 3 products by total units sold in COMPLETED orders, returning product name and total quantity ordered descending.",
            "SELECT p.name, SUM(oi.quantity) AS total_qty FROM products p JOIN order_items oi ON p.id = oi.product_id JOIN orders o ON o.id = oi.order_id WHERE o.status = 'COMPLETED' GROUP BY p.id, p.name ORDER BY total_qty DESC, p.name ASC LIMIT 3;",
            True,
        ),
        (
            "List customer names who have never placed any order.",
            "SELECT c.name FROM customers c LEFT JOIN orders o ON c.id = o.customer_id WHERE o.id IS NULL;",
            False,
        ),
        (
            "Count open support tickets (status = 'OPEN' and resolved_at IS NULL) grouped by priority.",
            "SELECT priority, COUNT(*) FROM support_tickets WHERE status = 'OPEN' AND resolved_at IS NULL GROUP BY priority;",
            False,
        ),
        (
            "Show the total number of orders per status (COMPLETED, PENDING, CANCELLED).",
            "SELECT status, COUNT(*) FROM orders GROUP BY status;",
            False,
        ),
        (
            "Compute net order total (gross * (1 - discount_pct)) for order 101.",
            "SELECT SUM(oi.quantity * oi.unit_price) * (1.0 - o.discount_pct) FROM orders o JOIN order_items oi ON o.id = oi.order_id WHERE o.id = 101 GROUP BY o.id, o.discount_pct;",
            False,
        ),
        (
            "List distinct countries that have at least one COMPLETED order.",
            "SELECT DISTINCT c.country FROM customers c JOIN orders o ON c.id = o.customer_id WHERE o.status = 'COMPLETED';",
            False,
        ),
        (
            "Find the average unit_price of products per category, rounded to 2 decimal places.",
            "SELECT category, ROUND(AVG(unit_price), 2) FROM products GROUP BY category;",
            False,
        ),
        (
            "List customer name and order id for all orders placed in February 2025, ordered by order id.",
            "SELECT c.name, o.id FROM customers c JOIN orders o ON c.id = o.customer_id WHERE o.order_date >= '2025-02-01' AND o.order_date < '2025-03-01' ORDER BY o.id ASC;",
            True,
        ),
        (
            "Which customers have BOTH a COMPLETED order and an OPEN support ticket? Return distinct customer names.",
            "SELECT DISTINCT c.name FROM customers c JOIN orders o ON c.id = o.customer_id JOIN support_tickets t ON c.id = t.customer_id WHERE o.status = 'COMPLETED' AND t.status = 'OPEN';",
            False,
        ),
        (
            "Count how many distinct products each customer bought in COMPLETED orders, returning customer name and distinct product count for customers with >= 2 distinct products.",
            "SELECT c.name, COUNT(DISTINCT oi.product_id) AS prod_cnt FROM customers c JOIN orders o ON c.id = o.customer_id JOIN order_items oi ON oi.order_id = o.id WHERE o.status = 'COMPLETED' GROUP BY c.id, c.name HAVING COUNT(DISTINCT oi.product_id) >= 2;",
            False,
        ),
        (
            "List all customers registered before 2024-07-01 with their name and created_at, sorted oldest first.",
            "SELECT name, created_at FROM customers WHERE created_at < '2024-07-01' ORDER BY created_at ASC;",
            True,
        ),
        (
            "Find the total inventory value (SUM(unit_price * in_stock)) across all Storage category products.",
            "SELECT SUM(unit_price * in_stock) FROM products WHERE category = 'Storage';",
            False,
        ),
        (
            "List support ticket ids and customer names for HIGH priority tickets that are still OPEN.",
            "SELECT t.id, c.name FROM support_tickets t JOIN customers c ON c.id = t.customer_id WHERE t.priority = 'HIGH' AND t.status = 'OPEN';",
            False,
        ),
        (
            "For each customer tier, compute the count of COMPLETED orders (including tiers with 0 if any, based on customers).",
            "SELECT c.tier, COUNT(o.id) FROM customers c LEFT JOIN orders o ON c.id = o.customer_id AND o.status = 'COMPLETED' GROUP BY c.tier;",
            False,
        ),
        (
            "List product SKUs that appear in CANCELLED orders.",
            "SELECT DISTINCT p.sku FROM products p JOIN order_items oi ON p.id = oi.product_id JOIN orders o ON o.id = oi.order_id WHERE o.status = 'CANCELLED';",
            False,
        ),
        (
            "Return the single highest-value COMPLETED order id and its gross line-item sum.",
            "SELECT o.id, SUM(oi.quantity * oi.unit_price) AS gross FROM orders o JOIN order_items oi ON o.id = oi.order_id WHERE o.status = 'COMPLETED' GROUP BY o.id ORDER BY gross DESC LIMIT 1;",
            True,
        ),
    ]
    return [
        {
            "input_vars": {"question": q, "schema": SQL_SCHEMA_TEXT},
            "expected": sql,
            "grader_type": "sql_result",
            "grader_config": {"order_sensitive": order_sensitive, "timeout_s": 0.5},
            "tags": ["sql", "ordered" if order_sensitive else "unordered"],
        }
        for q, sql, order_sensitive in pairs
    ]


def _reasoning_cases() -> List[Dict[str, Any]]:
    # Verified arithmetic/logic computations in Python
    warehouse_val = int(((400 * 0.70) + 120) * 0.75 - 15)  # 280 + 120 = 400 -> 300 - 15 = 285
    faulty_node = solve_node_fault_puzzle()  # "A"
    sla_score = 50 + 2 * 10  # 70

    cases: List[Dict[str, Any]] = [
        {
            "input_vars": {
                "problem": (
                    "A warehouse starts with 400 pallets of solar panels. On Monday, they ship out 30% of the initial "
                    "stock to Site A. On Tuesday, they receive a delivery of 120 new pallets. On Wednesday, they ship out "
                    "25% of the remaining pallets to Site B, plus an additional 15 damaged pallets are discarded. "
                    "How many pallets remain in the warehouse on Thursday morning?"
                )
            },
            "expected": warehouse_val,
            "grader_type": "numeric_tolerance",
            "grader_config": {"abs_tol": 1e-6},
            "tags": ["arithmetic", "warehouse-fixed"],
        },
        {
            "input_vars": {
                "problem": (
                    "In a 5-node cluster (A, B, C, D, E), quorum requires at least 3 healthy nodes to agree. "
                    "Healthy nodes always tell the truth, while a faulty node may lie. "
                    "Node A says Node B is faulty. Node B says Node C is healthy. Node C says Node A is lying. "
                    "If at most one node is faulty, which single node letter (A, B, C, D, or E) is faulty? "
                    "Reply with the single letter or 'Node X'."
                )
            },
            "expected": faulty_node,
            "grader_type": "regex",
            "grader_config": {"pattern": r"\b(?:Node\s+)?A\b(?!\s*(?:or|and|/)\s*[BCDE])"},
            "tags": ["logic", "node-puzzle-fixed"],
        },
        {
            "input_vars": {
                "problem": (
                    "An automated incident router evaluates cloud outages. Two primary conditions trigger a Sev-1 page: "
                    "(1) error rate >= 5.0% for > 10 minutes, OR (2) active regions affected >= 2 AND checkout latency p95 > 1200 ms. "
                    "Service Alpha currently has a 4.2% error rate for 15 minutes across 2 active regions with checkout latency p95 of 1350 ms. "
                    "Calculate the incident severity score: add 50 points for each primary condition that is TRUE, plus 10 points per active region affected."
                )
            },
            "expected": sla_score,
            "grader_type": "numeric_tolerance",
            "grader_config": {"abs_tol": 1e-6},
            "tags": ["rules", "ops-triage-replacement"],
        },
        {
            "input_vars": {
                "problem": "A batch job runs on 12 parallel instances for 3.5 hours at $0.08 per instance-hour, with a 15% volume discount. What is the total cost in USD?"
            },
            "expected": round(12 * 3.5 * 0.08 * 0.85, 4),  # 2.856
            "grader_type": "numeric_tolerance",
            "grader_config": {"abs_tol": 1e-3},
            "tags": ["arithmetic"],
        },
        {
            "input_vars": {
                "problem": "An API handles 240 requests per minute during hour 1, then traffic doubles for hour 2, then drops by 25% of hour 2's rate for hour 3. How many total requests are served over the 3 hours?"
            },
            "expected": (240 * 60) + (480 * 60) + (360 * 60),  # 64800
            "grader_type": "numeric_tolerance",
            "grader_config": {"abs_tol": 1e-6},
            "tags": ["rate"],
        },
        {
            "input_vars": {
                "problem": "A store prices a router at $160, marks it up by 25%, and then offers a 20% holiday coupon on the marked-up price. What is the final price in dollars?"
            },
            "expected": 160 * 1.25 * 0.80,  # 160.0
            "grader_type": "numeric_tolerance",
            "grader_config": {"abs_tol": 1e-6},
            "tags": ["percentages"],
        },
        {
            "input_vars": {
                "problem": "Three workers build 18 widgets in 6 hours at a constant rate. How many hours does it take 4 workers at the same individual rate to build 36 widgets?"
            },
            "expected": 36 / (4 * (18 / (3 * 6))),  # 9.0
            "grader_type": "numeric_tolerance",
            "grader_config": {"abs_tol": 1e-6},
            "tags": ["rates"],
        },
        {
            "input_vars": {
                "problem": "A train leaves Station X at 08:15 traveling at 80 km/h. A faster train leaves Station X at 09:00 on a parallel track at 110 km/h. How many minutes after 09:00 does the faster train catch up?"
            },
            "expected": round((80 * 0.75) / (110 - 80) * 60, 4),  # 120.0
            "grader_type": "numeric_tolerance",
            "grader_config": {"abs_tol": 1e-4},
            "tags": ["kinematics"],
        },
        {
            "input_vars": {
                "problem": "A dataset has 1,200 rows. 15% fail schema validation and are dropped. Of the remaining rows, 1/3 are held out for testing and the rest form the training split. How many rows are in the training split?"
            },
            "expected": int(1200 * 0.85 * 2 / 3),  # 680
            "grader_type": "numeric_tolerance",
            "grader_config": {"abs_tol": 1e-6},
            "tags": ["fractions"],
        },
        {
            "input_vars": {
                "problem": "Two pipes fill a tank: Pipe A fills it alone in 4 hours; Pipe B fills it alone in 6 hours. A drain empties it in 12 hours. Starting empty with both pipes and the drain open, how many hours to fill the tank?"
            },
            "expected": 1 / (1 / 4 + 1 / 6 - 1 / 12),  # 3.0
            "grader_type": "numeric_tolerance",
            "grader_config": {"abs_tol": 1e-4},
            "tags": ["rates"],
        },
        {
            "input_vars": {
                "problem": "A prompt template uses 350 input tokens per call and averages 120 output tokens. On a model costing $1.00 per 1M input tokens and $4.00 per 1M output tokens, how many dollars does running 10,000 calls cost?"
            },
            "expected": round(10000 * ((350 / 1_000_000) * 1.0 + (120 / 1_000_000) * 4.0), 4),  # 8.3
            "grader_type": "numeric_tolerance",
            "grader_config": {"abs_tol": 1e-4},
            "tags": ["cost-math"],
        },
        {
            "input_vars": {
                "problem": "Two independent primary servers each have 90% uptime over a day. What is the probability (as a percentage from 0 to 100) that BOTH servers remain up simultaneously?"
            },
            "expected": 0.9 * 0.9 * 100,  # 81.0
            "grader_type": "numeric_tolerance",
            "grader_config": {"abs_tol": 1e-6},
            "tags": ["probability"],
        },
        {
            "input_vars": {
                "problem": "A conference room holds 48 chairs arranged in rows. Currently there are 6 rows of 8 chairs. If we rearrange the same 48 chairs into rows of 6 chairs and add 2 extra rows of 6 chairs, how many chairs are there in total?"
            },
            "expected": 48 + 12,  # 60
            "grader_type": "numeric_tolerance",
            "grader_config": {"abs_tol": 1e-6},
            "tags": ["arithmetic"],
        },
        {
            "input_vars": {
                "problem": "A battery starts at 80% of its 50 kWh capacity. It charges at 7 kW for 2 hours (capped at 100%), then discharges 14 kWh. How many kWh remain?"
            },
            "expected": min(50, 0.8 * 50 + 7 * 2) - 14,  # min(50, 54) - 14 = 36
            "grader_type": "numeric_tolerance",
            "grader_config": {"abs_tol": 1e-6},
            "tags": ["constraints"],
        },
        {
            "input_vars": {
                "problem": "An invoice subtotal is $500. First apply a $50 promotional credit, then apply 8% sales tax to the discounted amount. What is the final total in dollars?"
            },
            "expected": (500 - 50) * 1.08,  # 486.0
            "grader_type": "numeric_tolerance",
            "grader_config": {"abs_tol": 1e-4},
            "tags": ["order-of-operations"],
        },
        {
            "input_vars": {
                "problem": "In a 40-person engineering org, 24 engineers know Python, 18 know Rust, and 8 know both. How many engineers know neither Python nor Rust?"
            },
            "expected": 40 - (24 + 18 - 8),  # 6
            "grader_type": "numeric_tolerance",
            "grader_config": {"abs_tol": 1e-6},
            "tags": ["set-theory"],
        },
        {
            "input_vars": {
                "problem": "A cache has an 80% hit rate. Cache hits take 2 ms and cache misses take 52 ms. What is the expected average latency in milliseconds?"
            },
            "expected": 0.8 * 2 + 0.2 * 52,  # 12.0
            "grader_type": "numeric_tolerance",
            "grader_config": {"abs_tol": 1e-6},
            "tags": ["expected-value"],
        },
        {
            "input_vars": {
                "problem": "A delivery drone flies 12 km out against a 10 km/h headwind and 12 km back with a 10 km/h tailwind. Its still-air speed is 50 km/h. How many minutes does the round trip take?"
            },
            "expected": ((12 / 40) + (12 / 60)) * 60,  # (0.3 + 0.2) * 60 = 30.0
            "grader_type": "numeric_tolerance",
            "grader_config": {"abs_tol": 1e-4},
            "tags": ["harmonic-mean"],
        },
        {
            "input_vars": {
                "problem": "Seven microservices each emit 15 log lines per second. Log compaction removes 40% of lines, and each kept line averages 200 bytes. How many kilobytes (1 KB = 1000 bytes) are stored per second?"
            },
            "expected": (7 * 15 * 0.6 * 200) / 1000,  # 12.6
            "grader_type": "numeric_tolerance",
            "grader_config": {"abs_tol": 1e-4},
            "tags": ["units"],
        },
        {
            "input_vars": {
                "problem": "A CI pipeline has 3 sequential stages taking 4, 6, and 5 minutes. Stage 2 is split into 2 parallel shards halving its duration, and Stage 3 gets a 20% speedup. What is the new total pipeline duration in minutes?"
            },
            "expected": 4 + (6 / 2) + (5 * 0.8),  # 11.0
            "grader_type": "numeric_tolerance",
            "grader_config": {"abs_tol": 1e-6},
            "tags": ["scheduling"],
        },
        {
            "input_vars": {
                "problem": "Alice, Bob, and Carol share a task queue. Alice processes 3 tasks every 2 minutes, Bob processes 1 task every 1 minute, and Carol processes 1 task every 2 minutes. Working together, how many minutes to finish 30 tasks?"
            },
            "expected": 30 / (1.5 + 1.0 + 0.5),  # 10.0
            "grader_type": "numeric_tolerance",
            "grader_config": {"abs_tol": 1e-6},
            "tags": ["rates"],
        },
        {
            "input_vars": {
                "problem": "A company has $90,000 in annual cloud spend. Reserved instances save 30% on 60% of the spend, while the remaining 40% stays on-demand at full price. What is the new annual cloud spend in dollars?"
            },
            "expected": 90000 * (0.6 * 0.7 + 0.4),  # 90000 * 0.82 = 73800
            "grader_type": "numeric_tolerance",
            "grader_config": {"abs_tol": 1e-4},
            "tags": ["percentages"],
        },
    ]
    return cases


SEED_DATASETS_SPEC: List[Dict[str, Any]] = [
    {
        "name": "sentiment_sarcasm",
        "description": "22 customer feedback cases testing literal sentiment, subtle sarcasm, and mixed reviews.",
        "category": "classification",
        "builder": _sentiment_cases,
    },
    {
        "name": "entity_extraction",
        "description": "22 synthetic business operations records graded via JSON Schema + field accuracy.",
        "category": "extraction",
        "builder": _entity_cases,
    },
    {
        "name": "nl_to_sql",
        "description": "22 natural language queries graded by executing generated SQL in a read-only SQLite sandbox.",
        "category": "sql",
        "builder": _nl_to_sql_cases,
    },
    {
        "name": "multi_step_reasoning",
        "description": "22 verified multi-step arithmetic, rate, logic, and operations triage problems.",
        "category": "reasoning",
        "builder": _reasoning_cases,
    },
]


def ensure_seed_datasets(db_path: Path) -> List[Dict[str, Any]]:
    repo = DatasetRepository(db_path)
    seeded = []
    for spec in SEED_DATASETS_SPEC:
        ds = repo.replace_seed_dataset(
            name=spec["name"],
            description=spec["description"],
            category=spec["category"],
            cases=spec["builder"](),
        )
        seeded.append(ds)
    return seeded
