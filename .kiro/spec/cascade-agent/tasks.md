# Implementation Plan: Cascade — Silent Failure Predictor for Data Schema Changes

## Overview

This plan implements the Cascade MCP server as a Python project using FastMCP. The implementation proceeds bottom-up: data models and configuration first, then integration clients (DataHub reader/writer, LLM client), then core engine components (parser, analyzer, latency estimator, report generator, simulator), then the Agent Loop (cascade/agent.py), then the MCP server layer, then the fixtures subsystem and demo mode, and finally Docker Compose orchestration and demo examples.

## Tasks

- [x] 1. Set up project structure, dependencies, and configuration
  - [x] 1.1 Create project skeleton with package structure and pyproject.toml
    - Create `cascade/` package directory with `__init__.py` files for `cascade/`, `cascade/core/`, `cascade/integrations/`, `cascade/models/`, `cascade/prompts/`
    - Create `pyproject.toml` with dependencies: `fastmcp`, `httpx`, `acryl-datahub`, `openai`, `anthropic`, `pydantic`, `python-dotenv`
    - Add dev dependencies: `pytest`, `pytest-asyncio`, `hypothesis`
    - Create a `README.md` with project description, setup instructions, and Apache 2.0 license reference
    - Create `LICENSE` file with Apache 2.0 text
    - _Requirements: 9.1, 9.2, 8.2_

  - [x] 1.2 Implement configuration module
    - Create `cascade/config.py` with a `CascadeConfig` dataclass reading from environment variables
    - Support: `DATAHUB_GMS_URL`, `CASCADE_LLM_PROVIDER`, `CASCADE_LLM_MODEL`, `CASCADE_LLM_API_KEY`, `CASCADE_MAX_DEPTH`, `CASCADE_CACHE_TTL`, `CASCADE_DEMO_MODE`
    - Provide sensible defaults (GMS URL `http://localhost:8080`, max depth 5, cache TTL 3600, demo_mode False)
    - Implement `build_reader()` factory: returns `FixtureLoader()` when `demo_mode=True`, otherwise `DataHubReader(gms_url)`
    - Implement `build_llm_client()` factory: returns `None` when `demo_mode=True` (forces rule-based fallback), otherwise reads env vars
    - _Requirements: 8.5, 9.4, 9.5, 12.1, 12.2_

- [ ] 2. Implement data models and schema change parsing
  - [x] 2.1 Create shared data models
    - Create `cascade/models/schemas.py` with all dataclass definitions: `SchemaChange`, `ChangeType` enum, `DownstreamEntity`, `SchemaField`, `DatasetQuery`, `ImpactPrediction`, `ImpactClassification` enum, `DetectionLatency`, `LatencyCategory` enum, `FailureReport`, `ReportSummary`
    - All models should be serializable to JSON (use `dataclasses.asdict` or Pydantic models)
    - _Requirements: 1.1, 1.2, 3.3, 4.1, 4.2, 5.1, 5.5_

  - [ ] 2.2 Implement schema change parser
    - Create `cascade/core/parser.py` with `parse_schema_change()` that validates inputs and creates a `SchemaChange` object
    - Validate that `new_type` is provided when `change_type` is `change_type`, and `new_name` is provided when `change_type` is `rename`
    - Implement `schema_change_to_description()` to format back to human-readable text
    - Return descriptive errors for invalid inputs
    - _Requirements: 1.1, 1.2, 1.4, 8.4_

  - [ ]* 2.3 Write unit tests for schema change parser
    - Test parsing for each change type (drop_column, change_type, rename, make_nullable, permission_change)
    - Test validation errors for missing required fields
    - Test round-trip: `parse(to_description(change)) == change`
    - _Requirements: 1.2, 1.4, 1.5_

- [ ] 3. Implement integration layer — DataHub reader
  - [ ] 3.1 Implement DataHub MCP client for read operations
    - Create `cascade/integrations/datahub_reader.py` with `DataHubReader` class
    - Implement `get_downstream_lineage()` with recursive traversal and cycle detection via `visited` set
    - Implement `get_schema_fields()`, `get_queries()`, `get_entity_details()`, `search_datasets()`
    - Use `httpx.AsyncClient` for HTTP calls to DataHub MCP server endpoint
    - Support configurable `max_depth` (default 5) for lineage traversal
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 10.1_

  - [ ]* 3.2 Write unit tests for DataHub reader
    - Test cycle detection with mock lineage graphs containing loops
    - Test max depth termination
    - Test empty lineage (dataset with no downstream consumers)
    - Mock httpx responses for all DataHub MCP tool calls
    - _Requirements: 2.2, 2.3_

- [ ] 4. Implement integration layer — LLM client
  - [ ] 4.1 Implement LLM client abstraction
    - Create `cascade/integrations/llm_client.py` with `LLMClient` class
    - Implement provider factory: `from_env()` classmethod to detect provider from environment
    - Implement `analyze()` method that sends prompt and parses JSON response
    - Support OpenAI (`openai` SDK), Anthropic (`anthropic` SDK), and Ollama (HTTP via httpx)
    - Return structured dict from LLM JSON response, with error handling for malformed responses
    - _Requirements: 9.4, 9.5_

  - [ ] 4.2 Implement LLM prompt templates
    - Create `cascade/prompts/templates.py` with the analysis prompt template
    - Template accepts: source dataset info, change description, consumer details, SQL queries, schema fields, assertions, glossary terms
    - Include clear output format specification (JSON with classification, severity, explanation, affected_queries)
    - _Requirements: 3.1, 3.2, 3.6_

- [ ] 5. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [ ] 6. Implement core engine — Impact Analyzer
  - [ ] 6.1 Implement semantic impact analyzer
    - Create `cascade/core/analyzer.py` with `ImpactAnalyzer` class
    - Implement `analyze_impact()` that takes a `SchemaChange` and list of downstream consumers with metadata
    - LLM-powered mode: construct prompt per consumer, call `LLMClient.analyze()`, parse into `ImpactPrediction`
    - Rule-based fallback mode: implement heuristic rules (column drop → check queries, type narrowing → check aggregations, etc.)
    - Classify each impact as exactly one of: `SILENT_CORRUPTION`, `ASSERTION_FAILURE`, `SAFE`
    - Include natural language explanation in each prediction
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 9.5_

  - [ ]* 6.2 Write unit tests for rule-based impact analyzer
    - Test: column drop + column in SELECT → SILENT_CORRUPTION
    - Test: column drop + column in WHERE/JOIN → ASSERTION_FAILURE
    - Test: column not referenced → SAFE
    - Test: type narrowing in aggregation → SILENT_CORRUPTION
    - Test: nullability change on JOIN key → SILENT_CORRUPTION
    - _Requirements: 3.3, 3.4, 3.5_

- [ ] 7. Implement core engine — Detection Latency Estimator
  - [ ] 7.1 Implement detection latency estimator
    - Create `cascade/core/latency.py` with `DetectionLatencyEstimator` class
    - Implement heuristic logic based on consumer type, assertions presence, and active users
    - Categorize into: IMMEDIATE (<1h), SHORT (1h–1d), MEDIUM (1d–1w), LONG (>1w)
    - Include confidence level (high/medium/low) based on metadata completeness
    - Factor in data freshness SLAs when available
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.5_

  - [ ]* 7.2 Write unit tests for detection latency estimator
    - Test all consumer type × assertion combinations from the design matrix
    - Test confidence level assignment based on metadata completeness
    - Test SLA factoring reduces latency estimate
    - _Requirements: 4.2, 4.3, 4.4, 4.5_

- [ ] 8. Implement core engine — Report Generator
  - [ ] 8.1 Implement failure report generator with caching
    - Create `cascade/core/report.py` with `ReportGenerator` class
    - Implement `generate_report()` that assembles `FailureReport` from predictions
    - Sort predictions by severity (silent_corruption first, then assertion_failure, then safe)
    - Calculate summary counts and worst-case detection latency
    - Generate UUID-based `report_id` and cache reports in-memory dict
    - Implement `get_report()` to retrieve cached reports by ID
    - Determine `overall_risk` and one-line `recommendation`
    - _Requirements: 5.1, 5.2, 5.3, 5.4, 5.5_

  - [ ]* 8.2 Write unit tests for report generator
    - Test sorting by severity
    - Test summary calculation (counts, worst latency)
    - Test low-risk indication when all consumers are safe
    - Test JSON serialization of complete report
    - Test cache storage and retrieval
    - _Requirements: 5.2, 5.3, 5.4, 5.5_

- [ ] 9. Implement integration layer — DataHub writer
  - [ ] 9.1 Implement DataHub Agent Context Kit writer for governance write-back
    - Create `cascade/integrations/datahub_writer.py` with `DataHubWriter` class
    - Use the DataHub Agent Context Kit (`acryl-datahub`) for all write operations
    - Implement `add_deprecation_tag()` using DataHub SDK's `add_tags`
    - Implement `update_description()` using DataHub SDK's `update_description`
    - Implement `save_report_document()` using DataHub SDK's `save_document`
    - Implement `add_glossary_term()` using DataHub SDK's `add_glossary_terms`
    - Implement retry-once logic: if a write fails, retry once; if retry fails, log error with URN and operation type
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.5, 10.2_

  - [ ]* 9.2 Write unit tests for DataHub writer
    - Test retry logic (first call fails, retry succeeds)
    - Test error logging when both attempts fail
    - Mock DataHub SDK calls
    - _Requirements: 6.5_

- [ ] 10. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [ ] 11. Implement core engine — Incident Simulator
  - [ ] 11.1 Implement incident pattern simulation
    - Create `cascade/core/simulator.py` with `IncidentSimulator` class
    - Define pre-built patterns: `snowflake_schema_change` and `cloudflare_permission_change` as `IncidentPattern` dataclass instances
    - Implement `simulate()`: search DataHub for matching dataset if none provided, construct synthetic SchemaChange, run through Impact Analyzer
    - Compare simulation results against known real-world outcome, report match percentage
    - Handle case where no suitable datasets exist (return explanation of missing characteristics)
    - _Requirements: 7.1, 7.2, 7.3, 7.4, 7.5_

  - [ ]* 11.2 Write unit tests for incident simulator
    - Test pattern selection and dataset matching logic
    - Test simulation flow with mocked DataHub reader and analyzer
    - Test handling of no-matching-dataset scenario
    - _Requirements: 7.2, 7.5_

- [ ] 12. Implement MCP server — Tool layer
  - [ ] 12.1 Implement FastMCP server with all five tools
    - Create `cascade/server.py` as the entry point using FastMCP
    - Implement primary `analyze` tool: accepts free-text natural language goal, delegates to `AgentLoop.run()`, returns narrative + governance actions taken
    - Implement `analyze_schema_change` tool: quick summary (parse → lineage → analyze → return summary)
    - Implement `get_impact_report` tool: full report (parse → lineage → analyze → latency → report → cache → return)
    - Implement `simulate_incident` tool: invoke IncidentSimulator
    - Implement `write_governance` tool: retrieve cached report, invoke DataHubWriter for requested actions
    - Validate all input parameters and return descriptive error messages for invalid inputs
    - Wire up all components using `build_reader()` and `build_llm_client()` from config.py
    - _Requirements: 8.1, 8.2, 8.3, 8.4, 10.3, 11.4_

  - [ ]* 12.2 Write integration tests for MCP server tools
    - Test `analyze` tool with mocked AgentLoop returns narrative response with all four elements
    - Test `analyze_schema_change` with mocked DataHub reader returns valid structured JSON
    - Test `get_impact_report` generates and caches report
    - Test `write_governance` references cached report and calls writer
    - Test `simulate_incident` with both patterns
    - Test invalid input parameter handling
    - _Requirements: 8.1, 8.3, 8.4, 11.4_

- [ ] 13. Implement Agent Loop — Autonomous orchestrator

  - [ ] 13.1 Implement AgentLoop in cascade/agent.py
    - Create `cascade/agent.py` with `AgentLoop` class and `AgentResponse` dataclass
    - Implement `_extract_intent(goal)`: regex + heuristic extraction of dataset_hint, column_name, change_type from natural language goal; optionally call LLM for ambiguous goals
    - Implement `run(goal)` pipeline: extract intent → search DataHub if no URN found → parse → lineage → per-consumer analysis → latency → report
    - Implement autonomous governance rule: if `overall_risk in ("critical", "high")` automatically call `DataHubWriter`; collect action names in `governance_actions_taken`
    - Implement `_compose_narrative(report, governance_actions_taken)`: render FailureReport into human-readable prose covering all four required elements (breaks, silence, latency, actions)
    - _Requirements: 11.1, 11.2, 11.3, 11.5_

  - [ ]* 13.2 Write property test for AgentLoop auto-governance trigger
    - **Property 1: AgentLoop auto-governance triggers on high risk only**
    - Generate FailureReport objects with varying overall_risk values (critical, high, medium, low, safe)
    - Verify DataHubWriter is called for critical/high and NOT called for medium/low/safe
    - **Validates: Requirements 11.3**

  - [ ]* 13.3 Write property test for AgentLoop narrative completeness
    - **Property 2: AgentLoop narrative completeness**
    - Generate valid analysis goals with mocked downstream components
    - Verify narrative always contains: break description, silence classification, detection latency, and governance actions section
    - **Validates: Requirements 11.5**

- [ ] 14. Implement fixtures subsystem and Demo Mode

  - [ ] 14.1 Create FixtureLoader integration module
    - Create `cascade/integrations/fixture_loader.py` with `FixtureLoader` class implementing the same interface as `DataHubReader`
    - Implement all five methods: `get_downstream_lineage`, `get_schema_fields`, `get_queries`, `get_entity_details`, `search_datasets`
    - Load fixture JSON files from `cascade/fixtures/{category}/{normalized_key}.json`
    - Implement key normalization (URN slashes/colons → underscores for filename safety)
    - Raise `FixtureNotFoundError` with helpful message when a fixture file is missing
    - _Requirements: 12.1_

  - [ ] 14.2 Create fixture JSON files for all five demo scenarios
    - Create `cascade/fixtures/` directory structure: `lineage/`, `schema_fields/`, `queries/`, `entity_details/`, `search/`
    - Write fixture JSON files for all five scenarios from the showcase-ecommerce datapack:
      - Scenario 1: `snowflake.ecommerce.order_items` dataset — `unit_price` column drop (SILENT_CORRUPTION chain across dbt model `order_revenue_daily` → Looker revenue dashboard → PowerBI sales report)
      - Scenario 2: `snowflake.ecommerce.orders` dataset — `total_amount` type change DECIMAL(10,2)→INTEGER (SILENT_CORRUPTION on dbt aggregation model and Spark ML feature pipeline)
      - Scenario 3: `snowflake.ecommerce.customers` dataset — `customer_id` make_nullable (SILENT_CORRUPTION on Spark join job and dbt customer model)
      - Scenario 4: `snowflake.ecommerce.products` dataset — `product_sku` rename (incident simulation matching Snowflake outage pattern)
      - Scenario 5: `snowflake.ecommerce.sessions` dataset — `referrer_url` drop (no downstream consumers reference it, all SAFE)
    - Write `cascade/fixtures/README.md` describing each scenario and its expected outcome
    - _Requirements: 12.3_

  - [ ]* 14.3 Write property test for demo mode structural equivalence
    - **Property 3: Demo mode structural equivalence**
    - For each of the five demo scenarios, run analysis in both demo mode (FixtureLoader + rule-based) and production mode (mocked DataHubReader + rule-based)
    - Verify the top-level JSON keys and value types are identical in both modes
    - **Validates: Requirements 12.4**

  - [ ]* 14.4 Write unit test for demo mode network isolation
    - **Property 4: Demo mode isolation — no live network calls**
    - Set `CASCADE_DEMO_MODE=true`, invoke analysis, assert `DataHubReader` HTTP client and `LLMClient` receive zero calls
    - **Validates: Requirements 12.1, 12.2**

- [ ] 15. Implement Docker Compose and local execution environment
  - [ ] 15.1 Create Dockerfile for Cascade
    - Create `Dockerfile` with Python 3.11+ base image
    - Install dependencies from `pyproject.toml`
    - Set entry point to `python -m cascade.server`
    - _Requirements: 9.1, 9.2_

  - [ ] 15.2 Create Docker Compose configuration
    - Create `docker-compose.yml` that starts DataHub (using official quickstart images) and Cascade together
    - Include DataHub GMS, frontend, and required backing services (MySQL/Postgres, Elasticsearch, Kafka)
    - Configure Cascade service with environment variables for DataHub connection
    - Pass through LLM env vars from host using `${VAR:-}` syntax for optional LLM config
    - Add `CASCADE_DEMO_MODE=${CASCADE_DEMO_MODE:-false}` so judges can enable demo mode without editing the file
    - Add a data-loader init container or startup script to load sample datapacks using `datahub datapack load showcase-ecommerce`
    - _Requirements: 9.1, 9.2, 9.3, 12.5_

  - [ ] 15.3 Create startup and data-loading scripts
    - Create `scripts/load_sample_data.py` to load DataHub sample datapacks on first run by invoking `datahub datapack load showcase-ecommerce` via subprocess (not via the DataHub Python SDK directly)
    - Create `scripts/wait_for_datahub.sh` to health-check DataHub before Cascade starts
    - Ensure no manual intervention required for first-time setup
    - _Requirements: 9.3, 10.4_

- [ ] 16. Create demo examples and MCP client configuration
  - [ ] 16.1 Create pre-generated example outputs and MCP client config
    - Create `examples/` directory with five pre-generated output files from real DataHub + LLM runs:
      - `examples/column_drop_high_connectivity.md` — narrative + report for Scenario 1
      - `examples/type_change_revenue_pipeline.md` — narrative + report for Scenario 2
      - `examples/make_nullable_join_key.md` — narrative + report for Scenario 3
      - `examples/incident_simulation_snowflake.md` — narrative + simulation comparison for Scenario 4
      - `examples/safe_change_unused_column.md` — narrative + report for Scenario 5
    - Create `mcp_config.json` example for Claude Desktop / Cursor integration (referencing `analyze` as the primary tool)
    - Create `.env.example` with all supported environment variables including `CASCADE_DEMO_MODE`
    - _Requirements: 9.4, 10.4, 12.5_

- [ ] 17. Final checkpoint - Ensure all tests pass and project runs end-to-end
  - Ensure all tests pass, ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional and can be skipped for faster MVP
- Each task references specific requirements for traceability
- The project uses Python throughout (FastMCP, httpx, DataHub SDK)
- Rule-based fallback mode (Requirement 9.5) is integrated into the analyzer, not a separate component
- The `analyze` MCP tool is the primary entry point for agent use; the four secondary tools remain for structured/power-user access
- The `AgentLoop` (cascade/agent.py) autonomously chains all steps and auto-governs for critical/high risk
- Demo mode (`CASCADE_DEMO_MODE=true`) replaces both the DataHub reader and LLM client with fixtures and rule-based analysis
- Fixtures are derived from the showcase-ecommerce datapack; judges can evaluate full quality via the `examples/` pre-generated outputs
- Reports are cached in-memory; no external database needed
- All reads go through DataHub MCP Server (HTTP), all writes through DataHub Python SDK (Requirement 10)

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "1.2"] },
    { "id": 1, "tasks": ["2.1"] },
    { "id": 2, "tasks": ["2.2", "3.1", "4.1", "4.2"] },
    { "id": 3, "tasks": ["2.3", "3.2", "6.1", "7.1"] },
    { "id": 4, "tasks": ["6.2", "7.2", "8.1", "9.1"] },
    { "id": 5, "tasks": ["8.2", "9.2", "11.1"] },
    { "id": 6, "tasks": ["11.2", "13.1"] },
    { "id": 7, "tasks": ["13.2", "13.3", "14.1"] },
    { "id": 8, "tasks": ["14.2"] },
    { "id": 9, "tasks": ["14.3", "14.4", "12.1"] },
    { "id": 10, "tasks": ["12.2", "15.1", "15.2", "15.3"] },
    { "id": 11, "tasks": ["16.1"] }
  ]
}
```
