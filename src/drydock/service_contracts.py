"""Canonical explicitly represented service signatures and pinned consumption.

Only the `## Service Contracts` JSON block is interpreted. Unrepresented prose keeps the
existing conservative dependency behavior; it cannot establish interface equivalence.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

from drydock.errors import SpecificationError
from drydock.refit_governing import revision_at
from drydock.refit_routing import committed_source
from drydock.specification_lineage import Registry


@dataclass(frozen=True)
class ServiceContracts:
    provides: dict
    consumes: tuple


def parse_service_contracts(text):
    sections = re.findall(r"^## Service Contracts\s*\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    if not sections:
        return None
    if len(sections) != 1:
        raise SpecificationError("Duplicate Service Contracts section")
    match = re.fullmatch(r"\s*```json\s*\n(.*?)\n```\s*", sections[0], re.S)
    if match is None:
        raise SpecificationError("Service Contracts requires one fenced JSON object")

    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise SpecificationError(f"Duplicate service contract key: {key}")
            result[key] = value
        return result

    try:
        value = json.loads(match[1], object_pairs_hook=unique)
    except ValueError as exc:
        raise SpecificationError(f"Invalid Service Contracts JSON: {exc}") from exc
    if (
        not isinstance(value, dict)
        or set(value) != {"schema_version", "provides", "consumes"}
        or type(value["schema_version"]) is not int
        or value["schema_version"] != 1
    ):
        raise SpecificationError("Unsupported Service Contracts schema")
    provides, consumes = value["provides"], value["consumes"]
    if not isinstance(provides, dict) or not isinstance(consumes, list):
        raise SpecificationError("Invalid service provides/consumes")
    for name, signature in provides.items():
        if (
            not name.strip()
            or not isinstance(signature, dict)
            or set(signature) != {"input", "output"}
        ):
            raise SpecificationError(f"Invalid caller-facing signature: {name}")
        for fields in signature.values():
            if not isinstance(fields, dict) or any(
                not key.strip() or not isinstance(kind, str) or not kind.strip()
                for key, kind in fields.items()
            ):
                raise SpecificationError(
                    f"Service input/output requires field-to-type mappings: {name}"
                )
    seen = set()
    for item in consumes:
        if (
            not isinstance(item, dict)
            or set(item) != {"provider", "revision", "interface"}
            or not isinstance(item["provider"], str)
            or not item["provider"]
            or type(item["revision"]) is not int
            or item["revision"] < 1
            or not isinstance(item["interface"], str)
            or not item["interface"].strip()
        ):
            raise SpecificationError(
                "Service consumer requires provider Core ID, revision and interface"
            )
        pair = (item["provider"], item["interface"])
        if pair in seen:
            raise SpecificationError("Duplicate consumed service interface")
        seen.add(pair)
    return ServiceContracts(provides, tuple(consumes))


def changed_service_contracts(before, after):
    """Field ordering is irrelevant; input/output field names and caller types are material."""
    return {name for name in before.keys() | after.keys() if before.get(name) != after.get(name)}


def service_reset_ids(plan, blueprint_dir, rel_path):
    """Return owner plus affected consumer closure, or None for an unrepresented provider.

    Pins are committed consumer declarations, compared to exact immutable provider revisions.
    No source, dependency, passing state or consumed pin is rewritten here.
    """
    from drydock.build_plan import cascade_reset_from_ids

    target = blueprint_dir.parent
    registry = Registry.load(target)
    provider_id = registry.id_at_path("blueprint/" + rel_path)
    if provider_id is None:
        return None
    provider = registry.latest(provider_id)
    current = parse_service_contracts(committed_source(target, provider))
    # Removing the whole representation is a public change, not an opt-out from propagation.
    prior = (
        registry.revisions[provider_id][-2] if len(registry.revisions[provider_id]) > 1 else None
    )
    if current is None and (
        prior is None or parse_service_contracts(committed_source(target, prior)) is None
    ):
        return None
    affected = set()
    for identity, history in registry.revisions.items():
        row = history[-1]
        if row["role"] != "core" or identity == provider_id:
            continue
        contract = parse_service_contracts(committed_source(target, row))
        if contract is None:
            # Unknown signatures remain conservative for actual declared consumers/dependencies.
            continue
        for use in contract.consumes:
            pinned = revision_at(registry, use["provider"], use["revision"])
            if pinned["role"] != "core":
                raise SpecificationError("Consumed provider is not a Core")
            old = parse_service_contracts(committed_source(target, pinned))
            if old is None or use["interface"] not in old.provides:
                raise SpecificationError("Consumed interface missing from pinned provider revision")
            if use["provider"] == provider_id and (
                current is None
                or use["interface"] in changed_service_contracts(old.provides, current.provides)
            ):
                affected.add(registry.paths[identity].removeprefix("blueprint/"))
    # Keep opaque dependency edges conservative; represented consumers authorize narrowing only
    # their own explicit edge to this provider. Unrelated work never becomes a seed.
    from drydock.refit_routing import header_values

    owner_ids = {
        block.block_id for block in plan.blocks if rel_path in block.fields.get("implements", ())
    }
    for block in plan.blocks:
        if block.block_id in owner_ids:
            continue
        names = block.fields.get("implements", ())
        represented = False
        for name in names:
            identity = registry.id_at_path("blueprint/" + name)
            row = registry.latest(identity) if identity else None
            contract = parse_service_contracts(committed_source(target, row)) if row else None
            if contract and any(use["provider"] == provider_id for use in contract.consumes):
                represented = True
        if represented:
            continue
        refs = set(block.fields.get("context", ()))
        if (
            refs & {rel_path, rel_path.replace(".md", "_compact.md")}
            or set(block.depends) & owner_ids
        ):
            affected.update(names)
        for name in names:
            identity = registry.id_at_path("blueprint/" + name)
            if identity:
                text = committed_source(target, registry.latest(identity))
                if set(header_values(text, "Consumes")) & set(
                    header_values(committed_source(target, provider), "Provides")
                ):
                    affected.add(name)
    seeds = {
        block.block_id
        for block in plan.blocks
        if set(block.fields.get("implements", ())) & affected
    }
    closure = set(cascade_reset_from_ids(plan, seeds))
    # Rebuilding an implementation owner must not itself seed every caller.
    closure.update(owner_ids)
    pending = set(owner_ids)
    while pending:
        children = {block.block_id for block in plan.blocks if block.parent in pending} - closure
        closure.update(children)
        pending = children
    closure.update(
        block.parent for block in plan.blocks if block.block_id in closure and block.parent
    )
    return tuple(block.block_id for block in plan.blocks if block.block_id in closure)


def consumption_snapshot(target, registry, identity, versions):
    """Exact signatures used by a successfully executed consumer, not a global latest flag."""
    consumer = revision_at(registry, identity, versions[identity])
    contract = parse_service_contracts(committed_source(target, consumer))
    result = []
    for use in contract.consumes if contract else ():
        pinned = revision_at(registry, use["provider"], use["revision"])
        original = parse_service_contracts(committed_source(target, pinned))
        if (
            pinned["role"] != "core"
            or original is None
            or use["interface"] not in original.provides
        ):
            raise SpecificationError("Consumed interface missing from pinned Core revision")
        if use["provider"] not in versions:
            raise SpecificationError(
                "Consumed service provider has no applied/selected revision; preserve its execution prerequisite"
            )
        revision = versions[use["provider"]]
        provider = revision_at(registry, use["provider"], revision)
        actual = parse_service_contracts(committed_source(target, provider))
        result.append({
            **use,
            "revision": revision,
            "signature": actual.provides.get(use["interface"]) if actual else None,
        })
    # DATABASE retains its existing operation schema and caller-facing fingerprint owner.
    from drydock.database_contract import (
        database_operation_fingerprints,
        parse_database_interface,
        parse_database_operation_fingerprints,
    )

    database_id = registry.id_at_path("blueprint/DATABASE.md")
    # With no declared repository nothing is consumable, so a prose-only section pins nothing;
    # a malformed bullet still fails, and planning and speckit keep the strict authoring form.
    uses = parse_database_interface(
        committed_source(target, consumer), require_entry=database_id is not None
    )
    if uses:
        if database_id is None or database_id not in versions:
            raise SpecificationError("Consumed DATABASE has no applied/selected revision")
        database = revision_at(registry, database_id, versions[database_id])
        fingerprints = parse_database_operation_fingerprints(
            database_operation_fingerprints(committed_source(target, database))
        )
        for use in uses:
            if use.identifier not in fingerprints:
                raise SpecificationError(
                    f"Consumed database operation is unavailable: {use.identifier}"
                )
            result.append({
                "provider": database_id,
                "revision": versions[database_id],
                "interface": use.identifier,
                "signature": {"database_operation": fingerprints[use.identifier]},
            })
    return result


def consumer_owed(target, registry, identity, versions, snapshots):
    if identity not in versions or registry.latest(identity)["role"] != "core":
        return False  # The existing revision selector already owes the entire new consumer.
    prior = snapshots.get(identity)
    if prior is None:
        row = revision_at(registry, identity, versions[identity])
        contract = parse_service_contracts(committed_source(target, row))
        declared = dict(versions)
        for use in contract.consumes if contract else ():
            declared[use["provider"]] = use["revision"]
        prior = consumption_snapshot(target, registry, identity, declared)
    for use in prior:
        if isinstance(use["signature"], dict) and "database_operation" in use["signature"]:
            from drydock.database_contract import (
                changed_operation_contracts,
                parse_database_contract,
            )

            text = committed_source(target, registry.latest(use["provider"]))
            changed = changed_operation_contracts(
                {use["interface"]: use["signature"]["database_operation"]}, text
            )
            pattern = parse_database_contract(text).by_id().get(use["interface"])
            if use["interface"] in changed and (
                pattern is None or pattern.compatibility == "rebuild"
            ):
                return True
            continue
        current = parse_service_contracts(
            committed_source(target, registry.latest(use["provider"]))
        )
        signature = current.provides.get(use["interface"]) if current else None
        if signature != use["signature"]:
            return True
    return False
