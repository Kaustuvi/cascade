"""Semantic impact analyzer for Cascade.

Classifies the downstream impact of a proposed schema change on each
downstream consumer.  Two modes are supported:

  - LLM-powered  (when an :class:`~cascade.integrations.llm_client.LLMClient`
    is injected): sends a structured prompt and parses the JSON response.
  - Rule-based   (when *llm_client* is ``None``): applies deterministic
    heuristics based on change type, query text, and entity metadata.

Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 9.5
"""

from __future__ import annotations

import asyncio
import logging
import re
from typing import TYPE_CHECKING

from cascade.models.schemas import (
    ChangeType,
    DatasetQuery,
    DownstreamEntity,
    EntityDetails,
    ImpactClassification,
    ImpactPrediction,
    SchemaChange,
    SchemaField,
)
from cascade.prompts.templates import render_analysis_prompt

if TYPE_CHECKING:
    from cascade.integrations.llm_client import LLMClient


logger = logging.getLogger(__name__)

# LLM providers rate-limit aggressively (Groq returns 429 when a whole lineage
# fan-out is launched at once), so bound both concurrency and total LLM calls.
MAX_LLM_CONCURRENCY = 4
MAX_LLM_CONSUMERS = 12

# Free LLM tiers cap tokens-per-minute as well as requests-per-minute. Real
# transformation logic is long — a LookML view runs to thousands of characters
# and a PowerBI dataset can carry a dozen measure expressions — so cap what
# goes into each prompt. These limits keep the discriminating evidence (the
# aggregate call, the JOIN condition) while staying inside the token budget.
MAX_PROMPT_QUERIES = 4
MAX_PROMPT_QUERY_CHARS = 400
MAX_PROMPT_FIELDS = 30


# ---------------------------------------------------------------------------
# Consumer context bundle
# ---------------------------------------------------------------------------


class ConsumerContext:
    """All metadata for a single downstream consumer.

    Bundles the :class:`~cascade.models.schemas.DownstreamEntity` together
    with its schema fields, associated SQL queries, and full entity details so
    that the analyzer has everything it needs in one place.

    Requirements: 3.1
    """

    def __init__(
        self,
        entity: DownstreamEntity,
        fields: list[SchemaField],
        queries: list[DatasetQuery],
        details: EntityDetails,
        upstream_column_refs: set[tuple[str, str]] | None = None,
    ) -> None:
        self.entity = entity
        self.fields = fields
        self.queries = queries
        self.details = details
        self.upstream_column_refs = upstream_column_refs or set()


# ---------------------------------------------------------------------------
# SQL pattern helpers
# ---------------------------------------------------------------------------


def _col_pattern(col: str) -> str:
    """Return a word-boundary regex fragment that matches the column name."""
    return re.escape(col)


def _col_in_query(col: str, query_text: str) -> bool:
    """Return True if *col* appears as a word token in *query_text*."""
    return bool(re.search(rf"\b{_col_pattern(col)}\b", query_text, re.IGNORECASE))


def _col_in_select(col: str, query_text: str) -> bool:
    """Return True if *col* appears in a SELECT context or arithmetic.

    Matches:
      - ``SELECT … col …``
      - ``col … FROM`` (column in projection before FROM)
      - Arithmetic expressions involving the column
    """
    patterns = [
        rf"SELECT\b.*\b{_col_pattern(col)}\b",
        rf"\b{_col_pattern(col)}\b.*\bFROM\b",
        # arithmetic: col +, col -, col *, col /
        rf"\b{_col_pattern(col)}\b\s*[\+\-\*\/]",
        rf"[\+\-\*\/]\s*\b{_col_pattern(col)}\b",
    ]
    return any(re.search(p, query_text, re.IGNORECASE | re.DOTALL) for p in patterns)


def _col_in_aggregation(col: str, query_text: str) -> bool:
    """Return True if *col* appears inside an aggregate call (SQL or DAX)."""
    # SQL aggregates plus the DAX iterator/aggregate family, longest-first so
    # SUMX is preferred over SUM.
    funcs = (
        "SUMX|AVERAGEX|MAXX|MINX|COUNTX|COUNTROWS|DISTINCTCOUNT|"
        "AVERAGE|SUM|AVG|COUNT|MIN|MAX|MEDIAN|STDEV|VARIANCE"
    )
    pattern = rf"\b(?:{funcs})\s*\([^)]*\b{_col_pattern(col)}\b"
    return bool(re.search(pattern, query_text, re.IGNORECASE))


def _col_in_where_join(col: str, query_text: str) -> bool:
    """Return True if *col* appears in a WHERE, JOIN ON, or JOIN condition.

    Covers:
      - ``WHERE … col …``
      - ``JOIN … ON … col …``
      - ``ON col …`` / ``col … ON``
      - ``col = …`` / ``… = col`` equality comparisons
    """
    patterns = [
        rf"\b(?:WHERE|JOIN|ON)\b[^;]*\b{_col_pattern(col)}\b",
        rf"\b{_col_pattern(col)}\b[^;]*\b(?:WHERE|JOIN|ON)\b",
        # equality comparison patterns
        rf"\b{_col_pattern(col)}\s*=",
        rf"=\s*\b{_col_pattern(col)}\b",
    ]
    return any(re.search(p, query_text, re.IGNORECASE | re.DOTALL) for p in patterns)


def _col_in_where_equality(col: str, query_text: str) -> bool:
    """Return True if *col* appears in a WHERE clause with an equality comparison."""
    patterns = [
        rf"\bWHERE\b[^;]*\b{_col_pattern(col)}\s*=",
        rf"\bWHERE\b[^;]*=\s*\b{_col_pattern(col)}\b",
        rf"\b{_col_pattern(col)}\s*=[^=]",  # col = value (not col == col)
    ]
    return any(re.search(p, query_text, re.IGNORECASE | re.DOTALL) for p in patterns)


def _col_in_join_on(col: str, query_text: str) -> bool:
    """Return True if *col* appears in a JOIN … ON condition."""
    patterns = [
        rf"\bJOIN\b[^;]*\bON\b[^;]*\b{_col_pattern(col)}\b",
        rf"\bON\b[^;]*\b{_col_pattern(col)}\b",
    ]
    return any(re.search(p, query_text, re.IGNORECASE | re.DOTALL) for p in patterns)


# ---------------------------------------------------------------------------
# Impact analyzer
# ---------------------------------------------------------------------------


class ImpactAnalyzer:
    """Analyze the impact of a :class:`~cascade.models.schemas.SchemaChange`
    on downstream consumers.

    Args:
        llm_client: An optional LLM client.  When provided the analyzer uses
                    the LLM for richer, contextual reasoning.  When ``None``
                    the analyzer falls back to deterministic rule-based
                    heuristics.

    Requirements: 3.2, 3.3, 3.4, 3.5, 3.6
    """

    def __init__(self, llm_client: "LLMClient | None" = None) -> None:
        self.llm_client = llm_client

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def analyze_consumer(
        self, change: SchemaChange, ctx: ConsumerContext
    ) -> ImpactPrediction:
        """Analyze the impact of *change* on a single *ctx* consumer.

        Uses the LLM when available; falls back to rule-based analysis
        otherwise.

        Requirements: 3.2, 3.3
        """
        if self.llm_client is not None:
            return await self._analyze_with_llm(change, ctx)
        return self._analyze_with_rules(change, ctx)

    async def analyze_all(
        self, change: SchemaChange, consumers: list[ConsumerContext]
    ) -> list[ImpactPrediction]:
        """Analyze all consumers.

        Rule-based analysis is pure CPU and runs fully in parallel. LLM analysis is
        rate-limited, so it is bounded by a semaphore and capped at
        MAX_LLM_CONSUMERS; any remaining consumers fall back to rule-based
        analysis so every consumer still gets a verdict.

        Requirements: 3.5, 9.5
        """
        if self.llm_client is None:
            return list(
                await asyncio.gather(
                    *[self.analyze_consumer(change, ctx) for ctx in consumers]
                )
            )

        semaphore = asyncio.Semaphore(MAX_LLM_CONCURRENCY)

        async def _bounded(ctx: ConsumerContext) -> ImpactPrediction:
            async with semaphore:
                try:
                    return await self._analyze_with_llm(change, ctx)
                except Exception as e:
                    logger.warning(
                        "LLM analysis failed for %s (%s); using rule-based fallback.",
                        ctx.entity.name, e.__class__.__name__,
                    )
                    return self._analyze_with_rules(change, ctx)

        llm_targets = consumers[:MAX_LLM_CONSUMERS]
        rule_targets = consumers[MAX_LLM_CONSUMERS:]

        llm_results = await asyncio.gather(*[_bounded(c) for c in llm_targets])
        rule_results = [self._analyze_with_rules(change, c) for c in rule_targets]
        return list(llm_results) + rule_results

    # ------------------------------------------------------------------
    # LLM-powered analysis
    # ------------------------------------------------------------------

    async def _analyze_with_llm(
        self, change: SchemaChange, ctx: ConsumerContext
    ) -> ImpactPrediction:
        """Send a structured prompt to the LLM and parse the JSON response.

        Falls back to rule-based analysis if the LLM returns a parse error.

        Requirements: 3.1, 3.2, 3.6
        """
        from cascade.core.parser import schema_change_to_description

        # Format queries as a numbered list. Transformation logic can be very
        # large (a LookML view is ~6k chars, a PowerBI dataset can carry a dozen
        # measure expressions), and LLM free tiers cap tokens-per-minute — so
        # prefer the queries that actually mention the column, then truncate.
        if ctx.queries:
            col = change.column_name.lower()
            relevant = [q for q in ctx.queries if _col_in_query(col, q.query_text)]
            chosen = (relevant or ctx.queries)[:MAX_PROMPT_QUERIES]
            queries_str = "\n".join(
                f"{i + 1}. {q.query_text[:MAX_PROMPT_QUERY_CHARS]}"
                for i, q in enumerate(chosen)
            )
            omitted = len(ctx.queries) - len(chosen)
            if omitted > 0:
                queries_str += f"\n(+{omitted} further definition(s) not shown)"
        else:
            queries_str = "No queries available"

        # Format schema fields as "field_name (TYPE, nullable)" list, capped.
        if ctx.fields:
            fields_str = "\n".join(
                f"- {f.name} ({f.type}, {'nullable' if f.nullable else 'not nullable'})"
                for f in ctx.fields[:MAX_PROMPT_FIELDS]
            )
            if len(ctx.fields) > MAX_PROMPT_FIELDS:
                fields_str += f"\n- (+{len(ctx.fields) - MAX_PROMPT_FIELDS} more fields)"
        else:
            fields_str = "No schema available"

        # Format assertions.
        assertions_str = (
            "\n".join(f"- {a}" for a in ctx.details.assertions)
            if ctx.details.assertions
            else "None configured"
        )

        # Format glossary terms.
        glossary_str = (
            ", ".join(ctx.details.glossary_terms)
            if ctx.details.glossary_terms
            else "None"
        )

        prompt = render_analysis_prompt(
            source_dataset=change.dataset_urn,
            change_description=schema_change_to_description(change),
            column_name=change.column_name,
            current_type="unknown",
            new_type_or_state=(
                change.new_type
                or change.new_name
                or change.change_type.value
            ),
            consumer_name=ctx.entity.name,
            consumer_type=ctx.entity.type,
            consumer_platform=ctx.entity.platform,
            queries=queries_str,
            schema_fields=fields_str,
            assertions=assertions_str,
            glossary_terms=glossary_str,
        )

        raw: dict = await self.llm_client.analyze(prompt)

        # Fall back to rule-based if LLM returns a parse error.
        if raw.get("parse_error"):
            return self._analyze_with_rules(change, ctx)

        # Parse classification; default to SAFE on unrecognised values.
        classification_str = raw.get("classification", "safe").lower()
        try:
            classification = ImpactClassification(classification_str)
        except ValueError:
            classification = ImpactClassification.SAFE

        # Validate severity; default to "low" if unexpected value.
        severity = raw.get("severity", "low")
        if severity not in ("critical", "high", "medium", "low"):
            severity = "low"

        return ImpactPrediction(
            consumer_urn=ctx.entity.urn,
            consumer_name=ctx.entity.name,
            consumer_type=ctx.entity.type,
            classification=classification,
            severity=severity,
            explanation=raw.get("explanation", "LLM analysis completed."),
            affected_queries=raw.get("affected_queries", []),
        )

    # ------------------------------------------------------------------
    # Rule-based fallback analysis
    # ------------------------------------------------------------------

    def _analyze_with_rules(
        self, change: SchemaChange, ctx: ConsumerContext
    ) -> ImpactPrediction:
        """Deterministic heuristics for impact classification.

        Uses regex-based SQL pattern detection to identify how the changed
        column is used in downstream queries, then applies change-type-specific
        rules to classify the impact.

        Rule summary:
          DROP_COLUMN:
            - In SELECT or arithmetic          → SILENT_CORRUPTION, critical
            - In WHERE/JOIN/ON                 → ASSERTION_FAILURE, high
            - Not referenced                   → SAFE, low

          CHANGE_TYPE (type narrowing):
            - In SUM/AVG/aggregation           → SILENT_CORRUPTION, critical
            - In WHERE/JOIN                    → SILENT_CORRUPTION, high
            - Not referenced                   → SAFE, low

          MAKE_NULLABLE:
            - In JOIN/ON condition             → SILENT_CORRUPTION, critical
            - In WHERE with = comparison       → SILENT_CORRUPTION, high
            - Not referenced                   → SAFE, low

          RENAME:
            - Referenced in any query          → SILENT_CORRUPTION, critical
            - Not referenced                   → SAFE, low

          PERMISSION_CHANGE:
            - Consumer has active_viewers=True → SILENT_CORRUPTION, medium
            - Default                          → SAFE, low

        Requirements: 3.3, 3.4, 3.5
        """
        col = change.column_name.lower()

        # Build combined query text for broad checks.
        all_queries = ctx.queries
        all_query_text = " ".join(q.query_text for q in all_queries)

        # Primary signal: column referenced in downstream SQL.
        col_referenced = _col_in_query(col, all_query_text)

        # Fallback signal: when no SQL text is available (common — many DataHub
        # deployments carry no query metadata), treat a same-named field on the
        # consumer's schema as evidence that it consumes this column.
        inferred_from_schema = False
        inferred_from_lineage = False
        if not all_query_text.strip():
            # Preferred: DataHub's own column-level lineage says this consumer
            # derives a column from the one being changed.
            if any(
                up_col == col and up_urn == change.dataset_urn
                for up_urn, up_col in ctx.upstream_column_refs
            ):
                col_referenced = True
                inferred_from_lineage = True
            else:
                # Last resort: a same-named field on the consumer's schema.
                consumer_fields = {
                    f.name.split(".")[-1].lower() for f in ctx.fields if f.name
                }
                if col in consumer_fields:
                    col_referenced = True
                    inferred_from_schema = True

        # Collect affected query snippets (first 200 chars of each matching query).
        affected_queries: list[str] = [
            q.query_text[:200]
            for q in all_queries
            if _col_in_query(col, q.query_text)
        ]

        # Defaults (SAFE).
        classification = ImpactClassification.SAFE
        severity = "low"
        explanation = (
            f"Column '{change.column_name}' was not found in {ctx.entity.name}'s "
            f"queries or schema fields."
        )

        # ---------------------------------------------------------------
        # DROP_COLUMN
        # ---------------------------------------------------------------
        if change.change_type == ChangeType.DROP_COLUMN:
            if col_referenced:
                in_select = _col_in_select(col, all_query_text)
                in_where_join = _col_in_where_join(col, all_query_text)

                if in_where_join and not in_select and ctx.details.assertions:
                    # Column in filter conditions + assertions exist → loud failure.
                    classification = ImpactClassification.ASSERTION_FAILURE
                    severity = "high"
                    explanation = (
                        f"Column '{change.column_name}' is referenced in WHERE/JOIN "
                        f"conditions of {ctx.entity.name}. "
                        f"Existing data quality assertions ({', '.join(ctx.details.assertions[:2])}) "
                        f"are likely to catch this failure loudly."
                    )
                elif in_where_join and not in_select:
                    # Column only in filter — classify based on assertion presence.
                    classification = ImpactClassification.ASSERTION_FAILURE
                    severity = "high"
                    explanation = (
                        f"Column '{change.column_name}' is referenced in WHERE/JOIN/ON "
                        f"conditions of {ctx.entity.name}. "
                        f"Dropping it will cause query errors that assertions may surface."
                    )
                else:
                    # Column in SELECT or arithmetic → silent NULL/error.
                    classification = ImpactClassification.SILENT_CORRUPTION
                    severity = "critical"
                    explanation = (
                        f"Column '{change.column_name}' is referenced in SELECT or "
                        f"arithmetic expressions of {ctx.entity.name}. "
                        f"Dropping it will produce silent NULL values or calculation errors."
                    )

        # ---------------------------------------------------------------
        # CHANGE_TYPE (type narrowing)
        # ---------------------------------------------------------------
        elif change.change_type == ChangeType.CHANGE_TYPE:
            if col_referenced:
                in_aggregation = _col_in_aggregation(col, all_query_text)
                in_where_join = _col_in_where_join(col, all_query_text)

                classification = ImpactClassification.SILENT_CORRUPTION
                if in_aggregation:
                    severity = "critical"
                    explanation = (
                        f"Column '{change.column_name}' is used in aggregation functions "
                        f"(SUM/AVG/etc.) in {ctx.entity.name}. "
                        f"Type narrowing to '{change.new_type}' will cause precision loss "
                        f"in computed metrics without raising any error."
                    )
                elif in_where_join:
                    severity = "high"
                    explanation = (
                        f"Column '{change.column_name}' appears in WHERE/JOIN conditions "
                        f"of {ctx.entity.name}. "
                        f"The type change to '{change.new_type}' may alter filter behavior "
                        f"or join cardinality silently."
                    )
                else:
                    severity = "high"
                    explanation = (
                        f"Column '{change.column_name}' is referenced in {ctx.entity.name}. "
                        f"Type change to '{change.new_type}' may introduce implicit coercion "
                        f"or precision loss silently."
                    )

        # ---------------------------------------------------------------
        # MAKE_NULLABLE
        # ---------------------------------------------------------------
        elif change.change_type == ChangeType.MAKE_NULLABLE:
            if col_referenced:
                in_join = _col_in_join_on(col, all_query_text)
                in_where_eq = _col_in_where_equality(col, all_query_text)

                if in_join:
                    classification = ImpactClassification.SILENT_CORRUPTION
                    severity = "critical"
                    explanation = (
                        f"Column '{change.column_name}' is used in a JOIN/ON condition "
                        f"of {ctx.entity.name}. "
                        f"Introducing NULL values will silently change JOIN cardinality, "
                        f"causing rows to disappear from result sets."
                    )
                elif in_where_eq:
                    classification = ImpactClassification.SILENT_CORRUPTION
                    severity = "high"
                    explanation = (
                        f"Column '{change.column_name}' appears in a WHERE equality "
                        f"comparison in {ctx.entity.name}. "
                        f"NULL values will silently fail equality checks (NULL != value), "
                        f"altering filter results without any error."
                    )
                else:
                    # Referenced but not in join/filter — still potentially risky.
                    classification = ImpactClassification.SILENT_CORRUPTION
                    severity = "medium"
                    explanation = (
                        f"Column '{change.column_name}' is referenced in {ctx.entity.name}. "
                        f"Making it nullable may introduce NULLs into calculations "
                        f"or output that previously guaranteed non-null values."
                    )

        # ---------------------------------------------------------------
        # RENAME
        # ---------------------------------------------------------------
        elif change.change_type == ChangeType.RENAME:
            if col_referenced:
                classification = ImpactClassification.SILENT_CORRUPTION
                severity = "critical"
                explanation = (
                    f"Column '{change.column_name}' is referenced in queries of "
                    f"{ctx.entity.name} but will be renamed to '{change.new_name}'. "
                    f"Hardcoded references will silently return NULLs or raise "
                    f"'column not found' errors depending on the platform."
                )

        # ---------------------------------------------------------------
        # PERMISSION_CHANGE
        # ---------------------------------------------------------------
        elif change.change_type == ChangeType.PERMISSION_CHANGE:
            if ctx.details.active_viewers:
                classification = ImpactClassification.SILENT_CORRUPTION
                severity = "medium"
                explanation = (
                    f"The dataset has active viewers who may have cached or live "
                    f"access. A permission change on '{change.column_name}' in "
                    f"{ctx.entity.name} could silently expose or hide data "
                    f"without any immediate error to those consumers."
                )
            # else: remains SAFE

        if classification != ImpactClassification.SAFE:
            if inferred_from_lineage:
                explanation += (
                    " (Established from DataHub column-level lineage: no transformation "
                    "logic is published for this consumer, but its lineage records this "
                    "column as an upstream source.)"
                )
            elif inferred_from_schema:
                explanation += (
                    " (Inferred from schema only: no transformation logic or column "
                    "lineage is published for this consumer, but it exposes a field of "
                    "the same name.)"
                )

        return ImpactPrediction(
            consumer_urn=ctx.entity.urn,
            consumer_name=ctx.entity.name,
            consumer_type=ctx.entity.type,
            classification=classification,
            severity=severity,
            explanation=explanation,
            affected_queries=affected_queries,
        )
