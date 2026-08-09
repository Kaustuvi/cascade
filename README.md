# Cascade — Silent Failure Predictor for Data Schema Changes

[![License](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.11%2B-blue)](https://python.org)
[![MCP](https://img.shields.io/badge/protocol-MCP-green)](https://modelcontextprotocol.io)
[![Tests](https://github.com/Kaustuvi/cascade/actions/workflows/test.yml/badge.svg)](https://github.com/Kaustuvi/cascade/actions/workflows/test.yml)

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

---

## Submission at a glance

Built for **[Build with DataHub: The Agent Hackathon](https://datahub.devpost.com/)**.

| | |
|---|---|
| **What it is** | An autonomous agent that predicts which downstream consumers will *silently* produce wrong results after a schema change, estimates how long the wrong data will go unnoticed, and writes its findings back into DataHub unprompted |
| **DataHub integration** | Two-way, through **DataHub's own MCP Server** — reads lineage, schemas and entity metadata via its tools, and writes tags, descriptions and glossary terms back through its mutation tools. Cascade is itself an MCP server, so it consumes DataHub over MCP and exposes its own analysis over MCP |
| **Interfaces** | Web chat UI, terminal REPL, and an MCP server exposing 5 tools |
| **License** | [Apache 2.0](LICENSE) |
| **Open-source contribution** | [datahub-project/datahub-skills #121](https://github.com/datahub-project/datahub-skills/pull/121) — Cascade skill in the Skills Registry · [acryldata/mcp-server-datahub #206](https://github.com/acryldata/mcp-server-datahub/issues/206) — MCP tool surface gaps |
| **DataHub version** | v1.5.0 · `mcp-server-datahub` 0.6.0 — use `datahub docker quickstart --version v1.5.0` |
| **Demo video** | [YouTube link](https://youtube.com) _(update before submitting)_ |
| **Fastest way to try it** | [Option 1](#1-demo-mode--no-docker-no-datahub-no-api-key) below — about a minute, no Docker, no API key |
| **Nothing to install?** | [`examples/`](examples/) holds verbatim captures of four real runs against a live DataHub |

---

## Trying it out

Python 3.11 or newer. Two ways in.

### Demo mode — nothing but Python

```bash
git clone https://github.com/Kaustuvi/cascade.git
cd cascade
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m cascade.web
```

Open <http://localhost:8501> and click one of the example prompts. No DataHub, no API key, no
network calls — Cascade serves pre-recorded metadata from
[`cascade/fixtures/`](cascade/fixtures/README.md) that mirrors a real lineage graph, so the
reasoning is the same as live mode on a smaller graph. Expected results per prompt are in
[DEMO.md](DEMO.md#the-prompts), including a negative control that stays `safe` across all four
changes.

Optional and free — add an LLM key for reasoned explanations instead of templated ones:

```bash
export CASCADE_LLM_PROVIDER=groq
export CASCADE_LLM_API_KEY=<key>     # free at https://console.groq.com/keys
```

### Live DataHub — where it writes back

Needs Docker with roughly 8 GB free.

```bash
datahub docker quickstart --version v1.5.0   # pin to tested version; first run 3-5 minutes
datahub datapack load showcase-ecommerce

export DATAHUB_GMS_URL=http://localhost:8080
export CASCADE_DEMO_MODE=false
python -m cascade.web
```

Run `Drop order_total from order_details`. Cascade resolves the dataset itself, traverses 34
consumers across Snowflake, dbt, Looker, PowerBI and Tableau, and — because the risk comes out
`critical` — writes governance artifacts back without being asked.

Then open the dataset in DataHub at <http://localhost:9002> (`datahub` / `datahub`): a
`cascade-deprecated` tag on `order_total` in the **Schema** tab, an impact warning appended to
**About**, and a link to the full report under **Documentation**. [DEMO.md](DEMO.md) has a `curl`
that verifies each one.

Report links are held in memory, so don't restart Cascade between running an analysis and
clicking its link.

`pytest` runs the test suite. No services required.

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

Those are the deterministic rule-based figures, which reproduce exactly. With an LLM configured
the counts shift a little between runs — the risk tier is the stable signal, not the exact split.
[DEMO.md](DEMO.md#live-mode-results) gives both sets.

---

## What makes it an agent

You give it a goal. It decides the steps.

```
Goal: "Drop order_total from order_details"

 1  Extract intent .................. column, change type, dataset hint
 2  Resolve dataset URN ............. DataHub MCP → search
 3  Parse into SchemaChange
 4  Traverse lineage ............... DataHub MCP → get_lineage (34 consumers)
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

Cascade talks to DataHub through [`mcp-server-datahub`](https://github.com/acryldata/mcp-server-datahub),
DataHub's own MCP Server — the same component you would point Cursor or Claude at. It's a `FastMCP`
instance, so Cascade drives it **in-process** over FastMCP's in-memory transport: a real MCP
protocol round-trip with no subprocess, no `uvx`, and no extra port.

**Reads** — MCP tools:

| Tool | Used for |
|---|---|
| `search` | Resolving a dataset name to a URN autonomously |
| `get_lineage` | Downstream traversal — 34 consumers at 3 hops on the sample datapack |
| `list_schema_fields` | Column types, nullability, glossary terms |
| `get_entities` | Ownership, domain, structured properties (including the real freshness SLA) |

**Writes** — MCP mutation tools:

| Tool | Effect |
|---|---|
| `add_tags` with `column_paths` | Tags the **specific affected column** `cascade-deprecated`, plus the dataset |
| `update_description` with `operation="append"` | Appends an impact warning, preserving existing docs |
| `add_terms` | Attaches a `pending-schema-change` term — opt-in via `write_governance` |

**What MCP can't provide, and why** — stated plainly rather than papered over, because a silently
missing signal is worse than a documented gap:

| Signal | Source | Why not MCP |
|---|---|---|
| Transformation logic | `viewProperties.logic` (GraphQL) | `get_dataset_queries` reads QUERY entities; `showcase-ecommerce` has zero, so it returns `total: 0` |
| Measure expressions | `schemaMetadata.fields[].description` (GraphQL) | `list_schema_fields` omits descriptions, where PowerBI keeps DAX |
| Column-level lineage | `fineGrainedLineages` (GraphQL) | MCP scopes column lineage to one named column per call; this needs the whole map |
| Tags + assertions | GraphQL | `get_entities` returns `null` for both, and assertions drive latency estimation |
| Report link | `addLink` mutation (GraphQL) | MCP's `save_document` creates a knowledge-base Document, not an `institutionalMemory` link |

The agent's step trace names whichever transport actually served each step, so the reasoning panel
and the source agree.

Two details that took some doing. The description **and** the report link are written to *every
sibling*, because DataHub renders documentation from the primary sibling only — a Snowflake-only
write is stored but never displayed. And the report link goes through `addLink` rather than a REST
upsert, because upserting `institutionalMemory` replaces the entire element array and would destroy
the dataset's existing dbt documentation links.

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
| `DATAHUB_GMS_TOKEN` | none | Personal access token. Not needed on a quickstart with auth disabled |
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
│   ├── datahub_mcp.py       # DataHub MCP Server client — the live read/write path
│   ├── datahub_reader.py    # GraphQL reads for the aspects MCP doesn't expose
│   ├── datahub_writer.py    # REST/GraphQL writes; base class of the MCP writer
│   ├── fixture_loader.py    # Demo-mode stand-in, same interface as the reader
│   └── llm_client.py        # Provider abstraction, 5 backends
├── models/schemas.py        # Pydantic models — the shared vocabulary
├── prompts/templates.py     # System prompt + prompt templates
├── static/index.html        # Web UI, single file, no build step
└── fixtures/                # Pre-recorded metadata for demo mode
```

The LLM is optional at every layer. Every LLM path has a deterministic fallback, so Cascade
produces a useful verdict with no API key configured.

Four correctness properties are enforced by the test suite, using `hypothesis` for the
property-based ones:

1. Governance write-back fires at `critical`/`high` risk and only there
2. The narrative always contains all four required elements
3. Demo and live mode return structurally identical responses
4. Demo mode makes zero network calls

---

## Development

Helper scripts:

```bash
python scripts/discover_datasets.py    # Rank datasets in your DataHub by downstream count
python scripts/gen_fixtures.py         # Regenerate demo-mode fixtures
python scripts/capture_examples.py     # Capture real runs into examples/
python scripts/load_sample_data.py     # Wait for GMS, then load the showcase-ecommerce datapack
./scripts/wait_for_datahub.sh          # Block until GMS reports healthy
```

`discover_datasets.py` is how you would point the demo at a different DataHub instance — it ranks
datasets by downstream consumer count, which is what identified `order_details` as the best demo
target in the first place.

Running Cascade's MCP server in a container:

```bash
docker compose up --build
```

The image only serves the MCP server on stdio — it is not a way to run the web UI. `DATAHUB_GMS_URL`
defaults to `host.docker.internal:8080` so it reaches a DataHub quickstart running on the host.

Fixture filenames are derived from URNs by the loader's own normalizer, which
`gen_fixtures.py` imports — so the generator and loader cannot drift. Edit fixtures by changing
the generator, not the JSON.

See [CONTRIBUTING.md](CONTRIBUTING.md) for conventions.

---

## Honest limitations

**Reports are persisted to disk.** The `.cascade_reports/` directory stores each report as a JSON
file. Links written into DataHub survive server restarts. Override the location with
`CASCADE_REPORTS_DIR`.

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

**Governance write-back annotates the source dataset only.** Affected consumers are named in the
report but not tagged themselves, so a consumer owner sees nothing until they walk lineage upstream.

---

## License

[Apache License 2.0](LICENSE).
