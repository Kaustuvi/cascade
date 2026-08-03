# Drop order_total from order_details

> Captured from a real run — **Live DataHub**, metadata source `http://localhost:8080`, impact reasoning via **groq / provider default**, 2026-08-03 16:20 UTC.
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
| 4 | Fetching schema + queries per consumer | Loaded metadata for 34 consumers | `DataHub MCP → list_schema_fields, get_queries, get_entity` |
| 5 | Semantic impact analysis (LLM-powered) | 6 silent, 1 assertion, 27 safe | `LLM → classify per consumer` |
| 6 | Estimating detection latency | Latency added to silent corruption predictions | — |
| 7 | Auto-writing governance artifacts to DataHub | Wrote: add_deprecation_tag, save_report_document, update_description | `DataHub SDK → add_deprecation_tag, save_report_document, update_description` |
| 8 | Generating conversational response | Narrative composed via LLM | `LLM → generate narrative` |

## Verdict

**Overall risk: CRITICAL**

STOP: 6 downstream consumer(s) will experience silent data corruption. Fix all affected consumers before proceeding.

| Silent corruption | Assertion failure | Safe | Consumers analyzed |
|---|---|---|---|
| 6 | 1 | 27 | 34 |

**Worst detection latency:** long

## Impact by consumer

### 🔴 ORDER_DETAILS

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:powerbi,b2fd91.datahub_order_entries.ORDER_DETAILS,PROD)`
- **Type:** dataset
- **Classification:** `silent_corruption` (critical)
- **Detection latency:** long (~168h, low confidence) — Failure will only surface during scheduled audits or incident investigation

The consumer's schema includes the ORDER_TOTAL field which is being dropped from the source dataset, and there are no explicit NULL guards or type checks in the provided SQL queries. This will cause the consumer to produce wrong results silently, as the ORDER_TOTAL field is not nullable in the consumer's schema. The lack of existing data-quality assertions on this consumer means that this issue may not be immediately detected.

Affected queries:

```sql
let Source = Snowflake.Databases(...)
```
```sql
ORDER_DETAILS_Table = ANALYTICS_Schema{[Name="ORDER_DETAILS",Kind="Table"]}[Data]
```

### 🔴 ORDER_HISTORY

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:snowflake,b2fd91.order_entry_db.analytics.order_history,PROD)`
- **Type:** dataset
- **Classification:** `silent_corruption` (critical)
- **Detection latency:** long (~168h, low confidence) — Failure will only surface during scheduled audits or incident investigation

Column 'order_total' is referenced in SELECT or arithmetic expressions of ORDER_HISTORY. Dropping it will produce silent NULL values or calculation errors. (Established from DataHub column-level lineage: no transformation logic is published for this consumer, but its lineage records this column as an upstream source.)

### 🔴 Customer Analytics Measures

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:powerbi,b2fd91.datahub_order_entries.Customer_Analytics_Measures,PROD)`
- **Type:** dataset
- **Classification:** `silent_corruption` (critical)
- **Detection latency:** long (~168h, low confidence) — Failure will only surface during scheduled audits or incident investigation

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
- **Detection latency:** long (~168h, low confidence) — Failure will only surface during scheduled audits or incident investigation

Column 'order_total' is referenced in SELECT or arithmetic expressions of Essential KPI Measures. Dropping it will produce silent NULL values or calculation errors.

Affected queries:

```sql
SUMX('ORDER_DETAILS', 'ORDER_DETAILS'[order_total])
```

### 🔴 Custom SQL Query

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:tableau,b2fd91.37fcfb15-34ae-973a-5ae3-cf63691d48e3,PROD)`
- **Type:** dataset
- **Classification:** `silent_corruption` (critical)
- **Detection latency:** long (~168h, low confidence) — Failure will only surface during scheduled audits or incident investigation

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
- **Detection latency:** long (~168h, low confidence) — Failure will only surface during scheduled audits or incident investigation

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

### 🟡 order_history

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:dbt,b2fd91.ORDER_ENTRY_DB.analytics.order_history,PROD)`
- **Type:** dataset
- **Classification:** `assertion_failure` (critical)

The schema change drops the 'order_total' column, which is referenced in the consumer's query and has a NOT NULL assertion in the consumer's schema. This will cause an error when the query tries to select the dropped column, and the NOT NULL assertion will fail. The consumer's query will not run silently with wrong results, but will instead fail loudly due to the missing column.

Affected queries:

```sql
select order_id, customer_id, order_status, order_total, updated_at::date as as_of_date from {{ ref('order_details') }}
```

### 🟢 Order Details

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:looker,b2fd91.order-entry.explore.order_details,PROD)`
- **Type:** dataset
- **Classification:** `safe` (low)

The column 'order_total' is being dropped from the dataset, but it is not present in the consumer's schema fields. Therefore, the consumer is not affected by this change. The consumer's queries and data-quality assertions will continue to function as before.

### 🟢 Order Entry Dashboard

- **URN:** `urn:li:dashboard:(tableau,b2fd91.843bf583-900b-f1ba-0532-b5e67a0373dc)`
- **Type:** dashboard
- **Classification:** `safe` (low)

The consumer is not affected by this change because there are no SQL queries available that reference the source dataset, and no schema fields match the changed column. The change is a drop column operation, but without any dependent queries or schema fields, it does not impact the consumer. The lack of existing data-quality assertions or glossary terms on the affected column further supports this classification.

### 🟢 order_details

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:looker,b2fd91.order-entry-looker.view.order_details,PROD)`
- **Type:** dataset
- **Classification:** `safe` (low)

The column 'order_total' is being dropped from the dataset, but it is not referenced in any of the consumer's queries or schema fields. Therefore, the consumer is not affected by this change. The consumer's queries and schema remain intact, with no potential for silent corruption or assertion failures.

### 🟢 datahub_order_entries

- **URN:** `urn:li:dashboard:(powerbi,b2fd91.reports.66666666-7777-8888-9999-000000000000)`
- **Type:** dashboard
- **Classification:** `safe` (low)

The consumer is not affected by this change because no SQL queries referencing the source dataset are available, and there are no schema fields or existing data-quality assertions on this consumer that would be impacted by the drop of the 'order_total' column.

### 🟢 Promotions

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:tableau,b2fd91.b980a8c5-28eb-119e-f6ca-4da32732e5be,PROD)`
- **Type:** dataset
- **Classification:** `safe` (low)

The consumer's schema fields do not match the dropped column 'order_total', and there are no SQL queries available that reference the source dataset. Therefore, the consumer is not affected by this change.

### 🟢 Order Mode

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:tableau,b2fd91.c067553a-127e-a871-14a0-5f32cb032c78,PROD)`
- **Type:** dataset
- **Classification:** `safe` (low)

The consumer's schema does not have any fields that directly reference the dropped column 'order_total'. Additionally, there are no SQL queries available that use this column, indicating that the consumer is not affected by this change. The existing fields in the consumer schema, such as AVERAGE_ORDER_VALUE and TOTAL_REVENUE, do not seem to be directly impacted by the removal of 'order_total'.

### 🟢 Orders By Day

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:tableau,b2fd91.f8fb6a0b-7be6-690b-cc45-3c6e0fd2bcde,PROD)`
- **Type:** dataset
- **Classification:** `safe` (low)

The consumer schema does not contain a field that matches the dropped column 'order_total', and there are no SQL queries available that reference the source dataset. Therefore, the consumer is not affected by this change.

### 🟢 Top Product Category

- **URN:** `urn:li:dataset:(urn:li:dataPlatform:tableau,b2fd91.fadbf744-48be-0929-a47c-5786327a3343,PROD)`
- **Type:** dataset
- **Classification:** `safe` (low)

The consumer is not affected by this change because the dropped column 'order_total' does not appear in any of the consumer's queries, and the consumer's schema has no field whose name or type matches the changed column. The consumer's fields such as ORDERS_COUNT, Top Product Categories, TOTAL_REVENUE, Category Name, and AVERAGE_ORDER_VALUE are not impacted by the drop of 'order_total'.

### 🟢 b2fd91.89f38fd7-058d-b66a-6db0-4f85f105468a

- **URN:** `urn:li:chart:(tableau,b2fd91.89f38fd7-058d-b66a-6db0-4f85f105468a)`
- **Type:** chart
- **Classification:** `safe` (low)

The consumer is not affected by this change because no SQL queries referencing the source dataset are available, and there are no schema fields or existing data-quality assertions on this consumer that would be impacted by the drop of the 'order_total' column.

### 🟢 b2fd91.b8c660a8-10ea-e32a-b823-fa655e1c2f43

- **URN:** `urn:li:chart:(tableau,b2fd91.b8c660a8-10ea-e32a-b823-fa655e1c2f43)`
- **Type:** chart
- **Classification:** `safe` (low)

The consumer is not affected by this change because there are no SQL queries available that reference the source dataset, and no schema fields match the changed column. The change is a drop column operation, but without any dependent queries or schema fields, it does not impact the consumer. The lack of existing data-quality assertions or glossary terms on the affected column further supports this classification.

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

Report URL written into DataHub: `http://localhost:8501/report/82d5c2a1-02c0-45b2-bf2b-db93abdac9d2`

## Agent narrative

### Critical Risk: Do Not Proceed Without Fixing Downstream Consumers
The proposed schema change to drop the `order_total` column from the `snowflake.b2fd91.order_entry_db.analytics.order_details` dataset poses a **critical risk** to data integrity. 

### Impacted Consumers and Reasons
The following consumers will be affected by this change, leading to **silent corruption**:
- `ORDER_DETAILS` dataset: The consumer's schema includes the `ORDER_TOTAL` field, which is being dropped, and lacks explicit NULL guards or type checks.
- `ORDER_HISTORY` dataset: The column `order_total` is referenced in SELECT or arithmetic expressions, which will produce silent NULL values or calculation errors after the drop.
- `Customer Analytics Measures` dataset: Similar to `ORDER_HISTORY`, `order_total` is used in expressions, leading to silent corruption.
- `Essential KPI Measures` dataset: This dataset also references `order_total` in expressions, causing silent corruption upon the column's removal.
- Two instances of `Custom SQL Query` datasets: Both reference `order_total` and will silently corrupt data after the drop.

### Detection Latency
The worst detection latency for these silent corruptions is **long, approximately 168 hours**. This means that incorrect data could be generated and used in decision-making processes for up to a week before the issue is detected, assuming no additional checks or audits are in place.

### Governance Actions
To mitigate these risks, I have taken the following governance actions:
- Added a deprecation tag to the affected `order_total` column.
- Saved the full impact report as a DataHub document for future reference.
- Updated the dataset description with an impact warning to inform users of the potential consequences of this schema change.

### Recommendation
**Do not proceed with the schema change without first addressing the impacted downstream consumers**. It is crucial to update the affected datasets and queries to either remove references to the `order_total` column or implement appropriate handling for the column's removal, such as adding NULL checks or modifying arithmetic expressions. Only after these adjustments have been made can the schema change be safely deployed.
