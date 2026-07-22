# Cascade — Silent Failure Predictor for Data Schema Changes

[![License](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.11%2B-blue)](https://python.org)
[![MCP](https://img.shields.io/badge/protocol-MCP-green)](https://modelcontextprotocol.io)

Cascade is an AI agent that predicts *silent* downstream failures caused by schema changes. When you propose dropping a column, changing a data type, or altering permissions, Cascade uses DataHub's metadata graph to find every downstream consumer — then applies LLM-powered semantic reasoning to classify exactly how each one will break: **silent corruption**, **assertion failure**, or **safe**.

It goes beyond DataHub's existing Impact Analysis by reasoning about SQL semantics, type coercion, NULL behavior, and volume sensitivity. It writes governance artifacts back to DataHub so the next person or agent inherits the knowledge.

Built for the **"Build with DataHub: The Agent Hackathon"**.

---

## Features

- **Deep lineage traversal** — recursive downstream discovery up to configurable depth (default: 5 levels)
- **Semantic impact classification** — LLM-powered reasoning per consumer with rule-based fallback
- **Detection latency estimation** — how long will this failure go unnoticed?
- **Governance write-back** — deprecation tags, descriptions, and documents written back to DataHub
- **Incident simulation** — replay known outage patterns (Snowflake, Cloudflare) against your environment
- **MCP server** — invoke all capabilities from Claude Desktop, Cursor, or any MCP-compatible LLM client
- **Demo mode** — evaluate instantly with zero dependencies (`CASCADE_DEMO_MODE=true`)

---

## Quick Start

### Option 1: Demo mode (no DataHub or LLM required)

```bash
git clone https://github.com/cascade-agent/cascade
cd cascade
pip install -e ".[dev]"
CASCADE_DEMO_MODE=true python -m cascade.server
```

### Option 2: Full stack with Docker Compose

```bash
git clone https://github.com/cascade-agent/cascade
cd cascade
# Optional: set LLM credentials for semantic analysis
cp .env.example .env
# Edit .env with your LLM API key (or leave blank for rule-based mode)

docker compose up
```

The first run automatically loads the `showcase-ecommerce` DataHub sample datapack (~1,049 entities). DataHub UI is available at http://localhost:9002 (credentials: `datahub` / `datahub`).

### Option 3: Connect an existing DataHub instance

```bash
pip install -e ".[dev]"
export DATAHUB_GMS_URL=http://your-datahub:8080
export CASCADE_LLM_PROVIDER=openai     # or anthropic / ollama
export CASCADE_LLM_API_KEY=sk-...
python -m cascade.server
```

---

## MCP Tool Reference

Connect Cascade to Claude Desktop or Cursor using `mcp_config.json` (see `examples/`).

### `analyze` (primary — natural language in, narrative out)

```
What happens if I drop the unit_price column from the order_items table?
```

Returns a coherent narrative describing what breaks, how silently, estimated detection latency, and any governance actions taken automatically.

### `analyze_schema_change` (structured)

```json
{
  "dataset_urn": "urn:li:dataset:(urn:li:dataPlatform:snowflake,ecommerce.order_items,PROD)",
  "change_type": "drop_column",
  "column_name": "unit_price"
}
```

### `get_impact_report`

Full failure report with detection latency estimates per consumer, cached for downstream `write_governance` calls.

### `simulate_incident`

```json
{ "pattern": "snowflake_schema_change" }
```

Replays a known outage pattern against your DataHub environment.

### `write_governance`

```json
{
  "dataset_urn": "urn:li:dataset:...",
  "report_id": "<uuid from get_impact_report>",
  "actions": ["tag", "document", "describe"]
}
```

---

## Environment Variables

| Variable | Required | Default | Description |
|---|---|---|---|
| `DATAHUB_GMS_URL` | Yes | `http://localhost:8080` | DataHub GMS endpoint |
| `CASCADE_LLM_PROVIDER` | No | None (rule-based) | `openai`, `anthropic`, or `ollama` |
| `CASCADE_LLM_MODEL` | No | Provider default | e.g. `gpt-4o`, `claude-sonnet-4-20250514` |
| `CASCADE_LLM_API_KEY` | No | None | API key for chosen provider |
| `CASCADE_MAX_DEPTH` | No | `5` | Max lineage traversal depth |
| `CASCADE_CACHE_TTL` | No | `3600` | Report cache TTL in seconds |
| `CASCADE_DEMO_MODE` | No | `false` | `true` = use fixtures, no live calls needed |

See `.env.example` for a template.

---

## Demo Scenarios

Five pre-built scenarios derived from the `showcase-ecommerce` datapack:

| # | Dataset | Change | Expected Outcome |
|---|---|---|---|
| 1 | `order_items` | Drop `unit_price` | SILENT_CORRUPTION → dbt model → Looker dashboard → PowerBI report |
| 2 | `orders` | `total_amount` DECIMAL→INTEGER | SILENT_CORRUPTION (precision loss) in aggregation + ML pipeline |
| 3 | `customers` | Make `customer_id` nullable | SILENT_CORRUPTION on Spark JOIN and dbt customer model |
| 4 | `products` | Rename `product_sku` | Incident simulation — matches Snowflake outage pattern |
| 5 | `sessions` | Drop `referrer_url` | All consumers SAFE (column not referenced downstream) |

Pre-generated outputs are in `examples/`.

---

## Development

```bash
pip install -e ".[dev]"
pytest
```

---

## Architecture

```
cascade/
├── server.py          # FastMCP entry point (5 tools)
├── agent.py           # AgentLoop — autonomous orchestrator
├── config.py          # Configuration + demo mode factory
├── core/
│   ├── parser.py      # SchemaChange parsing
│   ├── analyzer.py    # Semantic impact analysis (LLM + rules)
│   ├── latency.py     # Detection latency estimation
│   ├── report.py      # FailureReport generation + caching
│   └── simulator.py   # Incident pattern simulation
├── integrations/
│   ├── datahub_reader.py   # DataHub MCP Server client (reads)
│   ├── datahub_writer.py   # DataHub SDK wrapper (writes)
│   ├── fixture_loader.py   # Demo mode drop-in replacement
│   └── llm_client.py       # LLM provider abstraction
├── models/
│   └── schemas.py     # All dataclass/Pydantic definitions
├── prompts/
│   └── templates.py   # LLM prompt templates
└── fixtures/          # Pre-recorded demo responses (JSON)
```

See `design.md` and `requirements.md` in `.kiro/spec/` for full specification.

---

## License

This project is licensed under the **Apache License 2.0**. See [LICENSE](LICENSE) for details.
