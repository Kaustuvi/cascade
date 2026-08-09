"""FastAPI backend for Cascade web UI.

Run with: python -m cascade.web
"""
import asyncio
import html
import os
import json
from pathlib import Path
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel

# Auto-enable demo mode
if not os.getenv("DATAHUB_GMS_URL"):
    os.environ["CASCADE_DEMO_MODE"] = "true"

from cascade.config import load_config, build_reader, build_writer, build_llm_client
from cascade.agent import AgentLoop
from cascade.core.analyzer import ImpactAnalyzer
from cascade.core.latency import DetectionLatencyEstimator
from cascade.core.report import ReportGenerator

app = FastAPI(title="Cascade", description="Silent Failure Predictor")

# Serve static files
STATIC_DIR = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


def build_agent():
    config = load_config()
    reader = build_reader(config)
    llm_client = build_llm_client(config)

    # Narrative LLM: always available if credentials are set (even in demo mode)
    from cascade.config import build_narrative_llm_client
    narrative_llm = build_narrative_llm_client(config)

    analyzer = ImpactAnalyzer(llm_client=llm_client)
    latency_estimator = DetectionLatencyEstimator()
    report_generator = ReportGenerator()
    writer = build_writer(config)
    return AgentLoop(reader, analyzer, latency_estimator, report_generator, writer, llm_client, narrative_llm_client=narrative_llm), config


agent, config = build_agent()


@app.on_event("startup")
async def _warm_datahub_mcp() -> None:
    """Pre-load DataHub's MCP Server so the first analysis isn't paying for it.

    ``mcp_server_datahub`` pulls in the whole DataHub SDK, which can take tens of
    seconds to import on a slow filesystem. That import is lazy, so without this
    the first live query looks frozen while it happens. Warming it in a
    background task moves the cost to startup, where nobody is waiting on it.
    """
    if config.demo_mode:
        return

    async def _warm() -> None:
        try:
            reader = agent.reader
            if hasattr(reader, "_get_client"):
                await reader._get_client()
                print("DataHub MCP Server warmed and ready")
        except Exception as e:
            # Purely an optimisation — failing here costs latency, not results.
            print(f"Could not pre-warm DataHub MCP Server: {type(e).__name__}: {e}")

    asyncio.create_task(_warm())


_RISK_COLORS = {
    "critical": "#c62828",
    "high": "#ef6c00",
    "medium": "#f9a825",
    "low": "#2e7d32",
    "safe": "#2e7d32",
}

_CLASSIFICATION_LABELS = {
    "silent_corruption": "Silent corruption",
    "assertion_failure": "Assertion failure",
    "safe": "Safe",
}


def _render_report_html(report) -> str:
    """Render a FailureReport as a complete, self-contained HTML page.

    No external assets are referenced so the page renders correctly when opened
    straight from a DataHub institutional-memory link.
    """
    from cascade.core.parser import schema_change_to_description

    esc = html.escape

    summary = report.summary
    risk = str(summary.overall_risk).lower()
    risk_color = _RISK_COLORS.get(risk, "#5c6bc0")
    change_desc = esc(schema_change_to_description(report.schema_change))

    rows = []
    for p in report.predictions:
        classification = getattr(p.classification, "value", p.classification)
        classification_label = _CLASSIFICATION_LABELS.get(
            str(classification), str(classification)
        )
        latency = p.detection_latency
        if latency is not None:
            category = getattr(latency.category, "value", latency.category)
            latency_cell = (
                f"<strong>{esc(str(category))}</strong>"
                f"<div class=\"muted\">~{latency.estimated_hours}h &middot; "
                f"{esc(latency.detection_mechanism)}</div>"
            )
        else:
            latency_cell = "<span class=\"muted\">&mdash;</span>"

        rows.append(
            "<tr>"
            f"<td><strong>{esc(p.consumer_name)}</strong>"
            f"<div class=\"muted\">{esc(p.consumer_urn)}</div></td>"
            f"<td>{esc(p.consumer_type)}</td>"
            f"<td>{esc(classification_label)}</td>"
            f"<td>{esc(p.severity)}</td>"
            f"<td>{esc(p.explanation)}</td>"
            f"<td>{latency_cell}</td>"
            "</tr>"
        )

    table_body = "".join(rows) or (
        "<tr><td colspan=\"6\" class=\"muted\">No downstream consumers analyzed.</td></tr>"
    )

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Cascade Impact Report</title>
<style>
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0; padding: 40px 24px;
    background: #f8f6f3; color: #2d2a26;
    font-family: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
    line-height: 1.55;
  }}
  .wrap {{ max-width: 1080px; margin: 0 auto; }}
  h1 {{ font-size: 22px; margin: 0 0 4px; }}
  h2 {{ font-size: 15px; text-transform: uppercase; letter-spacing: .06em;
        color: #6b655c; margin: 0 0 12px; }}
  .card {{
    background: #ffffff; border: 1px solid #e8e4de; border-radius: 10px;
    padding: 24px; margin-bottom: 20px;
  }}
  .muted {{ color: #6b655c; font-size: 12px; word-break: break-all; }}
  .badge {{
    display: inline-block; padding: 4px 12px; border-radius: 999px;
    background: {risk_color}; color: #fff; font-size: 12px;
    font-weight: 600; text-transform: uppercase; letter-spacing: .06em;
  }}
  .change {{
    background: #f8f6f3; border-left: 3px solid #5c6bc0;
    padding: 12px 16px; border-radius: 6px; margin: 12px 0;
  }}
  .counts {{ display: flex; flex-wrap: wrap; gap: 12px; margin-top: 12px; }}
  .count {{
    flex: 1 1 140px; background: #f8f6f3; border: 1px solid #e8e4de;
    border-radius: 8px; padding: 12px 16px;
  }}
  .count .n {{ font-size: 22px; font-weight: 700; }}
  .count .l {{ font-size: 12px; color: #6b655c; text-transform: uppercase;
               letter-spacing: .05em; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 14px; }}
  th {{
    text-align: left; padding: 10px 12px; border-bottom: 2px solid #e8e4de;
    font-size: 11px; text-transform: uppercase; letter-spacing: .06em; color: #6b655c;
  }}
  td {{ padding: 12px; border-bottom: 1px solid #e8e4de; vertical-align: top; }}
  tr:last-child td {{ border-bottom: none; }}
  .rec {{ font-size: 15px; margin-top: 12px; }}
  footer {{ color: #6b655c; font-size: 12px; text-align: center; }}
</style>
</head>
<body>
<div class="wrap">
  <div class="card">
    <h1>Cascade Impact Report</h1>
    <div class="muted">Report ID: {esc(report.report_id)} &middot; Generated {esc(report.timestamp)}</div>
    <div class="change"><strong>Proposed change:</strong> {change_desc}</div>
    <p><span class="badge">{esc(risk)} risk</span></p>
    <p class="rec">{esc(summary.recommendation)}</p>
    <div class="counts">
      <div class="count"><div class="n">{summary.silent_corruption_count}</div><div class="l">Silent</div></div>
      <div class="count"><div class="n">{summary.assertion_failure_count}</div><div class="l">Assertion</div></div>
      <div class="count"><div class="n">{summary.safe_count}</div><div class="l">Safe</div></div>
      <div class="count"><div class="n">{report.total_consumers_analyzed}</div><div class="l">Consumers analyzed</div></div>
    </div>
  </div>
  <div class="card">
    <h2>Predicted impact per consumer</h2>
    <table>
      <thead>
        <tr>
          <th>Consumer</th><th>Type</th><th>Classification</th>
          <th>Severity</th><th>Explanation</th><th>Detection latency</th>
        </tr>
      </thead>
      <tbody>{table_body}</tbody>
    </table>
  </div>
  <footer>Generated by Cascade &middot; reports persist in <code>.cascade_reports/</code></footer>
</div>
</body>
</html>"""


class AnalyzeRequest(BaseModel):
    goal: str


class SetModeRequest(BaseModel):
    demo_mode: bool
    gms_url: str | None = None


@app.get("/", response_class=HTMLResponse)
async def index():
    html_path = STATIC_DIR / "index.html"
    return HTMLResponse(content=html_path.read_text(encoding="utf-8"))


@app.post("/api/analyze")
async def analyze(req: AnalyzeRequest):
    response = await agent.run(req.goal)
    return JSONResponse(content=response.model_dump())


@app.get("/api/health")
async def health():
    return {"status": "ok", "demo_mode": config.demo_mode, "gms_url": config.datahub_gms_url}


@app.get("/report/{report_id}", response_class=HTMLResponse)
async def view_report(report_id: str):
    """Render a stored impact report as a standalone HTML page.

    DataHub institutional-memory links point here, so the link a data engineer
    clicks in DataHub resolves to the actual analysis.
    """
    report = agent.report_generator.get_report(report_id)
    if report is None:
        return HTMLResponse(
            content=(
                "<!doctype html><html><body style=\"font-family:system-ui;padding:40px\">"
                "<h2>Report not found</h2>"
                f"<p>No cached report with id <code>{html.escape(report_id)}</code>.</p>"
                "<p>Check that the <code>.cascade_reports/</code> directory hasn't been "
                "moved or deleted. If it has, re-run the analysis to regenerate it.</p>"
                "</body></html>"
            ),
            status_code=404,
        )
    return HTMLResponse(content=_render_report_html(report))


@app.post("/api/set-mode")
async def set_mode(req: SetModeRequest):
    """Toggle between demo and live mode at runtime."""
    global agent, config

    if req.demo_mode:
        os.environ["CASCADE_DEMO_MODE"] = "true"
        os.environ.pop("DATAHUB_GMS_URL", None)
    else:
        os.environ["CASCADE_DEMO_MODE"] = "false"
        if req.gms_url:
            os.environ["DATAHUB_GMS_URL"] = req.gms_url

    # Rebuild agent with new config
    agent, config = build_agent()
    return {"status": "ok", "demo_mode": config.demo_mode, "gms_url": config.datahub_gms_url}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("cascade.web:app", host="0.0.0.0", port=8501, reload=False)
