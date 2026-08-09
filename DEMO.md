# Cascade — Prompt Set and Expected Results

Setup is in the [README](README.md#trying-it-out). This file is the part that makes the demo
checkable: every prompt with the outcome you should get, and a `curl` that proves the governance
write-back actually landed.

---

## The prompts

Counts below are for **demo mode**, where the fixture graph has 6 consumers. Live mode traverses
the real graph — 34 consumers — so the numbers differ while the classifications hold. Live figures
are further down.

### 1. It's an agent, not a form

```
hello
what can you do?
```

Non-schema messages route to a conversational branch rather than triggering an analysis run.

### 2. Column drop — cross-platform silent corruption

```
Drop order_total from order_details
```

**Expected:** `CRITICAL` — 4 silent corruption, 0 assertion failure, 2 safe.

Four consumers across Looker, dbt, PowerBI and Snowflake project or aggregate `order_total`.
Dropping it yields NULLs and broken arithmetic rather than an error — no alert fires.

Detection latency varies per consumer: the dbt `order_history` model has a quality assertion so
it surfaces in ~1h, while the PowerBI report has neither assertions nor an SLA and would sit
wrong for ~168h.

### 3. Type narrowing — precision loss inside an aggregation

```
Change order_total to INTEGER in order_details
```

**Expected:** `CRITICAL` — 4 silent corruption, 0 assertion failure, 2 safe. Severity splits
1 `critical` / 3 `high` / 2 `low`.

`order_history` runs `SUM(order_total)`, so narrowing `NUMBER(12,2)` to `INTEGER` truncates every
row and understates revenue with no error anywhere. The three consumers that reference the column
without aggregating come out `high` instead of `critical`. That split is the signal the analysis is
reading SQL semantics rather than matching names.

### 4. Nullability — JOIN cardinality change

```
Make customer_id nullable in order_details
```

**Expected:** `CRITICAL` — 2 silent corruption, 0 assertion failure, 4 safe.

Only the two consumers that `JOIN ... ON customer_id` are affected: NULL keys silently drop rows
from an INNER JOIN. Consumers that select the column without joining on it are correctly safe.
This is the case a name-matching tool gets wrong.

### 5. Rename — hardcoded references

```
Rename cust_email to customer_email in order_details
```

**Expected:** `CRITICAL` — 3 silent corruption, 0 assertion failure, 3 safe.

Three consumers hardcode `cust_email`. Post-rename those references either return NULL or raise
*column not found*, depending on the platform.

### 6. Negative control

Across all four analyses, **`Essential KPI Measures` is always safe.** It sits downstream but only
reads pre-aggregated measures (`Total Revenue`, `Total Orders`, `Average Order Value`) and never
touches `order_total`, `customer_id` or `cust_email`.

Worth checking explicitly — a tool that flagged the entire downstream graph would be useless.

---

## Reading the response

- **Risk badge and recommendation** — the verdict, up front
- **Agent Reasoning** (expandable) — the step trace with the DataHub and LLM calls made at each
  step. This is where you can see it is a multi-step agent rather than a single API call.
- **Impact by consumer** — classification, severity, explanation, detection latency
- **Autonomous Governance Actions** — what it wrote back to DataHub, unprompted
- **Full Narrative** (expandable) — the prose version

Write-back fires at `critical` and `high` risk only. Lower-risk analyses deliberately write
nothing; the decision itself is part of the behaviour.

---

## Live mode results

Verified against DataHub Core v1.5.0 with the `showcase-ecommerce` datapack, read through
DataHub's MCP Server. `order_details` has 34 downstream consumers across Snowflake, dbt, Looker,
PowerBI and Tableau.

**Rule-based** (`CASCADE_LLM_PROVIDER` unset) — deterministic, reproduces exactly:

| Prompt | Result |
|---|---|
| `Drop order_total from order_details` | 8 silent corruption, 26 safe — all 8 `critical` |
| `Change order_total to INTEGER in order_details` | **4 `critical`, 4 `high`, 26 safe** |

The second row is the one worth pausing on. The four `critical` consumers aggregate the column
(`SUM`/`AVG` in Tableau custom SQL, `SUMX` in PowerBI DAX) so narrowing silently truncates every
computed metric. The four `high` consumers merely project it. Same column, same change, materially
different blast radius — and the distinction comes from reading the transformation logic published
in DataHub.

Note the evidence mix in the first row: 6 consumers caught from transformation logic, 1 from
column-level lineage alone (`ORDER_HISTORY`, which publishes no logic), 1 from schema only. Each
explanation states which signal it used.

**With Groq configured** (the captures in [`examples/`](examples/)):

| Prompt | Result |
|---|---|
| `Drop order_total from order_details` | `CRITICAL` — 8 silent, 0 assertion, 26 safe |
| `Change order_total to INTEGER in order_details` | `CRITICAL` — 8 silent, 0 assertion, 26 safe |
| `Make customer_id nullable in order_details` | `HIGH` — 6 silent, 0 assertion, 28 safe |
| `Rename cust_email to customer_email in order_details` | `CRITICAL` — 2 silent, 0 assertion, 32 safe |

With a well-rested LLM key the counts can shift by a consumer or two — LLM classification isn't
deterministic, and the risk tier rather than the exact count is the stable signal. Full captures
with every per-consumer explanation are in [`examples/`](examples/).

> The consumer count is identical for all four prompts because DataHub lineage is dataset-level.
> The column you name changes how each consumer is *classified*, not which consumers are found.

---

## Verifying the write-back

After running `Drop order_total from order_details` in live mode:

```bash
curl -s -X POST http://localhost:8080/api/graphql \
  -H "Content-Type: application/json" \
  -d '{"query":"query($urn:String!){ dataset(urn:$urn){ tags{tags{tag{urn}}} editableProperties{description} editableSchemaMetadata{ editableSchemaFieldInfo{ fieldPath globalTags{ tags{ tag{ urn } } } } } institutionalMemory{elements{url description}} } }","variables":{"urn":"urn:li:dataset:(urn:li:dataPlatform:snowflake,b2fd91.order_entry_db.analytics.order_details,PROD)"}}' \
  | python -m json.tool
```

Expect:

| Aspect | Value |
|---|---|
| `tags` | contains `urn:li:tag:cascade-deprecated` |
| `editableSchemaMetadata` | `cascade-deprecated` on the `order_total` field specifically |
| `editableProperties.description` | existing text, then an appended `[CASCADE IMPACT WARNING]` block |
| `institutionalMemory.elements` | an entry pointing at `http://localhost:8501/report/<report-id>` |

Description and report link are **appended**, not overwritten — existing documentation and the
dataset's own dbt links survive. Re-running the same analysis is a no-op rather than stacking a
duplicate link.

Both are written to **every sibling** of the dataset. DataHub renders the Documentation tab from
the primary sibling only, so check the dbt sibling too:

```bash
curl -s -X POST http://localhost:8080/api/graphql \
  -H "Content-Type: application/json" \
  -d '{"query":"query($urn:String!){ dataset(urn:$urn){ institutionalMemory{ elements{ url label } } } }","variables":{"urn":"urn:li:dataset:(urn:li:dataPlatform:dbt,b2fd91.ORDER_ENTRY_DB.analytics.order_details,PROD)"}}' \
  | python -m json.tool
```

In the UI: dataset-level tag on the header, column-level tag in the **Schema** tab next to
`order_total`, description in **About**, report link under **Documentation**. Hard-refresh
(<kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>R</kbd>) if they don't show — DataHub's frontend caches
entity payloads.

Opening the report URL renders the full analysis as a standalone page. That link is the "next
person inherits the knowledge" mechanism: a colleague opening this dataset tomorrow sees the
warning and the reasoning without running Cascade themselves.

---

## Troubleshooting

| Symptom | Cause |
|---|---|
| Everything classified `safe` in live mode | Datapack not loaded — run `datahub datapack load showcase-ecommerce` |
| `429 Too Many Requests` | LLM free-tier rate limit. Wait a minute, or unset `CASCADE_LLM_PROVIDER` to run rule-based |
| `FixtureNotFoundError` | A demo-mode prompt naming a dataset outside the fixture set. Use the prompts above |
| Report link 404s | The `.cascade_reports/` directory was deleted or moved. Reports persist across restarts otherwise |
| Analysis is slow on first run | Cold lineage traversal against DataHub. Run one throwaway query to warm it |
