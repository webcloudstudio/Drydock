"""Revision-pinned governing selection; no scheduling, model calls or mutable-source reads."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from drydock import target_git
from drydock.acceptance import ProgrammaticAcceptance
from drydock.errors import SpecificationError
from drydock.refit_records import READY_TO_BUILD, authored_sha256
from drydock.specification_lineage import Registry, criterion_digest, parse_criteria


@dataclass(frozen=True)
class GoverningCriterion:
    criterion_id: str
    revision_sha256: str
    blueprint_id: str
    specification_revision: int
    core_id: str
    local_id: str
    source_commit: str
    source_path: str


def revision_at(registry: Registry, blueprint_id: str, revision: int) -> dict[str, Any]:
    matches = [
        row for row in registry.revisions.get(blueprint_id, ()) if row["revision"] == revision
    ]
    if len(matches) != 1:
        raise SpecificationError(f"Expected one committed revision: {blueprint_id}@{revision}")
    return matches[0]


def lineage_closure(registry: Registry, versions: Mapping[str, int]) -> set[tuple[str, int]]:
    """Exact version pairs implied by recorded integration, retaining historical parents."""
    closure = set(versions.items())
    pending = list(closure)
    while pending:
        identity, revision = pending.pop()
        row = revision_at(registry, identity, revision)
        parents = set(row.get("integration_parents", {}).items())
        if row.get("pure_integration"):
            parents.add((identity, row["integration_base"]))
        for pair in parents - closure:
            closure.add(pair)
            pending.append(pair)
    return closure


def equivalent_versions(registry: Registry, applied: Mapping[str, int]) -> dict[str, int]:
    """Derived satisfaction only; never write a build's applied state during integration."""
    versions = dict(applied)
    changed = True
    while changed:
        changed = False
        closure = lineage_closure(registry, versions)
        for identity, history in registry.revisions.items():
            for row in history:
                if not row.get("pure_integration") or row["revision"] <= versions.get(identity, 0):
                    continue
                required = {
                    (identity, row["integration_base"]),
                    *row["integration_parents"].items(),
                }
                if required <= closure:
                    versions[identity] = row["revision"]
                    changed = True
    for identity, revision in lineage_closure(registry, versions):
        if revision_at(registry, identity, revision)["role"] == "ticket":
            versions.setdefault(identity, revision)
    return versions


def governing_versions(
    registry: Registry,
    *,
    applied: Mapping[str, int],
    selected: Mapping[str, int],
    require_ready: bool = True,
) -> dict[str, int]:
    """Retain applied work and adopt only explicitly selected revisions.

    A ticket needs its Core. Keep an already-pinned Core; adopt its current revision only for a
    build with no Core baseline. Future unselected tickets never enter this closure.
    """
    versions = dict(applied)
    for identity, revision in selected.items():
        row = revision_at(registry, identity, revision)
        if row["role"] == "ticket" and require_ready:
            readiness = registry.readiness.get(identity, {})
            if readiness.get("revision") != revision or readiness.get("state") != READY_TO_BUILD:
                raise SpecificationError(
                    f"Selected ticket is not READY_TO_BUILD: {identity}@{revision}"
                )
        versions[identity] = revision
    for identity, revision in tuple(versions.items()):
        row = revision_at(registry, identity, revision)
        core_id = row["core_id"]
        if core_id not in versions:
            core = registry.latest(core_id)
            if core is None or core["role"] != "core":
                raise SpecificationError(f"Missing owning Core: {identity} -> {core_id}")
            versions[core_id] = core["revision"]
    for identity, revision in lineage_closure(registry, versions):
        if revision_at(registry, identity, revision)["role"] == "ticket":
            versions.setdefault(identity, revision)
    return versions


def select_governing(
    registry: Registry,
    *,
    applied: Mapping[str, int],
    selected: Mapping[str, int],
    supersessions=(),
    retired=(),
) -> tuple[GoverningCriterion, ...]:
    """Select active Core, chosen ticket and previously applied criteria by persistent identity.

    Only published supersession in an adopted lineage excludes a retired identity.
    A malformed source never silently removes required checks from the governing set.
    """
    versions = governing_versions(registry, applied=applied, selected=selected)
    from drydock.refit_conflicts import retired_criteria

    excluded = set(retired) | retired_criteria(supersessions, versions)
    for identity, revision in versions.items():
        excluded.update(revision_at(registry, identity, revision).get("retired_criteria", ()))
    integrated_tickets = {}
    for identity, revision in versions.items():
        row = revision_at(registry, identity, revision)
        if row["role"] == "core":
            integrated_tickets.update(row.get("integration_parents", {}))
    criteria: dict[str, GoverningCriterion] = {}
    for identity, revision in sorted(versions.items()):
        row = revision_at(registry, identity, revision)
        if integrated_tickets.get(identity) == revision:
            continue
        if row.get("criteria_defect"):
            raise SpecificationError(
                f"Malformed acceptance in {identity}@{revision}: {row['criteria_defect']}"
            )
        for criterion in row["criteria"]:
            if criterion["criterion_id"] in excluded:
                continue
            item = GoverningCriterion(
                criterion_id=criterion["criterion_id"],
                revision_sha256=criterion["revision_sha256"],
                blueprint_id=identity,
                specification_revision=revision,
                core_id=row["core_id"],
                local_id=criterion["local_id"],
                source_commit=row["source_commit"],
                source_path=row["source_path"],
            )
            previous = criteria.get(item.criterion_id)
            if previous is not None and previous.revision_sha256 != item.revision_sha256:
                raise SpecificationError(f"Conflicting governing revisions: {item.criterion_id}")
            criteria.setdefault(item.criterion_id, item)
    return tuple(criteria.values())


def load_governing(
    target_dir: Path, registry: Registry, criteria: tuple[GoverningCriterion, ...]
) -> dict[str, ProgrammaticAcceptance]:
    """Read exact committed blobs, including historical paths removed from the working tree."""
    sources: dict[tuple[str, int], dict[str, ProgrammaticAcceptance]] = {}
    result: dict[str, ProgrammaticAcceptance] = {}
    for item in criteria:
        key = (item.blueprint_id, item.specification_revision)
        if key not in sources:
            row = revision_at(registry, *key)
            data = target_git.committed_bytes(target_dir, item.source_commit, item.source_path)
            text = data.decode("utf-8")
            if authored_sha256(data) != row["source_sha256"]:
                raise SpecificationError(
                    f"Committed specification digest mismatch: {item.source_path}"
                )
            source = item.source_path.removeprefix("blueprint/")
            sources[key] = {check.check_id: check for check in parse_criteria(text, source=source)}
        check = sources[key].get(item.local_id)
        if check is None or criterion_digest(check) != item.revision_sha256:
            raise SpecificationError(f"Committed criterion digest mismatch: {item.criterion_id}")
        result[item.criterion_id] = check
    return result
