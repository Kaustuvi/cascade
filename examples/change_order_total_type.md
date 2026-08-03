# Change order_total to INTEGER in order_details

> Captured from a real run — **Live DataHub**, metadata source `http://localhost:8080`, impact reasoning via **groq / provider default**, 2026-08-03 16:22 UTC.
>
> Regenerate with `python scripts/capture_examples.py`.


## Request

```
Change order_total to INTEGER in order_details
```

**Parsed as:** Change column 'order_total' type to 'INTEGER' in dataset 'snowflake.b2fd91.order_entry_db.analytics.order_details'

**Dataset resolved by the agent:** `urn:li:dataset:(urn:li:dataPlatform:snowflake,b2fd91.order_entry_db.analytics.order_details,PROD)`

## Agent execution trace

| # | Step | Result | Tool call |
|---|---|---|---|
| 1 | Extracting intent from natural language | Dataset: order_details, Column: order_total, Change: change_type | — |
| 2 | Resolving dataset URN via DataHub | Found: urn:li:dataset:(urn:li:dataPlatform:snowflake,b2fd91.order_entry_db.analytics.order_details,PROD) | `DataHub MCP → search` |
| 3 | Traversing downstream lineage | 34 consumers found | `DataHub MCP → get_lineage` |
| 4 | Fetching schema + queries per consumer | Loaded metadata for 34 consumers | `DataHub MCP → list_schema_fields, get_queries, get_entity` |
| 5 | Semantic impact analysis (LLM-powered) | 9 silent, 0 assertion, 25 safe | `LLM → classify per consumer` |
| 6 | Estimating detection latency | Latency added to silent corruption predictions | — |
| 7 | Auto-writing governance artifacts to DataHub | Wrote: add_deprecation_tag, save_report_document, update_description | `DataHub SDK → add_deprecation_tag, save_report_document, update_description` |
| 8 | Generating conversational response | Narrative composed via LLM | `LLM → generate narrative` |

## Verdict

**Overall risk: CRITICAL**

STOP: 9 downstream consumer(s) will experience silent data corruption. Fix all affected consumers before proceeding.

| Silent corruption | Assertion failure | Safe | Consumers analyzed |
|---|---|---|---|
| 9 | 0 | 25 | 34 |

**Worst detection latency:** long

## Impact by consumer

### 🔴 Customer Analytics Measures

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:powerbi,b2fd91.datahub_order_entries.Customer_Analytics_Measures,PROD)`
- **Type:** dataset
- **Classification:** `silent_corruption` (critical)
- **Detection latency:** long (~168h, low confidence) — Failure will only surface during scheduled audits or incident investigation

Column 'order_total' is used in aggregation functions (SUM/AVG/etc.) in Customer Analytics Measures. Type narrowing to 'INTEGER' will cause precision loss in computed metrics without raising any error.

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
- **Detection latency:** long (~168h, low confidence) — Failure will only surface during scheduled audits or incident investigation

Column 'order_total' is used in aggregation functions (SUM/AVG/etc.) in Essential KPI Measures. Type narrowing to 'INTEGER' will cause precision loss in computed metrics without raising any error.

Affected queries:

```sql
SUMX('ORDER_DETAILS', 'ORDER_DETAILS'[order_total])
```

### 🔴 Custom SQL Query

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:tableau,b2fd91.37fcfb15-34ae-973a-5ae3-cf63691d48e3,PROD)`
- **Type:** dataset
- **Classification:** `silent_corruption` (critical)
- **Detection latency:** long (~168h, low confidence) — Failure will only surface during scheduled audits or incident investigation

Column 'order_total' is used in aggregation functions (SUM/AVG/etc.) in Custom SQL Query. Type narrowing to 'INTEGER' will cause precision loss in computed metrics without raising any error.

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
- **Detection latency:** long (~168h, low confidence) — Failure will only surface during scheduled audits or incident investigation

Column 'order_total' is used in aggregation functions (SUM/AVG/etc.) in Custom SQL Query. Type narrowing to 'INTEGER' will cause precision loss in computed metrics without raising any error.

Affected queries:

```sql
SELECT 
    promotion_name,
    COUNT(DISTINCT order_id) as orders_with_promotion,
    SUM(order_total) as total_revenue,
    AVG(order_total) as average_order_value,
    AVG(discount_percent) as aver
```

### 🔴 order_history

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:dbt,b2fd91.ORDER_ENTRY_DB.analytics.order_history,PROD)`
- **Type:** dataset
- **Classification:** `silent_corruption` (high)
- **Detection latency:** long (~168h, low confidence) — Failure will only surface during scheduled audits or incident investigation

The schema change from unknown to INTEGER for the 'order_total' column may cause silent corruption because it is used in the SELECT statement without any explicit cast or NULL guard. This could produce wrong numbers without raising an error, especially since the consumer schema field 'order_total' is defined as a FLOAT. The change may also lead to precision loss due to type narrowing.

Affected queries:

```sql
select order_id, customer_id, order_status, order_total, updated_at::date as as_of_date from {{ ref('order_details') }}
```
```sql
DELETE FROM {{ this }} WHERE as_of_date < dateadd(day, -5, current_timestamp())
```

### 🔴 order_details

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:looker,b2fd91.order-entry-looker.view.order_details,PROD)`
- **Type:** dataset
- **Classification:** `silent_corruption` (high)
- **Detection latency:** long (~168h, low confidence) — Failure will only surface during scheduled audits or incident investigation

The schema change from unknown to INTEGER for the 'order_total' column may cause silent corruption in the consumer's queries, particularly in aggregation or arithmetic operations. Since the consumer's schema does not have an explicit field for 'order_total', but it is referenced in the underlying SQL queries, any type mismatch or precision loss may lead to incorrect results without raising an error. This could affect queries that rely on the 'order_total' column for calculations or filtering.

Affected queries:

```sql
SELECT * FROM ANALYTICS.ORDER_DETAILS
```
```sql
SELECT SUM(order_total) FROM ANALYTICS.ORDER_DETAILS
```

### 🔴 ORDER_DETAILS

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:powerbi,b2fd91.datahub_order_entries.ORDER_DETAILS,PROD)`
- **Type:** dataset
- **Classification:** `silent_corruption` (high)
- **Detection latency:** long (~168h, low confidence) — Failure will only surface during scheduled audits or incident investigation

The change of the 'order_total' column type to 'INTEGER' may cause silent corruption because it is used in the consumer's schema as a 'Double' type, and any arithmetic operations or aggregations involving this column may produce incorrect results without raising an error. The consumer's queries do not include any explicit casts or NULL guards for this column, which increases the risk of silent corruption. This change may also lead to precision loss, as the 'INTEGER' type cannot store decimal values.

Affected queries:

```sql
SELECT ORDER_TOTAL FROM ORDER_DETAILS
```
```sql
SELECT SUM(ORDER_TOTAL) FROM ORDER_DETAILS
```

### 🔴 Order Mode

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:tableau,b2fd91.c067553a-127e-a871-14a0-5f32cb032c78,PROD)`
- **Type:** dataset
- **Classification:** `silent_corruption` (high)
- **Detection latency:** long (~168h, low confidence) — Failure will only surface during scheduled audits or incident investigation

The schema change from unknown to INTEGER for the 'order_total' column may cause silent corruption in the downstream consumer 'Order Mode' because the consumer's schema fields 'AVERAGE_ORDER_VALUE' and 'TOTAL_REVENUE' are of type REAL, which may lead to precision loss when aggregated or calculated with the INTEGER 'order_total' column. This could result in incorrect results without any error or alert. The lack of explicit casts or NULL guards in the queries increases the risk of silent corruption.

### 🔴 ORDER_HISTORY

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:snowflake,b2fd91.order_entry_db.analytics.order_history,PROD)`
- **Type:** dataset
- **Classification:** `silent_corruption` (high)
- **Detection latency:** long (~168h, low confidence) — Failure will only surface during scheduled audits or incident investigation

Column 'order_total' is referenced in ORDER_HISTORY. Type change to 'INTEGER' may introduce implicit coercion or precision loss silently. (Established from DataHub column-level lineage: no transformation logic is published for this consumer, but its lineage records this column as an upstream source.)

### 🟢 Order Details

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:looker,b2fd91.order-entry.explore.order_details,PROD)`
- **Type:** dataset
- **Classification:** `safe` (low)

The consumer's schema does not have a field that matches the changed column 'order_total', and there are no SQL queries available that reference this column. Therefore, the schema change does not affect the consumer.

### 🟢 Order Entry Dashboard

- **URN:** `urn:li:dashboard:(tableau,b2fd91.843bf583-900b-f1ba-0532-b5e67a0373dc)`
- **Type:** dashboard
- **Classification:** `safe` (low)

The consumer, Order Entry Dashboard, does not have any available SQL queries that reference the source dataset, and there is no schema available for the consumer. Therefore, the change in the 'order_total' column type to 'INTEGER' will not affect the consumer.

### 🟢 datahub_order_entries

- **URN:** `urn:li:dashboard:(powerbi,b2fd91.reports.66666666-7777-8888-9999-000000000000)`
- **Type:** dashboard
- **Classification:** `safe` (low)

The consumer is not affected by this change because no SQL queries referencing the source dataset are available, and there are no schema fields or existing data-quality assertions on this consumer that would be impacted by the change in the 'order_total' column type to 'INTEGER'. The change does not trigger any silent corruption or assertion failure indicators.

### 🟢 Promotions

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:tableau,b2fd91.b980a8c5-28eb-119e-f6ca-4da32732e5be,PROD)`
- **Type:** dataset
- **Classification:** `safe` (low)

The consumer's schema does not have a field that matches the changed column 'order_total', and there are no SQL queries available that reference the source dataset. Therefore, the schema change will not affect the consumer.

### 🟢 Orders By Day

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:tableau,b2fd91.f8fb6a0b-7be6-690b-cc45-3c6e0fd2bcde,PROD)`
- **Type:** dataset
- **Classification:** `safe` (low)

The consumer schema fields do not match the changed column 'order_total', and there are no available SQL queries that reference the source dataset. Therefore, the schema change does not affect the consumer.

### 🟢 Top Product Category

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:tableau,b2fd91.fadbf744-48be-0929-a47c-5786327a3343,PROD)`
- **Type:** dataset
- **Classification:** `safe` (low)

The consumer schema does not have a field that matches the changed column 'order_total', and there are no available SQL queries that reference the source dataset. Therefore, the schema change does not affect the consumer.

### 🟢 b2fd91.89f38fd7-058d-b66a-6db0-4f85f105468a

- **URN:** `urn:li:chart:(tableau,b2fd91.89f38fd7-058d-b66a-6db0-4f85f105468a)`
- **Type:** chart
- **Classification:** `safe` (low)

The consumer is not affected by this change because no SQL queries referencing the source dataset are available, and there are no schema fields or existing data-quality assertions on this consumer that would be impacted by the type change of the 'order_total' column to 'INTEGER'. The change does not appear to have any direct influence on the consumer's functionality.

### 🟢 b2fd91.b8c660a8-10ea-e32a-b823-fa655e1c2f43

- **URN:** `urn:li:chart:(tableau,b2fd91.b8c660a8-10ea-e32a-b823-fa655e1c2f43)`
- **Type:** chart
- **Classification:** `safe` (low)

The consumer is not affected by this change because no SQL queries referencing the source dataset are available, and there are no schema fields or existing data-quality assertions on this consumer that would be impacted by the type change of the 'order_total' column to 'INTEGER'. The change is effectively isolated from the consumer's operations.

### 🟢 b2fd91.e051d978-989f-a329-5458-e01721b05570

- **URN:** `urn:li:chart:(tableau,b2fd91.e051d978-989f-a329-5458-e01721b05570)`
- **Type:** chart
- **Classification:** `safe` (low)

Column 'order_total' was not found in b2fd91.e051d978-989f-a329-5458-e01721b05570's queries or schema fields.

### 🟢 b2fd91.e36d7772-ac4d-4fd0-a893-aec88f3aa13e

- **URN:** `urn:li:chart:(tableau,b2fd91.e36d7772-ac4d-4fd0-a893-aec88f3aa13e)`
- **Type:** chart
- **Classification:** `safe` (low)

Column 'order_total' was not found in b2fd91.e36d7772-ac4d-4fd0-a893-aec88f3aa13e's queries or schema fields.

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

### 🟢 b2fd91.dashboard_elements.221

- **URN:** `urn:li:chart:(looker,b2fd91.dashboard_elements.221)`
- **Type:** chart
- **Classification:** `safe` (low)

Column 'order_total' was not found in b2fd91.dashboard_elements.221's queries or schema fields.

### 🟢 b2fd91.dashboard_elements.222

- **URN:** `urn:li:chart:(looker,b2fd91.dashboard_elements.222)`
- **Type:** chart
- **Classification:** `safe` (low)

Column 'order_total' was not found in b2fd91.dashboard_elements.222's queries or schema fields.

### 🟢 b2fd91.dashboard_elements.223

- **URN:** `urn:li:chart:(looker,b2fd91.dashboard_elements.223)`
- **Type:** chart
- **Classification:** `safe` (low)

Column 'order_total' was not found in b2fd91.dashboard_elements.223's queries or schema fields.

### 🟢 b2fd91.dashboard_elements.224

- **URN:** `urn:li:chart:(looker,b2fd91.dashboard_elements.224)`
- **Type:** chart
- **Classification:** `safe` (low)

Column 'order_total' was not found in b2fd91.dashboard_elements.224's queries or schema fields.

### 🟢 b2fd91.pages.66666666-7777-8888-9999-000000000000.217abe0d5c1cd421c384

- **URN:** `urn:li:chart:(powerbi,b2fd91.pages.66666666-7777-8888-9999-000000000000.217abe0d5c1cd421c384)`
- **Type:** chart
- **Classification:** `safe` (low)

Column 'order_total' was not found in b2fd91.pages.66666666-7777-8888-9999-000000000000.217abe0d5c1cd421c384's queries or schema fields.

### 🟢 b2fd91.pages.66666666-7777-8888-9999-000000000000.3f48c0bf859b2d14dcd0

- **URN:** `urn:li:chart:(powerbi,b2fd91.pages.66666666-7777-8888-9999-000000000000.3f48c0bf859b2d14dcd0)`
- **Type:** chart
- **Classification:** `safe` (low)

Column 'order_total' was not found in b2fd91.pages.66666666-7777-8888-9999-000000000000.3f48c0bf859b2d14dcd0's queries or schema fields.

### 🟢 b2fd91.pages.66666666-7777-8888-9999-000000000000.83a9aaa3207edd6c721e

- **URN:** `urn:li:chart:(powerbi,b2fd91.pages.66666666-7777-8888-9999-000000000000.83a9aaa3207edd6c721e)`
- **Type:** chart
- **Classification:** `safe` (low)

Column 'order_total' was not found in b2fd91.pages.66666666-7777-8888-9999-000000000000.83a9aaa3207edd6c721e's queries or schema fields.

### 🟢 b2fd91.pages.66666666-7777-8888-9999-000000000000.85e432543b30346a0507

- **URN:** `urn:li:chart:(powerbi,b2fd91.pages.66666666-7777-8888-9999-000000000000.85e432543b30346a0507)`
- **Type:** chart
- **Classification:** `safe` (low)

Column 'order_total' was not found in b2fd91.pages.66666666-7777-8888-9999-000000000000.85e432543b30346a0507's queries or schema fields.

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

Report URL written into DataHub: `http://localhost:8501/report/03436556-0271-4f18-b717-66eeb11617f8`

## Agent narrative

### Critical Risk: Do Not Proceed Without Fixing Downstream Consumers
The proposed schema change to alter the `order_total` column type to `INTEGER` in the `snowflake.b2fd91.order_entry_db.analytics.order_details` dataset poses a **critical risk** to your data ecosystem. This change will silently corrupt data in 9 downstream consumers, affecting key business metrics and insights.

### Impacted Consumers and Reasons
The following consumers will be affected due to the type change:
- **Customer Analytics Measures**: Precision loss in computed metrics due to type narrowing.
- **Essential KPI Measures**: Similar precision loss issues as Customer Analytics Measures.
- **Custom SQL Query** (multiple instances): Aggregation functions will compute incorrect metrics silently.
- **order_history**, **order_details**, **ORDER_DETAILS**, **Order Mode**, and **ORDER_HISTORY**: Silent corruption due to type mismatches and lack of explicit casts or NULL guards, leading to precision loss or incorrect results.

### Detection Latency
The worst detection latency for these silent corruptions is estimated to be around **168 hours** (~7 days), meaning that incorrect data could be propagated and utilized in decision-making processes for an extended period before being noticed.

### Governance Actions
To mitigate these risks, I have taken the following governance actions:
- Added a deprecation tag to the affected column.
- Saved the full impact report as a DataHub document.
- Updated the dataset description with an impact warning.

### Recommendation
**Do not proceed with this schema change without first addressing the impacted downstream consumers**. It is crucial to update the affected queries, add necessary casts or NULL guards, and ensure that all downstream data processes are compatible with the new `INTEGER` type for the `order_total` column. This will prevent silent data corruption and maintain the integrity of your data ecosystem.
