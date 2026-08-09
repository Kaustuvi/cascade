"""Failure Report Generator for Cascade.

Assembles ImpactPrediction objects into a structured FailureReport,
sorts predictions by severity, calculates summary statistics,
and persists reports to disk so that links written into DataHub
remain resolvable across server restarts.

Requirements: 5.1, 5.2, 5.3, 5.4, 5.5
"""

from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path

from cascade.models.schemas import (
    FailureReport,
    ImpactClassification,
    ImpactPrediction,
    LatencyCategory,
    ReportSummary,
    SchemaChange,
)

logger = logging.getLogger(__name__)

# Severity ordering for sorting predictions (lower = more severe)
SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3}

# Classification ordering: silent_corruption first, then assertion_failure, then safe
CLASSIFICATION_ORDER = {
    ImpactClassification.SILENT_CORRUPTION: 0,
    ImpactClassification.ASSERTION_FAILURE: 1,
    ImpactClassification.SAFE: 2,
}

# Latency ordering: longer latency = worse (lower index = worse)
LATENCY_ORDER = {
    LatencyCategory.LONG: 0,
    LatencyCategory.MEDIUM: 1,
    LatencyCategory.SHORT: 2,
    LatencyCategory.IMMEDIATE: 3,
    None: 4,
}


# Default persistence directory. Overridable via ``CASCADE_REPORTS_DIR`` env var
# or the *reports_dir* constructor argument.
_DEFAULT_REPORTS_DIR = Path(".cascade_reports")


class ReportGenerator:
    """Assembles, caches and persists FailureReport objects.

    Reports are written to disk as individual JSON files so that the report
    links Cascade writes into DataHub (``/report/<id>``) remain resolvable even
    after a server restart.

    Args:
        reports_dir: Directory for persisted reports. Created on first write.
                     Defaults to ``.cascade_reports/`` in the working directory,
                     overridable via the ``CASCADE_REPORTS_DIR`` environment
                     variable.

    Requirements: 5.1, 5.2, 5.3, 5.4, 5.5
    """

    def __init__(self, reports_dir: Path | str | None = None) -> None:
        import os

        if reports_dir is not None:
            self._dir = Path(reports_dir)
        else:
            self._dir = Path(os.environ.get("CASCADE_REPORTS_DIR", str(_DEFAULT_REPORTS_DIR)))

        self._cache: dict[str, FailureReport] = {}
        self._load_from_disk()

    def generate_report(
        self,
        change: SchemaChange,
        predictions: list[ImpactPrediction],
    ) -> FailureReport:
        """Assemble a FailureReport, sort predictions, calculate summary, and cache by report_id.

        Sorting order:
          1. By classification: silent_corruption → assertion_failure → safe
          2. Within same classification: by severity (critical → high → medium → low)

        Args:
            change: The proposed schema change being analyzed.
            predictions: Per-consumer impact predictions from the Impact Analyzer.

        Returns:
            A fully populated FailureReport cached by its generated report_id.

        Requirements: 5.1, 5.2, 5.3
        """
        # Sort: silent_corruption first, then assertion_failure, then safe;
        # within same classification, sort by severity (critical first)
        sorted_predictions = sorted(
            predictions,
            key=lambda p: (
                CLASSIFICATION_ORDER[p.classification],
                SEVERITY_ORDER.get(p.severity, 3),
            ),
        )

        # Count by classification (Requirements: 5.3)
        silent_count = sum(
            1 for p in predictions
            if p.classification == ImpactClassification.SILENT_CORRUPTION
        )
        assertion_count = sum(
            1 for p in predictions
            if p.classification == ImpactClassification.ASSERTION_FAILURE
        )
        safe_count = sum(
            1 for p in predictions
            if p.classification == ImpactClassification.SAFE
        )

        # Worst detection latency across all silent corruption predictions (Requirements: 5.3)
        worst_latency: LatencyCategory | None = None
        for p in predictions:
            if (
                p.classification == ImpactClassification.SILENT_CORRUPTION
                and p.detection_latency is not None
            ):
                cat = p.detection_latency.category
                if worst_latency is None or LATENCY_ORDER[cat] < LATENCY_ORDER[worst_latency]:
                    worst_latency = cat

        # Overall risk level and recommendation (Requirements: 5.4)
        overall_risk = _calculate_overall_risk(
            silent_count, assertion_count, safe_count, predictions
        )
        recommendation = _generate_recommendation(overall_risk, silent_count, change)

        summary = ReportSummary(
            silent_corruption_count=silent_count,
            assertion_failure_count=assertion_count,
            safe_count=safe_count,
            worst_detection_latency=worst_latency,
            overall_risk=overall_risk,
            recommendation=recommendation,
        )

        report = FailureReport(
            report_id=str(uuid.uuid4()),
            timestamp=datetime.now(timezone.utc).isoformat(),
            schema_change=change,
            total_consumers_analyzed=len(predictions),
            summary=summary,
            predictions=sorted_predictions,
        )

        # Cache and persist the report (Requirements: 5.2)
        self._cache[report.report_id] = report
        self._persist(report)
        return report

    def get_report(self, report_id: str) -> FailureReport | None:
        """Retrieve a cached report by ID.

        Args:
            report_id: UUID string identifying the report.

        Returns:
            The cached FailureReport, or None if not found.

        Requirements: 5.2
        """
        return self._cache.get(report_id)

    def list_reports(self) -> list[str]:
        """Return all cached report IDs.

        Returns:
            List of report_id strings currently in the cache.
        """
        return list(self._cache.keys())

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------

    def _persist(self, report: FailureReport) -> None:
        """Write a report to disk as a JSON file named by its ID."""
        try:
            self._dir.mkdir(parents=True, exist_ok=True)
            path = self._dir / f"{report.report_id}.json"
            path.write_text(report.model_dump_json(indent=2), encoding="utf-8")
        except Exception as e:
            logger.warning("Could not persist report %s: %s", report.report_id, e)

    def _load_from_disk(self) -> None:
        """Load any previously persisted reports into the in-memory cache."""
        if not self._dir.is_dir():
            return
        loaded = 0
        for path in self._dir.glob("*.json"):
            try:
                report = FailureReport.model_validate_json(path.read_text(encoding="utf-8"))
                self._cache[report.report_id] = report
                loaded += 1
            except Exception as e:
                logger.debug("Skipping invalid report file %s: %s", path.name, e)
        if loaded:
            logger.info("Loaded %d persisted report(s) from %s", loaded, self._dir)


def _calculate_overall_risk(
    silent_count: int,
    assertion_count: int,
    safe_count: int,
    predictions: list[ImpactPrediction],
) -> str:
    """Calculate the aggregate risk level for the schema change.

    Risk levels:
    - "safe": no silent_corruption and no assertion_failure
    - "critical": at least one critical-severity silent_corruption
    - "high": silent_corruption exists but none are critical severity
    - "medium": assertion failures exist (loud failures), no silent corruption
    - "low": some other risk scenario

    Requirements: 5.4
    """
    if silent_count == 0 and assertion_count == 0:
        return "safe"

    critical_silent = any(
        p.classification == ImpactClassification.SILENT_CORRUPTION and p.severity == "critical"
        for p in predictions
    )
    if critical_silent:
        return "critical"

    if silent_count > 0:
        return "high"

    if assertion_count > 0:
        return "medium"

    return "low"


def _generate_recommendation(
    overall_risk: str,
    silent_count: int,
    change: SchemaChange,
) -> str:
    """Generate a one-line recommendation based on the overall risk level.

    Requirements: 5.3, 5.4
    """
    if overall_risk == "safe":
        return "This change appears safe. No downstream consumers will be affected."
    elif overall_risk == "critical":
        return (
            f"STOP: {silent_count} downstream consumer(s) will experience silent data corruption. "
            f"Fix all affected consumers before proceeding."
        )
    elif overall_risk == "high":
        return (
            f"{silent_count} downstream consumer(s) will be silently affected. "
            f"Review and update all affected consumers before deploying."
        )
    elif overall_risk == "medium":
        return (
            "Existing assertions will catch failures loudly. "
            "Review affected consumers and coordinate the change."
        )
    else:
        return "Low risk. Monitor downstream consumers after deployment."
