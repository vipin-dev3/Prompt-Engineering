"""Read-only throwaway SQLite sandbox for grading NL-to-SQL outputs safely."""

import re
import sqlite3
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

DEFAULT_ECOMMERCE_SEED_SQL = """
CREATE TABLE customers (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    email TEXT NOT NULL,
    country TEXT NOT NULL,
    tier TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE products (
    id INTEGER PRIMARY KEY,
    sku TEXT NOT NULL,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    unit_price REAL NOT NULL,
    in_stock INTEGER NOT NULL
);

CREATE TABLE orders (
    id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL,
    status TEXT NOT NULL,
    order_date TEXT NOT NULL,
    discount_pct REAL NOT NULL DEFAULT 0.0,
    FOREIGN KEY (customer_id) REFERENCES customers(id)
);

CREATE TABLE order_items (
    id INTEGER PRIMARY KEY,
    order_id INTEGER NOT NULL,
    product_id INTEGER NOT NULL,
    quantity INTEGER NOT NULL,
    unit_price REAL NOT NULL,
    FOREIGN KEY (order_id) REFERENCES orders(id),
    FOREIGN KEY (product_id) REFERENCES products(id)
);

CREATE TABLE support_tickets (
    id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL,
    priority TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    resolved_at TEXT,
    FOREIGN KEY (customer_id) REFERENCES customers(id)
);

INSERT INTO customers (id, name, email, country, tier, created_at) VALUES
(1, 'Alice Meyer', 'alice@example.de', 'Germany', 'ENTERPRISE', '2024-02-15'),
(2, 'Lukas Weber', 'lukas@example.de', 'Germany', 'PRO', '2024-06-10'),
(3, 'Sofia Rossi', 'sofia@example.it', 'Italy', 'PRO', '2025-01-08'),
(4, 'Liam Chen', 'liam@example.ca', 'Canada', 'FREE', '2025-03-19'),
(5, 'Maya Patel', 'maya@example.us', 'USA', 'ENTERPRISE', '2023-11-22'),
(6, 'Noah Schmidt', 'noah@example.de', 'Germany', 'FREE', '2025-04-02'),
(7, 'Emma Dubois', 'emma@example.fr', 'France', 'PRO', '2024-09-14'),
(8, 'Kenji Sato', 'kenji@example.jp', 'Japan', 'ENTERPRISE', '2024-12-01');

INSERT INTO products (id, sku, name, category, unit_price, in_stock) VALUES
(1, 'SKU-101', 'Cloud Gateway Pro', 'Networking', 450.00, 18),
(2, 'SKU-102', 'Edge Switch 24P', 'Networking', 320.00, 0),
(3, 'SKU-201', 'NVMe Array 4TB', 'Storage', 680.00, 12),
(4, 'SKU-202', 'Cold Archive Drive', 'Storage', 190.00, 40),
(5, 'SKU-301', 'Telemetry Sensor Kit', 'IoT', 120.00, 25),
(6, 'SKU-302', 'Rack PDU Smart', 'Power', 240.00, 5);

INSERT INTO orders (id, customer_id, status, order_date, discount_pct) VALUES
(101, 1, 'COMPLETED', '2025-01-12', 0.10),
(102, 1, 'COMPLETED', '2025-02-20', 0.00),
(103, 2, 'COMPLETED', '2025-02-25', 0.05),
(104, 2, 'CANCELLED', '2025-03-01', 0.00),
(105, 3, 'PENDING',   '2025-03-10', 0.00),
(106, 5, 'COMPLETED', '2025-01-18', 0.15),
(107, 5, 'COMPLETED', '2025-03-05', 0.00),
(108, 6, 'PENDING',   '2025-04-05', 0.00),
(109, 7, 'COMPLETED', '2025-02-14', 0.00),
(110, 8, 'COMPLETED', '2025-03-22', 0.10),
(111, 3, 'COMPLETED', '2025-03-29', 0.00);

INSERT INTO order_items (id, order_id, product_id, quantity, unit_price) VALUES
(1,  101, 1, 2, 450.00),
(2,  101, 3, 1, 680.00),
(3,  102, 6, 3, 240.00),
(4,  103, 3, 2, 680.00),
(5,  104, 2, 1, 320.00),
(6,  105, 4, 2, 190.00),
(7,  106, 1, 4, 450.00),
(8,  106, 5, 5, 120.00),
(9,  107, 3, 1, 680.00),
(10, 108, 5, 2, 120.00),
(11, 109, 2, 2, 320.00),
(12, 109, 4, 1, 190.00),
(13, 110, 1, 3, 450.00),
(14, 110, 6, 2, 240.00),
(15, 111, 5, 4, 120.00);

INSERT INTO support_tickets (id, customer_id, priority, status, created_at, resolved_at) VALUES
(1, 1, 'HIGH',   'CLOSED', '2025-01-15', '2025-01-16'),
(2, 2, 'MEDIUM', 'OPEN',   '2025-03-02', NULL),
(3, 4, 'LOW',    'OPEN',   '2025-03-21', NULL),
(4, 5, 'HIGH',   'CLOSED', '2025-02-01', '2025-02-02'),
(5, 6, 'HIGH',   'OPEN',   '2025-04-06', NULL),
(6, 7, 'LOW',    'CLOSED', '2025-02-18', '2025-02-20');
"""

_FORBIDDEN_SQL_RE = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|ATTACH|DETACH|PRAGMA|VACUUM|REPLACE|REINDEX)\b",
    re.IGNORECASE,
)


def strip_sql_fences(raw: str) -> str:
    text = raw.strip()
    fence = re.search(r"```(?:sql|sqlite)?\s*(.*?)```", text, re.DOTALL | re.IGNORECASE)
    if fence:
        text = fence.group(1).strip()
    return text


def validate_read_only_sql(sql: str) -> str:
    cleaned = strip_sql_fences(sql).strip()
    if not cleaned:
        raise ValueError("Empty SQL query.")
    # Strip trailing semicolon only; reject multiple statements
    no_trailing = cleaned.rstrip(";").strip()
    if ";" in no_trailing:
        raise ValueError("Multiple SQL statements are not allowed.")
    upper = no_trailing.lstrip("(").strip().upper()
    if not (upper.startswith("SELECT") or upper.startswith("WITH")):
        raise ValueError("Only read-only SELECT / WITH queries are permitted.")
    if _FORBIDDEN_SQL_RE.search(no_trailing):
        raise ValueError("Disallowed SQL keyword detected in read-only sandbox.")
    return no_trailing


def _normalize_cell(val: Any) -> Any:
    if isinstance(val, float):
        return round(val, 4)
    if isinstance(val, str):
        return val.strip()
    return val


def execute_sandboxed_sql(
    sql: str,
    *,
    seed_sql: str = DEFAULT_ECOMMERCE_SEED_SQL,
    timeout_s: float = 0.5,
    max_rows: int = 500,
) -> Tuple[List[str], List[Tuple[Any, ...]]]:
    """Execute a SELECT query on a fresh read-only throwaway SQLite DB with timeout."""
    safe_sql = validate_read_only_sql(sql)

    with tempfile.TemporaryDirectory() as tmpdir:
        db_file = Path(tmpdir) / "sandbox.db"
        # Populate throwaway database
        writer = sqlite3.connect(db_file)
        try:
            writer.executescript(seed_sql)
            writer.commit()
        finally:
            writer.close()

        # Re-open strictly read-only with progress handler timeout
        ro_uri = f"file:{db_file.as_posix()}?mode=ro"
        reader = sqlite3.connect(ro_uri, uri=True, timeout=timeout_s)
        deadline = time.monotonic() + timeout_s

        def _progress_check() -> int:
            return 1 if time.monotonic() > deadline else 0

        try:
            reader.execute("PRAGMA query_only = ON;")
            reader.set_progress_handler(_progress_check, 5000)
            cur = reader.execute(safe_sql)
            columns = [desc[0] for desc in (cur.description or [])]
            raw_rows = cur.fetchmany(max_rows + 1)
            if len(raw_rows) > max_rows:
                raw_rows = raw_rows[:max_rows]
            norm_rows = [tuple(_normalize_cell(cell) for cell in row) for row in raw_rows]
            return columns, norm_rows
        except sqlite3.OperationalError as exc:
            if "interrupted" in str(exc).lower():
                raise TimeoutError(f"SQL query exceeded {timeout_s}s timeout.") from exc
            raise ValueError(f"SQL execution error: {exc}") from exc
        finally:
            reader.set_progress_handler(None, 0)
            reader.close()
