# Contributing to Cascade

Thanks for your interest in Cascade. This document covers how to set up a development
environment, the conventions the codebase follows, and how to propose changes.

By participating you agree to keep the tone professional and constructive.

---

## Development setup

Python 3.11 or newer.

```bash
git clone <repo-url>
cd cascade
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

Run the test suite:

```bash
pytest
```

Run the agent locally without any external services:

```bash
python -m cascade.web          # web UI on http://localhost:8501
python -m cascade.cli -i       # terminal REPL
python -m cascade              # MCP server on stdio
```

Demo mode auto‑enables when `DATAHUB_GMS_URL` is unset, so none of these require DataHub.
See [DEMO.md](DEMO.md) for the full matrix of run modes.

---

## Project layout

```
cascade/
├── agent.py                 # AgentLoop — the autonomous orchestrator
├── web.py                   # FastAPI backend + report rendering
├── cli.py                   # Terminal interface with step tracing
├── server.py                # FastMCP server (5 tools)
├── config.py                # Env-var config + component factories
├── core/
│   ├── parser.py            # Natural language → SchemaChange
│   ├── analyzer.py          # Impact classification (LLM + rule-based)
│   ├── latency.py           # Detection latency heuristics
│   ├── report.py            # FailureReport assembly + in-memory cache
│   └── simulator.py         # Incident pattern replay
├── integrations/
│   ├── datahub_reader.py    # DataHub GraphQL client (reads)
│   ├── datahub_writer.py    # DataHub REST client (writes)
│   ├── fixture_loader.py    # Demo-mode stand-in for the reader
│   └── llm_client.py        # Provider abstraction
├── models/schemas.py        # Pydantic models — the shared vocabulary
├── prompts/templates.py     # System prompt + prompt templates
├── static/index.html        # Web UI (single file, no build step)
└── fixtures/                # Pre-recorded metadata for demo mode
```

The specification lives in [`.kiro/spec/cascade-agent/`](.kiro/spec/cascade-agent/) —
`requirements.md`, `design.md` and `tasks.md`. Requirements are numbered and referenced from
docstrings, so please keep those references accurate when changing behaviour.

---

## Conventions

**Reader and writer are interchangeable.** `FixtureLoader` implements the same interface as
`DataHubReader`. If you add a method to one, add it to both, or demo mode breaks.

**Never hand-write fixture filenames.** `FixtureLoader._normalize_key` derives the filename
from the URN. `scripts/gen_fixtures.py` imports that same function, which is what keeps the
generator and loader from drifting. Change fixtures by editing the generator and re-running
it, not by editing JSON directly.

**Don't swallow integration errors.** DataHub GraphQL schemas vary between versions, and a
bare `except Exception: return []` turns a schema mismatch into a silently wrong result —
"no downstream consumers" reads identically to "safe". Log at `warning`, or at `info` with a
one-shot capability probe when a field is genuinely optional on some deployments (see
`get_queries` for the pattern).

**The LLM is optional everywhere.** Every LLM path needs a rule-based fallback. Cascade must
produce a useful verdict with no API key configured.

**Respect rate limits.** LLM calls fan out across the lineage graph. Bound concurrency and
cap total calls — see `MAX_LLM_CONCURRENCY` and `MAX_LLM_CONSUMERS` in `core/analyzer.py`.

**Docstrings state the requirement.** Modules and non-trivial methods carry a
`Requirements: N.N` line tying them back to the spec.

**Type hints throughout**, `from __future__ import annotations` at the top of modules using
`X | None` syntax.

---

## Tests

`pytest`, with `hypothesis` for property-based tests. Tests live in `tests/` mirroring the
package layout.

Four correctness properties are specified in `design.md` and should stay covered:

1. Governance write-back fires at `critical`/`high` risk and only there
2. The narrative always contains all four required elements
3. Demo and live mode return structurally identical responses
4. Demo mode makes zero network calls

Anything touching classification, latency estimation, or the governance decision needs a
test. Integration code that talks to DataHub should be tested against mocked responses —
don't require a running instance.

---

## Pull requests

1. Fork and branch from `main`. Use a descriptive branch name: `fix/lineage-input-type`,
   `feat/column-level-tagging`.
2. Keep the change focused. One concern per PR.
3. Run `pytest` before pushing.
4. Write a PR description that covers **what** changed, **why**, and **how you verified it**.
   If you fixed integration behaviour, say which DataHub version you tested against — schema
   differences between versions have caused real bugs here.
5. Update the docs you invalidate. Behaviour changes usually touch `README.md`, `DEMO.md`, or
   the spec files.

Commit messages: imperative mood, concise subject, body explaining rationale where it isn't
obvious.

```
Fix lineage traversal against DataHub v1.5

searchAcrossLineage expects SearchAcrossLineageInput, not LineageInput.
The validation error was swallowed by a bare except, so live mode silently
reported zero downstream consumers and classified everything safe.
```

---

## Reporting bugs

Include:

- What you expected and what happened instead
- Whether you were in demo mode or live mode
- Your DataHub version (`docker ps --format "{{.Image}}" | grep datahub`)
- Your LLM provider, or that you were running rule-based
- Relevant server logs — the integration layer logs warnings that usually identify the cause

Behaviour that differs between demo and live mode is especially useful to report, since it
normally points at a metadata assumption that doesn't hold on real deployments.

---

## License

Contributions are accepted under the [Apache License 2.0](LICENSE). By submitting a pull
request you certify that you have the right to license your contribution under those terms.
