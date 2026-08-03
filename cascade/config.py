"""Configuration module for Cascade.

Reads configuration from environment variables with sensible defaults.
Provides factory functions for building the reader and LLM client based
on the active configuration (demo mode vs. live mode).
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    # These imports are only resolved at type-check time to avoid circular
    # imports at runtime (the modules reference config indirectly).
    from cascade.integrations.datahub_mcp import DataHubMCPReader, DataHubMCPWriter
    from cascade.integrations.fixture_loader import FixtureLoader


def _bool_env(name: str, default: bool = False) -> bool:
    """Read a boolean environment variable.  Accepts 'true'/'1'/'yes' (case-insensitive)."""
    raw = os.getenv(name, "").strip().lower()
    if raw == "":
        return default
    return raw in ("true", "1", "yes")


def _int_env(name: str, default: int) -> int:
    """Read an integer environment variable, falling back to *default* on parse errors."""
    raw = os.getenv(name, "").strip()
    if raw == "":
        return default
    try:
        return int(raw)
    except ValueError:
        return default


@dataclass
class CascadeConfig:
    """Central configuration for the Cascade agent.

    All fields are populated from environment variables.  The dataclass
    can be instantiated directly (useful in tests) or via
    :func:`load_config` which reads from the process environment.

    Attributes:
        datahub_gms_url: Base URL of the DataHub GMS endpoint.
        llm_provider:    LLM provider name (``"openai"``, ``"anthropic"``, or
                         ``"ollama"``).  ``None`` triggers rule-based fallback.
        llm_model:       Model identifier, e.g. ``"gpt-4o"`` or
                         ``"claude-sonnet-4-20250514"``.
        llm_api_key:     API key for the chosen provider.  ``None`` for Ollama
                         or rule-based mode.
        max_depth:       Maximum lineage traversal depth (default 5).
        cache_ttl:       In-memory report cache TTL in seconds (default 3600).
        demo_mode:       When ``True``, fixture files replace live DataHub and
                         LLM calls so the agent runs with zero external deps.
        cascade_public_url:
                         Externally reachable base URL of the Cascade web UI.
                         Used to build the report links that are written into
                         DataHub, so it must be a hostname DataHub users can
                         actually reach.
    """

    datahub_gms_url: str = field(
        default_factory=lambda: os.getenv("DATAHUB_GMS_URL", "http://localhost:8080")
    )
    llm_provider: str | None = field(
        default_factory=lambda: os.getenv("CASCADE_LLM_PROVIDER") or None
    )
    llm_model: str | None = field(
        default_factory=lambda: os.getenv("CASCADE_LLM_MODEL") or None
    )
    llm_api_key: str | None = field(
        default_factory=lambda: os.getenv("CASCADE_LLM_API_KEY") or None
    )
    max_depth: int = field(
        default_factory=lambda: _int_env("CASCADE_MAX_DEPTH", 5)
    )
    cache_ttl: int = field(
        default_factory=lambda: _int_env("CASCADE_CACHE_TTL", 3600)
    )
    demo_mode: bool = field(
        default_factory=lambda: _bool_env("CASCADE_DEMO_MODE", False)
    )
    cascade_public_url: str = field(
        default_factory=lambda: os.getenv("CASCADE_PUBLIC_URL", "http://localhost:8501")
    )
    datahub_token: str | None = field(
        default_factory=lambda: os.getenv("DATAHUB_GMS_TOKEN") or None
    )


def load_config() -> CascadeConfig:
    """Create a :class:`CascadeConfig` from the current process environment."""
    return CascadeConfig()


def build_reader(
    config: CascadeConfig,
) -> "DataHubMCPReader | FixtureLoader":
    """Factory that returns the appropriate metadata reader.

    * ``demo_mode=True``  → :class:`~cascade.integrations.fixture_loader.FixtureLoader`
      (reads pre-recorded JSON fixtures; no network calls).
    * ``demo_mode=False`` → :class:`~cascade.integrations.datahub_mcp.DataHubMCPReader`
      (drives DataHub's own MCP Server against *config.datahub_gms_url*).

    There is deliberately no transport switch. Live mode always goes through
    DataHub's MCP Server; the handful of aspects that server does not expose are
    resolved internally by :class:`DataHubMCPReader`, not by the caller.

    The return type is declared as a union so callers can rely on the shared
    interface without importing both concrete classes at module level.
    """
    if config.demo_mode:
        # Local import keeps the module importable even when the integration
        # dependencies (httpx, acryl-datahub) are not installed yet.
        from cascade.integrations.fixture_loader import FixtureLoader  # noqa: PLC0415

        return FixtureLoader()

    from cascade.integrations.datahub_mcp import DataHubMCPReader  # noqa: PLC0415

    return DataHubMCPReader(
        gms_url=config.datahub_gms_url,
        token=config.datahub_token,
        max_hops=config.max_depth,
    )


def build_writer(config: CascadeConfig) -> "DataHubMCPWriter":
    """Factory that returns the governance writer.

    Always DataHub's MCP Server. Tag, description and glossary writes go through
    MCP mutation tools; the report link goes through the ``addLink`` mutation,
    which is a different artifact from MCP's ``save_document`` and is what
    surfaces under the dataset's Documentation tab.
    """
    from cascade.integrations.datahub_mcp import DataHubMCPWriter  # noqa: PLC0415

    return DataHubMCPWriter(
        gms_url=config.datahub_gms_url,
        public_url=config.cascade_public_url,
        token=config.datahub_token,
    )


def build_llm_client(config: CascadeConfig) -> "LLMClientOrNone":
    """Factory that returns the appropriate LLM client (or None).

    Returns an LLM client whenever credentials are configured, regardless
    of demo mode. If no provider is configured, returns None (triggering
    rule-based fallback in the analyzer).
    """
    if not config.llm_provider:
        return None

    from cascade.integrations.llm_client import LLMClient  # noqa: PLC0415

    return LLMClient(
        provider=config.llm_provider,
        model=config.llm_model,
        api_key=config.llm_api_key,
    )


def build_narrative_llm_client(config: CascadeConfig):
    """Build an LLM client for narrative generation ONLY.

    Unlike build_llm_client(), this ignores demo_mode — it creates a client
    whenever LLM credentials are available, because we want conversational
    narratives even in demo mode (only impact analysis is rule-based in demo).
    """
    if not config.llm_provider:
        return None

    from cascade.integrations.llm_client import LLMClient  # noqa: PLC0415

    return LLMClient(
        provider=config.llm_provider,
        model=config.llm_model,
        api_key=config.llm_api_key,
    )


# ---------------------------------------------------------------------------
# Type alias used in the build_llm_client return annotation.
# We can't forward-reference a generic Union[LLMClient, None] without
# importing LLMClient (circular), so we use a module-level alias that is
# resolved only when a type-checker runs.
# ---------------------------------------------------------------------------
if TYPE_CHECKING:
    from cascade.integrations.llm_client import LLMClient

    LLMClientOrNone = LLMClient | None
else:
    LLMClientOrNone = object  # runtime placeholder; actual type doesn't matter
