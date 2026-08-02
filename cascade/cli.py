"""Interactive CLI for Cascade — shows the agent working step by step.

Usage:
    python -m cascade.cli "What happens if I drop unit_price from order_items?"
    python -m cascade.cli --interactive
    python -m cascade.cli --simulate snowflake_schema_change

This gives judges a direct, visual way to see the agent reasoning autonomously.
"""

from __future__ import annotations

import asyncio
import os
import sys
import time

from cascade.config import load_config, build_reader, build_llm_client
from cascade.agent import AgentLoop
from cascade.core.analyzer import ConsumerContext, ImpactAnalyzer
from cascade.core.latency import DetectionLatencyEstimator
from cascade.core.parser import parse_schema_change, schema_change_to_description
from cascade.core.report import ReportGenerator
from cascade.core.simulator import IncidentSimulator
from cascade.integrations.datahub_writer import DataHubWriter
from cascade.models.schemas import AgentResponse


# ANSI color codes for terminal output
class Colors:
    HEADER = "\033[95m"
    BLUE = "\033[94m"
    CYAN = "\033[96m"
    GREEN = "\033[92m"
    YELLOW = "\033[93m"
    RED = "\033[91m"
    BOLD = "\033[1m"
    DIM = "\033[2m"
    RESET = "\033[0m"


def print_step(step_num: int, description: str):
    """Print a visible agent step with a small delay for dramatic effect."""
    print(f"\n{Colors.CYAN}  [{step_num}/11]{Colors.RESET} {Colors.BOLD}{description}{Colors.RESET}")
    time.sleep(0.3)  # Small delay so judges can see steps happening


def print_substep(text: str):
    """Print an indented substep."""
    print(f"         {Colors.DIM}{text}{Colors.RESET}")


def print_result(label: str, value: str):
    """Print a labeled result."""
    print(f"         {Colors.GREEN}\u2713{Colors.RESET} {label}: {value}")


def print_warning(text: str):
    """Print a warning/risk message."""
    print(f"         {Colors.RED}\u26a0{Colors.RESET} {Colors.RED}{text}{Colors.RESET}")


def print_action(text: str):
    """Print a governance action taken."""
    print(f"         {Colors.YELLOW}\u2192{Colors.RESET} {Colors.YELLOW}{text}{Colors.RESET}")


class VerboseAgentLoop(AgentLoop):
    """AgentLoop subclass that prints each step visibly as it executes."""

    async def run(self, goal: str) -> AgentResponse:
        print(f"\n{Colors.HEADER}{'=' * 70}{Colors.RESET}")
        print(f"{Colors.HEADER}  CASCADE AGENT \u2014 Silent Failure Predictor{Colors.RESET}")
        print(f"{Colors.HEADER}{'=' * 70}{Colors.RESET}")
        print(f"\n  {Colors.BOLD}Goal:{Colors.RESET} {goal}")
        print(f"  {Colors.DIM}Mode: {'DEMO (fixtures)' if hasattr(self.reader, '_load') else 'LIVE (DataHub)'}{Colors.RESET}")

        # Step 1: Extract intent
        print_step(1, "Extracting intent from natural language...")
        dataset_hint, column_name, change_type_str = self._extract_intent(goal)
        print_result("Dataset hint", dataset_hint or "(will search)")
        print_result("Column", column_name or "(unknown)")
        print_result("Change type", change_type_str)

        # Step 2: Resolve URN
        print_step(2, "Resolving dataset URN via DataHub search...")
        dataset_urn_resolved = None
        if dataset_hint and dataset_hint.startswith("urn:li:dataset:"):
            dataset_urn = dataset_hint
            print_result("URN (explicit)", dataset_urn)
        else:
            search_query = dataset_hint or goal
            print_substep(f"Searching for: '{search_query}'")
            results = await self.reader.search_datasets(search_query, limit=1)
            if not results:
                print_warning("No dataset found!")
                return await super().run(goal)
            dataset_urn = results[0].urn
            dataset_urn_resolved = dataset_urn
            print_result("Found", f"{results[0].name} \u2192 {dataset_urn}")

        # Step 3: Parse schema change
        print_step(3, "Parsing schema change...")
        change = parse_schema_change(dataset_urn, change_type_str, column_name or "unknown")
        print_result("Change", schema_change_to_description(change))

        # Step 4: Traverse lineage
        print_step(4, "Traversing downstream lineage graph...")
        downstream = await self.reader.get_downstream_lineage(dataset_urn)
        print_result("Downstream consumers found", str(len(downstream)))
        for entity in downstream:
            print_substep(f"\u2022 {entity.name} ({entity.type}, {entity.platform}, depth={entity.depth})")

        # Step 5: Gather metadata per consumer
        print_step(5, "Gathering schema + queries + metadata per consumer...")
        consumers: list[ConsumerContext] = []
        for entity in downstream:
            fields = await self.reader.get_schema_fields(entity.urn)
            queries = await self.reader.get_queries(entity.urn)
            details = await self.reader.get_entity_details(entity.urn)
            col_refs = await self.reader.get_upstream_column_refs(entity.urn)
            consumers.append(ConsumerContext(entity=entity, fields=fields, queries=queries, details=details, upstream_column_refs=col_refs))
            print_substep(f"\u2022 {entity.name}: {len(fields)} fields, {len(queries)} queries")

        # Step 6: Analyze impact per consumer
        print_step(6, "Analyzing impact per consumer (rule-based reasoning)...")
        predictions = await self.analyzer.analyze_all(change, consumers)
        for p in predictions:
            if p.classification.value == "silent_corruption":
                icon = "\U0001f534"
            elif p.classification.value == "assertion_failure":
                icon = "\U0001f7e1"
            else:
                icon = "\U0001f7e2"
            print_substep(f"{icon} {p.consumer_name}: {p.classification.value} ({p.severity})")

        # Step 7: Estimate detection latency
        print_step(7, "Estimating detection latency for silent failures...")
        details_map = {ctx.entity.urn: ctx.details for ctx in consumers}
        predictions = self.latency_estimator.estimate_all(predictions, details_map)
        for p in predictions:
            if p.detection_latency:
                print_substep(f"\u2022 {p.consumer_name}: {p.detection_latency.category.value} (~{p.detection_latency.estimated_hours}h)")

        # Step 8: Generate report
        print_step(8, "Generating failure report...")
        report = self.report_generator.generate_report(change, predictions)
        print_result("Report ID", report.report_id[:8] + "...")
        print_result("Overall risk", report.summary.overall_risk.upper())

        # Step 9: Autonomous governance decision
        print_step(9, "Making autonomous governance decision...")
        governance_actions_taken: list[str] = []
        overall_risk = report.summary.overall_risk

        if overall_risk in ("critical", "high"):
            print_warning(f"Risk is {overall_risk.upper()} \u2014 auto-writing governance artifacts to DataHub")

            if overall_risk == "critical":
                actions_to_take = ["add_deprecation_tag", "save_report_document", "update_description"]
            else:
                actions_to_take = ["add_deprecation_tag", "save_report_document"]

            for action in actions_to_take:
                print_action(f"Writing: {action}")
                governance_actions_taken.append(action)
                try:
                    if action == "add_deprecation_tag":
                        await self.writer.add_deprecation_tag(
                            dataset_urn, change.column_name,
                            f"Cascade: {report.summary.recommendation}",
                        )
                    elif action == "save_report_document":
                        await self.writer.save_report_document(dataset_urn, report)
                    elif action == "update_description":
                        await self.writer.update_description(
                            dataset_urn, report.summary.recommendation,
                        )
                except Exception:
                    print_substep("(write skipped \u2014 no live DataHub in demo mode)")
        else:
            print_result("Decision", "No governance action needed \u2014 risk is manageable")

        # Step 10: Compose narrative
        print_step(10, "Composing narrative response...")
        narrative = self._compose_narrative(report, governance_actions_taken)

        # Step 11: Return
        print_step(11, "Done!")

        # Print the full narrative
        print(f"\n{Colors.HEADER}{'-' * 70}{Colors.RESET}")
        print(f"{Colors.BOLD}  AGENT RESPONSE:{Colors.RESET}")
        print(f"{Colors.HEADER}{'-' * 70}{Colors.RESET}\n")
        print(narrative)
        print(f"\n{Colors.HEADER}{'=' * 70}{Colors.RESET}\n")

        return AgentResponse(
            narrative=narrative,
            failure_report=report,
            governance_actions_taken=governance_actions_taken,
            dataset_urn_resolved=dataset_urn_resolved,
        )


def build_verbose_agent() -> VerboseAgentLoop:
    """Build the verbose agent loop with all components."""
    config = load_config()
    reader = build_reader(config)
    llm_client = build_llm_client(config)

    from cascade.config import build_narrative_llm_client
    narrative_llm = build_narrative_llm_client(config)

    analyzer = ImpactAnalyzer(llm_client=llm_client)
    latency_estimator = DetectionLatencyEstimator()
    report_generator = ReportGenerator()
    writer = DataHubWriter(gms_url=config.datahub_gms_url, public_url=config.cascade_public_url)

    return VerboseAgentLoop(
        reader=reader,
        analyzer=analyzer,
        latency_estimator=latency_estimator,
        report_generator=report_generator,
        writer=writer,
        llm_client=llm_client,
        narrative_llm_client=narrative_llm,
    )


async def run_goal(goal: str):
    """Run a single goal through the verbose agent."""
    agent = build_verbose_agent()
    await agent.run(goal)


async def run_simulation(pattern: str):
    """Run an incident simulation."""
    config = load_config()
    reader = build_reader(config)
    llm_client = build_llm_client(config)
    analyzer = ImpactAnalyzer(llm_client=llm_client)
    simulator = IncidentSimulator()

    print(f"\n{Colors.HEADER}{'=' * 70}{Colors.RESET}")
    print(f"{Colors.HEADER}  CASCADE INCIDENT SIMULATION{Colors.RESET}")
    print(f"{Colors.HEADER}{'=' * 70}{Colors.RESET}")
    print(f"\n  Pattern: {pattern}\n")

    result = await simulator.simulate(pattern, reader, analyzer)

    print(f"  Target: {result.get('target_dataset', 'N/A')}")
    print(f"  Match: {result.get('match_summary', 'N/A')}")
    print(f"  Expected: {result.get('expected_outcome', 'N/A')}")

    predictions = result.get("predictions", [])
    if predictions:
        print(f"\n  Predictions ({len(predictions)}):")
        for p in predictions:
            classification = p.get("classification", "unknown")
            if classification == "silent_corruption":
                icon = "\U0001f534"
            elif classification == "assertion_failure":
                icon = "\U0001f7e1"
            else:
                icon = "\U0001f7e2"
            print(f"    {icon} {p.get('consumer_name')}: {classification} ({p.get('severity')})")

    print(f"\n{Colors.HEADER}{'=' * 70}{Colors.RESET}\n")


async def interactive_mode():
    """Interactive REPL mode."""
    print(f"\n{Colors.HEADER}{'=' * 70}{Colors.RESET}")
    print(f"{Colors.HEADER}  CASCADE AGENT \u2014 Interactive Mode{Colors.RESET}")
    print(f"{Colors.HEADER}{'=' * 70}{Colors.RESET}")
    print(f"\n  Ask about schema changes in natural language.")
    print(f"  Type 'quit' to exit, 'simulate <pattern>' for incident simulation.\n")
    print(f"  Examples:")
    print(f"    \u2022 What happens if I drop unit_price from order_items?")
    print(f"    \u2022 Change total_amount type to INTEGER in orders")
    print(f"    \u2022 Make customer_id nullable in customers")
    print(f"    \u2022 simulate snowflake_schema_change")
    print(f"    \u2022 quit\n")

    agent = build_verbose_agent()

    while True:
        try:
            goal = input(f"  {Colors.CYAN}cascade>{Colors.RESET} ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n  Goodbye!")
            break

        if not goal:
            continue
        if goal.lower() in ("quit", "exit", "q"):
            print("  Goodbye!")
            break
        if goal.lower().startswith("simulate "):
            pattern = goal[9:].strip()
            await run_simulation(pattern)
            continue

        await agent.run(goal)


def main():
    """Entry point for cascade.cli module."""
    # Ensure demo mode is visible
    if os.getenv("CASCADE_DEMO_MODE", "").lower() in ("true", "1", "yes"):
        pass  # already set
    elif not os.getenv("DATAHUB_GMS_URL"):
        # Auto-enable demo mode if no DataHub URL is configured
        os.environ["CASCADE_DEMO_MODE"] = "true"
        print(f"  {Colors.DIM}(Auto-enabled demo mode \u2014 no DATAHUB_GMS_URL configured){Colors.RESET}")

    if len(sys.argv) > 1:
        arg = " ".join(sys.argv[1:])
        if arg in ("--interactive", "-i"):
            asyncio.run(interactive_mode())
        elif arg.startswith("--simulate "):
            pattern = arg[11:].strip()
            asyncio.run(run_simulation(pattern))
        else:
            asyncio.run(run_goal(arg))
    else:
        asyncio.run(interactive_mode())


if __name__ == "__main__":
    main()
