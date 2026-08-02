"""DataHub GraphQL client for read operations.

Uses DataHub's GraphQL API at {gms_url}/api/graphql for all read operations.
This is the standard DataHub API — always available when GMS is running.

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

import logging

logger = logging.getLogger(__name__)


def _platform_from_urn(urn: str) -> str:
    """Best-effort platform name extracted from an entity URN.

    Handles both ``urn:li:dataPlatform:<p>`` embedded keys and the bare
    platform token used by dashboard/chart URNs, e.g. ``urn:li:dashboard:(looker,…)``.
    """
    if not urn:
        return "unknown"
    marker = "urn:li:dataPlatform:"
    if marker in urn:
        return urn.split(marker, 1)[1].split(",", 1)[0].rstrip(")")
    if "(" in urn:
        return urn.split("(", 1)[1].split(",", 1)[0].rstrip(")")
    return "unknown"


def _entity_kind_from_urn(urn: str) -> str:
    """Return the DataHub entity kind embedded in a URN (dataset, dashboard, chart, dataJob…)."""
    parts = urn.split(":")
    return parts[2] if len(parts) > 2 else "dataset"


class DataHubReader:
    """Client for DataHub's GraphQL API (read-only operations).

    Args:
        gms_url: Base URL of the DataHub GMS endpoint (default: http://localhost:8080).
    """

    def __init__(self, gms_url: str = "http://localhost:8080") -> None:
        self.graphql_url = gms_url.rstrip("/") + "/api/graphql"

    async def _graphql(self, query: str, variables: dict | None = None) -> dict:
        """Execute a GraphQL query against DataHub."""
        payload = {"query": query}
        if variables:
            payload["variables"] = variables
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(self.graphql_url, json=payload)
        response.raise_for_status()
        data = response.json()
        if "errors" in data and data["errors"]:
            raise RuntimeError(f"DataHub GraphQL error: {data['errors']}")
        return data.get("data", {})

    async def search_datasets(self, query: str, limit: int = 10) -> list[SearchResult]:
        """Search for datasets by keyword."""
        gql = """
        query search($input: SearchInput!) {
            search(input: $input) {
                searchResults {
                    entity {
                        urn
                        type
                        ... on Dataset {
                            name
                            platform { name }
                            editableProperties { description }
                        }
                    }
                }
            }
        }
        """
        variables = {
            "input": {
                "type": "DATASET",
                "query": query,
                "start": 0,
                "count": limit,
            }
        }
        try:
            data = await self._graphql(gql, variables)
        except Exception as e:
            logger.warning(f"Dataset search failed for query '{query}': {e}")
            return []

        results = []
        for item in (data.get("search", {}).get("searchResults", [])):
            entity = item.get("entity", {})
            results.append(SearchResult(
                urn=entity.get("urn", ""),
                name=entity.get("name", ""),
                type="dataset",
                platform=entity.get("platform", {}).get("name", "unknown"),
                description=(entity.get("editableProperties") or {}).get("description"),
            ))
        return results

    async def get_downstream_lineage(self, dataset_urn: str, max_depth: int = 5) -> list[DownstreamEntity]:
        """Get all downstream entities using DataHub's lineage API.

        First tries a single searchAcrossLineage call (fast). If that returns
        empty, falls back to the dataset.lineage field which uses a different
        resolver and is more reliable on some DataHub versions.
        """
        # Primary: searchAcrossLineage (one call, returns degree)
        gql = """
        query lineage($input: SearchAcrossLineageInput!) {
            searchAcrossLineage(input: $input) {
                searchResults {
                    entity {
                        urn
                        type
                        ... on Dataset {
                            name
                            platform { name }
                            ownership { owners { owner { ... on CorpUser { urn } } } }
                        }
                        ... on Dashboard {
                            info: properties { name }
                        }
                        ... on DataJob {
                            dataJobInfo: properties { name }
                        }
                    }
                    degree
                }
            }
        }
        """
        variables = {
            "input": {
                "urn": dataset_urn,
                "direction": "DOWNSTREAM",
                "start": 0,
                "count": 100,
            }
        }
        try:
            data = await self._graphql(gql, variables)
            items = data.get("searchAcrossLineage", {}).get("searchResults", [])
        except Exception as e:
            logger.warning(f"searchAcrossLineage failed for {dataset_urn}: {e}")
            items = []

        # If searchAcrossLineage returned nothing, try the dataset.lineage field
        if not items:
            items = await self._fallback_lineage(dataset_urn)

        result: list[DownstreamEntity] = []
        for item in items:
            entity = item.get("entity", {})
            entity_urn = entity.get("urn", "")
            if not entity_urn or entity_urn == dataset_urn:
                continue

            degree = item.get("degree", 1)
            entity_type = entity.get("type", "DATASET").lower()
            name = entity.get("name") or (entity.get("info") or {}).get("name") or (entity.get("dataJobInfo") or {}).get("name") or entity_urn.split(",")[-1].rstrip(")")
            platform = (entity.get("platform") or {}).get("name") or _platform_from_urn(entity_urn)
            owners = []
            if entity.get("ownership"):
                owners = [o.get("owner", {}).get("urn", "") for o in entity["ownership"].get("owners", [])]

            result.append(DownstreamEntity(
                urn=entity_urn,
                name=name,
                type=entity_type,
                platform=platform,
                depth=degree,
                owners=owners,
            ))
        return result

    async def _fallback_lineage(self, dataset_urn: str) -> list[dict]:
        """Fallback: use dataset.lineage field which uses a different resolver."""
        gql = """
        query fallback($urn: String!) {
            dataset(urn: $urn) {
                lineage(input: {direction: DOWNSTREAM, start: 0, count: 100}) {
                    relationships {
                        entity {
                            urn
                            type
                            ... on Dataset {
                                name
                                platform { name }
                                ownership { owners { owner { ... on CorpUser { urn } } } }
                            }
                        }
                        degree
                    }
                }
            }
        }
        """
        try:
            data = await self._graphql(gql, {"urn": dataset_urn})
            rels = (data.get("dataset") or {}).get("lineage", {}).get("relationships", [])
            # Reshape to match searchAcrossLineage format
            return [{"entity": r.get("entity", {}), "degree": r.get("degree", 1)} for r in rels]
        except Exception as e:
            logger.warning(f"Fallback lineage also failed for {dataset_urn}: {e}")
            return []

    async def get_schema_fields(self, dataset_urn: str) -> list[SchemaField]:
        """Get all fields for a dataset.

        Non-dataset entities (dashboards, charts, data jobs) have no schema
        aspect, so we skip the network call entirely.
        """
        if _entity_kind_from_urn(dataset_urn) != "dataset":
            return []

        gql = """
        query schema($urn: String!) {
            dataset(urn: $urn) {
                schemaMetadata {
                    fields {
                        fieldPath
                        nativeDataType
                        nullable
                        description
                        glossaryTerms { terms { term { urn } } }
                    }
                }
            }
        }
        """
        variables = {"urn": dataset_urn}
        try:
            data = await self._graphql(gql, variables)
        except Exception as e:
            logger.warning(f"Schema fields query failed for {dataset_urn}: {e}")
            return []

        fields_data = ((data.get("dataset") or {}).get("schemaMetadata") or {}).get("fields") or []
        return [
            SchemaField(
                name=f.get("fieldPath", ""),
                type=f.get("nativeDataType", "UNKNOWN"),
                nullable=f.get("nullable", True),
                description=f.get("description"),
                glossary_terms=[t["term"]["urn"] for t in ((f.get("glossaryTerms") or {}).get("terms") or [])],
            )
            for f in fields_data
        ]

    async def get_upstream_column_refs(self, dataset_urn: str) -> set[tuple[str, str]]:
        """Return ``{(upstream_dataset_urn, upstream_column)}`` from column-level lineage.

        This is authoritative provenance: DataHub is telling us which upstream
        column each of this dataset's columns derives from. It survives renames,
        which name-matching cannot.
        """
        if _entity_kind_from_urn(dataset_urn) != "dataset":
            return set()

        gql = """
        query fgl($urn: String!) {
            dataset(urn: $urn) {
                fineGrainedLineages {
                    upstreams { urn path }
                    downstreams { urn path }
                }
            }
        }
        """
        try:
            data = await self._graphql(gql, {"urn": dataset_urn})
        except Exception as e:
            logger.warning(f"Column lineage query failed for {dataset_urn}: {e}")
            return set()

        entries = ((data.get("dataset") or {}).get("fineGrainedLineages")) or []
        refs: set[tuple[str, str]] = set()
        for entry in entries:
            for up in (entry.get("upstreams") or []):
                urn = up.get("urn")
                path = up.get("path")
                if urn and path:
                    refs.add((urn, path.split(".")[-1].lower()))
        return refs

    async def get_queries(self, dataset_urn: str) -> list[DatasetQuery]:
        """Return the transformation logic associated with a dataset.

        DataHub deployments rarely carry executed-query logs, but they do carry
        the *definition* of derived datasets. Two sources are used:

        - ``viewProperties.logic`` — the SQL / LookML / M-query that defines a
          view, dbt model, or custom-SQL datasource.
        - Measure expressions — PowerBI and similar platforms store DAX in the
          schema field description with ``nativeDataType == "measure"``.

        This is what lets the analyzer tell an aggregation apart from a plain
        projection. Query text is a means to that end, not the goal.
        """
        if _entity_kind_from_urn(dataset_urn) != "dataset":
            return []

        gql = """
        query logic($urn: String!) {
            dataset(urn: $urn) {
                viewProperties { logic language }
                schemaMetadata {
                    fields { fieldPath nativeDataType description }
                }
            }
        }
        """
        try:
            data = await self._graphql(gql, {"urn": dataset_urn})
        except Exception as e:
            logger.warning(f"Transformation logic query failed for {dataset_urn}: {e}")
            return []

        dataset = data.get("dataset") or {}
        results: list[DatasetQuery] = []

        view = dataset.get("viewProperties") or {}
        logic = (view.get("logic") or "").strip()
        if logic:
            results.append(
                DatasetQuery(
                    query_text=logic,
                    query_type=(view.get("language") or "sql").lower(),
                    last_run=None,
                )
            )

        # Measure expressions (DAX etc.) carried in field descriptions.
        fields = ((dataset.get("schemaMetadata") or {}).get("fields")) or []
        for f in fields:
            native = (f.get("nativeDataType") or "").lower()
            expr = (f.get("description") or "").strip()
            if native == "measure" and expr:
                results.append(
                    DatasetQuery(
                        query_text=expr,
                        query_type="measure",
                        last_run=None,
                    )
                )

        return results

    async def get_entity_details(self, urn: str) -> EntityDetails:
        """Get full entity metadata.

        Only datasets expose the rich aspects we need. For dashboards, charts and
        data jobs we synthesise a minimal record from the URN — querying them as
        datasets fails on this schema.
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

        gql = """
        query entity($urn: String!) {
            dataset(urn: $urn) {
                urn
                name
                type
                platform { name }
                ownership { owners { owner { ... on CorpUser { urn } } } }
                tags { tags { tag { urn } } }
                glossaryTerms { terms { term { urn } } }
                assertions(start: 0, count: 10) { assertions { urn } }
                status { removed }
            }
        }
        """
        try:
            data = await self._graphql(gql, {"urn": urn})
        except Exception as e:
            logger.warning(f"Entity details query failed for {urn}: {e}")
            return fallback

        dataset = data.get("dataset") or {}
        if not dataset:
            return fallback

        owners = [o.get("owner", {}).get("urn", "") for o in (dataset.get("ownership") or {}).get("owners", [])]
        tags = [t.get("tag", {}).get("urn", "") for t in (dataset.get("tags") or {}).get("tags", [])]
        glossary_terms = [t.get("term", {}).get("urn", "") for t in (dataset.get("glossaryTerms") or {}).get("terms", [])]
        assertions = [a.get("urn", "") for a in (dataset.get("assertions") or {}).get("assertions", [])]

        return EntityDetails(
            urn=urn,
            name=dataset.get("name") or fallback.name,
            type=(dataset.get("type") or "dataset").lower(),
            platform=(dataset.get("platform") or {}).get("name") or fallback.platform,
            owners=owners,
            tags=tags,
            glossary_terms=glossary_terms,
            assertions=assertions,
            has_freshness_sla=False,  # Would need separate SLA query
            active_viewers=False,  # Would need usage stats
        )

    async def close(self):
        """No-op: clients are created per-request inside _graphql."""
        pass
