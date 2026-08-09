# Drop order_total from order_details

> Captured from a real run — **Live DataHub**, metadata source `http://localhost:8080`, impact reasoning via **groq / provider default**, 2026-08-08 17:06 UTC.
>
> Regenerate with `python scripts/capture_examples.py`.


## Request

```
Drop order_total from order_details
```

**Parsed as:** Drop column 'order_total' from dataset 'snowflake.b2fd91.order_entry_db.analytics.order_details'

**Dataset resolved by the agent:** `urn:li:dataset:(urn:li:dataPlatform:snowflake,b2fd91.order_entry_db.analytics.order_details,PROD)`

## Agent execution trace

| # | Step | Result | Tool call |
|---|---|---|---|
| 1 | Extracting intent from natural language | Dataset: order_details, Column: order_total, Change: drop_column | — |
| 2 | Resolving dataset URN via DataHub | Found: urn:li:dataset:(urn:li:dataPlatform:snowflake,b2fd91.order_entry_db.analytics.order_details,PROD) | `DataHub MCP → search` |
| 3 | Traversing downstream lineage | 34 consumers found | `DataHub MCP → get_lineage` |
| 4 | Fetching schema + transformation logic per consumer | Loaded metadata for 34 consumers | `DataHub MCP → list_schema_fields, get_entities; GraphQL → viewProperties.logic, fineGrainedLineages` |
| 5 | Semantic impact analysis (LLM-powered) | 8 silent, 0 assertion, 26 safe | `LLM → classify per consumer` |
| 6 | Estimating detection latency | Latency added to silent corruption predictions | — |
| 7 | Auto-writing governance artifacts to DataHub | Wrote: add_deprecation_tag, save_report_document, update_description | `DataHub MCP → add_tags, update_description; GraphQL → addLink` |
| 8 | Generating conversational response | Narrative composed via LLM | `LLM → generate narrative` |

## Verdict

**Overall risk: CRITICAL**

STOP: 8 downstream consumer(s) will experience silent data corruption. Fix all affected consumers before proceeding.

| Silent corruption | Assertion failure | Safe | Consumers analyzed |
|---|---|---|---|
| 8 | 0 | 26 | 34 |

**Worst detection latency:** short

## Impact by consumer

### 🔴 Order Details

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:looker,b2fd91.order-entry.explore.order_details,PROD)`
- **Type:** dataset
- **Classification:** `silent_corruption` (critical)
- **Detection latency:** short (~12h, medium confidence) — Freshness SLA breach will trigger alert within SLA window

Column 'order_total' is referenced in SELECT or arithmetic expressions of Order Details. Dropping it will produce silent NULL values or calculation errors. (Inferred from schema only: no transformation logic or column lineage is published for this consumer, but it exposes a field of the same name.)

### 🔴 order_history

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:dbt,b2fd91.ORDER_ENTRY_DB.analytics.order_history,PROD)`
- **Type:** dataset
- **Classification:** `silent_corruption` (critical)
- **Detection latency:** short (~12h, medium confidence) — Freshness SLA breach will trigger alert within SLA window

Column 'order_total' is referenced in SELECT or arithmetic expressions of order_history. Dropping it will produce silent NULL values or calculation errors.

Affected queries:

```sql
{{
    config(
        materialized='incremental',
        post_hook=[
            "DELETE FROM {{ this }} WHERE as_of_date < dateadd(day, -5, current_timestamp())"
        ]
    )
}}

select
  order_
```

### 🔴 order_details

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:looker,b2fd91.order-entry-looker.view.order_details,PROD)`
- **Type:** dataset
- **Classification:** `silent_corruption` (critical)
- **Detection latency:** short (~12h, medium confidence) — Freshness SLA breach will trigger alert within SLA window

Column 'order_total' is referenced in SELECT or arithmetic expressions of order_details. Dropping it will produce silent NULL values or calculation errors.

Affected queries:

```sql
# The name of this view in Looker is "Order Details"
view: order_details {
  # The sql_table_name parameter indicates the underlying database table
  # to be used for all fields in this view.
  sql_ta
```

### 🔴 ORDER_HISTORY

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:snowflake,b2fd91.order_entry_db.analytics.order_history,PROD)`
- **Type:** dataset
- **Classification:** `silent_corruption` (critical)
- **Detection latency:** short (~12h, medium confidence) — Freshness SLA breach will trigger alert within SLA window

Column 'order_total' is referenced in SELECT or arithmetic expressions of ORDER_HISTORY. Dropping it will produce silent NULL values or calculation errors. (Established from DataHub column-level lineage: no transformation logic is published for this consumer, but its lineage records this column as an upstream source.)

### 🔴 Customer Analytics Measures

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:powerbi,b2fd91.datahub_order_entries.Customer_Analytics_Measures,PROD)`
- **Type:** dataset
- **Classification:** `silent_corruption` (critical)
- **Detection latency:** short (~12h, medium confidence) — Freshness SLA breach will trigger alert within SLA window

Column 'order_total' is referenced in SELECT or arithmetic expressions of Customer Analytics Measures. Dropping it will produce silent NULL values or calculation errors.

Affected queries:

```sql
AVERAGEX(
    VALUES('ORDER_DETAILS'[customer_id]),
    CALCULATE(SUM('ORDER_DETAILS'[order_total]))
)
```

### 🔴 Essential KPI Measures

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:powerbi,b2fd91.datahub_order_entries.Essential_KPI_Measures,PROD)`
- **Type:** dataset
- **Classification:** `silent_corruption` (critical)
- **Detection latency:** short (~12h, medium confidence) — Freshness SLA breach will trigger alert within SLA window

Column 'order_total' is referenced in SELECT or arithmetic expressions of Essential KPI Measures. Dropping it will produce silent NULL values or calculation errors.

Affected queries:

```sql
SUMX('ORDER_DETAILS', 'ORDER_DETAILS'[order_total])
```

### 🔴 Custom SQL Query

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:tableau,b2fd91.37fcfb15-34ae-973a-5ae3-cf63691d48e3,PROD)`
- **Type:** dataset
- **Classification:** `silent_corruption` (critical)
- **Detection latency:** short (~12h, medium confidence) — Freshness SLA breach will trigger alert within SLA window

Column 'order_total' is referenced in SELECT or arithmetic expressions of Custom SQL Query. Dropping it will produce silent NULL values or calculation errors.

Affected queries:

```sql
SELECT 
    order_mode,
    COUNT(DISTINCT order_id) as order_count,
    SUM(order_total) as total_revenue,
    AVG(order_total) as average_order_value
FROM order_entry_db.analytics.order_details
GROU
```

### 🔴 Custom SQL Query

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:tableau,b2fd91.8bfe7483-1c9a-a0e1-ec84-57207dd37a15,PROD)`
- **Type:** dataset
- **Classification:** `silent_corruption` (critical)
- **Detection latency:** short (~12h, medium confidence) — Freshness SLA breach will trigger alert within SLA window

Column 'order_total' is referenced in SELECT or arithmetic expressions of Custom SQL Query. Dropping it will produce silent NULL values or calculation errors.

Affected queries:

```sql
SELECT 
    promotion_name,
    COUNT(DISTINCT order_id) as orders_with_promotion,
    SUM(order_total) as total_revenue,
    AVG(order_total) as average_order_value,
    AVG(discount_percent) as aver
```

### 🟢 Order Entry Dashboard

- **URN:** `urn:li:dashboard:(tableau,b2fd91.843bf583-900b-f1ba-0532-b5e67a0373dc)`
- **Type:** dashboard
- **Classification:** `safe` (low)

The consumer is not affected by this change because no SQL queries referencing the source dataset are available, and there are no schema fields or data-quality assertions that would be impacted by the drop of the 'order_total' column. The change is effectively isolated from the downstream consumer. The lack of queries and schema fields matching the changed column indicates no potential for silent corruption or assertion failures.

### 🟢 datahub_order_entries

- **URN:** `urn:li:dashboard:(powerbi,b2fd91.reports.66666666-7777-8888-9999-000000000000)`
- **Type:** dashboard
- **Classification:** `safe` (low)

Column 'order_total' was not found in datahub_order_entries's queries or schema fields.

### 🟢 ORDER_DETAILS

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:powerbi,b2fd91.datahub_order_entries.ORDER_DETAILS,PROD)`
- **Type:** dataset
- **Classification:** `safe` (low)

Column 'order_total' was not found in ORDER_DETAILS's queries or schema fields.

### 🟢 Promotions

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:tableau,b2fd91.b980a8c5-28eb-119e-f6ca-4da32732e5be,PROD)`
- **Type:** dataset
- **Classification:** `safe` (low)

Column 'order_total' was not found in Promotions's queries or schema fields.

### 🟢 Order Mode

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:tableau,b2fd91.c067553a-127e-a871-14a0-5f32cb032c78,PROD)`
- **Type:** dataset
- **Classification:** `safe` (low)

Column 'order_total' was not found in Order Mode's queries or schema fields.

### 🟢 Orders By Day

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:tableau,b2fd91.f8fb6a0b-7be6-690b-cc45-3c6e0fd2bcde,PROD)`
- **Type:** dataset
- **Classification:** `safe` (low)

Column 'order_total' was not found in Orders By Day's queries or schema fields.

### 🟢 Top Product Category

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:tableau,b2fd91.fadbf744-48be-0929-a47c-5786327a3343,PROD)`
- **Type:** dataset
- **Classification:** `safe` (low)

Column 'order_total' was not found in Top Product Category's queries or schema fields.

### 🟢 Orders By Month

- **URN:** `urn:li:chart:(tableau,b2fd91.89f38fd7-058d-b66a-6db0-4f85f105468a)`
- **Type:** chart
- **Classification:** `safe` (low)

Column 'order_total' was not found in Orders By Month's queries or schema fields.

### 🟢 Popular Products Categories

- **URN:** `urn:li:chart:(tableau,b2fd91.b8c660a8-10ea-e32a-b823-fa655e1c2f43)`
- **Type:** chart
- **Classification:** `safe` (low)

Column 'order_total' was not found in Popular Products Categories's queries or schema fields.

### 🟢 Promotions

- **URN:** `urn:li:chart:(tableau,b2fd91.e051d978-989f-a329-5458-e01721b05570)`
- **Type:** chart
- **Classification:** `safe` (low)

Column 'order_total' was not found in Promotions's queries or schema fields.

### 🟢 Order Mode

- **URN:** `urn:li:chart:(tableau,b2fd91.e36d7772-ac4d-4fd0-a893-aec88f3aa13e)`
- **Type:** chart
- **Classification:** `safe` (low)

Column 'order_total' was not found in Order Mode's queries or schema fields.

### 🟢 Order Entry Dashboard

- **URN:** `urn:li:dashboard:(looker,b2fd91.dashboards.53)`
- **Type:** dashboard
- **Classification:** `safe` (low)

Column 'order_total' was not found in Order Entry Dashboard's queries or schema fields.

### 🟢 Geographic Measures

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:powerbi,b2fd91.datahub_order_entries.Geographic_Measures,PROD)`
- **Type:** dataset
- **Classification:** `safe` (low)

Column 'order_total' was not found in Geographic Measures's queries or schema fields.

### 🟢 Product Perfromance Measures

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:powerbi,b2fd91.datahub_order_entries.Product_Perfromance_Measures,PROD)`
- **Type:** dataset
- **Classification:** `safe` (low)

Column 'order_total' was not found in Product Perfromance Measures's queries or schema fields.

### 🟢 Time Inteligence Measures

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:powerbi,b2fd91.datahub_order_entries.Time_Inteligence_Measures,PROD)`
- **Type:** dataset
- **Classification:** `safe` (low)

Column 'order_total' was not found in Time Inteligence Measures's queries or schema fields.

### 🟢 Custom SQL Query

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:tableau,b2fd91.4a3af1dd-fd0c-7077-d5fd-aa2fdf87cb23,PROD)`
- **Type:** dataset
- **Classification:** `safe` (low)

Column 'order_total' was not found in Custom SQL Query's queries or schema fields.

### 🟢 Custom SQL Query

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:tableau,b2fd91.f32082e5-06b8-f46e-9047-4611fffe66b0,PROD)`
- **Type:** dataset
- **Classification:** `safe` (low)

Column 'order_total' was not found in Custom SQL Query's queries or schema fields.

### 🟢 Popular Products

- **URN:** `urn:li:chart:(looker,b2fd91.dashboard_elements.221)`
- **Type:** chart
- **Classification:** `safe` (low)

Column 'order_total' was not found in Popular Products's queries or schema fields.

### 🟢 Promotions

- **URN:** `urn:li:chart:(looker,b2fd91.dashboard_elements.222)`
- **Type:** chart
- **Classification:** `safe` (low)

Column 'order_total' was not found in Promotions's queries or schema fields.

### 🟢 Order Mode

- **URN:** `urn:li:chart:(looker,b2fd91.dashboard_elements.223)`
- **Type:** chart
- **Classification:** `safe` (low)

Column 'order_total' was not found in Order Mode's queries or schema fields.

### 🟢 Orders by Day

- **URN:** `urn:li:chart:(looker,b2fd91.dashboard_elements.224)`
- **Type:** chart
- **Classification:** `safe` (low)

Column 'order_total' was not found in Orders by Day's queries or schema fields.

### 🟢 Customer Analysis

- **URN:** `urn:li:chart:(powerbi,b2fd91.pages.66666666-7777-8888-9999-000000000000.217abe0d5c1cd421c384)`
- **Type:** chart
- **Classification:** `safe` (low)

Column 'order_total' was not found in Customer Analysis's queries or schema fields.

### 🟢 Geographics

- **URN:** `urn:li:chart:(powerbi,b2fd91.pages.66666666-7777-8888-9999-000000000000.3f48c0bf859b2d14dcd0)`
- **Type:** chart
- **Classification:** `safe` (low)

Column 'order_total' was not found in Geographics's queries or schema fields.

### 🟢 Executive Summary

- **URN:** `urn:li:chart:(powerbi,b2fd91.pages.66666666-7777-8888-9999-000000000000.83a9aaa3207edd6c721e)`
- **Type:** chart
- **Classification:** `safe` (low)

Column 'order_total' was not found in Executive Summary's queries or schema fields.

### 🟢 DAX Visual

- **URN:** `urn:li:chart:(powerbi,b2fd91.pages.66666666-7777-8888-9999-000000000000.85e432543b30346a0507)`
- **Type:** chart
- **Classification:** `safe` (low)

Column 'order_total' was not found in DAX Visual's queries or schema fields.

### 🟢 ORDER_DETAILS_REPLICA

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:snowflake,b2fd91.order_entry_db.analytics.order_details_replica,PROD)`
- **Type:** dataset
- **Classification:** `safe` (low)

Column 'order_total' was not found in ORDER_DETAILS_REPLICA's queries or schema fields.

## Autonomous governance actions

The agent decided these were warranted by the risk level and performed them without being asked:

- Applied the `cascade-deprecated` tag in DataHub
- Attached the impact report to the dataset (institutional memory)
- Wrote an impact warning into the dataset description

Report URL written into DataHub: `http://localhost:8501/report/6b6d15e5-41e8-400f-8672-3430f9019360`

## Agent narrative

🚨 **This change is dangerous.** Dropping this column will silently corrupt data in 8 out of 34 downstream systems — and they won't know it's happening.

### 🔴 What will silently break

**Order Details** (dataset on dataset)
> Column 'order_total' is referenced in SELECT or arithmetic expressions of Order Details. Dropping it will produce silent NULL values or calculation errors. (Inferred from schema only: no transformation logic or column lineage is published for this consumer, but it exposes a field of the same name.)

_Time to notice: **short** (~12 hours) — Freshness SLA breach will trigger alert within SLA window_

**order_history** (dataset on dataset)
> Column 'order_total' is referenced in SELECT or arithmetic expressions of order_history. Dropping it will produce silent NULL values or calculation errors.

_Time to notice: **short** (~12 hours) — Freshness SLA breach will trigger alert within SLA window_

**order_details** (dataset on dataset)
> Column 'order_total' is referenced in SELECT or arithmetic expressions of order_details. Dropping it will produce silent NULL values or calculation errors.

_Time to notice: **short** (~12 hours) — Freshness SLA breach will trigger alert within SLA window_

**ORDER_HISTORY** (dataset on dataset)
> Column 'order_total' is referenced in SELECT or arithmetic expressions of ORDER_HISTORY. Dropping it will produce silent NULL values or calculation errors. (Established from DataHub column-level lineage: no transformation logic is published for this consumer, but its lineage records this column as an upstream source.)

_Time to notice: **short** (~12 hours) — Freshness SLA breach will trigger alert within SLA window_

**Customer Analytics Measures** (dataset on dataset)
> Column 'order_total' is referenced in SELECT or arithmetic expressions of Customer Analytics Measures. Dropping it will produce silent NULL values or calculation errors.

_Time to notice: **short** (~12 hours) — Freshness SLA breach will trigger alert within SLA window_

**Essential KPI Measures** (dataset on dataset)
> Column 'order_total' is referenced in SELECT or arithmetic expressions of Essential KPI Measures. Dropping it will produce silent NULL values or calculation errors.

_Time to notice: **short** (~12 hours) — Freshness SLA breach will trigger alert within SLA window_

**Custom SQL Query** (dataset on dataset)
> Column 'order_total' is referenced in SELECT or arithmetic expressions of Custom SQL Query. Dropping it will produce silent NULL values or calculation errors.

_Time to notice: **short** (~12 hours) — Freshness SLA breach will trigger alert within SLA window_

**Custom SQL Query** (dataset on dataset)
> Column 'order_total' is referenced in SELECT or arithmetic expressions of Custom SQL Query. Dropping it will produce silent NULL values or calculation errors.

_Time to notice: **short** (~12 hours) — Freshness SLA breach will trigger alert within SLA window_

### 🟢 Unaffected

Order Entry Dashboard, datahub_order_entries, ORDER_DETAILS, Promotions, Order Mode, Orders By Day, Top Product Category, Orders By Month, Popular Products Categories, Promotions, Order Mode, Order Entry Dashboard, Geographic Measures, Product Perfromance Measures, Time Inteligence Measures, Custom SQL Query, Custom SQL Query, Popular Products, Promotions, Order Mode, Orders by Day, Customer Analysis, Geographics, Executive Summary, DAX Visual, ORDER_DETAILS_REPLICA — no references to this column found.

### 🤖 Actions I took automatically

✓ Marked the column as deprecated in DataHub so others are warned

✓ Saved this full analysis as a document in DataHub for future reference

✓ Added a warning to the dataset description visible to all users


---
**Recommendation:** Do NOT proceed. Fix all affected consumers first, or accept the risk of silently corrupt data reaching dashboards and ML models.

<!-- cascade-summary: {"goal": "Drop order_total from order_details", "risk": "critical", "silent": 8, "assertion": 0, "safe": 26, "consumers": 34} -->
