# Technical Design Document

## Introduction

This document describes the technical design for Cascade — a Silent Failure Predictor for Data Schema Changes. Cascade is an MCP server that exposes AI-powered schema change impact analysis as tools, reads metadata from DataHub's MCP Server, performs semantic reasoning via an LLM, and writes governance artifacts back to DataHub via its Python SDK.

## Architecture Overview

Cascade follows a layered architecture with clear separation between the MCP tool interface, the autonomous agent loop, the core analysis engine, and the external integrations (DataHub MCP Server for reads, DataHub SDK for writes, LLM for reasoning). The primary entry point for agent use is the `analyze` tool, which drives the full pipeline autonomously. The four secondary tools remain for power-user access.

```
┌─────────────────────────────────────────────────────────────┐
│                    MCP Client (LLM)                          │
│              (Claude Desktop / Cursor / CLI)                 │
└────────────────────────┬────────────────────────────────────┘
                         │ MCP Protocol (stdio/SSE)
┌────────────────────────▼────────────────────────────────────┐
│                 Cascade MCP Server                           │
│                 (FastMCP + Python)                           │
│                                                             │
│  ┌───────────────────────────────────────────────────────┐  │
│  │                   Tool Layer                          │  │
│  │  analyze (primary)  ║  analyze_schema_change          │  │
│  │                     ║  get_impact_report              │  │
│  │                     ║  simulate_incident              │  │
│  │                     ║  write_governance               │  │
│  └──────────┬──────────╨────────────────────────────────┘  │
│             │ (primary path)                                 │
│  ┌──────────▼────────────────────────────────────────────┐  │
│  │                 Agent Loop (cascade/agent.py)         │  │
│  │  natural language → resolve URN → chain steps →      │  │
│  │  auto-govern if risk=critical/high → narrative        │  │
│  └──────────┬────────────────────────────────────────────┘  │
│             │                                                 │
│  ┌──────────▼────────────────────────────────────────────┐  │
│  │                Core Engine                            │  │
│  │  ┌──────────────┐ ┌──────────────┐ ┌──────────────┐  │  │
│  │  │ Schema       │ │ Impact       │ │ Detection    │  │  │
│  │  │ Change       │ │ Analyzer     │ │ Latency      │  │  │
│  │  │ Parser       │ │              │ │ Estimator    │  │  │
│  │  └──────────────┘ └──────────────┘ └──────────────┘  │  │
│  │  ┌──────────────┐ ┌──────────────┐ ┌──────────────┐  │  │
│  │  │ Report       │ │ Governance   │ │ Incident     │  │  │
│  │  │ Generator    │ │ Writer       │ │ Simulator    │  │  │
│  │  └──────────────┘ └──────────────┘ └──────────────┘  │  │
│  └───────────────────────┬───────────────────────────────┘  │
│                          │                                   │
│  ┌───────────────────────▼───────────────────────────────┐  │
│  │             Integration Layer                         │  │
│  │  ┌──────────────┐ ┌──────────────┐ ┌──────────────┐  │  │
│  │  │ DataHub MCP  │ │ DataHub SDK  │ │ LLM Client   │  │  │
│  │  │ Client       │ │ Writer       │ │ (reasoning)  │  │  │
│  │  │ (reads) *    │ │ (writes)     │ │              │  │  │
│  │  └──────────────┘ └──────────────┘ └──────────────┘  │  │
│  │  * replaced by Fixture_Loader when CASCADE_DEMO_MODE  │  │
│  └───────────────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────────────┘
         │                    │                    │
         ▼                    ▼                    ▼
┌──────────────┐    ┌──────────────┐    ┌──────────────┐
│ DataHub MCP  │    │ DataHub GMS  │    │ LLM API      │
│ Server  OR   │    │ (REST)       │    │ (OpenAI /    │
│ Fixtures Dir │    │ (localhost)  │    │  Anthropic / │
│ (demo mode)  │    │              │    │  Ollama) OR  │
└──────────────┘    └──────────────┘    │  rule-based  │
         │                    │         └──────────────┘
         ▼                    ▼
┌─────────────────────────────────────────┐
│  DataHub Instance (Docker) OR           │
│  cascade/fixtures/ (demo mode)          │
└─────────────────────────────────────────┘
```

## Component Design

### 1. MCP Server (Tool Layer)

**Module:** `cascade/server.py`

The entry point. Uses FastMCP to expose five tools over stdio transport: one primary agent tool (`analyze`) and four secondary power-user tools.

```python
# Primary agent tool — natural language in, narrative out
@mcp.tool()
async def analyze(
    goal: str,  # natural language: "What happens if I drop the amount column from payments?"
) -> dict:
    """Primary entry point. Accepts a natural language goal, autonomously resolves the dataset URN,
    chains all analysis steps, auto-governs if risk is critical/high, and returns a coherent narrative."""

# Secondary tools — structured inputs for power users
@mcp.tool()
async def analyze_schema_change(
    dataset_urn: str,
    change_type: str,  # "drop_column" | "change_type" | "rename" | "make_nullable" | "permission_change"
    column_name: str,
    new_type: str | None = None,  # required for change_type
    new_name: str | None = None,  # required for rename
) -> dict:
    """Analyze the downstream impact of a proposed schema change."""

@mcp.tool()
async def get_impact_report(
    dataset_urn: str,
    change_type: str,
    column_name: str,
    new_type: str | None = None,
    new_name: str | None = None,
    max_depth: int = 5,
) -> dict:
    """Generate a full failure report with detection latency estimates."""

@mcp.tool()
async def simulate_incident(
    pattern: str,  # "snowflake_schema_change" | "cloudflare_permission_change"
    target_dataset_urn: str | None = None,  # optional — auto-selects if not provided
) -> dict:
    """Simulate a known outage pattern against your DataHub environment."""

@mcp.tool()
async def write_governance(
    dataset_urn: str,
    report_id: str,  # reference to a previously generated report
    actions: list[str] = ["tag", "document", "describe"],
) -> dict:
    """Write governance artifacts back to DataHub based on impact analysis."""
```

**Design decisions:**
- `analyze` is the primary tool for agent use cases — natural language in, narrative + actions out
- The four secondary tools remain for structured/power-user access
- `analyze` delegates to the `AgentLoop` component, which internally chains all steps
- Reports are cached in-memory by `report_id` so `write_governance` can reference them without re-analysis

### 2. Schema Change Parser

**Module:** `cascade/core/parser.py`

Parses structured tool inputs into internal `SchemaChange` objects.

```python
@dataclass
class SchemaChange:
    dataset_urn: str
    change_type: ChangeType  # Enum: DROP_COLUMN, CHANGE_TYPE, RENAME, MAKE_NULLABLE, PERMISSION_CHANGE
    column_name: str
    new_type: str | None = None
    new_name: str | None = None

class ChangeType(str, Enum):
    DROP_COLUMN = "drop_column"
    CHANGE_TYPE = "change_type"
    RENAME = "rename"
    MAKE_NULLABLE = "make_nullable"
    PERMISSION_CHANGE = "permission_change"
```

**Note:** Natural language parsing is handled by the LLM client (Claude/GPT) before invoking the MCP tool. The tool interface accepts structured parameters. This keeps our MCP server deterministic and testable.

### 2a. Agent Loop (Primary Orchestrator)

**Module:** `cascade/agent.py`

The `AgentLoop` is the autonomous orchestration layer that powers the `analyze` MCP tool. It accepts a natural language goal, drives all internal steps without user involvement, and decides whether to trigger governance write-back.

```python
@dataclass
class AgentResponse:
    narrative: str           # coherent prose explaining what breaks, how silently, when detected
    failure_report: FailureReport
    governance_actions_taken: list[str]  # list of write-back actions performed automatically
    dataset_urn_resolved: str | None     # URN resolved from search (if not provided)

class AgentLoop:
    def __init__(
        self,
        reader: DataHubReader,
        analyzer: ImpactAnalyzer,
        latency_estimator: DetectionLatencyEstimator,
        report_generator: ReportGenerator,
        writer: DataHubWriter,
        llm_client: LLMClient | None = None,
    ):
        ...

    async def run(self, goal: str) -> AgentResponse:
        """
        Autonomous pipeline:
        1. Extract dataset name/context from natural language goal
        2. If no URN found in goal text, call DataHubReader.search_datasets() to resolve
        3. Extract change type and column name from goal text
        4. Parse → lineage → per-consumer analysis → latency estimation → report generation
        5. If overall_risk in ("critical", "high"): automatically call Governance_Writer
        6. Compose narrative response
        """

    def _extract_intent(self, goal: str) -> tuple[str | None, str | None, str]:
        """Parse goal text to extract: dataset_urn_or_hint, column_name, change_type.
        Uses regex + heuristics; falls back to LLM for ambiguous goals when LLM is available."""
```

**Autonomous governance decision rule:**
- `overall_risk == "critical"` → write tag + document + describe (all three actions)
- `overall_risk == "high"` → write tag + document
- `overall_risk in ("medium", "low", "safe")` → no automatic writes; mention in narrative that manual review via `write_governance` is available

**Narrative composition:**
The `AgentLoop` renders the `FailureReport` into a human-readable narrative structured as:
1. What will break (consumer names, types, classifications)
2. How silently (silence classification + explanation per consumer)
3. How long until detection (latency category + reasoning)
4. What actions were taken automatically (or what the user can do next)

### 3. DataHub MCP Client (Read Integration)

**Module:** `cascade/integrations/datahub_reader.py`

Wraps calls to DataHub's official MCP Server. Uses `httpx` to call the DataHub MCP endpoint directly (HTTP SSE transport at `http://localhost:8080/mcp`).

```python
class DataHubReader:
    def __init__(self, datahub_mcp_url: str = "http://localhost:8080/mcp"):
        ...

    async def get_downstream_lineage(self, dataset_urn: str, max_depth: int = 5) -> list[DownstreamEntity]:
        """Recursively traverse downstream lineage. Returns flat list with depth info."""

    async def get_schema_fields(self, dataset_urn: str) -> list[SchemaField]:
        """Get all fields for a dataset including types, nullability, descriptions."""

    async def get_queries(self, dataset_urn: str) -> list[DatasetQuery]:
        """Get SQL queries associated with a dataset."""

    async def get_entity_details(self, urn: str) -> EntityDetails:
        """Get full entity metadata including ownership, tags, glossary terms."""

    async def search_datasets(self, query: str, limit: int = 10) -> list[SearchResult]:
        """Search for datasets by keyword."""
```

**Data models:**

```python
@dataclass
class DownstreamEntity:
    urn: str
    name: str
    type: str  # "dataset" | "dashboard" | "mlModel" | "dataJob"
    platform: str
    depth: int  # distance from source
    owners: list[str]

@dataclass
class SchemaField:
    name: str
    type: str
    nullable: bool
    description: str | None
    glossary_terms: list[str]

@dataclass
class DatasetQuery:
    query_text: str
    query_type: str  # "select" | "insert" | "merge" | etc.
    last_run: str | None
```

**Cycle detection:** Maintains a `visited: set[str]` during recursive traversal. If a URN is already visited, skip it.

### 4. Impact Analyzer (Core Reasoning)

**Module:** `cascade/core/analyzer.py`

The heart of Cascade. Takes a `SchemaChange` + list of `DownstreamEntity` with their schemas/queries, and produces `ImpactPrediction` objects.

```python
@dataclass
class ImpactPrediction:
    consumer_urn: str
    consumer_name: str
    consumer_type: str
    classification: ImpactClassification  # Enum: SILENT_CORRUPTION, ASSERTION_FAILURE, SAFE
    severity: str  # "critical" | "high" | "medium" | "low"
    explanation: str  # natural language reasoning
    affected_queries: list[str]  # specific SQL patterns affected
    detection_latency: DetectionLatency | None

class ImpactClassification(str, Enum):
    SILENT_CORRUPTION = "silent_corruption"
    ASSERTION_FAILURE = "assertion_failure"
    SAFE = "safe"
```

**Two analysis modes:**

1. **LLM-powered mode** (default): Constructs a prompt with the schema change details, downstream consumer's schema, SQL queries, and metadata. Asks the LLM to classify impact and explain reasoning.

2. **Rule-based fallback mode** (when no LLM API key): Uses heuristic rules:
   - Column drop + column referenced in query → `SILENT_CORRUPTION` if in SELECT, `ASSERTION_FAILURE` if in WHERE/JOIN
   - Type narrowing (DECIMAL→INT, TIMESTAMP→DATE) + column in aggregation → `SILENT_CORRUPTION`
   - Column not referenced in any query → `SAFE`
   - Nullability change + column in JOIN → `SILENT_CORRUPTION`

**LLM Prompt Strategy:**

```python
ANALYSIS_PROMPT = """
You are analyzing the impact of a schema change on a downstream data consumer.

SCHEMA CHANGE:
- Dataset: {source_dataset}
- Change: {change_description}
- Column: {column_name}
- Current type: {current_type}
- New type/state: {new_type_or_state}

DOWNSTREAM CONSUMER:
- Name: {consumer_name}
- Type: {consumer_type}
- Platform: {consumer_platform}
- SQL Queries that reference the source:
{queries}

- Consumer's schema fields:
{schema_fields}

- Existing quality assertions:
{assertions}

- Glossary terms on affected columns:
{glossary_terms}

TASK: Classify the impact as one of:
- silent_corruption: The consumer will produce WRONG results without any error or alert
- assertion_failure: An existing assertion/test will catch this (loud failure)
- safe: The consumer is not affected by this change

Provide:
1. classification (one of the three above)
2. severity (critical/high/medium/low)
3. explanation (2-3 sentences explaining WHY, referencing specific SQL patterns)
4. affected_queries (list which queries are impacted)

Respond in JSON format.
"""
```

### 5. Detection Latency Estimator

**Module:** `cascade/core/latency.py`

Estimates how long a silent failure would remain undetected.

```python
@dataclass
class DetectionLatency:
    category: LatencyCategory  # IMMEDIATE, SHORT, MEDIUM, LONG
    estimated_hours: int  # numeric estimate
    confidence: str  # "high" | "medium" | "low"
    reasoning: str  # why this estimate
    detection_mechanism: str  # what would eventually catch it

class LatencyCategory(str, Enum):
    IMMEDIATE = "immediate"  # < 1 hour
    SHORT = "short"          # 1 hour - 1 day
    MEDIUM = "medium"        # 1 day - 1 week
    LONG = "long"            # > 1 week
```

**Estimation logic (heuristic-based, no LLM needed):**

| Consumer type | Has assertions? | Has active users? | Latency |
|---|---|---|---|
| Dashboard | - | Yes | SHORT (viewers notice) |
| Dashboard | - | No/Unknown | MEDIUM |
| Pipeline with assertions | Yes | - | IMMEDIATE |
| Pipeline without assertions | No | - | MEDIUM to LONG |
| ML Model | - | - | LONG (until eval cycle) |
| Any | Has freshness SLA | - | min(SLA period, other estimate) |

### 6. Report Generator

**Module:** `cascade/core/report.py`

Assembles `ImpactPrediction` objects into a structured `FailureReport`.

```python
@dataclass
class FailureReport:
    report_id: str  # UUID
    timestamp: str  # ISO 8601
    schema_change: SchemaChange
    total_consumers_analyzed: int
    summary: ReportSummary
    predictions: list[ImpactPrediction]  # sorted by severity

@dataclass
class ReportSummary:
    silent_corruption_count: int
    assertion_failure_count: int
    safe_count: int
    worst_detection_latency: LatencyCategory
    overall_risk: str  # "critical" | "high" | "medium" | "low" | "safe"
    recommendation: str  # one-line recommendation
```

Reports are cached in an in-memory dict `{report_id: FailureReport}` for `write_governance` to reference.

### 7. Governance Writer (Write Integration)

**Module:** `cascade/integrations/datahub_writer.py`

Uses the DataHub Agent Context Kit (`acryl-datahub`) to write governance artifacts back.

```python
class DataHubWriter:
    def __init__(self, gms_url: str = "http://localhost:8080"):
        ...

    async def add_deprecation_tag(self, dataset_urn: str, column_name: str, reason: str) -> bool:
        """Add a 'deprecated' tag to a column with reason in tag description."""

    async def update_description(self, dataset_urn: str, description_addition: str) -> bool:
        """Append impact warning to dataset description."""

    async def save_report_document(self, dataset_urn: str, report: FailureReport) -> bool:
        """Save the full report as a DataHub document linked to the dataset."""

    async def add_glossary_term(self, dataset_urn: str, term: str) -> bool:
        """Add a glossary term (e.g., 'pending-schema-change') to dataset."""
```

**Write operations triggered by `write_governance` tool:**
- `"tag"` → calls `add_deprecation_tag` on source column
- `"document"` → calls `save_report_document` on source dataset
- `"describe"` → calls `update_description` on all affected downstream consumers

### 8. Incident Simulator

**Module:** `cascade/core/simulator.py`

Pre-built incident patterns that can be replayed against the user's environment.

```python
INCIDENT_PATTERNS = {
    "snowflake_schema_change": IncidentPattern(
        name="Snowflake Dec 2025 — Backwards-incompatible schema change",
        description="A column rename that breaks hardcoded SQL references across multiple services",
        change_type=ChangeType.RENAME,
        target_criteria="dataset with 3+ downstream consumers and SQL queries referencing specific columns",
        expected_outcome="Multiple silent_corruption and assertion_failure predictions",
    ),
    "cloudflare_permission_change": IncidentPattern(
        name="Cloudflare Nov 2025 — Permission change exposing extra schema",
        description="A permission change causing a metadata query to return additional rows, exceeding downstream size limits",
        change_type=ChangeType.PERMISSION_CHANGE,
        target_criteria="dataset with downstream consumers that have volume-sensitive operations",
        expected_outcome="At least one silent_corruption with detection_latency > immediate",
    ),
}
```

**Simulation flow:**
1. If `target_dataset_urn` not provided, search DataHub for a dataset matching `target_criteria`
2. Construct a synthetic `SchemaChange` matching the incident pattern
3. Run it through the normal `Impact_Analyzer` pipeline
4. Return results + comparison with the known real-world outcome

### 9. LLM Client

**Module:** `cascade/integrations/llm_client.py`

Abstraction over LLM providers. Supports OpenAI, Anthropic, and Ollama.

```python
class LLMClient:
    def __init__(self, provider: str = "openai", model: str = "gpt-4o", api_key: str | None = None):
        ...

    async def analyze(self, prompt: str) -> dict:
        """Send a prompt and parse JSON response."""

    @classmethod
    def from_env(cls) -> "LLMClient":
        """Create client from environment variables (CASCADE_LLM_PROVIDER, CASCADE_LLM_MODEL, CASCADE_LLM_API_KEY)."""
```

**Provider selection logic:**
- If `CASCADE_LLM_API_KEY` is set + `CASCADE_LLM_PROVIDER=openai` → use OpenAI
- If `CASCADE_LLM_API_KEY` is set + `CASCADE_LLM_PROVIDER=anthropic` → use Anthropic
- If `CASCADE_LLM_PROVIDER=ollama` → use local Ollama (no API key needed)
- If no env vars set → fallback to rule-based mode (no LLM)

### 10. Demo Mode and Fixture Loader

**Module:** `cascade/fixtures/` (data) + `cascade/integrations/fixture_loader.py` (code)

When `CASCADE_DEMO_MODE=true`, the `DataHubReader` is replaced by a `FixtureLoader` that returns pre-recorded responses. The `LLMClient` is replaced by the rule-based fallback regardless of any LLM configuration present.

```python
class FixtureLoader:
    """Drop-in replacement for DataHubReader. Returns pre-recorded responses from JSON fixture files."""

    FIXTURE_DIR = Path(__file__).parent.parent / "fixtures"

    async def get_downstream_lineage(self, dataset_urn: str, max_depth: int = 5) -> list[DownstreamEntity]:
        return self._load("lineage", dataset_urn)

    async def get_schema_fields(self, dataset_urn: str) -> list[SchemaField]:
        return self._load("schema_fields", dataset_urn)

    async def get_queries(self, dataset_urn: str) -> list[DatasetQuery]:
        return self._load("queries", dataset_urn)

    async def get_entity_details(self, urn: str) -> EntityDetails:
        return self._load("entity_details", urn)

    async def search_datasets(self, query: str, limit: int = 10) -> list[SearchResult]:
        return self._load("search", query)

    def _load(self, category: str, key: str) -> Any:
        """Load fixture JSON. Key is normalized (URN slashes → underscores) to form a filename."""
```

**Fixture file structure:**

```
cascade/fixtures/
├── README.md           # describes each fixture scenario
├── lineage/            # one JSON file per dataset URN (filename = normalized URN)
│   ├── snowflake_ecommerce_order_items_unit_price_drop.json
│   ├── snowflake_ecommerce_orders_total_amount_type_change.json
│   ├── snowflake_ecommerce_customers_customer_id_nullable.json
│   ├── snowflake_ecommerce_products_product_sku_rename.json
│   └── snowflake_ecommerce_sessions_referrer_url_drop.json
├── schema_fields/      # one JSON file per dataset URN
├── queries/            # one JSON file per dataset URN
├── entity_details/     # one JSON file per URN
└── search/             # one JSON file per search keyword
```

**Five pre-built demo scenarios** (matching Requirement 12.3):

| Scenario | Dataset | Change | Expected outcome |
|---|---|---|---|
| 1. Cross-platform column drop | `snowflake.ecommerce.order_items` — `unit_price` column | drop_column | SILENT_CORRUPTION chain: dbt model `order_revenue_daily` → Looker revenue dashboard → PowerBI sales report (3 platforms) |
| 2. Precision loss type change | `snowflake.ecommerce.orders` — `total_amount` column | change_type DECIMAL(10,2)→INTEGER | SILENT_CORRUPTION on dbt aggregation model and Spark ML feature pipeline (precision loss) |
| 3. Make nullable JOIN key | `snowflake.ecommerce.customers` — `customer_id` | make_nullable | SILENT_CORRUPTION on Spark join job and dbt customer model (NULL JOIN behavior) |
| 4. Incident simulation (column rename) | `snowflake.ecommerce.products` — `product_sku` column | rename | Matches Snowflake outage pattern: hardcoded SQL references break across services |
| 5. Safe change (no downstream consumers) | `snowflake.ecommerce.sessions` — `referrer_url` column | drop_column | All consumers SAFE (column not referenced downstream) |

**Demo mode activation logic (in `cascade/config.py`):**

```python
@dataclass
class CascadeConfig:
    ...
    demo_mode: bool = field(default_factory=lambda: os.getenv("CASCADE_DEMO_MODE", "").lower() == "true")

def build_reader(config: CascadeConfig) -> DataHubReader | FixtureLoader:
    return FixtureLoader() if config.demo_mode else DataHubReader(config.datahub_gms_url)

def build_llm_client(config: CascadeConfig) -> LLMClient | None:
    if config.demo_mode:
        return None  # forces rule-based fallback in ImpactAnalyzer
    return LLMClient.from_env()
```

## Project Structure

```
cascade/
├── __init__.py
├── server.py              # FastMCP server entry point (5 tools: analyze + 4 secondary)
├── agent.py               # AgentLoop — autonomous orchestrator for the analyze tool
├── config.py              # Configuration (env vars, defaults, demo mode factory)
├── core/
│   ├── __init__.py
│   ├── parser.py          # SchemaChange parsing
│   ├── analyzer.py        # Semantic impact analysis (LLM + rules)
│   ├── latency.py         # Detection latency estimation
│   ├── report.py          # FailureReport generation + caching
│   └── simulator.py       # Incident pattern simulation
├── integrations/
│   ├── __init__.py
│   ├── datahub_reader.py  # DataHub MCP Server client (reads)
│   ├── datahub_writer.py  # DataHub SDK wrapper (writes)
│   ├── fixture_loader.py  # Drop-in DataHubReader replacement for demo mode
│   └── llm_client.py      # LLM provider abstraction
├── models/
│   ├── __init__.py
│   └── schemas.py         # All dataclass definitions
├── prompts/
│   ├── __init__.py
│   └── templates.py        # LLM prompt templates
└── fixtures/
    ├── README.md           # Fixture scenario descriptions
    ├── lineage/            # Pre-recorded lineage responses (JSON)
    ├── schema_fields/      # Pre-recorded schema field responses (JSON)
    ├── queries/            # Pre-recorded query responses (JSON)
    ├── entity_details/     # Pre-recorded entity metadata responses (JSON)
    └── search/             # Pre-recorded search responses (JSON)

examples/                   # Pre-generated outputs from real DataHub + LLM runs
├── column_drop_high_connectivity.md
├── type_change_revenue_pipeline.md
├── make_nullable_join_key.md
├── incident_simulation_snowflake.md
└── safe_change_unused_column.md
```

## Deployment Configuration

### Docker Compose

```yaml
version: "3.9"
services:
  # DataHub services (from official quickstart)
  datahub-gms:
    image: acryldata/datahub-gms:latest
    ports:
      - "8080:8080"
    # ... standard DataHub config

  datahub-frontend:
    image: acryldata/datahub-frontend-react:latest
    ports:
      - "9002:9002"
    # ... standard DataHub config

  # Cascade MCP Server
  cascade:
    build: .
    environment:
      - DATAHUB_GMS_URL=http://datahub-gms:8080
      - CASCADE_LLM_PROVIDER=${CASCADE_LLM_PROVIDER:-}
      - CASCADE_LLM_MODEL=${CASCADE_LLM_MODEL:-}
      - CASCADE_LLM_API_KEY=${CASCADE_LLM_API_KEY:-}
    depends_on:
      - datahub-gms
    command: python -m cascade.server
```

### Environment Variables

| Variable | Required | Default | Description |
|---|---|---|---|
| `DATAHUB_GMS_URL` | Yes | `http://localhost:8080` | DataHub GMS endpoint |
| `CASCADE_LLM_PROVIDER` | No | None (fallback mode) | `openai`, `anthropic`, or `ollama` |
| `CASCADE_LLM_MODEL` | No | Provider default | Model name (e.g., `gpt-4o`, `claude-sonnet-4-20250514`) |
| `CASCADE_LLM_API_KEY` | No | None | API key for chosen provider |
| `CASCADE_MAX_DEPTH` | No | `5` | Max lineage traversal depth |
| `CASCADE_CACHE_TTL` | No | `3600` | Report cache TTL in seconds |
| `CASCADE_DEMO_MODE` | No | `false` | Set to `true` to use fixtures instead of live DataHub + LLM |

## Data Flow

### Primary Agent Flow: `analyze` tool → AgentLoop

```
1. User invokes analyze(goal="What happens if I drop the amount column from payments?")
2. AgentLoop._extract_intent(goal) → dataset_hint="payments", column="amount", change_type="drop_column"
3. If no explicit URN: DataHubReader.search_datasets("payments") → resolve dataset_urn
4. Parser creates SchemaChange object
5. DataHubReader.get_downstream_lineage(dataset_urn, max_depth=5) → list[DownstreamEntity]
6. For each DownstreamEntity:
   a. DataHubReader.get_schema_fields(entity.urn)
   b. DataHubReader.get_queries(entity.urn)
   c. DataHubReader.get_entity_details(entity.urn)
7. ImpactAnalyzer → ImpactPrediction per consumer (LLM or rule-based)
8. DetectionLatencyEstimator → adds latency to each prediction
9. ReportGenerator assembles FailureReport, caches by report_id
10. If overall_risk in ("critical", "high"):
    → DataHubWriter writes governance artifacts automatically
11. AgentLoop composes narrative response (prose + actions taken)
12. Return AgentResponse { narrative, failure_report, governance_actions_taken }
```

### Secondary Flow: `analyze_schema_change` (structured tool)

```
1. User invokes tool with (dataset_urn, change_type, column_name, ...)
2. Parser creates SchemaChange object
3. DataHubReader.get_downstream_lineage(dataset_urn, max_depth=5)
   → Returns list of DownstreamEntity objects
4. For each DownstreamEntity:
   a. DataHubReader.get_schema_fields(entity.urn)
   b. DataHubReader.get_queries(entity.urn)
   c. DataHubReader.get_entity_details(entity.urn)
5. Analyzer constructs prompt per consumer with all metadata
6. LLMClient.analyze(prompt) → ImpactPrediction per consumer
   (or rule-based fallback if no LLM configured)
7. DetectionLatencyEstimator estimates latency per prediction
8. ReportGenerator assembles FailureReport
9. Report cached by report_id
10. Return structured JSON response
```

### Write Flow: `write_governance`

```
1. User invokes tool with (dataset_urn, report_id, actions)
2. Retrieve cached FailureReport by report_id
3. For each action in actions:
   - "tag" → DataHubWriter.add_deprecation_tag(...)
   - "document" → DataHubWriter.save_report_document(...)
   - "describe" → DataHubWriter.update_description(...)
4. Return success/failure per action
```

### Demo Mode Flow: `analyze` with `CASCADE_DEMO_MODE=true`

```
1. config.demo_mode == True → build_reader() returns FixtureLoader()
2. build_llm_client() returns None → ImpactAnalyzer uses rule-based fallback
3. All DataHub calls intercepted by FixtureLoader (reads from cascade/fixtures/)
4. No network calls made; no DataHub instance required
5. Analysis proceeds identically through AgentLoop
6. Response structure identical to production mode
```

## Testing Strategy

### Unit Tests
- Parser: round-trip property, edge cases (missing fields, invalid types)
- Latency Estimator: deterministic — test all consumer type × assertion combinations
- Report Generator: sorting, summary calculation, JSON serialization
- AgentLoop: auto-governance trigger (Property 1), narrative completeness (Property 2)
- Demo Mode: structural equivalence (Property 3), network isolation (Property 4)

### Integration Tests
- DataHub Reader: test against local DataHub with showcase-ecommerce datapack
- DataHub Writer: test tag/description/document writes, verify in DataHub UI
- Full flow: end-to-end from `analyze` tool invocation through AgentLoop to narrative response

### Demo Scenarios (for examples/ folder)
1. Column drop on a high-connectivity dataset
2. Type change (DECIMAL→INT) with revenue pipeline downstream
3. Make nullable on a JOIN key column
4. Incident simulation (Snowflake pattern)
5. Safe change (column with no downstream references)

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system — essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: AgentLoop auto-governance triggers on high risk only

*For any* `FailureReport` where `overall_risk` is `"critical"` or `"high"`, the `AgentLoop.run()` call SHALL invoke at least one `DataHubWriter` write operation. *For any* `FailureReport` where `overall_risk` is `"medium"`, `"low"`, or `"safe"`, the `AgentLoop.run()` call SHALL invoke zero `DataHubWriter` write operations.

**Validates: Requirements 11.3**

### Property 2: AgentLoop narrative completeness

*For any* valid `goal` string that resolves to an analyzable dataset and change, the `AgentResponse.narrative` returned by `AgentLoop.run()` SHALL contain all four informational elements: a break description, a silence classification, a detection latency, and a governance actions section.

**Validates: Requirements 11.5**

### Property 3: Demo mode structural equivalence

*For any* valid analysis input, the JSON structure of the response produced with `CASCADE_DEMO_MODE=true` SHALL be identical (same top-level keys and value types) to the response produced with `CASCADE_DEMO_MODE=false`, regardless of the specific values.

**Validates: Requirements 12.4**

### Property 4: Demo mode isolation — no live network calls

*For any* analysis invocation with `CASCADE_DEMO_MODE=true`, the `DataHubReader` HTTP client and the `LLMClient` SHALL each receive zero calls. All data SHALL be served from `cascade/fixtures/`.

**Validates: Requirements 12.1, 12.2**

## Requirements Traceability

| Requirement | Components | Key Design Decisions |
|---|---|---|
| Req 1: Schema Change Parsing | `parser.py`, `schemas.py` | Structured input (LLM handles natural language externally) |
| Req 2: Dependency Discovery | `datahub_reader.py` | Recursive traversal with visited-set cycle detection |
| Req 3: Semantic Impact Analysis | `analyzer.py`, `llm_client.py` | LLM prompt per consumer with full metadata context |
| Req 4: Detection Latency | `latency.py` | Heuristic-based (no LLM needed), uses consumer type + assertions |
| Req 5: Failure Report | `report.py` | Sorted by severity, cached for write-back reference |
| Req 6: Governance Write-back | `datahub_writer.py` | Separate tool invocation — user controls when to write |
| Req 7: Incident Simulation | `simulator.py` | Pre-built patterns mapped to user's DataHub datasets |
| Req 8: MCP Server | `server.py` | FastMCP, 5 tools (analyze primary + 4 secondary), stdio transport |
| Req 9: Local Execution | Docker Compose, config.py | Single command startup, env-var driven |
| Req 10: DataHub Integration | `datahub_reader.py`, `datahub_writer.py` | All reads via MCP, all writes via SDK |
| Req 11: Agent Loop | `agent.py` | Autonomous orchestration — NL goal in, narrative + auto-governance out |
| Req 12: Demo Mode | `fixture_loader.py`, `fixtures/`, `config.py` | `CASCADE_DEMO_MODE=true` replaces live integrations with pre-recorded fixtures |
