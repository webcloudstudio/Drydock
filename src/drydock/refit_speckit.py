"""Journaled Refit for edits within existing Spec Kit stories."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING

from drydock.build_plan import cascade_reset_from_ids, parse_build_plan, set_applied_specs
from drydock.errors import SpecificationError
from drydock.manifest_edit import batch_set_block_fields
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
    admit,
    author_acceptance,
    build_pins,
    coverage,
    derive_nodes,
    load_index,
    render_coverage,
    verify_source_inventory,
)
from drydock.speckit_revisions import (
    BINDING_REVISION,
    SourceRevision,
    owner_bytes,
    owner_event,
    snapshot_id,
    story_fingerprints,
    verify_owner_registry,
)

if TYPE_CHECKING:
    from drydock.refit import RefitResult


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

    recover_operations(target_dir, env)
    pins = build_pins(target_dir)
    if pins is None or pins.revision is None:
        raise SpecificationError(
            "This Spec Kit binding has no immutable story-owner lineage. Preserve this Target "
            "and use a newly initialized Target for versioned Spec Kit intake."
        )
    index = load_index(target_dir)
    assert index is not None
    previous = pins.revision
    try:
        tree = admit(pins.root)
    except (OSError, UnicodeError) as exc:
        raise SpecificationError(f"Cannot capture bound Spec Kit sources: {exc}") from exc
    source_id = snapshot_id(tree.digests)
    if source_id == previous.source_id:
        return RefitResult(target_dir, [])
    verify_owner_registry(target_dir, previous)
    nodes = derive_nodes(tree, database=False)
    shared, fingerprints = story_fingerprints(tree, nodes)
    by_node = {node.node_id: node for node in nodes}
    changed = {
        owner.node for owner in previous.owners if fingerprints.get(owner.node) != owner.fingerprint
    }
    if (
        shared != previous.shared
        or not changed
        or any(name not in by_node or by_node[name].kind != "story" for name in changed)
    ):
        raise SpecificationError(
            "This Spec Kit Refit supports edits inside existing user stories. "
            "Changes to shared sources, Questions or work topology remain pending."
        )

    manifest = target_dir / "MANIFEST.md"
    owned = (manifest.name, INDEX_FILENAME, COVERAGE_FILENAME, "DECISIONS.json")
    captured = {
        path: (target_dir / path).read_bytes()
        for path in (*owned, *(owner.path for owner in previous.owners))
    }

    if json.loads(captured[INDEX_FILENAME]) != index or any(
        authored_sha256(captured[owner.path]) != owner.artifact for owner in previous.owners
    ):
        raise SpecificationError("Spec Kit Target changed while capturing Refit inputs")

    def plan_write(path: str, data: bytes) -> dict:
        write = planned_write(target_dir, path, data)
        if write["pre_sha256"] != sha256(captured[path]).hexdigest():
            raise SpecificationError(f"Spec Kit Target changed during Refit authoring: {path}")
        return write

    operation_id = env.new_id()
    events = []
    writes = {}
    revisions = []
    owners = []
    run = runner or run_prompt
    decisions = json.loads(captured["DECISIONS.json"])
    questions = [
        row for row in decisions if isinstance(row, dict) and row.get("origin") == "speckit"
    ]
    blocked: dict[str, list[str]] = {}
    for question in questions:
        if question.get("story") and question.get("status") == "open":
            blocked.setdefault(question["story"], []).append(question["id"])

    with TemporaryDirectory(prefix="drydock-speckit-refit-") as work:
        staging = Path(work)
        blueprint = staging / "blueprint"
        (blueprint / COMPANION_DIR).mkdir(parents=True)
        for owner in previous.owners:
            (staging / owner.path).write_bytes(captured[owner.path])
        staged_manifest = staging / manifest.name
        staged_manifest.write_bytes(captured[manifest.name])
        plan = parse_build_plan(staged_manifest)
        reset_ids = cascade_reset_from_ids(plan, changed)
        reset_paths = {owner.path for owner in previous.owners if owner.node in reset_ids}
        batch_set_block_fields(
            staged_manifest,
            {block_id: {"state": "pending", "finding": None} for block_id in reset_ids},
        )
        set_applied_specs(
            staged_manifest,
            {
                path: stamp
                for path, stamp in plan.applied_specs.items()
                if stamp.applied_by not in reset_ids and f"blueprint/{path}" not in reset_paths
            },
        )
        parse_build_plan(staged_manifest)

        for owner in previous.owners:
            if owner.node not in reset_ids:
                owners.append(owner)
                continue
            node = by_node[owner.node]
            path = staging / owner.path
            if owner.node in changed:
                path, defects = author_acceptance(
                    target_dir.name,
                    tree,
                    node,
                    blueprint,
                    ledger=index["ledger"].get(node.feature, {}),
                    database_text=None,
                    runner=run,
                    llm_provider=llm_provider,
                    model=model,
                    log_dir=log_dir,
                    on_text=on_text,
                )
                if defects:
                    raise SpecificationError(
                        f"Spec Kit story {owner.node} could not author acceptance: "
                        + "; ".join(defects)
                    )
            data = owner_bytes(path.read_bytes(), owner.identity, source_id)
            path.write_bytes(data)
            revised = replace(
                owner,
                revision=owner.revision + 1,
                fingerprint=fingerprints[owner.node],
                artifact=authored_sha256(data),
            )
            owners.append(revised)
            writes[owner.path] = plan_write(owner.path, data)
            events.append(owner_event(operation_id, len(events), revised, data))
            revisions.append((owner.path, revised.revision))

        revision = SourceRevision(source_id, shared, tuple(owners))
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
            "digests": dict(sorted(tree.digests.items())),
            BINDING_REVISION: revision.payload(),
            "obligations": rows,
        })
        writes[INDEX_FILENAME] = plan_write(
            INDEX_FILENAME, (json.dumps(index, indent=2) + "\n").encode()
        )
        writes[COVERAGE_FILENAME] = plan_write(
            COVERAGE_FILENAME, render_coverage(rows, nodes, questions, {}).encode()
        )
        writes[manifest.name] = plan_write(manifest.name, staged_manifest.read_bytes())
        for path, data in captured.items():
            if (target_dir / path).read_bytes() != data:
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
        resets=[RefitReset(INDEX_FILENAME, False, reset_ids)],
        revisions=revisions,
    )
