# Cascade — Silent Failure Predictor for Data Schema Changes

[![License](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.11%2B-blue)](https://python.org)
[![MCP](https://img.shields.io/badge/protocol-MCP-green)](https://modelcontextprotocol.io)

DataHub's Impact Analysis tells you **what is connected** to a dataset. Cascade tells you
**what will actually happen** to each connection if you make a specific change — and, crucially,
whether anyone will notice.

Ask it in plain English:

```
Drop order_total from order_details
```

Cascade resolves the dataset, walks the lineage graph, reads the transformation logic behind
every downstream consumer, and classifies each one:

| Classification | Meaning |
|---|---|
| 🔴 **Silent corruption** | Produces wrong results. No error, no alert, no failed pipeline. |
| 🟡 **Assertion failure** | Something breaks loudly. An existing test or assertion catches it. |
| 🟢 **Safe** | Genuinely unaffected. |

Then it estimates **detection latency** — how long the wrong data sits there before anyone
notices — and, when the risk is high enough, **writes its findings back into DataHub** without
being asked, so the next engineer to open that dataset inherits the warning.

Built for **[Build with DataHub: The Agent Hackathon](https://datahub.devpost.com/)**.

---

## Why silent failures

Loud failures are a solved problem. A pipeline that crashes pages someone.

The expensive ones are quiet. A `DECIMAL(12,2)` narrowed to `INTEGER` doesn't crash a revenue
dashboard — it just understates revenue by a fraction of a percent on every row, and the number
still looks plausible. A nullable JOIN key doesn't error — rows silently vanish from an inner
join. Nobody gets paged, because from every system's point of view nothing went wrong.

Cascade's core claim is that **the difference between those cases is decidable from metadata
DataHub already holds**, and that the useful question isn't *"is this column used downstream?"*
but *"used how?"*

A column in `SUM(order_total)` and the same column in `SELECT order_total` fail completely
differently under a type change. The first silently truncates every aggregate. The second is
usually survivable. Cascade reads the actual transformation logic to tell them apart:

```
Change order_total to INTEGER in order_details
```

against a real DataHub instance, 34 downstream consumers:

| Severity | Count | Why |
|---|---|---|
| **critical** | 4 | Aggregated — `SUM`/`AVG` in Tableau custom SQL, `SUMX` in PowerBI DAX |
| **high** | 4 | Referenced but not aggregated — plain projection |
| **low** | 26 | Never touches this column |

---

## Quick start

### Zero dependencies — no Docker, no DataHub

```bash
git clone <repo-url>
cd cascade
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m cascade.web
```

Open <http://localhost:8501>. Demo mode auto-enables when `DATAHUB_GMS_URL` is unset, serving
pre-recorded metadata from [`cascade/fixtures/`](cascade/fixtures/README.md) that mirrors a real
lineage graph. Click any example prompt.

### Optional: conversational reasoning, free

Without an LLM key Cascade is fully functional — impact analysis is rule-based and responses are
assembled from templates. Add a free key for LLM-generated reasoning and prose:

```bash
export CASCADE_LLM_PROVIDER=groq
export CASCADE_LLM_API_KEY=<key>    # free: https://console.groq.com/keys
python -m cascade.web
```

`gemini` also has a free tier. `openai` and `anthropic` are supported, and `ollama` runs entirely
on your machine.

### Against a live DataHub

```bash
datahub docker quickstart
datahub datapack load showcase-ecommerce

export DATAHUB_GMS_URL=http://localhost:8080
export CASCADE_DEMO_MODE=false
python -m cascade.web
```

[**DEMO.md**](DEMO.md) is the full walkthrough — six prompts with expected results, verification
steps for the DataHub write-back, and known limitations.

---

## What makes it an agent

You give it a goal. It decides the steps.

```
Goal: "Drop order_total from order_details"

 1  Extract intent .................. column, change type, dataset hint
 2  Resolve dataset URN ............. DataHub GraphQL → search
 3  Parse into SchemaChange
 4  Traverse lineage ............... DataHub GraphQL → searchAcrossLineage (34 consumers, 4 hops)
 5  Gather per-consumer metadata ... schema fields, transformation logic, column lineage, assertions
 6  Classify impact ................ LLM reasoning, or deterministic rules
 7  Estimate detection latency
 8  Assemble report
 9  Decide on governance ........... risk critical/high? → write back, unprompted
10  Compose narrative
```

Nobody asked it to write to DataHub in step 9. It decided, based on what it found. That decision
is visible in the UI under **Agent Reasoning**, including which DataHub and LLM calls were made at
each step.

Write-back fires only at `critical` or `high` risk. At lower risk it deliberately writes nothing —
the restraint is as much a part of the behaviour as the action.

---

## Two-way DataHub integration

**Reads** — DataHub GraphQL at `{gms}/api/graphql`:

| What | API | Used for |
|---|---|---|
| Dataset discovery | `search` | Resolving a name to a URN autonomously |
| Lineage | `searchAcrossLineage` | Recursive downstream traversal with cycle detection |
| Schema | `dataset.schemaMetadata` | Column types, nullability, glossary terms |
| Transformation logic | `dataset.viewProperties.logic` | The SQL / LookML / M-query behind derived datasets |
| Measure expressions | `schemaMetadata.fields[].description` | PowerBI DAX, where `nativeDataType == "measure"` |
| Column lineage | `dataset.fineGrainedLineages` | Authoritative column provenance — survives renames |
| Governance signals | `ownership`, `tags`, `glossaryTerms`, `assertions` | Detection-latency estimation |

**Writes** — DataHub REST at `{gms}/aspects?action=ingestProposal`:

| Aspect | Effect |
|---|---|
| `globalTags` | Applies a `cascade-deprecated` tag |
| `editableDatasetProperties` | Writes an impact warning into the description |
| `institutionalMemory` | Attaches a link to the full rendered report |

The write-back is the point. An analysis that only prints to a terminal helps one person once.
Writing it back into the metadata graph means the next person — or the next agent — inherits it.

**On column lineage:** `fineGrainedLineages` records that `order_history.order_total` derives from
`order_details.order_total`, and that `order_history.as_of_date` derives from
`order_details.updated_at`. That second case is a rename, which no amount of name-matching would
ever catch. Cascade prefers this signal over heuristics and says so in its explanations.

---

## Interfaces

Same agent, three front ends.

```bash
python -m cascade.web        # Web UI — chat interface at localhost:8501
python -m cascade.cli -i     # Terminal REPL, prints each reasoning step live
python -m cascade            # MCP server on stdio, for Claude Desktop / Cursor
```

The MCP server exposes five tools. `analyze` is the primary one — natural language in, narrative
out. `analyze_schema_change`, `get_impact_report`, `simulate_incident` and `write_governance` give
structured access for programmatic callers. Config template: [`mcp_config.json`](mcp_config.json).

---

## Configuration

| Variable | Default | Notes |
|---|---|---|
| `DATAHUB_GMS_URL` | `http://localhost:8080` | Unset ⇒ demo mode auto-enables |
| `CASCADE_DEMO_MODE` | `false` | `true` forces fixtures |
| `CASCADE_LLM_PROVIDER` | none | `groq`, `gemini`, `openai`, `anthropic`, `ollama` |
| `CASCADE_LLM_MODEL` | provider default | e.g. `llama-3.3-70b-versatile` |
| `CASCADE_LLM_API_KEY` | none | Not needed for `ollama` |
| `CASCADE_MAX_DEPTH` | `5` | Lineage traversal depth |
| `CASCADE_CACHE_TTL` | `3600` | Report cache TTL, seconds |
| `CASCADE_PUBLIC_URL` | `http://localhost:8501` | Base URL for report links written into DataHub |

Template: [`.env.example`](.env.example).

---

## Architecture

```
cascade/
├── agent.py                 # AgentLoop — the autonomous orchestrator
├── web.py                   # FastAPI backend + HTML report rendering
├── cli.py                   # Terminal interface with live step tracing
├── server.py                # FastMCP server (5 tools)
├── config.py                # Env-var config + component factories
├── core/
│   ├── parser.py            # Natural language → SchemaChange
│   ├── analyzer.py          # Impact classification (LLM + rule-based)
│   ├── latency.py           # Detection latency heuristics
│   ├── report.py            # FailureReport assembly + cache
│   └── simulator.py         # Incident pattern replay
├── integrations/
│   ├── datahub_reader.py    # DataHub GraphQL client (reads)
│   ├── datahub_writer.py    # DataHub REST client (writes)
│   ├── fixture_loader.py    # Demo-mode stand-in, same interface as the reader
│   └── llm_client.py        # Provider abstraction, 5 backends
├── models/schemas.py        # Pydantic models — the shared vocabulary
├── prompts/templates.py     # System prompt + prompt templates
├── static/index.html        # Web UI, single file, no build step
└── fixtures/                # Pre-recorded metadata for demo mode
```

The LLM is optional at every layer. Every LLM path has a deterministic fallback, so Cascade
produces a useful verdict with no API key configured.

Full specification — requirements, design, and the four correctness properties — is in
[`.kiro/spec/cascade-agent/`](.kiro/spec/cascade-agent/).

---

## Development

```bash
pip install -r requirements.txt
pytest
```

Helper scripts:

```bash
python scripts/discover_datasets.py    # Rank datasets in your DataHub by downstream count
python scripts/gen_fixtures.py         # Regenerate demo-mode fixtures
python scripts/capture_examples.py     # Capture real runs into examples/
```

Fixture filenames are derived from URNs by the loader's own normalizer, which
`gen_fixtures.py` imports — so the generator and loader cannot drift. Edit fixtures by changing
the generator, not the JSON.

See [CONTRIBUTING.md](CONTRIBUTING.md) for conventions.

---

## Honest limitations

**Reports are held in memory.** Restarting the server invalidates report links already written
into DataHub. Run an analysis and follow its link in the same session.

**Transformation logic isn't always SQL.** 13 of 34 consumers in the sample datapack publish
logic; the rest are dashboards and charts with none. Where it exists it may be LookML or PowerBI
M-query rather than SQL. Cascade handles SQL and DAX aggregates well and degrades to column
lineage otherwise — and labels which signal it used, rather than implying it read SQL it never saw.

**LLM analysis is capped in live mode** at 12 consumers, to stay inside free-tier rate limits.
The remainder get rule-based verdicts; every consumer still gets a classification. Tune
`MAX_LLM_CONSUMERS` in [`cascade/core/analyzer.py`](cascade/core/analyzer.py).

**Depth ≥ 2 column lineage is not chained.** A consumer two hops away has column edges pointing
at the intermediate dataset, not the original source. Correct handling needs transitive
`schemaField` traversal — not implemented.

**The deprecation tag lands on the dataset, not the column.** Field-level tagging needs the
`editableSchemaMetadata` aspect. Description write-back replaces rather than appends.

---

## License

[Apache License 2.0](LICENSE).
