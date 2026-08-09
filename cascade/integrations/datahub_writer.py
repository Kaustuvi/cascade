"""Writes governance artifacts back to DataHub using the REST API directly.

Uses DataHub's /aspects?action=ingestProposal endpoint to write metadata
without depending on SDK class compatibility.

Requirements: 6.1, 6.2, 6.3, 6.4, 6.5, 10.2
"""
from __future__ import annotations

import json
import logging
import time

import httpx

from cascade.models.schemas import FailureReport

logger = logging.getLogger(__name__)


class DataHubWriter:
    """Writes governance artifacts back to DataHub via REST API."""

    def __init__(
        self,
        gms_url: str = "http://localhost:8080",
        public_url: str = "http://localhost:8501",
    ):
        self.gms_url = gms_url.rstrip("/")
        self.public_url = public_url.rstrip("/")

    async def add_deprecation_tag(self, dataset_urn: str, column_name: str, reason: str) -> bool:
        """Add a deprecation tag to a specific column AND the dataset.

        Writes three MCPs:
        1. Create the tag entity if it doesn't exist.
        2. Apply the tag at dataset level (visible on the header / in search).
        3. Apply the tag at column level via editableSchemaMetadata (visible on
           the Schema tab next to the field name).

        Requirements: 6.1
        """
        try:
            tag_urn = "urn:li:tag:cascade-deprecated"
            url = f"{self.gms_url}/aspects?action=ingestProposal"

            # 1. Ensure the tag entity exists
            tag_mcp = {
                "entityUrn": tag_urn,
                "entityType": "tag",
                "aspectName": "tagProperties",
                "aspect": {
                    "value": json.dumps({
                        "name": "cascade-deprecated",
                        "description": reason,
                    }),
                    "contentType": "application/json",
                },
                "changeType": "UPSERT",
            }

            # 2. Dataset-level tag (discovery signal)
            dataset_tags_mcp = {
                "entityUrn": dataset_urn,
                "entityType": "dataset",
                "aspectName": "globalTags",
                "aspect": {
                    "value": json.dumps({
                        "tags": [{"tag": tag_urn}]
                    }),
                    "contentType": "application/json",
                },
                "changeType": "UPSERT",
            }

            # 3. Column-level tag via editableSchemaMetadata (precision signal)
            column_tag_mcp = {
                "entityUrn": dataset_urn,
                "entityType": "dataset",
                "aspectName": "editableSchemaMetadata",
                "aspect": {
                    "value": json.dumps({
                        "editableSchemaFieldInfo": [
                            {
                                "fieldPath": column_name,
                                "globalTags": {
                                    "tags": [{"tag": tag_urn}]
                                },
                            }
                        ]
                    }),
                    "contentType": "application/json",
                },
                "changeType": "UPSERT",
            }

            async with httpx.AsyncClient(timeout=30.0) as client:
                resp = await client.post(url, json={"proposal": tag_mcp})
                resp.raise_for_status()
                resp = await client.post(url, json={"proposal": dataset_tags_mcp})
                resp.raise_for_status()
                resp = await client.post(url, json={"proposal": column_tag_mcp})
                resp.raise_for_status()

            logger.info(f"Added deprecation tag to {dataset_urn}.{column_name}: {reason}")
            return True
        except Exception as e:
            logger.error(f"Failed to add deprecation tag to {dataset_urn}.{column_name}: {e}")
            return False

    async def update_description(self, dataset_urn: str, description_addition: str) -> bool:
        """Append an impact warning to the dataset's editable description.

        Uses the REST ingestProposal endpoint which reliably writes to the exact
        URN specified. Reads current description first to append rather than replace.
        """
        try:
            warning = f"[CASCADE IMPACT WARNING] {description_addition}"

            # DataHub treats e.g. a dbt model and its Snowflake table as siblings
            # of one logical dataset. The UI renders documentation from the
            # *primary* sibling only, so writing to just the requested URN can
            # store the description without ever displaying it. Write to all.
            targets = [dataset_urn] + await self._get_siblings(dataset_urn)

            url = f"{self.gms_url}/aspects?action=ingestProposal"
            written: list[str] = []

            for target in targets:
                # Read each target's OWN description — siblings hold different
                # text, so reusing one body would clobber the others.
                current_desc = await self._read_description(target)

                if "[CASCADE IMPACT WARNING]" in current_desc:
                    continue  # already warned; idempotent

                new_desc = (
                    f"{current_desc.rstrip()}\n\n{warning}"
                    if current_desc.strip()
                    else warning
                )

                mcp = {
                    "entityUrn": target,
                    "entityType": "dataset",
                    "aspectName": "editableDatasetProperties",
                    "aspect": {
                        "value": json.dumps({"description": new_desc}),
                        "contentType": "application/json",
                    },
                    "changeType": "UPSERT",
                }
                async with httpx.AsyncClient(timeout=30.0) as client:
                    resp = await client.post(url, json={"proposal": mcp})
                    resp.raise_for_status()
                written.append(target)

            if written:
                logger.info(f"Updated description on {len(written)} entity/entities: {written}")
            else:
                logger.info(f"Description already carried a Cascade warning for {dataset_urn}")
            return True
        except Exception as e:
            logger.error(f"Failed to update description for {dataset_urn}: {e}")
            return False

    async def _read_description(self, dataset_urn: str) -> str:
        """Return the current editable description for a dataset, or ''."""
        gql = "query($urn:String!){ dataset(urn:$urn){ editableProperties{ description } } }"
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(
                    self.gms_url + "/api/graphql",
                    json={"query": gql, "variables": {"urn": dataset_urn}},
                )
                if resp.status_code != 200:
                    return ""
                data = resp.json().get("data") or {}
                props = ((data.get("dataset") or {}).get("editableProperties")) or {}
                return props.get("description") or ""
        except Exception:
            return ""

    async def _get_siblings(self, dataset_urn: str) -> list[str]:
        """Return sibling URNs for a dataset, excluding the dataset itself.

        DataHub links logically-identical datasets across platforms (a dbt model
        and the warehouse table it materialises, for example) as siblings. Aspects
        written to one sibling are not necessarily surfaced on the others.
        """
        gql = """
        query siblings($urn: String!) {
            dataset(urn: $urn) {
                siblings { siblings { urn } }
            }
        }
        """
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(
                    self.gms_url + "/api/graphql",
                    json={"query": gql, "variables": {"urn": dataset_urn}},
                )
                if resp.status_code != 200:
                    return []
                data = resp.json().get("data") or {}
                sib = ((data.get("dataset") or {}).get("siblings")) or {}
                return [
                    s["urn"]
                    for s in (sib.get("siblings") or [])
                    if s.get("urn") and s["urn"] != dataset_urn
                ]
        except Exception as e:
            logger.warning(f"Could not resolve siblings for {dataset_urn}: {e}")
            return []

    async def save_report_document(self, dataset_urn: str, report: FailureReport) -> bool:
        """Attach the impact report link via DataHub's addLink GraphQL mutation.

        Uses the same mutation the DataHub UI uses when a user adds a link by
        hand, which appends to existing links instead of replacing them — a REST
        upsert of ``institutionalMemory`` would destroy the dataset's existing
        documentation links.

        Written to every sibling. The UI renders the Documentation tab from the
        *primary* sibling only, so a link attached solely to the named URN is
        stored correctly and still never displayed — the same trap that affects
        :meth:`update_description`.
        """
        report_url = f"{self.public_url}/report/{report.report_id}"
        label = (
            f"Cascade Impact Report ({report.summary.overall_risk.upper()}): "
            f"{report.summary.silent_corruption_count} silent, "
            f"{report.summary.assertion_failure_count} assertion, "
            f"{report.summary.safe_count} safe of "
            f"{report.total_consumers_analyzed} consumers"
        )

        try:
            targets = [dataset_urn] + await self._get_siblings(dataset_urn)
        except Exception as e:
            logger.warning(f"Could not resolve siblings for {dataset_urn}: {e}")
            targets = [dataset_urn]

        written: list[str] = []
        already: list[str] = []
        for target in targets:
            if await self._has_link(target, report_url):
                already.append(target)
                continue
            if await self._add_link(target, report_url, label):
                written.append(target)

        if written:
            logger.info(
                f"Attached report link {report.report_id} to "
                f"{len(written)} entity/entities: {written}"
            )
        elif already:
            # Re-running the same analysis is a no-op, not a failure.
            logger.info(
                f"Report link {report.report_id} already present on "
                f"{len(already)} entity/entities"
            )

        return bool(written or already)

    async def _add_link(self, target_urn: str, url: str, label: str) -> bool:
        """Run the addLink mutation for a single entity."""
        mutation = {
            "operationName": "addLink",
            "variables": {
                "input": {
                    "linkUrl": url,
                    "label": label,
                    "resourceUrn": target_urn,
                }
            },
            "query": "mutation addLink($input: AddLinkInput!) {\n  addLink(input: $input)\n}\n",
        }
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                resp = await client.post(self.gms_url + "/api/graphql", json=mutation)
                resp.raise_for_status()
                data = resp.json()
            if data.get("data", {}).get("addLink") is True:
                return True
            logger.warning(f"addLink returned unexpected response for {target_urn}: {data}")
            return False
        except Exception as e:
            logger.error(f"addLink failed for {target_urn}: {e}")
            return False

    async def _has_link(self, dataset_urn: str, url: str) -> bool:
        """True when *url* is already in the entity's institutional memory.

        Keeps re-running an analysis from stacking duplicate links for the same
        report.
        """
        gql = (
            "query($urn:String!){ dataset(urn:$urn){ "
            "institutionalMemory{ elements{ url } } } }"
        )
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(
                    self.gms_url + "/api/graphql",
                    json={"query": gql, "variables": {"urn": dataset_urn}},
                )
                if resp.status_code != 200:
                    return False
                data = resp.json().get("data") or {}
                block = ((data.get("dataset") or {}).get("institutionalMemory")) or {}
                return any(
                    e.get("url") == url for e in (block.get("elements") or [])
                )
        except Exception:
            return False

    async def add_glossary_term(self, dataset_urn: str, term: str) -> bool:
        """Append a glossary term to a dataset, preserving existing terms.

        The ``glossaryTerms`` aspect is written whole, so the existing terms must
        be read back and re-sent. Sending only the new term silently destroys
        whatever was already curated on the dataset.
        """
        try:
            term_urn = (
                term
                if term.startswith("urn:li:glossaryTerm:")
                else f"urn:li:glossaryTerm:{term}"
            )
            existing = await self._read_glossary_terms(dataset_urn)
            if term_urn in existing:
                logger.info(f"Glossary term '{term}' already on {dataset_urn}")
                return True

            terms = [{"urn": u} for u in existing] + [{"urn": term_urn}]
            mcp = {
                "entityUrn": dataset_urn,
                "entityType": "dataset",
                "aspectName": "glossaryTerms",
                "aspect": {
                    "value": json.dumps({
                        "terms": terms,
                        "auditStamp": {
                            "time": int(time.time() * 1000),
                            "actor": "urn:li:corpuser:cascade-agent",
                        },
                    }),
                    "contentType": "application/json",
                },
                "changeType": "UPSERT",
            }
            async with httpx.AsyncClient(timeout=30.0) as client:
                url = f"{self.gms_url}/aspects?action=ingestProposal"
                resp = await client.post(url, json={"proposal": mcp})
                resp.raise_for_status()
            logger.info(f"Added glossary term '{term}' to {dataset_urn}")
            return True
        except Exception as e:
            logger.error(f"Failed to add glossary term '{term}' to {dataset_urn}: {e}")
            return False

    async def _read_glossary_terms(self, dataset_urn: str) -> list[str]:
        """Return the glossary term URNs currently attached to a dataset."""
        gql = "query($urn:String!){ dataset(urn:$urn){ glossaryTerms{ terms{ term{ urn } } } } }"
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(
                    self.gms_url + "/api/graphql",
                    json={"query": gql, "variables": {"urn": dataset_urn}},
                )
                if resp.status_code != 200:
                    return []
                data = resp.json().get("data") or {}
                block = ((data.get("dataset") or {}).get("glossaryTerms")) or {}
                return [
                    t["term"]["urn"]
                    for t in (block.get("terms") or [])
                    if (t.get("term") or {}).get("urn")
                ]
        except Exception as e:
            logger.warning(f"Could not read glossary terms for {dataset_urn}: {e}")
            return []
