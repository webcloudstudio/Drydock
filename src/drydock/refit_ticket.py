"""REFIT tickets: ordered, per-Blueprint change nodes appended to the Manifest.

A REFIT ticket is ``blueprint/<Blueprint-stem>_refit_<NNN>.md``. The filename is the whole
identity: the stem names the one Blueprint it amends, and the number fixes its order and its
parent (``NNN - 1``, or the Blueprint itself for ``001``). The filename is a label; persistent
identity lives in ``drydock_*`` metadata and Specification Lineage records. Whether a later
requirement retires an earlier criterion is decided per criterion, never by ticket order alone.

``intake_ticket`` is the canonical writer. It commits the ticket and its records through a
journaled transaction, verifies criteria from the committed revision, and appends the Manifest
story only for a READY_TO_BUILD ticket. It never builds; ``drydock build`` is the only apply step.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING

from drydock.errors import SpecificationError
from drydock.manifest import DrydockManifest, ManifestNode
from drydock.refit_records import (
    PROPOSED,
    READY_TO_BUILD,
    authored_bytes,
    sha256_bytes,
)
from drydock.refit_transaction import (
    Operation,
    RefitEnv,
    execute,
    incomplete_operations,
    load_operations,
    planned_write,
    recover_operations,
    target_lock,
)

if TYPE_CHECKING:
    from drydock.acceptance import ProgrammaticAcceptance

REFIT_SEPARATOR = "_refit_"
_REFIT_RE = re.compile(r"^(?P<stem>.+)_refit_(?P<number>\d{3,})\.md$")
_H1_RE = re.compile(r"^#\s+(.+?)\s*$", re.MULTILINE)
#: Fields a ticket story inherits from the Blueprint's own story, so the build places it in the
#: same stack and taxonomy the Blueprint was built with.
AWAITING_REASON = "revision awaiting verification"
_INHERITED_FIELDS = ("type", "kind", "stack", "stack_mode", "rules")


@dataclass(frozen=True)
class AddedTicket:
    path: Path
    story_id: str
    depends: tuple[str, ...]


@dataclass(frozen=True)
class IntakeResult:
    """What one ``refit add`` established. ``result`` is created or unchanged."""

    path: Path
    ticket_id: str
    request_id: str
    core_id: str
    revision: int
    readiness: str
    result: str
    reason: str = ""
    story_id: str | None = None


def ticket_filename(stem: str, number: int) -> str:
    return f"{stem}{REFIT_SEPARATOR}{number:03d}.md"


def parse_ticket_name(name: str) -> tuple[str, int] | None:
    """``(Blueprint stem, number)`` for a REFIT ticket filename, else ``None``."""
    match = _REFIT_RE.match(name)
    if match is None:
        return None
    return match.group("stem"), int(match.group("number"))


def ticket_chain(blueprint_dir: Path, stem: str) -> list[Path]:
    """The Blueprint's REFIT tickets in application order."""
    chain = []
    for path in blueprint_dir.glob(f"{stem}{REFIT_SEPARATOR}*.md"):
        parsed = parse_ticket_name(path.name)
        if parsed is not None and parsed[0] == stem:
            chain.append((parsed[1], path))
    return [path for _, path in sorted(chain)]


def _resolve_blueprint(blueprint_dir: Path, blueprint: str) -> str:
    name = blueprint if blueprint.endswith(".md") else f"{blueprint}.md"
    if Path(name).name != name:
        raise SpecificationError(f"Blueprint must be a file name in blueprint/: {blueprint}")
    if parse_ticket_name(name) is not None or name.endswith("_compact.md"):
        raise SpecificationError(f"Not an authored Blueprint: {name}")
    if not (blueprint_dir / name).is_file():
        raise SpecificationError(f"Blueprint not found: blueprint/{name}")
    return name


def _story_ids_implementing(manifest: DrydockManifest, filename: str) -> list[ManifestNode]:
    return [
        node
        for node in manifest.blocks
        if node.block_type == "story" and filename in _as_tuple(node.fields.get("implements"))
    ]


def _as_tuple(value: object) -> tuple[str, ...]:
    if value is None or value == "":
        return ()
    if isinstance(value, tuple):
        return value
    return tuple(part.strip() for part in str(value).split(",") if part.strip())


def _split_title(text: str, stem: str, number: int) -> tuple[str, str]:
    """The body's leading H1 becomes the ticket title, so the ticket carries one H1."""
    body = text.strip()
    match = _H1_RE.match(body)
    if match is None:
        return f"Refit {stem} {number:03d}", body
    return match.group(1), body[match.end() :].strip()


def _render_ticket(
    blueprint: str, stem: str, number: int, previous: str | None, title: str, body: str
) -> str:
    amended = f"`{blueprint}`" + (f" and `{previous}`" if previous else "")
    lines = [
        f"# REFIT: {stem} {number:03d} — {title}",
        "",
        "| Field | Value |",
        "|-------|-------|",
        f"| Blueprint | {blueprint} |",
        f"| Parent | {previous or blueprint} |",
        "",
        f"This ticket amends {amended}.",
        "",
        body.strip(),
        "",
    ]
    return "\n".join(lines)


def _reference_dependencies(target_dir: Path, text: str) -> tuple[str, ...]:
    """Explicit ticket references add prerequisites; shared request identity adds none."""
    from drydock.refit_routing import header_values
    from drydock.specification_lineage import Registry

    names = header_values(text, "Depends On")
    if not names:
        return ()
    registry = Registry.load(target_dir)
    manifest = DrydockManifest.load(target_dir / "MANIFEST.md", compatibility=True)
    dependencies = []
    for reference in names:
        path = registry.paths.get(reference, reference)
        filename = path.removeprefix("blueprint/")
        owners = _story_ids_implementing(manifest, filename)
        if not owners:
            raise SpecificationError(
                f"Refit reference has no executable Manifest story: {reference}"
            )
        dependencies.extend(node.block_id for node in owners)
    return tuple(dict.fromkeys(dependencies))


def _append_story(
    target_dir: Path, blueprint: str, filename: str, title: str, *, today: str | None = None
) -> tuple[str, tuple[str, ...]]:
    """Append a ticket's pending story once, restoring the Manifest if optimization fails."""
    manifest_path = target_dir / "MANIFEST.md"
    blueprint_dir = target_dir / "blueprint"
    stem = blueprint[: -len(".md")]
    number = parse_ticket_name(filename)[1]  # type: ignore[index]
    story_id = f"{stem.lower()}-refit-{number:03d}"
    manifest = DrydockManifest.load(manifest_path, compatibility=True)
    if story_id in manifest.by_id():
        return story_id, tuple(manifest.by_id()[story_id].fields.get("depends", ()) or ())
    before = manifest_path.read_text(encoding="utf-8")
    owners = _story_ids_implementing(manifest, blueprint)
    if not owners:
        raise SpecificationError(f"No Manifest story implements {blueprint}")
    # A PROPOSED ticket has no story, so the chain continues from the nearest ticket that does.
    earlier = [
        path
        for path in ticket_chain(blueprint_dir, stem)
        if parse_ticket_name(path.name)[1] < number  # type: ignore[index]
        and _story_ids_implementing(manifest, path.name)
    ]
    # Unbuilt earlier tickets share this ticket's Build Step (ordinal keeps their order), so
    # contradictory AC queued together cannot pass one at a time and supersede each other.
    # Only built work is a dependency gate.
    chain = list(earlier)
    siblings = []

    def unstarted(path: Path) -> bool:
        blocks = {node.block for node in _story_ids_implementing(manifest, path.name)}
        return all(
            node.state == "pending"
            for node in manifest.blocks
            if node.block_type == "story" and node.block in blocks
        )

    while earlier and unstarted(earlier[-1]):
        siblings.extend(_story_ids_implementing(manifest, earlier.pop().name))
    parents = _story_ids_implementing(manifest, earlier[-1].name) if earlier else owners
    references = _reference_dependencies(
        target_dir, (blueprint_dir / filename).read_text(encoding="utf-8")
    )
    depends = tuple(dict.fromkeys([*(node.block_id for node in parents), *references]))
    template = owners[-1]
    stories = [node for node in manifest.blocks if node.block_type == "story"]
    phase = max([node.phase for node in parents] + [1])
    block = (
        min(node.block for node in siblings)
        if siblings
        else max([node.block for node in stories], default=0) + 1
    )
    context = tuple(
        dict.fromkeys([
            *_as_tuple(template.fields.get("context")),
            blueprint,
            *(p.name for p in chain),
        ])
    )
    inherited = {key: template.fields[key] for key in _INHERITED_FIELDS if template.fields.get(key)}
    ticket_text = (blueprint_dir / filename).read_text(encoding="utf-8")
    # A ticket that carries executable AC blocks is held to them, as its Blueprint's story is.
    acceptance = {"acceptance": "yes"} if "=== AC " in ticket_text else {}
    manifest.add(
        DrydockManifest.create_node(
            "story",
            story_id,
            title,
            number=max((node.number for node in manifest.blocks), default=0) + 1,
            state="pending",
            depends=depends,
            summary=title,
            created=today or date.today().isoformat(),
            **inherited,
            phase=str(phase),
            block=str(block),
            implements=(filename,),
            context=context,
            **acceptance,
            instructions=f"Implement {filename}. It amends {blueprint} and its earlier tickets.",
        )
    )
    manifest.set_metadata(
        blocks=str(
            len({node.block for node in manifest.blocks if node.block_type == "story"} - {0})
        )
    )
    try:
        manifest.save()
        from drydock.manifest_edit import optimize_build_blocks

        optimize_build_blocks(manifest_path, pending_only=True)
    except Exception:
        manifest_path.write_text(before, encoding="utf-8", newline="\n")
        raise
    return story_id, depends


def _prepare(target_dir: Path, blueprint: str, text: str) -> tuple[str, str, str, str]:
    """Validate intake and return (Blueprint name, ticket filename, title, rendered ticket)."""
    blueprint_dir = target_dir / "blueprint"
    manifest_path = target_dir / "MANIFEST.md"
    if not text.strip():
        raise SpecificationError("REFIT ticket text is empty")
    if not manifest_path.is_file():
        raise SpecificationError(
            f"No MANIFEST.md for {target_dir.name}; plan the Target before refitting it.\n"
            f"  Run: drydock plan {target_dir.name}"
        )
    _reference_dependencies(target_dir, text)
    blueprint = _resolve_blueprint(blueprint_dir, blueprint)
    stem = blueprint[: -len(".md")]
    manifest = DrydockManifest.load(manifest_path, compatibility=True)
    if not _story_ids_implementing(manifest, blueprint):
        raise SpecificationError(f"No Manifest story implements {blueprint}")
    chain = ticket_chain(blueprint_dir, stem)
    number = (parse_ticket_name(chain[-1].name)[1] + 1) if chain else 1  # type: ignore[index]
    previous = chain[-1].name if chain else None
    title, body = _split_title(text, stem, number)
    filename = ticket_filename(stem, number)
    return (
        blueprint,
        filename,
        title,
        _render_ticket(blueprint, stem, number, previous, title, body),
    )


def add_ticket(
    target_dir: Path, blueprint: str, text: str, *, today: str | None = None
) -> AddedTicket:
    """Write the next ticket and its story with no versioning; ``intake_ticket`` is the command."""
    blueprint, filename, title, rendered = _prepare(target_dir, blueprint, text)
    ticket_path = target_dir / "blueprint" / filename
    ticket_path.write_text(rendered, encoding="utf-8", newline="\n")
    try:
        story_id, depends = _append_story(target_dir, blueprint, filename, title, today=today)
    except Exception:
        ticket_path.unlink(missing_ok=True)
        raise
    return AddedTicket(path=ticket_path, story_id=story_id, depends=depends)


def apply_operation_effects(target_dir: Path, operation: Operation) -> None:
    """Apply an operation's Manifest effect; repeat application is a no-op."""
    story = operation.payload.get("story")
    if story:
        _append_story(target_dir, story["blueprint"], story["filename"], story["title"])


def _default_verifier(check: ProgrammaticAcceptance, target_dir: Path) -> str | None:
    """Classify one criterion with the existing empty-tree baseline; ``None`` is ambiguous."""
    from drydock.acceptance_status import classify_baseline, observe_empty_baseline

    observations = observe_empty_baseline(
        (check,), target_dir=target_dir, blueprint_dir=target_dir / "blueprint"
    )
    if not observations:
        return None
    status = classify_baseline(observations[0], check)
    return status.status if status else None


def _split_sibling_with_criteria(path: Path) -> Path | None:
    """The split sibling of ``path`` from the same request that carries acceptance blocks."""
    from drydock.normalized_ticket import parse_normalized_ticket
    from drydock.specification_lineage import parse_criteria

    own = parse_normalized_ticket(path)
    ref = own.drydock_fields.get("drydock_source_ref", "") if own else ""
    if "@" not in ref:
        return None
    prefix = ref.split("@", 1)[0]
    for other in sorted(path.parent.glob("TICKET-*.md")):
        if other == path:
            continue
        normalized = parse_normalized_ticket(other)
        other_ref = normalized.drydock_fields.get("drydock_source_ref", "") if normalized else ""
        if other_ref.split("@", 1)[0] != prefix or "@" not in other_ref:
            continue
        text = authored_bytes(other.read_bytes()).decode("utf-8")
        try:
            if parse_criteria(text, source=other.name):
                return other
        except ValueError:
            continue
    return None


def verify_ticket(
    path: Path, target_dir: Path, env: RefitEnv, *, criterion_events: list | None = None
) -> tuple[str, str]:
    """Return a ticket's readiness and reason; only a verified usable criterion set is READY."""
    from drydock.acceptance_status import (
        EXCLUDED_STATUSES,
        STATUS_VALID,
        code_digest,
        read_acceptance_status,
    )
    from drydock.criterion_history import (
        freeze_verification_environment,
        reduce_criteria,
        verification_environment,
    )
    from drydock.proof_integrity import analyze_proof
    from drydock.refit_records import CRITERIA_FILE, read_records
    from drydock.specification_lineage import Registry, criterion_digest, parse_criteria

    registry = Registry.load(target_dir)
    identity = registry.id_at_path(path.relative_to(target_dir).as_posix())
    revision = registry.latest(identity) if identity else None
    history = reduce_criteria(read_records(target_dir / "refit" / CRITERIA_FILE))
    environment_commit = freeze_verification_environment(target_dir)
    environment = verification_environment(target_dir)
    references = {item["local_id"]: item for item in revision["criteria"]} if revision else {}

    text = authored_bytes(path.read_bytes()).decode("utf-8")
    try:
        checks = parse_criteria(text, source=path.name)
    except ValueError as exc:
        return PROPOSED, f"malformed acceptance criteria: {exc}"
    from drydock.database_changeset import declares_tables, is_change_set, parse_change_set

    if is_change_set(path) and declares_tables(target_dir / "blueprint"):
        # A change set is complete before Verify (RS-16): its SQL, written by Refit's change set
        # step, and its own store criterion. A sibling's behavior AC cannot prove a migration.
        try:
            parse_change_set(text, name=path.name)
        except SpecificationError as exc:
            return PROPOSED, f"change set not written: {exc}"
        if not checks:
            return PROPOSED, "a DATABASE change set needs its own store acceptance criterion"
    if not checks:
        sibling = _split_sibling_with_criteria(path)
        if sibling is None:
            return PROPOSED, "no acceptance criteria"
        # A split owner with no AC block of its own (DATABASE.md under a schema change) is proved
        # by the sibling whose AC exercises it; both share that verdict (RS-10).
        state, reason = verify_ticket(sibling, target_dir, env)
        return state, f"acceptance carried by split sibling {sibling.name}: {reason}"
    recorded = read_acceptance_status(target_dir / "evidence")
    verifier = env.verifier or _default_verifier
    for check in checks:
        integrity = analyze_proof(check.code)
        if not integrity.ok:
            return PROPOSED, f"{check.check_id} cannot fail: {'; '.join(integrity.reasons)}"
        reference = references.get(check.check_id)
        digest = criterion_digest(check)
        key = (reference["criterion_id"], digest, environment) if reference else None
        verified = history.verification.get(key) if key else None
        terminal = next(
            (
                row
                for history_key, row in history.verification.items()
                if key and history_key[:2] == key[:2] and row["status"] == "UNFIXABLE"
            ),
            None,
        )
        if terminal is not None:
            return PROPOSED, f"{check.check_id} is UNFIXABLE"
        if verified and verified["status"] == STATUS_VALID:
            continue
        status = recorded.get(check.check_id)
        prior = registry.revisions.get(identity, ())[:-1] if identity else ()
        revised = any(
            item["local_id"] == check.check_id and item["revision_sha256"] != digest
            for row in prior
            for item in row["criteria"]
        )
        verdict = None
        if not revised and status is not None and status.code_sha256 == code_digest(check.code):
            if status.status in EXCLUDED_STATUSES:
                verdict = status.status
        if verdict is None:
            verdict = verifier(check, target_dir)
        if reference and criterion_events is not None:
            criterion_events.append({
                "file": CRITERIA_FILE,
                "record": {
                    "schema_version": 1,
                    "event": "criterion",
                    "event_id": env.new_id(),
                    "kind": "verification",
                    "criterion_id": reference["criterion_id"],
                    "revision_sha256": digest,
                    "blueprint_id": identity,
                    "specification_revision": revision["revision"],
                    "environment_sha256": environment,
                    "recorded_at": env.clock(),
                    "status": verdict or "ERROR",
                    "source_commit": revision["source_commit"],
                    "environment_commit": environment_commit,
                },
            })
        if verdict != STATUS_VALID:
            return PROPOSED, f"{check.check_id} is not verified usable: {verdict or 'ambiguous'}"
    return READY_TO_BUILD, "criteria verified"


def _ticket_title(path: Path) -> str:
    text = authored_bytes(path.read_bytes()).decode("utf-8")
    match = _H1_RE.search(text)
    heading = match.group(1) if match else path.stem
    return heading.split(" — ", 1)[1] if " — " in heading else heading


def refresh_readiness(
    target_dir: Path, env: RefitEnv, *, retry_payload: dict[str, str] | None = None
) -> dict[str, str]:
    """Verify every committed PROPOSED ticket; READY tickets gain their story. Returns reasons."""
    from drydock.specification_lineage import DERIVED_SOURCE_KINDS, Registry, _spec_event

    registry = Registry.load(target_dir)
    reasons: dict[str, str] = {}
    for request in registry.requests:
        ticket_id = request["ticket_id"]
        if ticket_id in registry.integrated or request["source_kind"] in DERIVED_SOURCE_KINDS:
            continue
        current = registry.readiness.get(ticket_id, {})
        path = target_dir / registry.paths[ticket_id]
        if not path.is_file():
            reasons[ticket_id] = "ticket file is missing"
            continue
        criterion_events: list = []
        state, reason = verify_ticket(path, target_dir, env, criterion_events=criterion_events)
        reasons[ticket_id] = reason
        if (
            current.get("state") == state
            and current.get("reason") == reason
            and not criterion_events
        ):
            continue
        operation_id = env.new_id()
        payload: dict[str, object] = dict(retry_payload or {})
        parsed = parse_ticket_name(path.name)
        if parsed is not None and state == READY_TO_BUILD:
            payload["story"] = {
                "blueprint": f"{parsed[0]}.md",
                "filename": path.name,
                "title": _ticket_title(path),
            }
            payload["evidence_paths"] = ["MANIFEST.md"]
        execute(
            target_dir,
            Operation(
                operation_id=operation_id,
                kind="readiness",
                events=[
                    *criterion_events,
                    _spec_event(
                        operation_id,
                        0,
                        event="readiness",
                        blueprint_id=ticket_id,
                        revision=registry.latest(ticket_id)["revision"],  # type: ignore[index]
                        state=state,
                        reason=reason,
                    ),
                ],
                payload=payload,
                message=f"Record {path.name} readiness {state}",
            ),
            env,
        )
    return reasons


def _intake_result(target_dir: Path, ticket_id: str, result: str, reason: str = "") -> IntakeResult:
    from drydock.specification_lineage import Registry

    registry = Registry.load(target_dir)
    request = registry.request_for_ticket(ticket_id)
    latest = registry.latest(ticket_id)
    if request is None or latest is None:
        raise SpecificationError(f"Ticket {ticket_id} has no committed records")
    path = target_dir / registry.paths[ticket_id]
    parsed = parse_ticket_name(path.name)
    story_id = f"{parsed[0].lower()}-refit-{parsed[1]:03d}" if parsed else None
    readiness = registry.readiness.get(ticket_id, {})
    return IntakeResult(
        path=path,
        ticket_id=ticket_id,
        request_id=request["request_id"],
        core_id=request["core_id"],
        revision=latest["revision"],
        readiness=readiness.get("state", PROPOSED),
        result=result,
        reason=reason or readiness.get("reason", ""),
        story_id=story_id if readiness.get("state") == READY_TO_BUILD else None,
    )


def _unverified_intake(
    target_dir: Path, blueprint: str, payload_sha: str, request_id: str | None
) -> str | None:
    """Find a same-payload intake interrupted after its commit, before any verification ran."""
    from drydock.specification_lineage import Registry

    registry = Registry.load(target_dir)
    for operation in load_operations(target_dir):
        payload = operation.payload
        if (
            operation.kind == "intake"
            and payload.get("payload_sha256") == payload_sha
            and payload.get("blueprint") == Path(blueprint).name.removesuffix(".md")
            and request_id in {None, payload.get("request_id")}
            and registry.readiness.get(payload["ticket_id"], {}).get("reason") == AWAITING_REASON
        ):
            return payload["ticket_id"]
    return None


def intake_ticket(
    target_dir: Path,
    blueprint: str,
    text: str,
    *,
    request_id: str | None = None,
    env: RefitEnv | None = None,
) -> IntakeResult:
    """Canonical ticket intake: journal, commit, record, verify, then schedule when READY."""
    from drydock.refit_records import stamp_identity
    from drydock.specification_lineage import (
        Registry,
        _request_event,
        _spec_event,
        revision_fields,
        sync_registry,
    )
    from drydock.target_git import commit_target, is_repo, setup_target

    env = env or RefitEnv()
    if not is_repo(target_dir):
        setup_target(target_dir)
        commit_target(target_dir, "Initialize project workspace", quiet=True)
    payload_sha = sha256_bytes(text.strip().encode("utf-8"))
    with target_lock(target_dir):
        retried = next(
            (
                op.payload["ticket_id"]
                for op in incomplete_operations(target_dir)
                if op.payload.get("payload_sha256") == payload_sha
                and op.payload.get("blueprint") == Path(blueprint).name.removesuffix(".md")
                and (request_id is None or op.payload.get("request_id") == request_id)
            ),
            None,
        )
        recover_operations(target_dir, env)
        retried = retried or _unverified_intake(target_dir, blueprint, payload_sha, request_id)
        name = f"{blueprint.removesuffix('.md')}.md"
        synced = sync_registry(target_dir, env)
        if name in synced.refused:
            raise SpecificationError(synced.refused[name])
        if retried is not None:
            refresh_readiness(target_dir, env)
            return _intake_result(target_dir, retried, "unchanged")
        registry = Registry.load(target_dir)
        core_file = target_dir / "blueprint" / name
        blueprint_name, filename, _title, rendered = _prepare(target_dir, blueprint, text)
        core_path = f"blueprint/{blueprint_name}"
        core_id = registry.id_at_path(core_path)
        if core_id is None:
            raise SpecificationError(f"Blueprint ownership is unresolved: {core_file.name}")
        earlier = None
        if request_id is not None:
            matching = [r for r in registry.requests if r["request_id"] == request_id]
            existing = next((r for r in matching if r["core_id"] == core_id), None)
            if existing is not None:
                if existing["payload_sha256"] != payload_sha:
                    raise SpecificationError(
                        f"Request {request_id} already holds different text for {blueprint_name}. "
                        "A changed request needs a new request ID."
                    )
                return _intake_result(target_dir, existing["ticket_id"], "unchanged")
            earlier = matching[0] if matching else None
        request_id = request_id or env.new_id()
        ticket_id = env.new_id()
        operation_id = env.new_id()
        stamped = stamp_identity(
            rendered.encode("utf-8"),
            {
                "drydock_blueprint_id": ticket_id,
                "drydock_core_id": core_id,
                "drydock_request_id": request_id,
            },
        )
        rel_path = f"blueprint/{filename}"
        revision = revision_fields(
            blueprint_id=ticket_id,
            core_id=core_id,
            role="ticket",
            revision=1,
            parent_revision=None,
            rel_path=rel_path,
            data=stamped,
            request_id=request_id,
        )
        execute(
            target_dir,
            Operation(
                operation_id=operation_id,
                kind="intake",
                writes={rel_path: planned_write(target_dir, rel_path, stamped)},
                events=[
                    _request_event(
                        operation_id,
                        0,
                        request_id=request_id,
                        ticket_id=ticket_id,
                        core_id=core_id,
                        ordinal=registry.next_ordinal(core_id),
                        received_at=earlier["received_at"] if earlier else env.clock(),
                        payload_sha256=payload_sha,
                        text=text,
                        source_kind="refit-add",
                        source_ref=rel_path,
                    ),
                    _spec_event(operation_id, 1, **revision),
                    _spec_event(
                        operation_id,
                        2,
                        event="readiness",
                        blueprint_id=ticket_id,
                        revision=1,
                        state=PROPOSED,
                        reason=AWAITING_REASON,
                    ),
                ],
                payload={
                    "blueprint": blueprint_name.removesuffix(".md"),
                    "payload_sha256": payload_sha,
                    "request_id": request_id,
                    "ticket_id": ticket_id,
                },
                message=f"Add {filename}",
            ),
            env,
        )
        reasons = refresh_readiness(
            target_dir,
            env,
            retry_payload={
                "blueprint": blueprint_name.removesuffix(".md"),
                "payload_sha256": payload_sha,
                "request_id": request_id,
                "ticket_id": ticket_id,
            },
        )
        return _intake_result(target_dir, ticket_id, "created", reasons.get(ticket_id, ""))


__all__ = [
    "AddedTicket",
    "IntakeResult",
    "add_ticket",
    "apply_operation_effects",
    "intake_ticket",
    "parse_ticket_name",
    "refresh_readiness",
    "ticket_chain",
    "ticket_filename",
    "verify_ticket",
]
