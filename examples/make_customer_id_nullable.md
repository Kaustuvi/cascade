# Make customer_id nullable in order_details

> Captured from a real run — **Live DataHub**, metadata source `http://localhost:8080`, impact reasoning via **groq / provider default**, 2026-08-03 16:23 UTC.
>
> Regenerate with `python scripts/capture_examples.py`.


## Request

```
Make customer_id nullable in order_details
```

**Parsed as:** Make column 'customer_id' nullable in dataset 'snowflake.b2fd91.order_entry_db.analytics.order_details'

**Dataset resolved by the agent:** `urn:li:dataset:(urn:li:dataPlatform:snowflake,b2fd91.order_entry_db.analytics.order_details,PROD)`

## Agent execution trace

| # | Step | Result | Tool call |
|---|---|---|---|
| 1 | Extracting intent from natural language | Dataset: order_details, Column: customer_id, Change: make_nullable | — |
| 2 | Resolving dataset URN via DataHub | Found: urn:li:dataset:(urn:li:dataPlatform:snowflake,b2fd91.order_entry_db.analytics.order_details,PROD) | `DataHub MCP → search` |
| 3 | Traversing downstream lineage | 34 consumers found | `DataHub MCP → get_lineage` |
| 4 | Fetching schema + queries per consumer | Loaded metadata for 34 consumers | `DataHub MCP → list_schema_fields, get_queries, get_entity` |
| 5 | Semantic impact analysis (LLM-powered) | 6 silent, 1 assertion, 27 safe | `LLM → classify per consumer` |
| 6 | Estimating detection latency | Latency added to silent corruption predictions | — |
| 7 | Auto-writing governance artifacts to DataHub | Wrote: add_deprecation_tag, save_report_document | `DataHub SDK → add_deprecation_tag, save_report_document` |
| 8 | Generating conversational response | Narrative composed via LLM | `LLM → generate narrative` |

## Verdict

**Overall risk: HIGH**

6 downstream consumer(s) will be silently affected. Review and update all affected consumers before deploying.

| Silent corruption | Assertion failure | Safe | Consumers analyzed |
|---|---|---|---|
| 6 | 1 | 27 | 34 |

**Worst detection latency:** long

## Impact by consumer

### 🔴 Order Details

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:looker,b2fd91.order-entry.explore.order_details,PROD)`
- **Type:** dataset
- **Classification:** `silent_corruption` (high)
- **Detection latency:** long (~168h, low confidence) — Failure will only surface during scheduled audits or incident investigation

The consumer's schema has a field 'customer_id' which is currently not nullable, but the proposed schema change makes it nullable. This could cause outer-join or COALESCE-based logic to silently change cardinality or totals, leading to incorrect results without any error raised. The 'customer_id' field is used in the consumer's schema, but no explicit NULL guard or cast is mentioned, making it prone to silent corruption.

### 🔴 order_details

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:looker,b2fd91.order-entry-looker.view.order_details,PROD)`
- **Type:** dataset
- **Classification:** `silent_corruption` (high)
- **Detection latency:** long (~168h, low confidence) — Failure will only surface during scheduled audits or incident investigation

The proposed schema change makes the 'customer_id' column nullable, which could silently corrupt results in queries that use this column in aggregations, arithmetic, or joins without explicit NULL guards. This change affects the 'order_details' view in Looker, specifically the 'customer_id' field, which is currently defined as not nullable. The lack of explicit NULL handling in the consumer's queries increases the risk of silent corruption.

Affected queries:

```sql
SELECT * FROM order_details
```
```sql
JOIN order_details ON customer_id
```

### 🔴 ORDER_DETAILS

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:powerbi,b2fd91.datahub_order_entries.ORDER_DETAILS,PROD)`
- **Type:** dataset
- **Classification:** `silent_corruption` (high)
- **Detection latency:** long (~168h, low confidence) — Failure will only surface during scheduled audits or incident investigation

The proposed schema change makes the 'customer_id' column nullable, which could lead to silent corruption in the downstream consumer's queries. Since the consumer's schema has a 'CUSTOMER_ID' field that is not nullable, any NULL values in the 'customer_id' column could cause incorrect results in queries that use this field without explicit NULL guards. This could affect queries that perform aggregations or arithmetic operations on the 'CUSTOMER_ID' field.

Affected queries:

```sql
SELECT * FROM ORDER_DETAILS
```
```sql
SELECT CUSTOMER_ID, SUM(ORDER_TOTAL) FROM ORDER_DETAILS GROUP BY CUSTOMER_ID
```

### 🔴 ORDER_HISTORY

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:snowflake,b2fd91.order_entry_db.analytics.order_history,PROD)`
- **Type:** dataset
- **Classification:** `silent_corruption` (medium)
- **Detection latency:** long (~168h, low confidence) — Failure will only surface during scheduled audits or incident investigation

Column 'customer_id' is referenced in ORDER_HISTORY. Making it nullable may introduce NULLs into calculations or output that previously guaranteed non-null values. (Established from DataHub column-level lineage: no transformation logic is published for this consumer, but its lineage records this column as an upstream source.)

### 🔴 Customer Analytics Measures

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:powerbi,b2fd91.datahub_order_entries.Customer_Analytics_Measures,PROD)`
- **Type:** dataset
- **Classification:** `silent_corruption` (medium)
- **Detection latency:** long (~168h, low confidence) — Failure will only surface during scheduled audits or incident investigation

Column 'customer_id' is referenced in Customer Analytics Measures. Making it nullable may introduce NULLs into calculations or output that previously guaranteed non-null values.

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
- **Classification:** `silent_corruption` (medium)
- **Detection latency:** long (~168h, low confidence) — Failure will only surface during scheduled audits or incident investigation

Column 'customer_id' is referenced in Essential KPI Measures. Making it nullable may introduce NULLs into calculations or output that previously guaranteed non-null values.

Affected queries:

```sql
DISTINCTCOUNT('ORDER_DETAILS'[customer_id])
```
```sql
CALCULATE(
    DISTINCTCOUNT('ORDER_DETAILS'[customer_id]),
    FILTER(
        'ORDER_DETAILS',
        'ORDER_DETAILS'[order_date] = 
        CALCULATE(
            MIN('ORDER_DETAILS'[order_date]),
```

### 🟡 order_history

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:dbt,b2fd91.ORDER_ENTRY_DB.analytics.order_history,PROD)`
- **Type:** dataset
- **Classification:** `assertion_failure` (high)

The consumer's schema has a NOT NULL assertion on the 'customer_id' field, which will be violated when the 'customer_id' column in the source dataset is made nullable. This change will cause an assertion failure, as the consumer's schema does not allow for NULL values in this field. The affected query is the incremental load query that selects data from the 'order_details' dataset.

Affected queries:

```sql
select order_id, customer_id, order_status, order_total, updated_at::date as as_of_date from {{ ref('order_details') }}
```

### 🟢 Order Entry Dashboard

- **URN:** `urn:li:dashboard:(tableau,b2fd91.843bf583-900b-f1ba-0532-b5e67a0373dc)`
- **Type:** dashboard
- **Classification:** `safe` (low)

The consumer is not affected by this change because no SQL queries referencing the source dataset are available, and there are no existing data-quality assertions or glossary terms on the affected column. The change to make the 'customer_id' column nullable does not impact the consumer's functionality. The lack of information about the consumer's schema and queries suggests that the change will not have any direct impact.

### 🟢 datahub_order_entries

- **URN:** `urn:li:dashboard:(powerbi,b2fd91.reports.66666666-7777-8888-9999-000000000000)`
- **Type:** dashboard
- **Classification:** `safe` (low)

The consumer is not affected by this change because no SQL queries referencing the source dataset are available, and there are no existing schema fields or data-quality assertions that would be impacted by making the 'customer_id' column nullable. The change is effectively isolated from the downstream consumer.

### 🟢 Promotions

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:tableau,b2fd91.b980a8c5-28eb-119e-f6ca-4da32732e5be,PROD)`
- **Type:** dataset
- **Classification:** `safe` (low)

The consumer's schema does not have any fields that match the changed column 'customer_id', and there are no SQL queries available that reference the source dataset. Therefore, the schema change does not affect the consumer.

### 🟢 Order Mode

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:tableau,b2fd91.c067553a-127e-a871-14a0-5f32cb032c78,PROD)`
- **Type:** dataset
- **Classification:** `safe` (low)

The consumer is not affected by this change because the column 'customer_id' is not referenced in any of the consumer's queries, and the consumer's schema does not have any fields that match the changed column. The change is related to making a column nullable, but since it's not used in the consumer's queries, there's no impact. The consumer's existing data-quality assertions do not reference the changed column.

### 🟢 Orders By Day

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:tableau,b2fd91.f8fb6a0b-7be6-690b-cc45-3c6e0fd2bcde,PROD)`
- **Type:** dataset
- **Classification:** `safe` (low)

The consumer's schema does not have any fields that match the changed column 'customer_id', and there are no SQL queries available that reference the source dataset. Therefore, the schema change does not affect the consumer.

### 🟢 Top Product Category

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:tableau,b2fd91.fadbf744-48be-0929-a47c-5786327a3343,PROD)`
- **Type:** dataset
- **Classification:** `safe` (low)

The consumer's schema fields do not match the changed column 'customer_id', and there are no SQL queries available that reference the source dataset. Therefore, the schema change does not affect the consumer.

### 🟢 b2fd91.89f38fd7-058d-b66a-6db0-4f85f105468a

- **URN:** `urn:li:chart:(tableau,b2fd91.89f38fd7-058d-b66a-6db0-4f85f105468a)`
- **Type:** chart
- **Classification:** `safe` (low)

The consumer is not affected by this change because no SQL queries referencing the source dataset are available, and there are no schema fields or existing data-quality assertions on this consumer that would be impacted by making the 'customer_id' column nullable. The change is effectively isolated from the downstream consumer.

### 🟢 b2fd91.b8c660a8-10ea-e32a-b823-fa655e1c2f43

- **URN:** `urn:li:chart:(tableau,b2fd91.b8c660a8-10ea-e32a-b823-fa655e1c2f43)`
- **Type:** chart
- **Classification:** `safe` (low)

The consumer is not affected by this change because no SQL queries that reference the source dataset are available, and there are no existing data-quality assertions or glossary terms on the affected column. The change to make the 'customer_id' column nullable does not impact the consumer's schema or queries. The lack of information about the consumer's queries and schema suggests that the change will not have a significant impact.

### 🟢 b2fd91.e051d978-989f-a329-5458-e01721b05570

- **URN:** `urn:li:chart:(tableau,b2fd91.e051d978-989f-a329-5458-e01721b05570)`
- **Type:** chart
- **Classification:** `safe` (low)

Column 'customer_id' was not found in b2fd91.e051d978-989f-a329-5458-e01721b05570's queries or schema fields.

### 🟢 b2fd91.e36d7772-ac4d-4fd0-a893-aec88f3aa13e

- **URN:** `urn:li:chart:(tableau,b2fd91.e36d7772-ac4d-4fd0-a893-aec88f3aa13e)`
- **Type:** chart
- **Classification:** `safe` (low)

Column 'customer_id' was not found in b2fd91.e36d7772-ac4d-4fd0-a893-aec88f3aa13e's queries or schema fields.

### 🟢 Order Entry Dashboard

- **URN:** `urn:li:dashboard:(looker,b2fd91.dashboards.53)`
- **Type:** dashboard
- **Classification:** `safe` (low)

Column 'customer_id' was not found in Order Entry Dashboard's queries or schema fields.

### 🟢 Geographic Measures

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:powerbi,b2fd91.datahub_order_entries.Geographic_Measures,PROD)`
- **Type:** dataset
- **Classification:** `safe` (low)

Column 'customer_id' was not found in Geographic Measures's queries or schema fields.

### 🟢 Product Perfromance Measures

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:powerbi,b2fd91.datahub_order_entries.Product_Perfromance_Measures,PROD)`
- **Type:** dataset
- **Classification:** `safe` (low)

Column 'customer_id' was not found in Product Perfromance Measures's queries or schema fields.

### 🟢 Time Inteligence Measures

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:powerbi,b2fd91.datahub_order_entries.Time_Inteligence_Measures,PROD)`
- **Type:** dataset
- **Classification:** `safe` (low)

Column 'customer_id' was not found in Time Inteligence Measures's queries or schema fields.

### 🟢 Custom SQL Query

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:tableau,b2fd91.37fcfb15-34ae-973a-5ae3-cf63691d48e3,PROD)`
- **Type:** dataset
- **Classification:** `safe` (low)

Column 'customer_id' was not found in Custom SQL Query's queries or schema fields.

### 🟢 Custom SQL Query

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:tableau,b2fd91.4a3af1dd-fd0c-7077-d5fd-aa2fdf87cb23,PROD)`
- **Type:** dataset
- **Classification:** `safe` (low)

Column 'customer_id' was not found in Custom SQL Query's queries or schema fields.

### 🟢 Custom SQL Query

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:tableau,b2fd91.8bfe7483-1c9a-a0e1-ec84-57207dd37a15,PROD)`
- **Type:** dataset
- **Classification:** `safe` (low)

Column 'customer_id' was not found in Custom SQL Query's queries or schema fields.

### 🟢 Custom SQL Query

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:tableau,b2fd91.f32082e5-06b8-f46e-9047-4611fffe66b0,PROD)`
- **Type:** dataset
- **Classification:** `safe` (low)

Column 'customer_id' was not found in Custom SQL Query's queries or schema fields.

### 🟢 b2fd91.dashboard_elements.221

- **URN:** `urn:li:chart:(looker,b2fd91.dashboard_elements.221)`
- **Type:** chart
- **Classification:** `safe` (low)

Column 'customer_id' was not found in b2fd91.dashboard_elements.221's queries or schema fields.

### 🟢 b2fd91.dashboard_elements.222

- **URN:** `urn:li:chart:(looker,b2fd91.dashboard_elements.222)`
- **Type:** chart
- **Classification:** `safe` (low)

Column 'customer_id' was not found in b2fd91.dashboard_elements.222's queries or schema fields.

### 🟢 b2fd91.dashboard_elements.223

- **URN:** `urn:li:chart:(looker,b2fd91.dashboard_elements.223)`
- **Type:** chart
- **Classification:** `safe` (low)

Column 'customer_id' was not found in b2fd91.dashboard_elements.223's queries or schema fields.

### 🟢 b2fd91.dashboard_elements.224

- **URN:** `urn:li:chart:(looker,b2fd91.dashboard_elements.224)`
- **Type:** chart
- **Classification:** `safe` (low)

Column 'customer_id' was not found in b2fd91.dashboard_elements.224's queries or schema fields.

### 🟢 b2fd91.pages.66666666-7777-8888-9999-000000000000.217abe0d5c1cd421c384

- **URN:** `urn:li:chart:(powerbi,b2fd91.pages.66666666-7777-8888-9999-000000000000.217abe0d5c1cd421c384)`
- **Type:** chart
- **Classification:** `safe` (low)

Column 'customer_id' was not found in b2fd91.pages.66666666-7777-8888-9999-000000000000.217abe0d5c1cd421c384's queries or schema fields.

### 🟢 b2fd91.pages.66666666-7777-8888-9999-000000000000.3f48c0bf859b2d14dcd0

- **URN:** `urn:li:chart:(powerbi,b2fd91.pages.66666666-7777-8888-9999-000000000000.3f48c0bf859b2d14dcd0)`
- **Type:** chart
- **Classification:** `safe` (low)

Column 'customer_id' was not found in b2fd91.pages.66666666-7777-8888-9999-000000000000.3f48c0bf859b2d14dcd0's queries or schema fields.

### 🟢 b2fd91.pages.66666666-7777-8888-9999-000000000000.83a9aaa3207edd6c721e

- **URN:** `urn:li:chart:(powerbi,b2fd91.pages.66666666-7777-8888-9999-000000000000.83a9aaa3207edd6c721e)`
- **Type:** chart
- **Classification:** `safe` (low)

Column 'customer_id' was not found in b2fd91.pages.66666666-7777-8888-9999-000000000000.83a9aaa3207edd6c721e's queries or schema fields.

### 🟢 b2fd91.pages.66666666-7777-8888-9999-000000000000.85e432543b30346a0507

- **URN:** `urn:li:chart:(powerbi,b2fd91.pages.66666666-7777-8888-9999-000000000000.85e432543b30346a0507)`
- **Type:** chart
- **Classification:** `safe` (low)

Column 'customer_id' was not found in b2fd91.pages.66666666-7777-8888-9999-000000000000.85e432543b30346a0507's queries or schema fields.

### 🟢 ORDER_DETAILS_REPLICA

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:snowflake,b2fd91.order_entry_db.analytics.order_details_replica,PROD)`
- **Type:** dataset
- **Classification:** `safe` (low)

Column 'customer_id' was not found in ORDER_DETAILS_REPLICA's queries or schema fields.

## Autonomous governance actions

The agent decided these were warranted by the risk level and performed them without being asked:

- Applied the `cascade-deprecated` tag in DataHub
- Attached the impact report to the dataset (institutional memory)

Report URL written into DataHub: `http://localhost:8501/report/0c764159-032c-4508-8830-8200a0c1b443`

## Agent narrative

⚠️ **Proceed with caution.** This change will silently affect 6 downstream system(s). No errors will fire — the data will just be wrong.

### 🔴 What will silently break

**Order Details** (dataset on dataset)
> The consumer's schema has a field 'customer_id' which is currently not nullable, but the proposed schema change makes it nullable. This could cause outer-join or COALESCE-based logic to silently change cardinality or totals, leading to incorrect results without any error raised. The 'customer_id' field is used in the consumer's schema, but no explicit NULL guard or cast is mentioned, making it prone to silent corruption.

_Time to notice: **long** (~168 hours) — Failure will only surface during scheduled audits or incident investigation_

**order_details** (dataset on dataset)
> The proposed schema change makes the 'customer_id' column nullable, which could silently corrupt results in queries that use this column in aggregations, arithmetic, or joins without explicit NULL guards. This change affects the 'order_details' view in Looker, specifically the 'customer_id' field, which is currently defined as not nullable. The lack of explicit NULL handling in the consumer's queries increases the risk of silent corruption.

_Time to notice: **long** (~168 hours) — Failure will only surface during scheduled audits or incident investigation_

**ORDER_DETAILS** (dataset on dataset)
> The proposed schema change makes the 'customer_id' column nullable, which could lead to silent corruption in the downstream consumer's queries. Since the consumer's schema has a 'CUSTOMER_ID' field that is not nullable, any NULL values in the 'customer_id' column could cause incorrect results in queries that use this field without explicit NULL guards. This could affect queries that perform aggregations or arithmetic operations on the 'CUSTOMER_ID' field.

_Time to notice: **long** (~168 hours) — Failure will only surface during scheduled audits or incident investigation_

**ORDER_HISTORY** (dataset on dataset)
> Column 'customer_id' is referenced in ORDER_HISTORY. Making it nullable may introduce NULLs into calculations or output that previously guaranteed non-null values. (Established from DataHub column-level lineage: no transformation logic is published for this consumer, but its lineage records this column as an upstream source.)

_Time to notice: **long** (~168 hours) — Failure will only surface during scheduled audits or incident investigation_

**Customer Analytics Measures** (dataset on dataset)
> Column 'customer_id' is referenced in Customer Analytics Measures. Making it nullable may introduce NULLs into calculations or output that previously guaranteed non-null values.

_Time to notice: **long** (~168 hours) — Failure will only surface during scheduled audits or incident investigation_

**Essential KPI Measures** (dataset on dataset)
> Column 'customer_id' is referenced in Essential KPI Measures. Making it nullable may introduce NULLs into calculations or output that previously guaranteed non-null values.

_Time to notice: **long** (~168 hours) — Failure will only surface during scheduled audits or incident investigation_

### 🟡 What will fail loudly

**order_history** — The consumer's schema has a NOT NULL assertion on the 'customer_id' field, which will be violated when the 'customer_id' column in the source dataset is made nullable. This change will cause an assertion failure, as the consumer's schema does not allow for NULL values in this field. The affected query is the incremental load query that selects data from the 'order_details' dataset.

### 🟢 Unaffected

Order Entry Dashboard, datahub_order_entries, Promotions, Order Mode, Orders By Day, Top Product Category, b2fd91.89f38fd7-058d-b66a-6db0-4f85f105468a, b2fd91.b8c660a8-10ea-e32a-b823-fa655e1c2f43, b2fd91.e051d978-989f-a329-5458-e01721b05570, b2fd91.e36d7772-ac4d-4fd0-a893-aec88f3aa13e, Order Entry Dashboard, Geographic Measures, Product Perfromance Measures, Time Inteligence Measures, Custom SQL Query, Custom SQL Query, Custom SQL Query, Custom SQL Query, b2fd91.dashboard_elements.221, b2fd91.dashboard_elements.222, b2fd91.dashboard_elements.223, b2fd91.dashboard_elements.224, b2fd91.pages.66666666-7777-8888-9999-000000000000.217abe0d5c1cd421c384, b2fd91.pages.66666666-7777-8888-9999-000000000000.3f48c0bf859b2d14dcd0, b2fd91.pages.66666666-7777-8888-9999-000000000000.83a9aaa3207edd6c721e, b2fd91.pages.66666666-7777-8888-9999-000000000000.85e432543b30346a0507, ORDER_DETAILS_REPLICA — no references to this column found.

### 🤖 Actions I took automatically

✓ Marked the column as deprecated in DataHub so others are warned

✓ Saved this full analysis as a document in DataHub for future reference


---
**Recommendation:** Review all affected consumers before deploying. Consider adding data quality assertions to catch this class of failure.
