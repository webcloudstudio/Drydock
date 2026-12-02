"""Journaled Refit for a versioned Spec Kit source binding."""

from __future__ import annotations

import json
from collections.abc import Callable
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING
from uuid import uuid4

from drydock.build_plan import cascade_reset_from_ids, parse_build_plan, set_applied_specs
from drydock.errors import SpecificationError
from drydock.question_gates import synchronize_manifest_question_gates
from drydock.refit_records import authored_sha256
from drydock.refit_transaction import (
    Operation,
    RefitEnv,
    execute,
    planned_write,
    recover_operations,
)
from drydock.speckit import (
    COMPANION_DIR,
    COVERAGE_FILENAME,
    INDEX_FILENAME,
    RunnerFn,
    _phases,
    _write_questions,
    admit,
    author_acceptance,
    binding_inventory,
    build_pins,
    compute_manifest,
    coverage,
    derive_nodes,
    interface_ledger,
    load_index,
    questions,
    render_coverage,
    resolve_stack,
    verify_source_inventory,
)
from drydock.speckit_revisions import (
    BINDING_REVISION,
    SourceRevision,
    WorkOwner,
    owner_bytes,
    owner_event,
    semantic_identity,
    snapshot_id,
    verify_owner_registry,
    work_owner_path,
)

if TYPE_CHECKING:
    from drydock.refit import RefitResult


def verify_refit_paths(target: Path, root: Path, sources, outputs) -> None:
    external = {(root / name).resolve() for name in sources}
    owner_root = target.resolve()
    for relative in outputs:
        path = target / relative
        resolved = path.resolve()
        if (
            not resolved.is_relative_to(owner_root)
            or resolved.is_relative_to(root)
            or resolved in external
            or any(
                (target / part).is_symlink() for part in (Path(relative), *Path(relative).parents)
            )
        ):
            raise SpecificationError(f"Spec Kit Refit output overlaps another owner: {relative}")


def _check_task_continuity(previous: dict, following: dict) -> None:
    task_maps = [
        {task["id"]: task for feature in document["features"] for task in feature["tasks"]}
        for document in (previous, following)
    ]
    old, new = task_maps
    removed = sorted(old.keys() - new.keys())
    if removed:
        raise SpecificationError("Spec Kit task withdrawal requires review: " + ", ".join(removed))
    previous_names = {
        (identity.rsplit("/", 1)[0], task.get("description")): identity
        for identity, task in old.items()
    }
    for identity, task in new.items():
        key = identity.rsplit("/", 1)[0], task.get("description")
        prior_id = previous_names.get(key)
        if (
            prior_id is not None
            and prior_id != identity
            and old.get(identity, {}).get("description") != task.get("description")
            and new[prior_id].get("description") != task.get("description")
        ):
            raise SpecificationError(
                f"Ambiguous Spec Kit task renumbering: {prior_id} → {identity}"
            )


def _reconcile_manifest(target: str, nodes, path: Path, original: bytes, changed: set[str]):
    """Recompute the graph while retaining prior named build and evidence units."""
    path.write_bytes(original)
    previous = parse_build_plan(path)
    by_id = previous.by_id()
    phases = _phases(nodes)
    blocks: dict[int, list] = {}
    for block in previous.blocks:
        blocks.setdefault(block.block, []).append(block)
    historical = {}
    for number, members in blocks.items():
        if not number:
            continue
        # If a new edge splits a prior block, leave its evidence number with the unchanged
        # work first. Members at a different depth need their own schedulable block.
        anchor = next((block for block in members if block.block_id not in changed), members[0])
        historical.update(
            (block.block_id, number)
            for block in members
            if phases[block.block_id] == phases[anchor.block_id]
        )
    path.write_text(compute_manifest(target, nodes, historical_blocks=historical), encoding="utf-8")
    plan = parse_build_plan(path)
    reset_ids = cascade_reset_from_ids(plan, changed)
    scheduled_fields = {
        "id",
        "state",
        "name",
        "type",
        "phase",
        "block",
        "stack",
        "stack_mode",
        "size",
        "budget",
        "depends",
        "implements",
        "instructions",
        "context",
    }
    for block in plan.blocks:
        old = by_id.get(block.block_id)
        if old is None:
            continue
        fields = {
            key: value
            for key, value in old.fields.items()
            if key not in scheduled_fields and key not in block.fields
        }
        if block.block_id in reset_ids:
            fields["finding"] = None
        plan.set_fields(
            block.block_id, state="pending" if block.block_id in reset_ids else old.state, **fields
        )
    plan.save()
    set_applied_specs(
        path,
        {
            name: stamp
            for name, stamp in previous.applied_specs.items()
            if stamp.applied_by not in reset_ids
            and f"blueprint/{name}"
            not in {
                work_owner_path(node.node_id, database=node.kind == "database")
                for node in nodes
                if node.node_id in reset_ids
            }
        },
    )
    return reset_ids


def refit_bound_stories(
    target_dir: Path,
    *,
    runner: RunnerFn | None,
    log_dir: Path | None,
    model: str | None,
    llm_provider: str | None,
    on_text: Callable[[str], None] | None,
    env: RefitEnv,
) -> RefitResult:
    """Run under the Target lock. Candidate owner metadata has no passing authority."""
    from drydock.llm import run_prompt
    from drydock.refit import RefitReset, RefitResult
    from drydock.technology_stack import declared_language

    recover_operations(target_dir, env)
    pins = build_pins(target_dir)
    if pins is None or pins.revision is None:
        raise SpecificationError(
            "This Spec Kit binding has no immutable story-owner lineage. Preserve this Target "
            "and use a newly initialized Target for versioned Spec Kit intake."
        )
    previous = pins.revision
    index = load_index(target_dir)
    assert index is not None
    removed = [path for path, _ in pins.digests if not (pins.root / path).is_file()]
    if removed:
        raise SpecificationError(
            "Spec Kit source withdrawal requires review: " + ", ".join(removed)
        )
    try:
        tree = admit(pins.root)
    except (OSError, UnicodeError) as exc:
        raise SpecificationError(f"Cannot capture bound Spec Kit sources: {exc}") from exc
    raw_id = snapshot_id(tree.digests)
    if raw_id == (previous.raw_id or previous.source_id):
        return RefitResult(target_dir, [])
    if previous.raw_id is None:
        raise SpecificationError(
            "This Spec Kit binding predates scoped fingerprints. Preserve the existing Target "
            "and use a newly initialized Target to reconcile changed sources."
        )
    verify_owner_registry(target_dir, previous)
    stack = resolve_stack(tree, declared_language(target_dir))
    if (stack.language, stack.storage) != (index["stack"]["language"], index["stack"]["storage"]):
        raise SpecificationError("Spec Kit technology or storage changes require review")
    database = stack.storage == "sqlite"
    nodes = derive_nodes(tree, database=database)
    inventory = binding_inventory(tree, nodes)
    _check_task_continuity(index, inventory)
    by_node = {node.node_id: node for node in nodes}
    old_owners = {owner.node: owner for owner in previous.owners}
    removed_owners = old_owners.keys() - by_node.keys()
    if removed_owners:
        raise SpecificationError(
            "Spec Kit work withdrawal or renumbering requires review: "
            + ", ".join(sorted(removed_owners))
        )
    source_id, model_fingerprint, fingerprints = semantic_identity(tree, nodes)
    if database and (
        previous.shared != model_fingerprint
        or any(
            ("/contracts/" in path or path.endswith("/plan.md"))
            and tree.digests.get(path) != dict(pins.digests).get(path)
            for path in tree.digests
        )
    ):
        raise SpecificationError(
            "Spec Kit SQLite schema, plan or contract changed; existing-store migration requires review"
        )
    changed = {
        name
        for name in fingerprints
        if name not in old_owners or old_owners[name].fingerprint != fingerprints[name]
    }
    manifest = target_dir / "MANIFEST.md"
    owned = (manifest.name, INDEX_FILENAME, COVERAGE_FILENAME, "DECISIONS.json")
    paths = (
        *owned,
        *(work_owner_path(node.node_id, database=node.kind == "database") for node in nodes),
    )
    verify_refit_paths(target_dir, pins.root, tree.digests, paths)
    captured = {
        path: (target_dir / path).read_bytes() if (target_dir / path).is_file() else None
        for path in paths
    }
    if json.loads(captured[INDEX_FILENAME]) != index or any(
        authored_sha256(captured[owner.path]) != owner.artifact for owner in previous.owners
    ):
        raise SpecificationError("Spec Kit Target changed while capturing Refit inputs")

    def plan_write(path: str, data: bytes) -> dict:
        write = planned_write(target_dir, path, data)
        before = captured[path]
        if write["pre_sha256"] != (sha256(before).hexdigest() if before is not None else None):
            raise SpecificationError(f"Spec Kit Target changed during Refit authoring: {path}")
        return write

    operation_id = env.new_id()
    events = []
    writes = {}
    revisions = []
    reset_ids = ()
    owners = list(previous.owners)
    index.update(inventory)
    if changed:
        names = next(
            (item.get("existing") for item in index["ledger"].values() if item.get("existing")), {}
        )
        ledger = interface_ledger(tree, names)
        records = questions(tree, nodes, stack, database_missing=())
        blocked: dict[str, list[str]] = {}
        for question in records:
            blocked.setdefault(question["story"], []).append(question["id"])
        with TemporaryDirectory(prefix="drydock-speckit-refit-") as work:
            staging = Path(work)
            blueprint = staging / "blueprint"
            (blueprint / COMPANION_DIR).mkdir(parents=True)
            for owner in previous.owners:
                (staging / owner.path).write_bytes(captured[owner.path])
            staged_manifest = staging / manifest.name
            reset_ids = _reconcile_manifest(
                target_dir.name, nodes, staged_manifest, captured[manifest.name], changed
            )
            decisions_path = staging / "DECISIONS.json"
            if captured[decisions_path.name] is not None:
                decisions_path.write_bytes(captured[decisions_path.name])
            _write_questions(staging, records)
            synchronize_manifest_question_gates(staged_manifest, blueprint, retire_tooling=False)
            store_contract = (
                (blueprint / "DATABASE.md").read_text(encoding="utf-8") if database else None
            )

            owners = []
            for node in nodes:
                owner = old_owners.get(node.node_id)
                if node.node_id not in reset_ids:
                    owners.append(owner)
                    continue
                rel_path = work_owner_path(node.node_id, database=node.kind == "database")
                path = staging / rel_path
                identity = owner.identity if owner is not None else str(uuid4())
                if node.node_id in changed and node.kind != "database":
                    path, defects = author_acceptance(
                        target_dir.name,
                        tree,
                        node,
                        blueprint,
                        ledger=ledger.get(node.feature, {}) if node.feature else ledger,
                        database_text=store_contract,
                        runner=runner or run_prompt,
                        llm_provider=llm_provider,
                        model=model,
                        log_dir=log_dir,
                        on_text=on_text,
                    )
                    if defects:
                        raise SpecificationError(
                            f"Spec Kit story {node.node_id} could not author acceptance: "
                            + "; ".join(defects)
                        )
                data = owner_bytes(path.read_bytes(), identity, source_id)
                path.write_bytes(data)
                revised = WorkOwner(
                    node.node_id,
                    rel_path,
                    identity,
                    owner.revision + 1 if owner is not None else 1,
                    fingerprints[node.node_id],
                    authored_sha256(data),
                )
                owners.append(revised)
                writes[rel_path] = plan_write(rel_path, data)
                events.append(owner_event(operation_id, len(events), revised, data))
                revisions.append((rel_path, revised.revision))

            rows = coverage(tree, nodes, blueprint, blocked)
            missing = [
                row["obligation"]
                for row in rows
                if row["disposition"] != "automated" and not row["questions"]
            ]
            if missing:
                raise SpecificationError(
                    "Spec Kit Refit could not preserve required coverage: " + ", ".join(missing)
                )
            index.update({
                "ledger": ledger,
                "obligations": rows,
                "questions": [row["id"] for row in records],
            })
            writes[COVERAGE_FILENAME] = plan_write(
                COVERAGE_FILENAME, render_coverage(rows, nodes, records, {}).encode()
            )
            writes[manifest.name] = plan_write(manifest.name, staged_manifest.read_bytes())
            if (data := decisions_path.read_bytes()) != captured[decisions_path.name]:
                writes[decisions_path.name] = plan_write(decisions_path.name, data)

    revision = SourceRevision(source_id, model_fingerprint, tuple(owners), raw_id)
    index.update({
        "digests": dict(sorted(tree.digests.items())),
        "pinned_at": env.clock(),
        BINDING_REVISION: revision.payload(),
    })
    writes[INDEX_FILENAME] = plan_write(
        INDEX_FILENAME, (json.dumps(index, indent=2) + "\n").encode()
    )
    for path, data in captured.items():
        live = target_dir / path
        if (live.read_bytes() if live.is_file() else None) != data:
            raise SpecificationError(f"Spec Kit Target changed during Refit authoring: {path}")
    verify_source_inventory(tree.root, tree.digests, operation="Refit")
    execute(
        target_dir,
        Operation(
            operation_id=operation_id,
            kind="speckit-refit",
            writes=writes,
            events=events,
            message="Record bound Spec Kit source revision",
            payload={"root": str(tree.root), "digests": dict(tree.digests)},
        ),
        env,
    )
    return RefitResult(
        target_dir,
        [],
        resets=[RefitReset(INDEX_FILENAME, False, reset_ids)] if reset_ids else [],
        revisions=revisions,
    )
