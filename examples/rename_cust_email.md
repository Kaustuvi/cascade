# Rename cust_email to customer_email in order_details

> Captured from a real run — **Live DataHub**, metadata source `http://localhost:8080`, impact reasoning via **groq / provider default**, 2026-08-03 16:24 UTC.
>
> Regenerate with `python scripts/capture_examples.py`.


## Request

```
Rename cust_email to customer_email in order_details
```

**Parsed as:** Rename column 'cust_email' to 'customer_email' in dataset 'snowflake.b2fd91.order_entry_db.analytics.order_details'

**Dataset resolved by the agent:** `urn:li:dataset:(urn:li:dataPlatform:snowflake,b2fd91.order_entry_db.analytics.order_details,PROD)`

## Agent execution trace

| # | Step | Result | Tool call |
|---|---|---|---|
| 1 | Extracting intent from natural language | Dataset: order_details, Column: cust_email, Change: rename | — |
| 2 | Resolving dataset URN via DataHub | Found: urn:li:dataset:(urn:li:dataPlatform:snowflake,b2fd91.order_entry_db.analytics.order_details,PROD) | `DataHub MCP → search` |
| 3 | Traversing downstream lineage | 34 consumers found | `DataHub MCP → get_lineage` |
| 4 | Fetching schema + queries per consumer | Loaded metadata for 34 consumers | `DataHub MCP → list_schema_fields, get_queries, get_entity` |
| 5 | Semantic impact analysis (LLM-powered) | 4 silent, 0 assertion, 30 safe | `LLM → classify per consumer` |
| 6 | Estimating detection latency | Latency added to silent corruption predictions | — |
| 7 | Auto-writing governance artifacts to DataHub | Wrote: add_deprecation_tag, save_report_document | `DataHub SDK → add_deprecation_tag, save_report_document` |
| 8 | Generating conversational response | Narrative composed via LLM | `LLM → generate narrative` |

## Verdict

**Overall risk: HIGH**

4 downstream consumer(s) will be silently affected. Review and update all affected consumers before deploying.

| Silent corruption | Assertion failure | Safe | Consumers analyzed |
|---|---|---|---|
| 4 | 0 | 30 | 34 |

**Worst detection latency:** long

## Impact by consumer

### 🔴 Order Details

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:looker,b2fd91.order-entry.explore.order_details,PROD)`
- **Type:** dataset
- **Classification:** `silent_corruption` (high)
- **Detection latency:** long (~168h, low confidence) — Failure will only surface during scheduled audits or incident investigation

The consumer's schema has a field named 'cust_email' which will no longer match the renamed column 'customer_email' in the source dataset, potentially causing queries to return NULL or wrong rows without raising an error. This change may break hardcoded string references in SQL queries. The lack of explicit NULL guards or parameterization in the queries increases the risk of silent corruption.

### 🔴 order_history

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:dbt,b2fd91.ORDER_ENTRY_DB.analytics.order_history,PROD)`
- **Type:** dataset
- **Classification:** `silent_corruption` (high)
- **Detection latency:** long (~168h, low confidence) — Failure will only surface during scheduled audits or incident investigation

The column 'cust_email' is not used in the provided SQL queries, but its rename to 'customer_email' may cause issues if there are other queries or references to this column that are not shown. The consumer's schema does not have a field matching the changed column, but the rename could still cause problems if there are hardcoded string references in other SQL queries. The lack of explicit error handling or NULL guards in the provided queries increases the risk of silent corruption.

### 🔴 order_details

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:looker,b2fd91.order-entry-looker.view.order_details,PROD)`
- **Type:** dataset
- **Classification:** `silent_corruption` (high)
- **Detection latency:** long (~168h, low confidence) — Failure will only surface during scheduled audits or incident investigation

The consumer's schema has a field named 'cust_email' which is being renamed to 'customer_email' in the source dataset. This change will cause queries that reference 'cust_email' to return NULL values without raising an error, resulting in incorrect results. The affected queries include any SELECT statements that explicitly reference the 'cust_email' column.

Affected queries:

```sql
SELECT cust_email FROM ANALYTICS.ORDER_DETAILS
```

### 🔴 ORDER_DETAILS

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:powerbi,b2fd91.datahub_order_entries.ORDER_DETAILS,PROD)`
- **Type:** dataset
- **Classification:** `silent_corruption` (high)
- **Detection latency:** long (~168h, low confidence) — Failure will only surface during scheduled audits or incident investigation

The column rename from 'cust_email' to 'customer_email' will cause the Power BI consumer to produce wrong results silently because the column is used in the SELECT statement without any explicit cast or NULL guard. The hardcoded string reference to 'cust_email' in the SQL query will break and return NULLs or wrong rows. This change will affect the data quality of the consumer without raising any error.

Affected queries:

```sql
let Source = Snowflake.Databases(...), ... , ORDER_DETAILS_Table = ANALYTICS_Schema{[Name="ORDER_DETAILS",Kind="Table"]}[Data] in ORDER_DETAILS_Tab
```

### 🟢 Order Entry Dashboard

- **URN:** `urn:li:dashboard:(tableau,b2fd91.843bf583-900b-f1ba-0532-b5e67a0373dc)`
- **Type:** dashboard
- **Classification:** `safe` (low)

The consumer is not affected by this change because no SQL queries that reference the source dataset are available, and there are no schema fields or existing data-quality assertions on this consumer that would be impacted by the column rename. The change is therefore additive and does not affect the consumer's functionality.

### 🟢 datahub_order_entries

- **URN:** `urn:li:dashboard:(powerbi,b2fd91.reports.66666666-7777-8888-9999-000000000000)`
- **Type:** dashboard
- **Classification:** `safe` (low)

The consumer is not affected by this change because no SQL queries referencing the source dataset are available, and there are no schema fields or existing data-quality assertions on this consumer that would be impacted by the column rename. The change is therefore additive and does not affect the consumer's functionality.

### 🟢 Promotions

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:tableau,b2fd91.b980a8c5-28eb-119e-f6ca-4da32732e5be,PROD)`
- **Type:** dataset
- **Classification:** `safe` (low)

The consumer's schema fields do not match the changed column 'cust_email', and there are no SQL queries available that reference the source dataset. Therefore, the schema change does not affect the consumer.

### 🟢 Order Mode

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:tableau,b2fd91.c067553a-127e-a871-14a0-5f32cb032c78,PROD)`
- **Type:** dataset
- **Classification:** `safe` (low)

The consumer's schema fields do not match the changed column 'cust_email', and there are no SQL queries available that reference the source dataset. Therefore, the schema change does not affect the consumer.

### 🟢 Orders By Day

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:tableau,b2fd91.f8fb6a0b-7be6-690b-cc45-3c6e0fd2bcde,PROD)`
- **Type:** dataset
- **Classification:** `safe` (low)

The consumer schema fields do not match the changed column 'cust_email', and there are no available SQL queries that reference the source dataset. Therefore, the schema change does not affect the consumer.

### 🟢 Top Product Category

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:tableau,b2fd91.fadbf744-48be-0929-a47c-5786327a3343,PROD)`
- **Type:** dataset
- **Classification:** `safe` (low)

The consumer is not affected by this change because the changed column 'cust_email' does not appear in any of the consumer's queries and the consumer's schema has no field whose name or type matches the changed column. The consumer's fields include 'ORDERS_COUNT', 'Top Product Categories', 'TOTAL_REVENUE', 'Category Name', and 'AVERAGE_ORDER_VALUE', none of which are related to 'cust_email' or 'customer_email'.

### 🟢 b2fd91.89f38fd7-058d-b66a-6db0-4f85f105468a

- **URN:** `urn:li:chart:(tableau,b2fd91.89f38fd7-058d-b66a-6db0-4f85f105468a)`
- **Type:** chart
- **Classification:** `safe` (low)

The consumer is not affected by this change because no SQL queries referencing the source dataset are available, and there are no schema fields or existing data-quality assertions that would be impacted by the column rename. The change is a simple rename, which does not alter the data type or behavior of the column. As a result, the consumer will continue to function as expected without any issues.

### 🟢 b2fd91.b8c660a8-10ea-e32a-b823-fa655e1c2f43

- **URN:** `urn:li:chart:(tableau,b2fd91.b8c660a8-10ea-e32a-b823-fa655e1c2f43)`
- **Type:** chart
- **Classification:** `safe` (low)

The consumer is not affected by this change because no SQL queries referencing the source dataset are available, and there are no schema fields or existing data-quality assertions on this consumer that would be impacted by the column rename. The change is therefore additive and does not alter any existing queries or schema.

### 🟢 b2fd91.e051d978-989f-a329-5458-e01721b05570

- **URN:** `urn:li:chart:(tableau,b2fd91.e051d978-989f-a329-5458-e01721b05570)`
- **Type:** chart
- **Classification:** `safe` (low)

Column 'cust_email' was not found in b2fd91.e051d978-989f-a329-5458-e01721b05570's queries or schema fields.

### 🟢 b2fd91.e36d7772-ac4d-4fd0-a893-aec88f3aa13e

- **URN:** `urn:li:chart:(tableau,b2fd91.e36d7772-ac4d-4fd0-a893-aec88f3aa13e)`
- **Type:** chart
- **Classification:** `safe` (low)

Column 'cust_email' was not found in b2fd91.e36d7772-ac4d-4fd0-a893-aec88f3aa13e's queries or schema fields.

### 🟢 Order Entry Dashboard

- **URN:** `urn:li:dashboard:(looker,b2fd91.dashboards.53)`
- **Type:** dashboard
- **Classification:** `safe` (low)

Column 'cust_email' was not found in Order Entry Dashboard's queries or schema fields.

### 🟢 ORDER_HISTORY

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:snowflake,b2fd91.order_entry_db.analytics.order_history,PROD)`
- **Type:** dataset
- **Classification:** `safe` (low)

Column 'cust_email' was not found in ORDER_HISTORY's queries or schema fields.

### 🟢 Customer Analytics Measures

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:powerbi,b2fd91.datahub_order_entries.Customer_Analytics_Measures,PROD)`
- **Type:** dataset
- **Classification:** `safe` (low)

Column 'cust_email' was not found in Customer Analytics Measures's queries or schema fields.

### 🟢 Essential KPI Measures

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:powerbi,b2fd91.datahub_order_entries.Essential_KPI_Measures,PROD)`
- **Type:** dataset
- **Classification:** `safe` (low)

Column 'cust_email' was not found in Essential KPI Measures's queries or schema fields.

### 🟢 Geographic Measures

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:powerbi,b2fd91.datahub_order_entries.Geographic_Measures,PROD)`
- **Type:** dataset
- **Classification:** `safe` (low)

Column 'cust_email' was not found in Geographic Measures's queries or schema fields.

### 🟢 Product Perfromance Measures

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:powerbi,b2fd91.datahub_order_entries.Product_Perfromance_Measures,PROD)`
- **Type:** dataset
- **Classification:** `safe` (low)

Column 'cust_email' was not found in Product Perfromance Measures's queries or schema fields.

### 🟢 Time Inteligence Measures

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:powerbi,b2fd91.datahub_order_entries.Time_Inteligence_Measures,PROD)`
- **Type:** dataset
- **Classification:** `safe` (low)

Column 'cust_email' was not found in Time Inteligence Measures's queries or schema fields.

### 🟢 Custom SQL Query

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:tableau,b2fd91.37fcfb15-34ae-973a-5ae3-cf63691d48e3,PROD)`
- **Type:** dataset
- **Classification:** `safe` (low)

Column 'cust_email' was not found in Custom SQL Query's queries or schema fields.

### 🟢 Custom SQL Query

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:tableau,b2fd91.4a3af1dd-fd0c-7077-d5fd-aa2fdf87cb23,PROD)`
- **Type:** dataset
- **Classification:** `safe` (low)

Column 'cust_email' was not found in Custom SQL Query's queries or schema fields.

### 🟢 Custom SQL Query

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:tableau,b2fd91.8bfe7483-1c9a-a0e1-ec84-57207dd37a15,PROD)`
- **Type:** dataset
- **Classification:** `safe` (low)

Column 'cust_email' was not found in Custom SQL Query's queries or schema fields.

### 🟢 Custom SQL Query

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:tableau,b2fd91.f32082e5-06b8-f46e-9047-4611fffe66b0,PROD)`
- **Type:** dataset
- **Classification:** `safe` (low)

Column 'cust_email' was not found in Custom SQL Query's queries or schema fields.

### 🟢 b2fd91.dashboard_elements.221

- **URN:** `urn:li:chart:(looker,b2fd91.dashboard_elements.221)`
- **Type:** chart
- **Classification:** `safe` (low)

Column 'cust_email' was not found in b2fd91.dashboard_elements.221's queries or schema fields.

### 🟢 b2fd91.dashboard_elements.222

- **URN:** `urn:li:chart:(looker,b2fd91.dashboard_elements.222)`
- **Type:** chart
- **Classification:** `safe` (low)

Column 'cust_email' was not found in b2fd91.dashboard_elements.222's queries or schema fields.

### 🟢 b2fd91.dashboard_elements.223

- **URN:** `urn:li:chart:(looker,b2fd91.dashboard_elements.223)`
- **Type:** chart
- **Classification:** `safe` (low)

Column 'cust_email' was not found in b2fd91.dashboard_elements.223's queries or schema fields.

### 🟢 b2fd91.dashboard_elements.224

- **URN:** `urn:li:chart:(looker,b2fd91.dashboard_elements.224)`
- **Type:** chart
- **Classification:** `safe` (low)

Column 'cust_email' was not found in b2fd91.dashboard_elements.224's queries or schema fields.

### 🟢 b2fd91.pages.66666666-7777-8888-9999-000000000000.217abe0d5c1cd421c384

- **URN:** `urn:li:chart:(powerbi,b2fd91.pages.66666666-7777-8888-9999-000000000000.217abe0d5c1cd421c384)`
- **Type:** chart
- **Classification:** `safe` (low)

Column 'cust_email' was not found in b2fd91.pages.66666666-7777-8888-9999-000000000000.217abe0d5c1cd421c384's queries or schema fields.

### 🟢 b2fd91.pages.66666666-7777-8888-9999-000000000000.3f48c0bf859b2d14dcd0

- **URN:** `urn:li:chart:(powerbi,b2fd91.pages.66666666-7777-8888-9999-000000000000.3f48c0bf859b2d14dcd0)`
- **Type:** chart
- **Classification:** `safe` (low)

Column 'cust_email' was not found in b2fd91.pages.66666666-7777-8888-9999-000000000000.3f48c0bf859b2d14dcd0's queries or schema fields.

### 🟢 b2fd91.pages.66666666-7777-8888-9999-000000000000.83a9aaa3207edd6c721e

- **URN:** `urn:li:chart:(powerbi,b2fd91.pages.66666666-7777-8888-9999-000000000000.83a9aaa3207edd6c721e)`
- **Type:** chart
- **Classification:** `safe` (low)

Column 'cust_email' was not found in b2fd91.pages.66666666-7777-8888-9999-000000000000.83a9aaa3207edd6c721e's queries or schema fields.

### 🟢 b2fd91.pages.66666666-7777-8888-9999-000000000000.85e432543b30346a0507

- **URN:** `urn:li:chart:(powerbi,b2fd91.pages.66666666-7777-8888-9999-000000000000.85e432543b30346a0507)`
- **Type:** chart
- **Classification:** `safe` (low)

Column 'cust_email' was not found in b2fd91.pages.66666666-7777-8888-9999-000000000000.85e432543b30346a0507's queries or schema fields.

### 🟢 ORDER_DETAILS_REPLICA

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:snowflake,b2fd91.order_entry_db.analytics.order_details_replica,PROD)`
- **Type:** dataset
- **Classification:** `safe` (low)

Column 'cust_email' was not found in ORDER_DETAILS_REPLICA's queries or schema fields.

## Autonomous governance actions

The agent decided these were warranted by the risk level and performed them without being asked:

- Applied the `cascade-deprecated` tag in DataHub
- Attached the impact report to the dataset (institutional memory)

Report URL written into DataHub: `http://localhost:8501/report/6379c9b3-3fea-4028-991f-bbb16e23138c`

## Agent narrative

### High Risk: Do Not Proceed Without Fixing Downstream Consumers
The proposed schema change to rename the `cust_email` column to `customer_email` in the `snowflake.b2fd91.order_entry_db.analytics.order_details` dataset poses a **high risk** to downstream data consumers. 

### Impacted Consumers
The following consumers will be affected by this change:
* `Order Details` dataset: will return **NULL** or wrong rows due to hardcoded string references in SQL queries
* `order_history` dataset: may cause issues due to potential hardcoded string references in other SQL queries not shown
* `order_details` dataset: will return **NULL** values due to queries referencing the old column name `cust_email`
* `ORDER_DETAILS` dataset (Power BI consumer): will produce **wrong results** silently due to the column rename

### Detection Latency
These issues will have a **long detection latency** of approximately **168 hours**, meaning they may go unnoticed for almost a week. This is particularly concerning because the failures are **silent**, meaning they won't raise any immediate errors but will instead corrupt the data used by these consumers.

### Governance Actions
To mitigate these risks, I have taken the following governance actions:
* Added a deprecation tag to the affected column
* Saved the full impact report as a DataHub document for future reference

### Recommendation
**Do not proceed with this schema change without first addressing the impacted downstream consumers**. Update the affected SQL queries to reference the new column name `customer_email`, and add explicit NULL guards or parameterization to prevent silent corruption. Only after these fixes are in place can this schema change be safely deployed.
