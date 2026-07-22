# Requirements Document

## Introduction

Cascade is a Silent Failure Predictor for Data Schema Changes, built as an AI agent for the "Build with DataHub: The Agent Hackathon." When someone proposes a schema change (dropping a column, changing a data type, altering permissions), Cascade uses DataHub's metadata graph to discover all downstream dependencies, then applies LLM-powered semantic reasoning to predict HOW each dependency will react — classifying failures as silent corruption, assertion failures, or safe. Cascade goes beyond DataHub's existing Impact Analysis by reasoning about SQL semantics, type coercion, NULL behavior, and volume sensitivity. It writes governance artifacts back to DataHub so the next person or agent inherits the knowledge.

## Glossary

- **Cascade_Agent**: The AI agent system that predicts silent data failures caused by schema changes
- **Agent_Loop**: The autonomous orchestration component (`cascade/agent.py`) that accepts a natural language goal and drives the full analysis pipeline end-to-end without step-by-step user guidance
- **Demo_Mode**: An operating mode activated by `CASCADE_DEMO_MODE=true` that substitutes live DataHub calls and LLM calls with pre-recorded fixture responses, enabling zero-dependency evaluation
- **Impact_Analyzer**: The component that performs semantic analysis of schema changes against downstream SQL queries and transformations
- **Detection_Latency_Estimator**: The component that estimates how long a predicted failure would remain undetected
- **Governance_Writer**: The component that writes deprecation tags, governance proposals, quality assertions, and documentation back to DataHub
- **Incident_Simulator**: The component that replays known outage patterns against a user's DataHub environment
- **MCP_Server**: The Model Context Protocol server exposing Cascade's capabilities as tools for LLM clients
- **Schema_Change**: A proposed modification to a dataset's structure including column drops, type changes, permission changes, or renaming
- **Impact_Classification**: A categorization of predicted downstream failure as one of: silent_corruption, assertion_failure, or safe
- **Detection_Latency**: The estimated time between when a silent failure begins and when it is first noticed by a human or automated system
- **DataHub_MCP_Server**: DataHub's official MCP Server providing read tools (get_lineage, list_schema_fields, get_dataset_queries, get_entities, search)
- **DataHub_SDK**: The DataHub Agent Context Kit (`acryl-datahub` package) used for write operations (add_tags, update_description, save_document, add_glossary_terms)
- **Downstream_Consumer**: Any dataset, dashboard, ML model, or pipeline that reads from or depends on the changed dataset
- **Lineage_Graph**: DataHub's metadata graph representing data flow relationships between datasets
- **Failure_Report**: A structured output containing all predicted impacts, their classifications, detection latencies, and recommended actions

## Requirements

### Requirement 1: Schema Change Input Parsing

**User Story:** As a data engineer, I want to describe a proposed schema change in natural language or structured format, so that Cascade can analyze its downstream impact.

#### Acceptance Criteria

1. WHEN a schema change description is provided as natural language text, THE Impact_Analyzer SHALL parse the description into a structured Schema_Change object containing the target dataset URN, change type, and affected fields
2. WHEN a schema change description specifies a column drop, type change, rename, or permission change, THE Impact_Analyzer SHALL identify the specific change type and affected field names
3. IF a schema change description references a dataset that does not exist in DataHub, THEN THE Impact_Analyzer SHALL return an error indicating the dataset was not found along with the searched URN
4. THE Impact_Analyzer SHALL format parsed Schema_Change objects back into human-readable descriptions for confirmation
5. FOR ALL valid Schema_Change objects, parsing the human-readable description back into a Schema_Change object SHALL produce an equivalent object (round-trip property)

### Requirement 2: Downstream Dependency Discovery

**User Story:** As a data engineer, I want Cascade to find all downstream consumers of a dataset, so that I can understand the full blast radius of my change.

#### Acceptance Criteria

1. WHEN a Schema_Change is provided, THE Impact_Analyzer SHALL query the DataHub_MCP_Server's get_lineage tool to retrieve all downstream datasets, dashboards, and ML models
2. THE Impact_Analyzer SHALL traverse the Lineage_Graph recursively up to a configurable maximum depth (default: 5 levels)
3. WHEN the Lineage_Graph contains cycles, THE Impact_Analyzer SHALL detect the cycle and terminate traversal for that path without entering an infinite loop
4. THE Impact_Analyzer SHALL retrieve schema field metadata for each discovered Downstream_Consumer using the DataHub_MCP_Server's list_schema_fields tool
5. WHEN downstream queries exist for a Downstream_Consumer, THE Impact_Analyzer SHALL retrieve them using the DataHub_MCP_Server's get_dataset_queries tool

### Requirement 3: Semantic Impact Analysis

**User Story:** As a data engineer, I want Cascade to reason about HOW each downstream consumer will break (not just that it's connected), so that I can prioritize which failures to address.

#### Acceptance Criteria

1. WHEN a column drop is proposed, THE Impact_Analyzer SHALL examine each Downstream_Consumer's SQL queries to determine if the dropped column is referenced directly, used in joins, used in aggregations, or not referenced
2. WHEN a data type change is proposed, THE Impact_Analyzer SHALL reason about type coercion behavior (implicit casting, precision loss, NULL introduction) for each Downstream_Consumer's query patterns
3. THE Impact_Analyzer SHALL classify each predicted impact into exactly one Impact_Classification: silent_corruption, assertion_failure, or safe
4. WHEN a column is referenced in a WHERE clause or JOIN condition of a Downstream_Consumer, THE Impact_Analyzer SHALL classify a type change as silent_corruption if the coercion could change filter behavior without raising an error
5. WHEN a column is not referenced by any query in a Downstream_Consumer, THE Impact_Analyzer SHALL classify the impact as safe for that consumer
6. THE Impact_Analyzer SHALL provide a natural language explanation for each Impact_Classification describing the reasoning chain

### Requirement 4: Detection Latency Estimation

**User Story:** As a data platform owner, I want to know how long each predicted failure would go undetected, so that I can assess the urgency of each risk.

#### Acceptance Criteria

1. WHEN an Impact_Classification of silent_corruption is predicted, THE Detection_Latency_Estimator SHALL estimate the Detection_Latency based on the Downstream_Consumer's monitoring configuration, data freshness SLAs, and query patterns
2. THE Detection_Latency_Estimator SHALL categorize Detection_Latency into one of: immediate (less than 1 hour), short (1 hour to 1 day), medium (1 day to 1 week), or long (greater than 1 week)
3. WHEN a Downstream_Consumer has data quality assertions configured in DataHub, THE Detection_Latency_Estimator SHALL factor those assertions into the latency estimate and reduce the estimate accordingly
4. WHEN a Downstream_Consumer is a dashboard with active viewers, THE Detection_Latency_Estimator SHALL estimate shorter Detection_Latency than for batch pipelines with no alerting
5. THE Detection_Latency_Estimator SHALL include confidence level (high, medium, low) for each estimate based on the available metadata completeness

### Requirement 5: Failure Report Generation

**User Story:** As a data engineer, I want a comprehensive report of all predicted impacts, so that I can make an informed decision about whether to proceed with the schema change.

#### Acceptance Criteria

1. THE Impact_Analyzer SHALL produce a Failure_Report containing: the original Schema_Change, total number of downstream consumers analyzed, and a list of per-consumer impact predictions
2. WHEN generating a Failure_Report, THE Impact_Analyzer SHALL sort predictions by severity (silent_corruption first, then assertion_failure, then safe)
3. THE Impact_Analyzer SHALL include a summary section in the Failure_Report with counts per Impact_Classification and the worst-case Detection_Latency
4. WHEN all downstream consumers are classified as safe, THE Impact_Analyzer SHALL indicate the schema change is low-risk in the Failure_Report summary
5. THE Impact_Analyzer SHALL format the Failure_Report as structured JSON that can be parsed programmatically by other tools

### Requirement 6: Governance Write-back

**User Story:** As a data governance lead, I want Cascade to write its findings back to DataHub, so that the next person or agent who looks at these datasets inherits the knowledge.

#### Acceptance Criteria

1. WHEN a Failure_Report identifies silent_corruption risks, THE Governance_Writer SHALL add a deprecation tag to the affected source field in DataHub using the DataHub_SDK's add_tags function
2. WHEN a Failure_Report is generated, THE Governance_Writer SHALL update the dataset description in DataHub with a summary of predicted impacts using the DataHub_SDK's update_description function
3. THE Governance_Writer SHALL save the full Failure_Report as a DataHub document attached to the source dataset using the DataHub_SDK's save_document function
4. WHEN a schema change affects datasets with glossary terms, THE Governance_Writer SHALL add relevant glossary terms to downstream consumers that lack them using the DataHub_SDK's add_glossary_terms function
5. IF the DataHub_SDK write operation fails, THEN THE Governance_Writer SHALL retry the operation once and log the error with the dataset URN and operation type if the retry also fails

### Requirement 7: Incident Pattern Simulation

**User Story:** As a data platform owner, I want to simulate known outage patterns against my environment, so that I can validate Cascade's detection capabilities and understand my exposure to similar failures.

#### Acceptance Criteria

1. THE Incident_Simulator SHALL include at least two pre-built incident patterns: a Snowflake-style schema change outage and a Cloudflare-style permission change outage
2. WHEN an incident pattern is selected, THE Incident_Simulator SHALL map the pattern's abstract change type to concrete datasets in the user's DataHub environment using the DataHub_MCP_Server's search tool
3. WHEN a simulation is executed, THE Incident_Simulator SHALL invoke the Impact_Analyzer with the simulated Schema_Change and report what Cascade would have predicted
4. THE Incident_Simulator SHALL compare the simulation results against the known real-world outcome of the incident and report the match percentage
5. WHEN no suitable datasets exist in the user's DataHub environment for a given incident pattern, THE Incident_Simulator SHALL report that the simulation cannot be run and explain which dataset characteristics are missing

### Requirement 8: MCP Server Architecture

**User Story:** As a developer using an LLM client (Claude Desktop, Cursor, or a custom agent), I want to invoke Cascade's capabilities as MCP tools, so that I can integrate schema change analysis into my existing workflow.

#### Acceptance Criteria

1. THE MCP_Server SHALL expose the following tools: analyze_schema_change, get_impact_report, simulate_incident, and write_governance
2. THE MCP_Server SHALL be built using the Python FastMCP library and conform to the Model Context Protocol specification
3. WHEN an MCP tool is invoked with valid parameters, THE MCP_Server SHALL return a structured JSON response within 60 seconds for environments with fewer than 500 downstream consumers
4. THE MCP_Server SHALL validate all tool input parameters and return descriptive error messages for invalid inputs
5. THE MCP_Server SHALL operate without requiring any cloud service credentials beyond an optional LLM API key and the local DataHub instance connection

### Requirement 9: Local Execution Environment

**User Story:** As a hackathon judge, I want to run Cascade entirely locally using Docker and Python, so that I can evaluate the submission without cloud dependencies.

#### Acceptance Criteria

1. THE Cascade_Agent SHALL run against a DataHub Docker Quickstart instance with official sample datapacks (showcase-ecommerce, nyc-taxi, or healthcare)
2. THE Cascade_Agent SHALL provide a Docker Compose configuration that starts both DataHub and Cascade with a single command
3. WHEN started for the first time, THE Cascade_Agent SHALL load sample data using the `datahub datapack load showcase-ecommerce` command automatically on first run and configure the DataHub connection without manual intervention
4. THE Cascade_Agent SHALL function with any MCP-compatible LLM client without requiring a specific LLM provider
5. IF no LLM API key is configured, THEN THE Cascade_Agent SHALL provide a fallback mode using rule-based heuristics for impact classification instead of LLM-powered semantic reasoning

### Requirement 10: DataHub Integration Depth

**User Story:** As a hackathon judge evaluating "Use of DataHub," I want to see deep two-way integration with DataHub's metadata graph, so that I can assess the submission's sophistication.

#### Acceptance Criteria

1. THE Cascade_Agent SHALL use the DataHub_MCP_Server for all read operations: get_lineage for dependency traversal, list_schema_fields for schema metadata, get_dataset_queries for SQL query retrieval, get_entities for entity metadata, and search for dataset discovery
2. THE Cascade_Agent SHALL use the DataHub Agent Context Kit for all write operations: add_tags for deprecation tagging, update_description for documentation, save_document for report persistence, and add_glossary_terms for governance enrichment
3. THE Cascade_Agent SHALL demonstrate read-then-write patterns where governance writes are informed by lineage reads in a single analysis flow
4. WHEN the DataHub instance contains the showcase-ecommerce datapack with 1,049 entities, THE Cascade_Agent SHALL successfully discover and analyze lineage across at least 3 levels of depth

### Requirement 11: Agent Loop — Autonomous Multi-Step Reasoning and Action

**User Story:** As a data engineer, I want to give Cascade a natural language goal and have it autonomously drive the full analysis and governance flow, so that I do not need to invoke each tool step by step.

#### Acceptance Criteria

1. WHEN a natural language goal is provided to the Agent_Loop without an explicit dataset URN, THE Agent_Loop SHALL autonomously resolve the target dataset URN by issuing a search query to the DataHub_MCP_Server
2. WHEN a natural language goal is provided, THE Agent_Loop SHALL chain all internal steps — parse, lineage traversal, per-consumer analysis, latency estimation, and report generation — and return a coherent narrative response without requiring further user input
3. WHEN the generated Failure_Report has an overall_risk of "critical" or "high", THE Agent_Loop SHALL automatically invoke the Governance_Writer to write governance artifacts back to DataHub without prompting the user
4. THE MCP_Server SHALL expose an "analyze" tool as the primary entry point that accepts a free-text natural language goal and returns a narrative response describing what will break, how silently, estimated detection latency, and any governance actions taken
5. WHEN the "analyze" tool returns a response, THE Agent_Loop SHALL include all four informational elements in the narrative: a description of which consumers will break, the silence classification for each, the detection latency estimate, and the list of governance actions taken

### Requirement 12: Demo Mode — Zero-Dependency Evaluation

**User Story:** As a hackathon judge, I want to evaluate Cascade instantly without setting up DataHub, installing an LLM, or loading data, so that the barrier to assessment is as low as possible.

#### Acceptance Criteria

1. WHEN the environment variable `CASCADE_DEMO_MODE` is set to `true`, THE Cascade_Agent SHALL use pre-recorded fixture responses stored in `cascade/fixtures/` instead of making any network calls to a live DataHub MCP Server
2. WHEN `CASCADE_DEMO_MODE=true`, THE Cascade_Agent SHALL use the rule-based analyzer for impact classification instead of calling any LLM client, even if LLM credentials are present in the environment
3. THE fixtures directory SHALL contain pre-recorded responses for at least five demo scenarios derived from the showcase-ecommerce datapack: column drop on a high-connectivity dataset, type change with revenue pipeline downstream, make-nullable on a JOIN key, incident simulation (Snowflake pattern), and safe change on an unused column
4. WHEN `CASCADE_DEMO_MODE=true`, THE Cascade_Agent SHALL produce analysis results with the same JSON structure as production mode results so that clients do not need to handle two different response schemas
5. WHEN a user runs `docker compose up` with `CASCADE_DEMO_MODE=true` set in the environment, THE Cascade_Agent SHALL become fully operational without requiring a DataHub instance, an LLM API key, or a datapack loading step
