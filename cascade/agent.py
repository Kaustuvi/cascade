"""Autonomous agent loop for Cascade.

Accepts a natural language goal, resolves the dataset URN, chains all
analysis steps, auto-governs on critical/high risk, and returns a
coherent narrative response.

Requirements: 11.1, 11.2, 11.3, 11.5
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone

from cascade.core.analyzer import ConsumerContext, ImpactAnalyzer
from cascade.core.latency import DetectionLatencyEstimator
from cascade.core.parser import parse_schema_change, schema_change_to_description
from cascade.core.report import ReportGenerator
from cascade.integrations.datahub_reader import DataHubReader
from cascade.integrations.datahub_writer import DataHubWriter
from cascade.integrations.llm_client import LLMClient
from cascade.models.schemas import (
    AgentResponse,
    AgentStep,
    ChangeType,
    FailureReport,
    ImpactClassification,
    ReportSummary,
    SchemaChange,
)


class AgentLoop:
    """Autonomous agent that drives the full Cascade analysis pipeline.

    Accepts a natural language goal describing a proposed schema change,
    resolves the dataset URN (via DataHub search if needed), performs
    impact analysis on all downstream consumers, estimates detection
    latency for silent corruption cases, generates a structured report,
    and auto-governs on critical/high risk by writing back to DataHub.

    Requirements: 11.1, 11.2, 11.3, 11.5
    """

    def __init__(
        self,
        reader: DataHubReader,
        analyzer: ImpactAnalyzer,
        latency_estimator: DetectionLatencyEstimator,
        report_generator: ReportGenerator,
        writer: DataHubWriter,
        llm_client: LLMClient | None = None,
        narrative_llm_client: LLMClient | None = None,
    ) -> None:
        self.reader = reader
        self.analyzer = analyzer
        self.latency_estimator = latency_estimator
        self.report_generator = report_generator
        self.writer = writer
        self.llm_client = llm_client
        self.narrative_llm_client = narrative_llm_client or llm_client

    async def run(self, goal: str) -> AgentResponse:
        """Full autonomous pipeline:

        1. Extract intent from natural language goal (dataset hint, column, change type)
        2. If no explicit URN, search DataHub to resolve it
        3. Parse into SchemaChange
        4. Get downstream lineage
        5. For each consumer: get schema, queries, details -> build ConsumerContext
        6. Run ImpactAnalyzer
        7. Run DetectionLatencyEstimator on predictions
        8. Generate FailureReport
        9. If overall_risk in ("critical", "high"): auto-write governance
        10. Compose narrative
        11. Return AgentResponse

        Requirements: 11.1, 11.2, 11.3, 11.5
        """
        # Step 0: Check if this is a schema change question or just conversation
        if self.narrative_llm_client:
            is_schema_change = self._looks_like_schema_change(goal)
            if not is_schema_change:
                # Handle as conversation — respond directly via LLM
                from cascade.prompts.templates import AGENT_SYSTEM_PROMPT
                conversational_response = await self.narrative_llm_client.generate_text(
                    AGENT_SYSTEM_PROMPT,
                    f'''The user said: "{goal}"

This is not a schema change analysis request. Respond as Cascade — a professional enterprise AI agent. Follow these rules:

1. If it's a greeting (hello, hi, hey): Greet them warmly, introduce yourself and your capabilities. Mention that you:
   - Predict silent downstream failures from schema changes
   - Traverse DataHub lineage graphs to find all affected consumers
   - Classify impacts as silent corruption, assertion failure, or safe
   - Estimate detection latency (how long until someone notices)
   - Automatically write governance artifacts back to DataHub when risk is critical
   
2. If they ask what you can do: List your capabilities with brief examples of questions they can ask.

3. If they ask how to use you: Give 2-3 example queries they can try right now.

4. For anything else: Be helpful, stay in character, and guide them toward schema change analysis.

Keep the response concise (3-5 sentences max for greetings, more for capability questions). Use markdown formatting. Be professional but approachable — like a senior data engineer who's happy to help.'''
                )
                # Return a minimal AgentResponse with just the narrative
                empty_report = FailureReport(
                    report_id=str(uuid.uuid4()),
                    timestamp=datetime.now(timezone.utc).isoformat(),
                    schema_change=SchemaChange(dataset_urn="none", change_type=ChangeType.DROP_COLUMN, column_name="none"),
                    total_consumers_analyzed=0,
                    summary=ReportSummary(
                        silent_corruption_count=0,
                        assertion_failure_count=0,
                        safe_count=0,
                        worst_detection_latency=None,
                        overall_risk="safe",
                        recommendation="No schema change detected in the message.",
                    ),
                    predictions=[],
                )
                return AgentResponse(
                    narrative=conversational_response,
                    failure_report=empty_report,
                    governance_actions_taken=[],
                    dataset_urn_resolved=None,
                )

        # Step 1: Extract intent from natural language goal
        dataset_hint, column_name, change_type_str = self._extract_intent(goal)
        steps: list[AgentStep] = []
        steps.append(AgentStep(step=1, action="extract_intent", description="Extracting intent from natural language", result=f"Dataset: {dataset_hint}, Column: {column_name}, Change: {change_type_str}", tool_call=None))

        # Step 2: Resolve dataset URN
        dataset_urn_resolved: str | None = None
        if dataset_hint and dataset_hint.startswith("urn:li:dataset:"):
            # Explicit URN provided
            dataset_urn = dataset_hint
        else:
            # Search DataHub to resolve dataset hint
            search_query = dataset_hint or goal
            results = await self.reader.search_datasets(search_query, limit=1)
            if not results:
                # Return a minimal response indicating no dataset found
                empty_change = SchemaChange(
                    dataset_urn="unknown",
                    change_type=ChangeType.DROP_COLUMN,
                    column_name=column_name or "unknown",
                )
                empty_report = FailureReport(
                    report_id=str(uuid.uuid4()),
                    timestamp=datetime.now(timezone.utc).isoformat(),
                    schema_change=empty_change,
                    total_consumers_analyzed=0,
                    summary=ReportSummary(
                        silent_corruption_count=0,
                        assertion_failure_count=0,
                        safe_count=0,
                        worst_detection_latency=None,
                        overall_risk="safe",
                        recommendation="Could not resolve dataset from the provided goal.",
                    ),
                    predictions=[],
                )
                return AgentResponse(
                    narrative="I could not find a matching dataset in DataHub for your request. "
                    "Please provide a more specific dataset name or a full URN.",
                    failure_report=empty_report,
                    governance_actions_taken=[],
                    dataset_urn_resolved=None,
                )
            dataset_urn = results[0].urn
            dataset_urn_resolved = dataset_urn

        steps.append(AgentStep(step=2, action="search_datasets", description="Resolving dataset URN via DataHub", result=f"Found: {dataset_urn}", tool_call="DataHub MCP → search"))

        # Step 3: Parse into SchemaChange
        try:
            # Determine new_name/new_type from intent extraction
            new_name = None
            new_type = None
            if change_type_str == "rename":
                # Try to extract "to X" from the goal
                rename_to = re.search(r'\bto\s+["\']?(\w+)["\']?', goal, re.IGNORECASE)
                new_name = rename_to.group(1) if rename_to else "new_column_name"
            elif change_type_str == "change_type":
                type_to = re.search(r'\bto\s+["\']?(\w+)["\']?', goal, re.IGNORECASE)
                new_type = type_to.group(1) if type_to else "VARCHAR"

            change = parse_schema_change(
                dataset_urn=dataset_urn,
                change_type=change_type_str,
                column_name=column_name or "unknown",
                new_name=new_name,
                new_type=new_type,
            )
        except ValueError as e:
            # If parsing still fails, fall back to drop_column
            change = parse_schema_change(
                dataset_urn=dataset_urn,
                change_type="drop_column",
                column_name=column_name or "unknown",
            )

        # Step 4: Get downstream lineage
        downstream_entities = await self.reader.get_downstream_lineage(dataset_urn)

        steps.append(AgentStep(step=3, action="get_lineage", description=f"Traversing downstream lineage", result=f"{len(downstream_entities)} consumers found", tool_call="DataHub MCP → get_lineage"))

        # Step 5: Build ConsumerContext for each downstream consumer
        consumers: list[ConsumerContext] = []
        for entity in downstream_entities:
            fields = await self.reader.get_schema_fields(entity.urn)
            queries = await self.reader.get_queries(entity.urn)
            details = await self.reader.get_entity_details(entity.urn)
            col_refs = await self.reader.get_upstream_column_refs(entity.urn)
            ctx = ConsumerContext(
                entity=entity,
                fields=fields,
                queries=queries,
                details=details,
                upstream_column_refs=col_refs,
            )
            consumers.append(ctx)

        # get_queries and column lineage are not reachable through the MCP tool
        # surface on DataHub Core, so the trace names both transports rather than
        # implying everything came from MCP.
        steps.append(AgentStep(step=4, action="get_metadata", description="Fetching schema + transformation logic per consumer", result=f"Loaded metadata for {len(consumers)} consumers", tool_call="DataHub MCP → list_schema_fields, get_entities; GraphQL → viewProperties.logic, fineGrainedLineages"))

        # Step 6: Run ImpactAnalyzer
        predictions = await self.analyzer.analyze_all(change, consumers)

        steps.append(AgentStep(step=5, action="analyze_impact", description="Semantic impact analysis (LLM-powered)" if self.llm_client else "Rule-based impact analysis", result=f"{sum(1 for p in predictions if p.classification.value == 'silent_corruption')} silent, {sum(1 for p in predictions if p.classification.value == 'assertion_failure')} assertion, {sum(1 for p in predictions if p.classification.value == 'safe')} safe", tool_call="LLM → classify per consumer" if self.llm_client else None))

        # Step 7: Run DetectionLatencyEstimator on predictions
        details_map = {
            ctx.entity.urn: ctx.details for ctx in consumers
        }
        predictions = self.latency_estimator.estimate_all(predictions, details_map)

        steps.append(AgentStep(step=6, action="estimate_latency", description="Estimating detection latency", result="Latency added to silent corruption predictions", tool_call=None))

        # Step 8: Generate FailureReport
        report = self.report_generator.generate_report(change, predictions)

        # Step 9: Auto-governance based on overall risk
        governance_actions_taken: list[str] = []
        overall_risk = report.summary.overall_risk

        if overall_risk == "critical":
            # Critical: deprecation tag + save report + update description
            deprecation_reason = (
                f"Cascade detected critical silent corruption risk: "
                f"{schema_change_to_description(change)}"
            )
            tag_ok = await self.writer.add_deprecation_tag(
                dataset_urn, change.column_name, deprecation_reason
            )
            if tag_ok:
                governance_actions_taken.append("add_deprecation_tag")

            report_ok = await self.writer.save_report_document(dataset_urn, report)
            if report_ok:
                governance_actions_taken.append("save_report_document")

            desc_ok = await self.writer.update_description(
                dataset_urn,
                f"CRITICAL: {report.summary.silent_corruption_count} consumer(s) face "
                f"silent corruption. Report: {report.report_id}",
            )
            if desc_ok:
                governance_actions_taken.append("update_description")

        elif overall_risk == "high":
            # High: deprecation tag + save report
            deprecation_reason = (
                f"Cascade detected high silent corruption risk: "
                f"{schema_change_to_description(change)}"
            )
            tag_ok = await self.writer.add_deprecation_tag(
                dataset_urn, change.column_name, deprecation_reason
            )
            if tag_ok:
                governance_actions_taken.append("add_deprecation_tag")

            report_ok = await self.writer.save_report_document(dataset_urn, report)
            if report_ok:
                governance_actions_taken.append("save_report_document")

        if governance_actions_taken:
            steps.append(AgentStep(step=7, action="write_governance", description="Auto-writing governance artifacts to DataHub", result=f"Wrote: {', '.join(governance_actions_taken)}", tool_call="DataHub MCP → add_tags, update_description; GraphQL → addLink"))
        else:
            steps.append(AgentStep(step=7, action="governance_decision", description="Governance decision", result="No automatic actions needed (risk manageable)", tool_call=None))

        # Step 10: Compose narrative (LLM-powered if available, template fallback otherwise)
        if self.narrative_llm_client:
            narrative = await self._compose_narrative_llm(report, governance_actions_taken)
        else:
            narrative = self._compose_narrative(report, governance_actions_taken)

        steps.append(AgentStep(step=8, action="compose_narrative", description="Generating conversational response", result="Narrative composed" + (" via LLM" if self.narrative_llm_client else " via template"), tool_call="LLM → generate narrative" if self.narrative_llm_client else None))

        # Step 11: Return AgentResponse
        return AgentResponse(
            narrative=narrative,
            failure_report=report,
            governance_actions_taken=governance_actions_taken,
            dataset_urn_resolved=dataset_urn_resolved,
            steps=steps,
        )

    def _extract_intent(self, goal: str) -> tuple[str | None, str | None, str]:
        """Extract dataset_hint, column_name, change_type from goal using regex.

        Patterns to detect:
        - "drop column X from Y" / "drop the X column" -> DROP_COLUMN
        - "change X type to Y" / "convert X to Y" -> CHANGE_TYPE
        - "rename X to Y" -> RENAME
        - "make X nullable" -> MAKE_NULLABLE
        - "what happens if I drop/remove/delete X" -> DROP_COLUMN

        Returns (dataset_hint, column_name, change_type_str)

        Requirements: 11.1
        """
        goal_lower = goal.lower().strip()
        dataset_hint: str | None = None
        column_name: str | None = None
        change_type_str: str = ChangeType.DROP_COLUMN.value  # default

        # Try to extract an explicit URN from the goal
        urn_match = re.search(r"(urn:li:dataset:\([^)]+\))", goal)
        if urn_match:
            dataset_hint = urn_match.group(1)

        # Pattern: "drop column X from Y" or "drop the X column from Y"
        drop_from = re.search(
            r"drop\s+(?:column\s+)?['\"]?(\w+)['\"]?\s+(?:column\s+)?from\s+['\"]?(\w[\w.]*)['\"]?",
            goal_lower,
        )
        if drop_from:
            column_name = drop_from.group(1)
            if not dataset_hint:
                dataset_hint = drop_from.group(2)
            change_type_str = ChangeType.DROP_COLUMN.value
            return (dataset_hint, column_name, change_type_str)

        # Pattern: "what happens if I/we drop/remove/delete X from Y"
        what_if_drop = re.search(
            r"(?:what\s+happens|what\s+if|impact)\s+.*?"
            r"(?:drop|remove|delete)\s+(?:column\s+)?['\"]?(\w+)['\"]?"
            r"(?:\s+(?:from|in)\s+['\"]?(\w[\w.]*)['\"]?)?",
            goal_lower,
        )
        if what_if_drop:
            column_name = what_if_drop.group(1)
            if not dataset_hint and what_if_drop.group(2):
                dataset_hint = what_if_drop.group(2)
            change_type_str = ChangeType.DROP_COLUMN.value
            return (dataset_hint, column_name, change_type_str)

        # Pattern: "rename X to Y in Z"
        rename_match = re.search(
            r"rename\s+(?:column\s+)?['\"]?(\w+)['\"]?\s+to\s+['\"]?(\w+)['\"]?"
            r"(?:\s+(?:in|from)\s+['\"]?(\w[\w.]*)['\"]?)?",
            goal_lower,
        )
        if rename_match:
            column_name = rename_match.group(1)
            if not dataset_hint and rename_match.group(3):
                dataset_hint = rename_match.group(3)
            change_type_str = ChangeType.RENAME.value
            return (dataset_hint, column_name, change_type_str)

        # Pattern: "change X type to Y" or "convert X to Y"
        change_type_match = re.search(
            r"(?:change|convert|cast)\s+(?:column\s+)?['\"]?(\w+)['\"]?\s+(?:type\s+)?to\s+['\"]?(\w+)['\"]?"
            r"(?:\s+(?:in|from)\s+['\"]?(\w[\w.]*)['\"]?)?",
            goal_lower,
        )
        if change_type_match:
            column_name = change_type_match.group(1)
            if not dataset_hint and change_type_match.group(3):
                dataset_hint = change_type_match.group(3)
            change_type_str = ChangeType.CHANGE_TYPE.value
            return (dataset_hint, column_name, change_type_str)

        # Pattern: "make X nullable" or "allow nulls in X"
        nullable_match = re.search(
            r"(?:make|allow)\s+(?:column\s+)?['\"]?(\w+)['\"]?\s+nullable"
            r"(?:\s+(?:in|from)\s+['\"]?(\w[\w.]*)['\"]?)?",
            goal_lower,
        )
        if nullable_match:
            column_name = nullable_match.group(1)
            if not dataset_hint and nullable_match.group(2):
                dataset_hint = nullable_match.group(2)
            change_type_str = ChangeType.MAKE_NULLABLE.value
            return (dataset_hint, column_name, change_type_str)

        # Pattern: simple "drop X" at start
        simple_drop = re.search(
            r"(?:drop|remove|delete)\s+(?:column\s+)?['\"]?(\w+)['\"]?"
            r"(?:\s+(?:from|in)\s+['\"]?(\w[\w.]*)['\"]?)?",
            goal_lower,
        )
        if simple_drop:
            column_name = simple_drop.group(1)
            if not dataset_hint and simple_drop.group(2):
                dataset_hint = simple_drop.group(2)
            change_type_str = ChangeType.DROP_COLUMN.value
            return (dataset_hint, column_name, change_type_str)

        return (dataset_hint, column_name, change_type_str)

    def _looks_like_schema_change(self, goal: str) -> bool:
        """Quick heuristic check: does this look like a schema change question?
        
        Returns True if the goal contains keywords related to schema changes,
        False if it looks like general conversation.
        """
        goal_lower = goal.lower()
        schema_keywords = [
            "drop", "column", "rename", "nullable", "type", "change",
            "remove", "delete", "alter", "modify", "schema", "table",
            "field", "what happens", "impact", "break", "downstream",
            "order_items", "orders", "customers", "products", "sessions",
            "unit_price", "total_amount", "customer_id", "product_sku",
            "referrer_url", "urn:li:dataset",
        ]
        return any(kw in goal_lower for kw in schema_keywords)

    async def _compose_narrative_llm(self, report: FailureReport, governance_actions_taken: list[str]) -> str:
        """Use the LLM to generate a conversational narrative from the structured report."""
        from cascade.prompts.templates import AGENT_SYSTEM_PROMPT, NARRATIVE_PROMPT

        # Build predictions detail
        predictions_detail = ""
        for p in report.predictions:
            latency_str = ""
            if p.detection_latency:
                latency_str = f" | Detection: {p.detection_latency.category.value} (~{p.detection_latency.estimated_hours}h)"
            predictions_detail += f"- {p.consumer_name} ({p.consumer_type}): {p.classification.value} ({p.severity}){latency_str}\n  Reason: {p.explanation}\n"

        # Build governance detail
        if governance_actions_taken:
            action_labels = {
                "add_deprecation_tag": "Added deprecation tag to the affected column",
                "save_report_document": "Saved the full impact report as a DataHub document",
                "update_description": "Updated dataset description with impact warning",
            }
            governance_detail = "\n".join(f"- {action_labels.get(a, a)}" for a in governance_actions_taken)
        else:
            governance_detail = "None taken (risk level does not warrant automatic governance)."

        user_prompt = NARRATIVE_PROMPT.format(
            change_description=schema_change_to_description(report.schema_change),
            total_consumers=report.total_consumers_analyzed,
            silent_count=report.summary.silent_corruption_count,
            assertion_count=report.summary.assertion_failure_count,
            safe_count=report.summary.safe_count,
            overall_risk=report.summary.overall_risk.upper(),
            worst_latency=report.summary.worst_detection_latency.value if report.summary.worst_detection_latency else "N/A",
            predictions_detail=predictions_detail or "No predictions.",
            governance_detail=governance_detail,
        )

        try:
            narrative = await self.narrative_llm_client.generate_text(AGENT_SYSTEM_PROMPT, user_prompt)
            return narrative
        except Exception:
            # Fall back to template if LLM fails
            return self._compose_narrative(report, governance_actions_taken)

    def _compose_narrative(self, report: FailureReport, governance_actions_taken: list[str]) -> str:
        """Compose a human-readable narrative focused on business impact."""
        from cascade.core.parser import schema_change_to_description
        
        change_desc = schema_change_to_description(report.schema_change)
        lines: list[str] = []
        
        # Opening summary — plain language
        risk = report.summary.overall_risk
        total = report.total_consumers_analyzed
        silent = report.summary.silent_corruption_count
        
        if risk == "critical":
            lines.append(f"🚨 **This change is dangerous.** Dropping this column will silently corrupt data in {silent} out of {total} downstream systems — and they won't know it's happening.\n")
        elif risk == "high":
            lines.append(f"⚠️ **Proceed with caution.** This change will silently affect {silent} downstream system(s). No errors will fire — the data will just be wrong.\n")
        elif risk == "medium":
            lines.append(f"⚡ **Manageable risk.** Existing data quality checks will catch the failure, but coordination is needed.\n")
        else:
            lines.append(f"✅ **This change looks safe.** No downstream consumers reference this column.\n")
        
        # What happens — storytelling style
        silent_preds = [p for p in report.predictions if p.classification.value == "silent_corruption"]
        assertion_preds = [p for p in report.predictions if p.classification.value == "assertion_failure"]
        safe_preds = [p for p in report.predictions if p.classification.value == "safe"]
        
        if silent_preds:
            lines.append("### 🔴 What will silently break\n")
            for p in silent_preds:
                lines.append(f"**{p.consumer_name}** ({p.consumer_type} on {p.consumer_type})")
                # Rewrite explanation in plain language
                lines.append(f"> {p.explanation}\n")
                if p.detection_latency:
                    dl = p.detection_latency
                    lines.append(f"_Time to notice: **{dl.category.value}** (~{dl.estimated_hours} hours) — {dl.detection_mechanism}_\n")
        
        if assertion_preds:
            lines.append("### 🟡 What will fail loudly\n")
            for p in assertion_preds:
                lines.append(f"**{p.consumer_name}** — {p.explanation}\n")
        
        if safe_preds:
            lines.append("### 🟢 Unaffected\n")
            names = [p.consumer_name for p in safe_preds]
            lines.append(f"{', '.join(names)} — no references to this column found.\n")
        
        # What the agent did about it
        if governance_actions_taken:
            lines.append("### 🤖 Actions I took automatically\n")
            action_descs = {
                "add_deprecation_tag": "Marked the column as deprecated in DataHub so others are warned",
                "save_report_document": "Saved this full analysis as a document in DataHub for future reference",
                "update_description": "Added a warning to the dataset description visible to all users",
            }
            for a in governance_actions_taken:
                desc = action_descs.get(a, a)
                lines.append(f"✓ {desc}\n")
        elif risk in ("critical", "high"):
            lines.append("\n_I attempted to write governance artifacts to DataHub but could not reach the server (demo mode)._\n")
        
        # Closing recommendation
        if risk == "critical":
            lines.append("\n---\n**Recommendation:** Do NOT proceed. Fix all affected consumers first, or accept the risk of silently corrupt data reaching dashboards and ML models.")
        elif risk == "high":
            lines.append("\n---\n**Recommendation:** Review all affected consumers before deploying. Consider adding data quality assertions to catch this class of failure.")
        
        return "\n".join(lines)
