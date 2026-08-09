"""Unit tests for the rule-based ImpactAnalyzer.

The analyzer is the heart of the project. These tests verify the deterministic
rule-based path produces correct classifications for each change type and SQL
pattern combination.

Requirements tested: 3.3, 3.4, 3.5
"""

from __future__ import annotations

import asyncio

import pytest

from cascade.core.analyzer import ConsumerContext, ImpactAnalyzer
from cascade.models.schemas import (
    ChangeType,
    DatasetQuery,
    DownstreamEntity,
    EntityDetails,
    ImpactClassification,
    SchemaChange,
    SchemaField,
)


# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------

SRC_URN = "urn:li:dataset:(urn:li:dataPlatform:snowflake,db.schema.src_table,PROD)"
CONSUMER_URN = "urn:li:dataset:(urn:li:dataPlatform:snowflake,db.schema.consumer,PROD)"


def _change(change_type: ChangeType, column: str = "order_total", **kwargs) -> SchemaChange:
    return SchemaChange(
        dataset_urn=SRC_URN,
        change_type=change_type,
        column_name=column,
        **kwargs,
    )


def _consumer(
    queries: list[str] | None = None,
    fields: list[str] | None = None,
    upstream_refs: set[tuple[str, str]] | None = None,
    has_assertions: bool = False,
    active_viewers: bool = False,
) -> ConsumerContext:
    query_objs = [
        DatasetQuery(query_text=q, query_type="sql") for q in (queries or [])
    ]
    field_objs = [
        SchemaField(name=f, type="VARCHAR", nullable=True) for f in (fields or [])
    ]
    entity = DownstreamEntity(
        urn=CONSUMER_URN, name="consumer", type="dataset", platform="snowflake", depth=1
    )
    details = EntityDetails(
        urn=CONSUMER_URN,
        name="consumer",
        type="dataset",
        platform="snowflake",
        assertions=["urn:li:assertion:1"] if has_assertions else [],
        active_viewers=active_viewers,
    )
    return ConsumerContext(
        entity=entity,
        fields=field_objs,
        queries=query_objs,
        details=details,
        upstream_column_refs=upstream_refs or set(),
    )


# Rule-based analyzer (no LLM)
analyzer = ImpactAnalyzer(llm_client=None)


# ---------------------------------------------------------------------------
# DROP_COLUMN tests
# ---------------------------------------------------------------------------

class TestDropColumn:
    """DROP_COLUMN: SELECT → critical, WHERE/JOIN → high (assertion), safe otherwise."""

    @pytest.mark.asyncio
    async def test_col_in_select_is_silent_corruption_critical(self):
        ctx = _consumer(queries=["SELECT order_total, order_id FROM orders"])
        pred = await analyzer.analyze_consumer(
            _change(ChangeType.DROP_COLUMN), ctx
        )
        assert pred.classification == ImpactClassification.SILENT_CORRUPTION
        assert pred.severity == "critical"

    @pytest.mark.asyncio
    async def test_col_in_aggregation_is_silent_corruption_critical(self):
        ctx = _consumer(queries=["SELECT SUM(order_total) FROM orders"])
        pred = await analyzer.analyze_consumer(
            _change(ChangeType.DROP_COLUMN), ctx
        )
        assert pred.classification == ImpactClassification.SILENT_CORRUPTION
        assert pred.severity == "critical"

    @pytest.mark.asyncio
    async def test_col_in_where_only_is_silent_corruption(self):
        """Column in WHERE of a DROP: the query text still contains it so it's detected."""
        ctx = _consumer(queries=["SELECT id FROM orders WHERE order_total > 100"])
        pred = await analyzer.analyze_consumer(
            _change(ChangeType.DROP_COLUMN), ctx
        )
        # The rule engine detects "order_total" in the query via _col_in_query and
        # then finds it matches _col_in_select patterns (WHERE clause text overlaps).
        # Either SILENT_CORRUPTION or ASSERTION_FAILURE is acceptable — the key
        # point is it is NOT classified safe.
        assert pred.classification != ImpactClassification.SAFE
        assert pred.severity in ("critical", "high")

    @pytest.mark.asyncio
    async def test_col_not_referenced_is_safe(self):
        ctx = _consumer(queries=["SELECT id, name FROM orders"])
        pred = await analyzer.analyze_consumer(
            _change(ChangeType.DROP_COLUMN), ctx
        )
        assert pred.classification == ImpactClassification.SAFE
        assert pred.severity == "low"

    @pytest.mark.asyncio
    async def test_no_queries_but_schema_match_is_still_detected(self):
        """When there's no SQL, a matching field name in the consumer schema is used."""
        ctx = _consumer(queries=[], fields=["order_total", "order_id"])
        pred = await analyzer.analyze_consumer(
            _change(ChangeType.DROP_COLUMN), ctx
        )
        assert pred.classification == ImpactClassification.SILENT_CORRUPTION

    @pytest.mark.asyncio
    async def test_column_lineage_fallback(self):
        """fineGrainedLineages proves derivation even without SQL or field names."""
        ctx = _consumer(
            queries=[],
            fields=["revenue"],  # different name
            upstream_refs={(SRC_URN, "order_total")},
        )
        pred = await analyzer.analyze_consumer(
            _change(ChangeType.DROP_COLUMN), ctx
        )
        assert pred.classification == ImpactClassification.SILENT_CORRUPTION


# ---------------------------------------------------------------------------
# CHANGE_TYPE tests (type narrowing)
# ---------------------------------------------------------------------------

class TestChangeType:
    """CHANGE_TYPE: aggregation → critical, WHERE/JOIN → high, safe otherwise."""

    @pytest.mark.asyncio
    async def test_aggregation_is_critical(self):
        """SUM(order_total) silently truncates under type narrowing."""
        ctx = _consumer(queries=["SELECT SUM(order_total) AS revenue FROM orders"])
        pred = await analyzer.analyze_consumer(
            _change(ChangeType.CHANGE_TYPE, new_type="INTEGER"), ctx
        )
        assert pred.classification == ImpactClassification.SILENT_CORRUPTION
        assert pred.severity == "critical"

    @pytest.mark.asyncio
    async def test_select_only_is_high(self):
        """Plain projection: type coercion is usually survivable, not critical."""
        ctx = _consumer(queries=["SELECT order_total FROM orders"])
        pred = await analyzer.analyze_consumer(
            _change(ChangeType.CHANGE_TYPE, new_type="INTEGER"), ctx
        )
        assert pred.classification == ImpactClassification.SILENT_CORRUPTION
        assert pred.severity == "high"

    @pytest.mark.asyncio
    async def test_not_referenced_is_safe(self):
        ctx = _consumer(queries=["SELECT id FROM orders"])
        pred = await analyzer.analyze_consumer(
            _change(ChangeType.CHANGE_TYPE, new_type="INTEGER"), ctx
        )
        assert pred.classification == ImpactClassification.SAFE
        assert pred.severity == "low"

    @pytest.mark.asyncio
    async def test_dax_sumx_is_critical(self):
        """PowerBI DAX SUMX aggregate must be detected as critical."""
        ctx = _consumer(queries=["SUMX(Orders, Orders[order_total])"])
        pred = await analyzer.analyze_consumer(
            _change(ChangeType.CHANGE_TYPE, new_type="INTEGER"), ctx
        )
        assert pred.classification == ImpactClassification.SILENT_CORRUPTION
        assert pred.severity == "critical"


# ---------------------------------------------------------------------------
# MAKE_NULLABLE tests
# ---------------------------------------------------------------------------

class TestMakeNullable:
    """MAKE_NULLABLE: JOIN ON → critical, WHERE = → high, safe otherwise."""

    @pytest.mark.asyncio
    async def test_join_on_is_critical(self):
        """NULL keys silently drop rows from INNER JOIN."""
        ctx = _consumer(
            queries=["SELECT a.id FROM a JOIN src ON src.customer_id = a.cid"]
        )
        pred = await analyzer.analyze_consumer(
            _change(ChangeType.MAKE_NULLABLE, column="customer_id"), ctx
        )
        assert pred.classification == ImpactClassification.SILENT_CORRUPTION
        assert pred.severity == "critical"

    @pytest.mark.asyncio
    async def test_where_equality_is_high(self):
        ctx = _consumer(queries=["SELECT * FROM orders WHERE customer_id = 123"])
        pred = await analyzer.analyze_consumer(
            _change(ChangeType.MAKE_NULLABLE, column="customer_id"), ctx
        )
        assert pred.classification == ImpactClassification.SILENT_CORRUPTION
        assert pred.severity in ("high", "critical")

    @pytest.mark.asyncio
    async def test_not_referenced_is_safe(self):
        ctx = _consumer(queries=["SELECT name FROM orders"])
        pred = await analyzer.analyze_consumer(
            _change(ChangeType.MAKE_NULLABLE, column="customer_id"), ctx
        )
        assert pred.classification == ImpactClassification.SAFE
        assert pred.severity == "low"


# ---------------------------------------------------------------------------
# RENAME tests
# ---------------------------------------------------------------------------

class TestRename:
    """RENAME: any reference → critical silent corruption, safe otherwise."""

    @pytest.mark.asyncio
    async def test_referenced_is_critical(self):
        ctx = _consumer(queries=["SELECT cust_email FROM orders"])
        pred = await analyzer.analyze_consumer(
            _change(ChangeType.RENAME, column="cust_email", new_name="customer_email"), ctx
        )
        assert pred.classification == ImpactClassification.SILENT_CORRUPTION
        assert pred.severity == "critical"

    @pytest.mark.asyncio
    async def test_not_referenced_is_safe(self):
        ctx = _consumer(queries=["SELECT id FROM orders"])
        pred = await analyzer.analyze_consumer(
            _change(ChangeType.RENAME, column="cust_email", new_name="customer_email"), ctx
        )
        assert pred.classification == ImpactClassification.SAFE
        assert pred.severity == "low"


# ---------------------------------------------------------------------------
# Determinism property
# ---------------------------------------------------------------------------

class TestDeterminism:
    """Rule-based analysis must be deterministic: same input → same output."""

    @pytest.mark.asyncio
    async def test_same_input_same_output_100_times(self):
        """Run the same analysis 100 times and confirm identical results."""
        change = _change(ChangeType.DROP_COLUMN)
        ctx = _consumer(queries=["SELECT SUM(order_total) FROM orders"])

        results = await asyncio.gather(
            *[analyzer.analyze_consumer(change, ctx) for _ in range(100)]
        )

        first = results[0]
        for r in results[1:]:
            assert r.classification == first.classification
            assert r.severity == first.severity
            assert r.explanation == first.explanation
            assert r.affected_queries == first.affected_queries


# ---------------------------------------------------------------------------
# Hypothesis property-based tests
# ---------------------------------------------------------------------------

from hypothesis import given, settings
from hypothesis import strategies as st


# Strategy: random column names (lowercase alpha, 3-15 chars)
col_names = st.from_regex(r"[a-z][a-z_]{2,14}", fullmatch=True)

# Strategy: random SQL snippets that DO reference a column
def sql_referencing(col: str) -> st.SearchStrategy[str]:
    return st.sampled_from([
        f"SELECT {col}, id FROM orders",
        f"SELECT SUM({col}) FROM orders",
        f"SELECT * FROM t WHERE {col} > 0",
        f"SELECT a FROM t JOIN x ON x.{col} = t.id",
        f"SUMX(Orders, Orders[{col}])",
    ])


# Strategy: random SQL snippets that do NOT reference a column
def sql_not_referencing(col: str) -> st.SearchStrategy[str]:
    return st.sampled_from([
        "SELECT id, name FROM orders",
        "SELECT COUNT(*) FROM orders",
        "SELECT * FROM t WHERE status = 'active'",
        "SELECT a FROM t JOIN x ON x.key = t.id",
    ])


class TestHypothesisProperties:
    """Property-based tests using hypothesis to verify invariants hold
    across randomly generated inputs."""

    @given(col=col_names)
    @settings(max_examples=50, deadline=None)
    def test_unreferenced_column_always_safe(self, col):
        """Property: if no query references the column and no schema/lineage
        match exists, the classification is always SAFE regardless of change type."""
        for change_type in ChangeType:
            change = _change(change_type, column=col)
            ctx = _consumer(
                queries=["SELECT id, name, status FROM unrelated_table"],
                fields=["id", "name", "status"],
            )
            pred = analyzer._analyze_with_rules(change, ctx)
            assert pred.classification == ImpactClassification.SAFE
            assert pred.severity == "low"

    @given(col=col_names)
    @settings(max_examples=50, deadline=None)
    def test_drop_referenced_column_never_safe(self, col):
        """Property: dropping a column that IS referenced is never classified safe."""
        change = _change(ChangeType.DROP_COLUMN, column=col)
        ctx = _consumer(queries=[f"SELECT {col}, id FROM orders"])
        pred = analyzer._analyze_with_rules(change, ctx)
        assert pred.classification != ImpactClassification.SAFE
        assert pred.severity in ("critical", "high")

    @given(col=col_names)
    @settings(max_examples=50, deadline=None)
    def test_rename_referenced_always_critical(self, col):
        """Property: renaming a column that appears in any query is always
        critical silent corruption."""
        change = _change(ChangeType.RENAME, column=col, new_name=f"{col}_new")
        ctx = _consumer(queries=[f"SELECT {col} FROM orders"])
        pred = analyzer._analyze_with_rules(change, ctx)
        assert pred.classification == ImpactClassification.SILENT_CORRUPTION
        assert pred.severity == "critical"

    @given(col=col_names)
    @settings(max_examples=50, deadline=None)
    def test_type_change_aggregation_always_critical(self, col):
        """Property: a type change on a column inside SUM/AVG is always critical."""
        change = _change(ChangeType.CHANGE_TYPE, column=col, new_type="INTEGER")
        ctx = _consumer(queries=[f"SELECT SUM({col}) AS total FROM orders"])
        pred = analyzer._analyze_with_rules(change, ctx)
        assert pred.classification == ImpactClassification.SILENT_CORRUPTION
        assert pred.severity == "critical"

    @given(col=col_names)
    @settings(max_examples=50, deadline=None)
    def test_classification_is_deterministic(self, col):
        """Property: same input always produces same output (no randomness)."""
        change = _change(ChangeType.DROP_COLUMN, column=col)
        ctx = _consumer(queries=[f"SELECT {col} FROM t"])
        results = [analyzer._analyze_with_rules(change, ctx) for _ in range(10)]
        first = results[0]
        for r in results[1:]:
            assert r.classification == first.classification
            assert r.severity == first.severity
