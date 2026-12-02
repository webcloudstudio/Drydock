"""Native revision and publication bindings for Spec Kit work owners."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import TYPE_CHECKING
from uuid import uuid4

from drydock.errors import SpecificationError
from drydock.refit_records import (
    BLUEPRINT_ID_FIELD,
    CORE_ID_FIELD,
    SCHEMA_VERSION,
    SPECIFICATIONS_FILE,
    authored_sha256,
    read_managed,
    stamp_identity,
)

if TYPE_CHECKING:
    from drydock.specification_lineage import Registry
    from drydock.speckit import Node, SpecKitTree

BINDING_REVISION = "revision_binding"


def _digest(value: object) -> str:
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


@dataclass(frozen=True)
class WorkOwner:
    node: str
    path: str
    identity: str
    revision: int
    fingerprint: str
    artifact: str


@dataclass(frozen=True)
class SourceRevision:
    source_id: str
    shared: str
    owners: tuple[WorkOwner, ...]
    raw_id: str | None = None

    def accepted_by(self, versions: Mapping[str, int]) -> bool:
        return bool(self.owners) and all(
            versions.get(owner.identity) == owner.revision for owner in self.owners
        )

    def payload(self) -> dict:
        return {
            "source_id": self.source_id,
            "shared": self.shared,
            "owners": [vars(owner) for owner in self.owners],
            "raw_id": self.raw_id,
        }


def binding_revision(value: object) -> SourceRevision | None:
    if value is None:
        return None
    try:
        if not isinstance(value, dict):
            raise ValueError("invalid source revision")
        revision = SourceRevision(
            value["source_id"],
            value["shared"],
            tuple(WorkOwner(**row) for row in value["owners"]),
            value.get("raw_id"),
        )
        owners = revision.owners
        if (
            not owners
            or not revision.source_id
            or (
                revision.raw_id is not None
                and revision.source_id
                != _digest({owner.node: owner.fingerprint for owner in owners})
            )
            or len({owner.node for owner in owners}) != len(owners)
            or len({owner.path for owner in owners}) != len(owners)
            or len({owner.identity for owner in owners}) != len(owners)
            or any(
                owner.path
                not in {
                    work_owner_path(owner.node),
                    work_owner_path(owner.node, database=owner.node == "database"),
                }
                or "/" in owner.node
                or not owner.identity
                or type(owner.revision) is not int
                or owner.revision < 1
                for owner in owners
            )
        ):
            raise ValueError("invalid owner mapping")
        return revision
    except (TypeError, ValueError, KeyError) as exc:
        raise SpecificationError("Invalid Spec Kit source revision binding") from exc


def snapshot_id(digests: Mapping[str, str]) -> str:
    return _digest(dict(digests))


def work_owner_path(node_id: str, *, database: bool = False) -> str:
    return "blueprint/DATABASE.md" if database else f"blueprint/speckit/{node_id}.md"


def semantic_identity(tree: SpecKitTree, nodes: Sequence[Node]) -> tuple[str, str, dict[str, str]]:
    """Project raw sources into build-owned semantics, excluding only checkbox provenance."""
    from drydock.speckit import CONSTITUTION, task_supporting_text

    features = {feature.slug: feature for feature in tree.features}
    shared: dict[str, dict] = {}
    for feature in tree.features:
        primary = f"specs/{feature.directory}/spec.md"
        shared_spec = feature.spec_text
        for story in feature.stories:
            shared_spec = shared_spec.replace(story.body, f"<story {story.number}>", 1)
        shared[feature.slug] = {
            "spec": shared_spec,
            "task_support": task_supporting_text(feature.tasks_text),
            "inputs": {
                path: tree.digests[path]
                for path in (*feature.files, *feature.contracts)
                if path not in {primary, f"specs/{feature.directory}/tasks.md"}
            },
        }
    model = _digest({
        path: digest for path, digest in tree.digests.items() if path.endswith("/data-model.md")
    })
    fingerprints = {}
    for node in nodes:
        feature = features.get(node.feature)
        story_text = None
        tasks = []
        if feature is not None:
            story_text = next((s.body for s in feature.stories if s.number == node.story), None)
            tasks = [
                (t.local_id, t.description, t.phase, t.phase_title, t.story, t.prerequisites)
                for t in feature.tasks
                if t.local_id in node.source_tasks
            ]
        scoped_questions = (
            [
                (item.source, item.text, item.story)
                for item in feature.clarifications
                if item.story is None or item.story == node.story
            ]
            if feature is not None
            else []
        )
        fingerprints[node.node_id] = _digest([
            scoped_questions,
            node.name,
            node.kind,
            node.depends,
            node.instructions,
            tasks,
            story_text,
            shared.get(node.feature),
            tree.digests.get(CONSTITUTION),
            model if node.kind == "database" else None,
        ])
    return _digest(fingerprints), model, fingerprints


def owner_bytes(data: bytes, identity: str, source_id: str) -> bytes:
    import re

    from drydock.refit_records import authored_bytes

    text = re.sub(
        rb"^<!-- Spec Kit work source: [0-9a-f]+ -->\n", b"", authored_bytes(data), count=1
    )
    return stamp_identity(
        f"<!-- Spec Kit work source: {source_id} -->\n".encode() + text,
        {BLUEPRINT_ID_FIELD: identity, CORE_ID_FIELD: identity},
    )


def register_initial_owners(
    target_dir: Path, tree: SpecKitTree, nodes: Sequence[Node]
) -> SourceRevision:
    source_id, shared, fingerprints = semantic_identity(tree, nodes)
    owners = []
    for node in nodes:
        path = work_owner_path(node.node_id, database=node.kind == "database")
        companion = target_dir / path
        identity = str(uuid4())
        data = owner_bytes(companion.read_bytes(), identity, source_id)
        companion.write_bytes(data)
        owners.append(
            WorkOwner(
                node.node_id, path, identity, 1, fingerprints[node.node_id], authored_sha256(data)
            )
        )
    return SourceRevision(source_id, shared, tuple(owners), snapshot_id(tree.digests))


def owner_event(operation_id: str, serial: int, owner: WorkOwner, data: bytes) -> dict:
    from drydock.specification_lineage import ROLE_CORE, revision_fields

    return {
        "file": SPECIFICATIONS_FILE,
        "record": {
            "schema_version": SCHEMA_VERSION,
            "event_id": f"{operation_id}:{serial}",
            "operation_id": operation_id,
            **revision_fields(
                blueprint_id=owner.identity,
                core_id=owner.identity,
                role=ROLE_CORE,
                revision=owner.revision,
                parent_revision=owner.revision - 1 if owner.revision > 1 else None,
                rel_path=owner.path,
                data=data,
                request_id=None,
            ),
        },
    }


def verify_owner_artifacts(target: Path, revision: SourceRevision) -> None:
    from drydock.build_plan import parse_build_plan

    manifest = parse_build_plan(target / "MANIFEST.md")
    owner_paths = set()
    for block in manifest.blocks:
        if block.block_type not in {"story", "spike"}:
            continue
        names = block.fields.get("implements", ())
        names = (names,) if isinstance(names, str) else names
        owner_paths.update((block.block_id, f"blueprint/{name}") for name in names)
    if owner_paths != {(owner.node, owner.path) for owner in revision.owners}:
        raise SpecificationError("Spec Kit work owners do not match the Manifest implementations")
    for owner in revision.owners:
        path = target / owner.path
        if not path.is_file():
            raise SpecificationError(f"Spec Kit work owner is missing: {owner.path}")
        data = path.read_bytes()
        if (
            authored_sha256(data) != owner.artifact
            or read_managed(data).get(BLUEPRINT_ID_FIELD) != owner.identity
        ):
            raise SpecificationError(f"Spec Kit work owner changed outside Refit: {owner.path}")


def verify_owner_registry(
    target: Path,
    revision: SourceRevision,
    *,
    registry: Registry | None = None,
    allow_unregistered: bool = False,
) -> None:
    from drydock.specification_lineage import Registry

    registry = Registry.load(target) if registry is None else registry
    verify_owner_artifacts(target, revision)
    for owner in revision.owners:
        row = registry.latest(owner.identity)
        if (
            allow_unregistered
            and row is None
            and owner.revision == 1
            and registry.id_at_path(owner.path) is None
        ):
            continue
        if (
            row is None
            or registry.id_at_path(owner.path) != owner.identity
            or row["revision"] != owner.revision
            or row["source_sha256"] != owner.artifact
        ):
            raise SpecificationError(f"Spec Kit work owner has inconsistent lineage: {owner.path}")
