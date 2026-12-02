"""Explicit same-Core ticket roll-in; source transactions own all durable mutations."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from drydock.acceptance import AC_END_RE, AC_OPEN_RE
from drydock.errors import SpecificationError
from drydock.refit_records import authored_bytes, authored_sha256
from drydock.refit_transaction import (
    Operation,
    RefitEnv,
    execute,
    planned_write,
    recover_operations,
    target_lock,
)
from drydock.specification_lineage import Registry, _spec_event, parse_criteria, revision_fields


@dataclass(frozen=True)
class IntegrationResult:
    core_id: str
    revision: int
    tickets: tuple[str, ...]
    result: str
    direct_edit: bool = False


def _resolve(registry, label, role):
    matches = [
        identity
        for identity, path in registry.paths.items()
        if registry.latest(identity)["role"] == role
        and label
        in {identity, path, path.removeprefix("blueprint/"), Path(path).name, Path(path).stem}
    ]
    if len(matches) != 1:
        raise SpecificationError(f"Expected one {role} for {label!r}; found {len(matches)}")
    return matches[0]


def _rewrite_criteria(text, references, retired, *, transfer):
    """Keep prose verbatim and rename only criterion boundaries to prevent local-ID collisions."""
    checks = parse_criteria(text, source="integration")
    opens = list(AC_OPEN_RE.finditer(text))
    ends = list(AC_END_RE.finditer(text))
    if checks and len(opens) != len(checks):
        raise SpecificationError(
            "Integration requires delimited acceptance; convert legacy fenced criteria first"
        )
    refs = {row["local_id"]: row for row in references}
    edits = []
    carried = []
    for opener, closer, check in zip(opens, ends, checks, strict=True):
        reference = refs.get(check.check_id)
        if reference is None:
            raise SpecificationError(f"Missing committed criterion identity: {check.check_id}")
        if reference["criterion_id"] in retired:
            edits.append((opener.start(), closer.end(), ""))
            continue
        local_id = f"integrated-{reference['criterion_id']}" if transfer else check.check_id
        carried.append({**reference, "local_id": local_id})
        if transfer:
            edits.extend([
                (opener.start(), opener.end(), f"=== AC {local_id} ==="),
                (closer.start(), closer.end(), f"=== END AC {local_id} ==="),
            ])
    for start, end, replacement in sorted(edits, reverse=True):
        text = text[:start] + replacement + text[end:]
    return text, carried


_REASON_EXPLICIT = "explicit ticket integration"
_REASON_DIRECT_EDIT = "direct Core edit"


def _ticket_heading(registry, identity: str, ticket_path: str, integrated_at: str, reason: str):
    """Name the ticket and its timestamp, then tell the builder how to treat the section."""
    request = registry.request_for_ticket(identity) or {}
    created = request.get("received_at") or "unknown"
    how = "by a direct edit" if reason == _REASON_DIRECT_EDIT else "by explicit integration"
    return (
        f"## Integrated ticket {Path(ticket_path).stem} ({identity}, created {created})\n\n"
        f"> Integrated into this Blueprint {how} at {integrated_at}. Implement this change as part "
        "of this Blueprint. Its acceptance criteria are part of this Blueprint's acceptance.\n\n"
    )


def integrate_tickets(target_dir: Path, core: str, tickets, *, env: RefitEnv | None = None):
    """Integrate explicit revisions without changing any build's passing/applied state."""
    env = env or RefitEnv()
    if not tickets or len(set(tickets)) != len(tickets):
        raise SpecificationError("Select at least one distinct --ticket")
    with target_lock(target_dir):
        recover_operations(target_dir, env)
        return integrate_tickets_locked(target_dir, core, tickets, env=env)


def integrate_tickets_locked(
    target_dir: Path, core: str, tickets, *, env: RefitEnv, reason: str = _REASON_EXPLICIT
):
    """Integrate while the caller holds the Target lock (``drydock refit`` direct-edit roll-in)."""
    registry = Registry.load(target_dir)
    core_id = _resolve(registry, core, "core")
    selected = [_resolve(registry, label, "ticket") for label in tickets]
    if len(set(selected)) != len(selected):
        raise SpecificationError("Duplicate ticket selection")
    if any(registry.latest(identity)["core_id"] != core_id for identity in selected):
        raise SpecificationError("All selected tickets must belong to the same Core")
    deleted = [identity for identity in selected if identity in registry.integrated]
    if deleted:
        events = [
            registry.integrated[identity]
            for identity in selected
            if identity in registry.integrated
        ]
        if len(deleted) == len(selected) and len({row["operation_id"] for row in events}) == 1:
            return IntegrationResult(
                core_id, events[0]["core_revision"], tuple(selected), "unchanged"
            )
        raise SpecificationError("Selection mixes active and already integrated tickets")
    selected.sort(key=lambda identity: registry.request_for_ticket(identity)["ordinal"])
    prior = registry.latest(core_id)
    path = registry.paths[core_id]
    data = (target_dir / path).read_bytes()
    direct = authored_sha256(data) != prior["source_sha256"]
    fields = revision_fields(
        blueprint_id=core_id,
        core_id=core_id,
        role="core",
        revision=prior["revision"] + 1,
        parent_revision=prior["revision"],
        rel_path=path,
        data=data,
        request_id=None,
    )
    if fields["criteria_defect"]:
        raise SpecificationError(fields["criteria_defect"])
    previous = {row["local_id"]: row for row in prior["criteria"]}
    for row in fields["criteria"]:
        if row["local_id"] in previous:
            row.update({
                key: value
                for key, value in previous[row["local_id"]].items()
                if key not in {"local_id", "revision_sha256"}
            })
    from drydock.refit_conflicts import published_supersessions, retired_criteria
    from drydock.refit_governing import governing_versions

    versions = governing_versions(
        registry,
        applied={core_id: prior["revision"]},
        selected={identity: registry.latest(identity)["revision"] for identity in selected},
    )
    retired = set(prior.get("retired_criteria", ())) | retired_criteria(
        published_supersessions(target_dir), versions
    )
    text, carried = _rewrite_criteria(
        data.decode("utf-8"), fields["criteria"], retired, transfer=False
    )
    parents = dict(prior.get("integration_parents", {}))
    integrated_at = env.clock()
    ticket_writes = {}
    for identity in selected:
        row = registry.latest(identity)
        ticket_path = registry.paths[identity]
        ticket_data = (target_dir / ticket_path).read_bytes()
        if authored_sha256(ticket_data) != row["source_sha256"]:
            raise SpecificationError(
                f"Ticket {identity} has unrecorded edits; run drydock refit first"
            )
        ticket_writes[ticket_path] = planned_write(target_dir, ticket_path, ticket_data)
        if row.get("criteria_defect"):
            raise SpecificationError(row["criteria_defect"])
        body, transferred = _rewrite_criteria(
            authored_bytes(ticket_data).decode("utf-8"), row["criteria"], retired, transfer=True
        )
        # Ticket front matter is retained as a fenced reference, not a second Core header.
        body = re.sub(r"\A---\n(.*?)\n---\n", r"```yaml\n\1\n```\n", body, flags=re.DOTALL)
        heading = _ticket_heading(registry, identity, ticket_path, integrated_at, reason)
        text = text.rstrip() + "\n\n" + heading + body.rstrip() + "\n"
        for reference in transferred:
            reference["origin_blueprint_id"] = identity
        carried.extend(transferred)
        parents[identity] = row["revision"]
    post = text.encode("utf-8")
    operation_id = env.new_id()
    events = []
    if direct:
        # Record the exact direct edit as its own source revision before roll-in. This
        # pre-image is committed now, so the integration cannot erase its outstanding work.
        direct_operation_id = env.new_id()
        for key in ("integration_parents", "integration_base", "retired_criteria"):
            if key in prior:
                fields[key] = prior[key]
        fields["pure_integration"] = False
        execute(
            target_dir,
            Operation(
                operation_id=direct_operation_id,
                kind="integration-direct-edit",
                writes={path: planned_write(target_dir, path, data)},
                events=[_spec_event(direct_operation_id, 0, **fields)],
                message="Record direct Core edit before ticket integration",
            ),
            env,
        )
        prior = Registry.load(target_dir).latest(core_id)
    integrated = revision_fields(
        blueprint_id=core_id,
        core_id=core_id,
        role="core",
        revision=prior["revision"] + 1,
        parent_revision=prior["revision"],
        rel_path=path,
        data=post,
        request_id=None,
    )
    if integrated["criteria_defect"]:
        raise SpecificationError(integrated["criteria_defect"])
    if {(r["local_id"], r["revision_sha256"]) for r in integrated["criteria"]} != {
        (r["local_id"], r["revision_sha256"]) for r in carried
    }:
        raise SpecificationError("Integration changed criterion semantics")
    integrated.update(
        criteria=carried,
        pure_integration=True,
        integration_base=prior["revision"],
        integration_parents=parents,
        retired_criteria=sorted(retired),
    )
    events.append(_spec_event(operation_id, 0, **integrated))
    for identity in selected:
        events.append(
            _spec_event(
                operation_id,
                len(events),
                event="integrated",
                blueprint_id=identity,
                core_id=core_id,
                core_revision=integrated["revision"],
                revision=registry.latest(identity)["revision"],
                recorded_at=integrated_at,
                reason=reason,
                source_commit=None,
            )
        )
    # Drop stale source provenance only. Per-copy equivalence projects owed scheduler work.
    from drydock.build_plan import parse_build_plan, set_applied_specs

    manifest = target_dir / "MANIFEST.md"
    before = manifest.read_bytes()
    after = before
    plan = parse_build_plan(manifest)
    if path.removeprefix("blueprint/") in plan.applied_specs:
        with TemporaryDirectory(prefix="drydock-integration-") as directory:
            draft = Path(directory) / "MANIFEST.md"
            draft.write_bytes(before)
            set_applied_specs(
                draft,
                {
                    name: record
                    for name, record in plan.applied_specs.items()
                    if name != path.removeprefix("blueprint/")
                },
            )
            after = draft.read_bytes()
    writes = {**ticket_writes, path: planned_write(target_dir, path, post)}
    if before != after:
        writes["MANIFEST.md"] = planned_write(target_dir, "MANIFEST.md", after)
    execute(
        target_dir,
        Operation(
            operation_id=operation_id,
            kind="integration",
            writes=writes,
            events=events,
            message="Integrate selected Refit tickets",
        ),
        env,
    )
    return IntegrationResult(core_id, integrated["revision"], tuple(selected), "integrated", direct)
