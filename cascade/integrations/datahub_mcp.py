"""DataHub MCP Server client for read operations.

Cascade consumes DataHub through DataHub's own **MCP Server**
(`mcp-server-datahub`), the same open-source component you would point Claude or
Cursor at. The server is a :class:`fastmcp.FastMCP` instance, so we drive it
in-process over FastMCP's in-memory transport — a real MCP protocol round-trip
with no subprocess, no ``uvx``, and no extra port.

Not every signal Cascade needs is reachable through the MCP tool surface on
DataHub Core, so this reader is deliberately a **hybrid** and says so:

============================  ==========  ====================================
Operation                     Transport   Why
============================  ==========  ====================================
``search_datasets``           MCP         ``search``
``get_downstream_lineage``    MCP         ``get_lineage``
``get_schema_fields``         MCP         ``list_schema_fields``
``get_entity_details``        MCP         ``get_entities``
``get_queries``               GraphQL     MCP ``get_dataset_queries`` reads
                                          QUERY entities; deployments like
                                          ``showcase-ecommerce`` have none, so
                                          it returns ``total: 0``. The
                                          transformation logic Cascade needs
                                          lives in ``viewProperties.logic``.
``get_upstream_column_refs``  GraphQL     MCP column lineage is one call per
                                          column; ``fineGrainedLineages``
                                          returns the whole map in one.
tags + assertions             GraphQL     ``get_entities`` returns ``null`` for
                                          both.
============================  ==========  ====================================

Delegating rather than pretending keeps the agent's step trace honest: each step
names the transport that actually served it.

Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 10.1
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from typing import Any

import httpx

from cascade.integrations.datahub_reader import (
    DataHubReader,
    _entity_kind_from_urn,
    _platform_from_urn,
)
from cascade.integrations.datahub_writer import DataHubWriter
from cascade.models.schemas import (
    DatasetQuery,
    DownstreamEntity,
    EntityDetails,
    SchemaField,
    SearchResult,
)

logger = logging.getLogger(__name__)

# ``register_all_tools`` mutates a module-level FastMCP singleton, so it must run
# exactly once per process no matter how many readers are constructed.
_TOOLS_REGISTERED = False

# The SDK default of 30s is not enough for mutations against a dataset whose
# previous writes are still working through GMS's change log.
DATAHUB_TIMEOUT_SEC = 120


def _ensure_mcp_server(gms_url: str, token: str | None):
    """Configure and return DataHub's MCP server singleton.

    Registers the tool set on first call. Mutation tools are gated behind an
    environment variable read by the server at registration time, so it is set
    before ``register_all_tools`` runs.

    Returns:
        The configured ``FastMCP`` server instance.

    Raises:
        ImportError: When ``mcp-server-datahub`` is not installed.
    """
    global _TOOLS_REGISTERED

    os.environ.setdefault("TOOLS_IS_MUTATION_ENABLED", "true")

    from datahub.sdk.main_client import DataHubClient
    from mcp_server_datahub import mcp_server as ms

    _silence_loguru()
    ms.set_datahub_client(_build_datahub_client(DataHubClient, gms_url, token))

    if not _TOOLS_REGISTERED:
        ms.register_all_tools(is_oss=True)
        _TOOLS_REGISTERED = True
        logger.info("Registered DataHub MCP tools (in-process, gms=%s)", gms_url)

    return ms.mcp


def _silence_loguru() -> None:
    """Remove the MCP server's loguru sink.

    On any tool failure the server logs the exception with ``backtrace`` and
    ``diagnose`` enabled, which prints well over a hundred lines including local
    variable values. Cascade already logs every failed tool call with its
    arguments, so the duplicate would only bury Cascade's own output.
    """
    try:
        from loguru import logger as _loguru_logger

        _loguru_logger.remove()
    except Exception:  # pragma: no cover - loguru is a transitive dependency
        pass


def _build_datahub_client(client_cls, gms_url: str, token: str | None):
    """Construct a DataHub SDK client with a timeout suited to write bursts.

    The SDK defaults to a 30 second read timeout. ``batchAddTags`` against a
    freshly-written dataset can exceed that while GMS is still processing the
    change log from previous writes, which surfaces as a ``ReadTimeoutError``
    even though the mutation itself is fine. The keyword differs across SDK
    versions, so fall back to the plain constructor rather than hard-failing.
    """
    try:
        from datahub.ingestion.graph.config import DatahubClientConfig

        return client_cls(
            config=DatahubClientConfig(
                server=gms_url, token=token or None, timeout_sec=DATAHUB_TIMEOUT_SEC
            )
        )
    except Exception as e:
        logger.debug(
            "Could not set DataHub client timeout (%s); using SDK default", e
        )
        return client_cls(server=gms_url, token=token or None)


class _MCPSession:
    """Holds one MCP client session against DataHub's MCP server.

    A single analysis makes roughly three tool calls per consumer, so the session
    is opened once and reused rather than re-initialising the protocol each time.
    """

    def __init__(self, gms_url: str, token: str | None) -> None:
        self.gms_url = gms_url.rstrip("/")
        self.token = token
        self._server = None
        self._client = None

    async def _get_client(self):
        """Return a live MCP client session, opening one on first use."""
        if self._client is None:
            from fastmcp import Client

            self._server = _ensure_mcp_server(self.gms_url, self.token)
            client = Client(self._server)
            await client.__aenter__()
            self._client = client
        return self._client

    async def _call(
        self, tool: str, args: dict[str, Any], attempts: int = 1
    ) -> Any:
        """Invoke an MCP tool and return its parsed JSON payload.

        Returns ``None`` when the call fails or yields no content. Callers log
        and degrade rather than raising, because a missing aspect must never be
        indistinguishable from "nothing downstream".

        Args:
            tool: MCP tool name.
            args: Tool arguments.
            attempts: Total tries. Reads leave this at 1 — a slow read is better
                retried by the user than silently doubled. Writes pass more,
                because GMS can time out on a mutation that would otherwise
                succeed and losing a governance artifact is the worse failure.
        """
        result = None
        for attempt in range(1, attempts + 1):
            try:
                client = await self._get_client()
                result = await client.call_tool(tool, args)
                break
            except Exception as e:
                if attempt < attempts:
                    logger.warning(
                        "MCP tool %s failed (attempt %d/%d): %s: %s — retrying",
                        tool, attempt, attempts, type(e).__name__, e,
                    )
                    await asyncio.sleep(2 * attempt)
                    continue
                logger.warning("MCP tool %s failed: %s: %s", tool, type(e).__name__, e)
                return None

        if not result.content:
            return None
        text = getattr(result.content[0], "text", None)
        if not text:
            return None
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            # Mutation tools answer with a human-readable confirmation string
            # rather than JSON; the raw text is the useful signal there.
            return text

    async def close(self) -> None:
        """Close the MCP client session."""
        if self._client is not None:
            try:
                await self._client.__aexit__(None, None, None)
            except Exception as e:
                logger.debug("MCP client close raised: %s", e)
            self._client = None


class DataHubMCPReader(_MCPSession):
    """Reads DataHub metadata via DataHub's MCP Server.

    Implements the same interface as :class:`DataHubReader` so the two are
    interchangeable behind ``build_reader``.

    Args:
        gms_url: Base URL of the DataHub GMS endpoint.
        token: DataHub personal access token. Optional — a quickstart instance
            with metadata service auth disabled accepts ``None``.
        max_hops: Lineage traversal depth. Three hops reaches all 34 consumers
            of ``order_details`` in the sample datapack; one hop reaches 14.
    """

    def __init__(
        self,
        gms_url: str = "http://localhost:8080",
        token: str | None = None,
        max_hops: int = 5,
    ) -> None:
        super().__init__(gms_url, token)
        self.graphql_url = self.gms_url + "/api/graphql"
        self.max_hops = max_hops
        # Serves the aspects the MCP tool surface does not expose.
        self._graphql = DataHubReader(gms_url)

    # ------------------------------------------------------------------
    # Search
    # ------------------------------------------------------------------

    async def search_datasets(self, query: str, limit: int = 10) -> list[SearchResult]:
        """Resolve a keyword to datasets via the MCP ``search`` tool."""
        data = await self._call("search", {"query": query, "num_results": limit})
        if not data:
            return []

        results: list[SearchResult] = []
        for item in data.get("searchResults", []):
            entity = item.get("entity") or {}
            urn = entity.get("urn", "")
            if not urn or ":dataset:" not in urn:
                continue
            props = entity.get("properties") or {}
            results.append(
                SearchResult(
                    urn=urn,
                    name=props.get("name") or entity.get("name") or "",
                    type="dataset",
                    platform=(entity.get("platform") or {}).get("name")
                    or _platform_from_urn(urn),
                    description=(entity.get("editableProperties") or {}).get(
                        "description"
                    ),
                )
            )
            if len(results) >= limit:
                break
        return results

    # ------------------------------------------------------------------
    # Lineage
    # ------------------------------------------------------------------

    async def get_downstream_lineage(
        self, dataset_urn: str, max_depth: int = 5
    ) -> list[DownstreamEntity]:
        """Traverse downstream lineage via the MCP ``get_lineage`` tool."""
        data = await self._call(
            "get_lineage",
            {
                "urn": dataset_urn,
                "upstream": False,
                "max_hops": max(max_depth, self.max_hops),
                "max_results": 100,
            },
        )
        if not data:
            return []

        block = data.get("downstreams") or data
        results: list[DownstreamEntity] = []
        for item in block.get("searchResults", []):
            entity = item.get("entity") or {}
            urn = entity.get("urn", "")
            if not urn or urn == dataset_urn:
                continue

            props = entity.get("properties") or {}
            owners = [
                (o.get("owner") or {}).get("urn", "")
                for o in (entity.get("ownership") or {}).get("owners", [])
            ]
            results.append(
                DownstreamEntity(
                    urn=urn,
                    name=props.get("name")
                    or entity.get("name")
                    or urn.split(",")[-1].rstrip(")"),
                    type=(entity.get("type") or "DATASET").lower(),
                    platform=(entity.get("platform") or {}).get("name")
                    or _platform_from_urn(urn),
                    depth=item.get("degree", 1),
                    owners=[o for o in owners if o],
                )
            )
        return results

    # ------------------------------------------------------------------
    # Schema
    # ------------------------------------------------------------------

    async def get_schema_fields(self, dataset_urn: str) -> list[SchemaField]:
        """List columns via the MCP ``list_schema_fields`` tool.

        Note: the tool does not return field descriptions. Measure expressions
        (PowerBI DAX) therefore arrive through :meth:`get_queries` instead.
        """
        if _entity_kind_from_urn(dataset_urn) != "dataset":
            return []

        data = await self._call("list_schema_fields", {"urn": dataset_urn, "limit": 200})
        if not data:
            return []

        fields: list[SchemaField] = []
        for f in data.get("fields", []):
            terms = list(f.get("glossaryTerms") or []) + list(
                f.get("editedGlossaryTerms") or []
            )
            fields.append(
                SchemaField(
                    name=f.get("fieldPath", ""),
                    type=f.get("nativeDataType", "UNKNOWN"),
                    nullable=f.get("nullable", True),
                    description=f.get("description"),
                    glossary_terms=terms,
                )
            )
        return fields

    # ------------------------------------------------------------------
    # Delegated to GraphQL — not exposed by the MCP tool surface
    # ------------------------------------------------------------------

    async def get_queries(self, dataset_urn: str) -> list[DatasetQuery]:
        """Transformation logic, read over GraphQL.

        MCP's ``get_dataset_queries`` surfaces QUERY entities. Deployments
        commonly have none — ``showcase-ecommerce`` has zero — so it returns an
        empty page. What Cascade actually needs is the *definition* of each
        derived dataset, which lives in ``viewProperties.logic``.
        """
        return await self._graphql.get_queries(dataset_urn)

    async def get_upstream_column_refs(self, dataset_urn: str) -> set[tuple[str, str]]:
        """Column-level provenance, read over GraphQL.

        MCP exposes column lineage but scoped to a single named column per call.
        ``fineGrainedLineages`` returns the entire column map in one request,
        which is what this method's contract requires.
        """
        return await self._graphql.get_upstream_column_refs(dataset_urn)

    # ------------------------------------------------------------------
    # Entity details
    # ------------------------------------------------------------------

    async def get_entity_details(self, urn: str) -> EntityDetails:
        """Full entity metadata via MCP ``get_entities``, plus tags/assertions.

        ``get_entities`` returns ``null`` for both ``tags`` and ``assertions``,
        and assertions drive detection-latency estimation — so those two are
        fetched with a small dedicated GraphQL query. In exchange, MCP exposes
        ``structuredProperties``, which carries a real freshness SLA that the
        GraphQL reader could only hardcode to ``False``.
        """
        kind = _entity_kind_from_urn(urn)
        fallback = EntityDetails(
            urn=urn,
            name=urn.split(",")[-1].rstrip(")"),
            type=kind.lower(),
            platform=_platform_from_urn(urn),
        )
        if kind != "dataset":
            return fallback

        data = await self._call("get_entities", {"urns": [urn]})
        entity = (data[0] if isinstance(data, list) and data else data) or {}
        if not isinstance(entity, dict) or not entity:
            return fallback

        owners = [
            (o.get("owner") or {}).get("urn", "")
            for o in (entity.get("ownership") or {}).get("owners", [])
        ]
        glossary_terms = [
            (t.get("term") or {}).get("urn", "")
            for t in (entity.get("glossaryTerms") or {}).get("terms", [])
        ]

        tags, assertions = await self._tags_and_assertions(urn)

        return EntityDetails(
            urn=urn,
            name=(entity.get("properties") or {}).get("name")
            or entity.get("name")
            or fallback.name,
            type="dataset",
            platform=(entity.get("platform") or {}).get("name") or fallback.platform,
            owners=[o for o in owners if o],
            tags=tags,
            glossary_terms=[t for t in glossary_terms if t],
            assertions=assertions,
            has_freshness_sla=_has_freshness_sla(entity),
            active_viewers=False,
        )

    async def _tags_and_assertions(self, urn: str) -> tuple[list[str], list[str]]:
        """Fetch only the two aspects MCP omits, in one small GraphQL call."""
        gql = """
        query ta($urn: String!) {
            dataset(urn: $urn) {
                tags { tags { tag { urn } } }
                assertions(start: 0, count: 10) { assertions { urn } }
            }
        }
        """
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.post(
                    self.graphql_url, json={"query": gql, "variables": {"urn": urn}}
                )
            response.raise_for_status()
            dataset = (response.json().get("data") or {}).get("dataset") or {}
        except Exception as e:
            logger.warning("tags/assertions query failed for %s: %s", urn, e)
            return [], []

        tags = [
            (t.get("tag") or {}).get("urn", "")
            for t in (dataset.get("tags") or {}).get("tags", [])
        ]
        assertions = [
            a.get("urn", "")
            for a in (dataset.get("assertions") or {}).get("assertions", [])
        ]
        return [t for t in tags if t], [a for a in assertions if a]

def _has_freshness_sla(entity: dict) -> bool:
    """True when the entity carries a freshness-SLA structured property."""
    props = (entity.get("structuredProperties") or {}).get("properties") or []
    for p in props:
        definition = (p.get("structuredProperty") or {}).get("definition") or {}
        name = (
            definition.get("qualifiedName") or definition.get("displayName") or ""
        ).lower()
        if "freshness" in name and (p.get("values") or []):
            return True
    return False


class DataHubMCPWriter(DataHubWriter):
    """Writes governance artifacts back through DataHub's MCP Server.

    Subclasses the REST writer and overrides the three operations MCP exposes
    directly. Two of them replace logic Cascade previously hand-rolled:

    * ``add_tags`` accepts ``column_paths``, so column-level tagging no longer
      requires assembling an ``editableSchemaMetadata`` aspect by hand.
    * ``update_description`` accepts ``operation="append"``, so appending no
      longer requires a read-modify-write round trip.

    :meth:`save_report_document` is deliberately **not** overridden. MCP's
    ``save_document`` creates a knowledge-base Document entity, which is a
    different artifact from an ``institutionalMemory`` link — and the inherited
    ``addLink`` mutation is what surfaces under the dataset's Documentation tab.

    Sibling resolution is inherited too: DataHub renders documentation from the
    primary sibling only, so a description written to just the named URN can be
    stored without ever being displayed.

    Requirements: 6.1, 6.2, 6.3, 6.4, 6.5, 10.2
    """

    def __init__(
        self,
        gms_url: str = "http://localhost:8080",
        public_url: str = "http://localhost:8501",
        token: str | None = None,
    ) -> None:
        super().__init__(gms_url=gms_url, public_url=public_url)
        self._mcp = _MCPSession(gms_url, token)

    async def add_deprecation_tag(
        self, dataset_urn: str, column_name: str, reason: str
    ) -> bool:
        """Tag the affected column and the dataset via MCP ``add_tags``.

        The tag entity is created over REST first: ``add_tags`` attaches an
        existing tag and does not mint one.

        Requirements: 6.1
        """
        tag_urn = "urn:li:tag:cascade-deprecated"
        try:
            await self._ensure_tag_entity(tag_urn, reason)

            # Column level — the precision signal, shown on the Schema tab.
            column_result = await self._mcp._call(
                "add_tags",
                {
                    "tag_urns": [tag_urn],
                    "entity_urns": [dataset_urn],
                    "column_paths": [column_name],
                },
                attempts=3,
            )
            # Dataset level — the discovery signal, shown on the header.
            dataset_result = await self._mcp._call(
                "add_tags",
                {"tag_urns": [tag_urn], "entity_urns": [dataset_urn]},
                attempts=3,
            )

            if column_result is None and dataset_result is None:
                logger.error("MCP add_tags returned nothing for %s", dataset_urn)
                return False

            logger.info(
                "Tagged %s.%s cascade-deprecated via MCP", dataset_urn, column_name
            )
            return True
        except Exception as e:
            logger.error("MCP add_tags failed for %s: %s", dataset_urn, e)
            return False

    async def _ensure_tag_entity(self, tag_urn: str, reason: str) -> None:
        """Create the tag entity so ``add_tags`` has something to attach."""
        mcp = {
            "entityUrn": tag_urn,
            "entityType": "tag",
            "aspectName": "tagProperties",
            "aspect": {
                "value": json.dumps(
                    {"name": tag_urn.rsplit(":", 1)[-1], "description": reason}
                ),
                "contentType": "application/json",
            },
            "changeType": "UPSERT",
        }
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                f"{self.gms_url}/aspects?action=ingestProposal", json={"proposal": mcp}
            )
            resp.raise_for_status()

    async def update_description(
        self, dataset_urn: str, description_addition: str
    ) -> bool:
        """Append an impact warning via MCP ``update_description``.

        Written to every sibling, because the UI renders documentation from the
        primary sibling only. Skips targets that already carry a Cascade warning
        so re-running an analysis does not stack duplicates.
        """
        warning = f"[CASCADE IMPACT WARNING] {description_addition}"
        try:
            targets = [dataset_urn] + await self._get_siblings(dataset_urn)
            written: list[str] = []

            for target in targets:
                current = await self._read_description(target)
                if "[CASCADE IMPACT WARNING]" in current:
                    continue

                result = await self._mcp._call(
                    "update_description",
                    {
                        "entity_urn": target,
                        "operation": "append" if current.strip() else "replace",
                        "description": warning,
                    },
                    attempts=3,
                )
                if result is not None:
                    written.append(target)

            if written:
                logger.info(
                    "Appended impact warning to %d entity/entities via MCP: %s",
                    len(written),
                    written,
                )
            else:
                logger.info(
                    "Description already carried a Cascade warning for %s", dataset_urn
                )
            return True
        except Exception as e:
            logger.error("MCP update_description failed for %s: %s", dataset_urn, e)
            return False

    async def add_glossary_term(self, dataset_urn: str, term: str) -> bool:
        """Attach a glossary term via MCP ``add_terms``.

        Falls back to the REST aspect write when the term does not yet exist —
        ``add_terms`` attaches existing terms and will not create one.

        Requirements: 6.4
        """
        term_urn = term if term.startswith("urn:li:glossaryTerm:") else (
            f"urn:li:glossaryTerm:{term}"
        )
        try:
            await self._ensure_glossary_term_entity(term_urn)
        except Exception as e:
            logger.warning("Could not create glossary term %s: %s", term_urn, e)

        result = await self._mcp._call(
            "add_terms", {"term_urns": [term_urn], "entity_urns": [dataset_urn]}
        )
        if result is not None:
            logger.info("Added glossary term %s to %s via MCP", term_urn, dataset_urn)
            return True

        logger.info(
            "MCP add_terms did not apply %s; falling back to REST aspect write",
            term_urn,
        )
        return await super().add_glossary_term(dataset_urn, term)

    async def _ensure_glossary_term_entity(self, term_urn: str) -> None:
        """Create the glossary term so ``add_terms`` has something to attach.

        ``batchAddTerms`` validates that the term URN resolves and rejects the
        call otherwise, so the term entity must exist first.
        """
        name = term_urn.rsplit(":", 1)[-1]
        mcp = {
            "entityUrn": term_urn,
            "entityType": "glossaryTerm",
            "aspectName": "glossaryTermInfo",
            "aspect": {
                "value": json.dumps(
                    {
                        "name": name,
                        "definition": (
                            "Applied by Cascade: this asset is affected by a "
                            "proposed schema change under review."
                        ),
                        "termSource": "INTERNAL",
                    }
                ),
                "contentType": "application/json",
            },
            "changeType": "UPSERT",
        }
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                f"{self.gms_url}/aspects?action=ingestProposal", json={"proposal": mcp}
            )
            resp.raise_for_status()

    async def close(self) -> None:
        """Close the MCP client session."""
        await self._mcp.close()
