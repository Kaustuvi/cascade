#!/usr/bin/env python3
"""Capture real Cascade runs into `examples/` as markdown.

The `examples/` folder exists so reviewers can judge output quality without
running anything. For that to be meaningful the content must come from genuine
runs, not from hand-written prose — so this script drives the real `AgentLoop`
and records whatever actually comes back, including the live DataHub URNs.

Run it with DataHub up and (ideally) an LLM key configured:

    export DATAHUB_GMS_URL=http://localhost:8080
    export CASCADE_DEMO_MODE=false
    export CASCADE_LLM_PROVIDER=groq
    export CASCADE_LLM_API_KEY=<key>
    python scripts/capture_examples.py

Name one or more scenarios to re-capture only those, which is useful when a
free-tier rate limit leaves a scenario entirely rule-based:

    python scripts/capture_examples.py rename_cust_email make_customer_id_nullable

The index is rebuilt from every capture on disk, so a partial run updates the
rows it touched and leaves the others intact.

It works in demo mode too, and labels the output accordingly, but live mode is
what makes the examples worth reading.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from cascade.agent import AgentLoop  # noqa: E402
from cascade.config import (  # noqa: E402
    build_llm_client,
    build_narrative_llm_client,
    build_reader,
    build_writer,
    load_config,
)
from cascade.core.analyzer import ImpactAnalyzer  # noqa: E402
from cascade.core.latency import DetectionLatencyEstimator  # noqa: E402
from cascade.core.parser import schema_change_to_description  # noqa: E402
from cascade.core.report import ReportGenerator  # noqa: E402

EXAMPLES_DIR = REPO_ROOT / "examples"

# Seconds to wait between scenarios when an LLM is configured.
LLM_COOLDOWN_SECONDS = 75

# (output filename stem, prompt) — mirrors the example buttons in the web UI
# and the prompt set documented in DEMO.md.
SCENARIOS: list[tuple[str, str]] = [
    ("drop_order_total", "Drop order_total from order_details"),
    ("change_order_total_type", "Change order_total to INTEGER in order_details"),
    ("make_customer_id_nullable", "Make customer_id nullable in order_details"),
    ("rename_cust_email", "Rename cust_email to customer_email in order_details"),
]

_CLASSIFICATION_ICONS = {
    "silent_corruption": "🔴",
    "assertion_failure": "🟡",
    "safe": "🟢",
}


def _enum_value(v) -> str:
    """Return the string value whether *v* is an Enum or already a string."""
    return str(getattr(v, "value", v))


def _build_agent():
    config = load_config()
    reader = build_reader(config)
    llm_client = build_llm_client(config)
    narrative_llm = build_narrative_llm_client(config)
    agent = AgentLoop(
        reader,
        ImpactAnalyzer(llm_client=llm_client),
        DetectionLatencyEstimator(),
        ReportGenerator(),
        build_writer(config),
        llm_client,
        narrative_llm_client=narrative_llm,
    )
    return agent, config


def _provenance(config) -> str:
    mode = "Demo mode (fixtures)" if config.demo_mode else "Live DataHub"
    source = "`cascade/fixtures/`" if config.demo_mode else f"`{config.datahub_gms_url}`"
    if config.llm_provider:
        reasoning = f"{config.llm_provider} / {config.llm_model or 'provider default'}"
    else:
        reasoning = "rule-based (no LLM configured)"
    captured = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    return (
        f"> Captured from a real run — **{mode}**, metadata source {source}, "
        f"impact reasoning via **{reasoning}**, {captured}.\n>\n"
        f"> Regenerate with `python scripts/capture_examples.py`.\n"
    )


def _render(goal: str, response, config) -> str:
    report = response.failure_report
    summary = report.summary
    change_desc = schema_change_to_description(report.schema_change)

    out: list[str] = []
    out.append(f"# {goal}\n")
    out.append(_provenance(config))
    out.append("")

    # --- Request ------------------------------------------------------------
    out.append("## Request\n")
    out.append("```")
    out.append(goal)
    out.append("```\n")
    out.append(f"**Parsed as:** {change_desc}")
    if response.dataset_urn_resolved:
        out.append(
            f"\n**Dataset resolved by the agent:** "
            f"`{response.dataset_urn_resolved}`"
        )
    out.append("")

    # --- Agent trace --------------------------------------------------------
    if response.steps:
        out.append("## Agent execution trace\n")
        out.append("| # | Step | Result | Tool call |")
        out.append("|---|---|---|---|")
        for s in response.steps:
            tool = f"`{s.tool_call}`" if s.tool_call else "—"
            out.append(f"| {s.step} | {s.description} | {s.result} | {tool} |")
        out.append("")

    # --- Verdict ------------------------------------------------------------
    out.append("## Verdict\n")
    out.append(f"**Overall risk: {summary.overall_risk.upper()}**\n")
    out.append(f"{summary.recommendation}\n")
    out.append("| Silent corruption | Assertion failure | Safe | Consumers analyzed |")
    out.append("|---|---|---|---|")
    out.append(
        f"| {summary.silent_corruption_count} "
        f"| {summary.assertion_failure_count} "
        f"| {summary.safe_count} "
        f"| {report.total_consumers_analyzed} |"
    )
    if summary.worst_detection_latency is not None:
        out.append(
            f"\n**Worst detection latency:** "
            f"{_enum_value(summary.worst_detection_latency)}"
        )
    out.append("")

    # --- Per-consumer detail ------------------------------------------------
    out.append("## Impact by consumer\n")
    if not report.predictions:
        out.append("_No downstream consumers found._\n")
    for p in report.predictions:
        cls = _enum_value(p.classification)
        icon = _CLASSIFICATION_ICONS.get(cls, "")
        out.append(f"### {icon} {p.consumer_name}\n")
        out.append(f"- **URN:** `{p.consumer_urn}`")
        out.append(f"- **Type:** {p.consumer_type}")
        out.append(f"- **Classification:** `{cls}` ({p.severity})")
        if p.detection_latency is not None:
            dl = p.detection_latency
            out.append(
                f"- **Detection latency:** {_enum_value(dl.category)} "
                f"(~{dl.estimated_hours}h, {dl.confidence} confidence) — "
                f"{dl.detection_mechanism}"
            )
        out.append(f"\n{p.explanation}\n")
        if p.affected_queries:
            out.append("Affected queries:\n")
            for q in p.affected_queries:
                out.append("```sql")
                out.append(q)
                out.append("```")
            out.append("")

    # --- Governance ---------------------------------------------------------
    out.append("## Autonomous governance actions\n")
    if response.governance_actions_taken:
        labels = {
            "add_deprecation_tag": "Applied the `cascade-deprecated` tag in DataHub",
            "save_report_document": "Attached the impact report to the dataset "
            "(institutional memory)",
            "update_description": "Wrote an impact warning into the dataset description",
        }
        out.append(
            "The agent decided these were warranted by the risk level and performed "
            "them without being asked:\n"
        )
        for a in response.governance_actions_taken:
            out.append(f"- {labels.get(a, a)}")
        out.append(
            f"\nReport URL written into DataHub: "
            f"`{config.cascade_public_url}/report/{report.report_id}`"
        )
    else:
        out.append(
            "None. Write-back fires only at `critical` or `high` risk — at this "
            "level the agent deliberately left DataHub untouched.\n"
        )
    out.append("")

    # --- Narrative ----------------------------------------------------------
    out.append("## Agent narrative\n")
    out.append(response.narrative)
    out.append("")

    # Machine-readable summary so the index can be rebuilt from the files on
    # disk. Without this, capturing a subset of scenarios would regenerate the
    # index with only those rows and silently drop the rest.
    out.append(
        "<!-- cascade-summary: "
        + json.dumps(
            {
                "goal": goal,
                "risk": summary.overall_risk,
                "silent": summary.silent_corruption_count,
                "assertion": summary.assertion_failure_count,
                "safe": summary.safe_count,
                "consumers": report.total_consumers_analyzed,
            }
        )
        + " -->"
    )
    out.append("")

    return "\n".join(out)


_SUMMARY_MARKER = "<!-- cascade-summary: "


def _read_summary(path: Path) -> dict | None:
    """Recover a capture's summary from the marker embedded in its markdown."""
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith(_SUMMARY_MARKER):
                payload = line[len(_SUMMARY_MARKER):].rsplit("-->", 1)[0].strip()
                return json.loads(payload)
    except Exception:
        return None
    return None


def _render_index(config, captured: list[tuple[str, str, object]]) -> str:  # noqa: ARG001
    out: list[str] = []
    out.append("# Example outputs\n")
    out.append(
        "Real Cascade runs, captured verbatim. Nothing here is hand-written — "
        "see the provenance note at the top of each file.\n"
    )
    out.append(_provenance(config))
    out.append("")
    out.append("| Example | Prompt | Risk | Silent / Assertion / Safe |")
    out.append("|---|---|---|---|")
    # Built from every capture present on disk, in the canonical scenario order,
    # so re-running a single scenario updates its row without losing the others.
    for stem, goal in SCENARIOS:
        s = _read_summary(EXAMPLES_DIR / f"{stem}.md")
        if not s:
            continue
        out.append(
            f"| [{stem}.md]({stem}.md) | {s.get('goal', goal)} "
            f"| **{str(s.get('risk', '')).upper()}** "
            f"| {s.get('silent')} / {s.get('assertion')} / {s.get('safe')} |"
        )
    out.append("")
    out.append(
        "To reproduce these, follow [DEMO.md](../DEMO.md) and run the prompts "
        "in the second column.\n"
    )
    return "\n".join(out)


def _selected_scenarios(argv: list[str]) -> list[tuple[str, str]]:
    """Filter SCENARIOS by the stems named on the command line.

    Free-tier LLM providers rate-limit partway through a full capture, leaving
    some scenarios entirely rule-based. Re-running just the affected ones after a
    cooldown is cheaper than redoing all four.
    """
    if not argv:
        return SCENARIOS
    wanted = set(argv)
    unknown = wanted - {stem for stem, _ in SCENARIOS}
    if unknown:
        print(f"Unknown scenario(s): {', '.join(sorted(unknown))}")
        print(f"Available: {', '.join(stem for stem, _ in SCENARIOS)}")
        sys.exit(2)
    return [(stem, goal) for stem, goal in SCENARIOS if stem in wanted]


async def main() -> None:
    scenarios = _selected_scenarios(sys.argv[1:])
    agent, config = _build_agent()

    if config.demo_mode:
        print(
            "WARNING: running in demo mode — examples will be generated from "
            "fixtures, not real DataHub metadata.\n"
            "         Set DATAHUB_GMS_URL and CASCADE_DEMO_MODE=false for "
            "examples worth publishing.\n"
        )

    EXAMPLES_DIR.mkdir(exist_ok=True)
    captured: list[tuple[str, str, object]] = []

    for index, (stem, goal) in enumerate(scenarios):
        if index and config.llm_provider:
            # Free tiers meter by tokens-per-minute, and one scenario burns most
            # of a minute's allowance. Pausing keeps later scenarios from
            # silently degrading to rule-based verdicts.
            print(f"  (pausing {LLM_COOLDOWN_SECONDS}s to stay inside LLM rate limits)")
            await asyncio.sleep(LLM_COOLDOWN_SECONDS)
        print(f"Running: {goal}")
        try:
            response = await agent.run(goal)
        except Exception as e:
            print(f"  FAILED: {type(e).__name__}: {e}")
            continue

        path = EXAMPLES_DIR / f"{stem}.md"
        path.write_text(_render(goal, response, config), encoding="utf-8")
        captured.append((stem, goal, response))

        s = response.failure_report.summary
        print(
            f"  {s.overall_risk.upper()}: "
            f"{s.silent_corruption_count} silent, "
            f"{s.assertion_failure_count} assertion, "
            f"{s.safe_count} safe of "
            f"{response.failure_report.total_consumers_analyzed} consumers "
            f"-> {path.name}"
        )

    if captured:
        index = EXAMPLES_DIR / "README.md"
        index.write_text(_render_index(config, captured), encoding="utf-8")
        print(f"\nWrote {len(captured)} examples plus {index.name} to {EXAMPLES_DIR}")
    else:
        print("\nNothing captured — every scenario failed. Is DataHub reachable?")
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
