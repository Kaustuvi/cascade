# Cascade Demo Fixtures

Pre-recorded fixture data for Cascade's demo mode (`CASCADE_DEMO_MODE=true`, no
`DATAHUB_GMS_URL` set). Demo mode swaps `DataHubReader` for `FixtureLoader`, which
serves these files instead of calling DataHub.

These fixtures deliberately mirror the **live `order_entry_db` lineage**, so the four
example queries in the web UI produce the same story in demo mode and live mode.

Regenerate everything with:

```bash
python scripts/gen_fixtures.py
```

Never hand-edit filenames. `scripts/gen_fixtures.py` imports the real
`FixtureLoader._normalize_key` and uses it to name every file, so the generator and the
loader can never drift apart.

## Directory Structure

```
fixtures/
  lineage/         — Downstream lineage per dataset (empty list = leaf node)
  schema_fields/   — Column definitions per dataset
  queries/         — SQL observed against each dataset
  entity_details/  — Owners, tags, assertions, SLA + viewer flags per entity
  search/          — Search results keyed by search term
```

## The Graph

**Source dataset** (what the examples change):

`urn:li:dataset:(urn:li:dataPlatform:snowflake,b2fd91.order_entry_db.analytics.order_details,PROD)`

A denormalized order fact table: `order_id`, `order_date`, `order_total`,
`customer_id`, `cust_email`, `cust_first_name`, `cust_last_name`, `unit_price`,
`quantity`, `line_total`, `order_status`.

Search keys `order_details`, `order details`, and `ORDER_DETAILS` all resolve to it
(they normalize to the same fixture file).

**Six downstream consumers:**

| Consumer | Platform | Type | Depth | Columns it reads | Assertions | Freshness SLA | Active viewers |
|---|---|---|---|---|---|---|---|
| Order Details | looker | dataset | 1 | order_total, cust_email, joins on customer_id | no | no | yes |
| order_history | dbt | dataset | 1 | `SUM(order_total)` by order_date | yes | yes | no |
| ORDER_DETAILS | powerbi | dataset | 1 | ORDER_TOTAL, CUST_EMAIL | no | no | no |
| order_details_replica | snowflake | dataset | 1 | order_total, cust_email, joins on customer_id | no | yes | no |
| Essential KPI Measures | powerbi | dataset | 2 | pre-aggregated measures only | no | no | yes |
| Order Entry Dashboard | looker | dashboard | 2 | no query metadata | no | no | yes |

Each consumer also has an empty `lineage/` fixture so recursive traversal terminates
cleanly instead of raising `FixtureNotFoundError`.

## Example Queries and Expected Outcomes

Verified with the rule-based analyzer (demo mode, no LLM). All four resolve to the
source dataset and come out **critical** overall.

| # | Example goal | Silent / Assertion / Safe | Who turns silent, and why |
|---|---|---|---|
| 1 | Drop `order_total` from `order_details` | 4 / 0 / 2 | Order Details, order_history, ORDER_DETAILS and order_details_replica all project `order_total` in a SELECT or aggregation — dropping it yields NULLs or broken arithmetic, not an error. Both depth-2 consumers are safe. |
| 2 | Change `order_total` to INTEGER in `order_details` | 4 / 0 / 2 | order_history is *critical* because it runs `SUM(order_total)` — narrowing silently truncates revenue. The other three reference the column without aggregating, so they are *high*. |
| 3 | Make `customer_id` nullable in `order_details` | 2 / 0 / 4 | Order Details and order_details_replica join on `customer_id`; NULL keys silently drop rows from INNER JOINs. order_history and ORDER_DETAILS never reference the column in SQL, so they are safe. |
| 4 | Rename `cust_email` to `customer_email` in `order_details` | 3 / 0 / 3 | Order Details, ORDER_DETAILS and order_details_replica hardcode `cust_email`; after a rename those references silently return NULL or fail per platform. |

**Essential KPI Measures is always safe.** Its schema and its only query reference
pre-aggregated measures (`Value`, `Total Revenue`, `Total Orders`,
`Average Order Value`) — never `order_total`, `customer_id` or `cust_email`. It exists
to show that Cascade does not blanket-flag everything downstream.

## Detection Latency Spread

The `entity_details` flags are set so latency estimates vary rather than collapsing to a
single bucket:

| Consumer | Flags | Latency |
|---|---|---|
| order_history | has assertions | immediate (~1h) |
| order_details_replica | freshness SLA, no assertions | short (~12h) |
| Order Details / ORDER_DETAILS | no assertions, no SLA | long (~168h) |

## File Naming Convention

`FixtureLoader._normalize_key()` derives each filename from the URN or search key:

- strip the `urn:li:dataset:(` prefix and trailing `)`
- strip `urn:li:dataPlatform:`
- replace `:`, `/`, `(`, `)`, `,`, `.` and spaces with `_`
- collapse repeated underscores, then lowercase

Example: the source URN above becomes
`snowflake_b2fd91_order_entry_db_analytics_order_details_prod.json`.
