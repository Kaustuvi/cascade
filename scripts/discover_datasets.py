#!/usr/bin/env python3
"""Discover datasets in live DataHub with downstream lineage — helps pick good Cascade test queries."""
import json
import httpx

GRAPHQL = "http://localhost:8080/api/graphql"


def gql(query: str, variables: dict | None = None) -> dict:
    payload = {"query": query}
    if variables:
        payload["variables"] = variables
    r = httpx.post(GRAPHQL, json=payload, timeout=60.0)
    r.raise_for_status()
    data = r.json()
    if data.get("errors"):
        raise RuntimeError(data["errors"])
    return data.get("data", {})


SEARCH = """
query search($input: SearchInput!) {
  search(input: $input) {
    searchResults {
      entity {
        urn
        ... on Dataset {
          name
          platform { name }
        }
      }
    }
  }
}
"""

DETAIL = """
query detail($urn: String!) {
  dataset(urn: $urn) {
    urn
    name
    schemaMetadata { fields { fieldPath nativeDataType } }
    downstream: lineage(input: {direction: DOWNSTREAM, start: 0, count: 50}) {
      total
      relationships { entity { urn ... on Dataset { name platform { name } } ... on Dashboard { urn } } }
    }
  }
}
"""


def main():
    print("Searching datasets...")
    data = gql(SEARCH, {"input": {"type": "DATASET", "query": "*", "start": 0, "count": 50}})
    results = data["search"]["searchResults"]
    print(f"Found {len(results)} datasets\n")

    rows = []
    for r in results:
        urn = r["entity"]["urn"]
        try:
            d = gql(DETAIL, {"urn": urn})["dataset"]
        except Exception as e:
            continue
        if not d:
            continue
        total = (d.get("downstream") or {}).get("total", 0)
        fields = [f["fieldPath"] for f in ((d.get("schemaMetadata") or {}).get("fields") or [])]
        rows.append((total, d.get("name") or urn, urn, fields))

    rows.sort(reverse=True, key=lambda x: x[0])

    print("=" * 80)
    print(f"{'DOWNSTREAM':>10}  DATASET")
    print("=" * 80)
    for total, name, urn, fields in rows[:20]:
        print(f"{total:>10}  {name}")

    print("\n" + "=" * 80)
    print("TOP 5 DATASETS WITH COLUMNS (use these for Cascade tests)")
    print("=" * 80)
    for total, name, urn, fields in rows[:5]:
        print(f"\n{name}  ({total} downstream)")
        print(f"  URN: {urn}")
        print(f"  Columns: {', '.join(fields[:20]) if fields else '(none)'}")


if __name__ == "__main__":
    main()
