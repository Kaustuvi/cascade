# Contributing to Cascade

Setup and project layout are in the [README](README.md). This file covers the conventions that
aren't obvious from reading the code, and how to propose changes.

---

## Conventions

**Reader and writer are interchangeable.** `FixtureLoader` implements the same interface as
`DataHubReader`. If you add a method to one, add it to both, or demo mode breaks.

**Never hand-write fixture filenames.** `FixtureLoader._normalize_key` derives the filename from
the URN, and `scripts/gen_fixtures.py` imports that same function — which is what keeps the
generator and loader from drifting. Change fixtures by editing the generator and re-running it,
not by editing JSON directly.

**Don't swallow integration errors.** DataHub GraphQL schemas vary between versions, and a bare
`except Exception: return []` turns a schema mismatch into a silently wrong result — "no downstream
consumers" reads identically to "everything safe". Log at `warning`, or at `info` with a one-shot
capability probe when a field is genuinely optional on some deployments (see `get_queries` for the
pattern).

**The LLM is optional everywhere.** Every LLM path needs a rule-based fallback. Cascade must
produce a useful verdict with no API key configured.

**Respect rate limits.** LLM calls fan out across the lineage graph. Bound concurrency and cap
total calls — see `MAX_LLM_CONCURRENCY` and `MAX_LLM_CONSUMERS` in `core/analyzer.py`.

**Docstrings state the requirement.** Modules and non-trivial methods carry a `Requirements: N.N`
line tying them back to the numbered requirement they implement. Keep those references consistent
with each other when changing behaviour.

**Type hints throughout**, with `from __future__ import annotations` at the top of modules using
`X | None` syntax.

---

## Tests

`pytest`, with `hypothesis` for property-based tests. Tests live in `tests/` mirroring the package
layout. Four correctness properties should stay covered:

1. Governance write-back fires at `critical`/`high` risk and only there
2. The narrative always contains all four required elements
3. Demo and live mode return structurally identical responses
4. Demo mode makes zero network calls

Anything touching classification, latency estimation, or the governance decision needs a test.
Integration code that talks to DataHub should be tested against mocked responses — don't require a
running instance.

---

## Pull requests

Branch from `main`, keep the change focused, run `pytest` before pushing. In the description cover
what changed, why, and how you verified it. If you fixed integration behaviour, say which DataHub
version you tested against — schema differences between versions have caused real bugs here.

Update the docs you invalidate. Behaviour changes usually touch `README.md`, `DEMO.md`, or the spec
files.

Commit messages in imperative mood, with a body explaining rationale where it isn't obvious:

```
Fix lineage traversal against DataHub v1.5

searchAcrossLineage expects SearchAcrossLineageInput, not LineageInput.
The validation error was swallowed by a bare except, so live mode silently
reported zero downstream consumers and classified everything safe.
```

---

## Reporting bugs

Include what you expected versus what happened, whether you were in demo or live mode, your
DataHub version (`docker ps --format "{{.Image}}" | grep datahub`), your LLM provider or that you
were rule-based, and the relevant server logs — the integration layer logs warnings that usually
identify the cause.

Behaviour that differs between demo and live mode is especially useful to report, since it normally
points at a metadata assumption that doesn't hold on real deployments.

---

## License

Contributions are accepted under the [Apache License 2.0](LICENSE). By submitting a pull request
you certify that you have the right to license your contribution under those terms.
