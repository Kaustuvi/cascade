"""Shared Pydantic data models for Cascade.

All models use Pydantic BaseModel for full JSON serialization support,
schema generation, and validation. These definitions are used across the
entire project — parser, analyzer, latency estimator, report generator,
agent loop, and MCP tool responses.
"""

from __future__ import annotations

from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------


class ChangeType(str, Enum):
    """Supported schema change categories."""

    DROP_COLUMN = "drop_column"
    CHANGE_TYPE = "change_type"
    RENAME = "rename"
    MAKE_NULLABLE = "make_nullable"
    PERMISSION_CHANGE = "permission_change"


class ImpactClassification(str, Enum):
    """How a downstream consumer will be affected by the schema change."""

    SILENT_CORRUPTION = "silent_corruption"
    """Consumer produces wrong results with no error or alert."""

    ASSERTION_FAILURE = "assertion_failure"
    """An existing quality assertion/test will catch the failure (loud)."""

    SAFE = "safe"
    """Consumer is not affected by the change."""


class LatencyCategory(str, Enum):
    """How quickly a silent failure would be detected."""

    IMMEDIATE = "immediate"
    """Detected in less than 1 hour."""

    SHORT = "short"
    """Detected in 1 hour to 1 day."""

    MEDIUM = "medium"
    """Detected in 1 day to 1 week."""

    LONG = "long"
    """Detected in more than 1 week."""


# ---------------------------------------------------------------------------
# Core change / metadata models
# ---------------------------------------------------------------------------


class SchemaChange(BaseModel):
    """A proposed modification to a dataset's schema.

    Requirements: 1.1, 1.2
    """

    dataset_urn: str = Field(
        ...,
        description="DataHub URN of the source dataset being changed.",
    )
    change_type: ChangeType = Field(
        ...,
        description="Category of schema change.",
    )
    column_name: str = Field(
        ...,
        description="Name of the column being changed.",
    )
    new_type: Optional[str] = Field(
        default=None,
        description="Target data type (required when change_type is CHANGE_TYPE).",
    )
    new_name: Optional[str] = Field(
        default=None,
        description="New column name (required when change_type is RENAME).",
    )


class DownstreamEntity(BaseModel):
    """A node in the downstream lineage graph.

    Requirements: 2.1, 2.4
    """

    urn: str = Field(..., description="DataHub URN of the downstream entity.")
    name: str = Field(..., description="Human-readable display name.")
    type: str = Field(
        ...,
        description="Entity type: 'dataset', 'dashboard', 'mlModel', or 'dataJob'.",
    )
    platform: str = Field(..., description="Data platform (e.g. 'snowflake', 'looker').")
    depth: int = Field(
        ...,
        description="Distance from the changed source dataset (1 = direct consumer).",
        ge=1,
    )
    owners: list[str] = Field(
        default_factory=list,
        description="List of owner URNs or display names.",
    )


class SchemaField(BaseModel):
    """A single field in a dataset's schema.

    Requirements: 2.4
    """

    name: str = Field(..., description="Field / column name.")
    type: str = Field(..., description="Data type string (e.g. 'DECIMAL(10,2)', 'STRING').")
    nullable: bool = Field(..., description="Whether the field accepts NULL values.")
    description: Optional[str] = Field(
        default=None,
        description="Human-readable field description from DataHub.",
    )
    glossary_terms: list[str] = Field(
        default_factory=list,
        description="Glossary term URNs attached to this field.",
    )


class DatasetQuery(BaseModel):
    """A SQL query associated with a dataset.

    Requirements: 2.5
    """

    query_text: str = Field(..., description="Raw SQL query text.")
    query_type: str = Field(
        ...,
        description="Query category: 'select', 'insert', 'merge', etc.",
    )
    last_run: Optional[str] = Field(
        default=None,
        description="ISO 8601 timestamp of the last execution, if known.",
    )


class EntityDetails(BaseModel):
    """Full metadata for any DataHub entity.

    Requirements: 2.4, 3.1
    """

    urn: str = Field(..., description="DataHub URN.")
    name: str = Field(..., description="Display name.")
    type: str = Field(..., description="Entity type string.")
    platform: str = Field(..., description="Data platform.")
    owners: list[str] = Field(
        default_factory=list,
        description="Owner URNs or display names.",
    )
    tags: list[str] = Field(
        default_factory=list,
        description="Tag URNs attached to the entity.",
    )
    glossary_terms: list[str] = Field(
        default_factory=list,
        description="Glossary term URNs attached to the entity.",
    )
    assertions: list[str] = Field(
        default_factory=list,
        description="Assertion URNs configured on the entity.",
    )
    has_freshness_sla: bool = Field(
        default=False,
        description="Whether a data freshness SLA is defined for the entity.",
    )
    active_viewers: bool = Field(
        default=False,
        description="Whether the entity has recently active human viewers.",
    )


class SearchResult(BaseModel):
    """A single result from a DataHub dataset search.

    Requirements: 11.1
    """

    urn: str = Field(..., description="DataHub URN of the matching entity.")
    name: str = Field(..., description="Display name.")
    type: str = Field(..., description="Entity type string.")
    platform: str = Field(..., description="Data platform.")
    description: Optional[str] = Field(
        default=None,
        description="Short description from DataHub, if available.",
    )


# ---------------------------------------------------------------------------
# Analysis output models
# ---------------------------------------------------------------------------


class DetectionLatency(BaseModel):
    """Estimate of how long a silent failure would go undetected.

    Requirements: 4.1, 4.2, 4.5
    """

    category: LatencyCategory = Field(
        ...,
        description="Categorical latency bucket (immediate / short / medium / long).",
    )
    estimated_hours: int = Field(
        ...,
        description="Numeric estimate in hours.",
        ge=0,
    )
    confidence: str = Field(
        ...,
        description="Confidence level for this estimate: 'high', 'medium', or 'low'.",
        pattern="^(high|medium|low)$",
    )
    reasoning: str = Field(
        ...,
        description="Natural language explanation of why this latency was estimated.",
    )
    detection_mechanism: str = Field(
        ...,
        description="What would eventually catch the silent failure.",
    )


class ImpactPrediction(BaseModel):
    """Predicted impact of a schema change on a single downstream consumer.

    Requirements: 3.3, 3.6, 4.1
    """

    consumer_urn: str = Field(..., description="DataHub URN of the downstream consumer.")
    consumer_name: str = Field(..., description="Display name of the downstream consumer.")
    consumer_type: str = Field(..., description="Entity type of the consumer.")
    classification: ImpactClassification = Field(
        ...,
        description="Impact classification: silent_corruption, assertion_failure, or safe.",
    )
    severity: str = Field(
        ...,
        description="Severity level: 'critical', 'high', 'medium', or 'low'.",
        pattern="^(critical|high|medium|low)$",
    )
    explanation: str = Field(
        ...,
        description="Natural language reasoning explaining the predicted impact.",
    )
    affected_queries: list[str] = Field(
        default_factory=list,
        description="SQL query snippets or patterns that are impacted.",
    )
    detection_latency: Optional[DetectionLatency] = Field(
        default=None,
        description="Detection latency estimate (populated for silent_corruption only).",
    )


# ---------------------------------------------------------------------------
# Report models
# ---------------------------------------------------------------------------


class ReportSummary(BaseModel):
    """High-level summary section of a FailureReport.

    Requirements: 5.1, 5.3, 5.4, 5.5
    """

    silent_corruption_count: int = Field(
        ...,
        description="Number of consumers predicted to experience silent corruption.",
        ge=0,
    )
    assertion_failure_count: int = Field(
        ...,
        description="Number of consumers whose assertions will catch the failure.",
        ge=0,
    )
    safe_count: int = Field(
        ...,
        description="Number of consumers unaffected by the change.",
        ge=0,
    )
    worst_detection_latency: Optional[LatencyCategory] = Field(
        default=None,
        description="Worst-case detection latency across all silent corruption predictions.",
    )
    overall_risk: str = Field(
        ...,
        description="Aggregate risk level: 'critical', 'high', 'medium', 'low', or 'safe'.",
    )
    recommendation: str = Field(
        ...,
        description="One-line recommendation for the data engineer.",
    )


class FailureReport(BaseModel):
    """Complete impact analysis report for a proposed schema change.

    Requirements: 5.1, 5.2, 5.3, 5.5
    """

    report_id: str = Field(
        ...,
        description="UUID identifying this report (used to reference it in write_governance).",
    )
    timestamp: str = Field(
        ...,
        description="ISO 8601 timestamp when the report was generated.",
    )
    schema_change: SchemaChange = Field(
        ...,
        description="The schema change that was analyzed.",
    )
    total_consumers_analyzed: int = Field(
        ...,
        description="Total number of downstream consumers that were evaluated.",
        ge=0,
    )
    summary: ReportSummary = Field(
        ...,
        description="High-level summary with counts and overall risk.",
    )
    predictions: list[ImpactPrediction] = Field(
        default_factory=list,
        description=(
            "Per-consumer impact predictions sorted by severity "
            "(silent_corruption first, then assertion_failure, then safe)."
        ),
    )


# ---------------------------------------------------------------------------
# Agent loop response model
# ---------------------------------------------------------------------------


class AgentStep(BaseModel):
    """A single step in the agent's reasoning pipeline."""
    step: int
    action: str  # e.g. "search_datasets", "get_lineage", "analyze_impact"
    description: str  # human-readable description
    result: str  # brief result summary
    tool_call: str | None = None  # DataHub tool/API called, if any


class AgentResponse(BaseModel):
    """Response returned by the AgentLoop's primary analyze tool.

    Requirements: 11.2, 11.4, 11.5
    """

    narrative: str = Field(
        ...,
        description=(
            "Human-readable prose covering: which consumers break, "
            "silence classification per consumer, detection latency estimates, "
            "and governance actions taken or recommended."
        ),
    )
    failure_report: FailureReport = Field(
        ...,
        description="Structured failure report produced by the analysis pipeline.",
    )
    governance_actions_taken: list[str] = Field(
        default_factory=list,
        description="Names of governance write-back actions performed automatically.",
    )
    dataset_urn_resolved: Optional[str] = Field(
        default=None,
        description=(
            "Dataset URN resolved from the natural language goal via search "
            "(None if the URN was explicitly provided in the goal)."
        ),
    )
    steps: list[AgentStep] = Field(
        default_factory=list,
        description="Agent reasoning trace — each step in the analysis pipeline.",
    )
