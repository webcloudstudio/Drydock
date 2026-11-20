"""The model's topology declaration, and its deterministic projection into ``MANIFEST.md``.

Zone B authors judgment: what each story is, what it requires, what it provides, which phase it
belongs to, and its programmatic acceptance. It emits that as a **declaration** — transient, part
of the response — and never as a sorted, grouped, position-bearing plan. Zone C parses the
declaration here, hands it to :mod:`drydock.plan_graph` for verification, ordering, stack-mode
assignment, and blocking, then serializes the computed result.

The discriminator for where a fact lives: **does the fact describe the artifact or the schedule?**

| Fact | Home | Why |
|---|---|---|
| ``Provides``, ``Consumes``, ``Depends On`` | Blueprint header | Describe the file — what it offers and requires |
| Story ``type`` | Topology, projected into Manifest | Authored responsibility |
| ``Phase`` | Manifest | Describes when the file is built, not the file |
| Programmatic Acceptance | Owning Blueprint | Authored executable checks |
| User Acceptance, ``DECISIONS.json`` | Target | Human intent and planning disclosures |

``Phase`` never touches disk in the Blueprint. Programmatic Acceptance is authored with the
behavior in the owning Blueprint; the Manifest references it through ``implements:`` and
``acceptance:``. User Acceptance also stays in the Blueprint. Execution results live in evidence.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass

from drydock.errors import SpecificationError
from drydock.plan_graph import (
    DELIVERY_KINDS,
    STORY_TYPES,
    Block,
    PlannedStory,
)

#: The block name the model wraps its topology declaration in.
TOPOLOGY_BLOCK = "TOPOLOGY.md"

_STORY_HEADER_RE = re.compile(r"^##\s+story\s+(?P<id>[^\s:][^:]*?)\s*$", re.IGNORECASE)
_FIELD_RE = re.compile(r"^(?P<field>[A-Za-z][A-Za-z0-9_-]*):\s*(?P<value>.*)$")
_TRUE = frozenset({"yes", "true", "1", "y"})

_LIST_FIELDS = frozenset({"depends", "provides", "consumes", "stack"})
#: Interface points are comma-separated only: a route such as ``GET /health`` contains a space.
_COMMA_ONLY_FIELDS = frozenset({"provides", "consumes"})
#: Fields carried verbatim into the Manifest story block without deterministic interpretation.
_PASSTHROUGH_FIELDS = (
    "summary",
    "implements",
    "covers",
    "accepts",
    "context",
    "rules",
    "copy",
    "scope",
    "feedback",
    "instructions",
)

#: Preamble fields the declaration may state before its first ``## story`` heading. They describe
#: the plan rather than a story, so they are carried into the rendered Manifest preamble.
_PREAMBLE_FIELDS = ("note", "planning_feedback")

#: Fields the declaration may write as a ``field: |`` block scalar. ``instructions`` is prose the
#: build engine requires, and it does not fit one line.
_BLOCK_SCALAR_FIELDS = frozenset({"instructions"})


@dataclass(frozen=True)
class TopologyDefect:
    """One malformed declaration, located by story id and field."""

    story_id: str
    message: str

    def rendered(self) -> str:
        where = f"story {self.story_id}: " if self.story_id else ""
        return f"{where}{self.message}"


def _split_list(value: str) -> tuple[str, ...]:
    if "," in value:
        return tuple(part.strip() for part in value.split(",") if part.strip())
    return tuple(part for part in value.split() if part)


def _split_interfaces(value: str) -> tuple[str, ...]:
    """Split an interface list on commas only — ``GET /health`` is one entry, not two."""
    return tuple(part.strip() for part in value.split(",") if part.strip())


def _consume_block_scalar(lines: Sequence[str], start: int) -> tuple[str, int]:
    """Consume an indented ``field: |`` body, returning its dedented text and the next index.

    The body runs until the first non-blank line at column zero, so a following field line or
    ``## story`` heading ends it. Common indentation is stripped: the declaration's indentation
    is presentation, and the Manifest renderer applies its own.
    """
    body: list[str] = []
    index = start
    while index < len(lines):
        raw = lines[index]
        if raw.strip() and not raw[:1].isspace():
            break
        body.append(raw)
        index += 1
    while body and not body[-1].strip():
        body.pop()
    indents = [len(line) - len(line.lstrip()) for line in body if line.strip()]
    pad = min(indents) if indents else 0
    return "\n".join(line[pad:].rstrip() for line in body), index


def _parse_phase(raw: str) -> int | None:
    try:
        return int(raw.strip())
    except (TypeError, ValueError):
        return None


def _withheld(values: dict[str, str]) -> frozenset[str]:
    """Fields a story may not declare, dropped rather than refused.

    A foundational story, and the story that implements ``DATABASE.md`` whatever its type, builds
    what every Feature stands on and delivers no behavior of its own, so it owns no analyzed story
    and no Sea Trial. A ``covers:`` there duplicates the Feature that owns the behavior, and its
    ``accepts:`` gates a foundation on a product trial (ReadingList ``20261023.200606``). A
    stated foundation fact, such as the language or a table name, is checked by the stack and the
    schema, and a Sea Trial naming it is graded at ``score release``. An analyzed story left
    uncovered by the drop is reported by :func:`coverage_defects`.
    """
    if (
        values.get("type", "").strip().lower() == "foundational"
        or values.get("implements", "").strip() == "DATABASE.md"
    ):
        return frozenset({"covers", "accepts"})
    return frozenset()


def parse_topology(text: str) -> tuple[tuple[PlannedStory, ...], tuple[TopologyDefect, ...]]:
    """Parse a topology declaration into declared stories.

    Each story is one ``## story <id>`` heading followed by ``field: value`` lines. Only the
    declaration is read here: nothing is sorted, grouped, or repositioned, and a story's place in
    the text carries no meaning beyond breaking ties in :func:`plan_graph.order_stories`.
    """
    stories: list[PlannedStory] = []
    defects: list[TopologyDefect] = []
    current_id: str | None = None
    values: dict[str, str] = {}

    def flush() -> None:
        nonlocal current_id, values
        if current_id is None:
            return
        story_type = (values.get("type", "") or "service").strip().lower()
        if story_type not in STORY_TYPES:
            defects.append(
                TopologyDefect(
                    current_id,
                    f"type {story_type!r} is not one of {', '.join(STORY_TYPES)}",
                )
            )
            story_type = "service"
        kind = (values.get("kind", "") or "capability").strip().lower()
        if kind not in DELIVERY_KINDS:
            defects.append(
                TopologyDefect(
                    current_id,
                    f"kind {kind!r} is not one of {', '.join(DELIVERY_KINDS)}",
                )
            )
            kind = "capability"
        phase = _parse_phase(values.get("phase", "1"))
        if phase is None:
            defects.append(
                TopologyDefect(current_id, f"phase {values.get('phase', '')!r} is not an integer")
            )
            phase = 1
        stories.append(
            PlannedStory(
                story_id=current_id,
                name=values.get("summary", "").strip() or current_id,
                story_type=story_type,
                phase=phase,
                delivery_kind=kind,
                acceptance_contract=values.get("acceptance", "").strip().lower() in _TRUE,
                implements=values.get("implements", "").strip(),
                depends=_split_list(values.get("depends", "")),
                provides=_split_interfaces(values.get("provides", "")),
                consumes=_split_interfaces(values.get("consumes", "")),
                stack=_split_list(values.get("stack", "")),
                fields={
                    key: values[key]
                    for key in _PASSTHROUGH_FIELDS
                    if values.get(key, "").strip() and key not in _withheld(values)
                },
            )
        )
        current_id = None
        values = {}

    lines = text.splitlines()
    index = 0
    while index < len(lines):
        stripped = lines[index].strip()
        header = _STORY_HEADER_RE.match(stripped)
        if header:
            flush()
            current_id = header.group("id").strip()
            index += 1
            continue
        if current_id is None:
            index += 1
            continue
        match = _FIELD_RE.match(stripped)
        if match:
            field_name = match.group("field").strip().lower()
            value = match.group("value").strip()
            if value == "|" and field_name in _BLOCK_SCALAR_FIELDS:
                body, index = _consume_block_scalar(lines, index + 1)
                if field_name not in values:
                    values[field_name] = body
                continue
            if field_name in _LIST_FIELDS or field_name not in values:
                values[field_name] = value
        index += 1
    flush()

    if not stories:
        defects.append(TopologyDefect("", "the topology declaration contains no stories"))
    return tuple(stories), tuple(defects)


def parse_topology_preamble(text: str) -> dict[str, str]:
    """Return the plan-level fields declared before the first ``## story`` heading.

    A declaration has no Manifest preamble of its own, but two facts belong to the plan rather
    than to any story: ``planning_feedback``, which records what became of each injected
    Persistent Plan decision, and ``note``, which records a resolved variance. Both are carried
    through to the rendered Manifest preamble; everything else there is Drydock's to set.
    """
    values: dict[str, str] = {}
    lines = text.splitlines()
    index = 0
    while index < len(lines):
        stripped = lines[index].strip()
        if _STORY_HEADER_RE.match(stripped):
            break
        match = _FIELD_RE.match(stripped)
        if match:
            field_name = match.group("field").strip().lower()
            value = match.group("value").strip()
            if field_name not in _PREAMBLE_FIELDS:
                index += 1
                continue
            if value == "|":
                body, index = _consume_block_scalar(lines, index + 1)
                values.setdefault(field_name, body)
                continue
            values.setdefault(field_name, value)
        index += 1
    return {key: value for key, value in values.items() if value.strip()}


def parse_topology_strict(text: str) -> tuple[PlannedStory, ...]:
    """Parse a declaration, raising :class:`SpecificationError` on any defect."""
    stories, defects = parse_topology(text)
    if defects:
        raise SpecificationError(
            "Plan topology declaration is malformed:\n  "
            + "\n  ".join(defect.rendered() for defect in defects)
        )
    return stories


def merge_declaration(
    current: Sequence[PlannedStory],
    amendment: Sequence[PlannedStory],
    *,
    accepted: Collection[str],
) -> tuple[tuple[PlannedStory, ...], tuple[TopologyDefect, ...]]:
    """Fold a continuation pass's re-declared topology into the one the loop is measuring against.

    A continuation pass omits ``TOPOLOGY.md`` unless it must **split a pending story** — the one
    revision the original declaration cannot anticipate, because a story's true size is discovered
    while authoring it. When the pass does re-emit, it re-emits the whole declaration, and this
    function decides whether the revision is legitimate.

    Exactly one invariant is enforced here: **an accepted story is frozen.** Its artifact has
    already been admitted to the accumulator and will never be re-authored, so renaming it,
    re-scoping it, or dropping it would invalidate work the loop has already paid for. Pending
    stories are unconstrained — splitting one is the whole point.

    ``accepted`` holds artifact filenames, not story IDs: acceptance is a property of the artifact
    that came back, and the declaration is what maps it to a story.
    """
    if not amendment:
        return tuple(current), ()

    amended_by_id = {story.story_id: story for story in amendment}
    accepted_files = frozenset(accepted)
    defects: list[TopologyDefect] = []

    for story in current:
        if story.implements.strip() not in accepted_files:
            continue
        revised = amended_by_id.get(story.story_id)
        if revised is None:
            defects.append(
                TopologyDefect(
                    story.story_id,
                    f"accepted story was dropped from the amended declaration "
                    f"(its artifact {story.implements} is already accepted)",
                )
            )
        elif revised != story:
            defects.append(
                TopologyDefect(
                    story.story_id,
                    "accepted story was modified by the amended declaration; an accepted "
                    "story is frozen",
                )
            )

    if defects:
        return tuple(current), tuple(defects)
    return tuple(amendment), ()


# ── Analyzed-story coverage ─────────────────────────────────────────────────────────


def story_covers(node: object) -> tuple[str, ...]:
    """The analyzed Story IDs a declared or serialized story claims in ``covers:``."""
    return _node_list(node, "covers")


def coverage_defects(
    owners: Sequence[tuple[str, Sequence[str]]],
    analyzed_ids: Sequence[str],
    commander_ids: Iterable[str] = (),
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Judge analyzed-story ownership, returning ``(fatal, warnings)``.

    One rule with one implementation, applied at every stage that can act on it: Stage 1
    checks the topology declaration while a repair costs one small call and no authored
    artifact, and final validation checks the serialized Manifest. Both agree by
    construction, so a declaration accepted at Stage 1 cannot fail this rule afterwards.

    ``owners`` pairs each story's own ID with the analyzed IDs it claims. The gate is
    inactive when ``analyzed_ids`` is empty — the Spec Kit and reuse paths plan without a
    Story List. A story the Commander named in story guidance is a declared grouping, so it
    gets no "confirm they are one behavior" advisory.
    """
    declared = frozenset(commander_ids)
    fatal: list[str] = []
    warnings: list[str] = []
    if not analyzed_ids:
        return (), ()

    covered: set[str] = set()
    claimants: dict[str, list[str]] = {}
    for story_id, raw_refs in owners:
        refs = tuple(ref for ref in raw_refs if ref)
        covered.update(refs)
        for ref in refs:
            claimants.setdefault(ref, []).append(story_id)
        if len(refs) > 1 and story_id not in declared:
            warnings.append(
                f"{story_id}: covers {len(refs)} analyzed stories "
                f"({', '.join(refs)}); confirm they are one behavior, or decompose the story"
            )
    # Shared ownership blurs failure attribution: an analyzed story is delivered by one
    # story. A plan-introduced foundation story simply omits `covers:` rather than
    # duplicating an ID that another story already owns.
    for story_id in analyzed_ids:
        owning = claimants.get(story_id, ())
        if len(owning) > 1:
            warnings.append(
                f"analyzed story {story_id} is claimed by {len(owning)} Manifest stories "
                f"({', '.join(owning)}); exactly one story owns it"
            )
    uncovered = [story_id for story_id in analyzed_ids if story_id not in covered]
    if uncovered:
        fatal.append(
            "analyzed stories are not delivered by any Manifest story: "
            + ", ".join(uncovered)
            + " — name each analyzed Story ID in the covers: field of the story "
            "that delivers it. A foundational story and the story implementing DATABASE.md own "
            "no analyzed story; their covers: is dropped, so name the Feature or Screen instead"
        )
    return tuple(fatal), tuple(warnings)


# ── Manifest serialization ──────────────────────────────────────────────────────────


def _node_list(node: object, name: str) -> tuple[str, ...]:
    value = getattr(node, "fields", {}).get(name, ())
    if isinstance(value, tuple):
        return tuple(str(item) for item in value if str(item).strip())
    text = str(value).strip()
    if not text:
        return ()
    return _split_interfaces(text) if name in _COMMA_ONLY_FIELDS else _split_list(text)


def stories_from_manifest(blocks: Sequence[object]) -> tuple[PlannedStory, ...]:
    """Project Manifest story nodes back into the deterministic planning model.

    Only nodes carrying a ``type:`` participate: the field is what marks a block as belonging to
    the story taxonomy rather than the legacy ``feature``/``story``/``spike``/``ac`` taxonomy, so
    a Manifest written before the restructure projects to an empty set and is left alone.
    """
    stories: list[PlannedStory] = []
    for node in blocks:
        story_type = str(getattr(node, "story_type", "") or "").strip().lower()
        if story_type not in STORY_TYPES:
            continue
        stories.append(
            PlannedStory(
                story_id=str(getattr(node, "block_id", "")),
                name=str(getattr(node, "name", "")),
                story_type=story_type,
                phase=int(getattr(node, "phase", 0) or 1),
                delivery_kind=str(getattr(node, "delivery_kind", "") or "capability"),
                acceptance_contract=bool(getattr(node, "has_acceptance_contract", False)),
                implements=", ".join(_node_list(node, "implements")),
                depends=tuple(str(dep) for dep in getattr(node, "depends", ())),
                provides=_node_list(node, "provides"),
                consumes=_node_list(node, "consumes"),
                stack=_node_list(node, "stack"),
                state=str(getattr(node, "state", "pending")),
                block=int(getattr(node, "block", 0) or 0),
                built=bool(getattr(node, "fields", {}).get("evidence")),
                fields={
                    key: ", ".join(value) if isinstance(value, tuple) else str(value)
                    for key, value in getattr(node, "fields", {}).items()
                    if key in _PASSTHROUGH_FIELDS
                },
            )
        )
    return tuple(stories)


#: Marker written into an over-target story's Manifest block. Over-target work is planned and
#: built; the marker is how the Commander sees the cost before spending it.
OVER_TARGET_MARKER = "over-target"


def computed_field_updates(
    stories: Sequence[PlannedStory],
) -> dict[str, dict[str, str | None]]:
    """Return the per-story Manifest updates carrying Zone C's computed schedule fields.

    ``size`` is the measured single-build-pass cost in tokens and ``budget`` carries
    ``over-target`` when that cost exceeds the target. Both are markers: nothing downstream
    refuses a story for either value.
    """
    return {
        story.story_id: {
            "stack_mode": story.stack_mode or None,
            "block": str(story.block),
            "size": str(story.size_tokens) if story.size_tokens else None,
            "budget": OVER_TARGET_MARKER if story.over_target else None,
        }
        for story in stories
    }


def _render_list(values: Sequence[str]) -> str:
    return ", ".join(values)


def render_story_block(story: PlannedStory, number: int) -> str:
    """Render one computed story as a Manifest block.

    ``type``, ``phase``, ``block``, and ``stack_mode`` are computed properties of the schedule and
    appear only here. ``depends`` is the declared edge set, re-emitted in the computed order.
    """
    lines = [
        f"## story {number}: {story.name or story.story_id}",
        f"id:           {story.story_id}",
    ]
    if story.fields.get("summary"):
        lines.append(f"summary:      {story.fields['summary']}")
    lines.append(f"type:         {story.story_type}")
    lines.append(f"kind:         {story.delivery_kind}")
    lines.append(f"phase:        {story.phase}")
    lines.append(f"block:        {story.block}")
    if story.implements:
        lines.append(f"implements:   {story.implements}")
    for key in ("covers", "accepts", "context", "rules", "copy", "scope", "feedback"):
        if story.fields.get(key):
            lines.append(f"{key + ':':<14}{story.fields[key]}")
    if story.fields.get("instructions"):
        # Block scalar, two-space body: the form ``build_plan`` reads, and the reason its field
        # scan inspects column-zero lines only.
        lines.append("instructions: |")
        lines.extend(
            f"  {body_line}" if body_line.strip() else ""
            for body_line in str(story.fields["instructions"]).splitlines()
        )
    if story.stack:
        lines.append(f"stack:        {_render_list(story.stack)}")
    if story.stack_mode:
        lines.append(f"stack_mode:   {story.stack_mode}")
    if story.size_tokens:
        lines.append(f"size:         {story.size_tokens}")
    if story.over_target:
        lines.append(f"budget:       {OVER_TARGET_MARKER}")
    if story.provides:
        lines.append(f"provides:     {_render_list(story.provides)}")
    if story.consumes:
        lines.append(f"consumes:     {_render_list(story.consumes)}")
    if story.depends:
        lines.append(f"depends:      {_render_list(story.depends)}")
    lines.append(f"acceptance:   {'yes' if story.acceptance_contract else 'no'}")
    lines.append("state:        pending")
    return "\n".join(lines)


def render_manifest(
    project: str,
    stories: Sequence[PlannedStory],
    blocks: Sequence[Block],
    *,
    updated: str = "",
    preamble: Mapping[str, str] | None = None,
) -> str:
    """Serialize the computed plan. Ordering and serialization are Python's job, never the model's.

    ``preamble`` carries the declaration's plan-level fields. The remaining preamble fields
    (``plan_hash``, ``applied_specs``) are set by the merge path on the parsed plan, which already
    owns them and does not need a second writer here.
    """
    header = [f"# MANIFEST: {project}"]
    if updated:
        header.append(f"updated:     {updated}")
    header.append("state:       approved")
    header.append(f"blocks:      {len(blocks)}")
    for key, value in (preamble or {}).items():
        if not str(value).strip():
            continue
        body = str(value).splitlines()
        if len(body) > 1:
            header.append(f"{key}: |")
            header.extend(f"  {line}" if line.strip() else "" for line in body)
        else:
            header.append(f"{key + ':':<13}{body[0]}")
    body = [render_story_block(story, index) for index, story in enumerate(stories, start=1)]
    return "\n".join(header) + "\n\n" + "\n\n".join(body) + "\n"
