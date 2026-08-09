# Example outputs

Real Cascade runs, captured verbatim. Nothing here is hand-written — see the provenance note at the top of each file.

> Captured from a real run — **Live DataHub**, metadata source `http://localhost:8080`, impact reasoning via **groq / provider default**, 2026-08-08 17:22 UTC.
>
> Regenerate with `python scripts/capture_examples.py`.


| Example | Prompt | Risk | Silent / Assertion / Safe |
|---|---|---|---|
| [drop_order_total.md](drop_order_total.md) | Drop order_total from order_details | **CRITICAL** | 8 / 0 / 26 |
| [change_order_total_type.md](change_order_total_type.md) | Change order_total to INTEGER in order_details | **CRITICAL** | 8 / 0 / 26 |
| [make_customer_id_nullable.md](make_customer_id_nullable.md) | Make customer_id nullable in order_details | **HIGH** | 6 / 0 / 28 |
| [rename_cust_email.md](rename_cust_email.md) | Rename cust_email to customer_email in order_details | **CRITICAL** | 2 / 0 / 32 |

To reproduce these, follow [DEMO.md](../DEMO.md) and run the prompts in the second column.
