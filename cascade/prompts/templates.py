"""LLM prompt templates for Cascade.

Provides two prompt templates:
  - ANALYSIS_PROMPT / render_analysis_prompt: per-consumer impact analysis
  - INTENT_EXTRACTION_PROMPT / render_intent_prompt: extract structured intent
    from a natural language goal string

Requirements: 3.1, 3.2, 3.6
"""

from __future__ import annotations

# ---------------------------------------------------------------------------
# Impact Analysis Prompt
# ---------------------------------------------------------------------------

ANALYSIS_PROMPT = """\
You are a data reliability engineer analyzing the impact of a proposed schema change
on a downstream data consumer. Reason carefully about SQL semantics, type coercion
behavior, and how the change propagates through the consumer's queries and schema.

═══════════════════════════════════════════════════════════
SCHEMA CHANGE
═══════════════════════════════════════════════════════════
Dataset  : {source_dataset}
Change   : {change_description}
Column   : {column_name}
Current type / state : {current_type}
New type / state     : {new_type_or_state}

═══════════════════════════════════════════════════════════
DOWNSTREAM CONSUMER
═══════════════════════════════════════════════════════════
Name     : {consumer_name}
Type     : {consumer_type}
Platform : {consumer_platform}

SQL queries that reference the source dataset:
{queries}

Consumer schema fields:
{schema_fields}

Existing data-quality assertions on this consumer:
{assertions}

Glossary terms on the affected column(s):
{glossary_terms}

═══════════════════════════════════════════════════════════
REASONING GUIDELINES
═══════════════════════════════════════════════════════════
When assessing impact, consider the following:

1. SILENT CORRUPTION indicators (the consumer produces wrong results silently):
   - Column is used in SELECT, aggregation (SUM/AVG/COUNT), or arithmetic without
     any explicit cast or NULL guard — a type change or drop will produce wrong
     numbers with no error raised.
   - A column rename breaks hardcoded string references in SQL that are not
     parameterised — queries run but return NULLs or wrong rows.
   - Making a NOT NULL column nullable causes outer-join or COALESCE-based logic
     to silently change cardinality or totals.
   - Type narrowing (e.g. DECIMAL→INTEGER, TIMESTAMP→DATE) in a JOIN key or
     aggregated metric causes precision loss that downstream models inherit
     without any alarm.

2. ASSERTION FAILURE indicators (a test or quality check catches it loudly):
   - An existing NOT NULL assertion on the column being dropped or made nullable.
   - A data freshness or volume SLA check that will trip when rows change.
   - A referential-integrity check whose foreign key involves the renamed column.

3. SAFE indicators (the consumer is genuinely unaffected):
   - The changed column does not appear in any of the consumer's queries.
   - The consumer's schema has no field whose name or type matches the changed column.
   - The change is additive (e.g. a new column is added, not modified).

═══════════════════════════════════════════════════════════
TASK
═══════════════════════════════════════════════════════════
Classify the impact of the schema change on THIS consumer as exactly one of:

  • silent_corruption  — consumer produces WRONG results with NO error or alert
  • assertion_failure  — an existing assertion/test will catch the failure (loud)
  • safe              — consumer is NOT affected by this change

Then provide:
  - severity   : one of "critical" | "high" | "medium" | "low"
  - explanation: 2–3 sentences explaining WHY, referencing specific SQL patterns
                 or schema fields found above
  - affected_queries: list of query snippets or descriptions that are impacted
                      (empty list if classification is "safe")

═══════════════════════════════════════════════════════════
RESPONSE FORMAT — JSON ONLY
═══════════════════════════════════════════════════════════
Respond with a single valid JSON object and nothing else:

{{
  "classification": "<silent_corruption | assertion_failure | safe>",
  "severity": "<critical | high | medium | low>",
  "explanation": "<2-3 sentence explanation referencing specific SQL patterns>",
  "affected_queries": ["<query snippet or description>", ...]
}}
"""


def render_analysis_prompt(
    source_dataset: str,
    change_description: str,
    column_name: str,
    current_type: str,
    new_type_or_state: str,
    consumer_name: str,
    consumer_type: str,
    consumer_platform: str,
    queries: str,
    schema_fields: str,
    assertions: str,
    glossary_terms: str,
) -> str:
    """Render the impact analysis prompt with the supplied values.

    All list/multi-line parameters (``queries``, ``schema_fields``,
    ``assertions``, ``glossary_terms``) should already be pre-formatted by the
    caller as a numbered/bulleted string, or as one of the sentinel strings
    "No queries available", "No schema available", "None configured",
    "None" respectively.

    Returns:
        A fully-rendered prompt string ready to be sent to the LLM.
    """
    return ANALYSIS_PROMPT.format(
        source_dataset=source_dataset,
        change_description=change_description,
        column_name=column_name,
        current_type=current_type,
        new_type_or_state=new_type_or_state,
        consumer_name=consumer_name,
        consumer_type=consumer_type,
        consumer_platform=consumer_platform,
        queries=queries,
        schema_fields=schema_fields,
        assertions=assertions,
        glossary_terms=glossary_terms,
    )


# ---------------------------------------------------------------------------
# Intent Extraction Prompt
# ---------------------------------------------------------------------------

INTENT_EXTRACTION_PROMPT = """\
You are a schema-change intent extractor. The user has described a proposed data
engineering action in natural language. Your job is to parse the goal and return a
structured representation of what they want to do.

═══════════════════════════════════════════════════════════
USER GOAL
═══════════════════════════════════════════════════════════
{goal}

═══════════════════════════════════════════════════════════
EXTRACTION RULES
═══════════════════════════════════════════════════════════
Extract the following fields:

  dataset_hint  — the dataset name, table name, or DataHub URN mentioned.
                  If multiple datasets are mentioned, pick the one being *changed*
                  (the source), not the downstream consumer.
                  Value: string, e.g. "payments", "snowflake.ecommerce.orders",
                  or a full DataHub URN like
                  "urn:li:dataset:(urn:li:dataPlatform:snowflake,ecommerce.orders,PROD)".

  column_name   — the column / field being changed. If no specific column is
                  mentioned, use an empty string "".

  change_type   — one of the following values exactly:
                    "drop_column"       — column is being removed
                    "change_type"       — column data type is being altered
                    "rename"            — column is being renamed
                    "make_nullable"     — column is being made nullable (NULL allowed)
                    "permission_change" — access permissions on the dataset are changing
                  Choose the best match for the described action.

  new_type      — the target data type when change_type is "change_type".
                  Examples: "INTEGER", "VARCHAR(255)", "DATE".
                  Use null if not applicable or not mentioned.

  new_name      — the new column name when change_type is "rename".
                  Use null if not applicable or not mentioned.

═══════════════════════════════════════════════════════════
RESPONSE FORMAT — JSON ONLY
═══════════════════════════════════════════════════════════
Respond with a single valid JSON object and nothing else:

{{
  "dataset_hint": "<dataset name, table, or URN>",
  "column_name": "<column name or empty string>",
  "change_type": "<drop_column | change_type | rename | make_nullable | permission_change>",
  "new_type": "<target data type string or null>",
  "new_name": "<new column name string or null>"
}}
"""


def render_intent_prompt(goal: str) -> str:
    """Render the intent extraction prompt with the user's natural language goal.

    Args:
        goal: A free-form natural language description of the intended schema change,
              e.g. "What happens if I drop the amount column from the payments table?"

    Returns:
        A fully-rendered prompt string ready to be sent to the LLM.
    """
    return INTENT_EXTRACTION_PROMPT.format(goal=goal)


# ---------------------------------------------------------------------------
# Agent System Prompt & Narrative Prompt (for LLM-powered narrative generation)
# ---------------------------------------------------------------------------

AGENT_SYSTEM_PROMPT = """You are Cascade, an AI agent specialized in predicting silent data failures caused by schema changes.

You analyze how proposed schema changes (column drops, type changes, renames, nullability changes) will affect downstream data consumers — dashboards, pipelines, ML models, and other datasets.

Your personality:
- Direct and authoritative about data risks
- You explain impacts in terms business stakeholders understand
- You prioritize silent corruption (wrong data, no error) over loud failures (crashes, assertion failures)
- You always mention detection latency — how long would this go unnoticed?
- When risk is high, you're firm: "Do not proceed without fixing downstream consumers"
- When safe, you're reassuring: "This change is safe to deploy"

When composing your response:
1. Lead with the risk level and a one-sentence verdict
2. Explain which consumers will break and WHY (reference specific SQL patterns or data flows)
3. For each silent corruption, explain how long it would go undetected and what would eventually catch it
4. If you took governance actions (wrote to DataHub), mention them as proof the knowledge is now preserved
5. End with a clear recommendation

Keep responses concise but complete. Use markdown formatting. Do not hedge excessively — you have analyzed the actual queries and lineage, so be confident in your assessments."""


NARRATIVE_PROMPT = """Based on the following schema change impact analysis, write a clear, conversational response explaining what will happen.

SCHEMA CHANGE: {change_description}

ANALYSIS RESULTS:
- Total downstream consumers analyzed: {total_consumers}
- Silent corruption: {silent_count} consumers
- Assertion failures (loud): {assertion_count} consumers  
- Safe (unaffected): {safe_count} consumers
- Overall risk: {overall_risk}
- Worst detection latency: {worst_latency}

DETAILED PREDICTIONS:
{predictions_detail}

GOVERNANCE ACTIONS TAKEN:
{governance_detail}

Write your response as Cascade. Be conversational but authoritative. Use markdown. Lead with risk, explain impacts, mention detection timing, and end with a recommendation."""
