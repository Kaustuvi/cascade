"""Drop-in replacement for DataHubReader using pre-recorded fixture files.

When CASCADE_DEMO_MODE=true, this replaces the live DataHub reader.
All data is served from cascade/fixtures/{category}/{normalized_key}.json.

Requirements: 12.1
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from cascade.models.schemas import (
    DatasetQuery,
    DownstreamEntity,
    EntityDetails,
    SchemaField,
    SearchResult,
)


class FixtureNotFoundError(Exception):
    """Raised when a required fixture file is missing."""

    pass


class FixtureLoader:
    """Drop-in DataHubReader replacement that serves pre-recorded JSON fixtures.

    Implements the same async interface as DataHubReader so it can be used
    as a transparent substitute when CASCADE_DEMO_MODE is enabled.

    Fixture files are resolved from:
        cascade/fixtures/{category}/{normalized_key}.json

    Requirements: 12.1
    """

    FIXTURE_DIR = Path(__file__).parent.parent / "fixtures"

    # ------------------------------------------------------------------
    # Lineage
    # ------------------------------------------------------------------

    async def get_downstream_lineage(
        self,
        dataset_urn: str,
        max_depth: int = 5,
    ) -> list[DownstreamEntity]:
        """Load downstream lineage from fixture data.

        Args:
            dataset_urn: DataHub URN of the source dataset.
            max_depth:   Ignored for fixtures (all fixture data is returned).

        Returns:
            List of DownstreamEntity objects parsed from the fixture file.
        """
        data = self._load("lineage", dataset_urn)
        return [DownstreamEntity(**e) for e in data]

    # ------------------------------------------------------------------
    # Schema fields
    # ------------------------------------------------------------------

    async def get_schema_fields(self, dataset_urn: str) -> list[SchemaField]:
        """Load schema fields from fixture data.

        Args:
            dataset_urn: DataHub URN of the target dataset.

        Returns:
            List of SchemaField objects parsed from the fixture file.
        """
        data = self._load("schema_fields", dataset_urn)
        return [SchemaField(**f) for f in data]

    # ------------------------------------------------------------------
    # Queries
    # ------------------------------------------------------------------

    async def get_queries(self, dataset_urn: str) -> list[DatasetQuery]:
        """Load dataset queries from fixture data.

        Args:
            dataset_urn: DataHub URN of the target dataset.

        Returns:
            List of DatasetQuery objects parsed from the fixture file.
        """
        data = self._load("queries", dataset_urn)
        return [DatasetQuery(**q) for q in data]

    # ------------------------------------------------------------------
    # Column-level lineage
    # ------------------------------------------------------------------

    async def get_upstream_column_refs(self, dataset_urn: str) -> set[tuple[str, str]]:
        """Return an empty set — column-level lineage is not used in demo mode.

        In live mode this is :class:`DataHubReader`'s fallback for consumers that
        publish no SQL. Fixtures always carry query text, so the fallback never
        fires. Required for interface parity: without it, demo mode would raise
        ``AttributeError`` at every call site.
        """
        return set()

    # ------------------------------------------------------------------
    # Entity details
    # ------------------------------------------------------------------

    async def get_entity_details(self, urn: str) -> EntityDetails:
        """Load entity details from fixture data.

        Args:
            urn: DataHub URN of the target entity.

        Returns:
            EntityDetails object parsed from the fixture file.
        """
        data = self._load("entity_details", urn)
        return EntityDetails(**data)

    # ------------------------------------------------------------------
    # Search
    # ------------------------------------------------------------------

    async def search_datasets(
        self,
        query: str,
        limit: int = 10,
    ) -> list[SearchResult]:
        """Load search results from fixture data.

        Args:
            query: Search query string (used as fixture key).
            limit: Maximum number of results to return.

        Returns:
            List of SearchResult objects, truncated to *limit*.
        """
        data = self._load("search", query)
        return [SearchResult(**r) for r in data[:limit]]

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _load(self, category: str, key: str) -> Any:
        """Load fixture JSON file. Key is normalized for filename safety.

        Args:
            category: Subdirectory under FIXTURE_DIR (e.g. "lineage").
            key: Raw URN or query string to normalize into a filename.

        Returns:
            Parsed JSON content (list or dict).

        Raises:
            FixtureNotFoundError: When the resolved fixture file does not exist.
        """
        normalized = self._normalize_key(key)
        path = self.FIXTURE_DIR / category / f"{normalized}.json"
        if not path.exists():
            category_dir = self.FIXTURE_DIR / category
            available = (
                [f.name for f in category_dir.iterdir()]
                if category_dir.exists()
                else "(directory missing)"
            )
            raise FixtureNotFoundError(
                f"Fixture not found: {path}\n"
                f"Category: {category}, Key: {key} (normalized: {normalized})\n"
                f"Available fixtures in {category_dir}: {available}"
            )
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)

    @staticmethod
    def _normalize_key(key: str) -> str:
        """Normalize URN/key to a safe filename.

        Strips common DataHub URN prefixes and replaces unsafe characters
        with underscores. Result is lowercased with collapsed underscores.

        Args:
            key: Raw URN or search query string.

        Returns:
            Filesystem-safe, lowercased string suitable for use as a filename stem.
        """
        # Remove common URN prefixes
        key = key.replace("urn:li:dataset:(", "").rstrip(")")
        key = key.replace("urn:li:dataPlatform:", "")
        # Replace separators with underscores
        for ch in ":/(),. ":
            key = key.replace(ch, "_")
        # Collapse multiple underscores and strip leading/trailing
        key = re.sub(r"_+", "_", key).strip("_")
        return key.lower()

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    async def close(self) -> None:
        """No-op close for interface compatibility with DataHubReader."""
        pass

    async def __aenter__(self) -> "FixtureLoader":
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.close()
