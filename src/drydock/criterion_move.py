"""Move an out-of-order acceptance criterion to the later story that can satisfy it.

Blocks are self-contained: a story's criteria may use only what its own block or an earlier
block builds. A criterion that needs a later story's capability fails however its own story is
written, and no Blueprint diff can repair that without deleting coverage. Diagnose proposes the
move; this module decides whether the move is legal and performs it.

Whether a criterion needs a later capability is a model judgment and is not proved here. What is
proved is that the move cannot weaken anything: the criterion's text is carried byte for byte,
its id survives, its destination builds strictly later, its source keeps at least one criterion
and its Commander-governed gate, and both Blueprints still parse. The criterion's recorded failure
must be a refusal (:mod:`drydock.failure_class`): the product exited with an error where success
was required. A wrong answer means the capability exists and is a product defect. A wrong judgment costs one
block of delay, because the destination story grades the criterion when it builds.
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass
from pathlib import Path

from drydock.patch import Amendment

#: ``#### 3. Move dc-table-nesting to parser-tables``
_HEADING_RE = re.compile(r"(?m)^####\s+(?P<index>\d+)\.\s*(?P<summary>.+?)\s*$")
_FIELD_RES = {
    name: re.compile(rf"(?mi)^\s*(?:\*\*)?{name}:(?:\*\*)?\s*`?(?P<value>[^`\n]+?)`?\s*$")
    for name in ("Move", "From", "To", "Why")
}
_PROGRAMMATIC_HEADING_RE = re.compile(r"(?m)^##\s+Programmatic Acceptance\s*$")
_NEXT_SECTION_RE = re.compile(r"(?m)^##\s+\S")
BLUEPRINT_PREFIX = "blueprint/"


@dataclass(frozen=True)
class CriterionMove(Amendment):
    """Move one criterion, verbatim, from ``file`` to ``destination``.

    It is an :class:`Amendment` so approval, decision recording and reporting treat it like any
    other repair. ``diff`` is the rendered change to both files, for review only.
    """

    check_id: str = ""
    destination: str = ""

    @property
    def files(self) -> tuple[str, ...]:
        return (self.file, self.destination)


def parse_moves(section: str) -> tuple[CriterionMove, ...]:
    """Every ``Move:``/``From:``/``To:`` entry in a Repair Proposal, whether or not it is legal."""
    found: list[CriterionMove] = []
    headings = list(_HEADING_RE.finditer(section or ""))
    for index, heading in enumerate(headings):
        end = headings[index + 1].start() if index + 1 < len(headings) else len(section)
        block = section[heading.end() : end]
        fields = {name: pattern.search(block) for name, pattern in _FIELD_RES.items()}
        if not (fields["Move"] and fields["From"] and fields["To"]):
            continue
        found.append(
            CriterionMove(
                summary=heading.group("summary"),
                file=_blueprint_path(fields["From"].group("value")),
                why=fields["Why"].group("value").strip() if fields["Why"] else "",
                diff="",
                importance="important",
                check_id=fields["Move"].group("value").strip(),
                destination=_blueprint_path(fields["To"].group("value")),
            )
        )
    return tuple(found)


def _blueprint_path(value: str) -> str:
    name = re.sub(r"^[ab]/", "", value.strip()).lstrip("/")
    return name if name.startswith(BLUEPRINT_PREFIX) else BLUEPRINT_PREFIX + name


def _ac_span(text: str, check_id: str) -> tuple[int, int] | None:
    """The character span of one criterion block, including its trailing newline."""
    pattern = re.compile(
        rf"(?m)^=== AC {re.escape(check_id)} ===[ \t]*\n.*?^=== END AC {re.escape(check_id)} ===[ \t]*(?:\n|\Z)",
        re.DOTALL,
    )
    match = pattern.search(text)
    return (match.start(), match.end()) if match else None


def moved_texts(move: CriterionMove, source_text: str, destination_text: str) -> tuple[str, str]:
    """The two files after the move. Raises ``ValueError`` when either cannot take it."""
    span = _ac_span(source_text, move.check_id)
    if span is None:
        raise ValueError(f"{move.file} has no criterion {move.check_id}")
    block = source_text[span[0] : span[1]]
    if not block.endswith("\n"):
        block += "\n"
    end = span[1]
    if source_text[end : end + 1] == "\n" and source_text[span[0] - 2 : span[0]] == "\n\n":
        end += 1  # drop the separating blank line with the block
    source_after = source_text[: span[0]] + source_text[end:]

    heading = _PROGRAMMATIC_HEADING_RE.search(destination_text)
    if heading is None:
        raise ValueError(f"{move.destination} has no ## Programmatic Acceptance section")
    following = _NEXT_SECTION_RE.search(destination_text, heading.end())
    cut = following.start() if following else len(destination_text)
    head = destination_text[:cut].rstrip("\n") + "\n\n" + block
    tail = destination_text[cut:]
    destination_after = head + ("\n" + tail if tail else "")
    return source_after, destination_after


def validate_move(move: CriterionMove, target_dir: Path) -> str:
    """Return why ``move`` is illegal, or ``""`` when it may be applied to the current files."""
    try:
        _plan_move(move, target_dir)
    except ValueError as error:
        return str(error)
    return ""


def _plan_move(move: CriterionMove, target_dir: Path) -> tuple[str, str]:
    from drydock.acceptance import malformed_criteria, parse_programmatic_acceptance_text
    from drydock.build_plan import parse_build_plan
    from drydock.config import blueprint_dir_for
    from drydock.errors import SpecificationError
    from drydock.plan_verify import implements_of

    if move.file == move.destination:
        raise ValueError("source and destination are the same Blueprint")
    blueprint_dir = blueprint_dir_for(target_dir)
    source_name = move.file.removeprefix(BLUEPRINT_PREFIX)
    destination_name = move.destination.removeprefix(BLUEPRINT_PREFIX)
    for name in (source_name, destination_name):
        if "/" in name or not name.endswith(".md") or not (blueprint_dir / name).is_file():
            raise ValueError(f"{BLUEPRINT_PREFIX}{name} is not a Blueprint of this Target")
    try:
        plan = parse_build_plan(target_dir / "MANIFEST.md")
    except (OSError, SpecificationError) as error:
        raise ValueError(f"MANIFEST.md cannot be read: {error}") from error
    stories = [block for block in plan.blocks if block.block_type == "story"]
    owners = [story for story in stories if source_name in implements_of(story)]
    receivers = [story for story in stories if destination_name in implements_of(story)]
    if not owners or not receivers:
        missing = move.file if not owners else move.destination
        raise ValueError(f"no Manifest story implements {missing}")
    if any(story.computed_block is None for story in (*owners, *receivers)):
        raise ValueError("the Manifest block order is not computed")
    latest_owner = max(story.computed_block for story in owners)
    earliest_receiver = min(story.computed_block for story in receivers)
    if earliest_receiver <= latest_owner:
        receiver = min(receivers, key=lambda story: story.computed_block)
        raise ValueError(
            f"{move.destination} builds at block {earliest_receiver} in story "
            f"`{receiver.block_id}`, not after block {latest_owner}; a criterion moves only to "
            "a strictly later story"
        )

    source_text = (blueprint_dir / source_name).read_text(encoding="utf-8")
    destination_text = (blueprint_dir / destination_name).read_text(encoding="utf-8")
    try:
        before = parse_programmatic_acceptance_text(source_text, source=source_name)
        receiving = parse_programmatic_acceptance_text(destination_text, source=destination_name)
    except ValueError as error:
        raise ValueError(f"acceptance does not parse before the move: {error}") from error
    moving = next((check for check in before if check.check_id == move.check_id), None)
    if moving is None:
        raise ValueError(f"{move.file} has no criterion {move.check_id}")
    if any(check.check_id == move.check_id for check in receiving):
        raise ValueError(f"{move.destination} already has a criterion {move.check_id}")
    if len(before) < 2:
        raise ValueError(f"{move.file} would keep no acceptance criterion")
    _refuse_governed_gate(moving.code, owners, target_dir)
    _require_refusal(target_dir, source_name, move.check_id)

    source_after, destination_after = moved_texts(move, source_text, destination_text)
    after_source = parse_programmatic_acceptance_text(source_after, source=source_name)
    after_destination = parse_programmatic_acceptance_text(
        destination_after, source=destination_name
    )
    defects = malformed_criteria(after_source) + malformed_criteria(after_destination)
    if defects:
        raise ValueError("; ".join(item.rendered for item in defects))
    expected_source = {check.check_id for check in before} - {move.check_id}
    expected_destination = {check.check_id for check in receiving} | {move.check_id}
    if {check.check_id for check in after_source} != expected_source or {
        check.check_id for check in after_destination
    } != expected_destination:
        raise ValueError("the move changed criteria other than the one moved")
    arrived = next(check for check in after_destination if check.check_id == move.check_id)
    if (arrived.code, arrived.intent_lines, arrived.requirements) != (
        moving.code,
        moving.intent_lines,
        moving.requirements,
    ):
        raise ValueError(f"{move.check_id} did not arrive verbatim")
    return source_after, destination_after


def _refuse_governed_gate(code: str, owners, target_dir: Path) -> None:
    """A Commander-governed stage gate verifies its own story and never moves."""
    from drydock.errors import SpecificationError
    from drydock.story_guidance import load_guidance

    try:
        gates = load_guidance(target_dir).governed_gates
    except (OSError, ValueError, SpecificationError):
        return
    for story in owners:
        selectors = (story.block_id, *_covers(story))
        for selector in selectors:
            gate = gates.get(selector)
            if gate and all(token in code for token in gate):
                raise ValueError(
                    f"the criterion runs story `{story.block_id}`'s governed gate, which stays "
                    "with its story"
                )


def _require_refusal(target_dir: Path, blueprint: str, check_id: str) -> None:
    """Only a criterion the product refused with an error moves; a wrong answer is a defect."""
    from drydock.failure_class import REFUSED, classify_criterion

    found = classify_criterion(target_dir, blueprint, check_id)
    if found.kind != REFUSED:
        reason = (
            "no recorded failure log"
            if found.kind == "unknown"
            else f"its recorded failure is an assertion mismatch ({found.detail})"
        )
        raise ValueError(
            f"{check_id} has {reason}; a criterion moves only when the product refused its "
            "input with an error, which shows the capability is not yet built"
        )


def _covers(story) -> tuple[str, ...]:
    value = story.fields.get("covers", ())
    if isinstance(value, str):
        return tuple(item.strip() for item in value.split(",") if item.strip())
    return tuple(str(item) for item in value or ())


def with_review_diff(move: CriterionMove, target_dir: Path) -> CriterionMove:
    """``move`` carrying the unified diff of both files, for the operator's review."""
    from dataclasses import replace

    from drydock.config import blueprint_dir_for

    source_after, destination_after = _plan_move(move, target_dir)
    blueprint_dir = blueprint_dir_for(target_dir)
    diff = []
    for path, after in ((move.file, source_after), (move.destination, destination_after)):
        before = (blueprint_dir / path.removeprefix(BLUEPRINT_PREFIX)).read_text(encoding="utf-8")
        diff.extend(
            difflib.unified_diff(
                before.splitlines(),
                after.splitlines(),
                fromfile=f"a/{path}",
                tofile=f"b/{path}",
                lineterm="",
            )
        )
    return replace(move, diff="\n".join(diff) + "\n")


def apply_move(move: CriterionMove, target_dir: Path) -> str:
    """Re-validate against the files as they stand now and write both. ``""`` on success."""
    from drydock.config import blueprint_dir_for

    try:
        source_after, destination_after = _plan_move(move, target_dir)
    except ValueError as error:
        return f"criterion move did not validate: {error}"
    blueprint_dir = blueprint_dir_for(target_dir)
    try:
        (blueprint_dir / move.file.removeprefix(BLUEPRINT_PREFIX)).write_text(
            source_after, encoding="utf-8", newline="\n"
        )
        (blueprint_dir / move.destination.removeprefix(BLUEPRINT_PREFIX)).write_text(
            destination_after, encoding="utf-8", newline="\n"
        )
    except OSError as error:
        return f"cannot write the moved criterion: {error}"
    return ""
