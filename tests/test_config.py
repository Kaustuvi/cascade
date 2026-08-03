"""Unit tests for cascade/config.py.

Tests cover:
- CascadeConfig default values
- CascadeConfig reading from environment variables
- build_reader() factory (demo vs. live)
- build_llm_client() factory (demo, no-provider, with-provider)
- _bool_env and _int_env helpers
"""

import importlib
import os
import sys
from unittest.mock import MagicMock, patch

import pytest


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _reload_config():
    """Re-import config so env-var defaults are re-evaluated."""
    if "cascade.config" in sys.modules:
        del sys.modules["cascade.config"]
    return importlib.import_module("cascade.config")


# ---------------------------------------------------------------------------
# CascadeConfig — defaults
# ---------------------------------------------------------------------------

class TestCascadeConfigDefaults:
    """CascadeConfig should expose sensible defaults when no env vars are set."""

    def test_default_gms_url(self, monkeypatch):
        monkeypatch.delenv("DATAHUB_GMS_URL", raising=False)
        from cascade.config import CascadeConfig
        cfg = CascadeConfig()
        assert cfg.datahub_gms_url == "http://localhost:8080"

    def test_default_max_depth(self, monkeypatch):
        monkeypatch.delenv("CASCADE_MAX_DEPTH", raising=False)
        from cascade.config import CascadeConfig
        cfg = CascadeConfig()
        assert cfg.max_depth == 5

    def test_default_cache_ttl(self, monkeypatch):
        monkeypatch.delenv("CASCADE_CACHE_TTL", raising=False)
        from cascade.config import CascadeConfig
        cfg = CascadeConfig()
        assert cfg.cache_ttl == 3600

    def test_default_demo_mode_is_false(self, monkeypatch):
        monkeypatch.delenv("CASCADE_DEMO_MODE", raising=False)
        from cascade.config import CascadeConfig
        cfg = CascadeConfig()
        assert cfg.demo_mode is False

    def test_default_llm_fields_are_none(self, monkeypatch):
        for var in ("CASCADE_LLM_PROVIDER", "CASCADE_LLM_MODEL", "CASCADE_LLM_API_KEY"):
            monkeypatch.delenv(var, raising=False)
        from cascade.config import CascadeConfig
        cfg = CascadeConfig()
        assert cfg.llm_provider is None
        assert cfg.llm_model is None
        assert cfg.llm_api_key is None


# ---------------------------------------------------------------------------
# CascadeConfig — env var reading
# ---------------------------------------------------------------------------

class TestCascadeConfigEnvVars:
    """CascadeConfig fields should reflect environment variables."""

    def test_gms_url_from_env(self, monkeypatch):
        monkeypatch.setenv("DATAHUB_GMS_URL", "http://datahub:9090")
        from cascade.config import CascadeConfig
        cfg = CascadeConfig()
        assert cfg.datahub_gms_url == "http://datahub:9090"

    def test_max_depth_from_env(self, monkeypatch):
        monkeypatch.setenv("CASCADE_MAX_DEPTH", "10")
        from cascade.config import CascadeConfig
        cfg = CascadeConfig()
        assert cfg.max_depth == 10

    def test_cache_ttl_from_env(self, monkeypatch):
        monkeypatch.setenv("CASCADE_CACHE_TTL", "7200")
        from cascade.config import CascadeConfig
        cfg = CascadeConfig()
        assert cfg.cache_ttl == 7200

    @pytest.mark.parametrize("value", ["true", "True", "TRUE", "1", "yes", "YES"])
    def test_demo_mode_true_variants(self, monkeypatch, value):
        monkeypatch.setenv("CASCADE_DEMO_MODE", value)
        from cascade.config import CascadeConfig
        cfg = CascadeConfig()
        assert cfg.demo_mode is True

    @pytest.mark.parametrize("value", ["false", "False", "0", "no", ""])
    def test_demo_mode_false_variants(self, monkeypatch, value):
        monkeypatch.setenv("CASCADE_DEMO_MODE", value)
        from cascade.config import CascadeConfig
        cfg = CascadeConfig()
        assert cfg.demo_mode is False

    def test_llm_fields_from_env(self, monkeypatch):
        monkeypatch.setenv("CASCADE_LLM_PROVIDER", "openai")
        monkeypatch.setenv("CASCADE_LLM_MODEL", "gpt-4o")
        monkeypatch.setenv("CASCADE_LLM_API_KEY", "sk-test")
        from cascade.config import CascadeConfig
        cfg = CascadeConfig()
        assert cfg.llm_provider == "openai"
        assert cfg.llm_model == "gpt-4o"
        assert cfg.llm_api_key == "sk-test"

    def test_invalid_max_depth_falls_back_to_default(self, monkeypatch):
        monkeypatch.setenv("CASCADE_MAX_DEPTH", "not-a-number")
        from cascade.config import CascadeConfig
        cfg = CascadeConfig()
        assert cfg.max_depth == 5

    def test_invalid_cache_ttl_falls_back_to_default(self, monkeypatch):
        monkeypatch.setenv("CASCADE_CACHE_TTL", "???")
        from cascade.config import CascadeConfig
        cfg = CascadeConfig()
        assert cfg.cache_ttl == 3600


# ---------------------------------------------------------------------------
# build_reader()
# ---------------------------------------------------------------------------

class TestBuildReader:
    """build_reader should return the correct reader depending on demo_mode."""

    def test_demo_mode_returns_fixture_loader(self):
        from cascade.config import CascadeConfig, build_reader

        cfg = CascadeConfig(demo_mode=True)

        fixture_loader_mock = MagicMock()
        fixture_loader_cls = MagicMock(return_value=fixture_loader_mock)

        with patch.dict("sys.modules", {"cascade.integrations.fixture_loader": MagicMock(FixtureLoader=fixture_loader_cls)}):
            # Re-import to pick up patched module
            import importlib
            import cascade.config as cfg_mod
            importlib.reload(cfg_mod)
            result = cfg_mod.build_reader(cfg)

        # The FixtureLoader constructor should have been called with no args
        fixture_loader_cls.assert_called_once_with()
        assert result is fixture_loader_mock

    def test_live_mode_returns_mcp_reader(self):
        """Live mode must go through DataHub's MCP Server, not raw GraphQL."""
        from cascade.config import CascadeConfig

        cfg = CascadeConfig(demo_mode=False, datahub_gms_url="http://dh:8080")

        reader_mock = MagicMock()
        reader_cls = MagicMock(return_value=reader_mock)

        with patch.dict("sys.modules", {"cascade.integrations.datahub_mcp": MagicMock(DataHubMCPReader=reader_cls)}):
            import importlib
            import cascade.config as cfg_mod
            importlib.reload(cfg_mod)
            result = cfg_mod.build_reader(cfg)

        reader_cls.assert_called_once()
        assert result is reader_mock

    def test_live_mode_passes_gms_url_token_and_depth(self):
        """GMS URL, token and traversal depth must all reach the MCP reader."""
        from cascade.config import CascadeConfig

        cfg = CascadeConfig(
            demo_mode=False,
            datahub_gms_url="http://custom:9999",
            datahub_token="pat-123",
            max_depth=7,
        )
        reader_cls = MagicMock(return_value=MagicMock())

        with patch.dict("sys.modules", {"cascade.integrations.datahub_mcp": MagicMock(DataHubMCPReader=reader_cls)}):
            import importlib
            import cascade.config as cfg_mod
            importlib.reload(cfg_mod)
            cfg_mod.build_reader(cfg)

        _, kwargs = reader_cls.call_args
        assert kwargs.get("gms_url") == "http://custom:9999"
        assert kwargs.get("token") == "pat-123"
        assert kwargs.get("max_hops") == 7


# ---------------------------------------------------------------------------
# build_writer()
# ---------------------------------------------------------------------------

class TestBuildWriter:
    """build_writer always returns the MCP-backed writer — there is no switch."""

    def test_returns_mcp_writer_with_config_values(self):
        from cascade.config import CascadeConfig

        cfg = CascadeConfig(
            demo_mode=False,
            datahub_gms_url="http://dh:8080",
            cascade_public_url="http://cascade:8501",
            datahub_token="pat-abc",
        )
        writer_mock = MagicMock()
        writer_cls = MagicMock(return_value=writer_mock)

        with patch.dict("sys.modules", {"cascade.integrations.datahub_mcp": MagicMock(DataHubMCPWriter=writer_cls)}):
            import importlib
            import cascade.config as cfg_mod
            importlib.reload(cfg_mod)
            result = cfg_mod.build_writer(cfg)

        writer_cls.assert_called_once_with(
            gms_url="http://dh:8080",
            public_url="http://cascade:8501",
            token="pat-abc",
        )
        assert result is writer_mock

    def test_demo_mode_still_returns_mcp_writer(self):
        """Demo mode swaps the metadata source, not the write path."""
        from cascade.config import CascadeConfig

        cfg = CascadeConfig(demo_mode=True)
        writer_cls = MagicMock(return_value=MagicMock())

        with patch.dict("sys.modules", {"cascade.integrations.datahub_mcp": MagicMock(DataHubMCPWriter=writer_cls)}):
            import importlib
            import cascade.config as cfg_mod
            importlib.reload(cfg_mod)
            cfg_mod.build_writer(cfg)

        writer_cls.assert_called_once()


# ---------------------------------------------------------------------------
# build_llm_client()
# ---------------------------------------------------------------------------

class TestBuildLlmClient:
    """build_llm_client returns a client whenever credentials are configured.

    Demo mode swaps the *metadata source* for fixtures; it does not disable the
    LLM. Reasoning quality should not depend on whether DataHub is reachable.
    """

    def test_demo_mode_still_returns_client(self):
        """Demo mode must not suppress the LLM — fixtures replace DataHub, not reasoning."""
        from cascade.config import CascadeConfig

        cfg = CascadeConfig(demo_mode=True, llm_provider="openai", llm_api_key="sk-key")
        client_cls = MagicMock(return_value=MagicMock())

        with patch.dict("sys.modules", {"cascade.integrations.llm_client": MagicMock(LLMClient=client_cls)}):
            import importlib
            import cascade.config as cfg_mod
            importlib.reload(cfg_mod)
            result = cfg_mod.build_llm_client(cfg)

        client_cls.assert_called_once()
        assert result is not None

    def test_demo_mode_without_provider_returns_none(self):
        """With no provider configured, demo mode falls back to rule-based analysis."""
        from cascade.config import CascadeConfig, build_llm_client
        cfg = CascadeConfig(demo_mode=True, llm_provider=None)
        assert build_llm_client(cfg) is None

    def test_no_provider_returns_none(self):
        from cascade.config import CascadeConfig, build_llm_client
        cfg = CascadeConfig(demo_mode=False, llm_provider=None)
        assert build_llm_client(cfg) is None

    def test_empty_provider_returns_none(self):
        """An empty string for llm_provider should be treated the same as None."""
        from cascade.config import CascadeConfig, build_llm_client
        cfg = CascadeConfig(demo_mode=False, llm_provider="")
        # Empty string: build_llm_client checks `if not config.llm_provider`
        assert build_llm_client(cfg) is None

    def test_with_provider_returns_llm_client(self):
        from cascade.config import CascadeConfig

        cfg = CascadeConfig(
            demo_mode=False,
            llm_provider="openai",
            llm_model="gpt-4o",
            llm_api_key="sk-test",
        )
        client_mock = MagicMock()
        client_cls = MagicMock(return_value=client_mock)

        with patch.dict("sys.modules", {"cascade.integrations.llm_client": MagicMock(LLMClient=client_cls)}):
            import importlib
            import cascade.config as cfg_mod
            importlib.reload(cfg_mod)
            result = cfg_mod.build_llm_client(cfg)

        client_cls.assert_called_once_with(provider="openai", model="gpt-4o", api_key="sk-test")
        assert result is client_mock

    def test_anthropic_provider_passes_correct_args(self):
        from cascade.config import CascadeConfig

        cfg = CascadeConfig(
            demo_mode=False,
            llm_provider="anthropic",
            llm_model="claude-sonnet-4-20250514",
            llm_api_key="ant-key",
        )
        client_cls = MagicMock(return_value=MagicMock())

        with patch.dict("sys.modules", {"cascade.integrations.llm_client": MagicMock(LLMClient=client_cls)}):
            import importlib
            import cascade.config as cfg_mod
            importlib.reload(cfg_mod)
            cfg_mod.build_llm_client(cfg)

        client_cls.assert_called_once_with(provider="anthropic", model="claude-sonnet-4-20250514", api_key="ant-key")

    def test_ollama_provider_no_api_key(self):
        """Ollama provider doesn't need an API key; None should be passed through."""
        from cascade.config import CascadeConfig

        cfg = CascadeConfig(
            demo_mode=False,
            llm_provider="ollama",
            llm_model="llama3",
            llm_api_key=None,
        )
        client_cls = MagicMock(return_value=MagicMock())

        with patch.dict("sys.modules", {"cascade.integrations.llm_client": MagicMock(LLMClient=client_cls)}):
            import importlib
            import cascade.config as cfg_mod
            importlib.reload(cfg_mod)
            cfg_mod.build_llm_client(cfg)

        client_cls.assert_called_once_with(provider="ollama", model="llama3", api_key=None)


# ---------------------------------------------------------------------------
# load_config()
# ---------------------------------------------------------------------------

class TestLoadConfig:
    def test_returns_cascade_config_instance(self):
        from cascade.config import CascadeConfig, load_config
        cfg = load_config()
        assert isinstance(cfg, CascadeConfig)
