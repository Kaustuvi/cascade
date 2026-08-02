# Cascade — Demo Guide

A reproducible walkthrough of Cascade for reviewers and judges. Every prompt below is
copy‑pasteable, and each one lists the outcome you should expect.

There are two ways to run this:

| Path | Setup cost | What it proves |
|---|---|---|
| [Demo mode](#path-a--demo-mode-zero-dependencies) | ~1 minute, no Docker | The agent's reasoning, classification, and narrative |
| [Live mode](#path-b--live-datahub) | ~5 minutes, needs Docker | Real DataHub lineage traversal **and** governance write‑back |

If you only have a minute, use demo mode. If you want to see Cascade write results back
into DataHub — the part that matters for *"agents that do real work"* — use live mode.

---

## Path A — Demo mode (zero dependencies)

No DataHub, no Docker, no network calls. Cascade serves pre‑recorded metadata from
[`cascade/fixtures/`](cascade/fixtures/README.md) that mirrors the live lineage graph, so
the prompts below behave the same in both modes.

```bash
git clone <repo-url>
cd cascade
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m cascade.web
```

Open <http://localhost:8501>. Demo mode auto‑enables whenever `DATAHUB_GMS_URL` is unset;
the header badge will read **Demo Mode**.

### Optional: enable the conversational layer

Without an LLM key Cascade still works — impact analysis is rule‑based and the response is
assembled from templates. Add a free key to get LLM‑generated reasoning and prose:

```bash
export CASCADE_LLM_PROVIDER=groq
export CASCADE_LLM_API_KEY=<your-key>   # free at https://console.groq.com/keys
python -m cascade.web
```

Also supported: `gemini` (free tier), `openai`, `anthropic`, and `ollama` (fully local).
See [Environment variables](#environment-variables).

---

## The prompt set

> **The expected counts below are for demo mode**, where the fixture graph has 6 consumers.
> Live mode traverses the real graph — 34 consumers for `order_details` — so the counts differ
> while the classifications hold. Live‑mode figures are given in
> [Path B](#path-b--live-datahub).

### 1. Conversational — establish that it's an agent, not a form

```
hello
```

Cascade introduces itself and lists its capabilities. Non‑schema messages are routed to a
conversational branch rather than triggering an analysis run.

```
what can you do?
```

---

### 2. Column drop — cross‑platform silent corruption

```
Drop order_total from order_details
```

**Expected:** `CRITICAL` — 4 silent corruption, 0 assertion failure, 2 safe.

`order_total` is projected or aggregated by four consumers spanning Looker, dbt, PowerBI and
Snowflake. Dropping it yields NULLs and broken arithmetic rather than an error, which is the
whole point: no alert fires.

Note the **detection latency** varies per consumer — the dbt `order_history` model has a
quality assertion so it surfaces in ~1h, while the PowerBI report has neither assertions nor
an SLA and would sit wrong for ~168h.

---

### 3. Type narrowing — precision loss inside an aggregation

```
Change order_total to INTEGER in order_details
```

**Expected:** `CRITICAL` — 4 silent corruption, 0 assertion failure, 2 safe.

The interesting consumer is `order_history`, which runs `SUM(order_total)`. Narrowing
`NUMBER(12,2)` to `INTEGER` silently truncates every row, understating revenue with no
error anywhere. Consumers that merely reference the column without aggregating are rated
*high* rather than *critical* — the severity split is the signal that the analysis is
reading SQL semantics, not just matching names.

---

### 4. Nullability — JOIN cardinality change

```
Make customer_id nullable in order_details
```

**Expected:** `CRITICAL` — 2 silent corruption, 0 assertion failure, 4 safe.

Only the two consumers that `JOIN ... ON customer_id` are affected: NULL keys silently drop
rows from an INNER JOIN. The consumers that select the column without joining on it are
correctly rated safe. This is the case a name‑matching tool gets wrong.

---

### 5. Rename — hardcoded references

```
Rename cust_email to customer_email in order_details
```

**Expected:** `CRITICAL` — 3 silent corruption, 0 assertion failure, 3 safe.

Three consumers hardcode `cust_email`. Post‑rename those references either return NULL or
raise *column not found*, depending on the platform.

---

### 6. Negative control — prove it isn't flagging everything

Across all four analyses above, **`Essential KPI Measures` is always classified safe.** It
sits downstream of the changed dataset but only reads pre‑aggregated measures
(`Total Revenue`, `Total Orders`, `Average Order Value`) and never touches `order_total`,
`customer_id` or `cust_email`.

Worth checking explicitly — a tool that flagged the entire downstream graph would be
useless in practice.

---

## Reading the response

Each analysis renders:

- **Risk badge and recommendation** — the verdict, up front
- **Agent Reasoning** (expandable) — the step trace with the DataHub and LLM calls made at
  each step. This is where you can see it is a multi‑step agent rather than a single API call.
- **Impact by consumer** — classification, severity, explanation, and detection latency
- **Autonomous Governance Actions** — what the agent wrote back to DataHub, unprompted
- **Full Narrative** (expandable) — the prose version

Governance write‑back fires automatically at `critical` and `high` risk only. Lower‑risk
analyses deliberately write nothing — the decision itself is part of the agent's behaviour.

---

## Path B — Live DataHub

This is the path that demonstrates two‑way integration: reading a real lineage graph and
writing governance artifacts back into it.

### 1. Start DataHub

```bash
datahub docker quickstart
```

First run takes 3–5 minutes. UI at <http://localhost:9002> (`datahub` / `datahub`), GMS API
at <http://localhost:8080>.

### 2. Load sample metadata

```bash
datahub datapack load showcase-ecommerce
```

Verify it landed:

```bash
curl -s -X POST http://localhost:8080/api/graphql \
  -H "Content-Type: application/json" \
  -d '{"query":"{ search(input:{type:DATASET,query:\"order_details\",start:0,count:1}){ searchResults{ entity{ urn } } } }"}'
```

### 3. Run Cascade against it

```bash
source .venv/bin/activate

export CASCADE_LLM_PROVIDER=groq
export CASCADE_LLM_API_KEY=<your-key>
export CASCADE_DEMO_MODE=false
export DATAHUB_GMS_URL=http://localhost:8080

python -m cascade.web
```

The header badge should now read **Live**. You can also toggle between modes at runtime
using the switch in the top‑right.

Run the same prompts. Against the live graph, `order_details` has **34 downstream
consumers** across Snowflake, dbt, Looker, PowerBI and Tableau, traversed to 4 degrees of
separation.

Live‑mode results, rule‑based (no LLM), verified against DataHub v1.5.0.6:

| Prompt | Result |
|---|---|
| `Drop order_total from order_details` | 8 silent corruption, 26 safe — all 8 `critical` |
| `Change order_total to INTEGER in order_details` | **4 `critical`, 4 `high`, 26 safe** |

The second row is the one worth pausing on. The four `critical` consumers aggregate the column
(`SUM`/`AVG` in Tableau custom SQL, `SUMX` in PowerBI DAX) so narrowing the type silently
truncates every computed metric. The four `high` consumers merely project it. Same column, same
change, materially different blast radius — and the distinction comes from reading the actual
transformation logic published in DataHub.

Also note the evidence mix in the first row: 6 consumers were caught from transformation logic,
1 from column‑level lineage alone (`ORDER_HISTORY`, which publishes no logic), and 1 from schema
only. Each explanation states which signal was used.

> The consumer count is identical for all four prompts because DataHub lineage is
> dataset‑level. The column you name changes how each consumer is *classified*, not which
> consumers are discovered.

---

## Verifying governance write‑back

After running `Drop order_total from order_details` in live mode, Cascade will have written
three aspects to the dataset. Verify them directly:

```bash
curl -s -X POST http://localhost:8080/api/graphql \
  -H "Content-Type: application/json" \
  -d '{"query":"query($urn:String!){ dataset(urn:$urn){ tags{tags{tag{urn}}} editableProperties{description} institutionalMemory{elements{url description}} } }","variables":{"urn":"urn:li:dataset:(urn:li:dataPlatform:snowflake,b2fd91.order_entry_db.analytics.order_details,PROD)"}}' \
  | python -m json.tool
```

Expect:

| Aspect | Value |
|---|---|
| `tags` | contains `urn:li:tag:cascade-deprecated` |
| `editableProperties.description` | begins `[CASCADE IMPACT WARNING]` |
| `institutionalMemory.elements[0].url` | `http://localhost:8501/report/<report-id>` |

In the DataHub UI: the tag appears on the dataset header, the description in the **About**
panel, and the report link under the **Documentation** tab. Hard‑refresh
(<kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>R</kbd>) if they don't show — DataHub's frontend
caches entity payloads.

Opening the report URL renders the full analysis as a standalone page. That link is the
"next person inherits the knowledge" mechanism: a colleague opening this dataset tomorrow
sees the warning and the reasoning without running Cascade themselves.

---

## Other interfaces

Same agent, three front ends.

### Terminal, with the reasoning steps printed live

```bash
python -m cascade.cli "Drop order_total from order_details"
python -m cascade.cli --interactive
python -m cascade.cli --simulate snowflake_schema_change
```

### MCP server, for Claude Desktop or Cursor

```bash
python -m cascade
```

Config template in [`mcp_config.json`](mcp_config.json). Exposes five tools: `analyze`
(primary, natural language), plus `analyze_schema_change`, `get_impact_report`,
`simulate_incident` and `write_governance` for structured access.

### Pre‑generated outputs

If you would rather not run anything, [`examples/`](examples/) contains verbatim captures of
real runs against a live DataHub instance — full agent traces, real consumer URNs, and the
governance actions taken. Each file carries a provenance header stating the mode, metadata
source and reasoning engine used.

Regenerate them with:

```bash
python scripts/capture_examples.py
```

---

## Environment variables

| Variable | Default | Notes |
|---|---|---|
| `DATAHUB_GMS_URL` | `http://localhost:8080` | Unset ⇒ demo mode auto‑enables |
| `CASCADE_DEMO_MODE` | `false` | `true` forces fixtures |
| `CASCADE_LLM_PROVIDER` | none | `groq`, `gemini`, `openai`, `anthropic`, `ollama` |
| `CASCADE_LLM_MODEL` | provider default | e.g. `llama-3.3-70b-versatile` |
| `CASCADE_LLM_API_KEY` | none | Not needed for `ollama` |
| `CASCADE_MAX_DEPTH` | `5` | Lineage traversal depth |
| `CASCADE_PUBLIC_URL` | `http://localhost:8501` | Base URL used in report links written to DataHub |

Template: [`.env.example`](.env.example).

---

## Known limitations

Stated plainly so you can distinguish deliberate scope from defects.

**Reports are held in memory.** Restarting the Cascade server invalidates every report link
already written into DataHub; clicking one then returns a 404 page explaining why. Run the
analysis and follow the link in the same session.

**Transformation logic coverage is partial.** DataHub deployments rarely carry executed‑query
logs — `showcase-ecommerce` has zero `QUERY` entities. Cascade instead reads the *definition*
of each derived dataset (`viewProperties.logic`) plus measure expressions, which covers 13 of
the 34 consumers; the remaining 21 are dashboards and charts that publish no logic at all.
Where logic exists it may be LookML or PowerBI M‑query rather than SQL. Cascade handles SQL and
DAX aggregates well, falls back to DataHub's column‑level lineage otherwise, and states which
signal it used rather than implying it read SQL it never saw.

**LLM analysis is capped in live mode.** To stay inside free‑tier rate limits, the first 12
consumers get LLM analysis and the remainder get rule‑based verdicts. Every consumer still
receives a classification. Tune `MAX_LLM_CONSUMERS` in
[`cascade/core/analyzer.py`](cascade/core/analyzer.py).

**The deprecation tag is applied at dataset level, not column level.** Requirement 6.1
specifies the affected field; the current REST implementation writes the `globalTags`
aspect to the dataset. Field‑level tagging needs the `editableSchemaMetadata` aspect.

**Description write‑back replaces rather than appends.** `editableProperties.description` is
upserted with the warning text, overwriting any existing editable description. Harmless on
the sample datapack, but not safe against real metadata.

---

## Troubleshooting

| Symptom | Cause |
|---|---|
| Everything classified `safe` in live mode | Datapack not loaded — re‑run step 2 and confirm with the search `curl` |
| `429 Too Many Requests` | LLM free‑tier rate limit. Wait a minute, or unset `CASCADE_LLM_PROVIDER` to run rule‑based |
| `FixtureNotFoundError` | A demo‑mode prompt naming a dataset outside the fixture set. Use the prompts above, or regenerate with `python scripts/gen_fixtures.py` |
| Report link 404s | Server restarted since the analysis. Re‑run it |
| Analysis is slow on first run | Cold lineage traversal against DataHub. Run one throwaway query to warm it |
