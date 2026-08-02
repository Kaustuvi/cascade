"""Cascade MCP Server — entry point.

Exposes 5 tools via FastMCP:
- analyze (primary): natural language goal → narrative + auto-governance
- analyze_schema_change: structured input → quick impact summary
- get_impact_report: full report with detection latency
- simulate_incident: replay known outage patterns
- write_governance: write artifacts back to DataHub

Requirements: 8.1, 8.2, 8.3, 8.4, 10.3, 11.4
"""

from __future__ import annotations

from fastmcp import FastMCP

from cascade.agent import AgentLoop
from cascade.config import build_llm_client, build_reader, load_config
from cascade.core.analyzer import ConsumerContext, ImpactAnalyzer
from cascade.core.latency import DetectionLatencyEstimator
from cascade.core.parser import parse_schema_change
from cascade.core.report import ReportGenerator
from cascade.core.simulator import IncidentSimulator
from cascade.integrations.datahub_writer import DataHubWriter

# ---------------------------------------------------------------------------
# FastMCP application
# ---------------------------------------------------------------------------

mcp = FastMCP("cascade", instructions="Silent Failure Predictor for Data Schema Changes")

# ---------------------------------------------------------------------------
# Initialize components from config
# ---------------------------------------------------------------------------

config = load_config()
reader = build_reader(config)
llm_client = build_llm_client(config)
writer = DataHubWriter(gms_url=config.datahub_gms_url)
analyzer = ImpactAnalyzer(llm_client=llm_client)
latency_estimator = DetectionLatencyEstimator()
report_generator = ReportGenerator()
simulator = IncidentSimulator()
agent_loop = AgentLoop(reader, analyzer, latency_estimator, report_generator, writer, llm_client)


# ---------------------------------------------------------------------------
# Tool: analyze (primary entry point)
# ---------------------------------------------------------------------------


@mcp.tool()
async def analyze(goal: str) -> dict:
    """Primary entry point. Accepts a natural language goal, autonomously resolves
    the dataset URN, chains all analysis steps, auto-governs if risk is critical/high,
    and returns a coherent narrative.

    Args:
        goal: Natural language description of the proposed schema change
              (e.g. "what happens if I drop the unit_price column from order_items").
    """
    if not goal or not goal.strip():
        return {"error": "The 'goal' parameter must be a non-empty string describing the schema change."}

    response = await agent_loop.run(goal.strip())
    return response.model_dump()


# ---------------------------------------------------------------------------
# Tool: analyze_schema_change
# ---------------------------------------------------------------------------


@mcp.tool()
async def analyze_schema_change(
    dataset_urn: str,
    change_type: str,
    column_name: str,
    new_type: str | None = None,
    new_name: str | None = None,
) -> dict:
    """Analyze the downstream impact of a proposed schema change. Returns structured JSON
    with per-consumer impact predictions.

    Args:
        dataset_urn: DataHub URN of the source dataset being changed.
        change_type: One of: drop_column, change_type, rename, make_nullable, permission_change.
        column_name: Name of the column being changed.
        new_type: Target data type (required when change_type is 'change_type').
        new_name: New column name (required when change_type is 'rename').
    """
    try:
        change = parse_schema_change(dataset_urn, change_type, column_name, new_type, new_name)
    except ValueError as exc:
        return {"error": str(exc)}

    downstream = await reader.get_downstream_lineage(dataset_urn, max_depth=config.max_depth)
    consumers: list[ConsumerContext] = []
    for entity in downstream:
        fields = await reader.get_schema_fields(entity.urn)
        queries = await reader.get_queries(entity.urn)
        details = await reader.get_entity_details(entity.urn)
        col_refs = await reader.get_upstream_column_refs(entity.urn)
        consumers.append(ConsumerContext(entity=entity, fields=fields, queries=queries, details=details, upstream_column_refs=col_refs))

    predictions = await analyzer.analyze_all(change, consumers)

    return {
        "dataset_urn": dataset_urn,
        "change": change.model_dump(),
        "total_consumers": len(predictions),
        "predictions": [p.model_dump() for p in predictions],
    }


# ---------------------------------------------------------------------------
# Tool: get_impact_report
# ---------------------------------------------------------------------------


@mcp.tool()
async def get_impact_report(
    dataset_urn: str,
    change_type: str,
    column_name: str,
    new_type: str | None = None,
    new_name: str | None = None,
    max_depth: int = 5,
) -> dict:
    """Generate a full failure report with detection latency estimates for all
    downstream consumers.

    Args:
        dataset_urn: DataHub URN of the source dataset being changed.
        change_type: One of: drop_column, change_type, rename, make_nullable, permission_change.
        column_name: Name of the column being changed.
        new_type: Target data type (required when change_type is 'change_type').
        new_name: New column name (required when change_type is 'rename').
        max_depth: Maximum lineage traversal depth (default 5).
    """
    try:
        change = parse_schema_change(dataset_urn, change_type, column_name, new_type, new_name)
    except ValueError as exc:
        return {"error": str(exc)}

    downstream = await reader.get_downstream_lineage(dataset_urn, max_depth=max_depth)
    consumers: list[ConsumerContext] = []
    for entity in downstream:
        fields = await reader.get_schema_fields(entity.urn)
        queries = await reader.get_queries(entity.urn)
        details = await reader.get_entity_details(entity.urn)
        col_refs = await reader.get_upstream_column_refs(entity.urn)
        consumers.append(ConsumerContext(entity=entity, fields=fields, queries=queries, details=details, upstream_column_refs=col_refs))

    predictions = await analyzer.analyze_all(change, consumers)

    # Enrich with detection latency estimates
    details_map = {ctx.entity.urn: ctx.details for ctx in consumers}
    predictions = latency_estimator.estimate_all(predictions, details_map)

    report = report_generator.generate_report(change, predictions)
    return report.model_dump()


# ---------------------------------------------------------------------------
# Tool: simulate_incident
# ---------------------------------------------------------------------------


@mcp.tool()
async def simulate_incident(
    pattern: str,
    target_dataset_urn: str | None = None,
) -> dict:
    """Simulate a known outage pattern against your DataHub environment.

    Available patterns:
    - snowflake_schema_change: Backwards-incompatible column rename (Snowflake Dec 2025).
    - cloudflare_permission_change: Permission change exposing extra schema (Cloudflare Nov 2025).

    Args:
        pattern: Name of the incident pattern to simulate.
        target_dataset_urn: Optional explicit dataset URN. If not provided, a suitable
                            dataset is searched automatically.
    """
    if not pattern or not pattern.strip():
        return {"error": "The 'pattern' parameter must be a non-empty string. "
                         f"Available patterns: {list(simulator.patterns.keys())}"}

    return await simulator.simulate(pattern.strip(), reader, analyzer, target_dataset_urn)


# ---------------------------------------------------------------------------
# Tool: write_governance
# ---------------------------------------------------------------------------


@mcp.tool()
async def write_governance(
    dataset_urn: str,
    report_id: str,
    actions: list[str] | None = None,
) -> dict:
    """Write governance artifacts back to DataHub based on a previously generated
    impact analysis report.

    Args:
        dataset_urn: DataHub URN of the dataset to tag/document.
        report_id: UUID of a report previously generated by get_impact_report.
        actions: List of actions to perform. Defaults to ["tag", "document", "describe"].
                 Valid actions: "tag", "document", "describe", "glossary".
                 "glossary" attaches a `pending-schema-change` term to the dataset.
    """
    if not dataset_urn or not dataset_urn.strip():
        return {"error": "The 'dataset_urn' parameter must be a non-empty string."}
    if not report_id or not report_id.strip():
        return {"error": "The 'report_id' parameter must be a non-empty string."}

    if actions is None:
        actions = ["tag", "document", "describe"]

    # Validate action names
    valid_actions = {"tag", "document", "describe", "glossary"}
    invalid = [a for a in actions if a not in valid_actions]
    if invalid:
        return {"error": f"Invalid actions: {invalid}. Valid actions are: {sorted(valid_actions)}"}

    report = report_generator.get_report(report_id.strip())
    if report is None:
        return {"error": f"Report '{report_id}' not found. Run get_impact_report first."}

    results: dict[str, bool] = {}
    change_desc = f"Impact from report {report_id[:8]}"

    if "tag" in actions:
        results["tag"] = await writer.add_deprecation_tag(
            dataset_urn, report.schema_change.column_name, change_desc
        )
    if "document" in actions:
        results["document"] = await writer.save_report_document(dataset_urn, report)
    if "describe" in actions:
        results["describe"] = await writer.update_description(
            dataset_urn, report.summary.recommendation
        )
    if "glossary" in actions:
        results["glossary"] = await writer.add_glossary_term(
            dataset_urn, "pending-schema-change"
        )

    return {
        "dataset_urn": dataset_urn,
        "report_id": report_id,
        "actions_performed": results,
    }


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def main():
    """Run the Cascade MCP server."""
    mcp.run()


if __name__ == "__main__":
    main()
