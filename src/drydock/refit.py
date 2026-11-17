"""``drydock refit`` — reconcile Blueprint edits and optional change tickets into a build.

All owned inputs are committed and versioned first. A READY ``TICKET-NNN-{Name}.md`` is then
conformed by the model into Manifest story rows; a ticket without verified criteria stays PROPOSED
and receives no story. Independently, a direct Blueprint edit becomes a new Core revision, with no
synthetic ticket, and deterministic drift reconciliation resets its consumer blocks and transitive
dependents to ``pending``. ``DATABASE.md`` retains its operation-level invalidation policy. Tests
inject a fake runner instead of spending API credits.
"""

from __future__ import annotations

import contextlib
import hashlib
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Protocol

from drydock.artifact_blocks import RESERVED_BLOCK_NAMESPACE
from drydock.build_plan import (
    cascade_reset_from_ids,
    cascade_reset_ids,
    foundational_source,
    parse_build_plan,
    set_applied_specs,
    stale_applied_specs,
)
from drydock.change_ticket import parse_ticket_header
from drydock.database_contract import (
    changed_operation_contracts,
    changed_operation_ids_since,
    create_ticket_migration_records,
    parse_database_contract,
    parse_database_interface,
    parse_database_operation_fingerprints,
    staged_operation_ids,
    validate_database_interfaces,
)
from drydock.errors import SpecificationError
from drydock.llm import run_prompt
from drydock.manifest_edit import batch_set_block_fields
from drydock.normalized_ticket import (
    next_ticket_id,
    parse_normalized_ticket,
    render_normalized_ticket,
    set_normalized_ticket_status,
    split_front_matter,
    ticket_slug,
)
from drydock.prompt_assembly import (
    PromptAssembly,
    contextual_markdown_parts,
    lines_part,
    part,
    section_heading_part,
    system_preamble_part,
)
from drydock.prompts import load_prompt
from drydock.refit_records import READY_TO_BUILD, authored_sha256
from drydock.refit_routing import _route_matches, header_values, ownership_catalog
from drydock.refit_ticket import refresh_readiness
from drydock.refit_transaction import RefitEnv, recover_operations, target_lock
from drydock.specification_lineage import (
    DERIVED_SOURCE_KINDS,
    Registry,
    attached_refusal,
    pending_unready_stories,
    sync_registry,
)
from drydock.ticket_paths import import_ticket_inbox, managed_ticket_directory, ticket_reference

PROMPT_NAME = "refit"

# Reserves the nested ``=== AC <id> ===`` proof namespace out of the envelope grammar; see
# ``artifact_blocks``.
_BLOCK_RE = re.compile(
    rf"=== {RESERVED_BLOCK_NAMESPACE}(.+?) ===\n(.*?)\n=== END \1 ===", re.DOTALL
)
_BLOCK_START_RE = re.compile(r"^## \w[^:]*:\s+.+", re.MULTILINE)
_BLOCK_ID_RE = re.compile(r"^id:\s+(\S+)", re.MULTILINE)
_AMENDS_TABLE_RE = re.compile(r"\|\s*Amends\s*\|\s*([^|]+)\|")
_AMENDS_BARE_RE = re.compile(r"^Amends:\s*(\S+)", re.MULTILINE)
_DRYDOCK_AMENDS_RE = re.compile(r"^drydock_amends:\s*(\S+)", re.MULTILINE)
_DEPENDS_ON_RE = re.compile(r"\|\s*Depends On\s*\|\s*([^|]+)\|")
_BLUEPRINT_COMMENT_RE = re.compile(r"<!--\s*(?P<text>.*?)\s*-->", re.DOTALL)


class CompletedRun(Protocol):
    @property
    def ok(self) -> bool: ...

    text: str
    execution_id: str


RunnerFn = Callable[..., CompletedRun]
TextCallback = Callable[[str], None]


@dataclass(frozen=True)
class RefitItem:
    ticket: Path
    # "conformed" | "skipped-no-amends" | "failed" | "proposed"
    status: str
    execution_id: str | None = None
    error: str | None = None


@dataclass(frozen=True)
class RefitReset:
    """One drifted Blueprint file and the manifest blocks reset for its rebuild."""

    path: str
    foundational: bool
    reset_ids: tuple[str, ...]


@dataclass(frozen=True)
class RefitResult:
    target_dir: Path
    items: list[RefitItem]
    resets: list[RefitReset] = field(default_factory=list)
    drift_errors: list[str] = field(default_factory=list)
    #: Target-relative source path and new revision for each recorded authored change.
    revisions: list[tuple[str, int]] = field(default_factory=list)
    rolled_back: bool = False
    #: Directly edited Core path and the ticket files rolled into it (LOGICAL_DELETE).
    integrated: list[tuple[str, tuple[str, ...]]] = field(default_factory=list)

    def proposed(self) -> list[RefitItem]:
        return [i for i in self.items if i.status == "proposed"]

    def conformed(self) -> list[RefitItem]:
        return [i for i in self.items if i.status == "conformed"]

    def skipped(self) -> list[RefitItem]:
        return [i for i in self.items if i.status == "skipped-no-amends"]

    def failed(self) -> list[RefitItem]:
        return [i for i in self.items if i.status == "failed"]

    def exit_code(self) -> int:
        return 1 if self.failed() or self.drift_errors else 0


def _parse_amends(ticket_text: str) -> str | None:
    """Extract Amends field value from a ticket. Checks header table then bare line."""
    m = _DRYDOCK_AMENDS_RE.search(ticket_text)
    if m:
        return m.group(1).strip()
    m = _AMENDS_TABLE_RE.search(ticket_text)
    if m:
        return m.group(1).strip()
    m = _AMENDS_BARE_RE.search(ticket_text)
    if m:
        return m.group(1).strip()
    return None


_AC_BLOCK_RE = re.compile(r"(?ms)^=== AC (?P<id>\S+) ===$.*?^=== END AC (?P=id) ===$\n?")
_SCHEMA_CHANGE_RE = re.compile(
    r"\b(?:add|drop|remove|rename|alter|change|widen|narrow)\b[^.\n]{0,80}?"
    r"\b(?:columns?|tables?|index(?:es)?)\b",
    re.I,
)
_ROUTE_RE = re.compile(r"\b(GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)\s+(/[^\s`'\"<>),;:?]+)", re.I)


def _named_owners(text: str, catalog: dict) -> set[str] | None:
    """Owners a text names by Core, interface or route; ``None`` when a route is ambiguous."""
    matches: set[str] = set()
    for row in catalog.values():
        name = Path(row["path"]).name
        stem = Path(name).stem
        if re.search(rf"(?<![\w-]){re.escape(stem)}(?:\.md)?(?![\w-])", text, re.I):
            matches.add(name)
        for interface in row["provides"]:
            if re.match(r"^(?:GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)\s+", interface, re.I):
                continue
            if re.search(rf"(?<![\w-]){re.escape(interface)}(?![\w-])", text, re.I):
                matches.add(name)
    for method, path in _ROUTE_RE.findall(text):
        query = f"{method.upper()} {path.rstrip('.')}"
        owners = {
            Path(row["path"]).name
            for row in catalog.values()
            if any(_route_matches(query, value) for value in (*row["provides"], *row["routes"]))
        }
        if len(owners) != 1:
            return None
        matches.update(owners)
    return matches


def _resolve_source_owners(ticket_text: str, blueprint_dir: Path) -> list[str] | None:
    """Every committed owner a free-form request names; ``None`` when unknown or ambiguous."""
    front_matter = split_front_matter(ticket_text)
    explicit = front_matter.fields.get("amends") or _parse_amends(ticket_text)
    if explicit:
        return [explicit] if (blueprint_dir / explicit.split("#", 1)[0]).is_file() else None
    # Acceptance code can call dependent interfaces. Only the request prose selects its owners.
    prose = _AC_BLOCK_RE.sub("", ticket_text)
    catalog = ownership_catalog(blueprint_dir.parent)
    owners = _named_owners(prose, catalog)
    # A stored-schema change belongs to the DATABASE owner as well as the Core whose behavior
    # changes; no other block can alter generated schema or the managed store (RS-07).
    if owners is not None and _SCHEMA_CHANGE_RE.search(prose):
        if any(Path(row["path"]).name == "DATABASE.md" for row in catalog.values()):
            owners.add("DATABASE.md")
    return sorted(owners) if owners else None


def _match_source_ticket(ticket_path: Path, ticket_text: str, blueprint_dir: Path) -> str | None:
    """Resolve an inbox request to a single committed owner, never Blueprint word overlap."""
    owners = _resolve_source_owners(ticket_text, blueprint_dir)
    return owners[0] if owners and len(owners) == 1 else None


def _split_source_text(
    text: str, owners: list[str], blueprint_dir: Path
) -> dict[str, list[str]] | None:
    """Assign each acceptance block to the one owner it names; ``None`` when one is unassignable."""
    catalog = ownership_catalog(blueprint_dir.parent)
    assigned: dict[str, list[str]] = {owner: [] for owner in owners}
    for block in _AC_BLOCK_RE.finditer(text):
        named = _named_owners(block.group(0), catalog) or set()
        # Acceptance code usually calls a bare URL literal; match it by path among the owners.
        for literal in re.findall(r"[\"'](/[^\"'\s]*)", block.group(0)):
            named |= {
                Path(row["path"]).name
                for row in catalog.values()
                if any(
                    _route_matches(literal, value) for value in (*row["provides"], *row["routes"])
                )
            }
        candidates = named & set(owners)
        # Seeding through the store is a dependency; the AC proves the behavior owner (RS-09).
        if len(candidates) == 2 and "DATABASE.md" in candidates:
            candidates.discard("DATABASE.md")
        if len(candidates) != 1:
            return None
        assigned[next(iter(candidates))].append(block.group(0))
    return assigned


def _split_ticket_text(
    text: str, owner: str, blocks: list[str], siblings: list[tuple[str, str]], source: str
) -> str:
    """Full request prose, one owner's acceptance blocks and an explicit scope instruction."""
    prose = _AC_BLOCK_RE.sub("", text).rstrip()
    others = "; ".join(f"{ticket} ({amends})" for ticket, amends in siblings)
    scope = (
        f"## Split Scope\n\n"
        f"Request `{source}` names {len(siblings) + 1} owning Blueprints and is split into one "
        f"ticket per owner. This ticket implements only the part of the request owned by "
        f"`{owner}`; the full request prose is kept for context. Sibling tickets: {others}. "
        f"When a sibling is in the same build, the combined request is implemented across them; "
        f"do not implement a sibling's part here."
    )
    return "\n\n".join([prose, scope, *(block.rstrip() for block in blocks)]) + "\n"


def _database_ticket_fields(blueprint_dir: Path, amends: str, text: str) -> tuple[str, str | None]:
    """Classify a DATABASE ticket without exposing private schema detail to Features."""
    if amends.split("#", 1)[0] != "DATABASE.md":
        return "blueprint", None
    database = blueprint_dir / "DATABASE.md"
    if not database.is_file() or "## Access Patterns" not in database.read_text(encoding="utf-8"):
        return "database-private", None
    contract = parse_database_contract(database.read_text(encoding="utf-8"))
    matched = set(re.findall(r"\b[A-Z][A-Z0-9-]*-\d{3}\b", text)) & set(contract.by_id())
    if len(matched) == 1:
        pattern = contract.by_id()[next(iter(matched))]
        return "database-access-pattern", pattern.compatibility
    return "database-private", None


def _normalize_source_tickets(
    changes_dir: Path, blueprint_dir: Path
) -> tuple[list[RefitItem], list[str]]:
    """Create normalized tickets for raw files and retain unmatched source diagnostics."""
    if not changes_dir.is_dir():
        return [], []
    existing_refs = {
        normalized.drydock_fields["drydock_source_ref"]
        for path in changes_dir.glob("TICKET-*.md")
        if (normalized := parse_normalized_ticket(path)) is not None
    }
    items: list[RefitItem] = []
    errors: list[str] = []
    for path in sorted(p for p in changes_dir.glob("*.md") if p.is_file()):
        text = path.read_text(encoding="utf-8")
        if parse_normalized_ticket(path) is not None:
            continue
        source_ref = f"{path.name}#{hashlib.sha256(text.encode()).hexdigest()[:12]}"
        if source_ref in existing_refs:
            continue
        if any(ref.startswith(f"{source_ref}@") for ref in existing_refs):
            continue
        owners = _resolve_source_owners(text, blueprint_dir)
        assigned = _split_source_text(text, owners, blueprint_dir) if owners else None
        if not owners or (len(owners) > 1 and assigned is None):
            reason = (
                "cannot resolve a unique Blueprint from the ownership catalog"
                if not owners
                else "cannot assign each acceptance block to exactly one owning Blueprint"
            )
            error = f"{path.name}: {reason}"
            errors.append(error)
            items.append(RefitItem(ticket=path, status="failed", error=error))
            continue
        first = int(next_ticket_id(changes_dir).split("-")[1])
        ids = {owner: f"TICKET-{first + offset:03d}" for offset, owner in enumerate(owners)}
        rendered: list[tuple[Path, str]] = []
        try:
            for owner in owners:
                ticket_id = ids[owner]
                body, ref, slug = text, source_ref, path.stem
                if len(owners) > 1:
                    siblings = [(ids[o], o) for o in owners if o != owner]
                    body = _split_ticket_text(text, owner, assigned[owner], siblings, source_ref)
                    ref = f"{source_ref}@{owner}"
                    slug = f"{path.stem} {Path(owner).stem}"
                kind, compatibility = _database_ticket_fields(blueprint_dir, owner, body)
                rendered.append((
                    changes_dir / f"{ticket_id}-{ticket_slug(slug)}.md",
                    render_normalized_ticket(
                        path,
                        body,
                        ticket_id=ticket_id,
                        amends=owner,
                        kind=kind,
                        compatibility=compatibility,
                        source_ref=ref,
                    ),
                ))
        except SpecificationError as exc:
            error = f"{path.name}: {exc}"
            errors.append(error)
            items.append(RefitItem(ticket=path, status="failed", error=error))
            continue
        for destination, content in rendered:
            destination.write_text(content, encoding="utf-8", newline="\n")
            items.append(RefitItem(ticket=destination, status="conformed"))
    return items, errors


def _normalize_blueprint_comments(
    blueprint_dir: Path, changes_dir: Path
) -> tuple[list[RefitItem], set[str]]:
    """Turn ordinary Feature Blueprint HTML comments into one ticket each."""
    existing_refs = {
        normalized.drydock_fields["drydock_source_ref"]
        for path in changes_dir.glob("TICKET-*.md")
        if (normalized := parse_normalized_ticket(path)) is not None
    }
    items: list[RefitItem] = []
    commented: set[str] = set()
    for path in sorted(blueprint_dir.glob("FEATURE-*.md")):
        for match in _BLUEPRINT_COMMENT_RE.finditer(path.read_text(encoding="utf-8")):
            comment = match.group("text").strip()
            if not comment:
                continue
            source_ref = f"{path.name}#comment-{hashlib.sha256(comment.encode()).hexdigest()[:12]}"
            commented.add(path.name)
            if source_ref in existing_refs:
                continue
            ticket_id = next_ticket_id(changes_dir)
            destination = changes_dir / f"{ticket_id}-{ticket_slug(comment)}.md"
            source_text = f"# Blueprint comment: {path.name}\n\n{comment}\n"
            destination.write_text(
                render_normalized_ticket(
                    path,
                    source_text,
                    ticket_id=ticket_id,
                    amends=path.name,
                    source_ref=source_ref,
                    source_kind="blueprint-comment",
                ),
                encoding="utf-8",
                newline="\n",
            )
            items.append(RefitItem(ticket=destination, status="conformed"))
    return items, commented


def _record_database_migrations(
    manifest_path: Path, blueprint_dir: Path, rel_paths: Sequence[str]
) -> None:
    """Plan migration records for directly changed access patterns, with no synthetic ticket."""
    if "DATABASE.md" not in rel_paths or not manifest_path.is_file():
        return
    database = blueprint_dir / "DATABASE.md"
    if not database.is_file():
        return
    text = database.read_text(encoding="utf-8")
    if "## Access Patterns" not in text:
        return
    record = parse_build_plan(manifest_path).applied_specs.get("DATABASE.md")
    prior = parse_database_operation_fingerprints(record.database_operations) if record else {}
    changed = sorted(changed_operation_contracts(prior, text)) if prior else []
    if not changed:
        return
    patterns = parse_database_contract(text).by_id()
    create_ticket_migration_records(
        blueprint_dir,
        [
            "drydock_kind: database-access-pattern\n"
            f"drydock_compatibility: {patterns[item].compatibility if item in patterns else 'rebuild'}\n"
            f"drydock_amends: DATABASE.md#Access-Patterns/{item}\n"
            for item in changed
        ],
    )


def _attach_change_context(
    manifest_path: Path, changes_dir: Path, resets: Sequence[RefitReset]
) -> None:
    """Attach generated direct-edit and Blueprint-comment tickets to build context."""
    if not manifest_path.is_file() or not resets:
        return
    by_blueprint: dict[str, list[str]] = {}
    for path in changes_dir.glob("TICKET-*.md"):
        normalized = parse_normalized_ticket(path)
        if normalized and normalized.drydock_fields["drydock_source"] in {
            "blueprint-diff",
            "blueprint-comment",
        }:
            by_blueprint.setdefault(normalized.amends.split("#", 1)[0], []).append(
                ticket_reference(path, manifest_path.parent / "blueprint")
            )
    if not by_blueprint:
        return
    plan = parse_build_plan(manifest_path)
    by_id = plan.by_id()
    updates: dict[str, dict[str, str | None]] = {}
    for reset in resets:
        tickets = by_blueprint.get(reset.path)
        if not tickets:
            continue
        for block_id in reset.reset_ids:
            block = by_id.get(block_id)
            if block is None:
                continue
            current = tuple(block.fields.get("context", ()))
            additions = tuple(ticket for ticket in tickets if ticket not in current)
            if additions:
                updates[block_id] = {"context": ", ".join((*current, *additions))}
    if updates:
        batch_set_block_fields(manifest_path, updates)


def _parse_parent_depends(parent_text: str) -> list[str]:
    """Read the Depends On field from a parent spec header table."""
    m = _DEPENDS_ON_RE.search(parent_text)
    if not m:
        return []
    raw = m.group(1).strip()
    return [f.strip() for f in raw.split(",") if f.strip()]


def _resolve_ticket_deps(amends: str, blueprint_dir: Path) -> list[str]:
    """Return [parent_spec] + parent's Depends On list (deterministic, no LLM).

    If the parent spec is absent, returns [amends] only rather than failing.
    """
    parent_path = blueprint_dir / amends.split("#", 1)[0]
    if not parent_path.is_file():
        return [amends]
    parent_text = parent_path.read_text(encoding="utf-8")
    parent_deps = _parse_parent_depends(parent_text)
    return [amends] + [d for d in parent_deps if d != amends]


def _assemble_refit_prompt(
    body: str,
    *,
    ticket_filename: str,
    ticket_text: str,
    parent_filename: str,
    parent_text: str,
    resolved_deps: list[str],
    today: str,
    scope: str = "amending",
    declared_stories: Sequence[str] = (),
    ticket_path: str | None = None,
) -> PromptAssembly:
    """Build the per-ticket PromptAssembly: system preamble + job block + content + body.

    ``STORY_IDS`` is what keeps re-conforming idempotent. ``refit_target`` reprocesses every
    ticket in ``changes/`` on every run, including tickets a previous run already conformed. A
    source-authored ticket already owns named stories in the Manifest, so unless those ids are
    handed back to the model it will invent fresh ones and ``_patch_manifest`` will append
    duplicates instead of replacing in place.
    """
    ticket_path = ticket_path or f"changes/{ticket_filename}"
    deps_str = ", ".join(resolved_deps) if resolved_deps else "(none)"
    job_lines = [
        "## Refit job",
        "",
        f"- TICKET_PATH: {ticket_path}",
        f"- DATE: {today}",
        f"- AMENDS: {parent_filename}",
        f"- DEPENDS_ON: {deps_str}",
        f"- SCOPE: {scope}",
    ]
    if declared_stories:
        job_lines.append(f"- STORY_IDS: {', '.join(declared_stories)}")
    job_lines.append("")
    return PromptAssembly(
        parts=(
            system_preamble_part(),
            section_heading_part("# Input Context"),
            lines_part("Refit job", job_lines, kind="job"),
            *contextual_markdown_parts(
                ticket_path,
                ticket_text,
                filename=ticket_filename,
                role="change ticket",
            ),
            *contextual_markdown_parts(
                parent_filename,
                parent_text,
                filename=parent_filename,
                role="parent spec",
            ),
            section_heading_part("# Agent Task"),
            part("Prompt body", body + "\n\n", kind="prompt-body"),
        )
    )


def _parse_refit_output(
    text: str, ticket_filename: str, *, ticket_path: str | None = None
) -> tuple[str | None, str | None, str | None]:
    """Extract ticket content and MANIFEST_ROWS from LLM output.

    Returns (ticket_content, manifest_rows, error_message).
    error_message is set when REFIT_ERROR.txt is present or output is malformed.
    """
    blocks = {m.group(1): m.group(2).strip() for m in _BLOCK_RE.finditer(text)}

    if "REFIT_ERROR.txt" in blocks:
        return None, None, blocks["REFIT_ERROR.txt"]

    ticket_key = ticket_path or f"changes/{ticket_filename}"
    ticket_content = blocks.get(ticket_key)
    manifest_rows = blocks.get("MANIFEST_ROWS")

    if ticket_content is None and manifest_rows is None:
        return None, None, "LLM output contained no recognized artifact blocks"

    return ticket_content, manifest_rows, None


def _split_manifest_blocks(rows_text: str) -> list[str]:
    """Split MANIFEST_ROWS content into individual block strings."""
    parts = re.split(r"(?=^## )", rows_text.strip(), flags=re.MULTILINE)
    return [p for p in parts if p.strip() and p.lstrip().startswith("##")]


def _find_block_boundaries(text: str, block_id: str) -> tuple[int, int] | None:
    """Return (start, end) character offsets of the block with the given id, or None."""
    starts = [m.start() for m in _BLOCK_START_RE.finditer(text)]
    starts.append(len(text))

    for i, start in enumerate(starts[:-1]):
        end = starts[i + 1]
        block_text = text[start:end]
        id_match = _BLOCK_ID_RE.search(block_text)
        if id_match and id_match.group(1) == block_id:
            return start, end
    return None


def _schedule_model_row(
    graph, node, *, owners: Sequence, block: int, number: int, acceptance: bool
):
    """Rebuild one model-authored story with module-owned schedule fields.

    The model authors content. Type, phase and block describe the schedule, so a new story takes
    them from the Blueprint's owning story and an existing story keeps its own.
    """
    from drydock.manifest import DrydockManifest
    from drydock.refit_ticket import _INHERITED_FIELDS

    current = graph.by_id().get(node.block_id)
    template = current or owners[-1]
    inherited = {key: template.fields[key] for key in _INHERITED_FIELDS if template.fields.get(key)}
    owner_ids = [owner.block_id for owner in owners if owner.block_id != node.block_id]
    content = {
        key: value
        for key, value in node.fields.items()
        if key in {"summary", "created", "implements", "context", "instructions", "origin"}
    }
    return DrydockManifest.create_node(
        "story",
        node.block_id,
        node.name,
        number=current.number if current else number,
        state="pending",
        depends=tuple(dict.fromkeys([*owner_ids, *node.depends])),
        **inherited,
        phase=str(current.phase if current else max([owner.phase for owner in owners] + [1])),
        block=str(current.block if current else block),
        **({"acceptance": "yes"} if acceptance else {}),
        **content,
    )


_CHANGE_SET_SECTIONS = ("## Change Set", "## Contract Changes", "## Programmatic Acceptance")


def _markdown_section(text: str, heading: str) -> str:
    """One ``## `` section of ``text`` including its heading; fenced lines never end it."""
    lines = text.splitlines()
    start = next((i for i, line in enumerate(lines) if line.strip() == heading), None)
    if start is None:
        return ""
    out, fence = [lines[start]], ""
    for line in lines[start + 1 :]:
        stripped = line.lstrip()
        if stripped.startswith("```"):
            ticks = stripped[: len(stripped) - len(stripped.lstrip("`"))]
            if not fence:
                fence = ticks
            elif ticks == fence and stripped.strip() == ticks:
                fence = ""
        if not fence and re.match(r"^##\s", line) and line.strip() != heading:
            break
        out.append(line)
    return "\n".join(out).rstrip()


CHANGE_SET_PROMPT = "refit_change_set"


def _change_set_candidates(target_dir: Path, blueprint_dir: Path) -> list[Path]:
    """Pending, registered, unintegrated tickets amending a ``DATABASE.md`` that declares tables."""
    from drydock.database_changeset import declares_tables

    changes_dir = managed_ticket_directory(target_dir)
    if not changes_dir.is_dir() or not declares_tables(blueprint_dir):
        return []
    registry = Registry.load(target_dir)
    found: list[Path] = []
    for path in sorted(changes_dir.glob("TICKET-*.md")):
        normalized = parse_normalized_ticket(path)
        if (
            normalized is None
            or normalized.drydock_fields["drydock_source"] in DERIVED_SOURCE_KINDS
            or normalized.drydock_fields["drydock_status"] != "pending"
            or normalized.amends.split("#", 1)[0] != "DATABASE.md"
        ):
            continue
        ticket_id = registry.id_at_path(path.relative_to(target_dir).as_posix())
        if ticket_id is None or ticket_id in registry.integrated:
            continue
        found.append(path)
    return found


def _change_set_reply(text: str, *, name: str) -> tuple[str, str, str]:
    """``(sql, acceptance, defect)`` from a change set reply or an already-written ticket."""
    from drydock.database_changeset import parse_change_set
    from drydock.specification_lineage import parse_criteria

    try:
        sql = parse_change_set(text, name=name).sql
    except SpecificationError as exc:
        return "", "", str(exc)
    acceptance = _markdown_section(text, "## Programmatic Acceptance")
    acceptance = acceptance.removeprefix("## Programmatic Acceptance").strip()
    try:
        criteria = parse_criteria(acceptance, source=name)
    except ValueError as exc:
        return sql, acceptance, f"{name}: malformed acceptance criterion: {exc}"
    if not criteria:
        return (
            sql,
            acceptance,
            (
                f"{name}: a change set needs at least one `=== AC <label> ===` block under "
                "`## Programmatic Acceptance` that checks the store through `db_session`"
            ),
        )
    return sql, acceptance, ""


def _derived_change_set(
    target_dir: Path, blueprint_dir: Path, ticket: Path, sql: str, acceptance: str
) -> tuple[str, tuple[str, ...], str]:
    """``(ticket sections, changed Access Pattern ids, defect)`` for ``sql`` on this ticket.

    The contract is derived from the dry-run store delta, never written by a model, and the
    result is validated exactly as Build will apply it: baseline plus built change sets plus
    every earlier unbuilt change set, then this one.
    """
    from drydock.database_changeset import (
        ChangeSet,
        derive_contract_changes,
        effective_database,
        effective_text,
        is_change_set,
        parse_change_set,
        render_change_set,
        ticket_number,
        validate_change_set,
    )

    name = ticket.name
    manifest_path = target_dir / "MANIFEST.md"
    before, built, _pending = effective_database(blueprint_dir, manifest_path)
    built_names = {change.name for change in built}
    earlier: list[ChangeSet] = []
    for other in sorted(ticket.parent.glob("TICKET-*.md"), key=lambda p: ticket_number(p.name)):
        if ticket_number(other.name) >= ticket_number(name) or not is_change_set(other):
            continue
        reference = f"changes/{other.name}"
        if reference in built_names:
            continue
        try:
            earlier.append(parse_change_set(other.read_text(encoding="utf-8"), name=reference))
        except SpecificationError:
            continue
    try:
        base = effective_text(before, earlier)
        contract, changed = derive_contract_changes(base, sql, name=name)
    except SpecificationError as exc:
        return "", (), str(exc)
    defect = validate_change_set(base, [], ChangeSet(name, sql, contract))
    if defect:
        return "", (), defect
    return render_change_set(sql, contract, acceptance), changed, ""


def _author_change_sets(
    target_dir: Path,
    blueprint_dir: Path,
    *,
    run: RunnerFn,
    log_dir: Path | None,
    on_text: TextCallback | None,
    model: str | None,
    llm_provider: str | None,
) -> tuple[list[RefitItem], bool]:
    """Write step: give each pending ``DATABASE.md`` ticket its complete change set.

    Runs before Verify, so readiness is decided on the ticket as it will be built. A ticket
    already carrying SQL and acceptance only has its contract re-derived; otherwise the model
    writes the SQL and store acceptance (one retry, told the exact refusal). Returns failed
    items and whether any ticket was written.
    """
    items: list[RefitItem] = []
    wrote = False
    candidates = _change_set_candidates(target_dir, blueprint_dir)
    prompt = load_prompt(CHANGE_SET_PROMPT) if candidates else None
    for ticket in candidates:
        text = ticket.read_text(encoding="utf-8")
        sql, acceptance, defect = _change_set_reply(text, name=ticket.name)
        execution_id = None
        if defect:
            assert prompt is not None
            from drydock.database_changeset import effective_database

            database = effective_database(blueprint_dir, target_dir / "MANIFEST.md")[0]
            assembly = PromptAssembly(
                parts=(
                    system_preamble_part(),
                    section_heading_part("# Input Context"),
                    lines_part(
                        "Change set job",
                        [
                            "## Change set job",
                            "",
                            f"- TICKET_PATH: {ticket_reference(ticket, blueprint_dir)}",
                            "- AMENDS: DATABASE.md",
                            "",
                        ],
                        kind="job",
                    ),
                    *contextual_markdown_parts(
                        ticket_reference(ticket, blueprint_dir),
                        text,
                        filename=ticket.name,
                        role="change ticket",
                    ),
                    *contextual_markdown_parts(
                        "DATABASE.md",
                        database,
                        filename="DATABASE.md",
                        role="built DATABASE.md with built change sets applied",
                    ),
                    section_heading_part("# Agent Task"),
                    part("Prompt body", prompt.body + "\n\n", kind="prompt-body"),
                )
            )
            for attempt in (0, 1):
                result = run(
                    assembly.rendered_text,
                    blueprint_dir,
                    llm=llm_provider,
                    model=model or prompt.model,
                    command_name="refit",
                    parameters={"ticket": str(ticket), "step": "change-set"},
                    log_dir=log_dir,
                    target=target_dir.name,
                    on_text=on_text,
                    prompt_assembly=assembly,
                    show_text=False,
                )
                execution_id = result.execution_id
                if not result.ok or not result.text.strip():
                    defect = "empty output" if result.ok else "LLM execution failed"
                    break
                sql, acceptance, defect = _change_set_reply(result.text, name=ticket.name)
                if not defect:
                    sections, changed, defect = _derived_change_set(
                        target_dir, blueprint_dir, ticket, sql, acceptance
                    )
                if not defect or attempt:
                    break
                if on_text is not None:
                    on_text(f"  [retry] change set refused ({defect}); rerunning\n")
                assembly = PromptAssembly(
                    parts=(
                        *assembly.parts,
                        part(
                            "Change set retry",
                            "\n\nYour previous reply was refused: "
                            + defect
                            + ". Reply again with the same two sections, `## Change Set` and "
                            "`## Programmatic Acceptance`, correcting exactly what the refusal "
                            "names and keeping everything else.\n",
                            kind="challenge",
                        ),
                    )
                )
        else:
            sections, changed, defect = _derived_change_set(
                target_dir, blueprint_dir, ticket, sql, acceptance
            )
        if defect:
            items.append(
                RefitItem(ticket=ticket, status="failed", execution_id=execution_id, error=defect)
            )
            continue
        current = "\n\n".join(
            section
            for heading in _CHANGE_SET_SECTIONS
            if (section := _markdown_section(text, heading))
        )
        if current.strip() != sections.strip():
            _write_change_set(ticket, sections)
            wrote = True
        if on_text is not None:
            derived = ", ".join(changed) + " -> rebuild" if changed else "no caller change"
            on_text(f"  [change set]      {ticket.name}  contract derived: {derived}\n")
    return items, wrote


def _write_change_set(ticket_path: Path, sections: str) -> str:
    """Replace the ticket's change set sections with ``sections``; return the new text."""
    text = ticket_path.read_text(encoding="utf-8")
    for heading in (*_CHANGE_SET_SECTIONS, "## Contract Delta"):
        existing = _markdown_section(text, heading)
        if existing:
            text = text.replace(existing, "").rstrip() + "\n"
    text = text.rstrip() + "\n\n" + sections.rstrip() + "\n"
    ticket_path.write_text(text, encoding="utf-8", newline="\n")
    return text


def _names(value) -> tuple[str, ...]:
    items = value if isinstance(value, tuple) else str(value or "").split(",")
    return tuple(name.strip() for name in (str(item) for item in items) if name.strip())


def _database_change_set_split(ticket: Path) -> str:
    """The split prefix of a ``DATABASE.md`` split ticket (a change set), else ``""``."""
    own = parse_normalized_ticket(ticket) if ticket.is_file() else None
    ref = own.drydock_fields.get("drydock_source_ref", "") if own else ""
    if not ref.endswith("@DATABASE.md") or own.amends.split("#", 1)[0] != "DATABASE.md":
        return ""
    return ref.split("@", 1)[0]


def _split_prefix(ticket: Path) -> str:
    own = parse_normalized_ticket(ticket) if ticket.is_file() else None
    ref = own.drydock_fields.get("drydock_source_ref", "") if own else ""
    return ref.split("@", 1)[0] if "@" in ref else ""


def _hold_unready_split_siblings(
    target_dir: Path, tickets: Sequence[Path], reasons: Mapping[str, str]
) -> tuple[list[Path], list[RefitItem]]:
    """Plan a split request's tickets together: one unready pending sibling holds them all.

    A split ticket's story builds with its siblings' (a DATABASE change set rides in its feature's
    step), so scheduling one while another is PROPOSED would build the feature without its schema.
    """
    registry = Registry.load(target_dir)
    kept: list[Path] = []
    held: list[RefitItem] = []
    for path in tickets:
        prefix = _split_prefix(path)
        blocker = ""
        for other in sorted(path.parent.glob("TICKET-*.md")) if prefix else ():
            if other == path or _split_prefix(other) != prefix:
                continue
            other_id = registry.id_at_path(other.relative_to(target_dir).as_posix())
            normalized = parse_normalized_ticket(other)
            if (
                other_id is None
                or other_id in registry.integrated
                or normalized is None
                or normalized.drydock_fields["drydock_status"] != "pending"
            ):
                continue
            if registry.readiness.get(other_id, {}).get("state") != READY_TO_BUILD:
                blocker = (
                    f"split sibling {other.name} is not READY_TO_BUILD: "
                    f"{reasons.get(other_id, 'awaiting verification')}"
                )
                break
        if blocker:
            held.append(RefitItem(ticket=path, status="proposed", error=blocker))
        else:
            kept.append(path)
    return kept, held


def _fold_database_split_stories(graph, manifest_path: Path) -> None:
    """Carry each ``DATABASE.md`` split change set in its behavior sibling's Build Step story.

    A Refit database change is a change set applied with the feature it serves (RS-14): the
    story implements both tickets, the build migrates the store and regenerates persistence
    before the agent runs, and the story closes on both tickets' criteria.
    """
    from drydock.manifest import DrydockManifest

    blueprint = manifest_path.parent / "blueprint"
    for story in [node for node in graph.blocks if node.block_type == "story"]:
        names = _names(story.fields.get("implements"))
        if story.state != "pending" or len(names) != 1 or not names[0].startswith("changes/"):
            continue
        prefix = _database_change_set_split(blueprint / names[0])
        if not prefix:
            continue
        partner = next(
            (
                other
                for other in graph.blocks
                if other.block_type == "story"
                and other.block_id != story.block_id
                and other.state == "pending"
                and any(
                    name.startswith("changes/") and _split_prefix(blueprint / name) == prefix
                    for name in _names(other.fields.get("implements"))
                )
            ),
            None,
        )
        if partner is None:
            continue
        fields = {
            key: value
            for key, value in partner.fields.items()
            if key not in {"id", "state", "depends", "parent"}
        }
        fields["implements"] = tuple(dict.fromkeys([*names, *_names(partner.fields["implements"])]))
        fields["context"] = ", ".join(
            dict.fromkeys([
                *_names(story.fields.get("context")),
                *_names(partner.fields.get("context")),
            ])
        )
        schema = str(story.fields.get("instructions", "")).strip()
        behavior = str(partner.fields.get("instructions", "")).strip()
        fields["instructions"] = "\n".join(part for part in (schema, behavior) if part)
        drop = {story.block_id, partner.block_id}
        depends = [d for d in [*story.depends, *partner.depends] if d not in drop]
        for node in graph.blocks:
            if story.block_id in node.depends and node.block_id != partner.block_id:
                node.depends = tuple(
                    dict.fromkeys(
                        partner.block_id if d == story.block_id else d for d in node.depends
                    )
                )
                node.fields["depends"] = node.depends
                node.dirty = True
        partner_id = partner.block_id
        graph.replace(
            partner_id,
            DrydockManifest.create_node(
                "story",
                partner_id,
                partner.name,
                number=partner.number,
                state=partner.state,
                depends=tuple(dict.fromkeys(depends)),
                **fields,
            ),
        )
        story.depends = tuple(d for d in story.depends if d != partner_id)
        graph.remove(story.block_id)
    _compact_story_blocks(graph)


def _compact_story_blocks(graph) -> None:
    """Renumber computed story blocks 1..n in order after a fold removed one (RS-12)."""
    used = sorted({n.block for n in graph.blocks if n.block_type == "story" and n.block > 0})
    remap = {old: new for new, old in enumerate(used, 1) if old != new}
    for node in graph.blocks:
        if node.block_type == "story" and node.block in remap:
            node.fields["block"] = str(remap[node.block])
            node.dirty = True


def _patch_computed_manifest(
    manifest_path: Path, graph, blocks: Sequence[str], *, amends: str, acceptance: bool
) -> None:
    """Add model rows to a computed Manifest, then rerun its pending-only scheduler."""
    from drydock.manifest import DrydockManifest
    from drydock.manifest_edit import optimize_build_blocks
    from drydock.refit_ticket import _story_ids_implementing

    blueprint = amends.split("#", 1)[0]
    owners = _story_ids_implementing(graph, blueprint)
    if not owners:
        raise SpecificationError(f"No Manifest story implements {blueprint}")
    # Removing ``blocks:`` defers schedule validation until the module has assigned the schedule.
    # The retained rows stay in the candidate so model dependencies still resolve against them.
    story_blocks = [text for text in blocks if text.lstrip().startswith("## story")]
    new_ids = {match.group(1) for text in story_blocks if (match := _BLOCK_ID_RE.search(text))}
    retained = ["\n".join(node.lines) for node in graph.blocks if node.block_id not in new_ids]
    preamble = "\n".join(line for line in graph.preamble if not line.startswith("blocks:"))
    proposed = DrydockManifest.parse(
        preamble.rstrip() + "\n\n" + "\n\n".join([*retained, *story_blocks]) + "\n",
        source=manifest_path,
        compatibility=True,
    )
    proposed_nodes = [node for node in proposed.blocks if node.block_id in new_ids]
    before = manifest_path.read_text(encoding="utf-8")
    block = max((node.block for node in graph.blocks if node.block_type == "story"), default=0)
    number = max((node.number for node in graph.blocks), default=0)
    for node in proposed_nodes:
        existing = node.block_id in graph.by_id()
        if not existing:
            block += 1
            number += 1
        scheduled = _schedule_model_row(
            graph,
            node,
            owners=owners,
            block=block,
            number=number,
            acceptance=acceptance,
        )
        if existing:
            graph.replace(node.block_id, scheduled, preserve_verified=True)
        else:
            graph.add(scheduled)
    _fold_database_split_stories(graph, manifest_path)
    graph.set_metadata(
        blocks=str(len({node.block for node in graph.blocks if node.block_type == "story"} - {0}))
    )
    try:
        graph.save()
        optimize_build_blocks(manifest_path, pending_only=True)
    except Exception:
        manifest_path.write_text(before, encoding="utf-8", newline="\n")
        raise


def _patch_manifest(
    manifest_path: Path, new_rows: str, *, amends: str = "", acceptance: bool = False
) -> None:
    """Insert or update manifest rows.

    Rules:
    - closed/verified rows are left untouched.
    - pending/implemented rows with the same id are replaced.
    - New ids are appended.
    - The applied_specs block is never touched (it is in the preamble, not a ## block).
    - A computed Manifest takes its schedule from the module, never from the model.
    """
    if not manifest_path.is_file() or not new_rows.strip():
        return

    from drydock.manifest import DrydockManifest

    graph = DrydockManifest.load(manifest_path, compatibility=True)
    new_blocks = _split_manifest_blocks(new_rows)
    if graph.uses_computed_blocks:
        _patch_computed_manifest(
            manifest_path, graph, new_blocks, amends=amends, acceptance=acceptance
        )
        return
    replacement_ids: list[str] = []
    for block_text in new_blocks:
        id_match = _BLOCK_ID_RE.search(block_text)
        if not id_match:
            continue
        replacement_ids.append(id_match.group(1))
    if not replacement_ids:
        return

    # Parse one complete candidate graph so row references are resolved together.
    retained = [
        "\n".join(node.lines) for node in graph.blocks if node.block_id not in set(replacement_ids)
    ]
    candidate_text = "\n".join(graph.preamble).rstrip()
    candidate_text += "\n\n" + "\n\n".join([*retained, *new_blocks]) + "\n"
    proposed = DrydockManifest.parse(candidate_text, source=manifest_path, compatibility=True)

    proposed_by_id = proposed.by_id()
    for block_id in replacement_ids:
        node = proposed_by_id[block_id]
        if block_id in graph.by_id():
            graph.replace(block_id, node, preserve_verified=True)
        else:
            graph.add(node)
    graph.save()


def _database_reset_ids(plan, blueprint_dir: Path) -> tuple[str, ...] | None:
    """Return the scoped reset closure for planned rebuilding database operations.

    ``None`` means a legacy DATABASE Blueprint without the encapsulation surface; the caller
    retains the historic whole-file reset for that one migration path. A malformed new contract
    is an error, never a reason to broaden a reset.
    """
    database_path = blueprint_dir / "DATABASE.md"
    text = database_path.read_text(encoding="utf-8")
    if "## Access Patterns" not in text:
        return None
    contract = parse_database_contract(text, source=str(database_path))
    callers = {
        path.name: path.read_text(encoding="utf-8")
        for path in blueprint_dir.glob("*.md")
        if path.name not in {"DATABASE.md", "DATABASE_compact.md"}
        and not path.name.endswith("_compact.md")
    }
    interfaces = {
        name: parse_database_interface(text, source=name) for name, text in callers.items()
    }
    validate_database_interfaces(contract, interfaces)
    # A Blueprint declares the operations it calls in its ``## Database Interface`` or in its
    # header ``Consumes`` row by repository operation name (``rates.upsert``). Either one makes
    # it a caller: a Loader that names ``rates.upsert`` only in its header calls it all the same.
    consumed = {name: set(header_values(text, "Consumes")) for name, text in callers.items()}
    patterns = contract.by_id()
    staged = staged_operation_ids(blueprint_dir)
    unknown = set(staged) - set(patterns)
    if unknown:
        raise SpecificationError(
            "Blueprint migration references unknown access pattern(s): "
            + ", ".join(sorted(unknown))
        )
    record = plan.applied_specs.get("DATABASE.md")
    prior = parse_database_operation_fingerprints(record.database_operations) if record else {}
    # A Manifest snapshot, rather than Git history, determines the public contract
    # delta.  Old targets with no snapshot use their planned migration records and
    # otherwise contain the database-owner change only.
    if prior:
        changed = changed_operation_contracts(prior, text)
    else:
        # Targets built before the public snapshot existed may still have the
        # applied file commit.  Git is a one-time migration aid, never the
        # ongoing invalidation source; without either baseline Refit limits the
        # change to the DATABASE owner rather than broadening its impact.
        changed = (
            set(changed_operation_ids_since(blueprint_dir, record.commit) or ())
            if record
            else set()
        )
    active = set(staged) | changed
    rebuilding = {
        identifier
        for identifier in active
        if identifier in patterns and patterns[identifier].compatibility == "rebuild"
    }
    rebuilding_operations = {
        operation for identifier in rebuilding for operation in patterns[identifier].operations
    }
    calling = {
        blueprint
        for blueprint, uses in interfaces.items()
        if any(use.identifier in rebuilding for use in uses)
        or consumed[blueprint] & rebuilding_operations
    }
    consumer_seeds = {
        block.block_id
        for block in plan.blocks
        if len(block.fields.get("implements", ())) == 1 and block.fields["implements"][0] in calling
    }
    # Rebuild the persistence owner for private edits, data changes, and rebuild
    # changes without treating it as a broad dependency seed.  An ``unchanged``
    # public-contract revision records no rebuild at all.
    owner_required = not changed or any(
        identifier not in patterns or patterns[identifier].compatibility != "unchanged"
        for identifier in active
    )
    database_seeds = (
        {
            block.block_id
            for block in plan.blocks
            if "DATABASE.md" in block.fields.get("implements", ())
        }
        if owner_required
        else set()
    )
    return tuple(
        block.block_id
        for block in plan.blocks
        if block.block_id in database_seeds | set(cascade_reset_from_ids(plan, consumer_seeds))
    )


def _reconcile_drift(
    manifest_path: Path,
    blueprint_dir: Path,
    *,
    held: Mapping[str, str] | None = None,
) -> tuple[list[RefitReset], list[str]]:
    """Reset consumer blocks for every drifted applied specification.

    Blueprints are the source of truth. A direct edit is a new Core revision, never a synthetic
    ticket: its consumers and dependency closure return to ``pending`` and their stale provenance
    is removed. ``held`` names edits refused because their Core has active attached tickets; they
    keep their provenance, so build stays blocked instead of silently ignoring attached work.
    """
    if not manifest_path.is_file():
        return [], []

    plan = parse_build_plan(manifest_path)
    refusals = dict(held or {})
    stale = tuple(
        spec for spec in stale_applied_specs(plan, blueprint_dir) if spec.rel_path not in refusals
    )
    errors = list(refusals.values())
    if not stale:
        return [], errors
    _record_database_migrations(manifest_path, blueprint_dir, [spec.rel_path for spec in stale])

    resets = reset_blueprint_consumers(
        manifest_path,
        blueprint_dir,
        [spec.rel_path for spec in stale],
        applied_commits={spec.rel_path: spec.record.commit for spec in stale},
    )
    return resets, errors


def _reopen_owed_revisions(
    target_dir: Path, manifest_path: Path, *, held: Mapping[str, str]
) -> list[RefitReset]:
    """Reopen closed stories whose Blueprint revision no passing copy has built.

    Drift detection compares a Blueprint with its ``applied_specs`` record. Integration drops
    that record, so a later direct edit of an integrated Core has nothing to compare with. The
    recorded revisions still show it: the Core's latest revision is newer than the passing build
    satisfies. Build applies the same rule (``refit_build.owed_block_updates``); doing it here
    makes the work visible to ``drydock status`` before a build starts.
    """
    from drydock.refit_build import owed_block_updates, passing_states

    if not manifest_path.is_file() or not (target_dir / "refit/builds").is_dir():
        return []
    registry = Registry.load(target_dir)
    # The Manifest is shared by every copy. Reopen only what all of them owe; a copy that merely
    # lags behind another is caught up by its own build.
    per_copy = [
        owed_block_updates(target_dir, registry, state, skip=tuple(held))
        for state in passing_states(target_dir)
    ]
    if not per_copy or not all(per_copy):
        return []
    shared = set.intersection(*(set(owed) for owed in per_copy))
    updates = {block_id: fields for block_id, fields in per_copy[0].items() if block_id in shared}
    if not updates:
        return []
    by_id = parse_build_plan(manifest_path).by_id()
    by_path: dict[str, list[str]] = {}
    for block_id in updates:
        block = by_id[block_id]
        if block.block_type in {"story", "spike"}:
            names = block.fields.get("implements", ())
            names = (names,) if isinstance(names, str) else tuple(names)
            by_path.setdefault(names[0], []).append(block_id)
    batch_set_block_fields(manifest_path, updates)
    return [
        RefitReset(path=path, foundational=False, reset_ids=tuple(ids))
        for path, ids in by_path.items()
    ]


def owner_reset_ids(plan, rel_path: str) -> tuple[str, ...]:
    """Blocks that implement ``rel_path``, their children and reopened parent features.

    Dependents are not reset: without a declared contract nothing shows that the change reaches
    them, and the regression sweep re-runs their criteria against the rebuilt code.
    """
    from drydock.build_plan import spec_name_variants

    variants = spec_name_variants(rel_path)
    reset = {
        block.block_id
        for block in plan.blocks
        if set(block.fields.get("implements", ())) & variants
    }
    grown = True
    while grown:
        grown = False
        for block in plan.blocks:
            if block.block_id not in reset and block.parent in reset:
                reset.add(block.block_id)
                grown = True
    reset |= {
        block.block_id
        for block in plan.blocks
        if block.block_type == "feature"
        and any(child.block_id in reset for child in plan.children(block.block_id))
    }
    return tuple(block.block_id for block in plan.blocks if block.block_id in reset)


def reset_blueprint_consumers(
    manifest_path: Path,
    blueprint_dir: Path,
    rel_paths: Sequence[str],
    *,
    applied_commits: Mapping[str, str] | None = None,
) -> list[RefitReset]:
    """Reset the Manifest blocks that consume changed Blueprint files, so build rebuilds them.

    A file with a declared service contract resets its owner and the consumers whose pinned
    contract changed. A file without one resets only its owner (implementing blocks, their
    children and reopened parent features); dependents keep their state. The file's ``applied_specs`` record and
    those stamped by reset blocks are dropped. ``DATABASE.md`` resets only the consumers of its
    changed rebuild operations when the encapsulation contract is present. ``applied_commits``
    names the commit each file was last applied at; it defaults to the file's own record.
    """
    paths = tuple(dict.fromkeys(rel_paths))
    if not paths or not manifest_path.is_file():
        return []
    plan = parse_build_plan(manifest_path)
    resets_by_path: dict[str, tuple[str, ...]] = {}
    for rel_path in paths:
        if rel_path == "DATABASE.md":
            scoped = _database_reset_ids(plan, blueprint_dir)
            resets_by_path[rel_path] = (
                cascade_reset_ids(plan, [rel_path]) if scoped is None else scoped
            )
        else:
            from drydock.service_contracts import service_reset_ids

            scoped = service_reset_ids(plan, blueprint_dir, rel_path)
            resets_by_path[rel_path] = owner_reset_ids(plan, rel_path) if scoped is None else scoped
    all_ids = tuple(dict.fromkeys(item for ids in resets_by_path.values() for item in ids))
    by_id = plan.by_id()
    updates: dict[str, dict[str, str | None]] = {
        block_id: {"state": "pending"} for block_id in all_ids if by_id[block_id].state != "pending"
    }
    if updates:
        batch_set_block_fields(manifest_path, updates)

    reset_set = set(all_ids)
    reset_paths = set(paths)
    remaining = {
        rel_path: record
        for rel_path, record in plan.applied_specs.items()
        if rel_path not in reset_paths and record.applied_by not in reset_set
    }
    if remaining != plan.applied_specs:
        set_applied_specs(manifest_path, remaining)

    return [
        RefitReset(
            path=rel_path,
            foundational=foundational_source(rel_path) is not None,
            reset_ids=resets_by_path[rel_path],
        )
        for rel_path in paths
    ]


def _absorb_direct_edits(
    target_dir: Path, manifest_path: Path, env: RefitEnv
) -> list[tuple[str, tuple[str, ...]]]:
    """Fold active tickets into each directly edited Core before anything else reads it.

    The direct edit wins: every active ticket on that Core is appended under a dated heading with
    instructions for the builder and set to LOGICAL_DELETE through ``integrate_tickets_locked``.
    Their ticket stories close as ``closed/implemented``; the Core's reopened story builds the
    appended text. Returns ``(core path, ticket file names)`` per integrated Core.
    """
    from drydock.manifest_edit import close_ticket_stories
    from drydock.refit_integration import integrate_tickets_locked

    registry = Registry.load(target_dir)
    absorbed: list[tuple[str, tuple[str, ...]]] = []
    for core_id, rel_path in sorted(registry.paths.items(), key=lambda item: item[1]):
        latest = registry.latest(core_id)
        path = target_dir / rel_path
        if latest is None or latest.get("role") != "core" or not path.is_file():
            continue
        if authored_sha256(path.read_bytes()) == latest["source_sha256"]:
            continue
        active = [request["ticket_id"] for request in registry.active_tickets(core_id)]
        if not active:
            continue
        names = tuple(Path(registry.paths[ticket]).name for ticket in active)
        integrate_tickets_locked(target_dir, core_id, active, env=env, reason="direct Core edit")
        close_ticket_stories(manifest_path, set(names))
        absorbed.append((rel_path, names))
        registry = Registry.load(target_dir)
    return absorbed


def _refit_target(
    target_dir: Path,
    *,
    log_dir: Path | None = None,
    runner: RunnerFn | None = None,
    on_text: TextCallback | None = None,
    model: str | None = None,
    llm_provider: str | None = None,
    env: RefitEnv | None = None,
) -> RefitResult:
    """Conform change tickets in blueprint/changes/ to the build process and patch MANIFEST.md."""
    from drydock.config import blueprint_dir_for

    run = runner if runner is not None else run_prompt

    if not target_dir.is_dir():
        raise SpecificationError(f"Target directory not found: {target_dir}")

    blueprint_dir = blueprint_dir_for(target_dir)
    prior_registry = Registry.load(target_dir)
    import_ticket_inbox(target_dir)
    changes_dir = managed_ticket_directory(target_dir)
    manifest_path = target_dir / "MANIFEST.md"

    env = env or RefitEnv()
    changes_dir.mkdir(parents=True, exist_ok=True)
    # A first Refit must establish the Manifest-owned catalog before routing inbox requests.
    # Explicitly addressed tickets can still bootstrap a Core without a Manifest.
    if not prior_registry.revisions and manifest_path.is_file():
        sync_registry(target_dir, env)
    integrations = _absorb_direct_edits(target_dir, manifest_path, env)
    normalized_items, normalization_errors = _normalize_source_tickets(changes_dir, blueprint_dir)
    comment_items, _commented_blueprints = _normalize_blueprint_comments(blueprint_dir, changes_dir)
    normalized_items.extend(comment_items)

    # Every owned input is committed and versioned here, before any model call can consume it.
    synced = sync_registry(target_dir, env)
    normalization_errors.extend(
        f"{path}: cannot resolve its owning Blueprint" for path in synced.unresolved
    )
    # Write -> Verify -> Plan. Every ticket is complete before readiness is decided: a DATABASE
    # change set gets its SQL, derived contract and store acceptance here, and the rewrite is
    # versioned before Verify, so Plan never schedules a ticket on a stale verdict (RS-16).
    authoring_failures, authored = _author_change_sets(
        target_dir,
        blueprint_dir,
        run=run,
        log_dir=log_dir,
        on_text=on_text,
        model=model,
        llm_provider=llm_provider,
    )
    normalized_items.extend(authoring_failures)
    if authored:
        rewritten = sync_registry(target_dir, env)
        synced.revised.extend(rewritten.revised)
        synced.refused.update(rewritten.refused)
        normalization_errors.extend(
            f"{path}: cannot resolve its owning Blueprint" for path in rewritten.unresolved
        )
    readiness_reasons = refresh_readiness(target_dir, env)
    registry = Registry.load(target_dir)
    held = dict(synced.refused)
    for spec in (
        stale_applied_specs(parse_build_plan(manifest_path), blueprint_dir)
        if manifest_path.is_file()
        else ()
    ):
        core_id = registry.id_at_path(f"{blueprint_dir.name}/{spec.rel_path}")
        revised_now = any(
            path == f"{blueprint_dir.name}/{spec.rel_path}" for path, _ in synced.revised
        )
        if (
            core_id
            and registry.active_tickets(core_id)
            and (prior_registry.active_tickets(core_id) or not revised_now)
        ):
            held.setdefault(spec.rel_path, attached_refusal(spec.rel_path))

    tickets = []
    proposed_items: list[RefitItem] = []
    for path in sorted(p for p in changes_dir.glob("*.md") if p.is_file()):
        normalized = parse_normalized_ticket(path)
        if normalized is None:
            continue
        if normalized.drydock_fields["drydock_source"] in DERIVED_SOURCE_KINDS:
            continue
        if normalized.drydock_fields["drydock_status"] != "pending":
            continue
        ticket_id = registry.id_at_path(path.relative_to(target_dir).as_posix())
        if ticket_id is None or ticket_id in registry.integrated:
            continue
        if registry.readiness.get(ticket_id, {}).get("state") != READY_TO_BUILD:
            proposed_items.append(
                RefitItem(
                    ticket=path,
                    status="proposed",
                    error=readiness_reasons.get(ticket_id, "awaiting verification"),
                )
            )
            continue
        tickets.append(path)
    for request in registry.requests:
        path = target_dir / registry.paths[request["ticket_id"]]
        if (
            request["source_kind"] == "refit-add"
            and request["ticket_id"] not in registry.integrated
            and registry.readiness.get(request["ticket_id"], {}).get("state") != READY_TO_BUILD
        ):
            proposed_items.append(
                RefitItem(
                    ticket=path,
                    status="proposed",
                    error=readiness_reasons.get(request["ticket_id"], "awaiting verification"),
                )
            )

    tickets, waiting = _hold_unready_split_siblings(target_dir, tickets, readiness_reasons)
    proposed_items.extend(waiting)

    snapshot = _snapshot_refit_files(target_dir, changes_dir)
    outcome = _conform_tickets(
        target_dir,
        tickets,
        blueprint_dir=blueprint_dir,
        changes_dir=changes_dir,
        manifest_path=manifest_path,
        normalized_items=[*normalized_items, *proposed_items],
        normalization_errors=normalization_errors,
        held=held,
        revisions=synced.revised,
        log_dir=log_dir,
        run=run,
        on_text=on_text,
        model=model,
        llm_provider=llm_provider,
    )
    errors = [
        f"{item.ticket.name}: {item.error}" for item in outcome.failed() if item.error
    ] + outcome.drift_errors
    if errors:
        _restore_refit_files(snapshot, target_dir, changes_dir)
        _write_unincorporated_notification(target_dir, errors)
        from dataclasses import replace

        outcome = replace(outcome, rolled_back=True)
    if integrations:
        from dataclasses import replace

        outcome = replace(outcome, integrated=integrations)
    return outcome


def _conform_tickets(
    target_dir: Path,
    tickets: Sequence[Path],
    *,
    blueprint_dir: Path,
    changes_dir: Path,
    manifest_path: Path,
    normalized_items: Sequence[RefitItem],
    normalization_errors: Sequence[str],
    held: Mapping[str, str],
    revisions: Sequence[tuple[str, int]],
    log_dir: Path | None,
    run: RunnerFn,
    on_text: TextCallback | None,
    model: str | None,
    llm_provider: str | None,
) -> RefitResult:
    """Run model conformance on READY committed tickets, then reconcile direct edits."""
    prompt = load_prompt(PROMPT_NAME) if tickets else None
    today = date.today().isoformat()
    items: list[RefitItem] = [
        item
        for item in normalized_items
        if item.status in {"failed", "proposed"}
        or (
            (normalized := parse_normalized_ticket(item.ticket)) is not None
            and normalized.drydock_fields["drydock_source"] in DERIVED_SOURCE_KINDS
        )
    ]
    database_tickets: list[Path] = []

    for ticket_path in tickets:
        assert prompt is not None
        ticket_text = ticket_path.read_text(encoding="utf-8")
        amends = _parse_amends(ticket_text)

        if amends is None:
            items.append(
                RefitItem(
                    ticket=ticket_path,
                    status="skipped-no-amends",
                    error="no Amends: field found",
                )
            )
            continue

        # Scope and declared story ids come from the ticket's own header when it has one. A
        # hand-authored ticket predating those fields parses to defaults rather than failing.
        header = parse_ticket_header(ticket_text)
        resolved_deps = _resolve_ticket_deps(amends, blueprint_dir)
        parent_path = blueprint_dir / amends.split("#", 1)[0]
        parent_text = parent_path.read_text(encoding="utf-8") if parent_path.is_file() else ""

        prompt_assembly = _assemble_refit_prompt(
            prompt.body,
            ticket_filename=ticket_path.name,
            ticket_path=ticket_reference(ticket_path, blueprint_dir),
            ticket_text=ticket_text,
            parent_filename=amends,
            parent_text=parent_text,
            resolved_deps=resolved_deps,
            today=today,
            scope=header.scope if header else "amending",
            declared_stories=header.stories if header else (),
        )

        result = run(
            prompt_assembly.rendered_text,
            blueprint_dir,
            llm=llm_provider,
            model=model or prompt.model,
            command_name="refit",
            parameters={"ticket": str(ticket_path), "amends": amends},
            log_dir=log_dir,
            target=target_dir.name,
            on_text=on_text,
            prompt_assembly=prompt_assembly,
            # The reply is the module's input, not console output: Manifest rows are written by
            # the module and reported per ticket; the reply stays in logs/.
            show_text=False,
        )
        if not result.ok or not result.text.strip():
            failure = "empty output" if result.ok else "LLM execution failed"
            ticket_content = manifest_rows = None
        else:
            ticket_content, manifest_rows, error_msg = _parse_refit_output(
                result.text,
                ticket_path.name,
                ticket_path=ticket_reference(ticket_path, blueprint_dir),
            )
            failure = error_msg or (
                ""
                if manifest_rows
                else "LLM output did not incorporate the ticket into MANIFEST_ROWS"
            )
        if failure:
            items.append(
                RefitItem(
                    ticket=ticket_path,
                    status="failed",
                    execution_id=result.execution_id,
                    error=failure,
                )
            )
            continue

        if ticket_content and parse_normalized_ticket(ticket_path) is None:
            ticket_path.write_text(ticket_content.rstrip() + "\n", encoding="utf-8", newline="\n")
            ticket_text = ticket_content

        if manifest_rows:
            reference = ticket_reference(ticket_path, blueprint_dir)
            manifest_rows = re.sub(
                r"(?m)^implements:[^\n]*$",
                lambda _match: f"implements: {reference}",
                manifest_rows,
            )
            _patch_manifest(
                manifest_path,
                manifest_rows,
                amends=amends,
                acceptance="=== AC " in ticket_text,
            )
        set_normalized_ticket_status(ticket_path, "incorporated")

        items.append(
            RefitItem(
                ticket=ticket_path,
                status="conformed",
                execution_id=result.execution_id,
            )
        )

        if amends.split("#", 1)[0] == "DATABASE.md":
            database_tickets.append(ticket_path)

    database_tickets.extend(
        path
        for path in changes_dir.glob("TICKET-*.md")
        if (normalized := parse_normalized_ticket(path)) is not None
        and normalized.amends.split("#", 1)[0] == "DATABASE.md"
    )
    create_ticket_migration_records(blueprint_dir, dict.fromkeys(database_tickets))
    resets, drift_errors = _reconcile_drift(manifest_path, blueprint_dir, held=held)
    resets.extend(_reopen_owed_revisions(target_dir, manifest_path, held=held))
    _attach_change_context(manifest_path, changes_dir, resets)

    return RefitResult(
        target_dir=target_dir,
        items=items,
        resets=resets,
        drift_errors=[*normalization_errors, *drift_errors],
        revisions=list(revisions),
    )


def _snapshot_refit_files(target_dir: Path, changes_dir: Path) -> dict[Path, str | None]:
    """Capture every refit-owned file so an unsuccessful transaction can be restored."""
    paths = [target_dir / "MANIFEST.md"]
    for directory in (changes_dir, target_dir / "blueprint" / "migrations"):
        if directory.is_dir():
            paths.extend(path for path in directory.rglob("*") if path.is_file())
    return {path: path.read_text(encoding="utf-8") if path.is_file() else None for path in paths}


def _restore_refit_files(
    snapshot: Mapping[Path, str | None], target_dir: Path, changes_dir: Path
) -> None:
    known = set(snapshot)
    for directory in (changes_dir, target_dir / "blueprint" / "migrations"):
        if directory.is_dir():
            for path in directory.rglob("*"):
                if path.is_file() and path not in known:
                    path.unlink()
    for path, content in snapshot.items():
        if content is None:
            if path.exists():
                path.unlink()
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8", newline="\n")


def _write_unincorporated_notification(target_dir: Path, errors: Sequence[str]) -> None:
    """Raise each unincorporated change ticket as a refit decision blocker."""
    if not errors:
        return
    from drydock.blockers import DECISION, Blocker, Blockers, now_utc, write_blockers

    target = target_dir.name
    write_blockers(
        target_dir,
        Blockers(
            summary="Unincorporated Change Tickets",
            target=target,
            source=f"drydock refit {target}",
            owner=f"refit {target}",
            declared=now_utc(),
            blockers=tuple(
                Blocker(
                    f"blocker-{index:03d}",
                    "Unincorporated change ticket",
                    DECISION,
                    question=f"{error}\n\nHow should refit incorporate this change?",
                )
                for index, error in enumerate(errors, start=1)
            ),
        ),
    )


#: Target-relative paths Refit owns. Its checkpoint stages nothing else, so unrelated operator
#: work in the Target survives untouched.
_OWNED_PATHS = ("MANIFEST.md", "METADATA.md", "BLOCKERS.md", "refit")


def commit_refit_paths(target_dir: Path, message: str = "Refit change tickets") -> str | None:
    """Checkpoint Refit-owned paths only. A Git failure raises."""
    from drydock.target_git import commit_evidence_paths, is_repo

    if not is_repo(target_dir):
        return None
    changes = managed_ticket_directory(target_dir).relative_to(target_dir).as_posix()
    paths = (*_OWNED_PATHS, changes, "blueprint/migrations")
    return commit_evidence_paths(target_dir, paths, message)


def refit_target(
    target_dir: Path,
    *,
    log_dir: Path | None = None,
    runner: RunnerFn | None = None,
    on_text: TextCallback | None = None,
    model: str | None = None,
    llm_provider: str | None = None,
    env: RefitEnv | None = None,
) -> RefitResult:
    """Run Refit under the Target lock and checkpoint its owned artifacts.

    Inputs are committed before any model call. Failure after that point restores only the
    conformance step's Manifest and migration writes, never the committed inputs, and a commit
    failure is reported rather than hidden.
    """
    from drydock.target_git import commit_target, is_repo, setup_target

    if not target_dir.is_dir():
        raise SpecificationError(f"Target directory not found: {target_dir}")
    if not is_repo(target_dir):
        setup_target(target_dir)
        commit_target(target_dir, "Initialize project workspace", quiet=True)
    env = env or RefitEnv()
    manifest_path = target_dir / "MANIFEST.md"
    changes_dir = managed_ticket_directory(target_dir)
    with target_lock(target_dir):
        recover_operations(target_dir, env)
        for attempt in (1, 2):
            snapshot = _snapshot_refit_files(target_dir, changes_dir)
            try:
                result = _refit_target(
                    target_dir,
                    log_dir=log_dir,
                    runner=runner,
                    on_text=on_text,
                    model=model,
                    llm_provider=llm_provider,
                    env=env,
                )
            except Exception as exc:
                _write_unincorporated_notification(target_dir, [str(exc)])
                with contextlib.suppress(SpecificationError):
                    commit_refit_paths(target_dir)
                raise
            errors = result.drift_errors or result.failed()
            if not errors and manifest_path.is_file():
                from drydock.manifest_edit import optimize_build_blocks

                before = manifest_path.read_bytes()
                try:
                    optimize_build_blocks(manifest_path, pending_only=True)
                except Exception as exc:
                    manifest_path.write_bytes(before)
                    _write_unincorporated_notification(target_dir, [str(exc)])
                    with contextlib.suppress(SpecificationError):
                        commit_refit_paths(target_dir)
                    raise
            problem = manifest_problem(manifest_path)
            if problem is None:
                break
            # Refit never leaves a Manifest Drydock cannot read. The inputs are committed and the
            # resets are re-derived from them, so one rerun from the restored files is safe.
            _restore_refit_files(snapshot, target_dir, changes_dir)
            if attempt == 2:
                _write_invalid_manifest_blocker(target_dir, problem)
                with contextlib.suppress(SpecificationError):
                    commit_refit_paths(target_dir)
                raise SpecificationError(
                    f"drydock refit wrote an invalid MANIFEST.md twice and restored it: {problem}"
                )
            if on_text is not None:
                on_text(f"  [retry] MANIFEST.md was invalid ({problem}); restored, rerunning\n")
        commit_refit_paths(target_dir)
        if not (result.drift_errors or result.failed() or result.rolled_back):
            _settle_conformed_revisions(target_dir, env)
    return result


def _settle_conformed_revisions(target_dir: Path, env: RefitEnv) -> None:
    """Version and verify tickets the conform step rewrote, so build never meets them unready.

    A ``DATABASE.md`` change set adds SQL, contract changes and its own criteria to a ticket that
    was READY_TO_BUILD before the model call. That edit is a new revision; it is registered and
    verified here, inside Refit, and an unverified result fails Refit with its reason (RS-15).
    """
    from drydock.refit_ticket import refresh_readiness
    from drydock.specification_lineage import pending_unready_stories

    synced = sync_registry(target_dir, env)
    if not synced.revised:
        return
    reasons = refresh_readiness(target_dir, env)
    unready = pending_unready_stories(target_dir)
    if not unready:
        return
    registry = Registry.load(target_dir)
    details = "; ".join(
        f"{Path(registry.paths[ticket_id]).name}: {reason}"
        for ticket_id, reason in reasons.items()
        if registry.readiness.get(ticket_id, {}).get("state") != READY_TO_BUILD
        and ticket_id not in registry.integrated
    )
    raise SpecificationError(
        "Refit rewrote tickets that did not re-verify as READY_TO_BUILD "
        f"(stories {', '.join(unready)}): {details}"
    )


def manifest_problem(manifest_path: Path) -> str | None:
    """Why Drydock cannot read ``manifest_path``, or ``None`` when it parses (or is absent)."""
    if not manifest_path.is_file():
        return None
    try:
        parse_build_plan(manifest_path)
    except Exception as exc:
        return " ".join(str(exc).split())
    return None


def _write_invalid_manifest_blocker(target_dir: Path, problem: str) -> None:
    from drydock.blockers import (
        INVALID_MANIFEST,
        Blockers,
        environmental_blocker,
        now_utc,
        summary_for,
        write_blockers,
    )

    target = target_dir.name
    declared = now_utc()
    write_blockers(
        target_dir,
        Blockers(
            summary=summary_for(INVALID_MANIFEST),
            target=target,
            source=f"drydock refit {target}",
            owner=f"refit {target}",
            declared=declared,
            blockers=(
                environmental_blocker(
                    INVALID_MANIFEST,
                    f"drydock refit produced a MANIFEST.md that does not parse, twice. {problem} "
                    "The previous MANIFEST.md was restored.",
                    declared=declared,
                ),
            ),
        ),
    )


def version_preflight(target_dir: Path, env: RefitEnv | None = None) -> None:
    """Register or refuse version inputs before plan or build can invoke a model.

    A Target with no Git repository or Manifest has nothing to version yet. Registration commits
    owned sources; a Core edit with attached tickets, an unresolved ticket, or a pending story on
    an unverified ticket stops the command with the action that clears it.
    """
    from drydock.target_git import is_repo

    if not is_repo(target_dir) or not (target_dir / "MANIFEST.md").is_file():
        return
    env = env or RefitEnv()
    with target_lock(target_dir):
        recover_operations(target_dir, env)
        import_ticket_inbox(target_dir)
        synced = sync_registry(target_dir, env)
        problems = list(synced.refused.values())
        problems.extend(
            f"{path}: cannot resolve its owning Blueprint" for path in synced.unresolved
        )
        unready = pending_unready_stories(target_dir)
        if unready:
            problems.append(
                "Pending stories implement tickets that are not READY_TO_BUILD: "
                f"{', '.join(unready)}. Run: drydock refit {target_dir.name}"
            )
        if problems:
            raise SpecificationError("\n".join(problems))
