"""Regenerate Cascade's demo-mode fixtures for the `order_details` lineage graph.

Run from the repo root:

    python scripts/gen_fixtures.py

The fixtures mirror the LIVE `order_entry_db` lineage that Cascade sees when it is
pointed at a real DataHub instance, so the four example goals shown in the web UI
behave identically in demo mode and live mode:

    1. Drop order_total from order_details
    2. Change order_total to INTEGER in order_details
    3. Make customer_id nullable in order_details
    4. Rename cust_email to customer_email in order_details

Filenames are never hand-written: every fixture path is derived from its URN (or
search key) via the real `FixtureLoader._normalize_key`, which is the same function
the loader uses at read time. That guarantees generator and loader can never drift.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from cascade.integrations.fixture_loader import FixtureLoader  # noqa: E402

FIXTURE_DIR = FixtureLoader.FIXTURE_DIR

# ---------------------------------------------------------------------------
# Entity graph
# ---------------------------------------------------------------------------

SRC = "urn:li:dataset:(urn:li:dataPlatform:snowflake,b2fd91.order_entry_db.analytics.order_details,PROD)"

C1 = "urn:li:dataset:(urn:li:dataPlatform:looker,b2fd91.order-entry.explore.order_details,PROD)"
C2 = "urn:li:dataset:(urn:li:dataPlatform:dbt,b2fd91.ORDER_ENTRY_DB.analytics.order_history,PROD)"
C3 = "urn:li:dataset:(urn:li:dataPlatform:powerbi,b2fd91.datahub_order_entries.ORDER_DETAILS,PROD)"
C4 = "urn:li:dataset:(urn:li:dataPlatform:snowflake,b2fd91.order_entry_db.analytics.order_details_replica,PROD)"
C5 = "urn:li:dataset:(urn:li:dataPlatform:powerbi,b2fd91.datahub_order_entries.Essential_KPI_Measures,PROD)"
C6 = "urn:li:dashboard:(looker,b2fd91.dashboards.53)"

CONSUMERS = [C1, C2, C3, C4, C5, C6]

# urn -> (name, type, platform, depth, owners)
CONSUMER_META: dict[str, tuple[str, str, str, int, list[str]]] = {
    C1: ("Order Details", "dataset", "looker", 1, ["urn:li:corpuser:analytics_team"]),
    C2: ("order_history", "dataset", "dbt", 1, ["urn:li:corpuser:analytics_team"]),
    C3: ("ORDER_DETAILS", "dataset", "powerbi", 1, ["urn:li:corpuser:sales_ops"]),
    C4: ("order_details_replica", "dataset", "snowflake", 1, ["urn:li:corpuser:data_eng"]),
    C5: ("Essential KPI Measures", "dataset", "powerbi", 2, ["urn:li:corpuser:finance_team"]),
    C6: ("Order Entry Dashboard", "dashboard", "looker", 2, ["urn:li:corpuser:finance_team"]),
}

SRC_META = ("order_details", "dataset", "snowflake", ["urn:li:corpuser:data_eng"])


# ---------------------------------------------------------------------------
# search/
# ---------------------------------------------------------------------------

SEARCH_KEYS = ["order_details", "order details", "ORDER_DETAILS"]

SEARCH_RESULT = {
    "urn": SRC,
    "name": "order_details",
    "type": "dataset",
    "platform": "snowflake",
    "description": (
        "Denormalized order fact table joining orders, customers, products and shipping."
    ),
}


# ---------------------------------------------------------------------------
# lineage/
# ---------------------------------------------------------------------------

def _lineage_entry(urn: str) -> dict:
    name, etype, platform, depth, owners = CONSUMER_META[urn]
    return {
        "urn": urn,
        "name": name,
        "type": etype,
        "platform": platform,
        "depth": depth,
        "owners": owners,
    }


SRC_LINEAGE = [_lineage_entry(u) for u in CONSUMERS]


# ---------------------------------------------------------------------------
# schema_fields/
# ---------------------------------------------------------------------------

def _field(
    name: str,
    type_: str,
    nullable: bool = False,
    description: str | None = None,
    glossary_terms: list[str] | None = None,
) -> dict:
    return {
        "name": name,
        "type": type_,
        "nullable": nullable,
        "description": description,
        "glossary_terms": glossary_terms or [],
    }


SRC_FIELDS = [
    _field("order_id", "NUMBER", False, "Unique order identifier"),
    _field("order_date", "DATE", False, "Date the order was placed"),
    _field(
        "order_total",
        "NUMBER(12,2)",
        False,
        "Order grand total in USD",
        ["urn:li:glossaryTerm:Revenue"],
    ),
    _field("customer_id", "NUMBER", False, "FK to customers"),
    _field(
        "cust_email",
        "VARCHAR(255)",
        True,
        "Customer email address",
        ["urn:li:glossaryTerm:PII"],
    ),
    _field("cust_first_name", "VARCHAR(100)", True, "Customer first name"),
    _field("cust_last_name", "VARCHAR(100)", True, "Customer last name"),
    _field("unit_price", "NUMBER(10,2)", False, "Price per unit at time of order"),
    _field("quantity", "NUMBER", False, "Units ordered on the line"),
    _field("line_total", "NUMBER(12,2)", False, "unit_price * quantity"),
    _field("order_status", "VARCHAR(50)", False, "Order fulfilment status"),
]

C1_FIELDS = [
    _field("order_id", "NUMBER", False),
    _field("order_date", "DATE", False),
    _field("order_total", "NUMBER(12,2)", False, "Order grand total in USD"),
    _field("customer_id", "NUMBER", False),
    _field("cust_email", "VARCHAR(255)", True, "Customer email address"),
    _field("order_status", "VARCHAR(50)", False),
]

C2_FIELDS = [
    _field("order_id", "NUMBER", False),
    _field("order_date", "DATE", False),
    _field("order_total", "NUMBER(12,2)", False, "Order grand total in USD"),
    _field("customer_id", "NUMBER", False),
    _field("order_status", "VARCHAR(50)", False),
]

C3_FIELDS = [
    _field("ORDER_ID", "NUMBER", False),
    _field("ORDER_DATE", "DATE", False),
    _field("ORDER_TOTAL", "NUMBER(12,2)", False, "Order grand total in USD"),
    _field("CUSTOMER_ID", "NUMBER", False),
    _field("CUST_EMAIL", "VARCHAR(255)", True, "Customer email address"),
]

C4_FIELDS = [
    _field("order_id", "NUMBER", False),
    _field("order_date", "DATE", False),
    _field("order_total", "NUMBER(12,2)", False, "Order grand total in USD"),
    _field("customer_id", "NUMBER", False),
    _field("cust_email", "VARCHAR(255)", True, "Customer email address"),
    _field("unit_price", "NUMBER(10,2)", False),
    _field("quantity", "NUMBER", False),
]

# Deliberately references none of order_total / customer_id / cust_email,
# so this consumer classifies SAFE for all four example goals.
C5_FIELDS = [
    _field("Value", "NUMBER(18,4)", True, "Measure value"),
    _field("Total Revenue", "NUMBER(18,4)", True, "Pre-aggregated revenue measure"),
    _field("Total Orders", "NUMBER", True, "Pre-aggregated order count measure"),
    _field("Average Order Value", "NUMBER(18,4)", True, "Pre-aggregated AOV measure"),
]

SCHEMA_FIELDS = {
    SRC: SRC_FIELDS,
    C1: C1_FIELDS,
    C2: C2_FIELDS,
    C3: C3_FIELDS,
    C4: C4_FIELDS,
    C5: C5_FIELDS,
    C6: [],
}


# ---------------------------------------------------------------------------
# queries/
# ---------------------------------------------------------------------------

def _query(text: str, qtype: str, last_run: str) -> dict:
    return {"query_text": text, "query_type": qtype, "last_run": last_run}


QUERIES = {
    SRC: [],
    C1: [
        _query(
            "SELECT o.order_id, o.order_date, o.order_total, o.cust_email, "
            "o.order_status FROM analytics.order_details o "
            "JOIN analytics.customers c ON o.customer_id = c.customer_id "
            "WHERE o.order_status = 'COMPLETE'",
            "select",
            "2026-07-26T09:15:00Z",
        )
    ],
    C2: [
        _query(
            "SELECT order_date, SUM(order_total) AS daily_revenue, "
            "COUNT(*) AS order_count FROM analytics.order_details "
            "GROUP BY order_date",
            "select",
            "2026-07-26T06:00:00Z",
        )
    ],
    C3: [
        _query(
            "SELECT ORDER_ID, ORDER_DATE, ORDER_TOTAL, CUST_EMAIL FROM ORDER_DETAILS "
            "WHERE ORDER_DATE >= DATEADD(day, -30, CURRENT_DATE())",
            "select",
            "2026-07-25T18:30:00Z",
        )
    ],
    C4: [
        _query(
            "INSERT INTO analytics.order_details_replica SELECT order_id, order_date, "
            "order_total, customer_id, cust_email, unit_price, quantity "
            "FROM analytics.order_details o "
            "JOIN analytics.customers c ON o.customer_id = c.customer_id",
            "insert",
            "2026-07-26T05:00:00Z",
        )
    ],
    C5: [
        _query(
            "SELECT [Value], [Total Revenue], [Total Orders] FROM Essential_KPI_Measures",
            "select",
            "2026-07-24T12:00:00Z",
        )
    ],
    C6: [],
}


# ---------------------------------------------------------------------------
# entity_details/
# ---------------------------------------------------------------------------

# urn -> (assertions, has_freshness_sla, active_viewers)
BEHAVIOUR: dict[str, tuple[list[str], bool, bool]] = {
    SRC: ([], True, False),
    C1: ([], False, True),
    C2: (["urn:li:assertion:order_history_freshness"], True, False),
    C3: ([], False, False),
    C4: ([], True, False),
    C5: ([], False, True),
    C6: ([], False, True),
}


def _entity_details(urn: str) -> dict:
    if urn == SRC:
        name, etype, platform, owners = SRC_META
        glossary_terms = ["urn:li:glossaryTerm:Revenue"]
    else:
        name, etype, platform, _depth, owners = CONSUMER_META[urn]
        glossary_terms = []

    assertions, has_sla, active_viewers = BEHAVIOUR[urn]
    return {
        "urn": urn,
        "name": name,
        "type": etype,
        "platform": platform,
        "owners": owners,
        "tags": [],
        "glossary_terms": glossary_terms,
        "assertions": assertions,
        "has_freshness_sla": has_sla,
        "active_viewers": active_viewers,
    }


# ---------------------------------------------------------------------------
# Writer
# ---------------------------------------------------------------------------

def write_fixture(category: str, key: str, payload: object) -> Path:
    """Write one fixture file, naming it exactly the way FixtureLoader reads it."""
    filename = FixtureLoader._normalize_key(key) + ".json"
    path = FIXTURE_DIR / category / filename
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)
        f.write("\n")
    return path


def main() -> None:
    written: list[Path] = []

    # search/ — every plausible key the intent extractor may produce.
    for key in SEARCH_KEYS:
        written.append(write_fixture("search", key, [SEARCH_RESULT]))

    # lineage/ — the source fan-out, plus empty lists so recursive traversal
    # terminates instead of raising FixtureNotFoundError.
    written.append(write_fixture("lineage", SRC, SRC_LINEAGE))
    for urn in CONSUMERS:
        written.append(write_fixture("lineage", urn, []))

    # schema_fields/
    for urn, fields in SCHEMA_FIELDS.items():
        written.append(write_fixture("schema_fields", urn, fields))

    # queries/
    for urn, queries in QUERIES.items():
        written.append(write_fixture("queries", urn, queries))

    # entity_details/
    for urn in [SRC, *CONSUMERS]:
        written.append(write_fixture("entity_details", urn, _entity_details(urn)))

    print(f"Wrote {len(written)} fixture files under {FIXTURE_DIR}")
    for path in written:
        print(f"  {path.parent.name}/{path.name}")


if __name__ == "__main__":
    main()
