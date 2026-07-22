"""DataHub MCP Server client for read operations.

Wraps DataHub's MCP Server HTTP API using JSON-RPC 2.0 over HTTP.
The DataHub MCP Server is typically available at http://localhost:8080/mcp.

Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 10.1
"""

from __future__ import annotations

import httpx

from cascade.models.schemas import (
    DatasetQuery,
    DownstreamEntity,
    EntityDetails,
    SchemaField,
    SearchResult,
)


class DataHubReader:
    """Client for DataHub's MCP Server HTTP API (read-only operations).

    Uses JSON-RPC 2.0 over HTTP POST to call DataHub MCP tools.
    Supports lineage traversal, schema inspection, query retrieval,
    entity detail fetching, and dataset search.

    Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 10.1

    Args:
        gms_url: Base URL of the DataHub GMS endpoint (default: http://localhost:8080).
                 The MCP endpoint is derived by appending ``/mcp``.
    """

    def __init__(self, gms_url: str = "http://localhost:8080") -> None:
        self.mcp_url = gms_url.rstrip("/") + "/mcp"
        self._client = httpx.AsyncClient(timeout=30.0)

    async def _call_tool(self, tool_name: str, arguments: dict) -> dict:
        """Call a DataHub MCP tool via HTTP POST using JSON-RPC 2.0.

        Args:
            tool_name: Name of the MCP tool to invoke (e.g. ``"get_lineage"``).
            arguments: Keyword arguments to pass to the tool.

        Returns:
            The ``result`` field from the JSON-RPC response.

        Raises:
            httpx.HTTPStatusError: On non-2xx HTTP responses.
            RuntimeError: When the MCP server returns a JSON-RPC error object.
        """
        payload = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {
                "name": tool_name,
                "arguments": arguments,
            },
        }
        response = await self._client.post(self.mcp_url, json=payload)
        response.raise_for_status()
        data = response.json()
        if "error" in data:
            raise RuntimeError(f"DataHub MCP error: {data['error']}")
        return data.get("result", {})

    # ------------------------------------------------------------------
    # Lineage (Requirement 2.1, 2.2)
    # ------------------------------------------------------------------

    async def get_downstream_lineage(
        self,
        dataset_urn: str,
        max_depth: int = 5,
    ) -> list[DownstreamEntity]:
        """Recursively traverse downstream lineage with cycle detection.

        Performs a breadth-first traversal up to *max_depth* hops from
        *dataset_urn*, returning a flat list of all reachable downstream
        entities with their traversal depth.  A ``visited`` set prevents
        infinite loops in circular lineage graphs.

        Requirements: 2.1, 2.2

        Args:
            dataset_urn: DataHub URN of the source dataset.
            max_depth:   Maximum traversal depth (default 5).

        Returns:
            Flat list of :class:`~cascade.models.schemas.DownstreamEntity`
            objects, ordered by discovery sequence.
        """
        visited: set[str] = set()
        result: list[DownstreamEntity] = []
        await self._traverse_lineage(dataset_urn, max_depth, 0, visited, result)
        return result

    async def _traverse_lineage(
        self,
        urn: str,
        max_depth: int,
        current_depth: int,
        visited: set[str],
        result: list[DownstreamEntity],
    ) -> None:
        """Recursive helper for :meth:`get_downstream_lineage`.

        Args:
            urn:           Current entity URN being expanded.
            max_depth:     Traversal depth ceiling.
            current_depth: How deep we currently are (0 = source dataset).
            visited:       Set of already-processed URNs (mutation shared).
            result:        Accumulator for discovered entities (mutation shared).
        """
        if current_depth >= max_depth or urn in visited:
            return
        visited.add(urn)

        raw = await self._call_tool(
            "get_lineage",
            {"urn": urn, "direction": "downstream", "max_hops": 1},
        )
        # DataHub MCP may use different keys depending on version/tool
        entities = (
            raw.get("relationships")
            or raw.get("entities")
            or []
        )

        for entity in entities:
            entity_urn = entity.get("urn", "")
            if not entity_urn or entity_urn in visited:
                continue

            downstream = DownstreamEntity(
                urn=entity_urn,
                name=entity.get("name", entity_urn.split(",")[-1].rstrip(")")),
                type=entity.get("type", "dataset"),
                platform=entity.get("platform", "unknown"),
                depth=current_depth + 1,
                owners=entity.get("owners", []),
            )
            result.append(downstream)
            await self._traverse_lineage(
                entity_urn,
                max_depth,
                current_depth + 1,
                visited,
                result,
            )

    # ------------------------------------------------------------------
    # Schema fields (Requirement 2.4)
    # ------------------------------------------------------------------

    async def get_schema_fields(self, dataset_urn: str) -> list[SchemaField]:
        """Fetch all schema fields for a dataset.

        Requirements: 2.4

        Args:
            dataset_urn: DataHub URN of the target dataset.

        Returns:
            List of :class:`~cascade.models.schemas.SchemaField` objects.
        """
        raw = await self._call_tool("list_schema_fields", {"urn": dataset_urn})
        fields = raw.get("fields") or raw.get("schemaFields") or []
        return [
            SchemaField(
                name=f.get("fieldPath", f.get("name", "")),
                type=f.get("nativeDataType", f.get("type", "UNKNOWN")),
                nullable=f.get("nullable", True),
                description=f.get("description"),
                glossary_terms=[
                    t.get("urn", t) if isinstance(t, dict) else t
                    for t in f.get("glossaryTerms", [])
                ],
            )
            for f in fields
        ]

    # ------------------------------------------------------------------
    # Queries (Requirement 2.5)
    # ------------------------------------------------------------------

    async def get_queries(self, dataset_urn: str) -> list[DatasetQuery]:
        """Fetch SQL queries associated with a dataset.

        Only returns entries that contain a non-empty query string.

        Requirements: 2.5

        Args:
            dataset_urn: DataHub URN of the target dataset.

        Returns:
            List of :class:`~cascade.models.schemas.DatasetQuery` objects.
        """
        raw = await self._call_tool("get_dataset_queries", {"urn": dataset_urn})
        queries = raw.get("queries") or []
        return [
            DatasetQuery(
                query_text=q.get("query", q.get("queryText", "")),
                query_type=q.get("type", q.get("queryType", "select")).lower(),
                last_run=q.get("lastRun", q.get("created")),
            )
            for q in queries
            if q.get("query") or q.get("queryText")
        ]

    # ------------------------------------------------------------------
    # Entity details (Requirement 2.4, 3.1)
    # ------------------------------------------------------------------

    async def get_entity_details(self, urn: str) -> EntityDetails:
        """Fetch full metadata for any DataHub entity.

        Requirements: 2.4, 3.1

        Args:
            urn: DataHub URN of the target entity.

        Returns:
            :class:`~cascade.models.schemas.EntityDetails` with ownership,
            tags, glossary terms, assertions, and SLA information.
        """
        raw = await self._call_tool("get_entity", {"urn": urn})
        # Some MCP tool versions nest the payload under an "entity" key
        entity = raw.get("entity", raw)
        return EntityDetails(
            urn=urn,
            name=entity.get("name", urn.split(",")[-1].rstrip(")")),
            type=entity.get("type", "dataset"),
            platform=entity.get("platform", "unknown"),
            owners=[
                o.get("owner", o) if isinstance(o, dict) else o
                for o in entity.get("owners", [])
            ],
            tags=[
                t.get("tag", t) if isinstance(t, dict) else t
                for t in entity.get("tags", [])
            ],
            glossary_terms=[
                t.get("urn", t) if isinstance(t, dict) else t
                for t in entity.get("glossaryTerms", [])
            ],
            assertions=entity.get("assertions", []),
            has_freshness_sla=bool(
                entity.get("freshnessContract")
                or entity.get("hasFreshnessSla", False)
            ),
            active_viewers=bool(entity.get("activeViewers", False)),
        )

    # ------------------------------------------------------------------
    # Search (Requirement 2.3, 11.1)
    # ------------------------------------------------------------------

    async def search_datasets(
        self,
        query: str,
        limit: int = 10,
    ) -> list[SearchResult]:
        """Search DataHub for datasets matching a keyword query.

        Requirements: 2.3, 11.1

        Args:
            query: Free-text search query.
            limit: Maximum number of results to return (default 10).

        Returns:
            List of :class:`~cascade.models.schemas.SearchResult` objects.
            Only results with a non-empty ``urn`` are included.
        """
        raw = await self._call_tool(
            "search",
            {"query": query, "entity_types": ["dataset"], "limit": limit},
        )
        results = raw.get("results") or raw.get("entities") or []
        return [
            SearchResult(
                urn=r.get("urn", ""),
                name=r.get("name", r.get("urn", "").split(",")[-1].rstrip(")")),
                type=r.get("type", "dataset"),
                platform=r.get("platform", "unknown"),
                description=r.get("description"),
            )
            for r in results
            if r.get("urn")
        ]

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    async def close(self) -> None:
        """Close the underlying HTTP client and release connections."""
        await self._client.aclose()

    async def __aenter__(self) -> "DataHubReader":
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.close()
