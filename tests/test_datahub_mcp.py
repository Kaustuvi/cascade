"""Unit tests for the DataHub MCP reader and writer.

These tests mock the ``_call`` method (which drives the MCP protocol round-trip)
to verify that the reader and writer correctly parse response shapes and handle
failures without requiring a running DataHub instance.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from cascade.models.schemas import (
    ImpactClassification,
)


# ---------------------------------------------------------------------------
# Reader tests
# ---------------------------------------------------------------------------

class TestDataHubMCPReader:
    """DataHubMCPReader parses MCP tool responses into Cascade models."""

    @pytest.fixture
    def reader(self):
        """Return a reader with the MCP client session mocked out."""
        with patch("cascade.integrations.datahub_mcp._ensure_mcp_server"):
            from cascade.integrations.datahub_mcp import DataHubMCPReader

            r = DataHubMCPReader.__new__(DataHubMCPReader)
            r.gms_url = "http://localhost:8080"
            r.graphql_url = "http://localhost:8080/api/graphql"
            r.token = None
            r.max_hops = 5
            r._server = None
            r._client = None
            # Mock _call and the GraphQL fallbacks
            r._call = AsyncMock()
            r._graphql = AsyncMock()
            r._graphql.get_queries = AsyncMock(return_value=[])
            r._graphql.get_upstream_column_refs = AsyncMock(return_value=set())
        return r

    @pytest.mark.asyncio
    async def test_search_datasets_parses_results(self, reader):
        reader._call.return_value = {
            "searchResults": [
                {
                    "entity": {
                        "urn": "urn:li:dataset:(urn:li:dataPlatform:snowflake,db.schema.tbl,PROD)",
                        "type": "DATASET",
                        "properties": {"name": "tbl"},
                        "platform": {"name": "snowflake"},
                        "editableProperties": {"description": "A table"},
                    }
                }
            ]
        }
        results = await reader.search_datasets("tbl", limit=5)
        assert len(results) == 1
        assert results[0].name == "tbl"
        assert results[0].platform == "snowflake"
        assert results[0].urn.endswith("PROD)")

    @pytest.mark.asyncio
    async def test_search_datasets_handles_empty(self, reader):
        reader._call.return_value = None
        results = await reader.search_datasets("nothing")
        assert results == []

    @pytest.mark.asyncio
    async def test_get_downstream_lineage_parses_entities(self, reader):
        reader._call.return_value = {
            "downstreams": {
                "total": 2,
                "searchResults": [
                    {
                        "entity": {
                            "urn": "urn:li:dataset:(urn:li:dataPlatform:dbt,db.model,PROD)",
                            "type": "DATASET",
                            "name": "model",
                            "platform": {"name": "dbt"},
                        },
                        "degree": 1,
                    },
                    {
                        "entity": {
                            "urn": "urn:li:dataset:(urn:li:dataPlatform:looker,view,PROD)",
                            "type": "DATASET",
                            "name": "view",
                            "platform": {"name": "looker"},
                        },
                        "degree": 2,
                    },
                ],
            }
        }
        entities = await reader.get_downstream_lineage("urn:li:dataset:src")
        assert len(entities) == 2
        assert entities[0].name == "model"
        assert entities[0].depth == 1
        assert entities[1].platform == "looker"

    @pytest.mark.asyncio
    async def test_get_downstream_lineage_excludes_self(self, reader):
        src = "urn:li:dataset:(urn:li:dataPlatform:snowflake,src,PROD)"
        reader._call.return_value = {
            "downstreams": {
                "searchResults": [
                    {"entity": {"urn": src, "type": "DATASET", "name": "src"}, "degree": 0},
                    {"entity": {"urn": "urn:li:dataset:(urn:li:dataPlatform:dbt,other,PROD)", "type": "DATASET", "name": "other"}, "degree": 1},
                ]
            }
        }
        entities = await reader.get_downstream_lineage(src)
        assert len(entities) == 1
        assert entities[0].name == "other"

    @pytest.mark.asyncio
    async def test_get_schema_fields_parses_fields(self, reader):
        reader._call.return_value = {
            "urn": "urn:li:dataset:x",
            "fields": [
                {"fieldPath": "id", "nativeDataType": "NUMBER(38,0)", "nullable": False},
                {"fieldPath": "name", "nativeDataType": "VARCHAR", "nullable": True, "glossaryTerms": ["PII"]},
            ],
        }
        fields = await reader.get_schema_fields(
            "urn:li:dataset:(urn:li:dataPlatform:snowflake,x,PROD)"
        )
        assert len(fields) == 2
        assert fields[0].name == "id"
        assert fields[0].nullable is False
        assert fields[1].glossary_terms == ["PII"]

    @pytest.mark.asyncio
    async def test_get_schema_fields_skips_non_datasets(self, reader):
        """Dashboards have no schema — should return empty without calling MCP."""
        fields = await reader.get_schema_fields("urn:li:dashboard:(looker,123)")
        assert fields == []
        reader._call.assert_not_called()

    @pytest.mark.asyncio
    async def test_get_queries_delegates_to_graphql(self, reader):
        """get_queries always goes through GraphQL, not MCP."""
        await reader.get_queries("urn:li:dataset:x")
        reader._graphql.get_queries.assert_called_once_with("urn:li:dataset:x")
        reader._call.assert_not_called()

    @pytest.mark.asyncio
    async def test_get_upstream_column_refs_delegates_to_graphql(self, reader):
        await reader.get_upstream_column_refs("urn:li:dataset:x")
        reader._graphql.get_upstream_column_refs.assert_called_once_with("urn:li:dataset:x")


# ---------------------------------------------------------------------------
# Writer tests
# ---------------------------------------------------------------------------

class TestDataHubMCPWriter:
    """DataHubMCPWriter correctly invokes MCP mutation tools."""

    @pytest.fixture
    def writer(self):
        with patch("cascade.integrations.datahub_mcp._ensure_mcp_server"):
            from cascade.integrations.datahub_mcp import DataHubMCPWriter, _MCPSession

            w = DataHubMCPWriter.__new__(DataHubMCPWriter)
            w.gms_url = "http://localhost:8080"
            w.public_url = "http://localhost:8501"
            w._mcp = _MCPSession.__new__(_MCPSession)
            w._mcp.gms_url = "http://localhost:8080"
            w._mcp.token = None
            w._mcp._server = None
            w._mcp._client = None
            w._mcp._call = AsyncMock(return_value="Success")
        return w

    @pytest.mark.asyncio
    async def test_add_deprecation_tag_calls_add_tags_twice(self, writer):
        """Should call add_tags once for column, once for dataset."""
        with patch.object(writer, "_ensure_tag_entity", new_callable=AsyncMock):
            ok = await writer.add_deprecation_tag(
                "urn:li:dataset:x", "order_total", "test reason"
            )
        assert ok is True
        # Two calls: column-level and dataset-level
        calls = writer._mcp._call.call_args_list
        assert len(calls) == 2
        # First call should have column_paths
        assert calls[0][0][0] == "add_tags"
        assert "column_paths" in calls[0][0][1]
        assert calls[0][0][1]["column_paths"] == ["order_total"]
        # Second call should not have column_paths
        assert calls[1][0][0] == "add_tags"
        assert "column_paths" not in calls[1][0][1] or calls[1][0][1].get("column_paths") is None

    @pytest.mark.asyncio
    async def test_update_description_calls_mcp_with_append(self, writer):
        with patch.object(writer, "_get_siblings", new_callable=AsyncMock, return_value=[]):
            with patch.object(writer, "_read_description", new_callable=AsyncMock, return_value="Existing desc"):
                ok = await writer.update_description("urn:li:dataset:x", "CRITICAL warning")
        assert ok is True
        call_args = writer._mcp._call.call_args[0]
        assert call_args[0] == "update_description"
        assert call_args[1]["operation"] == "append"
        assert "CASCADE IMPACT WARNING" in call_args[1]["description"]

    @pytest.mark.asyncio
    async def test_update_description_skips_if_already_present(self, writer):
        with patch.object(writer, "_get_siblings", new_callable=AsyncMock, return_value=[]):
            with patch.object(writer, "_read_description", new_callable=AsyncMock, return_value="[CASCADE IMPACT WARNING] already here"):
                ok = await writer.update_description("urn:li:dataset:x", "new warning")
        assert ok is True
        writer._mcp._call.assert_not_called()

    @pytest.mark.asyncio
    async def test_add_deprecation_tag_returns_false_on_mcp_failure(self, writer):
        writer._mcp._call = AsyncMock(return_value=None)
        with patch.object(writer, "_ensure_tag_entity", new_callable=AsyncMock):
            ok = await writer.add_deprecation_tag("urn:x", "col", "reason")
        assert ok is False
