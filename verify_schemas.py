"""Quick smoke-test for cascade/models/schemas.py — run with: python verify_schemas.py"""

import json
import uuid
import datetime

from cascade.models.schemas import (
    AgentResponse,
    ChangeType,
    DatasetQuery,
    DetectionLatency,
    DownstreamEntity,
    EntityDetails,
    FailureReport,
    ImpactClassification,
    ImpactPrediction,
    LatencyCategory,
    ReportSummary,
    SchemaChange,
    SchemaField,
    SearchResult,
)

# --- Enums ---
assert ChangeType.DROP_COLUMN == "drop_column"
assert ChangeType.CHANGE_TYPE == "change_type"
assert ChangeType.RENAME == "rename"
assert ChangeType.MAKE_NULLABLE == "make_nullable"
assert ChangeType.PERMISSION_CHANGE == "permission_change"

assert ImpactClassification.SILENT_CORRUPTION == "silent_corruption"
assert ImpactClassification.ASSERTION_FAILURE == "assertion_failure"
assert ImpactClassification.SAFE == "safe"

assert LatencyCategory.IMMEDIATE == "immediate"
assert LatencyCategory.SHORT == "short"
assert LatencyCategory.MEDIUM == "medium"
assert LatencyCategory.LONG == "long"

# --- SchemaChange ---
sc = SchemaChange(
    dataset_urn="urn:li:dataset:(urn:li:dataPlatform:snowflake,ecommerce.order_items,PROD)",
    change_type=ChangeType.DROP_COLUMN,
    column_name="unit_price",
)
assert sc.new_type is None
assert sc.new_name is None
data = json.loads(sc.model_dump_json())
assert data["change_type"] == "drop_column"
assert data["column_name"] == "unit_price"

# --- DownstreamEntity ---
de = DownstreamEntity(urn="urn:li:dataset:x", name="orders", type="dataset", platform="dbt", depth=1)
assert de.owners == []

# --- SchemaField ---
sf = SchemaField(name="amount", type="DECIMAL(10,2)", nullable=False)
assert sf.glossary_terms == []
assert sf.description is None

# --- DatasetQuery ---
dq = DatasetQuery(query_text="SELECT SUM(amount) FROM orders", query_type="select")
assert dq.last_run is None

# --- EntityDetails ---
ed = EntityDetails(urn="urn:li:dataset:x", name="orders", type="dataset", platform="snowflake")
assert ed.has_freshness_sla is False
assert ed.active_viewers is False

# --- SearchResult ---
sr = SearchResult(urn="urn:li:dataset:x", name="orders", type="dataset", platform="snowflake")
assert sr.description is None

# --- DetectionLatency ---
latency = DetectionLatency(
    category=LatencyCategory.MEDIUM,
    estimated_hours=72,
    confidence="medium",
    reasoning="No assertions configured",
    detection_mechanism="Human review of dashboard",
)
assert latency.category == LatencyCategory.MEDIUM

# --- ImpactPrediction ---
pred = ImpactPrediction(
    consumer_urn="urn:li:dataset:y",
    consumer_name="revenue_daily",
    consumer_type="dataset",
    classification=ImpactClassification.SILENT_CORRUPTION,
    severity="high",
    explanation="SUM(unit_price) will silently return NULL after column drop.",
    affected_queries=["SELECT SUM(unit_price) FROM order_items"],
    detection_latency=latency,
)
assert pred.affected_queries

# --- ReportSummary ---
summary = ReportSummary(
    silent_corruption_count=1,
    assertion_failure_count=0,
    safe_count=0,
    worst_detection_latency=LatencyCategory.MEDIUM,
    overall_risk="high",
    recommendation="Do not drop unit_price.",
)

# --- FailureReport round-trip ---
report = FailureReport(
    report_id=str(uuid.uuid4()),
    timestamp=datetime.datetime.utcnow().isoformat(),
    schema_change=sc,
    total_consumers_analyzed=1,
    summary=summary,
    predictions=[pred],
)
report_json = report.model_dump_json()
report_back = FailureReport.model_validate_json(report_json)
assert report_back.summary.overall_risk == "high"
assert report_back.predictions[0].classification == ImpactClassification.SILENT_CORRUPTION
assert report_back.predictions[0].detection_latency.category == LatencyCategory.MEDIUM

# --- AgentResponse ---
response = AgentResponse(
    narrative="The drop_column change will cause silent corruption in revenue_daily.",
    failure_report=report,
    governance_actions_taken=["tag", "document"],
    dataset_urn_resolved=None,
)
resp_data = json.loads(response.model_dump_json())
assert "narrative" in resp_data
assert "failure_report" in resp_data
assert "governance_actions_taken" in resp_data
assert "dataset_urn_resolved" in resp_data

# --- Public re-exports from __init__.py ---
from cascade.models import (  # noqa: E402
    AgentResponse,
    ChangeType,
    FailureReport,
    ImpactClassification,
    ImpactPrediction,
    LatencyCategory,
    SchemaChange,
)

print("All assertions passed. schemas.py is correct.")
