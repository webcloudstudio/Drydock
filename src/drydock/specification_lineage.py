"""Specification Lineage: persistent identity, immutable revisions and the derived catalog.

A Core is an authored Blueprint a Manifest story implements or a ticket amends. Identity lives in
managed front matter and survives renames. Content is compared without machine-owned metadata, so
stamping or relocating a file never creates a revision. ``sync_registry`` is the single reconciler
behind bootstrap, direct edits and raw ticket capture.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from drydock.acceptance import ProgrammaticAcceptance, parse_programmatic_acceptance_text
from drydock.errors import SpecificationError
from drydock.manifest import DrydockManifest
from drydock.normalized_ticket import parse_normalized_ticket
from drydock.refit_records import (
    BLUEPRINT_ID_FIELD,
    CATALOG_FILE,
    CORE_ID_FIELD,
    OPERATIONS_DIR,
    PROPOSED,
    READY_TO_BUILD,
    REQUEST_ID_FIELD,
    REQUESTS_FILE,
    SCHEMA_VERSION,
    SPECIFICATIONS_FILE,
    authored_bytes,
    authored_sha256,
    read_managed,
    read_records,
    refit_dir,
    sha256_bytes,
    stamp_identity,
    write_json_atomic,
)
from drydock.refit_transaction import (
    Operation,
    RefitEnv,
    execute,
    planned_write,
)

ROLE_CORE = "core"
ROLE_TICKET = "ticket"
#: Tickets derived from a Core's own edit history. They carry context, not additional work, so
#: they neither await readiness nor block a later direct edit of that Core.
DERIVED_SOURCE_KINDS = frozenset({"blueprint-diff", "blueprint-comment"})
_CRITERION_NAMESPACE = uuid5(NAMESPACE_URL, "drydock:criterion")


def criterion_id(originating_blueprint_id: str, local_id: str) -> str:
    """Stable criterion identity, scoped so identical labels in different tickets stay distinct."""
    return str(uuid5(_CRITERION_NAMESPACE, f"{originating_blueprint_id}\0{local_id}"))


def criterion_digest(check: ProgrammaticAcceptance) -> str:
    """Digest of Intent, proof and execution prerequisites: what a verification verified."""
    material = {
        "intent": list(check.intent_lines) or [check.intent],
        "code": check.code,
        "requirements": sorted(
            f"{item.kind}:{item.name}:{item.scope}" for item in check.requirements
        ),
        "sea_trials": list(check.sea_trials),
        "full_suite": check.full_suite,
        "gate": check.gate,
        "encoding": check.encoding,
        "probe": check.probe,
        "probe_count": check.probe_count,
        "cite": check.cite,
    }
    return sha256_bytes(json.dumps(material, sort_keys=True).encode("utf-8"))


def parse_criteria(text: str, *, source: str) -> tuple[ProgrammaticAcceptance, ...]:
    """Parse a source's criteria. Malformed or duplicate IDs raise ``ValueError``."""
    return parse_programmatic_acceptance_text(text, source=source)


def criterion_records(
    text: str, blueprint_id: str, *, source: str
) -> tuple[list[dict[str, str]], str]:
    """Return criterion revision references and any parse defect, which is never fatal here."""
    try:
        checks = parse_criteria(text, source=source)
    except ValueError as exc:
        return [], str(exc)
    return [
        {
            "criterion_id": criterion_id(blueprint_id, check.check_id),
            "local_id": check.check_id,
            "revision_sha256": criterion_digest(check),
        }
        for check in checks
    ], ""


@dataclass
class Registry:
    """Reduced view of the committed records."""

    revisions: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    paths: dict[str, str] = field(default_factory=dict)
    readiness: dict[str, dict[str, Any]] = field(default_factory=dict)
    requests: list[dict[str, Any]] = field(default_factory=list)

    @classmethod
    def load(cls, target_dir: Path) -> Registry:
        registry = cls()
        directory = refit_dir(target_dir)
        for record in read_records(directory / SPECIFICATIONS_FILE):
            blueprint_id = record["blueprint_id"]
            if record["event"] == "revision":
                registry.revisions.setdefault(blueprint_id, []).append(record)
                registry.paths[blueprint_id] = record["source_path"]
            elif record["event"] == "relocated":
                registry.paths[blueprint_id] = record["source_path"]
            elif record["event"] == "readiness":
                registry.readiness[blueprint_id] = record
        registry.requests = read_records(directory / REQUESTS_FILE)
        return registry

    def latest(self, blueprint_id: str) -> dict[str, Any] | None:
        history = self.revisions.get(blueprint_id)
        return history[-1] if history else None

    def id_at_path(self, rel_path: str) -> str | None:
        for blueprint_id, path in self.paths.items():
            if path == rel_path:
                return blueprint_id
        return None

    def next_ordinal(self, core_id: str) -> int:
        return 1 + max(
            (request["ordinal"] for request in self.requests if request["core_id"] == core_id),
            default=0,
        )

    def request_for_ticket(self, ticket_id: str) -> dict[str, Any] | None:
        return next((r for r in self.requests if r["ticket_id"] == ticket_id), None)

    def active_tickets(self, core_id: str) -> list[dict[str, Any]]:
        return [
            request
            for request in self.requests
            if request["core_id"] == core_id and request["source_kind"] not in DERIVED_SOURCE_KINDS
        ]


@dataclass(frozen=True)
class SourceFile:
    rel_path: str
    role: str
    core_name: str = ""
    source_kind: str = ""
    source_ref: str = ""


@dataclass
class SyncResult:
    created: list[str] = field(default_factory=list)
    revised: list[tuple[str, int]] = field(default_factory=list)
    relocated: list[str] = field(default_factory=list)
    #: Direct edits of Cores with active tickets, which no revision records yet.
    refused: dict[str, str] = field(default_factory=dict)
    #: Tickets whose owning Core cannot be resolved.
    unresolved: list[str] = field(default_factory=list)


def _blueprint_dir(target_dir: Path) -> Path:
    from drydock.config import blueprint_dir_for

    return blueprint_dir_for(target_dir)


def _changes_dir(target_dir: Path) -> Path:
    from drydock.config import change_ticket_directory_for

    return change_ticket_directory_for(target_dir)


def _implements(node: Any) -> tuple[str, ...]:
    value = node.fields.get("implements")
    if not value:
        return ()
    if isinstance(value, tuple):
        return value
    return tuple(part.strip() for part in str(value).split(",") if part.strip())


def _manifest_implementations(target_dir: Path) -> list[str]:
    manifest = target_dir / "MANIFEST.md"
    if not manifest.is_file():
        return []
    graph = DrydockManifest.load(manifest, compatibility=True)
    return [name for node in graph.blocks for name in _implements(node)]


def discover_sources(target_dir: Path, registry: Registry) -> tuple[list[SourceFile], list[str]]:
    """Return Core and ticket files with resolved ownership, plus unresolved ticket paths."""
    from drydock.refit_ticket import parse_ticket_name

    blueprint_dir = _blueprint_dir(target_dir)
    if not blueprint_dir.is_dir():
        return [], []
    rel = lambda path: path.relative_to(target_dir).as_posix()  # noqa: E731
    tickets: list[tuple[Path, str, str, str]] = []
    core_names: set[str] = set()
    for path in sorted(blueprint_dir.glob("*.md")):
        managed = read_managed(path.read_bytes())
        parsed = parse_ticket_name(path.name)
        is_stamped_ticket = (
            managed.get(BLUEPRINT_ID_FIELD)
            and managed.get(CORE_ID_FIELD)
            and managed[BLUEPRINT_ID_FIELD] != managed[CORE_ID_FIELD]
        )
        if parsed or is_stamped_ticket:
            owner = f"{parsed[0]}.md" if parsed else ""
            core_id = managed.get(CORE_ID_FIELD)
            if core_id and core_id in registry.paths:
                owner = Path(registry.paths[core_id]).name
            tickets.append((path, owner, "refit-add", path.name))
        elif managed.get(BLUEPRINT_ID_FIELD):
            core_names.add(path.name)
    changes_dir = _changes_dir(target_dir)
    if changes_dir.is_dir():
        for path in sorted(changes_dir.glob("*.md")):
            normalized = parse_normalized_ticket(path)
            if normalized is None:
                continue
            fields = normalized.drydock_fields
            owner = normalized.amends.split("#", 1)[0]
            tickets.append((path, owner, fields["drydock_source"], fields["drydock_source_ref"]))
    for name in _manifest_implementations(target_dir):
        base = name.split("#", 1)[0]
        if (
            "/" not in base
            and parse_ticket_name(base) is None
            and not base.endswith("_compact.md")
            and (blueprint_dir / base).is_file()
        ):
            core_names.add(base)
    unresolved: list[str] = []
    resolved_tickets: list[SourceFile] = []
    for path, owner, source_kind, source_ref in tickets:
        if not owner or not (blueprint_dir / owner).is_file():
            unresolved.append(rel(path))
            continue
        core_names.add(owner)
        resolved_tickets.append(SourceFile(rel(path), ROLE_TICKET, owner, source_kind, source_ref))
    cores = [SourceFile(rel(blueprint_dir / name), ROLE_CORE, name) for name in sorted(core_names)]
    return [*cores, *resolved_tickets], unresolved


def attached_refusal(core_name: str) -> str:
    return (
        f"{core_name} was edited directly and has active attached tickets. Selected-ticket "
        "integration is not available yet, so this edit was not recorded or scheduled. Restore "
        f"{core_name} and express the change with: drydock refit add <Target> {core_name} <File>"
    )


def _raw_ticket_paths(target_dir: Path) -> list[str]:
    from drydock import target_git

    changes_dir = _changes_dir(target_dir)
    if not changes_dir.is_dir():
        return []
    paths = []
    for path in sorted(changes_dir.glob("*.md")):
        if parse_normalized_ticket(path) is not None:
            continue
        rel_path = path.relative_to(target_dir).as_posix()
        committed = target_git.committed_sha256(target_dir, "HEAD", rel_path)
        if committed != sha256_bytes(path.read_bytes()):
            paths.append(rel_path)
    return paths


def _spec_event(operation_id: str, serial: int, **fields: Any) -> dict[str, Any]:
    return {
        "file": SPECIFICATIONS_FILE,
        "record": {
            "schema_version": SCHEMA_VERSION,
            "event_id": f"{operation_id}:{serial}",
            "operation_id": operation_id,
            **fields,
        },
    }


def _request_event(operation_id: str, serial: int, **fields: Any) -> dict[str, Any]:
    return {
        "file": REQUESTS_FILE,
        "record": {
            "schema_version": SCHEMA_VERSION,
            "event": "request",
            "event_id": f"{operation_id}:{serial}",
            "operation_id": operation_id,
            **fields,
        },
    }


def revision_fields(
    *,
    blueprint_id: str,
    core_id: str,
    role: str,
    revision: int,
    parent_revision: int | None,
    rel_path: str,
    data: bytes,
    request_id: str | None,
) -> dict[str, Any]:
    text = authored_bytes(data).decode("utf-8")
    criteria, defect = criterion_records(text, blueprint_id, source=rel_path)
    return {
        "event": "revision",
        "blueprint_id": blueprint_id,
        "core_id": core_id,
        "role": role,
        "revision": revision,
        "parent_revision": parent_revision,
        "source_path": rel_path,
        "source_sha256": authored_sha256(data),
        "source_commit": None,
        "request_id": request_id,
        "criteria": criteria,
        "criteria_defect": defect,
    }


def sync_registry(target_dir: Path, env: RefitEnv) -> SyncResult:
    """Register new sources and record authored changes. The caller holds the Target lock."""
    registry = Registry.load(target_dir)
    sources, unresolved = discover_sources(target_dir, registry)
    result = SyncResult(unresolved=unresolved)
    operation_id = env.new_id()
    writes: dict[str, dict[str, Any]] = {}
    events: list[dict[str, Any]] = []
    core_ids: dict[str, str] = {}
    seen: dict[str, str] = {}

    def event(builder: Any, **fields: Any) -> None:
        events.append(builder(operation_id, len(events), **fields))

    for source in sources:
        path = target_dir / source.rel_path
        data = path.read_bytes()
        managed = read_managed(data)
        blueprint_id = (
            managed.get(BLUEPRINT_ID_FIELD) or registry.id_at_path(source.rel_path) or env.new_id()
        )
        if blueprint_id in seen:
            raise SpecificationError(
                f"Duplicate Blueprint ID {blueprint_id}: {seen[blueprint_id]} and {source.rel_path}"
            )
        seen[blueprint_id] = source.rel_path
        if source.role == ROLE_CORE:
            core_id = blueprint_id
            core_ids[source.core_name] = core_id
        else:
            core_id = core_ids[source.core_name]
        latest = registry.latest(blueprint_id)
        digest = authored_sha256(data)
        changed = latest is None or latest["source_sha256"] != digest
        if (
            changed
            and latest is not None
            and source.role == ROLE_CORE
            and registry.active_tickets(core_id)
        ):
            result.refused[source.core_name] = attached_refusal(source.core_name)
            changed = False

        request_id = None
        identity = {BLUEPRINT_ID_FIELD: blueprint_id, CORE_ID_FIELD: core_id}
        if source.role == ROLE_TICKET:
            request = registry.request_for_ticket(blueprint_id)
            request_id = (
                request["request_id"] if request else managed.get(REQUEST_ID_FIELD) or env.new_id()
            )
            identity[REQUEST_ID_FIELD] = request_id
        stamped = stamp_identity(data, identity)
        if changed or stamped != data:
            writes[source.rel_path] = planned_write(target_dir, source.rel_path, stamped)

        if latest is not None and registry.paths.get(blueprint_id) != source.rel_path:
            event(
                _spec_event,
                event="relocated",
                blueprint_id=blueprint_id,
                source_path=source.rel_path,
                source_commit=None,
            )
            writes.setdefault(source.rel_path, planned_write(target_dir, source.rel_path, stamped))
            result.relocated.append(source.rel_path)
        if not changed:
            continue
        revision = (latest["revision"] + 1) if latest else 1
        event(
            _spec_event,
            **revision_fields(
                blueprint_id=blueprint_id,
                core_id=core_id,
                role=source.role,
                revision=revision,
                parent_revision=latest["revision"] if latest else None,
                rel_path=source.rel_path,
                data=stamped,
                request_id=request_id,
            ),
        )
        if latest is None:
            result.created.append(source.rel_path)
        else:
            result.revised.append((source.rel_path, revision))
        if source.role == ROLE_TICKET:
            if registry.request_for_ticket(blueprint_id) is None:
                text = authored_bytes(data).decode("utf-8")
                event(
                    _request_event,
                    request_id=request_id,
                    ticket_id=blueprint_id,
                    core_id=core_id,
                    ordinal=registry.next_ordinal(core_id)
                    + sum(
                        1
                        for item in events
                        if item["record"]["event"] == "request"
                        and item["record"]["core_id"] == core_id
                    ),
                    received_at=env.clock(),
                    payload_sha256=sha256_bytes(text.strip().encode("utf-8")),
                    text=text,
                    source_kind=source.source_kind,
                    source_ref=source.source_ref,
                )
            event(
                _spec_event,
                event="readiness",
                blueprint_id=blueprint_id,
                revision=revision,
                state=PROPOSED,
                reason="revision awaiting verification",
            )

    for rel_path in _raw_ticket_paths(target_dir):
        writes[rel_path] = planned_write(target_dir, rel_path, (target_dir / rel_path).read_bytes())
    if writes or events:
        execute(
            target_dir,
            Operation(
                operation_id=operation_id,
                kind="sync",
                writes=writes,
                events=events,
                message="Record Refit source revisions",
            ),
            env,
        )
    return result


def write_catalog(target_dir: Path) -> None:
    """Rebuild the derived routing view from the committed records."""
    registry = Registry.load(target_dir)
    blueprints = {}
    for blueprint_id, history in sorted(registry.revisions.items()):
        latest = history[-1]
        blueprints[blueprint_id] = {
            "path": registry.paths[blueprint_id],
            "role": latest["role"],
            "core_id": latest["core_id"],
            "revision": latest["revision"],
            "source_sha256": latest["source_sha256"],
            "readiness": registry.readiness.get(blueprint_id, {}).get("state", ""),
        }
    write_json_atomic(
        refit_dir(target_dir) / CATALOG_FILE,
        {"schema_version": SCHEMA_VERSION, "blueprints": blueprints},
    )


def pending_unready_stories(target_dir: Path) -> list[str]:
    """Pending stories implementing a registered ticket that is not READY_TO_BUILD."""
    manifest = target_dir / "MANIFEST.md"
    if not manifest.is_file():
        return []
    registry = Registry.load(target_dir)
    not_ready = {
        Path(registry.paths[request["ticket_id"]]).name
        for request in registry.requests
        if request["source_kind"] not in DERIVED_SOURCE_KINDS
        and registry.readiness.get(request["ticket_id"], {}).get("state") != READY_TO_BUILD
    }
    graph = DrydockManifest.load(manifest, compatibility=True)
    return [
        node.block_id
        for node in graph.blocks
        if node.state == "pending"
        and any(Path(name).name in not_ready for name in _implements(node))
    ]


__all__ = [
    "OPERATIONS_DIR",
    "Registry",
    "SyncResult",
    "attached_refusal",
    "criterion_digest",
    "criterion_id",
    "discover_sources",
    "parse_criteria",
    "pending_unready_stories",
    "revision_fields",
    "sync_registry",
    "write_catalog",
]
