"""Read-only ownership routing from committed Cores and lower-bound impact evidence."""

from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import urlsplit

from drydock.errors import SpecificationError
from drydock.refit_records import authored_sha256
from drydock.specification_lineage import Registry
from drydock.target_git import committed_bytes


def committed_source(target, row):
    data = committed_bytes(target, row["source_commit"], row["source_path"])
    if authored_sha256(data) != row["source_sha256"]:
        raise SpecificationError(f"Committed specification digest mismatch: {row['source_path']}")
    return data.decode("utf-8")


def header_values(text, name):
    """Read the authored standard header table; interface names are comma separated."""
    header = text.split("\n## ", 1)[0]
    match = re.search(rf"^\|\s*{re.escape(name)}\s*\|\s*([^|]*)\|", header, re.M | re.I)
    return (
        tuple(value.strip().strip("`") for value in match[1].split(",") if value.strip())
        if match
        else ()
    )


def ownership_catalog(target):
    """Rebuild from authority, never trust a stale editable catalog.json."""
    registry = Registry.load(target)
    result = {}
    for identity, history in registry.revisions.items():
        row = history[-1]
        if row["role"] != "core":
            continue
        text = committed_source(target, row)
        from drydock.service_contracts import parse_service_contracts

        contracts = parse_service_contracts(text)
        result[identity] = {
            "path": registry.paths[identity],
            "revision": row["revision"],
            "provides": sorted(
                set(header_values(text, "Provides"))
                | (set(contracts.provides) if contracts else set())
            ),
            "consumes": list(header_values(text, "Consumes")),
            "routes": list(header_values(text, "Route")),
            "description": " ".join(header_values(text, "Description")),
        }
    return result


def _route_matches(query, declaration):
    declaration = declaration.strip()
    # A method is meaningful only when the request supplied it. Bare URLs select providers
    # by path; conflicting methods remain ambiguous until the caller supplies the method.
    method = re.match(r"^(GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)\s+(.+)$", declaration)
    if method:
        requested = re.match(r"^(GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)\s+(.+)$", query)
        if requested:
            if requested[1] != method[1]:
                return False
            query = requested[2]
        declaration = method[2]
    if "://" in query:
        query = urlsplit(query).path
    query = query.split("?", 1)[0]
    if declaration.startswith("/"):
        pattern = re.escape(declaration)
        pattern = re.sub(r"\\\{[^}]+\\\}", "[^/]+", pattern)
        return re.fullmatch(pattern, query) is not None
    return query.casefold() == declaration.casefold()


def route_request(target, query):
    """Return exact matches or conservative candidates; no writes, models or intake."""
    if not query.strip():
        raise SpecificationError("Routing query is empty")
    query = query.strip()
    catalog = ownership_catalog(target)
    if not catalog:
        raise SpecificationError(
            f"No committed Core ownership; run drydock refit {target.name} before routing"
        )
    candidates = {}
    for identity, row in catalog.items():
        evidence = []
        if query in {
            identity,
            row["path"],
            row["path"].removeprefix("blueprint/"),
            Path(row["path"]).stem,
        }:
            evidence.append("Core identity/path")
        if any(_route_matches(query, value) for value in [*row["provides"], *row["routes"]]):
            evidence.append("declared provider")
        if evidence:
            candidates[identity] = {
                "core_id": identity,
                **row,
                "confidence": "KNOWN",
                "evidence": evidence,
            }
    if not candidates:
        from drydock.refit_measurement import read_measurements

        registry = Registry.load(target)
        from drydock.refit_conflicts import published_supersessions
        from drydock.refit_governing import select_governing

        current = {identity: rows[-1]["revision"] for identity, rows in registry.revisions.items()}
        active = {
            (item.criterion_id, item.revision_sha256)
            for item in select_governing(
                registry,
                applied=current,
                selected={},
                supersessions=published_supersessions(target),
            )
        }
        for trace in read_measurements(target):
            identity = trace["core_id"]
            if (
                identity not in catalog
                or (trace["criterion_id"], trace["revision_sha256"]) not in active
            ):
                continue
            observed = any(
                query in {element["path"], element["path"] + ":" + element["symbol"]}
                for observation in trace["observations"]
                for element in observation["elements"]
            )
            if observed:
                candidates[identity] = {
                    "core_id": identity,
                    **catalog[identity],
                    "confidence": "POSSIBLE",
                    "impact_confidence": trace.get("confidence", "unknown"),
                    "evidence": ["measured lower-bound impact; ownership requires confirmation"],
                }
        for identity, row in catalog.items():
            tokens = set(re.findall(r"[a-z0-9_]+", query.casefold()))
            description = set(re.findall(r"[a-z0-9_]+", row["description"].casefold()))
            if tokens and tokens <= description:
                candidates.setdefault(
                    identity,
                    {
                        "core_id": identity,
                        **row,
                        "confidence": "HINT",
                        "evidence": ["description match; ownership requires confirmation"],
                    },
                )
    rows = sorted(candidates.values(), key=lambda row: row["path"])
    status = (
        "matched"
        if len(rows) == 1 and rows[0]["confidence"] == "KNOWN"
        else "ambiguous"
        if rows
        else "new_core"
    )
    return {
        "schema_version": 1,
        "status": status,
        "query": query,
        "candidates": rows,
        "next": "refit add with authored acceptance"
        if status == "matched"
        else "resolve owning Core before intake"
        if rows
        else f"drydock plan {target.name}: plan a new Core for this request",
        "coverage": "lower-bound; missing impact is not evidence of non-impact",
    }
