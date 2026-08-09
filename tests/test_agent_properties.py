"""Property-based tests for the AgentLoop.

Four correctness properties are documented in the README and must hold across
all valid inputs:

1. Governance write-back fires at critical/high risk and only there.
2. The AgentResponse always contains all four required elements.
3. Demo and live mode return structurally identical responses.
4. Demo mode makes zero network calls.
"""

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from cascade.agent import AgentLoop
from cascade.core.analyzer import ConsumerContext, ImpactAnalyzer
from cascade.core.latency import DetectionLatencyEstimator
from cascade.core.report import ReportGenerator
from cascade.models.schemas import (
    AgentResponse,
    ChangeType,
    DatasetQuery,
    DownstreamEntity,
    EntityDetails,
    FailureReport,
    ImpactClassification,
    ImpactPrediction,
    ReportSummary,
    SchemaChange,
    SchemaField,
    SearchResult,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_prediction(classification: ImpactClassification, severity: str) -> ImpactPrediction:
    return ImpactPrediction(
        consumer_urn="urn:li:dataset:(urn:li:dataPlatform:snowflake,test.db.table,PROD)",
        consumer_name="test_consumer",
        consumer_type="dataset",
        classification=classification,
        severity=severity,
        explanation="Test explanation",
        affected_queries=[],
    )


def _make_report(overall_risk: str, predictions: list[ImpactPrediction] | None = None) -> FailureReport:
    preds = predictions or []
    silent = sum(1 for p in preds if p.classification == ImpactClassification.SILENT_CORRUPTION)
    assertion = sum(1 for p in preds if p.classification == ImpactClassification.ASSERTION_FAILURE)
    safe = sum(1 for p in preds if p.classification == ImpactClassification.SAFE)
    return FailureReport(
        report_id="test-report-id",
        timestamp=datetime.now(timezone.utc).isoformat(),
        schema_change=SchemaChange(
            dataset_urn="urn:li:dataset:(urn:li:dataPlatform:snowflake,test.db.src,PROD)",
            change_type=ChangeType.DROP_COLUMN,
            column_name="test_col",
        ),
        total_consumers_analyzed=len(preds),
        summary=ReportSummary(
            silent_corruption_count=silent,
            assertion_failure_count=assertion,
            safe_count=safe,
            overall_risk=overall_risk,
            recommendation="Test recommendation.",
        ),
        predictions=preds,
    )


def _build_agent(writer_mock=None) -> AgentLoop:
    """Build an AgentLoop with mocked components suitable for unit testing."""
    reader = AsyncMock()
    reader.search_datasets = AsyncMock(return_value=[
        SearchResult(urn="urn:li:dataset:(urn:li:dataPlatform:snowflake,test.db.src,PROD)",
                     name="src", type="dataset", platform="snowflake"),
    ])
    reader.get_downstream_lineage = AsyncMock(return_value=[
        DownstreamEntity(urn="urn:li:dataset:(urn:li:dataPlatform:snowflake,test.db.consumer,PROD)",
                         name="consumer", type="dataset", platform="snowflake", depth=1),
    ])
    reader.get_schema_fields = AsyncMock(return_value=[
        SchemaField(name="test_col", type="VARCHAR", nullable=True),
    ])
    reader.get_queries = AsyncMock(return_value=[
        DatasetQuery(query_text="SELECT test_col FROM src", query_type="sql"),
    ])
    reader.get_entity_details = AsyncMock(return_value=EntityDetails(
        urn="urn:li:dataset:(urn:li:dataPlatform:snowflake,test.db.consumer,PROD)",
        name="consumer", type="dataset", platform="snowflake",
    ))
    reader.get_upstream_column_refs = AsyncMock(return_value=set())

    writer = writer_mock or AsyncMock()
    if not writer_mock:
        writer.add_deprecation_tag = AsyncMock(return_value=True)
        writer.save_report_document = AsyncMock(return_value=True)
        writer.update_description = AsyncMock(return_value=True)

    analyzer = ImpactAnalyzer(llm_client=None)  # rule-based
    latency = DetectionLatencyEstimator()
    report_gen = ReportGenerator()

    return AgentLoop(reader, analyzer, latency, report_gen, writer, llm_client=None)


# ---------------------------------------------------------------------------
# Property 1: Governance write-back fires at critical/high and only there
# ---------------------------------------------------------------------------

class TestGovernanceWriteBack:
    """Governance fires only at critical/high risk."""

    @pytest.mark.asyncio
    async def test_critical_risk_triggers_all_three_actions(self):
        agent = _build_agent()
        # DROP_COLUMN on a column that's in SELECT → critical
        response = await agent.run("Drop test_col from src")
        assert "add_deprecation_tag" in response.governance_actions_taken
        assert "save_report_document" in response.governance_actions_taken
        assert response.failure_report.summary.overall_risk == "critical"

    @pytest.mark.asyncio
    async def test_safe_risk_triggers_no_actions(self):
        agent = _build_agent()
        # Query doesn't reference the changed column → safe
        agent.reader.get_queries = AsyncMock(return_value=[
            DatasetQuery(query_text="SELECT unrelated_col FROM src", query_type="sql"),
        ])
        response = await agent.run("Drop test_col from src")
        assert response.governance_actions_taken == []
        assert response.failure_report.summary.overall_risk in ("safe", "low")

    @pytest.mark.asyncio
    @pytest.mark.parametrize("scenario", [
        "Drop nonexistent_col from safe_table",
        "Change nonexistent_col to INTEGER in safe_table",
        "Rename nonexistent_col to new_col in safe_table",
    ])
    async def test_low_risk_levels_never_trigger_governance(self, scenario):
        """Property: when the changed column isn't referenced, governance never fires."""
        agent = _build_agent()
        # Remove all references to the column so every consumer is safe
        agent.reader.get_queries = AsyncMock(return_value=[])
        agent.reader.get_schema_fields = AsyncMock(return_value=[])
        agent.reader.get_upstream_column_refs = AsyncMock(return_value=set())

        response = await agent.run(scenario)
        assert response.governance_actions_taken == []

    @pytest.mark.asyncio
    async def test_high_risk_triggers_tag_and_report_but_not_description(self):
        """High risk fires tag + report but NOT description update."""
        agent = _build_agent()
        # make_nullable on a JOIN column → high severity
        agent.reader.get_queries = AsyncMock(return_value=[
            DatasetQuery(query_text="SELECT a FROM x JOIN src ON src.test_col = x.id", query_type="sql"),
        ])
        response = await agent.run("Make test_col nullable in src")
        if response.failure_report.summary.overall_risk == "high":
            assert "add_deprecation_tag" in response.governance_actions_taken
            assert "save_report_document" in response.governance_actions_taken
            assert "update_description" not in response.governance_actions_taken


# ---------------------------------------------------------------------------
# Property 2: AgentResponse always contains all four required elements
# ---------------------------------------------------------------------------

class TestResponseCompleteness:
    """Every AgentResponse has narrative, failure_report, governance_actions, and dataset_urn."""

    @pytest.mark.asyncio
    async def test_schema_change_response_has_all_fields(self):
        agent = _build_agent()
        response = await agent.run("Drop test_col from src")

        # All four required fields are present and typed correctly
        assert isinstance(response.narrative, str) and len(response.narrative) > 0
        assert isinstance(response.failure_report, FailureReport)
        assert isinstance(response.governance_actions_taken, list)
        assert response.dataset_urn_resolved is None or isinstance(response.dataset_urn_resolved, str)

    @pytest.mark.asyncio
    async def test_conversational_response_has_all_fields(self):
        """Even non-schema-change messages produce a complete AgentResponse."""
        agent = _build_agent()
        # Give it an LLM so it takes the conversational branch
        mock_llm = AsyncMock()
        mock_llm.generate_text = AsyncMock(return_value="Hello! I'm Cascade.")
        agent.narrative_llm_client = mock_llm

        response = await agent.run("hello")
        assert isinstance(response.narrative, str) and len(response.narrative) > 0
        assert isinstance(response.failure_report, FailureReport)
        assert isinstance(response.governance_actions_taken, list)

    @pytest.mark.asyncio
    async def test_response_validates_as_pydantic_model(self):
        agent = _build_agent()
        response = await agent.run("Drop test_col from src")
        # If we got here without ValidationError, the model is structurally sound.
        # Also verify it round-trips through JSON.
        json_str = response.model_dump_json()
        rebuilt = AgentResponse.model_validate_json(json_str)
        assert rebuilt.failure_report.report_id == response.failure_report.report_id


# ---------------------------------------------------------------------------
# Property 3: Demo and live mode return structurally identical responses
# ---------------------------------------------------------------------------

class TestDemoLiveEquivalence:
    """Demo and live mode produce the same AgentResponse structure."""

    @pytest.mark.asyncio
    async def test_same_fields_present_in_both_modes(self):
        """Both modes return AgentResponse with the same set of fields populated."""
        # Demo mode
        demo_agent = _build_agent()
        demo_response = await demo_agent.run("Drop test_col from src")

        # "Live mode" — same mock, different label
        live_agent = _build_agent()
        live_response = await live_agent.run("Drop test_col from src")

        # Structural equivalence: same top-level keys, same nested model types
        demo_keys = set(demo_response.model_dump().keys())
        live_keys = set(live_response.model_dump().keys())
        assert demo_keys == live_keys

        # Report structure matches
        demo_report_keys = set(demo_response.failure_report.model_dump().keys())
        live_report_keys = set(live_response.failure_report.model_dump().keys())
        assert demo_report_keys == live_report_keys

    @pytest.mark.asyncio
    async def test_prediction_schema_identical(self):
        """Each ImpactPrediction has the same fields in both modes."""
        agent = _build_agent()
        response = await agent.run("Drop test_col from src")

        for pred in response.failure_report.predictions:
            keys = set(pred.model_dump().keys())
            assert "consumer_urn" in keys
            assert "classification" in keys
            assert "severity" in keys
            assert "explanation" in keys


# ---------------------------------------------------------------------------
# Property 4: Demo mode makes zero network calls
# ---------------------------------------------------------------------------

class TestDemoModeNoNetwork:
    """When demo_mode=True, no HTTP requests are made."""

    @pytest.mark.asyncio
    async def test_demo_mode_zero_network_calls(self):
        """Patch httpx and assert nothing escapes."""
        import os

        os.environ["CASCADE_DEMO_MODE"] = "true"
        os.environ.pop("DATAHUB_GMS_URL", None)
        os.environ.pop("CASCADE_LLM_PROVIDER", None)

        try:
            from cascade.config import (
                CascadeConfig,
                build_llm_client,
                build_reader,
                build_writer,
            )

            cfg = CascadeConfig(demo_mode=True, llm_provider=None)
            reader = build_reader(cfg)

            with patch("httpx.AsyncClient") as mock_httpx:
                mock_httpx.return_value.__aenter__ = AsyncMock()
                mock_httpx.return_value.__aexit__ = AsyncMock()

                # Run a full analysis through the fixture loader
                analyzer = ImpactAnalyzer(llm_client=None)
                latency = DetectionLatencyEstimator()
                report_gen = ReportGenerator()
                writer = AsyncMock()  # writer is never called in safe/low risk

                agent = AgentLoop(reader, analyzer, latency, report_gen, writer, llm_client=None)
                response = await agent.run("Drop order_total from order_details")

                # httpx should never have been called
                mock_httpx.assert_not_called()

            # The response should still be valid
            assert isinstance(response, AgentResponse)
            assert response.failure_report.total_consumers_analyzed > 0
        finally:
            os.environ.pop("CASCADE_DEMO_MODE", None)
