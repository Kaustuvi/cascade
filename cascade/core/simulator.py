"""Incident pattern simulator for Cascade.

Replays known outage patterns against the user's DataHub environment to
validate detection capabilities and understand exposure to similar failures.

Requirements: 7.1, 7.2, 7.3, 7.4, 7.5
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Union

from cascade.models.schemas import (
    ChangeType,
    ImpactClassification,
    ImpactPrediction,
    SchemaChange,
)

if TYPE_CHECKING:
    from cascade.core.analyzer import ImpactAnalyzer
    from cascade.integrations.datahub_reader import DataHubReader


# ---------------------------------------------------------------------------
# Incident pattern definition
# ---------------------------------------------------------------------------


@dataclass
class IncidentPattern:
    """A pre-built incident pattern representing a known real-world outage.

    Attributes:
        name: Human-readable name of the incident.
        description: What happened in the real-world incident.
        change_type: The category of schema change that triggered the outage.
        target_criteria: Description of dataset characteristics to search for.
        expected_outcome: What the real-world impact looked like.

    Requirements: 7.1
    """

    name: str
    description: str
    change_type: ChangeType
    target_criteria: str
    expected_outcome: str


# ---------------------------------------------------------------------------
# Pre-built incident patterns (Requirement 7.1)
# ---------------------------------------------------------------------------

INCIDENT_PATTERNS: dict[str, IncidentPattern] = {
    "snowflake_schema_change": IncidentPattern(
        name="Snowflake Dec 2025 — Backwards-incompatible schema change",
        description=(
            "A column rename that breaks hardcoded SQL references across "
            "multiple services"
        ),
        change_type=ChangeType.RENAME,
        target_criteria=(
            "dataset with 3+ downstream consumers and SQL queries "
            "referencing specific columns"
        ),
        expected_outcome=(
            "Multiple silent_corruption and assertion_failure predictions"
        ),
    ),
    "cloudflare_permission_change": IncidentPattern(
        name="Cloudflare Nov 2025 — Permission change exposing extra schema",
        description=(
            "A permission change causing a metadata query to return additional "
            "rows, exceeding downstream size limits"
        ),
        change_type=ChangeType.PERMISSION_CHANGE,
        target_criteria=(
            "dataset with downstream consumers that have volume-sensitive "
            "operations"
        ),
        expected_outcome=(
            "At least one silent_corruption with detection_latency > immediate"
        ),
    ),
}


# ---------------------------------------------------------------------------
# Incident simulator
# ---------------------------------------------------------------------------


class IncidentSimulator:
    """Simulate known outage patterns against a user's DataHub environment.

    The simulator selects a target dataset (automatically via search or
    explicitly via URN), constructs a synthetic SchemaChange matching the
    incident pattern, runs it through the ImpactAnalyzer, and compares the
    results against the known real-world outcome.

    Requirements: 7.1, 7.2, 7.3, 7.4, 7.5
    """

    def __init__(self) -> None:
        self.patterns = INCIDENT_PATTERNS

    async def simulate(
        self,
        pattern_name: str,
        reader: Any,
        analyzer: "ImpactAnalyzer",
        target_dataset_urn: str | None = None,
    ) -> dict:
        """Run an incident simulation.

        Args:
            pattern_name: Key into INCIDENT_PATTERNS (e.g. "snowflake_schema_change").
            reader: A DataHubReader or FixtureLoader providing search and lineage.
            analyzer: An ImpactAnalyzer instance for running impact analysis.
            target_dataset_urn: Optional explicit dataset URN. If not provided,
                the simulator searches for a suitable dataset.

        Returns:
            A dict with:
                - pattern_name: The pattern that was simulated.
                - target_dataset: The URN of the dataset used.
                - predictions: List of ImpactPrediction dicts.
                - match_summary: How well results match the expected outcome.
                - expected_outcome: The known real-world outcome for comparison.

        Requirements: 7.2, 7.3, 7.4, 7.5
        """
        if pattern_name not in self.patterns:
            available = list(self.patterns.keys())
            return {
                "pattern_name": pattern_name,
                "target_dataset": None,
                "predictions": [],
                "match_summary": f"Unknown pattern '{pattern_name}'. Available: {available}",
                "expected_outcome": None,
            }

        pattern = self.patterns[pattern_name]

        # --- Resolve target dataset (Requirement 7.2) ---
        if target_dataset_urn is None:
            target_dataset_urn = await self._find_target_dataset(
                reader, pattern
            )

        # Handle "no suitable dataset found" case (Requirement 7.5)
        if target_dataset_urn is None:
            return {
                "pattern_name": pattern_name,
                "target_dataset": None,
                "predictions": [],
                "match_summary": (
                    "No suitable dataset found in the DataHub environment. "
                    f"The simulation requires: {pattern.target_criteria}"
                ),
                "expected_outcome": pattern.expected_outcome,
            }

        # --- Construct synthetic SchemaChange (Requirement 7.3) ---
        change = self._build_synthetic_change(pattern, target_dataset_urn)

        # --- Run through the analyzer (Requirement 7.3) ---
        from cascade.core.analyzer import ConsumerContext

        # Gather downstream consumers
        downstream = await reader.get_downstream_lineage(
            target_dataset_urn, max_depth=5
        )

        if not downstream:
            return {
                "pattern_name": pattern_name,
                "target_dataset": target_dataset_urn,
                "predictions": [],
                "match_summary": (
                    "Dataset found but has no downstream consumers. "
                    "Cannot simulate impact."
                ),
                "expected_outcome": pattern.expected_outcome,
            }

        # Build consumer contexts for analysis
        consumers: list[ConsumerContext] = []
        for entity in downstream:
            fields = await reader.get_schema_fields(entity.urn)
            queries = await reader.get_queries(entity.urn)
            details = await reader.get_entity_details(entity.urn)
            col_refs = await reader.get_upstream_column_refs(entity.urn)
            consumers.append(
                ConsumerContext(
                    entity=entity,
                    fields=fields,
                    queries=queries,
                    details=details,
                    upstream_column_refs=col_refs,
                )
            )

        # Run analysis
        predictions = await analyzer.analyze_all(change, consumers)

        # --- Compare with expected outcome (Requirement 7.4) ---
        match_summary = self._compute_match_summary(predictions, pattern)

        return {
            "pattern_name": pattern_name,
            "target_dataset": target_dataset_urn,
            "predictions": [p.model_dump() for p in predictions],
            "match_summary": match_summary,
            "expected_outcome": pattern.expected_outcome,
        }

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    async def _find_target_dataset(
        self,
        reader: Any,
        pattern: IncidentPattern,
    ) -> str | None:
        """Search DataHub for a dataset matching the pattern's target criteria.

        Requirements: 7.2
        """
        # Build a search query from the pattern's criteria keywords
        search_terms = self._extract_search_terms(pattern)
        results = await reader.search_datasets(search_terms, limit=5)

        if not results:
            return None

        # Return the first matching dataset URN
        return results[0].urn

    def _extract_search_terms(self, pattern: IncidentPattern) -> str:
        """Derive a concise search query from the pattern.

        For the snowflake pattern we look for datasets with downstream consumers;
        for cloudflare we look for permission/volume sensitive datasets.
        """
        if pattern.change_type == ChangeType.RENAME:
            return "order items products"
        elif pattern.change_type == ChangeType.PERMISSION_CHANGE:
            return "customers users permissions"
        else:
            return "dataset"

    def _build_synthetic_change(
        self,
        pattern: IncidentPattern,
        target_dataset_urn: str,
    ) -> SchemaChange:
        """Construct a synthetic SchemaChange matching the incident pattern.

        Requirements: 7.3
        """
        if pattern.change_type == ChangeType.RENAME:
            return SchemaChange(
                dataset_urn=target_dataset_urn,
                change_type=ChangeType.RENAME,
                column_name="product_sku",
                new_name="sku_code",
            )
        elif pattern.change_type == ChangeType.PERMISSION_CHANGE:
            return SchemaChange(
                dataset_urn=target_dataset_urn,
                change_type=ChangeType.PERMISSION_CHANGE,
                column_name="access_level",
            )
        else:
            # Generic fallback for any other pattern type
            return SchemaChange(
                dataset_urn=target_dataset_urn,
                change_type=pattern.change_type,
                column_name="unknown_column",
            )

    def _compute_match_summary(
        self,
        predictions: list[ImpactPrediction],
        pattern: IncidentPattern,
    ) -> str:
        """Compare simulation results against the known real-world outcome.

        Returns a textual summary describing how well the predictions match
        what actually happened in the real incident.

        Requirements: 7.4
        """
        if not predictions:
            return "No predictions generated — cannot compare to expected outcome."

        # Count classifications
        silent_count = sum(
            1
            for p in predictions
            if p.classification == ImpactClassification.SILENT_CORRUPTION
        )
        assertion_count = sum(
            1
            for p in predictions
            if p.classification == ImpactClassification.ASSERTION_FAILURE
        )
        safe_count = sum(
            1
            for p in predictions
            if p.classification == ImpactClassification.SAFE
        )
        total = len(predictions)

        # Determine match quality based on pattern expectations
        if pattern.change_type == ChangeType.RENAME:
            # Expected: multiple silent_corruption and assertion_failure
            if silent_count > 0 and assertion_count > 0:
                match_pct = 100
                verdict = "FULL MATCH"
            elif silent_count > 0 or assertion_count > 0:
                match_pct = 70
                verdict = "PARTIAL MATCH"
            else:
                match_pct = 20
                verdict = "LOW MATCH"
        elif pattern.change_type == ChangeType.PERMISSION_CHANGE:
            # Expected: at least one silent_corruption
            if silent_count >= 1:
                match_pct = 100
                verdict = "FULL MATCH"
            elif assertion_count > 0:
                match_pct = 50
                verdict = "PARTIAL MATCH"
            else:
                match_pct = 10
                verdict = "LOW MATCH"
        else:
            # Generic comparison
            if silent_count > 0:
                match_pct = 80
                verdict = "LIKELY MATCH"
            else:
                match_pct = 30
                verdict = "UNCERTAIN"

        return (
            f"{verdict} ({match_pct}%): "
            f"{silent_count} silent_corruption, "
            f"{assertion_count} assertion_failure, "
            f"{safe_count} safe out of {total} consumers analyzed. "
            f"Expected: {pattern.expected_outcome}"
        )
