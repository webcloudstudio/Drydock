"""``drydock plan create`` — LLM-driven authoring of the Blueprint and executable Manifest.

`plan create` implements the reviewed analysis in stages: one LLM call declares and freezes the
topology, bounded LLM batches author its typed Blueprint specifications, and Python serializes the
executable ``MANIFEST.md``. The Manifest is the single work graph: it carries build order, grouping,
and per-step prompt-assembly fields, so no separate build-ordering file is emitted. The module
parses the blocks, runs a deterministic integrity gate, and writes the files.

When a prior MANIFEST.md exists, Planning runs as an authoritative rewrite. Build provenance and
closed states survive only for specification files whose regenerated content has the recorded
sha256; changed specifications return to ``pending``. The model emits text; the module writes files.
Tests inject a fake runner and never spend API credits.
"""

from __future__ import annotations

import ast
import json
import os
import re
import sys
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from fnmatch import fnmatch
from hashlib import sha256 as _sha256
from pathlib import Path
from typing import Protocol, cast

from drydock import technology_stack
from drydock.acceptance import (
    AC_BARE_END_RE,
    AC_END_RE,
    AC_OPEN_RE,
    MalformedAcceptance,
    ProgrammaticAcceptance,
    acceptance_checks_from_text,
    body_is_a_complete_cut,
    escape_defects,
    fenced_acceptance_defect,
    numbered_case_selection,
    parse_programmatic_acceptance_text,
    selection_probe_reason,
    selector_recognition,
    split_fused_acceptance_boundary,
    uncalled_function_defect,
    unresolved_globals,
)
from drydock.acceptance_contract import FILENAME as ACCEPTANCE_CONTRACT_FILENAME
from drydock.acceptance_env import read_staged_assets, staged_asset_env_defects
from drydock.acceptance_oracle import (
    ordered_expectation_defects,
    process_readiness_defect,
)
from drydock.acceptance_requirements import (
    project_plan_requirement_decisions,
    recommend_external_declarations,
)
from drydock.artifact_blocks import (
    ARTIFACT_CLOSE_TOKEN,
    RESERVED_BLOCK_NAMESPACE,
    StrayText,
    emission_contract_lines,
    is_stray_text,
    pair_artifact_delimiters,
    parse_artifact_report,
    stray_reporter,
    wrap_artifact,
)
from drydock.build_plan import (
    AppliedSpecRecord,
    BuildPlan,
    build_relevant_sha256,
    build_relevant_text_sha256,
    disambiguate_manifest_ids,
    parse_build_plan,
    set_applied_specs,
    set_plan_state,
)
from drydock.compass_sources import normative_compass_sections
from drydock.config import build_dir_for, get_llm_provider
from drydock.database_contract import (
    SHARED_OWNER,
    DatabaseUse,
    database_contract_defects,
    declared_owners,
    derive_missing_dtos,
    legal_owner,
    parse_database_contract,
    parse_database_interface,
    render_database_interface,
    replace_database_interface,
    rewrite_illegal_owners,
    table_coverage_defects,
    validate_database_interfaces,
    validate_sqlite_schema,
)
from drydock.database_schema import (
    DATABASE_BLOCK,
    DATABASE_COMPACT_BLOCK,
    compact_declaration,
    merge_schema,
    merge_seeded_schema,
    seed_blueprint,
)
from drydock.decisions import (
    ARCHITECTURE_BLUEPRINT,
    DECISIONS_BLOCK,
    DECISIONS_FILENAME,
    Decision,
    load_decisions,
    parse_plan_decisions,
    questionnaire_decisions,
    reconcile_decisions,
    render_commander_guidance,
    validate_decision_blueprints,
    write_decisions,
)
from drydock.errors import (
    DrydockError,
    ErrorRecord,
    RecordedError,
    SpecificationError,
    clear_error_record,
    errors_path,
    write_error_record,
)
from drydock.exclude_files import ensure_exclude_file, load_excluded_filenames
from drydock.harness_exits import go_cli_defect
from drydock.llm import ClaudePromptSession, fatal_stop, run_prompt
from drydock.manifest_edit import batch_set_block_fields
from drydock.metadata import increment_version, set_build_state, set_sub_state, stamp_last
from drydock.override import (
    ANALYSIS_BLOCKER,
    PLAN_DECISION,
    WaivedGate,
    dedupe_waivers,
    stamp_override,
)
from drydock.paths import get_prompts_root, get_spec_template_dir
from drydock.plan_batch_context import batch_parts
from drydock.plan_blocked import (
    BLOCKED_BLOCK,
    PRODUCT_ERROR_TYPES,
    BlockedBlueprint,
    check_blocked,
    context_inputs,
    parse_blocked,
)
from drydock.plan_graph import PlanComputation, PlannedStory, specification_names
from drydock.plan_score import ArtifactDefect, PlanScore, score_plan
from drydock.plan_shape import OutputContract, ShapeDefect, check_contract, render_defects
from drydock.plan_topology import TOPOLOGY_BLOCK, parse_topology
from drydock.prompt_assembly import (
    PromptAssembly,
    contextual_fenced_parts,
    contextual_markdown_parts,
    estimate_tokens,
    fenced_body,
    lines_part,
    part,
    section_heading_part,
    system_preamble_part,
)
from drydock.prompt_context import prompt_source_header
from drydock.prompt_headers import prompt_header_for_file
from drydock.prompts import load_prompt
from drydock.rigging_contract import (
    FoundationContract,
    entry_owners,
    is_guidance,
    selected_contract_sections,
)
from drydock.source_material import SourceMaterialFile, discover_source_material
from drydock.source_roles import parse_source_roles, promote_imported_sources
from drydock.standard_artifacts import ensure_standard_artifacts, render_console
from drydock.story_guidance import FILENAME as STORY_GUIDANCE_FILENAME
from drydock.story_guidance import load_guidance as load_story_guidance

PROMPT_NAME = "plan_create"

# ``RESERVED_BLOCK_NAMESPACE`` keeps the nested ``=== AC <id> ===`` proof protocol out of the
# envelope grammar; see ``artifact_blocks`` for why both live on the same delimiter syntax.
_BLOCK_RE = re.compile(
    rf"=== (?!END ){RESERVED_BLOCK_NAMESPACE}(.+?) ===\n(.*?)\n=== END \1 ===", re.DOTALL
)
_OPEN_BLOCK_LINE_RE = re.compile(
    rf"^=== (?!END ){RESERVED_BLOCK_NAMESPACE}(?P<name>[^\n=]+?) ===\s*$", re.MULTILINE
)
_END_BLOCK_LINE_RE = re.compile(
    rf"^=== END {RESERVED_BLOCK_NAMESPACE}(?P<name>[^\n=]+?) ===\s*$", re.MULTILINE
)
# The invariant-boundary form (§30.4). The artifact name is typed once, at the open; the close is
# a constant token, so there is nothing in it for the artifact's own content to collide with. Both
# forms parse, so nothing already recorded stops parsing.
_INVARIANT_OPEN_LINE_RE = re.compile(
    rf"^===\s*BEGIN\s+ARTIFACT\s+{RESERVED_BLOCK_NAMESPACE}(?P<name>[^\n=]+?)\s*===\s*$"
)
_INVARIANT_END_LINE_RE = re.compile(r"^===\s*END\s+ARTIFACT\s*===\s*$")
_RESERVED_NAME_RE = re.compile(r"^(?:END\s+)?AC(?:\s|$)")

_DELIMITER_OPEN = "open"
_DELIMITER_CLOSE = "close"
_WRITE_CALL_RE = re.compile(
    r'<invoke name="Write">\s*'
    r'<parameter name="file_path">(?P<path>.*?)</parameter>\s*'
    r'<parameter name="content">(?P<content>.*?)</parameter>\s*'
    r"</invoke>",
    re.DOTALL,
)
_FUNCTION_WRAPPER_RE = re.compile(r"</?function_calls>\s*")
_QUALITY_RE = re.compile(r"^Quality:\s*(\S+)", re.MULTILINE)
_PLANNING_INSTRUCTIONS_RE = re.compile(r"^## Planning Instructions\s*$", re.MULTILINE)
#: A cited source path. ``*`` and ``?`` are accepted so a citation may name a family of source files
#: (``sources/FEATURE-CATALOG-*.md``) the way an author naturally abbreviates one; the pattern is
#: expanded against the discovered source material by :func:`_expand_source_citations`.
_SOURCE_CITATION_RE = re.compile(r"(?<![A-Za-z0-9_.\-*?])(sources/[A-Za-z0-9_./\-*?]+)")
_SHAPE_RE = re.compile(r"Project type:\s*`?([A-Za-z][\w-]*)`?", re.MULTILINE)
# Block names the LLM emits that are not authored Blueprint spec files.
_RESERVED_BLOCKS = frozenset({
    "MANIFEST.md",
    TOPOLOGY_BLOCK,
    "PLAN_CREATE_BLOCKED.txt",
    "PLAN_CREATE_ERROR.txt",
    BLOCKED_BLOCK,
    DECISIONS_BLOCK,
})
# Artifacts a planning agent may never emit. ``ACCEPTANCE.json`` is the Commander's governed
# release gate and ``STORY_GUIDANCE.json`` carries the governed story gates; between them they are
# the only things that can close a story ``closed/verified``. A plan that could write either would
# be authoring its own oracle, which is the whole failure this design removes. Derived guidance is
# written by ``analyze``, before any planning agent runs.
_NON_BLUEPRINT_ARTIFACTS = frozenset({
    "AGENTS.md",
    ACCEPTANCE_CONTRACT_FILENAME,
    STORY_GUIDANCE_FILENAME,
})

# Commander-owned inputs at the Target root. Plan reads them; no story implements one. A story
# whose ``implements:`` names one makes Stage 2 author a Blueprint under that name in
# ``blueprint/``, shadowing the input and displacing the Blueprint the story owed.
_TARGET_ROOT_INPUTS = frozenset({
    "METADATA.md",
    "COMPASS.md",
    "SEA_TRIALS.md",
    technology_stack.FILENAME,
})

_CONTRACT_FILES = ("MANIFEST_CONTRACT.md", "BLUEPRINTS_CONTRACT.md")

# Stage 2 gives the planning agent a small, exact work queue.  A bounded tranche prevents a large
# topology from inducing dozens of simultaneously opened artifact envelopes near the output limit.
_PLAN_BLUEPRINT_BATCH_SIZE = 5

# Story count is not capped. The ~100-story cap was a proxy for over-decomposition, but story
# sizing is now "one build pass" (see drydock.plan_stack), which has no opinion about how many
# stories a project contains: a correct 300-story project is plausible and would have been
# refused. Scale is answered with a stronger model, not a refusal to plan. A manageable number
# well under 100 remains the ideal, as guidance rather than a gate.
_OUTSIDE_TEXT_LIMIT = 100
_OUTSIDE_SPAN_LIMIT = 3
#: A prose-only reply is the model's objection to the task; show enough of it to read the
#: objection without opening the execution output.
_PROSE_REPLY_PREVIEW_LIMIT = 400
_OUTSIDE_FORBIDDEN_MARKERS = ("===", "<invoke", "<function_calls", "```", "~~~")
# Legal `parent:` block types per block type. A story or spike groups under a
# feature; an ac gates a story, a spike, or a feature group.
_PARENT_BLOCK_TYPES = {
    "story": frozenset({"feature"}),
    "spike": frozenset({"feature"}),
    "ac": frozenset({"story", "spike", "feature"}),
}

_FEEDBACK_FILENAME = "PLAN_COMPASS.md"
_REUSE_PROMPT_NAME = "plan_reuse"
_PLAN_MODE_LABELS = {
    "reuse-manifest-first": "REUSE mode: preserving existing Blueprint specs, regenerating MANIFEST.md",
    "full-rewrite": "OVERWRITE mode: regenerating Blueprint specs and MANIFEST.md from the analysis",
    "speckit-translate": "SPEC-KIT mode: translating imported Spec Kit sources into the Blueprint",
}
_SPECKIT_PROMPT_NAME = "plan_create_speckit"
_CONFORM_PROMPT_NAME = "plan_conform"
_TERMINAL_SECTIONS = (
    "Programmatic Acceptance",
    "User Acceptance",
    "Guardrails",
)
_TYPED_HEADING_RE = re.compile(r"^#\s+(?P<kind>[A-Za-z][A-Za-z0-9_-]*)\s*:\s*(?P<name>.+?)\s*$")
_HEADER_ROW_RE = re.compile(r"^\|\s*(?P<field>[^|]+?)\s*\|\s*(?P<value>.*?)\s*\|$")
_TERMINAL_SECTION_RE = re.compile(
    r"^## (?P<heading>Programmatic Acceptance|User Acceptance|Guardrails)\s*$"
    r".*?(?=^## |\Z)",
    re.MULTILINE | re.DOTALL,
)

_ROOT_TYPED_SPEC_FILES = frozenset({
    "ARCHITECTURE.md",
    "DATABASE.md",
    "UI-GENERAL.md",
    "HOMEPAGE.md",
})
_IGNORE_TYPED_SPEC_FILES = frozenset({
    "AGENTS.md",
    "ARCHITECTURE_compact.md",
    "ARCHITECTURE_compact.skip.md",
    "DATABASE_compact.md",
    "DATABASE_compact.skip.md",
})


class CompletedRun(Protocol):
    @property
    def ok(self) -> bool: ...

    text: str
    stderr: str
    execution_id: str


RunnerFn = Callable[..., CompletedRun]
TextCallback = Callable[[str], None]


@dataclass(frozen=True)
class PlanCreateResult:
    plan: BuildPlan
    target_dir: Path
    quarterdeck_dir: Path
    changed: bool
    authored_files: tuple[Path, ...] = ()
    warnings: tuple[str, ...] = ()
    execution_id: str | None = None
    waiver_execution_id: str | None = None
    plan_mode: str = ""
    conformed_files: tuple[Path, ...] = ()
    waivers: tuple[WaivedGate, ...] = ()
    #: The ``plan verify`` report when the written plan fails it; ``""`` when Build can run it.
    unbuildable: str = ""


@dataclass(frozen=True)
class PlanDeferredResult:
    """Recoverable planning handoff requiring Commander direction."""

    target_dir: Path
    error_record: ErrorRecord
    errors_path: Path
    detail: str
    initial_execution_id: str | None = None
    challenge_execution_id: str | None = None
    plan_mode: str = ""


@dataclass(frozen=True)
class ExistingSpec:
    path: Path
    filename: str
    file_type: str
    object_name: str
    header_fields: dict[str, str]
    body: str
    reusable: bool


@dataclass(frozen=True)
class OutsideTextSpan:
    """One non-whitespace span before, between, or after complete artifact blocks."""

    text: str
    previous_artifact: str | None
    next_artifact: str | None

    @property
    def normalized(self) -> str:
        return self.text.strip()

    @property
    def location(self) -> str:
        if self.previous_artifact is None:
            return f"before {self.next_artifact or 'the first artifact'}"
        if self.next_artifact is None:
            return f"after {self.previous_artifact}"
        return f"between {self.previous_artifact} and {self.next_artifact}"


class OutsideArtifactTextError(SpecificationError):
    """A structurally complete artifact batch contains text outside its blocks."""

    def __init__(
        self,
        *,
        blocks: dict[str, str],
        spans: tuple[OutsideTextSpan, ...],
        result: CompletedRun,
    ):
        self.blocks = blocks
        self.spans = spans
        if not blocks:
            reply = " ".join(" ".join(span.normalized for span in spans).split())
            preview = json.dumps(reply[:_PROSE_REPLY_PREVIEW_LIMIT], ensure_ascii=False)
            remaining = len(reply) - _PROSE_REPLY_PREVIEW_LIMIT
            suffix = f" … ({remaining} more characters)" if remaining > 0 else ""
            message = (
                "Plan generation failed: LLM output did not satisfy the artifact contract.\n"
                "  The reply contained no artifact blocks; the model answered in prose.\n"
                f"  reply: {preview}{suffix}\n"
                "  No Blueprint or Manifest artifacts were written."
            )
            super().__init__(_with_execution_evidence(message, result))
            return
        details = []
        for span in spans:
            preview = json.dumps(
                span.normalized[:_OUTSIDE_TEXT_LIMIT],
                ensure_ascii=False,
            )
            remaining = len(span.normalized) - _OUTSIDE_TEXT_LIMIT
            suffix = f" … ({remaining} more characters)" if remaining > 0 else ""
            details.append(f"  {span.location}: {preview}{suffix}")
        message = (
            "Plan generation failed: LLM output did not satisfy the artifact contract.\n"
            "  Non-whitespace text appeared outside delimited artifact blocks.\n"
            + "\n".join(details)
            + "\n  No Blueprint or Manifest artifacts were written."
        )
        super().__init__(_with_execution_evidence(message, result))


# ── Parsing ──────────────────────────────────────────────────────────────────────


def _parse_blocks(text: str) -> dict[str, str]:
    """Return block-name → stripped content from ``=== NAME ===`` delimiters."""
    return {m.group(1): m.group(2).strip() for m in _BLOCK_RE.finditer(text)}


def _repair_missing_leading_delimiter(text: str) -> str | None:
    """Recover a missing first ``=== NAME ===`` when the orphan END line is unambiguous.

    Claude occasionally emits the first artifact body and closing delimiter but drops the opening
    delimiter. Recover only when the output starts with body text and the first delimiter we can
    prove is an orphan ``=== END <name> ===`` line. Any ordinary prose preamble still fails.
    """
    if not text or text.lstrip().startswith("==="):
        return None

    # ``=== END AC <id> ===`` closes a criterion inside the body, never the artifact.
    first_end = next(
        (
            match
            for match in _END_BLOCK_LINE_RE.finditer(text)
            if not AC_END_RE.fullmatch(match.group(0).strip())
        ),
        None,
    )
    if first_end is None:
        return None

    leading = text[: first_end.start()]
    if not leading.strip():
        return None
    if any(
        "===" in line and not (AC_OPEN_RE.fullmatch(line) or AC_END_RE.fullmatch(line))
        for line in leading.splitlines()
    ):
        return None

    recovered_name = first_end.group("name").strip()
    remainder = text[first_end.end() :]
    if f"=== {recovered_name} ===" in remainder:
        return None

    leading_body = leading.rstrip("\n")
    repaired = f"=== {recovered_name} ===\n{leading_body}\n=== END {recovered_name} ==={remainder}"
    return repaired


def _execution_output_path(result: CompletedRun) -> str | None:
    artifacts = getattr(result, "artifacts", None)
    output_file = getattr(artifacts, "output_file", None)
    return str(output_file) if output_file else None


def _with_execution_evidence(message: str, result: CompletedRun) -> str:
    output_file = _execution_output_path(result)
    if output_file:
        return f"{message}\n  Execution output: {output_file}"
    return message


_AUTH_PHRASES = ("not logged in", "please run /login", "authentication_failed", "unauthenticated")


def _raise_llm_failure(command_name: str, detail: str, execution_id: str) -> None:
    detail_lower = detail.lower()
    if any(phrase in detail_lower for phrase in _AUTH_PHRASES):
        raise SpecificationError(
            f"Plan generation failed: claude CLI is not authenticated.\n"
            f"  Run: /login  (in the Claude Code session that will execute drydock)\n"
            f"  Then retry: drydock {command_name}\n"
            f"  Execution: {execution_id}"
        )
    msg = f"Plan generation failed: {command_name} LLM execution failed"
    if detail:
        msg += f"\n  Detail: {detail}"
    msg += f"\n  Execution: {execution_id}"
    raise SpecificationError(msg)


def _parse_strict_blocks(
    text: str,
    result: CompletedRun,
    on_defect: Callable[[str], None] | None = None,
    on_stray: Callable[[StrayText], None] | None = None,
) -> dict[str, str]:
    """Parse the required artifact block protocol, rejecting malformed artifacts individually.

    P-3 — *no gate may discard work that it did not judge*. A block whose boundaries could not be
    resolved is dropped by name, with its reason; the artifacts parsed either side of it are
    untouched. The original behaviour discarded the whole response, which cost 19 Blueprints and
    eight LLM calls on CommonMark ``20260811.215210`` (D-008). Only a response from which nothing
    survived is rejected whole, and it names the artifacts it dropped.

    Short narration around a response whose artifact occurrences all open and close is
    discarded and reported through ``on_stray``; other outside text still raises.
    """
    repaired = _repair_missing_leading_delimiter(text)
    if repaired is not None:
        text = repaired
    blocks, spans = _parse_strict_blocks_by_line(text, result)
    damaged = _damaged_block_names(blocks)
    for name, reason in damaged.items():
        blocks.pop(name, None)
        if on_defect is not None:
            on_defect(f"{name}: {reason}")
    if damaged and not blocks:
        detail = "\n".join(
            f"  Delimiter pairing mismatch: {name} — {reason}" for name, reason in damaged.items()
        )
        raise SpecificationError(
            _with_execution_evidence(
                "Plan generation failed: LLM output did not satisfy the artifact contract.\n"
                f"{detail}\n"
                "  Every file must be wrapped in a paired open/END delimiter.\n"
                "  No Blueprint or Manifest artifacts were written.",
                result,
            )
        )
    if spans:
        if not _artifact_delimiters_are_complete(text, blocks) or not all(
            is_stray_text(span.text) for span in spans
        ):
            raise OutsideArtifactTextError(blocks=blocks, spans=spans, result=result)
        if on_stray is not None:
            for span in spans:
                on_stray(StrayText(where=span.location, text=span.normalized))
    return blocks


def _defect_reporter(on_text: Callable[[str], None] | None) -> Callable[[str], None] | None:
    """Surface a dropped artifact without stopping the pass."""
    if on_text is None:
        return None
    return lambda detail: on_text(f"[plan] artifact rejected — {detail}\n")


def _damaged_block_names(blocks: dict[str, str]) -> dict[str, str]:
    """Name every parsed block whose body still holds an artifact delimiter, and why.

    Under the protocol a delimiter never appears inside a file. One that survives into a body means
    the recovery rules could not resolve the boundary — the model restarted an artifact, nested
    one inside another, or dropped an END between two files — and the block that absorbed it is
    not the file it claims to be. That block is the one the parser judged, so it is the only one
    that pays.
    """
    damaged: dict[str, str] = {}
    for name, body in blocks.items():
        for line in body.splitlines():
            if _classify_delimiter(line) is not None:
                damaged[name] = f"`{line.strip()}` appears inside its body"
                break
    return damaged


def _parse_strict_blocks_by_line(
    text: str, result: CompletedRun
) -> tuple[dict[str, str], tuple[OutsideTextSpan, ...]]:
    blocks: dict[str, str] = {}
    current_name: str | None = None
    current_body: list[str] = []
    outside: list[str] = []
    outside_spans: list[OutsideTextSpan] = []
    previous_name: str | None = None
    saw_delimiter = False

    lines = text.splitlines(keepends=True)
    for index, line in enumerate(lines):
        classified = _classify_delimiter(line)
        kind = classified[0] if classified else None
        marker_name = classified[1] if classified else None
        if current_name is None:
            opening_name: str | None = None
            if kind == _DELIMITER_OPEN:
                opening_name = marker_name
            elif (
                kind == _DELIMITER_CLOSE
                and marker_name is not None
                and marker_name != previous_name
                and not _contains_delimiter_line(outside)
                and _is_orphan_artifact_opener(lines, index=index, name=marker_name)
            ):
                # `=== END X ===` with no open block and no later `=== X ===` can only be the
                # opening delimiter the model transposed; its later END closes the block.
                opening_name = marker_name
            if opening_name is not None:
                outside_text = "".join(outside)
                if outside_text.strip():
                    outside_spans.append(
                        OutsideTextSpan(
                            text=outside_text,
                            previous_artifact=previous_name,
                            next_artifact=opening_name,
                        )
                    )
                current_name = opening_name
                current_body = []
                outside = []
                saw_delimiter = True
                continue
            outside.append(line)
            continue
        if kind == _DELIMITER_CLOSE and marker_name in (None, current_name):
            _record_block(blocks, current_name, current_body, result)
            previous_name = current_name
            current_name = None
            current_body = []
            saw_delimiter = True
            continue
        if (
            kind == _DELIMITER_CLOSE
            and not _contains_delimiter_line(current_body)
            and _closes_the_open_block(lines, index=index)
        ):
            # §30.2 — a close that names the wrong artifact is still a close. Recognise it by
            # position and let the pairing report name both markers, rather than reading it as a
            # new block the model never opened and failing on a name it never wrote.
            _record_block(blocks, current_name, current_body, result)
            previous_name = current_name
            current_name = None
            current_body = []
            saw_delimiter = True
            continue
        if (
            kind == _DELIMITER_CLOSE
            and marker_name is not None
            and not _contains_delimiter_line(current_body)
            and _is_transposed_artifact_boundary(
                lines,
                index=index,
                current_name=current_name,
                next_name=marker_name,
            )
        ):
            _record_block(blocks, current_name, current_body, result)
            previous_name = current_name
            current_name = marker_name
            current_body = []
            saw_delimiter = True
            continue
        current_body.append(line)

    if current_name is not None:
        _record_block(blocks, current_name, current_body, result)
        previous_name = current_name
        saw_delimiter = True

    outside_text = "".join(outside)
    if outside_text.strip():
        outside_spans.append(
            OutsideTextSpan(
                text=outside_text,
                previous_artifact=previous_name,
                next_artifact=None,
            )
        )
    return (blocks if saw_delimiter else {}), tuple(outside_spans)


def _record_block(
    blocks: dict[str, str],
    name: str,
    body: list[str],
    result: CompletedRun,
) -> None:
    """Use the last draft of a filename; ordinary pairing and content checks still apply."""
    blocks[name] = "".join(body).strip()


def _classify_delimiter(line: str) -> tuple[str, str | None] | None:
    """Return ``(kind, name)`` for an artifact delimiter line, or ``None`` for content.

    The invariant forms are tested first: ``=== END ARTIFACT ===`` also matches the named-close
    grammar with the name ``ARTIFACT``, and ``=== BEGIN ARTIFACT X ===`` also matches the open
    grammar with the name ``BEGIN ARTIFACT X``. An invariant close carries no name, which is the
    whole point of it (§30.4).

    ``RESERVED_BLOCK_NAMESPACE`` is re-checked against the extracted name: the invariant patterns
    lead with ``\\s*``, which backtracks to empty and lets the guard read the leading space rather
    than the name. Keeping the nested ``=== AC <id> ===`` proof protocol out of the envelope
    grammar is what stops a criterion collapsing the Blueprint that carries it.
    """
    stripped = line.strip()
    if _INVARIANT_END_LINE_RE.match(stripped):
        return (_DELIMITER_CLOSE, None)
    invariant_open = _INVARIANT_OPEN_LINE_RE.match(stripped)
    if invariant_open:
        return _guarded_delimiter(_DELIMITER_OPEN, invariant_open.group("name"))
    end_match = _END_BLOCK_LINE_RE.match(stripped)
    if end_match:
        return _guarded_delimiter(_DELIMITER_CLOSE, end_match.group("name"))
    open_match = _OPEN_BLOCK_LINE_RE.match(stripped)
    if open_match:
        return _guarded_delimiter(_DELIMITER_OPEN, open_match.group("name"))
    return None


def _guarded_delimiter(kind: str, raw_name: str) -> tuple[str, str | None] | None:
    name = raw_name.strip()
    if _RESERVED_NAME_RE.match(name):
        return None
    return (kind, name)


def _closes_the_open_block(lines: list[str], *, index: int) -> bool:
    """Whether a name-mismatched close terminates the open block rather than starting a new one.

    The same line spells two different accidents. ``=== END next ===`` written in place of
    ``=== END current ===`` plus ``=== next ===`` is a transposed boundary: real content follows
    it and belongs to ``next``. ``=== END COMPASS ===`` written in place of
    ``=== END COMPASS.md ===`` is a misnamed close: nothing follows it but the next artifact's
    opener, or the end of the response.

    Position is the only thing that can separate them. The close's name is a checksum on the open,
    and fuzzy-matching the two would throw away the property that makes an unclosed container
    detectable at all (§30.2).
    """
    for later_line in lines[index + 1 :]:
        if not later_line.strip():
            continue
        return _classify_delimiter(later_line) is not None
    return True


def _contains_delimiter_line(chunk: list[str]) -> bool:
    """Whether accumulated lines already hold a delimiter, which makes any recovery ambiguous."""
    return any(_classify_delimiter(line) is not None for line in chunk)


def _is_orphan_artifact_opener(lines: list[str], *, index: int, name: str) -> bool:
    """Whether an ``=== END X ===`` line with no block open is really X's opening delimiter.

    Recover only when no later ``=== X ===`` opening delimiter exists. With no block open, an END
    line cannot close anything, so the model dropped the opener; the block runs to the next
    delimiter that closes it. A later opener means the model instead restarted the artifact, which
    stays ambiguous and is rejected by the pairing check.
    """
    return not _has_later_opening_delimiter(lines, index=index, name=name)


def _is_transposed_artifact_boundary(
    lines: list[str],
    *,
    index: int,
    current_name: str,
    next_name: str,
) -> bool:
    """Recognize ``END next`` used in place of ``END current`` + ``open next``.

    Recover only when no later opening delimiter for the candidate next artifact exists. Under the
    artifact protocol an END delimiter never appears inside a body, so a mismatched END is a
    boundary. A later opener for the same name means the model restarted the artifact instead:
    that stays ambiguous, remains body text, and is rejected by the pairing check.
    """
    if next_name == current_name:
        return False
    return not _has_later_opening_delimiter(lines, index=index, name=next_name)


def _has_later_opening_delimiter(lines: list[str], *, index: int, name: str) -> bool:
    for later_line in lines[index + 1 :]:
        classified = _classify_delimiter(later_line)
        if classified is not None and classified == (_DELIMITER_OPEN, name):
            return True
    return False


def _parse_write_call_blocks(text: str, target_dir: Path, blueprint_dir: Path) -> dict[str, str]:
    """Recover artifacts from Claude's non-executed ``Write`` call transcript.

    Claude occasionally returns tool-call XML despite being invoked without tools.  The calls are
    not executed, but their content is a complete artifact set.  Accept only paths within the
    active Blueprint plus the target's two plan artifacts; ignore every other simulated write.
    """
    target_root = target_dir.resolve()
    blueprint_root = blueprint_dir.resolve()
    blocks: dict[str, str] = {}
    cursor = 0
    saw_write = False
    for match in _WRITE_CALL_RE.finditer(text):
        if _outside_text_in_write_transcript(
            text[cursor : match.start()], after_artifacts=saw_write
        ):
            raise SpecificationError("Text appeared outside simulated Write artifacts.")
        try:
            path = Path(match.group("path").strip()).expanduser().resolve()
        except OSError:
            continue
        content = match.group("content").strip()
        if path.parent == target_root and path.name in {"MANIFEST.md", TOPOLOGY_BLOCK}:
            name = path.name
        elif path.is_relative_to(blueprint_root):
            name = path.relative_to(blueprint_root).as_posix()
        else:
            continue
        if name in blocks:
            raise SpecificationError(f"Duplicate simulated Write artifact: {name}")
        blocks[name] = content
        cursor = match.end()
        saw_write = True
    if saw_write and _outside_text_in_write_transcript(text[cursor:], after_artifacts=True):
        raise SpecificationError("Text appeared outside simulated Write artifacts.")
    return blocks


def _outside_text_in_write_transcript(text: str, *, after_artifacts: bool) -> bool:
    stripped = _FUNCTION_WRAPPER_RE.sub("", text)
    return _has_substantive_outside_text(stripped, after_artifacts=after_artifacts)


def _has_substantive_outside_text(text: str, *, after_artifacts: bool) -> bool:
    del after_artifacts
    return bool(text.strip())


#: Any artifact header, anchored or not. A parsed body must never contain one: when a
#: response is cut mid-artifact and resumes by restarting that artifact, ``_BLOCK_RE``
#: spans from the first header to the first ``=== END ===``, swallowing the truncated
#: attempt and the restart into one block that still pairs 1:1.
#: The ``AC`` guard sits after the optional ``END`` so it rejects both ``=== AC <id> ===`` and
#: ``=== END AC <id> ===``. Without it every Blueprint body carrying a criterion looks like an
#: absorbed artifact and is dropped as damaged.
_HEADER_ANYWHERE_RE = re.compile(rf"=== {RESERVED_BLOCK_NAMESPACE}(?:END )?(?P<name>[^=\n]+?) ===")
#: An invariant-form header carries its name behind a fixed lead-in. Stripped so an embedded
#: header is reported under the artifact's own name in both grammars.
_INVARIANT_HEADER_LEAD_RE = re.compile(r"^BEGIN\s+ARTIFACT\s+")


def _embedded_artifact_headers(body: str) -> set[str]:
    """Artifact headers found inside a parsed body, by artifact name, in either grammar."""
    return {
        _INVARIANT_HEADER_LEAD_RE.sub("", match.group("name").strip())
        for match in _HEADER_ANYWHERE_RE.finditer(body)
    }


def _artifact_delimiter_defects(text: str, blocks: dict[str, str]) -> tuple[str, ...]:
    """Report artifacts silently dropped by the parser, or whose body absorbed another.

    Two structural failures survive the parser and reach the Blueprint as damage.

    An artifact opened but never closed is dropped entirely: ``_BLOCK_RE`` pairs on a
    backreference, so an opener with no ``=== END ===`` matches nothing and the whole
    specification vanishes from the response without a word.

    An artifact header inside a parsed body means the response was cut mid-artifact and
    resumed by restarting it. ``_BLOCK_RE`` then spans from the first header to the first
    ``=== END ===``, swallowing the truncated attempt and its retry into one block that
    still pairs 1:1 and still counts as present.

    Deliberately narrow: missing leading and trailing delimiters have their own recovery
    paths, orphan END lines are already rejected by ``_reject_unpaired_end_delimiters``,
    and none of this measures size.
    """
    defects: list[str] = []

    pairing = pair_artifact_delimiters(text)
    for name in sorted({name for name in pairing.unclosed if name not in blocks}):
        defects.append(
            f"`{name}` opens but never closes, so it was dropped from the response entirely; "
            "every artifact that opens must close"
        )

    for name, body in blocks.items():
        embedded = sorted(_embedded_artifact_headers(body))
        if embedded:
            defects.append(
                f"`{name}` contains an artifact header inside its body "
                f"({', '.join(f'`{found}`' for found in embedded)}); the response was cut "
                "mid-artifact and its truncated attempt was absorbed into this block"
            )
    return tuple(defects)


def _artifact_delimiters_are_complete(text: str, blocks: dict[str, str]) -> bool:
    """Whether every occurrence closes, allowing later drafts of a parsed filename."""
    pairing = pair_artifact_delimiters(text)
    return bool(blocks) and not pairing.unclosed and set(pairing.closed) == set(blocks)


def _outside_text_is_waiver_eligible(
    spans: tuple[OutsideTextSpan, ...],
    *,
    text: str,
    blocks: dict[str, str],
) -> bool:
    """Whether bounded outside text may be submitted for semantic waiver."""
    if not spans or len(spans) > _OUTSIDE_SPAN_LIMIT:
        return False
    if not _artifact_delimiters_are_complete(text, blocks):
        return False
    # The plan artifact is last: `TOPOLOGY.md` for a declaration, `MANIFEST.md` for the reuse and
    # Spec Kit prompts, which still emit the plan directly.
    if tuple(blocks)[-1] not in {"MANIFEST.md", TOPOLOGY_BLOCK}:
        return False
    normalized = [span.normalized for span in spans]
    if sum(len(text) for text in normalized) > _OUTSIDE_TEXT_LIMIT:
        return False
    lowered = "\n".join(normalized).lower()
    return not any(marker.lower() in lowered for marker in _OUTSIDE_FORBIDDEN_MARKERS)


def _outside_text_waiver_evidence(
    spans: tuple[OutsideTextSpan, ...],
    *,
    artifact_count: int,
) -> str:
    """Render bounded, quoted evidence for the waiver judge."""
    total = sum(len(span.normalized) for span in spans)
    lines = [
        "FAILURE_CLASS: outside-artifact-text",
        "STRUCTURE_VALID: true",
        "PLAN_VALID: true",
        f"ARTIFACT_COUNT: {artifact_count}",
        f"OUTSIDE_TEXT_TOTAL_CHARACTERS: {total}",
        f"OUTSIDE_TEXT_SPANS: {len(spans)}",
    ]
    for index, span in enumerate(spans, start=1):
        lines += [
            "",
            f"SPAN {index}:",
            f"  LOCATION: {span.location}",
            f"  TEXT_JSON: {json.dumps(span.normalized, ensure_ascii=False)}",
        ]
    return "\n".join(lines)


def _read_if(path: Path) -> str | None:
    return path.read_text(encoding="utf-8") if path.is_file() else None


# ── Replan state merge ─────────────────────────────────────────────────────────


def _file_sha256(path: Path) -> str:
    return _sha256(path.read_bytes()).hexdigest()


def _load_prior_plan_state(
    plan_path: Path,
) -> tuple[dict[str, AppliedSpecRecord], dict[str, tuple[str, str | None]]]:
    """Parse an existing MANIFEST.md and extract preservation state.

    Returns (applied_specs, {block_id → (state, finding)}). Returns empty dicts
    only when the manifest does not exist. Invalid existing Manifests abort before
    planning mutates any Target artifact. ``finding`` is non-None
    only for spike blocks that carry a non-empty finding text.
    """
    if not plan_path.is_file():
        return {}, {}
    from drydock.manifest import DrydockManifest

    prior = DrydockManifest.load(plan_path)
    block_states: dict[str, tuple[str, str | None]] = {}
    for block in prior.blocks:
        finding: str | None = None
        if block.block_type == "spike":
            raw = block.fields.get("finding")
            if isinstance(raw, tuple):
                raw = ", ".join(str(r) for r in raw)
            finding = str(raw).strip() if raw else None
            if not finding:
                finding = None
        block_states[block.block_id] = (block.state, finding)
    blueprint_dir = plan_path.parent / "blueprint"
    applied_specs: dict[str, AppliedSpecRecord] = {}
    for name, record in prior.applied_specs.items():
        build_digest = record.build_sha256
        spec_path = blueprint_dir / name
        if not build_digest and spec_path.is_file() and _file_sha256(spec_path) == record.sha256:
            build_digest = build_relevant_sha256(spec_path)
        applied_specs[name] = AppliedSpecRecord(
            path=record.path,
            sha256=record.sha256,
            commit=record.commit,
            applied_by=record.applied_by,
            applied_at=record.applied_at,
            build_sha256=build_digest,
            database_operations=record.database_operations,
        )
    return applied_specs, block_states


def _spec_is_dirty(
    spec_name: str,
    blueprint_dir: Path,
    applied_specs: dict[str, AppliedSpecRecord],
) -> bool:
    """Return True if the Blueprint file has changed since it was applied.

    A file with no applied_specs entry has never been applied — not dirty.
    A deleted file that was previously applied is dirty.
    """
    record = applied_specs.get(spec_name)
    if record is None:
        return False
    spec_path = blueprint_dir / spec_name
    if not spec_path.is_file():
        return True
    if _file_sha256(spec_path) == record.sha256:
        return False
    return not (record.build_sha256 and build_relevant_sha256(spec_path) == record.build_sha256)


def _merge_prior_state(
    plan_path: Path,
    blueprint_dir: Path,
    prior_applied_specs: dict[str, AppliedSpecRecord],
    prior_block_states: dict[str, tuple[str, str | None]],
) -> None:
    """Carry forward execution state from a prior MANIFEST.md into the freshly written one.

    Rules applied in order:
    - ``applied_specs`` is restored verbatim — the graph database is never regenerated.
    - A block whose prior state is ``pending`` receives no update.
    - A block whose implements: files are all build-relevantly clean carries its prior
      state and, for spikes, its prior ``finding``.
    - A block with any dirty implements: file is left at ``pending``; the LLM will re-apply it.
    """
    if prior_applied_specs:
        set_applied_specs(plan_path, prior_applied_specs)

    if not prior_block_states:
        return

    new_plan = parse_build_plan(plan_path)
    updates: dict[str, dict[str, str | None]] = {}

    for block in new_plan.blocks:
        prior_state, prior_finding = prior_block_states.get(block.block_id, ("pending", None))

        if prior_state == "pending":
            if block.block_type == "spike" and prior_finding:
                updates[block.block_id] = {"finding": prior_finding}
            continue

        implements = block.fields.get("implements", ())
        if isinstance(implements, str):
            implements = (implements,)

        governed = tuple(str(spec) for spec in implements if spec)
        dirty = not governed or any(
            spec not in prior_applied_specs
            or _spec_is_dirty(spec, blueprint_dir, prior_applied_specs)
            for spec in governed
        )

        block_updates: dict[str, str | None] = {}
        if not dirty:
            block_updates["state"] = prior_state
        if block.block_type == "spike" and prior_finding:
            block_updates["finding"] = prior_finding

        if block_updates:
            updates[block.block_id] = block_updates

    batch_set_block_fields(plan_path, updates)


def _collect_sources(
    blueprint_dir: Path, *, excluded_filenames: frozenset[str] = frozenset()
) -> list[Path]:
    return [
        entry.path
        for entry in discover_source_material(blueprint_dir, excluded_filenames=excluded_filenames)
        if entry.text is not None
    ]


def _expand_source_citations(
    cited: set[str], available: set[str]
) -> tuple[set[str], list[str], list[str]]:
    """Resolve cited source paths against the discovered material.

    Returns ``(resolved, missing, empty_patterns)``. A citation naming a single file resolves to
    itself and is reported in ``missing`` when no such file was imported. A citation carrying a
    ``*`` or ``?`` wildcard resolves to every source file it matches, and is reported in
    ``empty_patterns`` when it matches none — a pattern that matches nothing is an unsatisfiable
    evidence reference exactly as a missing filename is, but it needs its own wording so the
    Commander sees the pattern rather than a path fragment.
    """
    resolved: set[str] = set()
    missing: list[str] = []
    empty_patterns: list[str] = []
    for citation in cited:
        if any(character in citation for character in "*?"):
            matched = {path for path in available if fnmatch(path, citation)}
            if matched:
                resolved |= matched
            else:
                empty_patterns.append(citation)
        elif citation in available:
            resolved.add(citation)
        else:
            missing.append(citation)
    return resolved, sorted(missing), sorted(empty_patterns)


def _source_evidence_bundle(
    blueprint_dir: Path,
    analysis_text: str,
    *,
    excluded_filenames: frozenset[str],
) -> list[SourceMaterialFile] | None:
    """Return every readable source; Analyze guides interpretation, not visibility."""
    del analysis_text
    return [
        entry
        for entry in discover_source_material(blueprint_dir, excluded_filenames=excluded_filenames)
        if entry.text is not None
    ]


def _collect_changes(
    blueprint_dir: Path, *, excluded_filenames: frozenset[str] = frozenset()
) -> list[Path]:
    from drydock.config import change_ticket_directory_for

    changes_dir = change_ticket_directory_for(blueprint_dir.parent)
    if not changes_dir.is_dir():
        return []
    return sorted(
        p for p in changes_dir.glob("*.md") if p.is_file() and p.name not in excluded_filenames
    )


def _is_typed_blueprint_filename(name: str) -> bool:
    if name in _IGNORE_TYPED_SPEC_FILES or "_compact." in name:
        return False
    if name in _ROOT_TYPED_SPEC_FILES:
        return True
    return bool(
        name.startswith("FEATURE-")
        or name.startswith("SCREEN-")
        or name.startswith("AC-")
        or "-AC.md" in name
        or "-AC-" in name
    )


def _default_file_type(name: str) -> str | None:
    if name in _ROOT_TYPED_SPEC_FILES:
        return name.removesuffix(".md")
    if name.startswith("FEATURE-"):
        return "FEATURE"
    if name.startswith("SCREEN-"):
        return "SCREEN"
    if name.startswith("AC-") or "-AC.md" in name or "-AC-" in name:
        return "AC"
    return None


def _default_object_name(name: str) -> str:
    if name == "ARCHITECTURE.md":
        return "Architecture"
    if name == "DATABASE.md":
        return "Database"
    if name == "UI-GENERAL.md":
        return "Shared UI"
    if name == "HOMEPAGE.md":
        return "Homepage"
    stem = name.removesuffix(".md")
    for prefix in ("FEATURE-", "SCREEN-", "AC-"):
        if stem.startswith(prefix):
            stem = stem[len(prefix) :]
            break
    stem = stem.replace("-AC", "").replace("AC-", "")
    return stem.replace("-", " ").strip() or stem


def _split_spec_structure(text: str) -> tuple[str | None, dict[str, str], str]:
    lines = text.splitlines()
    heading: str | None = None
    start = 0
    for idx, line in enumerate(lines):
        if line.startswith("# "):
            heading = line.strip()
            start = idx + 1
            break
    if heading is None:
        return None, {}, text.strip()

    header_fields: dict[str, str] = {}
    body_start = len(lines)
    for idx in range(start, len(lines)):
        line = lines[idx]
        if line.startswith("## "):
            body_start = idx
            break
        match = _HEADER_ROW_RE.match(line.strip())
        if match:
            header_fields[match.group("field").strip()] = match.group("value").strip()
    body = "\n".join(lines[body_start:]).strip()
    return heading, header_fields, body


def _parse_existing_spec(path: Path) -> ExistingSpec:
    text = path.read_text(encoding="utf-8")
    heading, header_fields, body = _split_spec_structure(text)
    match = _TYPED_HEADING_RE.match(heading or "")
    file_type = (
        match.group("kind") if match else (_default_file_type(path.name) or "FEATURE")
    ).strip()
    object_name = match.group("name").strip() if match else _default_object_name(path.name)
    reusable = bool(
        match
        or header_fields
        or any(f"## {section}" in text for section in _TERMINAL_SECTIONS)
        or body.startswith("## ")
        or text.strip()
    )
    return ExistingSpec(
        path=path,
        filename=path.name,
        file_type=file_type,
        object_name=object_name,
        header_fields=header_fields,
        body=body,
        reusable=reusable,
    )


def _collect_existing_typed_specs(
    blueprint_dir: Path, *, excluded_filenames: frozenset[str] = frozenset()
) -> list[ExistingSpec]:
    specs: list[ExistingSpec] = []
    for path in sorted(blueprint_dir.glob("*.md")):
        if path.name in excluded_filenames or not _is_typed_blueprint_filename(path.name):
            continue
        specs.append(_parse_existing_spec(path))
    return specs


def _discard_unbuilt_specs(
    blueprint_dir: Path,
    applied_specs: dict[str, AppliedSpecRecord],
    *,
    excluded_filenames: frozenset[str] = frozenset(),
) -> list[str]:
    """Delete every typed Blueprint spec whose story has not been built.

    A spec is *built* when ``drydock build`` recorded it in the Manifest's
    ``applied_specs`` after a block completed without failing. Delivered code depends
    on those specs, so a replan preserves them; everything else is prior plan output
    that the replan regenerates. Scope matches ``_collect_existing_typed_specs``:
    top-level typed specs only, never ``sources/`` or ``changes/``.

    Returns the deleted filenames, sorted.
    """
    discarded: list[str] = []
    for path in sorted(blueprint_dir.glob("*.md")):
        if path.name in excluded_filenames or not _is_typed_blueprint_filename(path.name):
            continue
        if path.name in applied_specs:
            continue
        path.unlink()
        discarded.append(path.name)
    return discarded


def _is_speckit_source(blueprint_dir: Path) -> bool:
    """True when blueprint/sources/ holds a Spec Kit tree from ``import --format speckit``."""
    sources_dir = blueprint_dir / "sources"
    if (sources_dir / "memory" / "constitution.md").is_file():
        return True
    return any(sources_dir.glob("specs/*/spec.md"))


def _is_reuse_candidate(specs: list[ExistingSpec]) -> bool:
    if not specs:
        return False
    reusable = sum(1 for spec in specs if spec.reusable)
    if reusable == 0:
        return False
    if any(spec.filename in {"ARCHITECTURE.md", "DATABASE.md", "UI-GENERAL.md"} for spec in specs):
        return True
    return reusable >= 2


def _normalize_version(existing: str, today: str) -> str:
    today_compact = today.replace("-", "")
    match = re.fullmatch(r"(?P<date>\d{8})\s+V(?P<rev>\d+)", existing.strip())
    if match and match.group("date") == today_compact:
        return f"{today_compact} V{int(match.group('rev')) + 1}"
    return f"{today_compact} V1"


def _normalize_description(value: str | None, object_name: str) -> str:
    text = (value or "").strip()
    if not text:
        text = f"{object_name} specification."
    if text[-1:] not in ".!?":
        text += "."
    return text


def _default_phase(spec: ExistingSpec) -> str:
    if spec.filename in {"ARCHITECTURE.md", "DATABASE.md"}:
        return "1"
    if spec.filename == "UI-GENERAL.md" or spec.file_type == "FEATURE":
        return "2"
    if spec.file_type == "SCREEN":
        return "3"
    return spec.header_fields.get("Phase", "").strip()


def _render_terminal_section(heading: str, content: str | None) -> str:
    body = (content or "").strip() or "- None."
    return f"## {heading}\n\n{body.strip()}\n"


def _extract_terminal_section(text: str, heading: str) -> str | None:
    match = re.search(
        rf"^## {re.escape(heading)}\s*$.*?(?=^## |\Z)",
        text,
        re.MULTILINE | re.DOTALL,
    )
    if match is None:
        return None
    lines = match.group(0).splitlines()
    return "\n".join(lines[1:]).strip()


def _strip_terminal_sections(text: str) -> str:
    return _TERMINAL_SECTION_RE.sub("", text).strip()


def _strip_retired_questions(text: str) -> str:
    """Remove legacy Blueprint Questions without touching acceptance sections."""
    return re.sub(
        r"^## Questions\s*$.*?(?=^## |\Z)",
        "",
        text,
        flags=re.MULTILINE | re.DOTALL,
    ).strip()


def _render_normalized_spec(spec: ExistingSpec, *, today: str, ui_general_exists: bool) -> str:
    fields = dict(spec.header_fields)
    fields["Version"] = _normalize_version(fields.get("Version", ""), today)
    fields["Description"] = _normalize_description(fields.get("Description"), spec.object_name)
    depends_on = fields.get("Depends On", "").strip()
    if spec.file_type == "SCREEN" and ui_general_exists and not depends_on:
        depends_on = "UI-GENERAL.md"
    fields["Depends On"] = depends_on
    fields["Provides"] = fields.get("Provides", "").strip()
    phase = fields.get("Phase", "").strip() or _default_phase(spec)
    fields["Phase"] = phase

    header_lines = [
        f"# {spec.file_type}: {spec.object_name}",
        "",
        "| Field       | Value |",
        "|-------------|-------|",
        f"| Version     | {fields['Version']} |",
        f"| Description | {fields['Description']} |",
        f"| Depends On  | {fields['Depends On']} |",
        f"| Provides    | {fields['Provides']} |",
        f"| Phase       | {fields['Phase']} |",
    ]

    if spec.file_type == "SCREEN":
        for extra in ("Route", "Parent", "Main Menu", "Sub Menu", "Tab Order", "Consumes"):
            if extra in fields:
                header_lines.append(f"| {extra:<11} | {fields[extra]} |")

    body = _strip_terminal_sections(spec.body)
    sections = {
        heading: _extract_terminal_section(spec.body, heading) for heading in _TERMINAL_SECTIONS
    }
    rendered = "\n".join(header_lines).rstrip()
    if body:
        rendered += "\n\n" + body.strip()
    for heading in _TERMINAL_SECTIONS:
        rendered += "\n\n" + _render_terminal_section(heading, sections[heading]).rstrip()
    return rendered.rstrip() + "\n"


def _normalize_existing_specs(
    specs: list[ExistingSpec],
    *,
    today: str,
    built: frozenset[str] = frozenset(),
) -> tuple[list[Path], list[Path]]:
    """Normalize reusable spec headers, leaving built specs untouched.

    Normalizing stamps today's date into ``Version``, which changes the file's sha256.
    For a built spec that would make it dirty and send its story back to ``pending``, so
    a replan would rebuild delivered work on every run. Built means untouched.
    """
    changed: list[Path] = []
    normalized_paths: list[Path] = []
    ui_general_exists = any(spec.filename == "UI-GENERAL.md" for spec in specs)
    for spec in specs:
        if not spec.reusable:
            continue
        if spec.filename in built:
            normalized_paths.append(spec.path)
            continue
        normalized = _render_normalized_spec(spec, today=today, ui_general_exists=ui_general_exists)
        normalized_paths.append(spec.path)
        if spec.path.read_text(encoding="utf-8") != normalized:
            _write_text(spec.path, normalized)
            changed.append(spec.path)
    return normalized_paths, changed


def _collect_discoveries(target_dir: Path) -> list[Path]:
    qd = target_dir / "QuarterDeck" / "questionnaires"
    if not qd.is_dir():
        return []
    return sorted(qd.glob("discovery-*.json"))


def _has_answer(question: dict) -> bool:
    """Return whether a questionnaire answer contains a persisted decision."""
    answer = question.get("answer", "")
    if isinstance(answer, str):
        return bool(answer.strip())
    if isinstance(answer, list):
        return any(str(value).strip() for value in answer)
    return bool(answer)


def _required_plan_decisions(target_dir: Path) -> list[str]:
    """Return labels for unanswered discovery decisions that explicitly gate planning."""
    unanswered: list[str] = []
    for path in _collect_discoveries(target_dir):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if data.get("archived", False):
            continue
        for question in data.get("questions", []):
            if not question.get("required_before_plan", False) or _has_answer(question):
                continue
            label = str(question.get("label") or question.get("id") or path.stem).strip()
            unanswered.append(f"{path.name}: {label}")
    return unanswered


def _answered_discovery(path: Path) -> dict | None:
    """Return the questionnaire with only its answered questions, or ``None`` if none are answered.

    A question is answered iff it carries non-empty ``answer`` text (written by QuarterDeck).
    Only answered fields feed ``plan create``; unanswered questions are excluded, and a
    questionnaire with no answers is skipped entirely.
    """
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    answered = [q for q in data.get("questions", []) if str(q.get("answer", "")).strip()]
    if not answered:
        return None
    return {**{k: v for k, v in data.items() if k != "questions"}, "questions": answered}


def ensure_feedback_file(target_dir: Path) -> str:
    """Create PLAN_COMPASS.md with the default prompt if absent; never overwrite.

    A persistent, human-owned standing directive re-injected into every ``drydock plan create``
    run. Returns the file's current text.
    """
    path = target_dir / _FEEDBACK_FILENAME
    if not path.is_file():
        header = prompt_header_for_file(_FEEDBACK_FILENAME)
        path.write_text(
            (
                header.default_text
                if header and header.default_text is not None
                else "# Plan Compass\n"
            ),
            encoding="utf-8",
            newline="\n",
        )
    return path.read_text(encoding="utf-8")


_PLAN_BLOCKERS_START = "<!-- DRYDOCK PLAN BLOCKERS START -->"
_PLAN_BLOCKERS_END = "<!-- DRYDOCK PLAN BLOCKERS END -->"
_PLAN_BLOCKERS_RE = re.compile(
    rf"\n*{re.escape(_PLAN_BLOCKERS_START)}.*?{re.escape(_PLAN_BLOCKERS_END)}\n*",
    re.DOTALL,
)


def _clear_plan_compass_blockers(target_dir: Path) -> None:
    """Remove resolved generated blockers while preserving Commander-authored content."""
    path = target_dir / _FEEDBACK_FILENAME
    if not path.is_file():
        return
    current = path.read_text(encoding="utf-8")
    updated = _PLAN_BLOCKERS_RE.sub("\n\n", current).rstrip() + "\n"
    if updated != current:
        path.write_text(updated, encoding="utf-8", newline="\n")


# ── Prompt assembly ────────────────────────────────────────────────────────────────


def _fenced(label: str, body: str, *, lang: str = "markdown") -> list[str]:
    return [f"## {label}", "", f"```{lang}", body.rstrip("\n"), "```", ""]


def _fenced_if(path: Path, label: str) -> list[str]:
    text = _read_if(path)
    return _fenced(label, text) if text else []


def _render_answered_discoveries(target_dir: Path) -> list[str]:
    answered = [(p, _answered_discovery(p)) for p in _collect_discoveries(target_dir)]
    answered = [(p, data) for p, data in answered if data is not None]
    if not answered:
        return []
    parts = ["## Answered questionnaires (consume these decisions)", ""]
    for path, data in answered:
        parts += ["### " + path.name, "", "```json", json.dumps(data, indent=2), "```", ""]
    return parts


def _render_contract(name: str) -> list[str]:
    try:
        contract_path = get_prompts_root() / name
    except Exception:
        return []
    if not contract_path.is_file():
        return []
    return _fenced(name, contract_path.read_text(encoding="utf-8"))


def _render_sources(blueprint_dir: Path) -> list[str]:
    parts = ["## Imported source files", ""]
    for path in _collect_sources(blueprint_dir):
        label = path.relative_to(blueprint_dir).as_posix()
        parts += [
            f"### {prompt_source_header(label, path)}",
            "",
            "```markdown",
            path.read_text(encoding="utf-8").rstrip(),
            "```",
            "",
        ]
    return parts


def _managed_doc_parts(
    *,
    filename: str,
    content: str,
    content_role: str,
    path: Path,
) -> list:
    return list(
        contextual_markdown_parts(
            filename,
            content,
            filename=filename,
            role=content_role,
            path=path,
        )
    )


def _assemble_prompt(
    body: str,
    target_dir: Path,
    blueprint_dir: Path,
    analysis_text: str,
    today: str,
    *,
    feedback_text: str | None = None,
    input_tokens: tuple[str, ...] | None = None,
    typed_spec_paths: list[Path] | None = None,
) -> str:
    return _assemble_prompt_assembly(
        body,
        target_dir,
        blueprint_dir,
        analysis_text,
        today,
        feedback_text=feedback_text,
        input_tokens=input_tokens,
        excluded_filenames=load_excluded_filenames(target_dir),
        typed_spec_paths=typed_spec_paths,
    ).rendered_text


def _assemble_prompt_assembly(
    body: str,
    target_dir: Path,
    blueprint_dir: Path,
    analysis_text: str,
    today: str,
    *,
    feedback_text: str | None = None,
    prompt_name: str = PROMPT_NAME,
    input_tokens: tuple[str, ...] | None = None,
    excluded_filenames: frozenset[str] = frozenset(),
    typed_spec_paths: list[Path] | None = None,
    source_evidence: list[SourceMaterialFile] | None = None,
    built_ledger: tuple[str, ...] = (),
    unattended: bool = False,
) -> PromptAssembly:
    if input_tokens is None:
        input_tokens = load_prompt(PROMPT_NAME).input_tokens
    shape_match = _SHAPE_RE.search(analysis_text)
    quality_match = _QUALITY_RE.search(analysis_text)
    prompt_parts = [
        system_preamble_part(),
        section_heading_part("# Input Context"),
        lines_part(
            "Planning job",
            [
                "## Planning job",
                "",
                f"- TARGET: {target_dir.name}",
                f"- BLUEPRINT_PATH: {blueprint_dir}",
                f"- DATE: {today}",
                f"- SYSTEM_SHAPE: {shape_match.group(1) if shape_match else 'unknown'}",
                f"- ANALYSIS_QUALITY: {quality_match.group(1) if quality_match else 'unknown'}",
                "",
            ],
            kind="job",
        ),
    ]
    if unattended:
        prompt_parts.append(
            lines_part(
                "Unattended UAT policy",
                [
                    "## Unattended UAT policy",
                    "",
                    "- No Commander is available. Do not emit a question, questionnaire, blocker, or an undecided DECISIONS.json record.",
                    "- Resolve every ambiguity from the imported sources, Compass, fixture inputs, and precedence; choose the narrowest behavior consistent with them.",
                    "- Record a material DECISIONS.json disclosure only after selecting its system_choice; continue with that choice.",
                    "- An unstated response contract (status code, exit status, error channel) is never Error Mode: choose the conventional narrowest one, record it in DECISIONS.json, and plan on it.",
                    "",
                ],
                kind="unattended-policy",
            )
        )
    if built_ledger:
        prompt_parts.append(
            lines_part(
                "Built work ledger",
                [
                    "## Built Work Ledger (read-only)",
                    "",
                    "Preserve these completed story identities and governed specification owners. "
                    "Semantic dependency changes remain allowed.",
                    "",
                    *[f"- {entry}" for entry in built_ledger],
                    "",
                ],
                kind="built-ledger",
            )
        )

    def compass_parts() -> list:
        path = target_dir / "COMPASS.md"
        text = _read_if(path)
        if not text:
            return []
        return _managed_doc_parts(
            filename="COMPASS.md",
            content=text,
            content_role="compass",
            path=path,
        )

    def technology_stack_parts() -> list:
        text = technology_stack.load_text(target_dir)
        if not text.strip():
            return []
        # The contract of each selected foundation travels with the stack that selects it. A
        # criterion writes against the package it names; without it the author invents one, and
        # Marina_Luna split 153 criteria between `app` and `marina_app`.
        selected = technology_stack.stack_files(target_dir)
        content = "\n\n".join([
            text.strip(),
            *(section.strip() for section in selected_contract_sections(selected)),
        ])
        return _managed_doc_parts(
            filename=technology_stack.FILENAME,
            content=content,
            content_role="technology stack",
            path=technology_stack.path_for(target_dir),
        )

    def plan_compass_parts() -> list:
        if not (feedback_text and feedback_text.strip()):
            return []
        return _managed_doc_parts(
            filename=_FEEDBACK_FILENAME,
            content=feedback_text.strip(),
            content_role="plan feedback",
            path=target_dir / _FEEDBACK_FILENAME,
        )

    def analysis_parts() -> list:
        return list(
            contextual_markdown_parts(
                "ANALYSIS.md",
                analysis_text,
                filename="ANALYSIS.md",
                role="planning basis",
                path=target_dir / "ANALYSIS.md",
            )
        )

    def soundings_parts() -> list:
        path = target_dir / "SOUNDINGS.md"
        text = _read_if(path)
        if not text:
            return []
        return list(
            contextual_markdown_parts(
                "SOUNDINGS.md",
                text,
                filename="SOUNDINGS.md",
                role="acceptance context",
                path=path,
            )
        )

    def sea_trials_parts() -> list:
        path = target_dir / "SEA_TRIALS.md"
        text = _read_if(path)
        if not text:
            return []
        return list(
            contextual_markdown_parts(
                "SEA_TRIALS.md",
                text,
                filename="SEA_TRIALS.md",
                role="project acceptance contract",
                path=path,
            )
        )

    def story_guidance_parts() -> list:
        """Expose the named story list without making the commands model-editable."""
        path = target_dir / STORY_GUIDANCE_FILENAME
        text = _read_if(path)
        if not text:
            return []
        return list(
            contextual_fenced_parts(
                STORY_GUIDANCE_FILENAME,
                text.rstrip(),
                filename=STORY_GUIDANCE_FILENAME,
                fence="json",
                role="governed story guidance",
                path=path,
            )
        )

    def acceptance_contract_parts() -> list:
        """Expose the Commander-owned release gate without making it model-editable."""
        path = target_dir / ACCEPTANCE_CONTRACT_FILENAME
        text = _read_if(path)
        if not text:
            return []
        return list(
            contextual_fenced_parts(
                ACCEPTANCE_CONTRACT_FILENAME,
                text.rstrip(),
                filename=ACCEPTANCE_CONTRACT_FILENAME,
                fence="json",
                role="governed acceptance contract",
                path=path,
            )
        )

    def questionnaire_parts() -> list:
        answered = [
            (p, _answered_discovery(p))
            for p in _collect_discoveries(target_dir)
            if p.name != "discovery-identity.json"
        ]
        answered = [(p, data) for p, data in answered if data is not None]
        if not answered:
            return []
        parts_list = [
            lines_part(
                "Answered questionnaire header",
                ["## Answered questionnaires (consume these decisions)", ""],
                kind="section",
            )
        ]
        for path_obj, data in answered:
            parts_list.extend(
                contextual_fenced_parts(
                    path_obj.name,
                    json.dumps(data, indent=2),
                    filename=path_obj.name,
                    fence="json",
                    role="questionnaire",
                    path=path_obj,
                )
            )
        return parts_list

    def persistent_feedback_parts() -> list:
        rendered = render_commander_guidance(questionnaire_decisions(target_dir))
        if not rendered:
            return []
        return [lines_part("Persistent Plan feedback", rendered.splitlines(), kind="feedback")]

    def typed_spec_parts() -> list:
        parts_list = [
            lines_part(
                "Imported source file header", ["## Imported source files", ""], kind="section"
            )
        ]
        if typed_spec_paths is not None:
            typed_material = [
                SourceMaterialFile(
                    path_obj,
                    path_obj.relative_to(blueprint_dir).as_posix(),
                    "markdown",
                    "analyzed",
                    "selected",
                    path_obj.read_text(encoding="utf-8"),
                    "markdown",
                )
                for path_obj in typed_spec_paths
            ]
            source_material = [*typed_material, *(source_evidence or [])]
        elif source_evidence is not None:
            source_material = source_evidence
        else:
            source_material = [
                entry
                for entry in discover_source_material(
                    blueprint_dir, excluded_filenames=excluded_filenames
                )
                if entry.text is not None
            ]
        for entry in source_material:
            path_obj = entry.path
            label = entry.relative_path
            parts_list.extend(
                contextual_fenced_parts(
                    label,
                    entry.text.rstrip() if entry.text else "",
                    filename=label,
                    fence=entry.fence,
                    role="source file",
                    path=path_obj,
                )
            )
        change_files = []
        if typed_spec_paths is None:
            change_files = _collect_changes(blueprint_dir, excluded_filenames=excluded_filenames)
        if change_files:
            parts_list.append(
                lines_part(
                    "Change ticket header",
                    [
                        "## Change tickets",
                        "",
                        "These files amend existing Blueprint specs. Each ticket declares the",
                        "parent spec in its `Amends:` header. Stories generated for a change",
                        "ticket must inherit the full `depends:` chain of the parent spec's",
                        "stories.",
                        "",
                    ],
                    kind="section",
                )
            )
            for path_obj in change_files:
                from drydock.ticket_paths import imported_ticket_path, ticket_reference

                reference_path = path_obj
                if not path_obj.resolve().is_relative_to(blueprint_dir.parent.resolve()):
                    reference_path = imported_ticket_path(
                        blueprint_dir.parent, path_obj, path_obj.read_bytes()
                    )
                label = ticket_reference(reference_path, blueprint_dir)
                parts_list.extend(
                    contextual_markdown_parts(
                        label,
                        path_obj.read_text(encoding="utf-8").rstrip(),
                        filename=label,
                        role="change ticket",
                        path=path_obj,
                    )
                )
        return parts_list

    def contract_parts(name: str) -> list:
        try:
            contract_path = get_prompts_root() / name
        except Exception:
            return []
        if not contract_path.is_file():
            return []
        return list(
            contextual_markdown_parts(
                name,
                contract_path.read_text(encoding="utf-8"),
                filename=name,
                role="contract",
                path=contract_path,
            )
        )

    renderers: dict[str, Callable[[], list]] = {
        "COMPASS.md": compass_parts,
        technology_stack.FILENAME: technology_stack_parts,
        "PLAN_COMPASS.md": plan_compass_parts,
        "ANALYSIS.md": analysis_parts,
        "SEA_TRIALS.md": sea_trials_parts,
        ACCEPTANCE_CONTRACT_FILENAME: acceptance_contract_parts,
        STORY_GUIDANCE_FILENAME: story_guidance_parts,
        "SOUNDINGS.md": soundings_parts,
        "QUESTIONNAIRES": questionnaire_parts,
        "TYPED_SPEC": typed_spec_parts,
    }

    def make_contract_renderer(contract: str) -> Callable[[], list]:
        def render_contract() -> list:
            return contract_parts(contract)

        return render_contract

    for contract in _CONTRACT_FILES:
        renderers[contract] = make_contract_renderer(contract)
    for token in input_tokens:
        render = renderers.get(token)
        if render is None:
            continue
        prompt_parts.extend(render())
    prompt_parts.extend(persistent_feedback_parts())
    prompt_parts.append(section_heading_part("# Agent Task"))
    prompt_parts.append(part("Prompt body", body + "\n\n", kind="prompt-body", role=prompt_name))
    return PromptAssembly(parts=tuple(prompt_parts))


# ── Integrity gate ──────────────────────────────────────────────────────────────────


def _has_cycle(edges: dict[str, set[str]]) -> bool:
    WHITE, GRAY, BLACK = 0, 1, 2
    color = {node: WHITE for node in edges}

    def visit(node: str) -> bool:
        color[node] = GRAY
        for nxt in edges.get(node, set()):
            if nxt not in color:
                continue
            if color[nxt] == GRAY or (color[nxt] == WHITE and visit(nxt)):
                return True
        color[node] = BLACK
        return False

    return any(color[node] == WHITE and visit(node) for node in edges)


_ROUTE_ROW_RE = re.compile(r"^\|\s*(?:Provides|Consumes)\s*\|(.*)\|\s*$", re.MULTILINE)
_ROUTE_RE = re.compile(r"\b(GET|POST|PUT|PATCH|DELETE)\s+(/[^\s,|`]*)")


def _uncovered_routes(text: str) -> tuple[str, ...]:
    """Routes in `Provides`/`Consumes` whose literal path never appears in the
    spec's Programmatic Acceptance section (test-driven route coverage)."""
    routes: set[tuple[str, str]] = set()
    for row in _ROUTE_ROW_RE.finditer(text):
        routes.update(_ROUTE_RE.findall(row.group(1)))
    if not routes:
        return ()
    acceptance = _extract_terminal_section(text, "Programmatic Acceptance") or ""
    missing: list[str] = []
    for verb, path in sorted(routes):
        key = path.split("{")[0].split("<")[0]
        if key in ("", "/"):
            continue
        if key not in acceptance:
            missing.append(f"{verb} {path}")
    return tuple(missing)


def _acceptance_checks(text: str, *, source: str = "spec") -> tuple[ProgrammaticAcceptance, ...]:
    """Every acceptance criterion a spec carries, read exactly as the build engine reads it.

    Plan-time validation and build-time execution must agree on what a criterion *is*, or the
    gate measures a format nobody is asked to write. ``parse_programmatic_acceptance_text`` is
    the single authority: it reads the authored ``=== AC <id> ===`` container first and falls
    back to the legacy ``### {check-id}`` + fenced ``python`` form for unmigrated Blueprints.
    Any plan-time inspection of acceptance content goes through this function rather than
    re-deriving the grammar, because a second reader of the same content drifts from the first.

    A malformed criterion block raises. The acceptance gate reports that case with a precise
    message naming the file and the block, so here a spec that cannot be parsed simply carries
    no criteria and the caller's own defect is reported instead of a duplicate.
    """
    # ``defects=None``: an unreadable container in an emitted spec is already reported by
    # ``_malformed_acceptance_defects`` as a warning and a blocking decision against its story.
    return acceptance_checks_from_text(text, source=source, defects=None)


def _acceptance_status(text: str) -> tuple[int, bool]:
    """Inspect a spec's Programmatic Acceptance section.

    Returns (assertion_count, justified_none): the number of concrete acceptance checks the
    build engine will execute, and whether an empty section carries an inline justification
    (``- None. <reason>``) rather than a bare ``- None.``.
    """
    section = _extract_terminal_section(text, "Programmatic Acceptance")
    if section is None:
        return 0, False
    count = len(_acceptance_checks(text))
    justified_none = False
    for line in section.splitlines():
        stripped = line.strip()
        if not stripped.startswith("- "):
            continue
        first, _, remainder = stripped[2:].strip().partition(" ")
        if first.rstrip(".,:").lower() == "none" and remainder.strip(" .,:"):
            justified_none = True
    return count, justified_none


# Story acceptance carried a minimum-assertion gate: a story declaring a programmatic surface
# had to author at least two ``=== AC ===`` criteria or be exempted for driving an imported
# suite. It is deleted, and nothing replaces it. Quantity is not a gate — counting criteria
# measures the wrong artifact and is upstream-causal to the defect it was meant to prevent,
# because a story forced to reach a count authors criteria it has no oracle for, and every
# invented criterion is a fresh chance to predict an expected value wrongly. The Toml evidence
# is exact: fifteen suite-bound criteria all passed, and ten hand-authored ones covering nothing
# the conformance suite did not already cover supplied every failure. Coverage is measured by an
# authoritative suite or by the project's own test suite, graded at the Sea Trials level; it is
# never measured by counting gates. Presence is a gate: a story with no criterion at all closes
# on the builder's word alone, so ``_criteria_missing_defects`` refuses it.


def _spec_is_conformant(text: str) -> bool:
    """True when a typed spec needs no conform pass.

    Conformant means the spec carries a typed ``# Kind: Name`` heading and its
    ``## Programmatic Acceptance`` is non-empty: at least one concrete assertion, or an
    explicit justified ``- None. <reason>``. A bare ``- None.`` is non-conformant.
    """
    heading, _, _ = _split_spec_structure(text)
    if heading is None or not _TYPED_HEADING_RE.match(heading):
        return False
    count, justified_none = _acceptance_status(text)
    return count >= 1 or justified_none


def _assemble_conform_prompt(
    body: str, *, spec: ExistingSpec, today: str, source_text: str
) -> PromptAssembly:
    """Assemble a single-spec conform prompt: job block + the spec verbatim + task body."""
    return PromptAssembly(
        parts=(
            system_preamble_part(),
            section_heading_part("# Input Context"),
            lines_part(
                "Conform job",
                [
                    "## Conform job",
                    "",
                    f"- SPEC_FILE: {spec.filename}",
                    f"- SPEC_TYPE: {spec.file_type}",
                    f"- OBJECT: {spec.object_name}",
                    f"- DATE: {today}",
                    "",
                ],
                kind="job",
            ),
            *contextual_markdown_parts(
                spec.filename,
                source_text,
                filename=spec.filename,
                role="imported spec to conform",
            ),
            section_heading_part("# Agent Task"),
            part("Prompt body", body + "\n\n", kind="prompt-body"),
        )
    )


def _extract_conformed_spec(text: str, filename: str) -> str | None:
    """Return the body of the named artifact block, or None if absent.

    Parsed through the shared envelope parser rather than a backreference regex: the invariant
    close carries no name to back-reference, so a regex pairing open to close by name matches
    nothing at all against a response in that form and reports the spec as simply missing.
    """
    try:
        parsed = parse_artifact_report(text, label="Spec conformance")
    except DrydockError:
        # The caller degrades to "spec left unchanged" on an absent block, which is the right
        # outcome for an unusable response too. Conformance never fails a plan.
        return None
    return parsed.blocks.get(filename)


def conform_specs(
    specs: list[ExistingSpec],
    blueprint_dir: Path,
    *,
    today: str,
    target: str = "",
    runner: RunnerFn | None = None,
    model: str | None = None,
    llm_provider: str | None = None,
    log_dir: Path | None = None,
    on_text: TextCallback | None = None,
) -> tuple[list[Path], list[str]]:
    """LLM-conform each reusable spec whose Programmatic Acceptance is empty.

    Reads each non-conformant spec, keeps its substance, restructures it into the Drydock
    header plus the four terminal sections, and authors several Python-testable
    Programmatic Acceptance assertions (conforming any imported ``## Test`` prose). The
    module writes files; the model only emits text. A spec that returns empty, without its
    artifact block, or still non-conformant is left unchanged and reported as a warning.
    Returns ``(written_paths, warnings)``. Tests inject a fake runner.
    """
    run = runner if runner is not None else run_prompt
    pending = [
        spec
        for spec in specs
        if spec.filename != "DATABASE.md"
        and spec.reusable
        and not _spec_is_conformant(spec.path.read_text(encoding="utf-8"))
    ]
    if not pending:
        return [], []
    if on_text is not None:
        on_text(
            f"[plan] conforming {len(pending)} spec(s) with empty Programmatic Acceptance "
            "into Drydock format with authored assertions\n"
        )
    prompt = load_prompt(_CONFORM_PROMPT_NAME)
    written: list[Path] = []
    warnings: list[str] = []
    for spec in pending:
        source_text = spec.path.read_text(encoding="utf-8")
        prompt_assembly = _assemble_conform_prompt(
            prompt.body, spec=spec, today=today, source_text=source_text
        )
        result = run(
            prompt_assembly.rendered_text,
            blueprint_dir,
            llm=llm_provider,
            model=model or prompt.model,
            command_name="plan conform",
            output_format="artifacts",
            parameters={"spec": spec.filename, "prompt": _CONFORM_PROMPT_NAME},
            log_dir=log_dir,
            target=target,
            on_text=on_text,
            prompt_assembly=prompt_assembly,
        )
        if not result.ok or not result.text.strip():
            warnings.append(
                f"conform: {spec.filename} — LLM produced no output; spec left unchanged"
            )
            continue
        conformed = _extract_conformed_spec(result.text, spec.filename)
        if conformed is None:
            warnings.append(
                f"conform: {spec.filename} — response had no `{spec.filename}` artifact block; "
                "spec left unchanged"
            )
            continue
        if not _spec_is_conformant(conformed):
            warnings.append(
                f"conform: {spec.filename} — conformed spec still lacks Programmatic Acceptance "
                "assertions; spec left unchanged"
            )
            continue
        _write_text(spec.path, conformed if conformed.endswith("\n") else conformed + "\n")
        written.append(spec.path)
    return written, warnings


def _integrity_check(
    plan: BuildPlan,
    blueprint_dir: Path,
    *,
    available_specs: frozenset[str] = frozenset(),
    emitted_files: dict[str, str] | None = None,
) -> list[str]:
    """Fatal issues raise SpecificationError; non-fatal issues return as warnings."""
    ids = {block.block_id for block in plan.blocks}
    emitted_files = emitted_files or {}
    fatal: list[str] = []
    warnings: list[str] = []

    edges: dict[str, set[str]] = {}
    position = {block.block_id: index for index, block in enumerate(plan.blocks)}
    for block in plan.blocks:
        edges[block.block_id] = set(block.depends)
        for dep in block.depends:
            if dep not in ids:
                fatal.append(f"{block.block_id}: depends on unknown id {dep!r}")
            elif position.get(dep, -1) > position[block.block_id]:
                # Consistent order: a dependency must be emitted above its dependent.
                warnings.append(
                    f"{block.block_id}: depends on {dep!r}, which is emitted later; "
                    "blocks should appear in dependency order"
                )

    if _has_cycle(edges):
        fatal.append("dependency graph contains a cycle")

    # Grouping integrity. An unresolvable `parent:` orphans the block from every
    # feature group, so the work graph silently loses its grouping; a parent of the
    # wrong block type breaks the frontier and closure rules that read the hierarchy.
    by_id = plan.by_id()
    for block in plan.blocks:
        if not block.parent:
            continue
        parent = by_id.get(block.parent)
        if parent is None:
            fatal.append(f"{block.block_id}: parent names unknown id {block.parent!r}")
            continue
        allowed = _PARENT_BLOCK_TYPES.get(block.block_type)
        if allowed is not None and parent.block_type not in allowed:
            fatal.append(
                f"{block.block_id}: parent {block.parent!r} is a {parent.block_type}; "
                f"a {block.block_type} must be parented to a {' or '.join(sorted(allowed))}"
            )

    def spec_text(name: str) -> str | None:
        if name in emitted_files:
            return emitted_files[name]
        path = blueprint_dir / name
        return path.read_text(encoding="utf-8") if path.is_file() else None

    database_text = spec_text("DATABASE.md")
    if database_text is not None:
        try:
            schema_tables = validate_sqlite_schema(database_text)
        except SpecificationError as exc:
            fatal.append(str(exc))
        else:
            if schema_tables:
                warnings.append(
                    "DATABASE.md: Drydock verified SQLite construction and connectivity for "
                    f"{len(schema_tables)} declared table(s)"
                )
            else:
                # A project with no persistence has no DATABASE.md at all. One that exists and
                # declares nothing is an empty contract, and Build fills that vacuum by inventing
                # a schema no Blueprint describes.
                fatal.append(
                    "DATABASE.md: declares no tables. A persistence Blueprint states every table "
                    "as a `## `table_name`` section over a | Field | Type | Notes | table."
                )

    executable_with_empty_depends = False
    spec_owners: dict[str, list[str]] = {}
    for block in plan.blocks:
        if block.block_type in ("story", "spike") and not block.depends:
            executable_with_empty_depends = True
        if block.block_type != "story":
            continue
        implements = block.fields.get("implements", ())
        targets = implements if isinstance(implements, tuple) else (implements,)
        targets = tuple(name for name in targets if name)
        if len(targets) != 1:
            fatal.append(
                f"{block.block_id}: story must implement exactly one Blueprint specification; "
                f"found {len(targets)}"
            )
        for name in targets:
            spec_owners.setdefault(str(name), []).append(block.block_id)
        for name in targets:
            if name and name not in available_specs and not (blueprint_dir / name).is_file():
                fatal.append(f"{block.block_id}: implements missing spec file {name!r}")
            text = spec_text(str(name)) if name else None
        # Test-driven acceptance is Blueprint-first. A story whose implemented
        # specs declare a programmatic surface
        # must carry several concrete Python assertions unless an inline-justified
        # `- None.` explains the absence.
        for name in targets:
            text = spec_text(name) if name else None
            if text is None:
                continue
            # Test-driven route coverage. A SCREEN's assertions must literally
            # call every route it provides or consumes — hard gate. A FEATURE
            # may exercise its routes through typed helpers, so an unnamed
            # route is a warning, not fatal.
            uncovered = _uncovered_routes(text)
            if uncovered:
                detail = ", ".join(uncovered)
                if name.startswith("SCREEN-"):
                    fatal.append(
                        f"{block.block_id}: {name}: Programmatic Acceptance never calls "
                        f"route(s) {detail} — a SCREEN's assertions must call every route "
                        "it provides or consumes"
                    )
                elif name.startswith("FEATURE-"):
                    warnings.append(
                        f"{block.block_id}: {name}: Programmatic Acceptance does not name "
                        f"route(s) {detail}; verify indirect suite coverage or exercise "
                        "the routes directly, naming their literal paths"
                    )
    for name, owners in sorted(spec_owners.items()):
        if len(owners) > 1:
            fatal.append(
                f"{name}: implemented by multiple stories: {', '.join(owners)}; "
                "each governed specification has exactly one owning story"
            )

    # Commander story guidance that matches no story can never run. Catch the mismatch while the
    # topology is still repairable instead of letting every affected story close implemented and
    # discovering the missing authority only after the full build.
    # Every binding id must be claimed, gate or no gate: guidance without a command still names a
    # story the Commander requires, and dropping it silently is the failure this catches.
    binding_ids = set(load_story_guidance(blueprint_dir.parent).commander_ids)
    if binding_ids:
        governed_selectors = set(ids)
        for block in plan.blocks:
            if block.block_type not in {"story", "spike"}:
                continue
            covers = block.fields.get("covers", ())
            values = covers if isinstance(covers, tuple) else (covers,)
            governed_selectors.update(str(value) for value in values if value)
        unmatched = sorted(binding_ids - governed_selectors)
        if unmatched:
            fatal.append(
                "Commander story guidance is not matched by any Manifest story: "
                + ", ".join(unmatched)
                + " — preserve each guidance story id as a story id or stable covers: selector"
            )

    # Sea Trials flow *into* planning as context for authoring acceptance criteria. Nothing points
    # back. Three integrity checks used to live here — every ``accepts:`` names a known trial,
    # every ``Sea Trials:`` proof tag names a known trial, and every required trial has one of the
    # two — and all three validated a reference rather than a capability. A plan satisfied them
    # completely while the release gate, counting proof tags only, refused five criteria the
    # grader had positively found met. Whether the project meets its criteria is settled at score,
    # against what exists, which is the only place the question is answerable.

    # Story count is not capped; see the module note. Reject an under-decomposed plan:
    # every analyzed story is delivered by some story. Stage 1 applied this same rule to
    # the declaration, so reaching a defect here means the plan arrived by a path that has
    # no topology to check.
    from drydock.plan_topology import coverage_defects, story_covers

    coverage_fatal, coverage_warnings = coverage_defects(
        [
            (block.block_id, story_covers(block))
            for block in plan.blocks
            if block.block_type == "story"
        ],
        analyzed_story_ids(blueprint_dir),
        binding_ids,
    )
    fatal.extend(coverage_fatal)
    warnings.extend(coverage_warnings)

    # Zone C — deterministic verification of the declared graph. The model authors judgment;
    # Python proves the result is internally consistent and refuses it otherwise. Active only
    # for the story taxonomy (`type:`); a legacy-taxonomy Manifest projects to an empty set.
    from drydock.plan_graph import verify_graph
    from drydock.plan_topology import stories_from_manifest

    declared = stories_from_manifest(plan.blocks)
    if declared:
        for defect in verify_graph(declared):
            (fatal if defect.fatal else warnings).append(defect.rendered())

    # Initial runnable frontier — a soft warning. At least one executable block must
    # start with an empty `depends:` or the build has nothing it can run first.
    has_executable = any(b.block_type in ("story", "spike") for b in plan.blocks)
    if has_executable and not executable_with_empty_depends:
        warnings.append(
            "no story or spike has an empty depends: — the initial runnable frontier is empty "
            "and the build cannot start"
        )

    if fatal:
        raise SpecificationError("Plan integrity check failed:\n  " + "\n  ".join(fatal))
    return warnings


def _parse_plan_text(text: str) -> BuildPlan:
    """Parse Manifest text before target files are mutated."""
    from drydock.manifest import DrydockManifest

    return DrydockManifest.parse(text, source="MANIFEST.md")


def _database_interface_defects(
    blocks: dict[str, str],
) -> tuple[tuple[str, MalformedAcceptance], ...]:
    """Return every way a Blueprint's persistence citation disagrees with the declaration.

    ``## Database Interface`` is how a Feature or Screen names the operations it uses, and
    ``validate_database_interfaces`` checks one against the declared contract — unknown
    operation, wrong owner, access it was not granted, a field the DTO does not carry, a
    required field left out.

    Ownership is read from the declaration, never from the story's ``stack:``. A stack selection
    says which technology the story is built with, not whether it reaches a repository: in a
    Python Target every story carries ``sqlalchemy.md`` and ``alembic.md`` whether it owns data
    or merely runs the migration at startup, so a gate keyed on the stack demanded a citation
    from the application shell and was silent about a Go or C++ Target entirely. Each access
    pattern already names its ``Owner``. A Blueprint named there owns that operation and must
    cite it; a Blueprint named nowhere reaches no repository and declares ``- None``. That is
    decidable from the artifacts, in any language, with no list of technology files to maintain.

    Three kinds are returned tagged for the artifact repair loop. A citation conflict is a
    disagreement between two files, so it is reported against both the citing Blueprint and
    ``DATABASE.md`` — the repair loop re-emits exactly the sources it is given, and a pass handed
    only the Blueprint has no legal move when the declaration is the wrong side. That was the
    observed deadlock: four passes, one file, the same defect returned each time.

    Persistence is the one part of a plan that is wholly decidable from the declaration, so it is
    repaired before the plan is written rather than emitted and handed to a Commander as a
    question about a defect Drydock had already located. Reporting them as decisions instead left
    17 stories of a well-specified project citing nothing at all.

    The validator raises on the first defect it finds, so it is called once per Blueprint: one
    bad citation in one file must not hide the citations in every other file from the repair
    loop.
    """
    database_text = blocks.get(DATABASE_BLOCK)
    if not database_text:
        return ()
    defects: list[tuple[str, MalformedAcceptance]] = []
    # An Owner naming something that is not an emitted Blueprint is the declaration's defect and
    # nobody else's. Caught here it is one message against one file; left uncaught it reappears
    # as a wrong-owner conflict in every Blueprint that cites the pattern, none of which can fix
    # it. Marina_Luna declared five owners as service names and spent its whole repair budget on
    # the first Blueprint to notice. Read before the contract is parsed: a repair that invented
    # both an owner and an incomplete pattern must hear about both in the same pass.
    blueprints = {name for name in blocks if name not in _RESERVED_BLOCKS}
    unowned = sorted({
        owner for owner in declared_owners(database_text) if not legal_owner(owner, blueprints)
    })
    defects.extend(
        (
            "database-owner-unknown",
            MalformedAcceptance(
                check_id="## Access Patterns",
                source=DATABASE_BLOCK,
                reason=(
                    f"`| Owner |` names {owner!r}, which is not a Feature in this plan. An "
                    "access pattern is owned by the Feature that reaches it, named by its file "
                    "name — `FEATURE-ORDER.md`, never a Screen, a service, or a module. A "
                    f"pattern no single Feature owns names `{SHARED_OWNER}` and may be cited by "
                    "any Blueprint."
                ),
            ),
        )
        for owner in unowned
    )
    try:
        contract = parse_database_contract(database_text)
    except SpecificationError:
        # An unreadable declaration is ``_database_contract_defects``' business. Nothing can be
        # said about citations against a contract that does not parse.
        return tuple(defects)
    interfaces: dict[str, tuple[DatabaseUse, ...]] = {}
    for name in sorted(blocks):
        if name in _RESERVED_BLOCKS or name == DATABASE_BLOCK:
            continue
        try:
            interfaces[name] = parse_database_interface(blocks[name], source=name)
        except SpecificationError as exc:
            defects.append((
                "database-interface-invalid",
                MalformedAcceptance(check_id="## Database Interface", source=name, reason=str(exc)),
            ))

    for name, uses in interfaces.items():
        try:
            validate_database_interfaces(contract, {name: uses})
        except SpecificationError as exc:
            defects.append((
                "database-citation-conflict",
                MalformedAcceptance(check_id="## Database Interface", source=name, reason=str(exc)),
            ))
            defects.append((
                "database-citation-conflict",
                MalformedAcceptance(
                    check_id="## Access Patterns",
                    source=DATABASE_BLOCK,
                    reason=(
                        f"the declaration disagrees with {name}: {exc}. Repair whichever side is "
                        "wrong — the citation or the pattern it cites."
                    ),
                ),
            ))

    # An owner that cites nothing. The declaration says this Blueprint reaches the repository, so
    # ``- None`` is not available to it: it states the operations it owns or the pattern moves to
    # the Blueprint that does own it.
    owners = {pattern.owner for pattern in contract.patterns}
    defects.extend(
        (
            "database-interface-missing",
            MalformedAcceptance(
                check_id="## Database Interface",
                source=name,
                reason=(
                    f"`{DATABASE_BLOCK}` names it as the Owner of "
                    + ", ".join(
                        sorted(
                            pattern.identifier
                            for pattern in contract.patterns
                            if pattern.owner == name
                        )
                    )
                    + ", but the Blueprint cites no access pattern. State them in a "
                    "`## Database Interface` section with only the fields it supplies or "
                    "receives, or move the `| Owner |` row to the Blueprint that owns them."
                ),
            ),
        )
        for name in sorted(owners & set(interfaces))
        if not interfaces[name]
    )
    return tuple(defects)


def _database_table_defects(blocks: dict[str, str]) -> tuple[tuple[str, MalformedAcceptance], ...]:
    """Return every disagreement between the declared schema and the operation surface.

    A table no access pattern reaches is storage the declaration describes and no story can use.
    An operation naming a table the schema never declares is the same disagreement seen from the
    other side, and Build would write a repository against a table that will not exist. Neither
    needs judgment to see: both are read from ``DATABASE.md`` alone, which is why they are gated
    here instead of left to review. A plan that declared four tables and reached three shipped
    with nothing looking at the fourth.
    """
    text = blocks.get(DATABASE_BLOCK)
    if not text:
        return ()
    try:
        uncited, undeclared = table_coverage_defects(text)
    except SpecificationError:
        # ``_database_contract_defects`` owns an unreadable declaration.
        return ()
    return tuple(
        (
            "database-table-uncited",
            MalformedAcceptance(
                check_id=table,
                source=DATABASE_BLOCK,
                reason=(
                    f"table `{table}` is declared in `## Schema` but no access pattern reaches "
                    "it, so no story can read or write it. Add a "
                    "`### <FEATURE-DOMAIN-NNN> — <Operation>` pattern whose Repository operation "
                    f"names `{table}.<verb>`, or remove the table."
                ),
            ),
        )
        for table in uncited
    ) + tuple(
        (
            "database-table-undeclared",
            MalformedAcceptance(
                check_id=identifier,
                source=DATABASE_BLOCK,
                reason=(
                    f"repository operation `{operation}` names table "
                    f"`{operation.split('.', 1)[0]}`, which `## Schema` does not declare. Declare "
                    "the table or correct the operation."
                ),
            ),
        )
        for identifier, operation in undeclared
    )


def _database_contract_defects(
    blocks: dict[str, str],
) -> tuple[tuple[str, MalformedAcceptance], ...]:
    """Return every reason ``DATABASE.md``'s operation surface cannot be parsed, or ``()``.

    Build reads that surface through ``database_operation_fingerprints`` and generates the
    persistence package from it, so a declaration this rejects is one Build cannot consume.
    It raises ``DatabaseDefect`` like every other persistence defect: an unreadable declaration
    also silences the table-coverage and citation checks, which cannot judge a contract that
    does not parse, so recording it as a decision let a plan whose whole persistence layer was
    unchecked report success.
    """
    text = blocks.get(DATABASE_BLOCK)
    if not text:
        return ()
    return tuple(
        (
            "database-contract-invalid",
            MalformedAcceptance(
                check_id="## Access Patterns", source=DATABASE_BLOCK, reason=reason
            ),
        )
        for reason in database_contract_defects(text)
    )


def malformed_acceptance_decisions(
    defects: tuple[MalformedAcceptance, ...],
    *,
    unattended: bool = False,
) -> tuple[Decision, ...]:
    """Ask the Commander what to do about each acceptance criterion that cannot execute.

    Bad stories and bad Sea Trials are outside Drydock's control. A bad acceptance criterion is
    not: it is generated by a command Drydock runs, against a contract Drydock owns, and a
    pipeline that cannot process one cleanly is a pipeline defect rather than a modelling
    accident. So the criterion never stops the plan and never fails a build — it is surfaced
    here, as a blocking decision on the story that owns it.

    ``severity: blocking`` blocks only the attached story while its answer is absent, which gives
    the two behaviours the two modes need from one mechanism: interactively the operator is asked
    before that story builds, and under ``--override`` the run proceeds with the record intact.
    """
    return tuple(
        Decision(
            id=f"acceptance-{defect.source}-{defect.check_id or 'container'}-malformed",
            type="text",
            severity="material" if unattended else "blocking",
            origin="plan",
            blueprint=defect.source,
            story=None,
            status="recommended" if unattended else "open",
            archived=False,
            title=f"Acceptance criterion {defect.check_id or 'container'} cannot execute",
            description=(
                f"{defect.rendered}\n\n"
                "This criterion raises in its own frame before reaching the code under test, so "
                "it reports UNVERIFIED and gates nothing. Repair it in the Blueprint "
                "specification, or answer that the story is acceptable without it."
                if not unattended
                else "specification automatically before build."
            ),
            options=(),
            system_choice=(
                "Repair the criterion automatically before build." if unattended else "not answered"
            ),
        )
        for defect in defects
    )


def staged_asset_env_decisions(
    defects: tuple[MalformedAcceptance, ...],
    *,
    unattended: bool = False,
) -> tuple[Decision, ...]:
    """Ask the Commander about each criterion that calls a staged asset the wrong way.

    Same mechanism and same reasoning as :func:`malformed_acceptance_decisions`, and a distinct
    identity because the repair differs: this criterion compiles and runs, and still cannot pass,
    so the operator is told which variable to supply rather than that the snippet is broken.
    """
    return tuple(
        Decision(
            id=f"acceptance-{defect.source}-{defect.check_id or 'container'}-staged-env",
            type="text",
            severity="material" if unattended else "blocking",
            origin="plan",
            blueprint=defect.source,
            story=None,
            status="recommended" if unattended else "open",
            archived=False,
            title=f"Acceptance criterion {defect.check_id or 'container'} cannot pass",
            description=(
                f"{defect.rendered}\n\n"
                "The staged asset exits on its own usage code when the variable is absent, so "
                "this criterion is false under every implementation. Supply the variable in the "
                "Blueprint specification, or answer that the story is acceptable without the "
                "criterion. Never repair it by editing the staged asset: it is restored before "
                "grading and the edit is reported as tampering."
            ),
            options=(),
            system_choice=(
                "Repair the criterion specification without editing the staged asset."
                if unattended
                else "not answered"
            ),
        )
        for defect in defects
    )


def _staged_asset_env_defects(
    blocks: dict[str, str], blueprint_dir: Path
) -> tuple[MalformedAcceptance, ...]:
    """Return every emitted criterion that calls a staged asset without its required environment.

    An unreadable acceptance container contributes nothing here; it is already a warning and a
    blocking decision of its own, and re-reporting it under a second identity would ask the
    operator the same question twice.
    """
    checks = tuple(
        check
        for name in sorted(blocks)
        if name not in _RESERVED_BLOCKS and name.lower().endswith(".md")
        for check in _acceptance_checks(blocks[name], source=name)
    )
    return staged_asset_env_defects(checks, read_staged_assets(blueprint_dir))


class CriteriaDefect(SpecificationError):
    """A criterion that violates the authoring contract and needs a corrected artifact.

    Raised from plan validation so the artifact repair loop re-emits the owning specification.
    It is deliberately distinguishable from every other validation failure: when the repair
    budget is exhausted the plan is still worth writing. Discarding several accepted batches of
    correct planning over one bad snippet is the failure mode the repair loop exists to avoid,
    and the criterion has a second line of defence — it is recorded as a blocking decision
    against its story, which parks that story until a Commander answers.

    ``defects`` carries each contributing criterion tagged with the validator that found it
    (``kind``), so the repair loop can group repair calls by shared cause instead of dumping
    every cited file into one oversized prompt regardless of how many distinct bugs they carry.
    """

    def __init__(
        self, message: str, defects: tuple[tuple[str, MalformedAcceptance], ...] = ()
    ) -> None:
        super().__init__(message)
        self.defects = defects


class DatabaseDefect(SpecificationError):
    """A persistence defect that is decidable from the declaration, and so must be repaired.

    Deliberately a sibling of :class:`CriteriaDefect` rather than a subclass. Both carry
    ``defects`` in the same shape, so both drive the artifact repair loop — grouped by kind,
    chunked, and budgeted to reach every chunk. They part at exhaustion. A criterion that still
    cannot be written is recorded as a blocking decision and the plan is kept, because the rest
    of the planning is sound and a Commander can answer for one snippet. A persistence defect is
    not like that: the schema, the operation surface, and the citations either agree or they do
    not, nothing about the disagreement needs a human to decide, and Build would implement it.
    Exhausting the repair budget on one means the model could not produce a coherent persistence
    boundary, so the run fails and writes nothing rather than handing forward a plan whose
    storage contract is known to be wrong.
    """

    def __init__(
        self, message: str, defects: tuple[tuple[str, MalformedAcceptance], ...] = ()
    ) -> None:
        super().__init__(message)
        self.defects = defects


#: Runner modes that enumerate a suite without executing a case. A non-terminal story may
#: invoke the authoritative runner in one of these and in no other way: listing proves the
#: corpus parses and the harness starts while requiring nothing of the code under test.
_RUNNER_LIST_MODES = ("--list", "--collect-only", "--dry-run", "--list-tests", "--co")


def _criteria_missing_defects(
    blocks: dict[str, str], plan: BuildPlan, blueprint_dir: Path
) -> tuple[MalformedAcceptance, ...]:
    """Return each story Blueprint carrying no criterion when its story has none elsewhere.

    The same rule ``plan verify`` applies at the end of planning, raised here so the artifact
    repair loop authors the criteria while the batch that owns them can still be re-emitted.
    ``DATABASE.md`` is not exempt: its generated code is the product its criteria measure.
    """
    from drydock.acceptance import parse_programmatic_acceptance_text
    from drydock.plan_verify import criteria_missing, implements_of

    def count(name: str) -> int | None:
        text = blocks.get(name)
        if text is None:
            text = (blueprint_dir / name).read_text(encoding="utf-8")
        try:
            return len(parse_programmatic_acceptance_text(text, source=name))
        except ValueError:
            return None  # ``_malformed_acceptance_defects`` reports an unreadable container

    stories = tuple(
        (block.block_id, implements_of(block))
        for block in plan.blocks
        if block.block_type == "story"
    )
    # A name neither emitted nor on disk is absent, and ``criteria_missing`` counts it as none.
    criteria = {
        name: count(name)
        for _, implements in stories
        for name in implements
        if name and (name in blocks or (blueprint_dir / name).is_file())
    }
    return tuple(
        MalformedAcceptance(check_id=f"story {story_id}", source=name, reason=reason)
        for story_id, name, reason in criteria_missing(stories, criteria)
    )


def _acceptance_order_defects(
    blocks: dict[str, str], plan: BuildPlan, blueprint_dir: Path
) -> tuple[MalformedAcceptance, ...]:
    """Each criterion calling a CLI command a later-block story provides.

    The same rule ``plan verify`` applies at the end of planning, raised here so the artifact
    repair loop moves the coverage while the owning batch can still be re-emitted. ``plan
    repair`` cannot fix this kind: it needs the story topology, not a criterion rewrite.
    """
    from drydock.plan_verify import cli_order_findings

    def checks_for(name: str):
        text = blocks.get(name)
        if text is None:
            path = blueprint_dir / name
            if not path.is_file():
                return ()
            text = path.read_text(encoding="utf-8")
        return _acceptance_checks(text, source=name)

    return tuple(
        MalformedAcceptance(check_id=check_id, source=filename, reason=detail)
        for filename, check_id, detail in cli_order_findings(plan, checks_for)
    )


def _untested_operation_defects(blocks: dict[str, str]) -> tuple[MalformedAcceptance, ...]:
    """Each repository operation the emitted ``DATABASE.md``'s criteria never call.

    The same rule ``plan verify`` applies, raised while the database batch can still be
    re-emitted. A ``DATABASE.md`` with no criterion is reported once, as criteria-missing.
    """
    from drydock.acceptance import parse_programmatic_acceptance_text
    from drydock.plan_verify import untested_operation_reason, untested_operations

    text = blocks.get(DATABASE_BLOCK)
    if text is None:
        return ()
    try:
        codes = [
            check.code for check in parse_programmatic_acceptance_text(text, source=DATABASE_BLOCK)
        ]
    except ValueError:
        return ()  # ``_malformed_acceptance_defects`` reports an unreadable container
    if not codes:
        return ()
    return tuple(
        MalformedAcceptance(
            check_id=operation, source=DATABASE_BLOCK, reason=untested_operation_reason(operation)
        )
        for operation in untested_operations(text, codes)
    )


def _undeclared_operation_defects(blocks: dict[str, str]) -> tuple[MalformedAcceptance, ...]:
    """Each emitted criterion calling a repository operation ``DATABASE.md`` does not declare.

    The same rule ``plan verify`` applies, raised while the criterion's Blueprint can still be
    re-emitted: the generated package raises ``UnknownOperation`` for the call on every run.
    """
    from drydock.plan_verify import undeclared_operation_calls

    database = blocks.get(DATABASE_BLOCK)
    if database is None:
        return ()
    return tuple(
        MalformedAcceptance(check_id=check.check_id, source=name, reason="; ".join(reasons))
        for name in sorted(blocks)
        if name not in _RESERVED_BLOCKS and name.lower().endswith(".md")
        for check in _acceptance_checks(blocks[name], source=name)
        if (reasons := undeclared_operation_calls(database, check.code))
    )


def _runner_invocation_defects(
    blocks: dict[str, str], plan: BuildPlan, blueprint_dir: Path
) -> tuple[MalformedAcceptance, ...]:
    """Return every non-terminal story whose acceptance runs the authoritative runner.

    The terminal story is the last story in the build order — the story every other story
    precedes — and it is the only one whose acceptance may execute the imported suite. A partial
    capability fails most of an authoritative corpus by construction, and its unimplemented cases
    exhaust the runner's per-case timeout instead of returning, so a mid-build invocation costs
    the most exactly where it teaches the least and is routinely abandoned as hung.

    Detection is deliberately narrow. Only a staged asset that reads as a suite runner counts,
    and an invocation carrying a list or dry-run flag is permitted: that is the staging story's
    one legitimate use, and it executes nothing.
    """
    assets = read_staged_assets(blueprint_dir)
    runners = tuple(
        relative
        for relative, text in assets.items()
        if relative.lower().endswith((".py", ".sh"))
        and any(mode in text for mode in _RUNNER_LIST_MODES)
    )
    if not runners:
        return ()
    stories = [block for block in plan.blocks if block.block_type == "story"]
    if len(stories) < 2:
        return ()
    terminal = stories[-1].block_id
    spec_owner = {
        str(name): block.block_id
        for block in stories
        for name in (
            block.fields.get("implements", ())
            if isinstance(block.fields.get("implements", ()), tuple)
            else (block.fields.get("implements", ""),)
        )
        if name
    }
    defects: list[MalformedAcceptance] = []
    for name in sorted(blocks):
        if name in _RESERVED_BLOCKS or not name.lower().endswith(".md"):
            continue
        owner = spec_owner.get(name)
        if owner is None or owner == terminal:
            continue
        for check in _acceptance_checks(blocks[name], source=name):
            for runner in runners:
                if runner not in check.code:
                    continue
                if any(mode in check.code for mode in _RUNNER_LIST_MODES):
                    continue
                defects.append(
                    MalformedAcceptance(
                        check_id=check.check_id,
                        source=name,
                        reason=(
                            f"story {owner} is not the terminal story ({terminal}) and its "
                            f"acceptance executes the authoritative runner {runner}. Gate this "
                            "story on its own declared behavior, or invoke the runner in list "
                            "mode, which enumerates the suite without running a case."
                        ),
                    )
                )
    return tuple(defects)


def _malformed_acceptance_defects(blocks: dict[str, str]) -> tuple[MalformedAcceptance, ...]:
    """Return every acceptance criterion in the emitted specs that is not Python, or not parseable.

    This asks only whether the criterion compiles and whether its container is properly
    delimited — facts about the file, not predictions about whether an expectation is correct.
    Either defect means the criterion can never execute under any implementation.

    It does not stop the plan. The criterion is written out as authored, reported as a warning,
    and raised as a blocking decision against the owning story, so the operator decides. At run
    time it raises in its own frame and settles UNVERIFIED, gating nothing.
    """
    from drydock.acceptance import malformed_criteria, parse_programmatic_acceptance_text

    defects: list[MalformedAcceptance] = []
    for name in sorted(blocks):
        if name in _RESERVED_BLOCKS:
            continue
        try:
            checks = parse_programmatic_acceptance_text(blocks[name], source=name)
        except ValueError as exc:
            # The container itself is unpaired, so no criterion id can be named.
            defects.append(MalformedAcceptance(check_id="", source=name, reason=str(exc)))
            continue
        defects.extend(malformed_criteria(checks))
    return tuple(defects)


def _weak_acceptance_defects(blocks: dict[str, str]) -> tuple[MalformedAcceptance, ...]:
    """Return every criterion whose status assertion admits contradictory outcomes.

    The sibling of ``_malformed_acceptance_defects``. That one catches a criterion that cannot
    execute; this one catches a criterion that executes and proves nothing — a real run produced
    37 of them, 22% of the plan's gates, each satisfied by an application with no routes at all.
    A story whose acceptance is green on an empty implementation reports progress that has not
    happened, which is the one failure Drydock exists to prevent.

    Reported as a warning and a material decision rather than a blocking one. A stub is a
    legitimate state for a Blueprint to specify and its criterion is not the defect; a criterion
    that declines to say what the stub answers is.
    """
    from drydock.acceptance import parse_programmatic_acceptance_text, weak_acceptance_defects

    defects: list[MalformedAcceptance] = []
    for name in sorted(blocks):
        if name in _RESERVED_BLOCKS:
            continue
        try:
            checks = parse_programmatic_acceptance_text(blocks[name], source=name)
        except ValueError:
            # Unparseable containers are ``_malformed_acceptance_defects``' business, not this
            # pass's; reporting the same file twice helps nobody.
            continue
        defects.extend(weak_acceptance_defects(checks))
    return tuple(defects)


def weak_acceptance_decisions(
    defects: tuple[MalformedAcceptance, ...],
    *,
    unattended: bool = False,
) -> tuple[Decision, ...]:
    """Record each potentially weak status assertion for the Commander to review.

    ``severity: material`` and not ``blocking``: these criteria execute, and a plan full of stubs
    is a legitimate early pass. The record exists so the weakness is counted and visible rather
    than discovered when the build reports acceptance it never earned.
    """
    return tuple(
        Decision(
            id=f"weak-acceptance-{defect.source}-{defect.check_id or 'container'}",
            type="text",
            severity="material",
            origin="plan",
            blueprint=defect.source,
            story=None,
            status="recommended" if unattended else "open",
            archived=False,
            title=f"Review status assertion in {defect.check_id or 'container'}",
            description=(
                f"{defect.rendered}\n\n"
                "Review the complete criterion, including later assertions, before changing it. "
                "Where appropriate, pin the status the implementation answers "
                "with — a stub that answers is a real contract and a real test — or assert the "
                "not-found status alone as a deliberate negative probe. A criterion that needs a "
                "row to exist creates it through the public interface first rather than admitting "
                "the status that says it never existed."
            ),
            options=(),
            system_choice="",
        )
        for defect in defects
    )


def _normalize_unterminated_acceptance_blocks(blocks: dict[str, str]) -> tuple[str, ...]:
    """Close ``=== AC <id> ===`` blocks whose ``=== END AC <id> ===`` the model omitted.

    Dropping terminators is the plan model's most expensive habit: one batch in a real ``jq`` run
    emitted nineteen openers and zero closers, and because an unclosed block is a hard error the
    whole plan — six accepted batches, ten LLM calls, 944k input tokens — was discarded and
    nothing was written. The policy settled for a criterion that does not compile applies exactly
    here: keep the plan, repair what is unambiguous, and report what was repaired.

    Only the unambiguous shape is repaired. An open marker followed by another open marker, or a
    trailing open marker at the end of the block, has exactly one possible boundary, and
    ``body_is_a_complete_cut`` confirms the boundary is where the marker is. A mismatched end
    id, a stray end marker, and a duplicate id have no single answer and are left to the hard
    error in ``parse_delimited_acceptance``.

    On output that already alternates strictly this inserts nothing and returns no warnings, so
    it cannot change a plan that validates today.
    """
    normalized: list[str] = []
    for name in sorted(blocks):
        if name in _RESERVED_BLOCKS:
            continue
        text = blocks[name]
        markers = sorted(
            [(match.start(), match.end(), "open", match) for match in AC_OPEN_RE.finditer(text)]
            + [(match.start(), match.end(), "end", match) for match in AC_END_RE.finditer(text)]
            # An id-less end marker is a terminator, not a missing one; the fused-boundary pass
            # names it. Treating it as absent appended a terminator after the section's prose.
            + [
                (match.start(), match.end(), "end", match)
                for match in AC_BARE_END_RE.finditer(text)
            ],
            key=lambda item: item[0],
        )
        if not markers:
            continue
        # Walk backwards so each insertion offset stays valid against the original text.
        repairs: list[tuple[int, str]] = []
        for index, (start, end, kind, match) in enumerate(markers):
            if kind != "open":
                continue
            following = markers[index + 1] if index + 1 < len(markers) else None
            if following is not None and following[2] == "end":
                continue
            boundary = following[0] if following is not None else len(text)
            body = text[end:boundary]
            if not body_is_a_complete_cut(body):
                continue
            ident = match.group("id").strip()
            terminator = f"=== END AC {ident} ===\n"
            if not body.endswith("\n"):
                terminator = "\n" + terminator
            repairs.append((boundary, terminator))
            normalized.append(
                f"{name} [{ident}]: missing '=== END AC {ident} ===' inserted; "
                "the model omitted the terminator"
            )
        for boundary, terminator in reversed(repairs):
            text = text[:boundary] + terminator + text[boundary:]
        blocks[name] = text
    return tuple(normalized)


#: Unambiguous spellings of the three Access values the persistence contract defines. A combined
#: surface reads as ``read-write`` rather than collapsing to ``write``: once a Blueprint must cite
#: the pattern it uses, a collapsed level rejects the read-only consumer that cites it honestly.
_ACCESS_SYNONYMS = {
    "read": "read",
    "read-only": "read",
    "read only": "read",
    "readonly": "read",
    "get": "read",
    "list": "read",
    "query": "read",
    "select": "read",
    "write": "write",
    "write-only": "write",
    "writeonly": "write",
    "append": "write",
    "create": "write",
    "insert": "write",
    "update": "write",
    "upsert": "write",
    "delete": "write",
    "mutate": "write",
    "read-write": "read-write",
    "read/write": "read-write",
    "read-and-write": "read-write",
    "read and write": "read-write",
    "read, write": "read-write",
    "readwrite": "read-write",
    "rw": "read-write",
}

_ACCESS_ROW_RE = re.compile(
    r"^(\|\s*Access\s*\|\s*)([^|\n]+?)(\s*\|)\s*$", re.MULTILINE | re.IGNORECASE
)


def _normalize_database_access_values(blocks: dict[str, str]) -> tuple[str, ...]:
    """Rewrite each unambiguous ``| Access |`` spelling to the value the contract defines.

    A live run lost a whole plan — 39 accepted Blueprints across 9 LLM calls — to one cell reading
    ``read-write`` where the contract admits ``read`` or ``write``. The operation it described was
    correct and the model's intent was not in doubt; only the spelling was outside the vocabulary.

    Only a recognized spelling is rewritten. Anything else is left exactly as written, so a value
    Drydock cannot read without guessing still reaches the contract parser and is surfaced there
    rather than silently reinterpreted.
    """
    text = blocks.get(DATABASE_BLOCK)
    if not text:
        return ()
    normalized: list[str] = []

    def rewrite(match: re.Match[str]) -> str:
        written = match.group(2).strip()
        settled = _ACCESS_SYNONYMS.get(written.casefold())
        if settled is None or settled == written:
            return match.group(0)
        normalized.append(
            f"{DATABASE_BLOCK}: Access {written!r} read as {settled!r}; "
            "the contract defines read and write"
        )
        return f"{match.group(1)}{settled}{match.group(3)}"

    blocks[DATABASE_BLOCK] = _ACCESS_ROW_RE.sub(rewrite, text)
    return tuple(normalized)


def _normalize_database_dtos(blocks: dict[str, str]) -> tuple[str, ...]:
    """Derive the Input/Output tables a pattern omits from the schema table it names.

    Run before ``_normalize_database_interfaces``, which renders citations from these DTOs.
    """
    database_text = blocks.get(DATABASE_BLOCK)
    if not database_text:
        return ()
    rewritten, completed = derive_missing_dtos(database_text)
    if not completed:
        return ()
    blocks[DATABASE_BLOCK] = rewritten
    return tuple(
        f"{DATABASE_BLOCK}: {identifier} declared no Input/Output tables; derived them from the "
        "schema table its Repository operation names"
        for identifier in completed
    )


def _normalize_database_owners(blocks: dict[str, str]) -> tuple[str, ...]:
    """Point an `| Owner |` cell that names no Feature in this plan at ``DATABASE.md``.

    There is nothing here for a model to decide: the cell names something that does not own data
    in this plan, and the one checkable fact left is that no Feature claims the pattern — which
    is what ``DATABASE.md`` as owner states. A log is the honest case (every Feature appends,
    no Feature owns it); a Screen or a service name in the cell is the sloppy one, and both
    resolve the same way. Run before ``_normalize_database_interfaces``, whose rewrite is a
    function of these owners.
    """
    database_text = blocks.get(DATABASE_BLOCK)
    if not database_text:
        return ()
    blueprints = {name for name in blocks if name not in _RESERVED_BLOCKS}
    rewritten, changed = rewrite_illegal_owners(database_text, blueprints)
    if not changed:
        return ()
    blocks[DATABASE_BLOCK] = rewritten
    return tuple(
        f"{DATABASE_BLOCK}: `| Owner |` named {owner!r}, which owns no data in this plan; "
        f"the pattern is now owned by {SHARED_OWNER} and may be cited by any Blueprint"
        for owner in changed
    )


def _normalize_database_interfaces(blocks: dict[str, str]) -> tuple[str, ...]:
    """Rewrite each invalid ``## Database Interface`` section from ``DATABASE.md``.

    A citation may name only a pattern its Blueprint owns, so the section is derivable from the
    declaration. The LLM repair loop could not derive it: its prompt carries the cited Blueprints
    but not the DTO field names, and a live Marina_Luna run spent all three passes alternating
    between a prose table, an empty section, and an ``Access pattern:`` sentence. A valid section
    is left untouched, so a citation that deliberately claims less than the grant survives.

    An Owner that names no emitted Blueprint is the declaration's defect, and
    ``_database_interface_defects`` routes it to repair. It does not stop the rewrite here. An
    owner's section is a function of the patterns that name *it*, so a bad owner elsewhere cannot
    make it wrong. Only ``- None`` is withheld while one exists: the unknown owner may be this
    Blueprint's own name misspelled, and writing ``- None`` over its citations would destroy them.
    Bailing on all of them cost a Marina_Luna run its whole repair budget — four Blueprints whose
    sections this function derives exactly were handed to the model because a fifth pattern named
    an owner that did not exist.
    """
    database_text = blocks.get(DATABASE_BLOCK)
    if not database_text:
        return ()
    try:
        contract = parse_database_contract(database_text)
    except SpecificationError:
        return ()
    blueprints = {name for name in blocks if name not in _RESERVED_BLOCKS}
    unknown_owner = any(not legal_owner(pattern.owner, blueprints) for pattern in contract.patterns)
    owners = {pattern.owner for pattern in contract.patterns}
    normalized: list[str] = []
    for name in sorted(blocks):
        if name in _RESERVED_BLOCKS or name == DATABASE_BLOCK or not name.endswith(".md"):
            continue
        text = blocks[name]
        try:
            uses = parse_database_interface(text, source=name)
            validate_database_interfaces(contract, {name: uses})
            if uses or name not in owners:
                continue
            reason = "cites no access pattern it owns"
        except SpecificationError as exc:
            reason = str(exc).split(" — ", 1)[0]
        if unknown_owner and name not in owners:
            continue
        blocks[name] = replace_database_interface(text, render_database_interface(contract, name))
        normalized.append(
            f"{name}: ## Database Interface rewritten from {DATABASE_BLOCK} ({reason})"
        )
    return tuple(normalized)


def _normalize_fused_acceptance_boundaries(blocks: dict[str, str]) -> tuple[str, ...]:
    """Split every fused acceptance boundary in ``blocks``. See ``split_fused_acceptance_boundary``.

    The unambiguous sibling of the shape ``_normalize_unterminated_acceptance_blocks`` already
    repairs: there the model dropped a terminator but wrote the next block's own opener; here it
    fuses two criteria under one opener and closes the first with the *second* criterion's id,
    never emitting that second criterion's own opener — confirmed against a live ``jq`` run where
    every one of 4 malformed Blueprint files showed exactly this shape, and where the LLM-based
    ``plan repair`` container path failed to fix it on every attempt (it reliably renames the
    wrong closer but never inserts the missing opener).
    """
    normalized: list[str] = []
    for name in sorted(blocks):
        if name in _RESERVED_BLOCKS:
            continue
        result = split_fused_acceptance_boundary(blocks[name])
        if result is None:
            continue
        text, messages = result
        blocks[name] = text
        normalized.extend(f"{name} {message}" for message in messages)
    return tuple(normalized)


def _acceptance_escape_warnings(blocks: dict[str, str]) -> tuple[str, ...]:
    """Report criterion literals whose backslash is not the escape the author wrote."""
    reported: list[str] = []
    for name in sorted(blocks):
        if name in _RESERVED_BLOCKS:
            continue
        try:
            checks = parse_programmatic_acceptance_text(blocks[name], source=name)
        except ValueError:
            continue
        for check in checks:
            for defect in escape_defects(check.code):
                reported.append(
                    f"{name} [{check.check_id}] {defect} — write the backslash as a raw "
                    'string (r"...") or double it'
                )
    return tuple(reported)


def _top_level_imports(code: str) -> dict[str, str]:
    """Map each name a criterion binds by a module-level import to that import statement."""
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return {}
    bound: dict[str, str] = {}
    for node in tree.body:
        if isinstance(node, ast.Import):
            for alias in node.names:
                name = alias.asname or alias.name.split(".")[0]
                bound[name] = ast.unparse(ast.Import(names=[alias]))
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            for alias in node.names:
                if alias.name != "*":
                    bound[alias.asname or alias.name] = ast.unparse(
                        ast.ImportFrom(module=node.module, names=[alias], level=0)
                    )
    return bound


def _splice_check_code(text: str, check: ProgrammaticAcceptance, replacement: str) -> str | None:
    """Return ``text`` with one criterion's code replaced, or ``None`` when its span is not found.

    Located by the criterion's own delimiters and then by the exact code inside them, so a repair
    rewrites that criterion and nothing else in the file — including a sibling whose code is
    identical.
    """
    opening = next(
        (
            match
            for match in AC_OPEN_RE.finditer(text)
            if match.group("id").strip() == check.check_id
        ),
        None,
    )
    if opening is None:
        return None
    closing = next(
        (
            match
            for match in AC_END_RE.finditer(text, opening.end())
            if match.group("id").strip() == check.check_id
        ),
        None,
    )
    if closing is None:
        return None
    offset = text[opening.end() : closing.start()].find(check.code)
    if offset < 0:
        return None
    start = opening.end() + offset
    return text[:start] + replacement + text[start + len(check.code) :]


def _normalize_standalone_imports(blocks: dict[str, str]) -> tuple[str, ...]:
    """Give each AC the import its sibling criteria already state for a name it reads unbound.

    Each criterion executes as an isolated script, and the model habitually writes the import
    once and omits it from the next block (``create_app()`` with ``from app import create_app``
    only in the neighbouring criterion). The import is taken only where it is unambiguous: every
    sibling criterion in the same Blueprint that binds the name binds it with the same statement.
    ``subprocess`` is standard library and needs no sibling. Anything else stays undefined and is
    reported as before.
    """
    normalized: list[str] = []
    for name in sorted(blocks):
        if name in _RESERVED_BLOCKS:
            continue
        try:
            checks = parse_programmatic_acceptance_text(blocks[name], source=name)
        except ValueError:
            continue
        sibling_imports: dict[str, set[str]] = {}
        for check in checks:
            for bound, statement in _top_level_imports(check.code).items():
                sibling_imports.setdefault(bound, set()).add(statement)
        text = blocks[name]
        for check in checks:
            added: list[str] = []
            for missing in unresolved_globals(check.code):
                if missing == "subprocess":
                    added.append("import subprocess")
                elif len(statements := sibling_imports.get(missing, set())) == 1:
                    added.append(next(iter(statements)))
            if not added:
                continue
            replacement = "\n".join(added) + "\n\n" + check.code
            spliced = _splice_check_code(text, check, replacement)
            if spliced is not None:
                text = spliced
                normalized.extend(
                    f"{name} [{check.check_id}]: added the required standalone import subprocess"
                    if statement == "import subprocess"
                    else f"{name} [{check.check_id}]: added the standalone import {statement} "
                    "its sibling criteria use"
                    for statement in added
                )
        blocks[name] = text
    return tuple(normalized)


def _factory_bindings(code: str) -> tuple[str, ...]:
    """Return the assignments that bind each module name a criterion imports from and then reads.

    ``from app import create_app`` followed by ``client = app.test_client()`` is one slip with one
    reading: the criterion imported the factory it needs and then reached for a name the import
    never bound. The module object would not answer ``test_client`` even if it were imported, so
    ``app = create_app()`` is the only construction the criterion can have meant, and it is the
    construction its sibling criteria in the same Blueprint already write.

    Taken only where nothing else is plausible: the unbound name is not a standard library module,
    exactly one name is imported from the module rooted at it, and no attribute read of that name
    matches a submodule of the import — ``marina.db`` after ``from marina.db import Session`` means
    the module, not the session, and is left for ``plan verify`` to report.
    """
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return ()
    bindings: list[str] = []
    for missing in unresolved_globals(code):
        if missing in sys.stdlib_module_names:
            continue
        imported: set[str] = set()
        submodules: set[str] = set()
        for node in tree.body:
            if not isinstance(node, ast.ImportFrom) or node.level != 0 or not node.module:
                continue
            path = node.module.split(".")
            if path[0] != missing:
                continue
            submodules.update(path[1:])
            imported.update(alias.asname or alias.name for alias in node.names if alias.name != "*")
        if len(imported) != 1:
            continue
        if any(
            isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Name)
            and node.value.id == missing
            and node.attr in submodules
            for node in ast.walk(tree)
        ):
            continue
        bindings.append(f"{missing} = {next(iter(imported))}()")
    return tuple(bindings)


def _normalize_factory_bindings(blocks: dict[str, str]) -> tuple[str, ...]:
    """Bind, after its imports, each name a criterion imports a factory from and then reads.

    Runs after :func:`_normalize_standalone_imports`, whose additions can supply the import this
    reading is drawn from. The assignment goes below the criterion's last import rather than above
    its code, because the name it calls is bound by that import.
    """
    normalized: list[str] = []
    for name in sorted(blocks):
        if name in _RESERVED_BLOCKS:
            continue
        try:
            checks = parse_programmatic_acceptance_text(blocks[name], source=name)
        except ValueError:
            continue
        text = blocks[name]
        for check in checks:
            if not (bindings := _factory_bindings(check.code)):
                continue
            replacement = _with_bindings_after_imports(check.code, bindings)
            if replacement is None:
                continue
            spliced = _splice_check_code(text, check, replacement)
            if spliced is None:
                continue
            text = spliced
            normalized.extend(
                f"{name} [{check.check_id}]: bound the name its import left undefined with "
                f"{binding}"
                for binding in bindings
            )
        blocks[name] = text
    return tuple(normalized)


def _with_bindings_after_imports(code: str, bindings: Sequence[str]) -> str | None:
    """Return ``code`` with ``bindings`` inserted below its last top-level import."""
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return None
    last = max(
        (
            node.end_lineno or node.lineno
            for node in tree.body
            if isinstance(node, (ast.Import, ast.ImportFrom))
        ),
        default=0,
    )
    if not last:
        return None
    lines = code.splitlines(keepends=True)
    prefix = "".join(lines[:last])
    if not prefix.endswith("\n"):
        prefix += "\n"
    return prefix + "".join(f"{binding}\n" for binding in bindings) + "".join(lines[last:])


def _selected_rigging(target_dir: Path) -> list[str]:
    """The Rigging files the Target's Technology Stack names, or ``[]`` when it has no stack."""
    if not technology_stack.path_for(target_dir).is_file():
        return []
    return technology_stack.stack_files(target_dir)


def _foundation_import_rewrites(
    code: str, owners: Mapping[str, FoundationContract]
) -> tuple[str, tuple[tuple[str, str, str], ...]] | None:
    """Return ``code`` importing each published entry callable from the foundation that owns it.

    ``from marina_app import create_app`` on a FastAPI Target has found the right symbol under an
    invented name; the selected web server publishes it in ``app_server.main`` and nowhere else.
    An import already from a selected foundation's package is left alone, even when it binds a
    name another foundation publishes. Rewritten only where the statement imports that one name, so a sibling name it also imports
    from the invented package is left for ``plan verify`` rather than silently dropped. Returns
    ``(code, ((callable, old module, new module), ...))``, or ``None`` when nothing changes.
    """
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return None
    lines = code.splitlines(keepends=True)
    changes: list[tuple[str, str, str]] = []
    nodes = sorted(
        (node for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)),
        key=lambda node: node.lineno,
        reverse=True,
    )
    # An import from any selected foundation's package names a governed module, not an
    # invented one: ``from app_server import main`` is the web module, not the cli entry.
    published = {contract.package for contract in owners.values() if contract.package}
    for node in nodes:
        if node.level != 0 or not node.module or len(node.names) != 1:
            continue
        alias = node.names[0]
        owner = owners.get(alias.name)
        if owner is None or node.module.split(".", 1)[0] in published:
            continue
        start, end = node.lineno - 1, (node.end_lineno or node.lineno) - 1
        indent = lines[start][: len(lines[start]) - len(lines[start].lstrip())]
        bound = f" as {alias.asname}" if alias.asname else ""
        newline = "\n" if lines[end].endswith("\n") else ""
        lines[start : end + 1] = [
            f"{indent}from {owner.entry_module} import {alias.name}{bound}{newline}"
        ]
        changes.append((alias.name, node.module, owner.entry_module))
    if not changes:
        return None
    return "".join(lines), tuple(reversed(changes))


def _normalize_foundation_imports(
    blocks: dict[str, str], selected: Sequence[str]
) -> tuple[str, ...]:
    """Import each published entry callable from the package its selected foundation publishes.

    Runs after :func:`_normalize_factory_bindings`, which reads the invented module name to bind
    the instance the criterion meant; rewriting the import first would hide that name from it.
    """
    owners = entry_owners(selected)
    if not owners:
        return ()
    normalized: list[str] = []
    for name in sorted(blocks):
        if name in _RESERVED_BLOCKS:
            continue
        try:
            checks = parse_programmatic_acceptance_text(blocks[name], source=name)
        except ValueError:
            continue
        text = blocks[name]
        for check in checks:
            if (rewritten := _foundation_import_rewrites(check.code, owners)) is None:
                continue
            spliced = _splice_check_code(text, check, rewritten[0])
            if spliced is None:
                continue
            text = spliced
            normalized.extend(
                f"{name} [{check.check_id}]: imported `{symbol}` from `{new}`, where the "
                f"{owners[symbol].kind} foundation publishes it, instead of `{old}`"
                for symbol, old, new in rewritten[1]
            )
        blocks[name] = text
    return tuple(normalized)


def _published_client_rewrite(
    code: str, owners: Mapping[str, FoundationContract]
) -> tuple[str, str, str] | None:
    """Return ``(code, old, new)`` with a hand-built client replaced by the published callable.

    ``create_app().test_client()`` is Flask's API; on FastAPI it raises ``AttributeError`` and on
    every stack it bypasses the client the foundation publishes. The replacement is fixed by the
    contract — ``web_client()`` from ``app_server.testing`` — so it is made here rather than paid
    for in a repair pass. The entry import is dropped when nothing else reads the entry.
    """
    for entry, owner in owners.items():
        if not owner.fixture:
            continue
        old = f"{entry}().test_client()"
        pattern = re.compile(rf"(?<![\w.]){re.escape(entry)}\(\)\.test_client\(\)")
        if not pattern.search(code):
            continue
        rewritten = pattern.sub(f"{owner.fixture}()", code)
        try:
            tree = ast.parse(rewritten)
        except SyntaxError:
            return None
        statement = f"from {owner.fixture_module} import {owner.fixture}"
        lines = rewritten.splitlines(keepends=True)
        still_read = any(isinstance(node, ast.Name) and node.id == entry for node in ast.walk(tree))
        entry_import = next(
            (
                node
                for node in tree.body
                if isinstance(node, ast.ImportFrom)
                and [alias.name for alias in node.names] == [entry]
                and node.names[0].asname is None
            ),
            None,
        )
        if entry_import is not None and not still_read:
            start, end = entry_import.lineno - 1, (entry_import.end_lineno or entry_import.lineno)
            lines[start:end] = [f"{statement}\n"]
            rewritten = "".join(lines)
        else:
            placed = _with_bindings_after_imports(rewritten, (statement,))
            rewritten = placed if placed is not None else f"{statement}\n{rewritten}"
        return rewritten, old, f"{owner.fixture}()"
    return None


def _normalize_published_clients(
    blocks: dict[str, str], selected: Sequence[str]
) -> tuple[str, ...]:
    """Replace each hand-built client with the one the selected foundation publishes.

    Runs after :func:`_normalize_foundation_imports`, so the entry import it removes is already
    the published one.
    """
    owners = entry_owners(selected)
    if not owners:
        return ()
    normalized: list[str] = []
    for name in sorted(blocks):
        if name in _RESERVED_BLOCKS:
            continue
        try:
            checks = parse_programmatic_acceptance_text(blocks[name], source=name)
        except ValueError:
            continue
        text = blocks[name]
        for check in checks:
            if (rewritten := _published_client_rewrite(check.code, owners)) is None:
                continue
            spliced = _splice_check_code(text, check, rewritten[0])
            if spliced is None:
                continue
            text = spliced
            normalized.append(
                f"{name} [{check.check_id}]: replaced `{rewritten[1]}` with the published "
                f"`{rewritten[2]}`"
            )
        blocks[name] = text
    return tuple(normalized)


#: The plan-create output contract, measured deterministically by :mod:`drydock.plan_shape`.
#: Shape conformance is a checker, not an instruction: the prompt no longer asks the model to
#: verify its own delimiters and block completeness, because that verification is free and
#: reliable in code. Delimiter pairing is not re-checked here — the strict parser above already
#: owns pairing together with its documented recoveries.
#: Artifact *ordering* is not part of this contract: the strict parser preserves response order
#: and the waiver path already requires a terminal ``MANIFEST.md``, so re-asserting it here would
#: reject a complete plan over a fact nothing downstream depends on.
PLAN_OUTPUT_CONTRACT = OutputContract(
    required=("MANIFEST.md",),
    require_typed_headings=False,
)

#: The same contract for the declaration path. ``plan create`` asks for a topology declaration and
#: Drydock serializes the Manifest from it; the reuse and Spec Kit prompts still emit ``MANIFEST.md``
#: directly and keep :data:`PLAN_OUTPUT_CONTRACT`.
PLAN_TOPOLOGY_CONTRACT = OutputContract(
    required=(TOPOLOGY_BLOCK,),
    require_typed_headings=False,
)

#: The advisory half of the same contract. A missing typed heading is a real defect but a
#: repairable one — ``conform_specs`` is the existing second model pass for exactly this — so it
#: is reported rather than used to refuse a complete plan.
#: ``leading`` is advisory on purpose. A complete response whose declaration arrives last is
#: still a valid plan, so refusing it would trade a working run for tidiness. Ordering only
#: pays off on a *short* response, where a leading declaration is what makes the run resumable
#: — so report the deviation and let the run stand.
PLAN_SHAPE_ADVISORY = OutputContract(
    leading=TOPOLOGY_BLOCK,
    untyped=frozenset({"MANIFEST.md", "TOPOLOGY.md", "README.md", "METADATA.md"}),
)


def check_plan_shape(
    blocks: dict[str, str],
    contract: OutputContract = PLAN_OUTPUT_CONTRACT,
) -> tuple[ShapeDefect, ...]:
    """Measure Success Mode artifacts against the fatal half of the declared output contract."""
    return check_contract("", blocks, contract)


def advisory_plan_shape(blocks: dict[str, str]) -> tuple[ShapeDefect, ...]:
    """Measure the same artifacts against the repairable half of the contract."""
    return tuple(
        defect
        for defect in check_contract("", blocks, PLAN_SHAPE_ADVISORY)
        if defect.code in {"untyped-heading", "leading-artifact"}
    )


def _compute_schedule(
    declared: Sequence[PlannedStory],
    *,
    blueprint_dir: Path,
    emitted_files: dict[str, str],
    preserve_existing: bool = False,
) -> PlanComputation:
    """Verify a declared graph and compute everything positional about it.

    Sizing uses the deduplicated files assembled for a build block: Compass, governed
    specifications, context, stack, rules, and instructions. The preferred threshold guides
    grouping; the configured error threshold is an absolute gate.
    """
    from drydock.paths import get_language_dir
    from drydock.plan_graph import compute_plan
    from drydock.plan_stack import (
        block_limit_tokens,
        block_min_savings,
        block_target_tokens,
        resolve_stack_set,
    )

    language = technology_stack.declared_language(blueprint_dir.parent)
    if language:
        name = f"{language}.md"
        initializer = next((story.story_id for story in declared if name in story.stack), None)
        declared = tuple(
            replace(story, fields={**story.fields, "initializes_language": "yes"})
            if story.story_id == initializer
            else story
            for story in declared
        )
    resolved = resolve_stack_set(name for story in declared for name in story.stack)

    def specification_tokens(name: str) -> int:
        text = emitted_files.get(name)
        if text is None:
            path = blueprint_dir / name
            text = path.read_text(encoding="utf-8") if path.is_file() else ""
        return estimate_tokens(len(text.encode("utf-8")))

    compass_path = blueprint_dir.parent / "COMPASS.md"
    compass_tokens = estimate_tokens(compass_path.stat().st_size) if compass_path.is_file() else 0

    def named_file_tokens(name: str, key: str) -> int:
        names = [name]
        if key == "context" and name.endswith(".md") and not name.endswith("_compact.md"):
            names.insert(0, name.removesuffix(".md") + "_compact.md")
        elif name.endswith("_compact.md"):
            names.append(name.replace("_compact.md", ".md"))
        roots = (blueprint_dir, blueprint_dir.parent)
        if key == "rules":
            from drydock.paths import get_rigging_root

            roots = (get_rigging_root(), blueprint_dir.parent)
        candidates = [root / candidate for candidate in names for root in roots]
        for path in candidates:
            emitted = (
                emitted_files.get(path.relative_to(blueprint_dir).as_posix())
                if path.is_relative_to(blueprint_dir)
                else None
            )
            if emitted is not None:
                return estimate_tokens(len(emitted.encode()))
            try:
                return estimate_tokens(path.stat().st_size)
            except OSError:
                continue
        return 0

    def field_names(story: PlannedStory, key: str) -> tuple[str, ...]:
        value = str(story.fields.get(key, ""))
        return tuple(part.strip() for part in value.split(",") if part.strip())

    def block_size_fn(stories: Sequence[PlannedStory]) -> int:
        total = compass_tokens
        if language:
            full = any(story.fields.get("initializes_language") == "yes" for story in stories)
            language_file = get_language_dir(language) / (
                f"{language}.md" if full else f"{language}_compact.md"
            )
            total += estimate_tokens(language_file.stat().st_size)
        # Full implementation inputs win over compact context, independent of story order.
        seen_files = {story.implements for story in stories}
        total += sum(specification_tokens(name) for name in seen_files)
        stack_modes: dict[str, str] = {}
        for story in stories:
            for key in ("context", "rules"):
                names = list(field_names(story, key))
                if key == "context" and story.implements.startswith(("FEATURE-", "SCREEN-")):
                    for managed in ("ARCHITECTURE.md", "DATABASE.md"):
                        if managed in emitted_files or (blueprint_dir / managed).is_file():
                            names.append(managed.replace(".md", "_compact.md"))
                for name in names:
                    canonical = name.replace("_compact.md", ".md")
                    if canonical not in seen_files:
                        seen_files.add(canonical)
                        total += named_file_tokens(name, key)
            total += estimate_tokens(len(str(story.fields.get("instructions", "")).encode()))
            for name in story.stack:
                if language and name in {f"{language}.md", f"{language}_compact.md"}:
                    continue
                mode = story.stack_mode or "builder"
                if stack_modes.get(name) == "builder" or mode == "builder":
                    stack_modes[name] = "builder"
                else:
                    stack_modes[name] = "consumer"
        total += sum(
            resolved[name].tokens_for(mode)
            for name, mode in stack_modes.items()
            if name in resolved
        )
        return total

    limit_tokens = block_limit_tokens()
    return compute_plan(
        declared,
        target_tokens=min(block_target_tokens(), limit_tokens),
        limit_tokens=limit_tokens,
        min_savings=block_min_savings(),
        size_fn=lambda story: block_size_fn((story,)),
        block_size_fn=block_size_fn,
        preserve_existing=preserve_existing,
        guidance_stacks=frozenset(
            name
            for name in {name for story in declared for name in story.stack}
            if is_guidance(name)
        ),
    )


def _manifest_from_declaration(
    declaration: str,
    *,
    project: str,
    blueprint_dir: Path,
    emitted_files: dict[str, str],
    result: CompletedRun,
) -> tuple[str, tuple[str, ...]]:
    """Serialize ``MANIFEST.md`` from the model's topology declaration.

    A declaration has nowhere to express a position, so the model cannot assert an order it has
    not computed even by accident. Drydock verifies the declared graph and refuses an inconsistent
    one with a precise defect rather than letting it reach disk.
    """
    from drydock.plan_topology import parse_topology, parse_topology_preamble, render_manifest

    declared, defects = parse_topology(declaration)
    if not declared:
        raise SpecificationError(
            _with_execution_evidence(
                f"Plan generation failed: {TOPOLOGY_BLOCK} declared no stories.\n  "
                + "\n  ".join(defect.rendered() for defect in defects)
                + "\n  No Blueprint or Manifest artifacts were written.",
                result,
            )
        )

    computation = _compute_schedule(
        declared, blueprint_dir=blueprint_dir, emitted_files=emitted_files
    )
    if computation.fatal:
        raise SpecificationError(
            _with_execution_evidence(
                "Plan generation failed: the declared work graph is inconsistent.\n  "
                + "\n  ".join(defect.rendered() for defect in computation.fatal)
                + "\n  No Blueprint or Manifest artifacts were written.",
                result,
            )
        )

    manifest_text = render_manifest(
        project,
        computation.stories,
        computation.blocks,
        updated=datetime.now(timezone.utc).isoformat(timespec="seconds"),  # noqa: UP017
        preamble=parse_topology_preamble(declaration),
    )
    warnings = tuple(defect.rendered() for defect in defects) + tuple(
        defect.rendered() for defect in computation.warnings
    )
    return manifest_text, warnings


def _validate_plan_output(
    blocks: dict[str, str],
    blueprint_dir: Path,
    result: CompletedRun,
    source_text: str | None = None,
    *,
    project: str = "",
    enforce_criteria: bool = True,
) -> tuple[BuildPlan, tuple[str, ...]]:
    """Validate one LLM response mode and return the parsed plan for success mode.

    ``enforce_criteria`` is cleared for the final pass after the repair budget is spent, which
    lets a plan whose criteria could not be mechanically repaired proceed under the pre-existing
    warning-and-blocking-decision path rather than be discarded.

    ``source_text`` is the delimited response the blocks were parsed from, when there
    is one.  It is ``None`` for blocks recovered from write-tool-call syntax, which
    carry no ``=== NAME ===`` delimiters and therefore cannot be pairing-checked.

    Two success carriers are accepted, branched on explicitly: a ``TOPOLOGY.md`` declaration,
    which Drydock verifies, orders, blocks, and serializes into ``MANIFEST.md`` here, and a
    ``MANIFEST.md`` the model wrote directly, which the reuse and Spec Kit prompts still emit.
    """
    # Branch on which plan artifact the response carries, before anything else reads it.
    carrier = TOPOLOGY_BLOCK if TOPOLOGY_BLOCK in blocks else "MANIFEST.md"
    mode_blocks = {carrier, "PLAN_CREATE_BLOCKED.txt", "PLAN_CREATE_ERROR.txt"} & set(blocks)

    if "PLAN_CREATE_BLOCKED.txt" in blocks:
        if set(blocks) != {"PLAN_CREATE_BLOCKED.txt"}:
            raise SpecificationError(
                _with_execution_evidence(
                    "Plan generation failed: LLM output did not satisfy the artifact contract.\n"
                    "  BLOCKED MODE must emit only PLAN_CREATE_BLOCKED.txt.\n"
                    "  No Blueprint or Manifest artifacts were written.",
                    result,
                )
            )
        raise SpecificationError(
            "Planning cannot proceed. No Blueprint or Manifest artifacts were written.\n  "
            + blocks["PLAN_CREATE_BLOCKED.txt"].strip()
        )

    if "PLAN_CREATE_ERROR.txt" in blocks:
        if set(blocks) != {"PLAN_CREATE_ERROR.txt"}:
            raise SpecificationError(
                _with_execution_evidence(
                    "Plan generation failed: LLM output did not satisfy the artifact contract.\n"
                    "  ERROR MODE must emit only PLAN_CREATE_ERROR.txt.\n"
                    "  No Blueprint or Manifest artifacts were written.",
                    result,
                )
            )
        raise SpecificationError(
            "Plan generation failed: LLM reported that it could not produce a complete plan.\n"
            "  No Blueprint or Manifest artifacts were written.\n  "
            + blocks["PLAN_CREATE_ERROR.txt"].strip()
        )

    if not mode_blocks:
        raise SpecificationError(
            _with_execution_evidence(
                f"Plan generation failed: LLM output missing === {TOPOLOGY_BLOCK} === block.\n"
                "  The response must contain only delimited artifact blocks.\n"
                "  No Blueprint or Manifest artifacts were written.",
                result,
            )
        )

    if mode_blocks != {carrier}:
        raise SpecificationError(
            _with_execution_evidence(
                "Plan generation failed: LLM output mixed response modes.\n"
                "  SUCCESS MODE must not include PLAN_CREATE_BLOCKED.txt or PLAN_CREATE_ERROR.txt.\n"
                "  No Blueprint or Manifest artifacts were written.",
                result,
            )
        )

    # Success Mode is confirmed. Everything that opens must close: a header spliced onto the
    # tail of a truncated line parses as a valid block, so only the line-anchored delimiter
    # counts prove the artifact set is undamaged. Structural, never a size judgement.
    if source_text is not None:
        pairing_defects = _artifact_delimiter_defects(source_text, blocks)
        if pairing_defects:
            raise SpecificationError(
                _with_execution_evidence(
                    "Plan generation failed: LLM output has damaged artifact delimiters.\n  "
                    + "\n  ".join(pairing_defects)
                    + "\n  No Blueprint or Manifest artifacts were written.",
                    result,
                )
            )

    # Measure the artifact set against the declared output contract before anything is parsed
    # or written — an absolute, deterministic guardrail in place of the prompt's former
    # self-verification tail.
    shape_defects = check_plan_shape(
        blocks,
        PLAN_TOPOLOGY_CONTRACT if carrier == TOPOLOGY_BLOCK else PLAN_OUTPUT_CONTRACT,
    )
    if shape_defects:
        raise SpecificationError(
            _with_execution_evidence(
                "Plan generation failed: LLM output did not satisfy the declared output "
                "contract.\n  "
                + render_defects(shape_defects)
                + "\n  No Blueprint or Manifest artifacts were written.",
                result,
            )
        )

    declaration_warnings: tuple[str, ...] = ()
    if carrier == TOPOLOGY_BLOCK:
        # Zone C. The model declared what each story is, requires, and provides; Drydock verifies
        # the graph, orders it, packs it into blocks, and serializes the Manifest. The declaration
        # is transient and never reaches disk.
        blocks["MANIFEST.md"], declaration_warnings = _manifest_from_declaration(
            blocks.pop(TOPOLOGY_BLOCK),
            project=project,
            blueprint_dir=blueprint_dir,
            emitted_files={
                name: text for name, text in blocks.items() if name not in _RESERVED_BLOCKS
            },
            result=result,
        )

    # Guarantee unique block ids before validation: the model may reuse one slug
    # for a feature and its sole same-named story. Disambiguate in place so the
    # unique-id manifest is what gets validated and written to the target.
    blocks["MANIFEST.md"] = disambiguate_manifest_ids(blocks["MANIFEST.md"])
    plan = _parse_plan_text(blocks["MANIFEST.md"])

    emitted_specs = frozenset(name for name in blocks if name not in _RESERVED_BLOCKS)
    implemented_specs = {
        str(name)
        for block in plan.blocks
        if block.block_type == "story"
        for name in (
            block.fields.get("implements", ())
            if isinstance(block.fields.get("implements", ()), tuple)
            else (block.fields.get("implements", ""),)
        )
        if name
    }
    for name in emitted_specs:
        if (
            name in implemented_specs
            and name.lower().endswith(".md")
            and name not in _NON_BLUEPRINT_ARTIFACTS
        ):
            blocks[name] = _strip_retired_questions(blocks[name]) + "\n"
    # A criterion that no implementation can satisfy is not a specification, it is a build the
    # graph guarantees will fail. Strip it here, before the Manifest is validated or written,
    # so the emitted plan is one that can actually be built. Removals are reported, and the
    # assertion gate below still measures what each story has left.
    # A criterion that does not compile used to discard the whole plan. That was the wrong
    # response to the right observation: five LLM calls of correct work were thrown away over one
    # bad snippet, and the run could not be restarted from where it stood. The criterion itself
    # is harmless — it raises SyntaxError in its own frame, which the runtime classifier reads as
    # a malformed check and settles UNVERIFIED, so it gates nothing and costs the story nothing.
    #
    # So the plan is written and the defect is raised as a blocking DECISION against the owning
    # story. Interactively that asks the Commander whether the criterion is salvageable before
    # the story builds; under ``--override`` the run continues and the record survives for
    # review. Either way the pipeline processes the criterion cleanly instead of stopping on it.
    # Terminators first: every pass below parses the acceptance containers, and an unclosed one
    # raises before any of them can report anything useful about the criterion it belongs to.
    terminator_warnings = (
        _normalize_unterminated_acceptance_blocks(blocks)
        + _normalize_fused_acceptance_boundaries(blocks)
        + _normalize_database_access_values(blocks)
        + _normalize_database_dtos(blocks)
        + _normalize_database_owners(blocks)
        + _normalize_database_interfaces(blocks)
    )
    selected_rigging = _selected_rigging(blueprint_dir.parent)
    standalone_import_warnings = (
        _normalize_standalone_imports(blocks)
        + _normalize_factory_bindings(blocks)
        + _normalize_foundation_imports(blocks, selected_rigging)
        + _normalize_published_clients(blocks, selected_rigging)
    )
    escape_warnings = _acceptance_escape_warnings(blocks)
    malformed_acceptance = _malformed_acceptance_defects(blocks)
    malformed_warnings = tuple(
        f"{defect.rendered} — recorded as a blocking decision; this criterion gates nothing"
        for defect in malformed_acceptance
    ) + tuple(
        f"{defect.rendered} — recorded as a material decision; review the complete criterion"
        for defect in _weak_acceptance_defects(blocks)
    )
    forbidden_artifacts = sorted(name for name in emitted_specs if name in _NON_BLUEPRINT_ARTIFACTS)
    if forbidden_artifacts:
        names = ", ".join(forbidden_artifacts)
        raise SpecificationError(
            _with_execution_evidence(
                "Plan generation failed: LLM output emitted non-Blueprint artifacts.\n"
                f"  Forbidden artifact(s): {names}\n"
                "  No Blueprint or Manifest artifacts were written.",
                result,
            )
        )
    missing_from_response: list[str] = []
    for block in plan.blocks:
        if block.block_type != "story":
            continue
        implements = block.fields.get("implements", ())
        targets = implements if isinstance(implements, tuple) else (implements,)
        for name in targets:
            if name in _NON_BLUEPRINT_ARTIFACTS or name in _TARGET_ROOT_INPUTS:
                missing_from_response.append(
                    f"{block.block_id}: implements non-Blueprint file {name!r}"
                )
                continue
            if name and name not in emitted_specs and not (blueprint_dir / name).is_file():
                missing_from_response.append(
                    f"{block.block_id}: implements missing spec file {name!r}"
                )

    if missing_from_response:
        raise SpecificationError(
            _with_execution_evidence(
                "Plan generation failed: LLM output did not satisfy the artifact contract.\n  "
                + "\n  ".join(missing_from_response)
                + "\n  No Blueprint or Manifest artifacts were written.",
                result,
            )
        )

    # Decidable criterion defects enter the existing artifact repair loop, grouped by kind.
    # Re-emit the owning Blueprint and validate it before writing the plan; terminal verify
    # remains the final defence if the repair budget is exhausted.
    kinded_criteria_defects: tuple[tuple[str, MalformedAcceptance], ...] = (
        tuple(
            ("ordered-oracle", MalformedAcceptance(check.check_id, name, reason))
            for name in sorted(blocks)
            if name not in _RESERVED_BLOCKS and name.lower().endswith(".md")
            for check in _acceptance_checks(blocks[name], source=name)
            for reason in ordered_expectation_defects(check, blocks.get(DATABASE_BLOCK, ""))
        )
        + tuple(
            (
                "undefined-name",
                MalformedAcceptance(
                    check.check_id,
                    name,
                    f"reads undefined global name(s): {', '.join(missing)}; import or assign each name inside this criterion",
                ),
            )
            for name in sorted(blocks)
            if name not in _RESERVED_BLOCKS and name.lower().endswith(".md")
            for check in _acceptance_checks(blocks[name], source=name)
            if (missing := unresolved_globals(check.code))
        )
        + tuple(
            ("process-readiness", MalformedAcceptance(check.check_id, name, reason))
            for name in sorted(blocks)
            if name not in _RESERVED_BLOCKS and name.lower().endswith(".md")
            for check in _acceptance_checks(blocks[name], source=name)
            if (reason := process_readiness_defect(check.code)) is not None
        )
        + tuple(
            # The parsed intent falls back to the criterion ID, so presence is judged on the
            # declarations the author wrote. Exhaustion forgives this kind; verify never checks it.
            (
                "missing-intent",
                MalformedAcceptance(
                    check.check_id,
                    name,
                    "declares no nonblank `Intent:` line; add one or two `Intent:` lines stating "
                    "the behavior this criterion proves and, where useful, why its fixture "
                    "values exercise it",
                ),
            )
            for name in sorted(blocks)
            if name not in _RESERVED_BLOCKS and name.lower().endswith(".md")
            for check in _acceptance_checks(blocks[name], source=name)
            if not check.declares_intent
        )
        + tuple(("acceptance-malformed", defect) for defect in malformed_acceptance)
        + tuple(
            (kind, MalformedAcceptance(check.check_id, name, reason))
            for name in sorted(blocks)
            if name not in _RESERVED_BLOCKS and name.lower().endswith(".md")
            for check in _acceptance_checks(blocks[name], source=name)
            if (probe := selection_probe_reason(check, blueprint_dir=blueprint_dir)) is not None
            for kind, reason in (probe,)
        )
        + tuple(
            ("staged-asset-env", defect)
            for defect in _staged_asset_env_defects(blocks, blueprint_dir)
        )
        + tuple(
            ("runner-invocation", defect)
            for defect in _runner_invocation_defects(blocks, plan, blueprint_dir)
        )
        + tuple(
            ("criteria-missing", defect)
            for defect in _criteria_missing_defects(blocks, plan, blueprint_dir)
        )
        + tuple(
            ("acceptance-order", defect)
            for defect in _acceptance_order_defects(blocks, plan, blueprint_dir)
        )
        + tuple(("operation-untested", defect) for defect in _untested_operation_defects(blocks))
        + tuple(
            ("fenced-criteria", MalformedAcceptance(check_id="", source=name, reason=reason))
            for name in sorted(blocks)
            if name not in _RESERVED_BLOCKS and name.lower().endswith(".md")
            if (reason := fenced_acceptance_defect(blocks[name])) is not None
        )
        + tuple(
            ("uncalled-function", MalformedAcceptance(check.check_id, name, reason))
            for name in sorted(blocks)
            if name not in _RESERVED_BLOCKS and name.lower().endswith(".md")
            for check in _acceptance_checks(blocks[name], source=name)
            if (reason := uncalled_function_defect(check.code)) is not None
        )
        + tuple(
            ("operation-undeclared", defect) for defect in _undeclared_operation_defects(blocks)
        )
        + tuple(
            (kind, MalformedAcceptance(check_id=check.check_id, source=name, reason=reason))
            for name in sorted(blocks)
            if name not in _RESERVED_BLOCKS and name.lower().endswith(".md")
            for check in _acceptance_checks(blocks[name], source=name)
            if (
                defect := go_cli_defect(
                    check.code, go=any(Path(name).name == "go.md" for name in selected_rigging)
                )
            )
            is not None
            for kind, reason in (defect,)
        )
        if enforce_criteria
        else ()
    )
    if kinded_criteria_defects:
        raise CriteriaDefect(
            _with_execution_evidence(
                "Plan generation failed: an acceptance criterion violates the authoring contract.\n  "
                + "\n  ".join(defect.rendered for _, defect in kinded_criteria_defects)
                + "\n  No Blueprint or Manifest artifacts were written.",
                result,
            ),
            defects=kinded_criteria_defects,
        )

    # Persistence is the one part of a plan that is wholly decidable from the artifacts: the
    # schema, the operation surface, and each Blueprint's citations either agree or they do not.
    # Raising routes them into the same repair loop, and unlike a criterion they are not
    # forgiven when it is exhausted — see ``DatabaseDefect``.
    kinded_database_defects = (
        _database_contract_defects(blocks)
        + _database_table_defects(blocks)
        + _database_interface_defects(blocks)
    )
    if kinded_database_defects:
        raise DatabaseDefect(
            _with_execution_evidence(
                "Plan generation failed: the persistence declaration and the Blueprints that "
                "cite it disagree.\n  "
                + "\n  ".join(defect.rendered for _, defect in kinded_database_defects)
                + "\n  No Blueprint or Manifest artifacts were written.",
                result,
            ),
            defects=kinded_database_defects,
        )

    emitted_files = {name: text for name, text in blocks.items() if name not in _RESERVED_BLOCKS}
    # Advisory pass. Reading it strictly discarded a whole plan — six accepted batches, ten LLM
    # calls — because one emitted spec carried an unclosed acceptance container, a defect this
    # function has already recorded above as a warning and a blocking decision. The declaration
    # recommendation is worth nothing beside that, so the unreadable file contributes no checks.
    declared_checks = tuple(
        check
        for name, text in emitted_files.items()
        if name.lower().endswith(".md")
        for check in _acceptance_checks(text, source=name)
    )
    # Tooling declaration is a recommendation, never a gate. The gate it replaces asked whether
    # the model had written a ``Requires:`` line beside a check, not whether the tool was
    # installed — so a check that works perfectly on a machine where the tool has been present
    # for a decade failed planning over a missing declaration. Whether a tool is *absent* is a
    # separate question, asked by ``project_plan_requirement_decisions`` against the real
    # environment, and it is the only one that can legitimately stop anything.
    usage_recommendations = recommend_external_declarations(declared_checks)
    # A criterion that calls a staged asset without the environment that asset declares required
    # is unsatisfiable for the same reason a criterion that does not compile is: the asset exits
    # on its own usage code, so ``returncode == 0`` is false under every implementation. Reported
    # here and raised as a blocking decision, never as a plan failure.
    env_warnings = tuple(
        f"{defect.rendered} — recorded as a blocking decision; this criterion cannot pass"
        for defect in staged_asset_env_defects(declared_checks, read_staged_assets(blueprint_dir))
    )
    # Removals lead the warning list: they changed the artifact the author is about to read,
    # so they must not be buried under advisory graph notes.
    # Malformed criteria lead: they change what the operator must answer before the story
    # builds, so they must not sit below advisory graph notes.
    warnings = (
        terminator_warnings
        + standalone_import_warnings
        + escape_warnings
        + malformed_warnings
        + env_warnings
        + declaration_warnings
        + usage_recommendations
        + tuple(defect.rendered() for defect in advisory_plan_shape(emitted_files))
    ) + tuple(
        _integrity_check(
            plan,
            blueprint_dir,
            available_specs=emitted_specs,
            emitted_files=emitted_files,
        )
    )
    return plan, warnings


# ── QuarterDeck projection ──────────────────────────────────────────────────────────


def _write_quarterdeck(plan: BuildPlan, target_dir: Path) -> Path:
    quarterdeck = target_dir / "QuarterDeck"
    quarterdeck.mkdir(parents=True, exist_ok=True)
    ensure_standard_artifacts(plan.project, target_dir)
    # The QuarterDeck runtime is served from the package; only console state is written
    # into the Target (see quarterdeck_run.run_quarterdeck).
    (quarterdeck / "planning-session.md").write_text(
        f"# Planning Session: {plan.project}\n\n"
        "Review the proposed decomposition, build order, and acceptance gates on the Kanban Board. "
        "The Planning Session shows the manifest build tree for execution review.\n",
        encoding="utf-8",
    )
    (quarterdeck / "console.yaml").write_text(
        render_console(plan.project, plan_path=plan.path), encoding="utf-8"
    )
    return quarterdeck


# ── File writing ────────────────────────────────────────────────────────────────────


def _safe_blueprint_path(blueprint_dir: Path, name: str) -> Path:
    """Resolve an emitted block name under blueprint/, rejecting path traversal."""
    dest = (blueprint_dir / name).resolve()
    if blueprint_dir.resolve() not in dest.parents and dest != blueprint_dir.resolve():
        raise SpecificationError(f"Emitted file escapes the Blueprint directory: {name!r}")
    return dest


def _write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content.rstrip("\n") + "\n", encoding="utf-8", newline="\n")


def _resolve_context_name(name: str, blueprint_dir: Path) -> str | None:
    """Resolve an authored context name to a real Blueprint reference, or None to drop it.

    A ``sources/<x>`` entry is valid only when analyze promoted ``<x>`` into ``blueprint/``;
    then the prefix is stripped. A source routed to the Compass (author intent) or otherwise
    not promoted is never emitted into ``blueprint/``, so it cannot be build context and is
    dropped. ``*_compact.md`` derivatives are generated at build time, so they are kept even
    though they do not exist at plan time. Any other name is left untouched.
    """
    if name.startswith("sources/"):
        stripped = name.removeprefix("sources/")
        return stripped if (blueprint_dir / stripped).is_file() else None
    return name


def _normalize_manifest_contexts(plan_path: Path, blueprint_dir: Path) -> tuple[str, ...]:
    """Rewrite MANIFEST context fields to Drydock's deterministic compact policy.

    Returns warnings for context entries dropped because they name a source that was never
    emitted into ``blueprint/`` (only files that exist in the Blueprint may appear in the plan).
    """
    plan = parse_build_plan(plan_path)
    updates: dict[str, dict[str, str | None]] = {}
    warnings: list[str] = []
    from drydock.build import normalize_context_names

    for block in plan.blocks:
        if block.block_type not in {"story", "spike"}:
            continue
        normalized: list[str] = []
        for name in normalize_context_names(block, blueprint_dir):
            resolved = _resolve_context_name(name, blueprint_dir)
            if resolved is None:
                warnings.append(
                    f"{block.block_id}: dropped context {name!r} — not present in blueprint/ "
                    "(source routed to the Compass or never promoted); the Manifest may reference "
                    "only files that exist in the Blueprint"
                )
                continue
            normalized.append(resolved)
        normalized_tuple = tuple(normalized)
        current = block.fields.get("context", ())
        current_tuple = current if isinstance(current, tuple) else ()
        if normalized_tuple == current_tuple:
            continue
        updates[block.block_id] = {
            "context": ", ".join(normalized_tuple) if normalized_tuple else None,
        }
    batch_set_block_fields(plan_path, updates)
    return tuple(warnings)


def _prepare_manifest_in_memory(
    plan: BuildPlan,
    *,
    blueprint_dir: Path,
    emitted_files: dict[str, str],
    compass_sources: frozenset[str],
    prior_applied_specs: dict[str, AppliedSpecRecord],
    prior_block_states: dict[str, tuple[str, str | None]],
    schedule_computed: bool = False,
) -> tuple[str, ...]:
    """Merge prior state and normalize context before any target artifact write.

    ``schedule_computed`` is set when the Manifest was serialized from a topology declaration:
    the schedule was already computed from the declaration, so re-deriving it from the Manifest
    that carries it would repeat the same measurement for the same answer.
    """
    from drydock.build import is_feature_step, is_screen_step, normalize_context_names
    from drydock.build_plan import _format_applied_specs

    warnings: list[str] = []
    available = set(emitted_files)
    available.update(path.name for path in blueprint_dir.glob("*.md") if path.is_file())

    retained_applied_specs: dict[str, AppliedSpecRecord] = {}
    for name, record in prior_applied_specs.items():
        if name in emitted_files:
            digest = _sha256(emitted_files[name].encode("utf-8")).hexdigest()
            build_digest = build_relevant_text_sha256(emitted_files[name])
        else:
            path = blueprint_dir / name
            digest = _file_sha256(path) if path.is_file() else ""
            build_digest = build_relevant_sha256(path) if path.is_file() else ""
        if digest == record.sha256 or (record.build_sha256 and build_digest == record.build_sha256):
            retained_applied_specs[name] = record
    if retained_applied_specs:
        plan.set_metadata(applied_specs=_format_applied_specs(retained_applied_specs))

    for block in plan.blocks:
        updates: dict[str, str | tuple[str, ...] | None] = {}
        if block.block_type in {"story", "spike"}:
            normalized: list[str] = []
            for name in normalize_context_names(block, blueprint_dir):
                if name.startswith("sources/"):
                    promoted = name.removeprefix("sources/")
                    source_exists = (blueprint_dir / name).is_file()
                    if promoted in compass_sources or (
                        promoted not in available and not source_exists
                    ):
                        warnings.append(
                            f"{block.block_id}: dropped context {name!r} — not present in "
                            "blueprint/ (source routed to the Compass or never promoted); "
                            "the Manifest may reference only files that exist in the Blueprint"
                        )
                        continue
                    name = promoted
                normalized.append(name)
            if is_feature_step(block) or is_screen_step(block):
                for managed in ("ARCHITECTURE.md", "DATABASE.md"):
                    compact = managed.replace(".md", "_compact.md")
                    if managed in available and compact not in normalized:
                        normalized.append(compact)
            current = block.fields.get("context", ())
            current_tuple = current if isinstance(current, tuple) else ()
            if tuple(normalized) != current_tuple:
                updates["context"] = tuple(normalized) if normalized else None

        prior_state, prior_finding = prior_block_states.get(block.block_id, ("pending", None))
        if prior_state != "pending":
            implementations = block.fields.get("implements", ())
            names = implementations if isinstance(implementations, tuple) else (implementations,)
            dirty = False
            for name in (str(item) for item in names if item):
                record = prior_applied_specs.get(name)
                if record is None:
                    dirty = True
                    break
                if name in emitted_files:
                    digest = _sha256(emitted_files[name].encode("utf-8")).hexdigest()
                    build_digest = build_relevant_text_sha256(emitted_files[name])
                else:
                    path = blueprint_dir / name
                    digest = _file_sha256(path) if path.is_file() else ""
                    build_digest = build_relevant_sha256(path) if path.is_file() else ""
                if digest != record.sha256 and not (
                    record.build_sha256 and build_digest == record.build_sha256
                ):
                    dirty = True
                    break
            if not dirty:
                updates["state"] = prior_state
        if block.block_type == "spike" and prior_finding:
            updates["finding"] = prior_finding
        if updates:
            plan.set_fields(block.block_id, **updates)

    if not schedule_computed:
        warnings.extend(
            _apply_computed_schedule(plan, blueprint_dir=blueprint_dir, emitted_files=emitted_files)
        )
    plan.validate()
    return tuple(warnings)


def _apply_computed_schedule(
    plan: BuildPlan,
    *,
    blueprint_dir: Path,
    emitted_files: dict[str, str],
    preserve_existing: bool = False,
) -> list[str]:
    """Compute and stamp the schedule fields the model must never author.

    Block grouping, stack-mode assignment, ordering, and sizing are Python's job. The model states
    what each story requires and provides; Zone C derives everything positional from that. Deriving
    builder/consumer mode here rather than at build time makes it visible in the QuarterDeck cost
    preview, auditable before anything runs, and independent of working-tree state.

    Sizing is a **target**, not a gate: a story or block over the single-build-pass target is
    marked and planned as-is. Some specifications are irreducible, so over-target work is a fact
    the Commander reads off the Manifest, not a reason to refuse a plan.

    A Manifest still using the legacy block taxonomy carries no ``type:`` and is left untouched.
    """
    from drydock.plan_topology import computed_field_updates, stories_from_manifest

    declared = stories_from_manifest(plan.blocks)
    if not declared:
        return []

    computation = _compute_schedule(
        declared,
        blueprint_dir=blueprint_dir,
        emitted_files=emitted_files,
        preserve_existing=preserve_existing,
    )
    if computation.fatal:
        if preserve_existing:
            raise SpecificationError(
                "Cannot optimize build blocks: "
                + "; ".join(defect.rendered() for defect in computation.fatal)
            )
        return [defect.rendered() for defect in computation.fatal]
    frozen_numbers = {
        story.block
        for story in declared
        if preserve_existing and (story.state != "pending" or story.built)
    } - {0}
    computed_ids = {
        story.story_id for story in computation.stories if story.block not in frozen_numbers
    }
    computed_nodes = {node.block_id: node for node in plan.blocks if node.block_id in computed_ids}
    ordered_nodes = [
        computed_nodes[story.story_id]
        for story in computation.stories
        if story.story_id in computed_ids
    ]
    ordered = iter(ordered_nodes)
    plan.blocks[:] = [
        next(ordered) if node.block_id in computed_ids else node for node in plan.blocks
    ]
    story_number = 0
    spike_number = 0
    for node in () if preserve_existing else plan.blocks:
        if node.block_type == "story":
            story_number += 1
            if node.number != story_number:
                node.number = story_number
                node.dirty = True
        elif node.block_type == "spike":
            spike_number += 1
            if node.number != spike_number:
                node.number = spike_number
                node.dirty = True
    for story_id, updates in computed_field_updates(computation.stories).items():
        if story_id in computed_ids:
            plan.set_fields(story_id, **updates)
    plan.set_metadata(blocks=str(len(computation.blocks)))
    return [defect.rendered() for defect in computation.warnings]


def _record_plan_error(
    target_dir: Path,
    *,
    classification: str,
    detail: str,
    execution_id: str | None,
    log_dir: Path | None,
    recovery: str,
    phase: str = "post-output validation",
) -> RecordedError:
    """Persist one plan failure and refresh its QuarterDeck projection."""
    record = write_error_record(
        target_dir,
        command="plan",
        phase=phase,
        classification=classification,
        detail=detail,
        execution_id=execution_id,
        evidence=log_dir,
        recovery=recovery,
    )
    from drydock.quarterdeck_state import refresh_commanders_chair

    refresh_commanders_chair(target_dir)
    return RecordedError(record)


def _record_plan_import_error(
    target_dir: Path,
    *,
    target: str,
    exc: ImportError,
    log_dir: Path | None,
    execution_id: str | None = None,
    phase: str = "post-output validation",
) -> RecordedError:
    return _record_plan_error(
        target_dir,
        classification="internal planning import failed",
        detail=f"{type(exc).__name__}: {exc}",
        execution_id=execution_id,
        log_dir=log_dir,
        phase=phase,
        recovery=(
            "Repair or finish updating the Drydock installation and verify its planner imports. "
            "Use a consistent checkout without source edits during execution, then start a "
            f"fresh process: drydock plan {target}"
        ),
    )


def _conflict_challenge_assembly(
    prompt_assembly: PromptAssembly,
    *,
    declaration: str,
    initial_execution_id: str | None,
) -> PromptAssembly:
    """Append one bounded challenge instruction to the complete original planning context."""
    challenge = lines_part(
        "Plan conflict challenge",
        [
            "# Plan Conflict Challenge",
            "",
            "The initial planning call declared the product conflict reproduced below. Challenge",
            "that declaration once against every authoritative input already present in this full",
            "prompt. Do not assume that project-associated runtime state is repository content.",
            "",
            "Apply these rules:",
            "- SQS, S3, databases, logs, and Marina/application-managed files are distinct from",
            "  files in a repository checkout.",
            "- “Project file” and “project-associated file” do not imply a Git checkout path.",
            "- A repository-write guardrail applies only to a destination explicitly located in",
            "  the repository.",
            "- A discovery or registration guardrail does not govern runtime processing unless",
            "  an authoritative source explicitly extends its scope.",
            "- Missing detail is not a conflict. Use a conservative reasonable interpretation.",
            "- Counts, summaries, and indexes are derived metadata. When they disagree with an",
            "  unambiguous detailed enumeration, recompute them from that enumeration and",
            "  continue. A stale derived total is not a product decision or a source correction.",
            "- Available response length is not a conflict. Emit TOPOLOGY.md first, then as many",
            "  complete declared artifacts as fit; Drydock requests the remainder in bounded",
            "  continuation passes.",
            "- A genuine conflict requires mutually exclusive authoritative requirements that",
            "  the declared precedence cannot resolve.",
            "",
            "If the declaration is unsupported, begin the Success Mode artifact batch with",
            "TOPOLOGY.md and emit as many complete declared artifacts as fit.",
            "If it is genuine, emit only PLAN_CREATE_ERROR.txt and cite the exact files, clauses,",
            "and scopes in conflict, explain why precedence cannot resolve them, and state the",
            "exact product decision or source correction required.",
            "",
            f"Initial execution ID: {initial_execution_id or '-'}",
            "",
            "Initial declaration:",
            declaration.strip(),
        ],
        kind="challenge",
    )
    return PromptAssembly(parts=(*prompt_assembly.parts, challenge))


#: Defect text that breaks the one-story-per-specification rule (``plan_graph.verify_graph``).
_ONE_SPECIFICATION_DEFECTS = (
    "exactly one specification per story",
    "exactly one owning story per specification",
)

#: Added to a topology repair only for those defects. The generic instruction preserves every
#: implements assignment, and there the assignment is itself the defect: without these rules the
#: repair has no legal move but to return the topology unchanged.
_ONE_SPECIFICATION_REPAIR_RULES = (
    "One story per specification:",
    "- A defect line ending in `set implements: <file>` is exact: apply it as written. It",
    "  takes precedence over the rules below.",
    "- `implements:` names exactly one Blueprint file. A story that lists several files",
    "  becomes one story per file.",
    "- The original story keeps its ID, its `covers:`, and the first file it listed.",
    "- Each other file gets one new story. Its ID is the filename lowercased without `.md`",
    "  (`FEATURE-SCANNER.md` -> `feature-scanner`). It is a complete `## story` block: summary,",
    "  type, kind, phase, implements, stack, depends, acceptance, instructions. Its phase is no",
    "  later than the phase of any story that depends on it.",
    "- A file listed by several stories gets exactly one new story, and every story that listed",
    "  it adds that new story to its `depends:`.",
    "- Do not rename, merge, or drop any other story.",
)


def _topology_repair_assembly(*, declaration: str, defect: str, pass_number: int) -> PromptAssembly:
    """Build a small repair prompt for a topology declaration with an invalid work graph."""
    split_rules: tuple[str, ...] = ()
    if any(marker in defect for marker in _ONE_SPECIFICATION_DEFECTS):
        split_rules = (*_ONE_SPECIFICATION_REPAIR_RULES, "")
    lines = [
        "# Plan Topology Repair",
        "",
        f"Drydock rejected this {TOPOLOGY_BLOCK} declaration. Repair only the deterministic",
        "defects reported below. Preserve every story ID, implements assignment, and story field",
        "the defects do not require you to change. Dependencies must name exact story IDs",
        "declared in this topology.",
        "",
        *split_rules,
        *emission_contract_lines((TOPOLOGY_BLOCK,)),
        "",
        f"Repair pass: {pass_number}",
        "",
        "Deterministic validation defect:",
        defect.strip(),
        "",
        f"Original {TOPOLOGY_BLOCK}, in the same form your reply must use:",
        wrap_artifact(TOPOLOGY_BLOCK, declaration),
    ]
    return PromptAssembly(parts=(lines_part("Plan topology repair", lines, kind="repair"),))


def _carries_no_artifact(text: str) -> bool:
    """Whether a reply holds no artifact at all: prose only, with nothing to parse or waive.

    Outside-text recovery judges narration around artifacts. A reply with none is a different
    outcome — the model answered in place of the task — and the only repair is to ask again.
    """
    if _WRITE_CALL_RE.search(text):
        return False
    line_patterns = (
        _OPEN_BLOCK_LINE_RE,
        _END_BLOCK_LINE_RE,
        _INVARIANT_OPEN_LINE_RE,
        _INVARIANT_END_LINE_RE,
    )
    return not any(
        pattern.match(line.strip()) for line in text.splitlines() for pattern in line_patterns
    )


#: The prior prose reply is quoted back so the model resolves what it raised; bounded so a long
#: reply cannot crowd the instruction out of a resumed turn.
_PROSE_REPLY_QUOTE_LIMIT = 4000


def _stage_one_envelope_defect(text: str, result: CompletedRun) -> str:
    """Name unresolved envelope damage without changing the rejected response."""
    pairing = pair_artifact_delimiters(text)
    defects = [f"{name}: missing closing artifact marker" for name in pairing.unclosed]
    defects.extend(
        f"{name}: closing marker has no opening artifact" for name in pairing.orphan_closes
    )
    defects.extend(
        f"{name}: artifact closed before its body ended" for name in pairing.premature_closes
    )
    if not defects:
        return ""
    # Preserve existing deterministic recovery of legacy named delimiters. Invariant
    # envelopes must close explicitly; a new opener never supplies the missing close.
    if not any(_INVARIANT_OPEN_LINE_RE.match(line.strip()) for line in text.splitlines()):
        try:
            _parse_strict_blocks(text, result)
        except SpecificationError:
            pass
        else:
            return ""
    return "\n".join(defects)


def _artifact_retry_assembly(
    prompt_assembly: PromptAssembly,
    *,
    reply: str,
    unattended: bool,
    resumed: bool,
    defect: str = "",
) -> PromptAssembly:
    """Ask once more for Stage 1 after a prose-only or malformed-envelope reply.

    A resumed Claude session already holds the planning context, so it receives the instruction
    alone. Every other provider receives the unchanged original context with the instruction
    appended, which keeps the prefix cacheable.
    """
    quoted = reply.strip()
    if not defect and len(quoted) > _PROSE_REPLY_QUOTE_LIMIT:
        quoted = quoted[:_PROSE_REPLY_QUOTE_LIMIT] + " …"
    policy = (
        "No Commander is available, and no prose reply reaches a person."
        if unattended
        else "A prose reply reaches no one; Drydock reads only artifact blocks."
    )
    lines = [
        "# Plan Stage 1 Retry",
        "",
        (
            "Your previous reply had malformed artifact envelopes, so Drydock wrote nothing."
            if defect
            else "Your previous reply contained no artifact blocks, so Drydock wrote nothing."
        ),
        policy,
        "Do not ask questions or restate concerns. Resolve each point you raised from the",
        "imported sources, Compass, Technology Stack, and Foundation Contracts; choose the",
        "narrowest reading consistent with them; record each material choice in",
        "DECISIONS.json with its system_choice.",
        "Reply now with only the artifact blocks the Agent Task requires, in its delimiter form.",
        *(
            [
                "Use the previous reply below as the working draft, not as a new planning task.",
                "Do not restart planning from scratch: retain valid content and extend or revise incomplete or incorrect content",
                "as needed to satisfy the original task and the reported defects. Preserve existing",
                "story IDs, relationships, and decisions unless correcting them is necessary.",
                "Do not merely append closing markers: review and complete each artifact's body.",
                "Return both complete updated artifacts as a complete replacement: TOPOLOGY.md first,",
                "then DECISIONS.json. Do not return only additions, a patch, or a continuation fragment.",
                *emission_contract_lines((TOPOLOGY_BLOCK, DECISIONS_BLOCK)),
                "Correct these exact boundary defects:",
                defect,
            ]
            if defect
            else []
        ),
        "",
        "Your previous reply:",
        "",
        quoted,
    ]
    instruction = lines_part("Plan artifact retry", lines, kind="repair")
    if resumed:
        return PromptAssembly(parts=(instruction,))
    return PromptAssembly(parts=(*prompt_assembly.parts, instruction))


def analyzed_story_ids(blueprint_dir: Path) -> tuple[str, ...]:
    """Story IDs declared by the Target's ``ANALYSIS.md``, or none when it has no Story List."""
    from drydock.quarterdeck_state import analysis_story_ids

    analysis_path = blueprint_dir.parent / "ANALYSIS.md"
    if not analysis_path.is_file():
        return ()
    return analysis_story_ids(analysis_path.read_text(encoding="utf-8"))


def _declaration_coverage_defect(declaration: str, blueprint_dir: Path) -> str:
    """The coverage defect in a topology declaration, or an empty string when it is sound."""
    from drydock.plan_topology import coverage_defects, story_covers

    declared, _ = parse_topology(declaration)
    fatal, _ = coverage_defects(
        [(story.story_id, story_covers(story)) for story in declared],
        analyzed_story_ids(blueprint_dir),
    )
    return "\n  ".join(fatal)


def _declaration_graph_defect(declaration: str) -> str:
    """The fatal work-graph defects in a topology declaration, or an empty string when sound.

    The graph is a function of the declaration alone, and Stage 2 never changes the frozen
    declaration, so a defect found here is certain to refuse the plan at final validation.
    """
    from drydock.plan_graph import verify_graph

    declared, _ = parse_topology(declaration)
    return "\n  ".join(defect.rendered() for defect in verify_graph(declared) if defect.fatal)


def _declaration_defect(declaration: str, blueprint_dir: Path) -> str:
    """Every defect decidable from the declaration alone, or an empty string when it is sound."""
    parts = (
        _declaration_coverage_defect(declaration, blueprint_dir),
        _declaration_graph_defect(declaration),
        _declaration_implements_defect(declaration),
    )
    return "\n  ".join(part for part in parts if part)


def _story_blueprint_name(story_id: str) -> str:
    """The Blueprint a story owns when it has none of its own: ``decoder-contract`` ->
    ``FEATURE-DecoderContract.md``."""
    words = [word for word in re.split(r"[^A-Za-z0-9]+", story_id) if word]
    return f"FEATURE-{''.join(word[:1].upper() + word[1:] for word in words)}.md"


def _blueprint_reassignments(declared: Sequence[PlannedStory]) -> dict[str, str]:
    """The one Blueprint each misassigned single-file story implements instead.

    Two repair hints once disagreed: a Target-input hint sent every story to ARCHITECTURE.md
    and the shared-specification defect sent it back, so repair alternated until exhausted
    (Toml TOML-06). Both hints now come from this single assignment. A shared file stays with
    its foundational claimant (else the first with no dependencies, else the first declared);
    every other claimant receives its own story-named Blueprint. A foundational story naming a
    Target input claims ARCHITECTURE.md; any other such story claims its story-named Blueprint.
    Multi-file stories are left to the split rules.
    """

    def is_input(name: str) -> bool:
        return name in _TARGET_ROOT_INPUTS or name in _NON_BLUEPRINT_ARTIFACTS

    current: dict[str, str] = {}
    wanted: dict[str, list[PlannedStory]] = {}
    for story in declared:
        names = specification_names(story.implements)
        if len(names) != 1:
            continue
        current[story.story_id] = names[0]
        desired = names[0]
        if is_input(desired):
            desired = (
                "ARCHITECTURE.md"
                if story.story_type == "foundational"
                else _story_blueprint_name(story.story_id)
            )
        wanted.setdefault(desired, []).append(story)

    moves: dict[str, str] = {}
    for name, stories in wanted.items():
        keeper = next(
            (story for story in stories if story.story_type == "foundational"),
            next((story for story in stories if not story.depends), stories[0]),
        )
        for story in stories:
            resolved = name if story is keeper else _story_blueprint_name(story.story_id)
            if resolved != current[story.story_id]:
                moves[story.story_id] = resolved
    return moves


def _declaration_implements_defect(declaration: str) -> str:
    """Stories whose ``implements:`` names a Target input or forbidden artifact, or a shared
    single file, each with the exact Blueprint to name instead; ``""`` when none."""
    declared, _ = parse_topology(declaration)
    moves = _blueprint_reassignments(declared)
    lines = []
    for story in declared:
        for name in specification_names(story.implements):
            if name in _TARGET_ROOT_INPUTS or name in _NON_BLUEPRINT_ARTIFACTS:
                target = moves.get(story.story_id) or _story_blueprint_name(story.story_id)
                lines.append(
                    f"story {story.story_id}: implements {name!r}, a Target input plan reads "
                    f"and never authors; set `implements: {target}`"
                )
            elif story.story_id in moves:
                lines.append(
                    f"story {story.story_id}: {name} is assigned to another story; set "
                    f"`implements: {moves[story.story_id]}` and keep its other fields"
                )
    return "\n  ".join(lines)


def _report_repair_discard(reason: str, on_text: Callable[[str], None] | None) -> None:
    """Name a repair reply Drydock could not use, so the discard is never silent."""
    if on_text is not None:
        on_text(f"[plan] topology repair discarded · {reason}\n")


def _discarded_repair(declaration: str, reason: str, on_text: Callable[[str], None] | None) -> str:
    """Report a repair Drydock could not use, and stand on the uncorrected declaration.

    For coverage, proceeding is deliberate — the same rule runs again at final validation, which
    owns the refusal. A work-graph defect is refused by the caller before Stage 2 instead.
    Reporting is what was missing: a silently discarded repair let Stage 2 spend a full batch
    pass on a topology already known to be defective, and the operator saw only the eventual
    refusal, naming a defect the model had in fact corrected.
    """
    if on_text is not None:
        on_text(f"[plan] declaration repair discarded · {reason}\n")
    return declaration


def _repair_declaration(
    declaration: str,
    *,
    blueprint_dir: Path,
    target: str,
    target_dir: Path,
    llm_provider: str | None,
    model: str | None,
    log_dir: Path | None,
    runner: Callable[..., object],
    on_text: Callable[[str], None] | None,
    attempts: int,
    initial_execution_id: str | None,
    claude_session: ClaudePromptSession | None = None,
) -> str:
    """Correct coverage and work-graph defects in the declaration before Stage 2 spends a call.

    Both are decidable the moment the topology exists, and a repair here costs one small call
    against the declaration alone. Returning an uncorrected declaration is not itself a failure;
    the caller decides whether what remains is refused now or at final validation.
    """
    for repair_pass in range(1, attempts + 1):
        defect = _declaration_defect(declaration, blueprint_dir)
        if not defect:
            return declaration
        if on_text is not None:
            on_text(f"[plan] declaration repair pass {repair_pass}/{attempts} · {defect}\n")
        assembly = _topology_repair_assembly(
            declaration=declaration, defect=defect, pass_number=repair_pass
        )
        runner_kwargs: dict[str, object] = {
            "llm": llm_provider,
            "model": model,
            "command_name": "plan",
            "output_format": "artifacts",
            "sub_command": "declaration repair",
            "parameters": {
                "target": target,
                "declaration_repair_pass": repair_pass,
                "initial_execution_id": initial_execution_id or "",
            },
            "log_dir": log_dir,
            "target": target,
            "on_text": on_text,
            "prompt_assembly": assembly,
        }
        if claude_session is not None:
            runner_kwargs.update(claude_session.invocation(assembly.rendered_text, model))
        try:
            result = cast(
                CompletedRun,
                runner(assembly.rendered_text, target_dir, **runner_kwargs),
            )
        except Exception:
            return declaration
        if not result.ok or not result.text.strip():
            return _discarded_repair(declaration, "the reply was empty", on_text)
        repair_blocks, reason = _read_repair_blocks(result)
        if reason:
            return _discarded_repair(declaration, reason, on_text)
        if set(repair_blocks) != {TOPOLOGY_BLOCK}:
            return _discarded_repair(
                declaration,
                f"the reply carried {', '.join(sorted(repair_blocks)) or 'nothing'} "
                f"rather than {TOPOLOGY_BLOCK} alone",
                on_text,
            )
        repaired = repair_blocks[TOPOLOGY_BLOCK]
        stories, defects = parse_topology(repaired)
        # A malformed or emptied re-emission is discarded whole; the accepted declaration stands.
        if defects or not stories:
            return _discarded_repair(declaration, "the re-emitted topology is malformed", on_text)
        if repaired == declaration:
            return _discarded_repair(declaration, "the topology came back unchanged", on_text)
        declaration = repaired
    return declaration


#: Plan integrity defects a topology re-emission alone can repair: each is stated entirely in a
#: field the declaration owns, so the authored Blueprint artifacts stay valid and untouched.
_TOPOLOGY_FIELD_DEFECTS = (
    "analyzed stories are not delivered by any Manifest story:",
    "Commander story guidance is not matched by any Manifest story:",
)


def _is_repairable_topology_defect(exc: Exception) -> bool:
    text = str(exc)
    if text.startswith("Plan generation failed: the declared work graph is inconsistent."):
        return True
    if not text.startswith("Plan integrity check failed:"):
        return False
    # Repair only when every reported defect is a declaration-field defect; a mixed report
    # needs artifact repair, which the caller reaches when this returns False.
    defects = [line.strip() for line in text.splitlines()[1:] if line.strip()]
    return bool(defects) and all(
        any(defect.startswith(marker) for marker in _TOPOLOGY_FIELD_DEFECTS) for defect in defects
    )


def _repairable_artifact_names(blocks: Mapping[str, str], defect: str) -> tuple[str, ...]:
    """Return emitted Blueprint artifacts explicitly cited by a validation defect."""
    cited = set(re.findall(r"\b[A-Z][A-Za-z0-9_-]*\.md\b", defect))
    declaration = blocks.get(TOPOLOGY_BLOCK)
    if declaration:
        stories, _ = parse_topology(declaration)
        for story in stories:
            if re.search(rf"(?m)^\s*{re.escape(story.story_id)}:", defect):
                cited.add(story.implements)
    return tuple(sorted(name for name in cited if name in blocks and name not in _RESERVED_BLOCKS))


def _next_repair_chunk(
    exc: Exception, blocks: Mapping[str, str], batch_size: int
) -> tuple[str, tuple[str, ...], str] | None:
    """Return the next ``(kind, names, defect text)`` chunk to repair from a structured defect.

    Groups a :class:`CriteriaDefect`'s contributing criteria by the validator that found them
    (its ``kind``), then returns the first kind — in first-seen order — that still has files
    present in ``blocks``, capped at ``batch_size`` names. One call repairs one kind of bug across
    at most ``batch_size`` files, mirroring the cap Stage 2 authoring already applies
    (``_PLAN_BLUEPRINT_BATCH_SIZE``): a call that mixes unrelated bugs across dozens of files is
    the load that made the model silently drop content it was told to preserve.

    Called fresh each repair pass against the latest validation exception, so a kind with more
    files than ``batch_size`` is worked off a chunk at a time across successive passes: files
    fixed this pass stop appearing in the next validation's defects, so the next pass's chunk for
    the same kind is the remainder. Returns ``None`` when ``exc`` carries no structured defects
    (any exception other than :class:`CriteriaDefect`), so the caller falls back to citing every
    ``.md`` name the message mentions.
    """
    defects: tuple[tuple[str, MalformedAcceptance], ...] = getattr(exc, "defects", ())
    if not defects:
        return None
    by_kind: dict[str, list[MalformedAcceptance]] = {}
    for kind, defect in defects:
        by_kind.setdefault(kind, []).append(defect)
    for kind, items in by_kind.items():
        names = tuple(sorted({item.source for item in items if item.source in blocks}))[:batch_size]
        if not names:
            continue
        # Every defect those files carry travels, whatever kind found it. The pass rewrites the
        # whole file, so a defect of another kind left out of the prompt is a defect the model is
        # told to preserve byte-for-byte and then fails on in the next pass. Marina_Luna spent
        # three passes on one DATABASE.md that way, each fixing the defect it was shown and
        # leaving the next.
        text = "\n".join(defect.rendered for _, defect in defects if defect.source in names)
        return kind, names, text
    return None


def _repair_cited_names(exc: Exception, blocks: Mapping[str, str]) -> frozenset[str]:
    """Every emitted artifact a validation exception still holds against the plan."""
    defects: tuple[tuple[str, MalformedAcceptance], ...] = getattr(exc, "defects", ())
    if defects:
        return frozenset(defect.source for _, defect in defects if defect.source in blocks)
    return frozenset(_repairable_artifact_names(blocks, str(exc)))


def _extended_repair_budget(
    budget: int,
    spent: int,
    repaired: Sequence[str],
    next_exc: Exception,
    blocks: Mapping[str, str],
    *,
    batch_size: int,
    floor: int,
) -> int:
    """Return the pass budget after a pass whose re-validation still failed.

    Validation is staged: a defect in one artifact can mask a defect in another until the first
    is fixed. A pass that clears every file it repaired has made progress, and the defect it
    unmasked in other files gets its own budget. Marina_Luna spent all three passes on
    DATABASE.md; the third pass fixed it and exposed a SCREEN route-coverage defect no pass was
    left to repair. The ceiling bounds a loop that keeps unmasking.
    """
    cited = _repair_cited_names(next_exc, blocks)
    if not cited or cited & set(repaired):
        return budget
    ceiling = floor * _REPAIR_BUDGET_CEILING_FACTOR
    return min(ceiling, max(budget, spent + _repair_pass_budget(next_exc, batch_size, floor)))


#: Multiple of the configured repair count that no chain of progressing passes may exceed.
_REPAIR_BUDGET_CEILING_FACTOR = 3


def _repair_pass_budget(exc: Exception, batch_size: int, floor: int) -> int:
    """Return how many repair passes are needed to reach every chunk ``_next_repair_chunk`` yields.

    A structured :class:`CriteriaDefect` may cite many more files than one pass's ``batch_size``
    cap, split across several kinds — the pass budget has to cover every (kind, chunk) pair, not
    just ``floor`` (the operator-configured retry count), or later chunks are silently never
    attempted. Never returns less than ``floor``, so an unstructured exception (no ``.defects``)
    keeps today's fixed retry budget.
    """
    defects: tuple[tuple[str, MalformedAcceptance], ...] = getattr(exc, "defects", ())
    if not defects:
        return floor
    sources_by_kind: dict[str, set[str]] = {}
    for kind, defect in defects:
        sources_by_kind.setdefault(kind, set()).add(defect.source)
    total_chunks = sum(-(-len(sources) // batch_size) for sources in sources_by_kind.values())
    return max(floor, total_chunks)


def _preserves_example_checks(original: str, revised: str, name: str, root: Path) -> bool:
    before = {ac.check_id: ac for ac in _acceptance_checks(original, source=name)}
    after = {ac.check_id: ac for ac in _acceptance_checks(revised, source=name)}
    if before.keys() - after.keys():
        return False
    selected = set()
    for key, ac in before.items():
        case = numbered_case_selection(ac, root)
        if case is None:
            continue
        replacement = numbered_case_selection(after[key], root)
        if replacement is None or replacement[:2] != case[:2] or replacement in selected:
            return False
        selected.add(replacement)
    return True


def _artifact_repair_assembly(
    *,
    blocks: Mapping[str, str],
    names: tuple[str, ...],
    defect: str,
    pass_number: int,
    target_dir: Path | None = None,
) -> PromptAssembly:
    """Build a small repair prompt containing the artifacts named by the validator.

    The prompt instructs the model to add a missing assertion, so it carries the Compass
    sections that bind how an assertion may be written. Without them a repair pass authors
    against rules it was never shown — the observed failure being a criterion that invoked a
    staged harness without the environment variable the Compass requires of every invocation,
    producing an assertion false under every implementation. The Compass is quoted, not
    summarized, and only its normative sections travel: the repair prompt stays small enough
    to keep the defect and the artifact bodies in view.
    """
    lines = [
        "# Plan Artifact Repair",
        "",
        "Drydock accepted the Plan response shape but rejected the emitted Blueprint artifact(s)",
        "below. Repair only the deterministic defect. Preserve all unrelated content, contracts,",
        "headings, decisions, and acceptance assertions byte-for-byte where possible.",
        "Preserve valid assertions and the required behavior coverage. Keep a supplied-suite gate",
        "as a suite gate; never add vacuous assertions to satisfy a count. Every",
        "DECISIONS.json is the sole decision disclosure surface; do not emit Markdown question sections.",
        "Each criterion is an isolated script: import or assign every name inside that criterion,",
        "including Decimal and rounding constants. Declare every external import and transport",
        "inside its AC block. Preserve published text without converting it into an arithmetic oracle.",
        "Derive expected row order from fixture data and the declared sort keys, including ties.",
        "Server-start criteria use bounded endpoint/port readiness probes and retain diagnostics.",
        "For a selection-probe defect, preserve the product, corpus path, selected scope and",
        "assertions. Author runner arguments as string literals or literal string bindings;",
        'canonical os.path.abspath("literal-path") with import os is also supported. Avoid',
        "getcwd f-strings, dynamic imports and runtime argument construction. Use only listing",
        "flags and count formats the supplied runner implements; never remove the probe.",
        "",
        *emission_contract_lines(names),
        "",
        f"Repair pass: {pass_number}",
        "",
        "Deterministic validation defect:",
        defect.strip(),
    ]
    if DATABASE_BLOCK in names:
        # The only legal `| Owner |` values. Without them the model has no way to know which
        # Blueprints this plan contains, and a repair pass asked to split an access pattern
        # invented `FEATURE-ACTIVITY-EVENTS.md` — an owner no Blueprint answers to, which no
        # later pass could resolve. The names are free: they are the keys of the artifacts the
        # plan already holds.
        owners = sorted(
            name
            for name in blocks
            if name.startswith("FEATURE-") and name.endswith(".md") and name not in _RESERVED_BLOCKS
        )
        if owners:
            lines.extend([
                "",
                "Every `| Owner |` names one of these Features, exactly as written, or "
                f"`{SHARED_OWNER}` for a pattern no single Feature owns — a log or other surface "
                "several Features reach, which any Blueprint may then cite. There are no other "
                "legal values: a Screen, a service, a module, and a file not on this list are "
                "each a defect.",
                "",
                *(f"- {name}" for name in owners),
            ])
    compass = normative_compass_sections(target_dir) if target_dir is not None else ""
    if compass:
        lines.extend([
            "",
            "Normative Compass sections. They bind every assertion you write or retain, "
            "including one you add to satisfy the defect above.",
            "",
            compass,
        ])
    for name in names:
        lines.extend([
            "",
            f"Original {name}, in the same form your reply must use:",
            wrap_artifact(name, blocks[name]),
        ])
    if target_dir is not None:
        blueprint_dir = target_dir / "blueprint"
        runners = {
            recognized[0]
            for name in names
            for check in _acceptance_checks(blocks[name], source=name)
            if (recognized := selector_recognition(check.code, blueprint_dir)) is not None
        }
        for relative in sorted(runners):
            path = blueprint_dir / relative
            lines.extend([
                "",
                f"Read-only runner contract: {relative}",
                fenced_body(path.read_text(encoding="utf-8"), language="python"),
            ])
    return PromptAssembly(parts=(lines_part("Plan artifact repair", lines, kind="repair"),))


_REPAIR_ARTIFACT_RE = re.compile(
    r'<artifact name="(?P<name>[^"\n]+)">\s*\n(?P<body>.*?)\n?</artifact>', re.DOTALL
)
#: The other envelope observed: the model names the artifact in the tag itself, mirroring the
#: ``<original-topology>`` wrapper the repair prompt used to supply. The prompt no longer
#: demonstrates any XML form, so this is recovery for a response already in flight, not a
#: second supported grammar. The name must look like a filename, which keeps prose in angle
#: brackets from being read as an artifact.
_REPAIR_NAMED_TAG_RE = re.compile(
    r"<(?P<name>[A-Za-z0-9_.-]+\.[A-Za-z0-9]+)>\s*\n(?P<body>.*?)\n?</(?P=name)>", re.DOTALL
)


def _parse_repair_artifact_envelopes(text: str) -> dict[str, str]:
    """Parse the XML envelopes models sometimes emit in place of the artifact grammar.

    Two spellings are recognised, and a response mixing them is refused: an envelope is a
    recovery for a known model behaviour, not an invitation to invent a third form.
    """
    for pattern in (_REPAIR_ARTIFACT_RE, _REPAIR_NAMED_TAG_RE):
        blocks: dict[str, str] = {}
        cursor = 0
        matched = False
        for match in pattern.finditer(text):
            matched = True
            if text[cursor : match.start()].strip():
                blocks = {}
                break
            name = match.group("name").strip()
            if not name or name in blocks:
                blocks = {}
                break
            blocks[name] = match.group("body").strip()
            cursor = match.end()
        if not matched or not blocks:
            continue
        if text[cursor:].strip():
            continue
        return blocks
    return {}


def _read_repair_blocks(result: object) -> tuple[dict[str, str], str]:
    """Read a repair response, returning its artifacts and why they were unusable.

    One reader for both repair loops. Each previously parsed the response itself and
    discarded an unreadable one by falling out of the loop with no signal, so a repair the
    model had performed correctly cost the run without ever being reported. The reason is
    returned rather than raised: an unusable repair is not fatal here — the uncorrected
    declaration still faces final validation, which owns the refusal.
    """
    text = str(getattr(result, "text", "") or "")
    try:
        blocks = _parse_strict_blocks(text, result)
    except OutsideArtifactTextError as exc:
        # A repair that emitted intact, correctly named artifact blocks is still usable when
        # model narration surrounds them.  The caller verifies the exact artifact set and then
        # revalidates the repaired content, so retaining those blocks cannot bypass either
        # contract.  XML remains a fallback only when no ordinary artifact survived.
        blocks = exc.blocks or _parse_repair_artifact_envelopes(text)
        if not blocks:
            return {}, "the reply used no recognised artifact delimiters"
    except Exception as exc:
        return {}, f"the reply could not be parsed ({type(exc).__name__})"
    if not blocks:
        return {}, "the reply carried no artifact"
    return blocks, ""


def _unpaired_artifact_names(text: str, blocks: Mapping[str, str]) -> frozenset[str]:
    """Artifacts whose delimiters prove the response was cut, by name.

    Three structural signatures, all of which survive parsing. A block with no matching
    ``=== END ===`` is the tail the budget cut off — :func:`_parse_strict_blocks_by_line` records
    it anyway, so it is *present but incomplete*. A block whose body holds another artifact header
    is a cut that the model then restarted, absorbing the truncated attempt. A block followed by
    content and a second close with nothing open was closed early, and its body lost that tail.

    Named rather than described, because the continuation loop has to drop exactly these and ask
    for them again. :func:`_artifact_delimiter_defects` renders the same two facts as prose for a
    refusal; this returns them as identifiers.

    Pairing is positional and shared, so both boundary grammars are read alike. Counting named
    ``=== END <name> ===`` lines cannot see the invariant ``=== END ARTIFACT ===`` close, which
    named every artifact of an undamaged response damaged and emptied the accumulator the
    continuation loop indexes.

    A block the text never opened is not judged: the text cannot have cut it. Drydock seeds
    ``DATABASE.md`` into the Stage 1 blocks without the model emitting it, and judging that seed
    against the Stage 1 response discarded it before the first Blueprint batch.
    """
    pairing = pair_artifact_delimiters(text)
    closed = Counter(pairing.closed)
    opened = frozenset(pairing.opened)
    unpaired = {
        name for name in blocks if name in opened and (not closed[name] or name in pairing.unclosed)
    }
    unpaired |= {name for name in pairing.premature_closes if name in blocks}
    unpaired |= {name for name, body in blocks.items() if _embedded_artifact_headers(body)}
    return frozenset(unpaired)


def _blueprint_tranche(score: PlanScore, size: int = _PLAN_BLUEPRINT_BATCH_SIZE) -> tuple[str, ...]:
    """The exact Stage 2 filenames the next model call is authorized to emit.

    Freeze the database before authoring any Feature, regardless of topology text order.
    """
    if any(item.filename == DATABASE_BLOCK for item in score.missing):
        return (DATABASE_BLOCK,)
    return tuple(item.filename for item in score.missing[:size])


def _render_ledger(
    score: PlanScore,
    *,
    rejected: Sequence[ArtifactDefect] = (),
    previous: str = "",
    prior_type: str = "",
    prior_details: Sequence[str] = (),
    size: int = _PLAN_BLUEPRINT_BATCH_SIZE,
    stories: Sequence[PlannedStory] = (),
) -> str:
    """Render one bounded Stage 2 work queue, never the complete remaining topology.

    ``rejected`` names artifacts a batch emitted and Drydock refused before they reached the
    accumulator, so the score never saw them; they are listed as defective with their reason.
    ``previous`` is why the last batch was refused whole. Without it a retry is byte-identical to
    the call that failed and draws the same answer (LayersTesting ``20261021.173113``).
    ``prior_type`` and ``prior_details`` carry the last batch's error in a fixed shape: its
    reported blocks with Drydock's check on each, or the prose it sent instead of artifacts.
    ``size`` bounds the Current batch independently of model refusals.
    """
    tranche = frozenset(_blueprint_tranche(score, size))
    frozen = sorted(score.accepted)
    lines = [f"Accepted ({len(frozen)}) — already held, do not re-emit:"]
    lines.extend(f"  {name}" for name in frozen)
    if not frozen:
        lines.append("  (none)")
    lines.append("")
    lines.append(f"Current batch ({len(tranche)}) — emit exactly these, in this order:")
    lines.extend(f"  {item.rendered()}" for item in score.missing if item.filename in tranche)
    if not tranche:
        lines.append("  (none)")
    # Repeat only this batch's frozen obligations at the recency anchor. A broad corpus
    # selector must not silently override the earlier topology's deferred coverage rules.
    current_ids = {item.story_id for item in score.missing if item.filename in tranche}
    current_stories = [story for story in stories if story.story_id in current_ids]
    if current_stories:
        lines.extend(["", "Current batch obligations — preserve in behavior and acceptance:"])
        for story in current_stories:
            lines.append(f"  {story.story_id} -> {story.implements}")
            for key, values in (
                ("depends", story.depends),
                ("provides", story.provides),
                ("consumes", story.consumes),
            ):
                if values:
                    lines.append(f"    {key}: {', '.join(values)}")
            if instructions := story.fields.get("instructions", "").strip():
                lines.append("    instructions:")
                lines.extend(f"      {line}" for line in instructions.splitlines())
    if DATABASE_BLOCK in tranche:
        # Built in one step and then frozen. A cumulative declaration left outside the Current
        # batch read as forbidden under "nothing else", so no batch added the update and delete
        # operations its Features needed (LayersTesting ``20261021.231950``).
        lines.append(
            f"  {DATABASE_BLOCK} is authored once, complete, and then frozen. Declare every table "
            "and one access pattern for each repository operation any story in the frozen "
            "topology needs — every get, list, create, update, and delete. Later batches cite "
            "it and cannot add to it."
        )
    deferred = len(score.missing) - len(tranche)
    lines.append("")
    lines.append(
        f"Deferred ({deferred}) — Drydock will provide later batches; do not emit them now."
    )
    invalid = tuple(item for item in (*score.invalid, *rejected) if item.filename in tranche)
    if invalid:
        lines.append("")
        lines.append(f"Defective ({len(invalid)}) — emit these again, in full, corrected:")
        lines.extend(f"  {item.rendered()}" for item in invalid)
        if any(item.filename == DATABASE_BLOCK for item in rejected):
            lines.append(
                f"  Your rejected {DATABASE_BLOCK} is attached. Correct each defect above in that "
                "draft and emit it in full; change nothing the defects do not name."
            )
    if previous or prior_type:
        lines.append("")
        if previous:
            lines.append(f"Previous attempt rejected — {previous}")
        if prior_type:
            lines.append(f"Prior run error type: {prior_type}")
            lines.append("Prior run error details:")
            lines.extend(f"  {line}" for line in prior_details)
        lines.append(
            "  Nobody answers questions during planning and you have no tools. Do not ask or "
            "offer options. Resolve each refuted point as Drydock states it, record each open "
            "point under the affected Blueprint's `## Questions`, report a Blueprint you "
            f"genuinely cannot author in `{BLOCKED_BLOCK}`, and emit the rest of the Current batch."
        )
    if prior_type == "unstructured-refusal":
        lines.extend([
            "",
            "## Instruction-failure correction",
            "The preceding response did not perform the assigned authoring task. "
            "Author the Current batch using the supplied source and language contracts.",
            "Prior execution or inspection of the future application is not a planning "
            "prerequisite. Supplied helper contracts establish their staging and invocation; "
            "do not request confirmation of facts already supplied.",
            "Emit the complete artifacts now. Report only an actual source conflict or "
            f"missing product requirement through `{BLOCKED_BLOCK}`, citing its source. "
            "Do not substitute a promise, explanation, or request for permission.",
        ])
    return "\n".join(lines)


def _rejection_lines(rejection: str) -> tuple[str, ...]:
    """Split a joined rejection into one line per defect, each starting at its file name.

    A detail is capped on line boundaries, so one joined line longer than the cap is dropped whole.
    """
    return tuple(
        part for part in re.split(r"; (?=[\w.-]+\.(?:md|json|txt): )", rejection.strip()) if part
    )


def _refused_batch(reason: str, stalled: int, attempts: int) -> str:
    """Batch Result for a refused batch: a retry follows unless this refusal ends the allowance.

    ``stalled`` counts the consecutive refusals before this one. An operator reads a bare
    "Rejected" as fatal, so the line names what happens next (FxRates ``20261024.145257``).
    """
    remaining = attempts - stalled - 1
    if remaining > 0:
        return f"Retrying ({remaining} left): {reason}"
    return f"Retries exhausted: {reason}"


def _response_excerpt(text: str, limit: int = 240) -> str:
    """One line from the start of a response, for a refusal the console would otherwise hide."""
    flat = " ".join(text.split())
    return flat if len(flat) <= limit else flat[: limit - 1].rstrip() + "…"


def _continuation_assembly(
    prompt_assembly: PromptAssembly,
    *,
    stories: tuple[PlannedStory, ...] = (),
    batch: frozenset[str] = frozenset(),
    topology: str,
    decisions: str,
    ledger: str,
    database: str | None = None,
    database_seed: str | None = None,
    database_draft: str | None = None,
) -> PromptAssembly:
    """Give one Stage 2 batch the frozen plan and its current bounded work queue.

    Shared Blueprint instructions and frozen inputs lead every batch for provider caching. Previous batch responses are
    excluded, except a rejected ``DATABASE.md``. Once ``DATABASE.md`` is accepted, later batches
    cite it from its compact form; the batch that authors it gets the seed, and a retry gets its
    rejected draft, which already holds the seed, so it corrects the named defects instead of
    re-authoring and trading one contract fault for another (FxRates ``20261024.140521``).
    """
    body = load_prompt("plan_continue").body.strip()
    if stories and batch and DATABASE_BLOCK not in batch:
        # The current stories' exact instructions are already in the ledger.
        topology = re.sub(r"(?m)^instructions:[^\n]*(?:\n(?:[ \t]+[^\n]*|(?=\n)))*", "", topology)
    frozen = lines_part(
        "Frozen Stage 1 output",
        [
            "# Frozen Stage 1 Output",
            "",
            "The following graph and decisions come from accepted Stage 1 output.",
            "Author the current Blueprint batch from them; do not reconstruct or amend them.",
            "",
            "## TOPOLOGY.md",
            "",
            topology.strip(),
            "",
            "## DECISIONS.json",
            "",
            decisions.strip() or "[]",
        ],
        kind="frozen-stage",
    )
    instruction = lines_part(
        "Plan continuation",
        ["## Ledger", "", ledger],
        kind="continuation",
    )
    if database and database.strip():
        database_parts = contextual_markdown_parts(
            DATABASE_COMPACT_BLOCK,
            compact_declaration(database),
            filename=DATABASE_COMPACT_BLOCK,
            role="frozen persistence declaration; cite its access patterns",
        )
    elif database_draft and database_draft.strip():
        database_parts = contextual_markdown_parts(
            DATABASE_BLOCK,
            database_draft,
            filename=DATABASE_BLOCK,
            role="your rejected draft; correct each Defective entry and keep the rest",
        )
    elif database_seed and database_seed.strip():
        database_parts = contextual_markdown_parts(
            DATABASE_BLOCK,
            database_seed,
            filename=DATABASE_BLOCK,
            role="Drydock seed; keep every table it declares",
        )
    else:
        database_parts = ()
    stable, evidence = batch_parts(prompt_assembly, stories, batch)
    task = lines_part("Blueprint authoring", [body], kind="instructions")
    return PromptAssembly(
        parts=(
            *stable,
            section_heading_part("# Agent Task"),
            task,
            frozen,
            *evidence,
            *database_parts,
            instruction,
        )
    )


@dataclass(frozen=True)
class _Continuation:
    """What the continuation loop accumulated, and how it ended."""

    blocks: dict[str, str]
    score: PlanScore
    execution_ids: tuple[str, ...]
    passes: int
    blocked: tuple[BlockedBlueprint, ...] = ()
    last_rejection: str = ""


def _blocked_reporter(
    on_text: Callable[[str], None] | None, entries: Sequence[BlockedBlueprint]
) -> None:
    """Print each reported block and Drydock's finding through the always-shown score channel."""
    if on_text is None:
        return
    for entry in entries:
        verdict = "stands" if entry.stands else f"refuted — {entry.refutation}"
        on_text(
            f"[plan-score][plan] blocked: {entry.blueprint or '(none)'} · "
            f"{entry.error_type or '(no type)'} · cited {entry.cited or '(nothing)'} · {verdict}\n"
        )


def _blocked_rejection(entries: Sequence[BlockedBlueprint]) -> tuple[str, tuple[str, ...]]:
    """The ``Prior run error type`` and ``details`` lines a batch's blocks give the next batch."""
    types = list(dict.fromkeys(entry.error_type or "blocked" for entry in entries))
    details = tuple(line for entry in entries for line in entry.rendered())
    return ", ".join(types), details


def _seed_database_blueprint(
    blocks: dict[str, str], *, declared: Sequence[PlannedStory], blueprint_dir: Path
) -> None:
    """Seed the persistence declaration that its own Stage 2 batch authors.

    The seed is the Rigging template plus whatever the imported source specification already
    declared. Carrying those tables across deterministically is the point: a model asked to render
    an input specification as a Blueprint paraphrases it, and a declaration that loses its tables
    leaves Build implementing a schema no Blueprint describes.
    """
    if not any(DATABASE_BLOCK in specification_names(story.implements) for story in declared):
        return
    template_path = get_spec_template_dir() / DATABASE_BLOCK
    if not template_path.is_file():
        return
    source = ""
    sources_dir = blueprint_dir / "sources"
    if sources_dir.is_dir():
        for path in sorted(sources_dir.iterdir()):
            if path.is_file() and path.name.casefold() == DATABASE_BLOCK.casefold():
                source = path.read_text(encoding="utf-8")
                break
    seed = seed_blueprint(template_path.read_text(encoding="utf-8"), source)
    emitted = blocks.get(DATABASE_BLOCK, "")
    blocks[DATABASE_BLOCK] = merge_schema(seed, emitted) if emitted.strip() else seed


def _continue_short_plan(
    blocks: dict[str, str],
    *,
    blocks_text: str,
    prompt_assembly: PromptAssembly,
    declared: Sequence[PlannedStory],
    target: str,
    target_dir: Path,
    llm_provider: str | None,
    model: str | None,
    log_dir: Path | None,
    runner: Callable[..., object],
    on_text: Callable[[str], None] | None,
    attempts: int,
    initial_execution_id: str | None,
    claude_session: ClaudePromptSession | None = None,
    unattended: bool = False,
) -> _Continuation:
    """Resume a response that stopped short of its own declaration.

    Stage 1 has frozen the complete topology before this loop starts. Stage 2 exposes at most five
    declared artifacts per call and accepts only that tranche. ``attempts`` is the consecutive
    no-progress retry allowance; successful tranches continue until the declaration is complete.

    Nothing accepted is ever discarded. A junk pass, a rejected amendment, or a conflicting
    re-emission ends the loop with the accumulator intact rather than corrupting it.
    """
    damaged = _unpaired_artifact_names(blocks_text, blocks)
    accumulated = {name: body for name, body in blocks.items() if name not in damaged}
    current = tuple(declared)
    # The seed is the starting point of the batch that authors DATABASE.md, not an accepted
    # declaration: held as accepted, it was never named in a Current batch.
    database_seed = (
        accumulated.pop(DATABASE_BLOCK, "")
        if any(story.implements.strip() == DATABASE_BLOCK for story in current)
        else ""
    )
    score = score_plan(current, accumulated)
    if on_text is not None:
        on_text(
            "[plan-score]"
            + score.progress_block(stage="STAGE 1 · TOPOLOGY", result="Topology accepted")
        )
    execution_ids = [initial_execution_id or ""]
    passes = 0
    stalled_passes = 0
    previous_rejection = ""
    prior_type = ""
    prior_details: tuple[str, ...] = ()
    last_blocked: tuple[BlockedBlueprint, ...] = ()
    database_rejected: tuple[ArtifactDefect, ...] = ()
    database_draft = ""

    # One successful artifact per call is the slowest legitimate forward motion.  The additional
    # retry allowance bounds malformed/no-progress calls without capping a large valid topology at
    # three batches.
    max_passes = len(current) + attempts
    while attempts > 0 and passes < max_passes and not score.is_complete:
        passes += 1
        if on_text is not None:
            on_text(f"[plan] continuation pass {passes}/{attempts} · {score.progress_line()}\n")
        tranche = frozenset(_blueprint_tranche(score))
        ledger = _render_ledger(
            score,
            rejected=database_rejected,
            previous=previous_rejection,
            prior_type=prior_type,
            prior_details=prior_details,
            stories=current,
        )
        assembly = _continuation_assembly(
            prompt_assembly,
            stories=current,
            batch=tranche,
            topology=accumulated[TOPOLOGY_BLOCK],
            decisions=accumulated.get(DECISIONS_BLOCK, "[]"),
            ledger=ledger,
            database=accumulated.get(DATABASE_BLOCK),
            database_seed=database_seed if DATABASE_BLOCK in tranche else None,
            database_draft=database_draft if DATABASE_BLOCK in tranche else None,
        )
        # Report the complete first-request estimate before dispatch, including CLI overhead.
        if on_text is not None:
            from drydock.model_config import profile_for

            profile = profile_for(model)
            estimated = profile.request_tokens(assembly.total_bytes, False)
            on_text(f"[plan] blueprint prompt: {estimated:,} estimated tokens (target 50,000)\n")
            if estimated > 80_000:
                largest = sorted(assembly.parts, key=lambda item: item.byte_count, reverse=True)[:5]
                breakdown = ", ".join(
                    f"{item.label} {profile.estimate(item.byte_count):,}"
                    for item in largest
                    if item.included
                )
                on_text(
                    f"[plan] WARNING: blueprint prompt exceeds 80,000 tokens; largest: {breakdown}\n"
                )
        runner_kwargs: dict[str, object] = {
            "llm": llm_provider,
            "model": model,
            "command_name": "plan",
            "output_format": "artifacts",
            "sub_command": f"blueprint batch {passes}",
            "parameters": {
                "target": target,
                "continuation_pass": passes,
                "initial_execution_id": initial_execution_id or "",
            },
            "log_dir": log_dir,
            "target": target,
            "on_text": on_text,
            "prompt_assembly": assembly,
        }
        if claude_session is not None:
            # Stage 2 batches are independent. Keep Stage 1's session available for its own
            # corrective turns, but never carry earlier Blueprint responses into a new batch.
            runner_kwargs.update(ClaudePromptSession().invocation(assembly.rendered_text, model))
        try:
            result = cast(
                CompletedRun,
                runner(assembly.rendered_text, target_dir, **runner_kwargs),
            )
        except Exception:
            if (stop := fatal_stop()) is not None:
                _raise_llm_failure("plan", stop.message, stop.execution_id)
            break
        execution_ids.append(getattr(result, "execution_id", "") or "")
        if (stop := fatal_stop()) is not None:
            _raise_llm_failure("plan", stop.message, stop.execution_id)
        if not result.ok or not result.text.strip():
            if on_text is not None:
                on_text(
                    "[plan-score]"
                    + score.progress_block(
                        stage=f"STAGE 2 · BLUEPRINT BATCH {passes}",
                        result="Failed: empty or failed model response",
                    )
                )
            break

        try:
            pass_blocks = _parse_strict_blocks(
                result.text,
                result,
                on_defect=_defect_reporter(on_text),
                on_stray=stray_reporter(on_text, "plan"),
            )
        except OutsideArtifactTextError as exc:
            pass_blocks = exc.blocks
        except SpecificationError as exc:
            if on_text is not None:
                on_text(
                    "[plan-score]"
                    + score.progress_block(
                        stage=f"STAGE 2 · BLUEPRINT BATCH {passes}",
                        result=_refused_batch(
                            "malformed artifact response", stalled_passes, attempts
                        ),
                    )
                )
            previous_rejection = str(exc)
            prior_type, prior_details = "", ()
            last_blocked = ()
            stalled_passes += 1
            if stalled_passes >= attempts:
                break
            continue

        # A Blueprint the batch could not author is reported, checked against this batch's own
        # context, and fed to the retry with Drydock's finding. A refuted claim is answered, so
        # the retry differs from the call that failed (LayersTesting ``20261022.121722``).
        blocked_body = pass_blocks.pop(BLOCKED_BLOCK, None)
        blocked: tuple[BlockedBlueprint, ...] = ()
        if blocked_body is not None:
            blocked = check_blocked(
                parse_blocked(blocked_body),
                present=context_inputs(assembly),
                accepted=score.accepted,
                tranche=tranche,
                unattended=unattended,
            ) or (
                BlockedBlueprint(
                    "", "", "", refutation=f"`{BLOCKED_BLOCK}` held no `Blueprint:` entry."
                ),
            )
            _blocked_reporter(on_text, blocked)
        last_blocked = tuple(entry for entry in blocked if entry.stands)
        prior_type, prior_details = _blocked_rejection(blocked) if blocked else ("", ())
        if blocked and not pass_blocks:
            previous_rejection = (
                f"the response blocked {len(blocked)} Current batch Blueprint(s) and authored none"
            )
            if on_text is not None:
                on_text(
                    "[plan-score]"
                    + score.progress_block(
                        stage=f"STAGE 2 · BLUEPRINT BATCH {passes}",
                        result=_refused_batch(
                            f"{len(blocked)} Blueprint(s) blocked", stalled_passes, attempts
                        ),
                    )
                )
            stalled_passes += 1
            if stalled_passes >= attempts:
                break
            continue
        if not pass_blocks:
            excerpt = _response_excerpt(result.text)
            previous_rejection = (
                "the response held no artifact blocks; the Current batch is unchanged. "
                f"Instruction failure {stalled_passes + 1} of {attempts}: "
                f"{_response_excerpt(result.text, 600)}"
            )
            prior_type = "unstructured-refusal"
            prior_details = (
                f"Instruction failure {stalled_passes + 1} of {attempts}; "
                f"execution {getattr(result, 'execution_id', '') or '(not recorded)'}.",
                f'Your prose reply: "{_response_excerpt(result.text, 600)}"',
                "Drydock reads only artifact blocks; prose reaches no one. Report a Blueprint "
                f"you cannot author in `{BLOCKED_BLOCK}` with its error type, cited input, and "
                "details.",
            )
            if on_text is not None:
                # Routed through the always-printed score channel: the console hides other
                # ``[plan]`` notices without --debug, and this one is why the plan stalls.
                remaining = min(attempts - stalled_passes - 1, max_passes - passes)
                action = (
                    f"Retrying the same Blueprint batch ({remaining} left)"
                    if remaining
                    else "Retries exhausted"
                )
                on_text(f'[plan-score][plan] {action}: response without artifacts: "{excerpt}"\n')
                if artifact := getattr(getattr(result, "artifacts", None), "output_file", None):
                    on_text(f"[plan-score][plan] rejected response: {artifact}\n")
                on_text(
                    "[plan-score]"
                    + score.progress_block(
                        stage=f"STAGE 2 · BLUEPRINT BATCH {passes}",
                        result=(
                            f"{action}: instruction failure {stalled_passes + 1}/{attempts}: "
                            "no Blueprint artifacts"
                        ),
                    )
                )
            stalled_passes += 1
            if stalled_passes >= attempts:
                break
            continue

        # Each pass is pairing-checked against its own response, before anything it produced is
        # allowed near the accumulator. The merged set spans several responses and can no longer
        # be checked as one text, so this is the only point at which that check is possible.
        pass_damaged = _unpaired_artifact_names(result.text, pass_blocks)
        damage_details = tuple(
            f"{name}: incomplete or nested artifact envelope; emit one complete body ending "
            f"with `{ARTIFACT_CLOSE_TOKEN}` on its own line"
            for name in sorted(pass_damaged)
        )
        if damage_details and on_text is not None:
            for detail in damage_details:
                on_text(f"[plan-score][plan] artifact rejected — {detail}\n")

        accepted_now = frozenset(score.accepted)
        declared_names = frozenset(item.filename for item in score.declared)
        # The pass is merged into a copy and adopted only whole, so a rejected pass leaves
        # nothing behind — including artifacts it emitted before the one that rejected it.
        candidate = dict(accumulated)
        rejection = ""
        database_defects: tuple[str, ...] = ()
        for name, body in pass_blocks.items():
            if name in {TOPOLOGY_BLOCK, DECISIONS_BLOCK}:
                # Stage 1 artifacts are frozen. A byte-identical repeat is tolerated for provider
                # compatibility but ignored; a revision invalidates the whole Stage 2 pass.
                if accumulated.get(name) != body:
                    rejection = f"{name} is frozen and this pass revised it"
                    break
                continue
            if name in accepted_now:
                # An accepted artifact is frozen. A byte-identical repeat costs nothing; a
                # differing one means this pass disagrees with work already paid for, and the
                # pass is dropped whole rather than resolved by guesswork.
                if accumulated.get(name) != body:
                    rejection = f"{name} is already accepted and this pass changed it"
                    break
                continue
            if name not in declared_names:
                rejection = f"{name} is not declared by the frozen topology"
                break
            if name not in tranche:
                rejection = f"{name} is deferred to a later batch"
                break
            if name in pass_damaged:
                continue
            if name == DATABASE_BLOCK:
                # Preserve source schema contracts before freezing the database.
                draft = body
                try:
                    merged = merge_seeded_schema(body, database_seed)
                    draft = merged
                    database_defects = database_contract_defects(merged)
                except SpecificationError as exc:
                    # The merge stops at its first schema fault; the draft's other faults are
                    # reported with it, or each retry learns one (FxRates ``20261024.143213``).
                    database_defects = (
                        str(exc),
                        *(item for item in database_contract_defects(body) if item != str(exc)),
                    )
                if database_defects:
                    rejection = f"{name} does not parse: " + "; ".join(database_defects)
                    database_draft = draft
                    break
                candidate[name] = merged
                continue
            candidate[name] = body
        if rejection:
            if database_defects:
                database_story = next(
                    (item.story_id for item in score.declared if item.filename == DATABASE_BLOCK),
                    "",
                )
                database_rejected = tuple(
                    ArtifactDefect(database_story, DATABASE_BLOCK, defect)
                    for defect in database_defects
                )
            if on_text is not None:
                on_text(
                    "[plan-score]"
                    + score.progress_block(
                        stage=f"STAGE 2 · BLUEPRINT BATCH {passes}",
                        result=_refused_batch(rejection, stalled_passes, attempts),
                    )
                )
            previous_rejection = rejection
            stalled_passes += 1
            if stalled_passes >= attempts:
                break
            continue
        accumulated = candidate
        if DATABASE_BLOCK in pass_blocks and DATABASE_BLOCK not in pass_damaged:
            database_rejected = ()
            database_draft = ""

        advanced = score_plan(current, accumulated)
        if not advanced.improved_on(score):
            score = advanced
            if on_text is not None:
                on_text(
                    "[plan-score]"
                    + score.progress_block(
                        stage=f"STAGE 2 · BLUEPRINT BATCH {passes}",
                        result=_refused_batch(
                            "no complete Blueprint accepted", stalled_passes, attempts
                        ),
                    )
                )
            previous_rejection = "; ".join(damage_details) or (
                "the response completed no Current batch Blueprint"
            )
            stalled_passes += 1
            if stalled_passes >= attempts:
                break
            continue
        accepted_count = len(advanced.accepted) - len(score.accepted)
        score = advanced
        if on_text is not None:
            on_text(
                "[plan-score]"
                + score.progress_block(
                    stage=f"STAGE 2 · BLUEPRINT BATCH {passes}",
                    result=f"Accepted {accepted_count} Blueprint(s)",
                )
            )
        stalled_passes = 0
        previous_rejection = "; ".join(damage_details)

    return _Continuation(
        blocks=accumulated,
        score=score,
        execution_ids=tuple(item for item in execution_ids if item),
        passes=passes,
        blocked=() if score.is_complete else last_blocked,
        last_rejection=previous_rejection,
    )


def _required_action_from_declaration(declaration: str) -> str:
    """Return the model's complete Required action body, without inventing a decision."""
    marker = re.search(r"(?im)^Required action:\s*$", declaration)
    if marker is None:
        return declaration.strip()
    action = declaration[marker.end() :].strip()
    return action or declaration.strip()


def _confirmed_conflict_is_source_cited(declaration: str) -> bool:
    """Require the challenge to identify sources and both decision-bearing sections."""
    has_source = bool(
        re.search(
            r"(?im)(?:sources/[A-Za-z0-9_./?*\-]+|[A-Za-z0-9_.\-]+\.md\b)",
            declaration,
        )
    )
    return (
        has_source
        and bool(re.search(r"(?im)^Reason:\s*$", declaration))
        and bool(re.search(r"(?im)^Required action:\s*$", declaration))
    )


def _record_confirmed_plan_conflict(
    target_dir: Path,
    *,
    target: str,
    declaration: str,
    initial_declaration: str,
    initial_execution_id: str | None,
    challenge_execution_id: str | None,
    log_dir: Path | None,
) -> ErrorRecord:
    """Persist a source-cited product conflict as the Target's current deferred error."""
    detail_parts = []
    if challenge_execution_id:
        detail_parts.extend([
            "Confirmed conflict:",
            declaration.strip(),
            "",
            "Initial declaration:",
            initial_declaration.strip(),
        ])
    else:
        detail_parts.extend(["Model-declared conflict:", declaration.strip()])
    action = _required_action_from_declaration(declaration)
    record = write_error_record(
        target_dir,
        command="plan",
        phase="product decision",
        classification="plan requires a product decision",
        detail="\n".join(detail_parts),
        recovery=(
            f"{action}\n\n"
            f"Review the active record: drydock run quarterdeck {target}\n"
            f"After correcting the decision or source: drydock plan {target}"
        ),
        execution_id=initial_execution_id,
        challenge_execution_id=challenge_execution_id,
        evidence=log_dir,
        state="Deferred",
        detail_limit=None,
    )
    from drydock.quarterdeck_state import refresh_commanders_chair

    refresh_commanders_chair(target_dir)
    return record


def _record_conflict_challenge_failure(
    target_dir: Path,
    *,
    target: str,
    initial_declaration: str,
    initial_execution_id: str | None,
    challenge_execution_id: str | None,
    failure: str,
    log_dir: Path | None,
) -> RecordedError:
    """Record a failed challenge without confirming the model's product declaration."""
    record = write_error_record(
        target_dir,
        command="plan",
        phase="post-output validation",
        classification="plan conflict challenge failed",
        detail=(
            "The initial product-conflict declaration was not confirmed because the required "
            "challenge pass failed.\n\n"
            f"Initial declaration:\n{initial_declaration.strip()}\n\n"
            f"Challenge failure:\n{failure.strip() or 'No diagnostic output was returned.'}"
        ),
        recovery=(
            "Inspect the initial and challenge execution evidence, correct the provider or "
            f"artifact failure, then run: drydock plan {target}\n"
            f"Review the active record: drydock run quarterdeck {target}"
        ),
        execution_id=initial_execution_id,
        challenge_execution_id=challenge_execution_id,
        evidence=log_dir,
        detail_limit=None,
    )
    from drydock.quarterdeck_state import refresh_commanders_chair

    refresh_commanders_chair(target_dir)
    return RecordedError(record)


def _approve_outside_text_candidate(
    exc: OutsideArtifactTextError,
    *,
    blueprint_dir: Path,
    target_dir: Path,
    target: str,
    result: CompletedRun,
    execution_id: str | None,
    allow_diagnostic_recovery: bool,
    llm_provider: str | None,
    model: str | None,
    log_dir: Path | None,
    runner: RunnerFn,
    on_text: TextCallback | None,
) -> tuple[BuildPlan, tuple[str, ...], str, str]:
    """Validate an outside-text candidate, then spend the shared diagnostic call on semantics."""
    if not _outside_text_is_waiver_eligible(
        exc.spans,
        text=result.text,
        blocks=exc.blocks,
    ):
        recovery = (
            "Read the reply in the execution output, resolve what it raised in the Target "
            f"inputs, then run: drydock plan {target}"
            if not exc.blocks
            else "Remove the reported outside text or correct the model artifact, then run: "
            f"drydock plan {target}"
        )
        raise _record_plan_error(
            target_dir,
            classification="model artifact contract failed",
            detail=str(exc),
            execution_id=execution_id,
            log_dir=log_dir,
            recovery=recovery,
        ) from exc

    try:
        validated_plan, validated_warnings = _validate_plan_output(
            exc.blocks, blueprint_dir, result, source_text=result.text, project=target
        )
    except ImportError as validation_exc:
        raise _record_plan_import_error(
            target_dir,
            target=target,
            exc=validation_exc,
            log_dir=log_dir,
            execution_id=execution_id,
        ) from validation_exc
    except Exception as validation_exc:
        raise _record_plan_error(
            target_dir,
            classification="plan output validation failed",
            detail=str(validation_exc),
            execution_id=execution_id,
            log_dir=log_dir,
            recovery=f"Correct the plan input or model artifact, then run: drydock plan {target}",
        ) from validation_exc

    decision = None
    if allow_diagnostic_recovery:
        if on_text is not None:
            on_text(
                "[plan] complete plan contains bounded text outside artifact blocks; "
                "requesting diagnostic approval\n"
            )
        from drydock.diagnose import request_artifact_waiver

        decision = request_artifact_waiver(
            target_dir,
            command=f"drydock plan {target}",
            target=target,
            evidence=_outside_text_waiver_evidence(
                exc.spans,
                artifact_count=len(exc.blocks),
            ),
            llm=llm_provider,
            model=model,
            log_dir=log_dir,
            runner=runner,
        )
    if decision is None or not decision.approved:
        decision_detail = (
            f"\n  Waiver rejected: {decision.reason}"
            if decision is not None
            else "\n  No diagnostic waiver approval was available."
        )
        raise _record_plan_error(
            target_dir,
            classification="model artifact contract failed",
            detail=str(exc) + decision_detail,
            execution_id=execution_id,
            log_dir=log_dir,
            recovery=(
                "Remove the reported outside text or correct the model artifact, then run: "
                f"drydock plan {target}"
            ),
        ) from exc

    removed_count = sum(len(span.normalized) for span in exc.spans)
    removed_preview = "; ".join(
        f"{span.location}: {json.dumps(span.normalized, ensure_ascii=False)}" for span in exc.spans
    )
    warning = (
        "recovered complete artifact batch after diagnostic approval removed "
        f"{removed_count} outside character(s) ({removed_preview}); decision execution "
        f"{decision.execution_id}: {decision.reason}"
    )
    if on_text is not None:
        on_text(f"[plan] {warning}\n")
    return validated_plan, validated_warnings, decision.execution_id, warning


# ── Entry point ─────────────────────────────────────────────────────────────────────


def _record_plan_lineage(
    target_dir: Path,
    blueprint_dir: Path,
    plan: object,
    *,
    runner: RunnerFn | None,
    model: str | None,
    lineage_model: str | None,
    llm_provider: str | None,
    log_dir: Path | None,
    target: str,
) -> None:
    """Record that this plan consumed the pending source versions, and which stories they became.

    Planning is the only actor that reads the whole source and decides what it decomposes into, so
    the provenance link is captured here rather than reconstructed later. Failure is never fatal:
    a plan lost to a bookkeeping error is not a reason to reconstruct lineage during Refit.
    """
    from datetime import date as _date

    from drydock.lineage import consume_after_plan
    from drydock.lineage_attribution import attribute_source
    from drydock.target_git import head_commit

    def attributor(rel_path: str, source_text: str):
        return attribute_source(
            rel_path,
            source_text,
            plan,
            working_directory=blueprint_dir,
            runner=runner,
            log_dir=log_dir,
            model=lineage_model or model,
            llm_provider=llm_provider,
            target=target,
        )

    try:
        _, warnings = consume_after_plan(
            target_dir,
            blueprint_dir / "sources",
            date=_date.today().isoformat(),
            commit=head_commit(target_dir),
            attributor=attributor,
        )
    except Exception as exc:  # noqa: BLE001 - lineage must never break planning
        print(f"  lineage: not recorded ({exc})")
        return
    for warning in warnings:
        print(f"  lineage: {warning}")


def create_plan(
    blueprint: str,
    target: str,
    target_directory: Path,
    *,
    overwrite: bool = False,
    conform: bool = True,
    runner: RunnerFn | None = None,
    on_text: TextCallback | None = None,
    model: str | None = None,
    lineage_model: str | None = None,
    llm_provider: str | None = None,
    log_dir: Path | None = None,
    allow_diagnostic_recovery: bool = False,
    continue_attempts: int = 3,
    override: bool = False,
) -> PlanCreateResult | PlanDeferredResult:
    """Author the Blueprint and executable Manifest from the reviewed analysis."""
    target_dir = target_directory / target
    # Every planning attempt starts a new current-error lifecycle, including attempts that fail
    # preflight before reaching an LLM call.
    clear_error_record(target_dir)
    unattended = os.environ.get("DRYDOCK_UAT") == "1"

    blueprint_dir = target_dir / "blueprint"
    if not blueprint_dir.is_dir():
        raise SpecificationError(
            f"Blueprint directory not found: {blueprint_dir}\n  Import source material first."
        )

    analysis_path = target_dir / "ANALYSIS.md"
    analysis_text = _read_if(analysis_path)
    if not analysis_text:
        raise SpecificationError(
            f"ANALYSIS.md not found: {analysis_path}\n  Run: drydock analyze {target}"
        )
    source_roles = parse_source_roles(analysis_text)

    from drydock.blockers import read_blockers

    waivers: list[WaivedGate] = []
    blockers = read_blockers(target_dir)
    # ``--override`` waives an analysis decision, never an environmental blocker.
    waivable = (
        blockers is not None and blockers.owner_verb == "analyze" and not blockers.environmental()
    )
    if blockers is not None and not (override and waivable):
        raise SpecificationError(
            "BLOCKERS.md is present — planning is blocked. Answer the blockers and re-run "
            f"`drydock analyze {target}` before `drydock plan {target}`."
        )
    quality_match = _QUALITY_RE.search(analysis_text)
    analysis_blocked = bool(quality_match and quality_match.group(1).lower() == "blocked")
    if analysis_blocked and blockers is None:
        # ``Quality: Blocked`` is waived only with the analysis decisions it reports.
        raise SpecificationError(
            "ANALYSIS.md quality is Blocked — resolve blockers and re-run analyze before planning."
        )
    if blockers is not None:
        waivers.extend(
            WaivedGate(kind=ANALYSIS_BLOCKER, subject=f"{item.blocker_id}: {item.title}")
            for item in blockers.decisions()
        )
    technology_stack.require_approved(target_dir)
    required_decisions = _required_plan_decisions(target_dir)
    if required_decisions and not override:
        raise SpecificationError(
            "Required Analyze questionnaire decisions are unanswered — answer them in QuarterDeck "
            "before planning:\n  - " + "\n  - ".join(required_decisions)
        )
    # Waivers are reported by the caller as one summary block rather than streamed: cmd_plan's
    # progress callback deliberately suppresses raw plan chatter, and a bypassed gate must never
    # depend on --debug to be seen.
    waivers.extend(WaivedGate(kind=PLAN_DECISION, subject=label) for label in required_decisions)

    # Resolve validation and its transitive imports before any model call or plan rewrite.
    # Loading it only after authoring can combine a cached dependency with edited source.
    try:
        from drydock.plan_verify import recovery_commands
        from drydock.plan_verify import render as render_verify
        from drydock.plan_verify import verify as verify_plan
    except ImportError as exc:
        raise _record_plan_import_error(
            target_dir, target=target, exc=exc, log_dir=log_dir, phase="import precheck"
        ) from exc

    plan_path = target_dir / "MANIFEST.md"
    prior_manifest = _read_if(plan_path)
    replanning = prior_manifest is not None
    prior_applied_specs, prior_block_states = _load_prior_plan_state(plan_path)
    # Explicit overwrite also discards all prior build provenance. A normal replan retains
    # provenance only when the authoritative rewrite emits byte-identical specification content.
    if overwrite:
        prior_applied_specs = {}

    built_ledger: tuple[str, ...] = ()
    if replanning and not overwrite:
        prior_plan = parse_build_plan(plan_path)
        ledger: list[str] = []
        for block in prior_plan.blocks:
            if block.state not in {"closed/verified", "implemented"}:
                continue
            implements = block.fields.get("implements", ())
            names = implements if isinstance(implements, tuple) else (implements,)
            for name in (str(value) for value in names if value):
                record = prior_applied_specs.get(name)
                if record is None:
                    continue
                ledger.append(
                    f"story_id={block.block_id}; specification={name}; "
                    f"applied_sha256={record.sha256}; build_sha256={record.build_sha256 or '-'}"
                )
        built_ledger = tuple(ledger)

    # Capture durable answers before unbuilt Blueprint files are discarded for regeneration.
    questionnaire_decisions(target_dir)

    # Standing-directive feedback file — created if absent, never overwritten, injected when the
    # user has edited it beyond the default placeholder.
    ensure_feedback_file(target_dir)
    # Compatibility only: retire generated blocker blocks written by older Drydock releases.
    # PLAN_COMPASS.md is now strictly human-owned and is never a plan-error destination.
    _clear_plan_compass_blockers(target_dir)
    feedback_text = (target_dir / _FEEDBACK_FILENAME).read_text(encoding="utf-8")
    ensure_exclude_file(target_dir)
    # Zone A — resolve the stack file set. TECHNOLOGY_STACK.md declares *which* stack is used;
    # the Rigging files themselves must be opened and measured at plan time or builder/consumer
    # mode and the single-build-pass ceiling have no basis. An empty or unresolved result never
    # gates planning: absence means undecided.
    from drydock.plan_stack import resolve_target_stack, unresolved_names

    resolved_stack = resolve_target_stack(target_dir)
    stack_warnings = [
        f"stack: {name!r} is declared in {technology_stack.FILENAME} but no Rigging stack file "
        "resolves to it; the build agent receives no guidance for that technology"
        for name in unresolved_names(resolved_stack)
    ]
    if on_text is not None and resolved_stack:
        on_text(
            f"[plan] resolved {len(resolved_stack) - len(stack_warnings)} of "
            f"{len(resolved_stack)} declared Rigging stack file(s)\n"
        )
    default_feedback = prompt_header_for_file(_FEEDBACK_FILENAME)
    feedback_for_prompt = (
        feedback_text
        if feedback_text.strip()
        != (
            default_feedback.default_text.strip()
            if default_feedback and default_feedback.default_text
            else "# Plan Compass"
        )
        else None
    )

    run = runner if runner is not None else run_prompt
    today = datetime.now(timezone.utc).date().isoformat()  # noqa: UP017
    excluded_filenames = load_excluded_filenames(target_dir)
    # Remove unbuilt Plan output before regeneration. Built files remain as a failure-safe until
    # validated replacement artifacts are available, but they carry no overwrite protection.
    discarded_specs = (
        _discard_unbuilt_specs(
            blueprint_dir, prior_applied_specs, excluded_filenames=excluded_filenames
        )
        if replanning or overwrite
        else []
    )
    if discarded_specs and on_text is not None:
        on_text(
            f"[plan] discarding {len(discarded_specs)} unbuilt Blueprint spec(s) for "
            f"regeneration: {', '.join(discarded_specs)}\n"
        )
    existing_specs = _collect_existing_typed_specs(
        blueprint_dir, excluded_filenames=excluded_filenames
    )
    # A replan is a fresh Planning Crew review with full authority over Plan-owned outputs.
    # Existing built specs remain on disk as failure-safe context until the validated response
    # replaces them, but they never force reuse mode or block regenerated content.
    force_rewrite = overwrite or replanning
    reuse_mode = not force_rewrite and _is_reuse_candidate(existing_specs)
    speckit_mode = not force_rewrite and not reuse_mode and _is_speckit_source(blueprint_dir)
    imported_source_paths = _collect_sources(blueprint_dir, excluded_filenames=excluded_filenames)
    reusable_spec_paths: list[Path] | None = None
    normalized_existing: list[Path] = []
    if reuse_mode:
        prompt_name = _REUSE_PROMPT_NAME
        plan_mode = "reuse-manifest-first"
    elif speckit_mode:
        prompt_name = _SPECKIT_PROMPT_NAME
        plan_mode = "speckit-translate"
    else:
        prompt_name = PROMPT_NAME
        plan_mode = "full-rewrite"
    mode_label = _PLAN_MODE_LABELS.get(plan_mode, plan_mode)
    if on_text is not None:
        on_text(
            f"[plan] mode={plan_mode} prompt={prompt_name} "
            f"existing_specs={len(existing_specs)} imported_sources={len(imported_source_paths)}\n"
        )
        forced = " (forced by --overwrite)" if overwrite else ""
        on_text(f"[plan] {mode_label}{forced}\n")
    conformed_specs: list[Path] = []
    conform_warnings: list[str] = []
    if reuse_mode:
        # Conform any reusable spec whose Programmatic Acceptance is empty: keep its
        # substance, restructure into the Drydock header + four sections, and author
        # test-driven assertions. Runs before normalization so the reuse prompt and the
        # MANIFEST are built from already-conformed specs.
        if conform:
            try:
                conformed_specs, conform_warnings = conform_specs(
                    existing_specs,
                    blueprint_dir,
                    today=today,
                    target=target,
                    runner=runner,
                    model=model,
                    llm_provider=llm_provider,
                    log_dir=log_dir,
                    on_text=on_text,
                )
            except Exception as exc:
                record = write_error_record(
                    target_dir,
                    command="plan",
                    phase="LLM conformance",
                    classification="LLM conformance failed",
                    detail=str(exc),
                    evidence=log_dir,
                    recovery=f"Correct the conformance failure, then run: drydock plan {target}",
                )
                from drydock.quarterdeck_state import refresh_commanders_chair

                refresh_commanders_chair(target_dir)
                raise RecordedError(record) from exc
            if conformed_specs:
                existing_specs = _collect_existing_typed_specs(
                    blueprint_dir, excluded_filenames=excluded_filenames
                )
        reusable_spec_paths, normalized_existing = _normalize_existing_specs(
            existing_specs, today=today, built=frozenset(prior_applied_specs)
        )
        if on_text is not None:
            on_text(
                "[plan] reuse-mode: preserving existing Blueprint specs, normalizing headers, "
                "and generating MANIFEST.md plus any missing files.\n"
            )

    prompt = load_prompt(prompt_name)
    prompt_assembly = _assemble_prompt_assembly(
        prompt.body,
        target_dir,
        blueprint_dir,
        analysis_text,
        today,
        feedback_text=feedback_for_prompt,
        prompt_name=prompt_name,
        input_tokens=prompt.input_tokens,
        excluded_filenames=excluded_filenames,
        typed_spec_paths=reusable_spec_paths,
        source_evidence=_source_evidence_bundle(
            blueprint_dir, analysis_text, excluded_filenames=excluded_filenames
        ),
        built_ledger=built_ledger,
        unattended=unattended,
    )

    selected_provider = (llm_provider or get_llm_provider()).lower()
    claude_session = ClaudePromptSession() if selected_provider == "claude" else None
    initial_runner_kwargs: dict[str, object] = {
        "llm": llm_provider,
        "model": model or prompt.model,
        "command_name": "plan",
        "output_format": "artifacts",
        "sub_command": "topology",
        "parameters": {"target": target, "blueprint": str(blueprint_dir)},
        "log_dir": log_dir,
        "target": target,
        "on_text": on_text,
        "prompt_assembly": prompt_assembly,
    }
    if claude_session is not None:
        initial_runner_kwargs.update(
            claude_session.invocation(prompt_assembly.rendered_text, model or prompt.model)
        )
    try:
        result = cast(
            CompletedRun,
            run(prompt_assembly.rendered_text, target_dir, **initial_runner_kwargs),
        )
    except Exception as exc:
        record = write_error_record(
            target_dir,
            command="plan",
            phase="LLM execution",
            classification="LLM execution failed",
            detail=str(exc),
            recovery=f"Correct the provider or execution issue, then run: drydock plan {target}",
        )
        from drydock.quarterdeck_state import refresh_commanders_chair

        refresh_commanders_chair(target_dir)
        raise RecordedError(record) from exc
    exec_id = getattr(result, "execution_id", None)
    if not result.ok or not result.text.strip():
        detail = result.text.strip() or result.stderr.strip()
        record = write_error_record(
            target_dir,
            command="plan",
            phase="LLM execution",
            classification="LLM execution failed",
            detail=detail,
            execution_id=result.execution_id,
            evidence=log_dir,
            recovery=f"Inspect the execution evidence, then run: drydock plan {target}",
        )
        from drydock.quarterdeck_state import refresh_commanders_chair

        refresh_commanders_chair(target_dir)
        raise RecordedError(record)
    envelope_defect = _stage_one_envelope_defect(result.text, result)
    if _carries_no_artifact(result.text) or envelope_defect:
        # One shared correction allowance; a malformed reply to a prose correction
        # (or the reverse) cannot start another retry.
        if on_text is not None:
            if envelope_defect:
                on_text(
                    f"[plan] malformed Stage 1 envelopes; asking once more: {envelope_defect}\n"
                )
            else:
                on_text("[plan] reply carried no artifact blocks; asking once more for Stage 1\n")
        retry_assembly = _artifact_retry_assembly(
            prompt_assembly,
            reply=result.text,
            unattended=unattended,
            resumed=claude_session is not None,
            defect=envelope_defect,
        )
        retry_kwargs: dict[str, object] = {
            **initial_runner_kwargs,
            "sub_command": "topology retry",
            "parameters": {
                "target": target,
                "blueprint": str(blueprint_dir),
                "initial_execution_id": exec_id or "",
            },
            "prompt_assembly": retry_assembly,
        }
        retry_kwargs.pop("claude_session_id", None)
        retry_kwargs.pop("claude_resume_session_id", None)
        if claude_session is not None:
            retry_kwargs.update(
                claude_session.invocation(
                    retry_assembly.rendered_text, model or prompt.model, context_reused=True
                )
            )
        try:
            retry = cast(
                CompletedRun,
                run(retry_assembly.rendered_text, target_dir, **retry_kwargs),
            )
        except Exception as exc:
            stop = fatal_stop()
            raise _record_plan_error(
                target_dir,
                classification="LLM execution failed",
                detail=stop.message if stop is not None else str(exc),
                execution_id=stop.execution_id if stop is not None else exec_id,
                log_dir=log_dir,
                recovery=f"Correct the provider or execution issue, then run: drydock plan {target}",
            ) from exc
        result = retry
        exec_id = getattr(result, "execution_id", None)
        stop = fatal_stop()
        if stop is not None or not result.ok or not result.text.strip():
            raise _record_plan_error(
                target_dir,
                classification="LLM execution failed",
                detail=(
                    stop.message
                    if stop is not None
                    else result.stderr.strip()
                    or result.text.strip()
                    or "empty topology retry response"
                ),
                execution_id=stop.execution_id if stop is not None else exec_id,
                log_dir=log_dir,
                recovery=f"Correct the provider or execution issue, then run: drydock plan {target}",
            )
        envelope_defect = _stage_one_envelope_defect(result.text, result)
        if envelope_defect:
            raise _record_plan_error(
                target_dir,
                classification="model artifact contract failed",
                detail=f"Stage 1 correction exhausted: {envelope_defect}",
                execution_id=exec_id,
                log_dir=log_dir,
                recovery=f"Inspect the topology retry evidence, then run: drydock plan {target}",
            )

    validated_plan: BuildPlan | None = None
    validated_warnings: tuple[str, ...] = ()
    # Whether the plan was serialized from a topology declaration, in which case the schedule is
    # already computed and the merge path must not re-derive it.
    declared_topology = False
    latest_plan_score: PlanScore | None = None
    # Every execution that contributed a block to the merged set. A Stage 2 merge spans several
    # responses, so no single execution id identifies the artifact a validation failure names.
    contributing_execution_ids: tuple[str, ...] = ()
    waiver_execution_id: str | None = None
    waiver_warning: str | None = None
    # The delimited response the blocks came from, tracked so the pairing check measures the
    # right text. Write-call recovery produces blocks with no delimiters, and clears this.
    blocks_text: str | None = result.text
    try:
        blocks = _parse_strict_blocks(
            result.text,
            result,
            on_defect=_defect_reporter(on_text),
            on_stray=stray_reporter(on_text, "plan"),
        )
    except OutsideArtifactTextError as exc:
        if set(exc.blocks) in (
            {"PLAN_CREATE_ERROR.txt"},
            {"PLAN_CREATE_BLOCKED.txt"},
        ):
            # A declared Error or Blocked Mode report wrapped in prose is still that report;
            # route it to the deferred-declaration path instead of a format failure.
            blocks = exc.blocks
        else:
            try:
                recovered = _parse_write_call_blocks(result.text, target_dir, blueprint_dir)
            except SpecificationError as write_exc:
                raise _record_plan_error(
                    target_dir,
                    classification="model artifact contract failed",
                    detail=str(write_exc),
                    execution_id=exec_id,
                    log_dir=log_dir,
                    recovery=(
                        "Inspect the execution evidence, correct the plan artifact, then run: "
                        f"drydock plan {target}"
                    ),
                ) from write_exc
            if recovered:
                blocks = recovered
                blocks_text = None
            else:
                blocks = exc.blocks
                declared_topology = TOPOLOGY_BLOCK in blocks
                (
                    validated_plan,
                    validated_warnings,
                    waiver_execution_id,
                    waiver_warning,
                ) = _approve_outside_text_candidate(
                    exc,
                    blueprint_dir=blueprint_dir,
                    target_dir=target_dir,
                    target=target,
                    result=result,
                    execution_id=exec_id,
                    allow_diagnostic_recovery=allow_diagnostic_recovery,
                    llm_provider=llm_provider,
                    model=model,
                    log_dir=log_dir,
                    runner=run,
                    on_text=on_text,
                )
    except SpecificationError as exc:
        reported_exc = exc
        try:
            recovered = _parse_write_call_blocks(result.text, target_dir, blueprint_dir)
        except SpecificationError as write_exc:
            reported_exc = write_exc
            recovered = {}
        if recovered:
            blocks = recovered
            blocks_text = None
        else:
            raise _record_plan_error(
                target_dir,
                classification="model artifact contract failed",
                detail=str(reported_exc),
                execution_id=exec_id,
                log_dir=log_dir,
                recovery=(
                    "Inspect the execution evidence, correct the plan input if needed, then run: "
                    f"drydock plan {target}"
                ),
            ) from reported_exc
    if validated_plan is None:
        deferred_block = blocks.get("PLAN_CREATE_ERROR.txt") or blocks.get(
            "PLAN_CREATE_BLOCKED.txt"
        )
        if deferred_block is not None and set(blocks) in (
            {"PLAN_CREATE_ERROR.txt"},
            {"PLAN_CREATE_BLOCKED.txt"},
        ):
            initial_declaration = deferred_block.strip()
            challenge_exec_id: str | None = None
            if allow_diagnostic_recovery:
                if on_text is not None:
                    on_text(
                        "[plan] model declared a product conflict; challenging its assumptions\n"
                    )
                challenge_assembly = _conflict_challenge_assembly(
                    prompt_assembly,
                    declaration=initial_declaration,
                    initial_execution_id=exec_id,
                )
                challenge_kwargs: dict[str, object] = {
                    "llm": llm_provider,
                    "model": model or prompt.model,
                    "command_name": "plan",
                    "output_format": "artifacts",
                    "sub_command": "conflict challenge",
                    "parameters": {
                        "target": target,
                        "blueprint": str(blueprint_dir),
                        "conflict_challenge": True,
                        "initial_execution_id": exec_id or "",
                    },
                    "log_dir": log_dir,
                    "target": target,
                    "on_text": on_text,
                    "prompt_assembly": challenge_assembly,
                }
                if claude_session is not None:
                    challenge_kwargs.update(
                        claude_session.invocation(
                            challenge_assembly.rendered_text,
                            model or prompt.model,
                        )
                    )
                try:
                    challenge_result = cast(
                        CompletedRun,
                        run(challenge_assembly.rendered_text, target_dir, **challenge_kwargs),
                    )
                except Exception as challenge_exc:
                    raise _record_conflict_challenge_failure(
                        target_dir,
                        target=target,
                        initial_declaration=initial_declaration,
                        initial_execution_id=exec_id,
                        challenge_execution_id=None,
                        failure=f"{type(challenge_exc).__name__}: {challenge_exc}",
                        log_dir=log_dir,
                    ) from challenge_exc
                challenge_exec_id = getattr(challenge_result, "execution_id", None)
                if not challenge_result.ok or not challenge_result.text.strip():
                    challenge_failure = (
                        challenge_result.text.strip()
                        or challenge_result.stderr.strip()
                        or "The challenge execution returned no output."
                    )
                    raise _record_conflict_challenge_failure(
                        target_dir,
                        target=target,
                        initial_declaration=initial_declaration,
                        initial_execution_id=exec_id,
                        challenge_execution_id=challenge_exec_id,
                        failure=challenge_failure,
                        log_dir=log_dir,
                    )
                try:
                    challenge_blocks = _parse_strict_blocks(challenge_result.text, challenge_result)
                except Exception as challenge_exc:
                    raise _record_conflict_challenge_failure(
                        target_dir,
                        target=target,
                        initial_declaration=initial_declaration,
                        initial_execution_id=exec_id,
                        challenge_execution_id=challenge_exec_id,
                        failure=str(challenge_exc),
                        log_dir=log_dir,
                    ) from challenge_exc
                confirmed = challenge_blocks.get("PLAN_CREATE_ERROR.txt") or challenge_blocks.get(
                    "PLAN_CREATE_BLOCKED.txt"
                )
                if confirmed is not None and set(challenge_blocks) in (
                    {"PLAN_CREATE_ERROR.txt"},
                    {"PLAN_CREATE_BLOCKED.txt"},
                ):
                    if not _confirmed_conflict_is_source_cited(confirmed):
                        raise _record_conflict_challenge_failure(
                            target_dir,
                            target=target,
                            initial_declaration=initial_declaration,
                            initial_execution_id=exec_id,
                            challenge_execution_id=challenge_exec_id,
                            failure=(
                                "The challenge repeated a conflict without the required exact "
                                "source citations, Reason section, and Required action section.\n\n"
                                f"Challenge declaration:\n{confirmed.strip()}"
                            ),
                            log_dir=log_dir,
                        )
                    deferred_block = confirmed.strip()
                else:
                    blocks = challenge_blocks
                    blocks_text = challenge_result.text
                    result = challenge_result
                    exec_id = challenge_exec_id
                    deferred_block = None
            if deferred_block is not None:
                record = _record_confirmed_plan_conflict(
                    target_dir,
                    target=target,
                    declaration=deferred_block,
                    initial_declaration=initial_declaration,
                    initial_execution_id=exec_id,
                    challenge_execution_id=challenge_exec_id,
                    log_dir=log_dir,
                )
                return PlanDeferredResult(
                    target_dir=target_dir,
                    error_record=record,
                    errors_path=errors_path(target_dir),
                    detail=record.detail,
                    initial_execution_id=record.execution_id or None,
                    challenge_execution_id=record.challenge_execution_id or None,
                    plan_mode=plan_mode,
                )
            # Stage 1 freezes the declaration. Stage 2 then authors its Blueprint files in bounded
            # batches. Only a delimited response carries the evidence needed to distinguish a cut
            # artifact from a complete one, so write-call recovery keeps the original behavior.
        if continue_attempts > 0 and blocks_text is not None and TOPOLOGY_BLOCK in blocks:
            # Coverage and the work graph are checked here, against the declaration about to be
            # frozen, so a defect costs one repair call rather than the whole Stage 2 spend.
            blocks[TOPOLOGY_BLOCK] = _repair_declaration(
                blocks[TOPOLOGY_BLOCK],
                blueprint_dir=blueprint_dir,
                target=target,
                target_dir=target_dir,
                llm_provider=llm_provider,
                model=model or prompt.model,
                log_dir=log_dir,
                runner=run,
                on_text=on_text,
                attempts=continue_attempts,
                initial_execution_id=exec_id,
                claude_session=(ClaudePromptSession() if claude_session is not None else None),
            )
            # An unrepaired graph defect is refused now: final validation would refuse the same
            # frozen declaration after every Stage 2 batch had been paid for.
            graph_defect = "\n  ".join(
                part
                for part in (
                    _declaration_graph_defect(blocks[TOPOLOGY_BLOCK]),
                    _declaration_implements_defect(blocks[TOPOLOGY_BLOCK]),
                )
                if part
            )
            if graph_defect:
                raise _record_plan_error(
                    target_dir,
                    classification="plan topology rejected",
                    detail=(
                        f"{TOPOLOGY_BLOCK} declares a topology defect that repair did "
                        "not correct; Stage 2 was not started.\n  "
                        + graph_defect
                        + "\n  No Blueprint or Manifest artifacts were written."
                    ),
                    execution_id=exec_id,
                    log_dir=log_dir,
                    recovery=f"Run again: drydock plan {target}",
                )
            declared_stories, _ = parse_topology(blocks[TOPOLOGY_BLOCK])
            if declared_stories:
                _seed_database_blueprint(
                    blocks, declared=declared_stories, blueprint_dir=blueprint_dir
                )
                continuation = _continue_short_plan(
                    blocks,
                    blocks_text=blocks_text,
                    prompt_assembly=prompt_assembly,
                    declared=declared_stories,
                    target=target,
                    target_dir=target_dir,
                    llm_provider=llm_provider,
                    model=model or prompt.model,
                    log_dir=log_dir,
                    runner=run,
                    on_text=on_text,
                    attempts=continue_attempts,
                    initial_execution_id=exec_id,
                    claude_session=claude_session,
                    unattended=unattended,
                )
                latest_plan_score = continuation.score
                if continuation.passes:
                    blocks = continuation.blocks
                    contributing_execution_ids = tuple(continuation.execution_ids)
                    # The merged set spans several responses and can no longer be pairing-checked
                    # as one text; each contribution was already checked against its own response.
                    blocks_text = None
                    product_blocks = tuple(
                        entry
                        for entry in continuation.blocked
                        if entry.error_type in PRODUCT_ERROR_TYPES
                    )
                    if not continuation.score.is_complete and product_blocks:
                        # Retries ran out with a checked, unrefuted product block standing: the
                        # Commander decides, as with a Stage 1 Error Mode conflict.
                        declaration = "\n\n".join(entry.declaration() for entry in product_blocks)
                        record = _record_confirmed_plan_conflict(
                            target_dir,
                            target=target,
                            declaration=declaration,
                            initial_declaration=declaration,
                            initial_execution_id=(continuation.execution_ids or (exec_id,))[-1],
                            challenge_execution_id=None,
                            log_dir=log_dir,
                        )
                        return PlanDeferredResult(
                            target_dir=target_dir,
                            error_record=record,
                            errors_path=errors_path(target_dir),
                            detail=record.detail,
                            initial_execution_id=record.execution_id or None,
                            plan_mode=plan_mode,
                        )
                    if not continuation.score.is_complete:
                        blocked_lines = "".join(
                            f"  {line}\n"
                            for entry in continuation.blocked
                            for line in entry.rendered()
                        )
                        raise _record_plan_error(
                            target_dir,
                            classification="plan generation stalled",
                            # Why it stopped precedes what is missing: the detail is capped,
                            # and a long missing list cut the rejection from stderr (FxRates
                            # ``20261024.140521``).
                            detail=(
                                "Blueprint generation stalled after TOPOLOGY.md was accepted "
                                f"and frozen, after {continuation.passes} Stage 2 pass(es).\n"
                                + "".join(
                                    f"  last rejection: {line}\n"
                                    for line in _rejection_lines(continuation.last_rejection)
                                )
                                + (f"  blocked:\n{blocked_lines}" if blocked_lines else "")
                                + f"{continuation.score.render()}\n"
                                + "  execution ids: "
                                + ", ".join(continuation.execution_ids)
                                + "\n  No Blueprint or Manifest artifacts were written."
                            ),
                            execution_id=exec_id,
                            log_dir=log_dir,
                            recovery=(
                                f"Inspect the failed Stage 2 batch, then run: drydock plan {target}"
                            ),
                        )
        try:
            declared_topology = TOPOLOGY_BLOCK in blocks
            candidate_blocks = dict(blocks)
            plan, warnings = _validate_plan_output(
                candidate_blocks,
                blueprint_dir,
                result,
                source_text=blocks_text,
                project=target,
            )
            blocks = candidate_blocks
        except ImportError as exc:
            raise _record_plan_import_error(
                target_dir, target=target, exc=exc, log_dir=log_dir, execution_id=exec_id
            ) from exc
        except Exception as exc:
            repair_exc = exc
            repair_succeeded = False
            if (
                allow_diagnostic_recovery
                and continue_attempts > 0
                and TOPOLOGY_BLOCK in blocks
                and _is_repairable_topology_defect(exc)
            ):
                declaration = blocks[TOPOLOGY_BLOCK]
                for repair_pass in range(1, continue_attempts + 1):
                    if on_text is not None:
                        on_text(f"[plan] topology repair pass {repair_pass}/{continue_attempts}\n")
                    repair_assembly = _topology_repair_assembly(
                        declaration=declaration,
                        defect=str(repair_exc),
                        pass_number=repair_pass,
                    )
                    repair_kwargs: dict[str, object] = {
                        "llm": llm_provider,
                        "model": model or prompt.model,
                        "command_name": "plan",
                        "output_format": "artifacts",
                        "sub_command": "topology repair",
                        "parameters": {
                            "target": target,
                            "topology_repair_pass": repair_pass,
                            "initial_execution_id": exec_id or "",
                        },
                        "log_dir": log_dir,
                        "target": target,
                        "on_text": on_text,
                        "prompt_assembly": repair_assembly,
                    }
                    if claude_session is not None:
                        repair_kwargs.update(
                            claude_session.invocation(
                                repair_assembly.rendered_text,
                                model or prompt.model,
                            )
                        )
                    try:
                        repair_result = cast(
                            CompletedRun,
                            run(repair_assembly.rendered_text, target_dir, **repair_kwargs),
                        )
                        if not repair_result.ok or not repair_result.text.strip():
                            _report_repair_discard("the reply was empty", on_text)
                            break
                        repair_blocks, reason = _read_repair_blocks(repair_result)
                        if reason:
                            _report_repair_discard(reason, on_text)
                            break
                        if set(repair_blocks) != {TOPOLOGY_BLOCK}:
                            _report_repair_discard(
                                f"the reply carried {', '.join(sorted(repair_blocks)) or 'nothing'}"
                                f" rather than {TOPOLOGY_BLOCK} alone",
                                on_text,
                            )
                            break
                        repaired_declaration = repair_blocks[TOPOLOGY_BLOCK]
                        if repaired_declaration == declaration:
                            _report_repair_discard("the topology came back unchanged", on_text)
                            break
                        declaration = repaired_declaration
                        repaired_blocks = dict(blocks)
                        repaired_blocks[TOPOLOGY_BLOCK] = declaration
                        candidate_blocks = dict(repaired_blocks)
                        try:
                            plan, warnings = _validate_plan_output(
                                candidate_blocks,
                                blueprint_dir,
                                repair_result,
                                source_text=None,
                                project=target,
                            )
                        except Exception as next_exc:
                            repair_exc = next_exc
                            # The topology fix itself is real even though a later, unrelated
                            # defect still blocks validation — carry it forward so the
                            # artifact-repair fallback below starts from the corrected
                            # declaration instead of silently reverting to the broken one.
                            blocks = candidate_blocks
                            result = repair_result
                            exec_id = getattr(repair_result, "execution_id", None)
                            blocks_text = None
                            if not _is_repairable_topology_defect(next_exc):
                                break
                            continue
                        blocks = candidate_blocks
                        result = repair_result
                        exec_id = getattr(repair_result, "execution_id", None)
                        blocks_text = None
                        repair_succeeded = True
                        break
                    except Exception as next_exc:
                        repair_exc = next_exc
                        break
            if (
                allow_diagnostic_recovery
                and continue_attempts > 0
                and not repair_succeeded
                and not isinstance(repair_exc, ImportError)
            ):
                repaired_blocks = dict(blocks)
                pass_budget = _repair_pass_budget(
                    repair_exc, _PLAN_BLUEPRINT_BATCH_SIZE, continue_attempts
                )
                repair_pass = 0
                while repair_pass < pass_budget:
                    repair_pass += 1
                    chunk = _next_repair_chunk(
                        repair_exc, repaired_blocks, _PLAN_BLUEPRINT_BATCH_SIZE
                    )
                    if chunk is not None:
                        kind, names, chunk_defect_text = chunk
                    else:
                        # No structured defect (an exception other than CriteriaDefect): fall
                        # back to citing every '.md' name the message mentions, as before.
                        kind = "unstructured"
                        names = _repairable_artifact_names(repaired_blocks, str(repair_exc))
                        chunk_defect_text = str(repair_exc)
                    if not names:
                        break
                    if on_text is not None:
                        on_text(
                            f"[plan] artifact repair pass {repair_pass}/{pass_budget} · {kind} · "
                            f"{', '.join(names)}\n"
                        )
                    repair_assembly = _artifact_repair_assembly(
                        blocks=repaired_blocks,
                        names=names,
                        defect=chunk_defect_text,
                        pass_number=repair_pass,
                        target_dir=target_dir,
                    )
                    correcting_examples = any(
                        defect_kind == "example-identity" and defect.source in names
                        for defect_kind, defect in getattr(repair_exc, "defects", ())
                    )
                    if correcting_examples:
                        stories, _ = parse_topology(repaired_blocks.get(TOPOLOGY_BLOCK, ""))
                        _, evidence = batch_parts(prompt_assembly, stories, frozenset(names))
                        repair_assembly = PromptAssembly(
                            parts=(
                                *repair_assembly.parts,
                                *(part for part in evidence if "[Original example " in part.text),
                            )
                        )
                    artifact_repair_kwargs: dict[str, object] = {
                        "llm": llm_provider,
                        "model": model or prompt.model,
                        "command_name": "plan",
                        "output_format": "artifacts",
                        "sub_command": "artifact repair",
                        "parameters": {
                            "target": target,
                            "artifact_repair_pass": repair_pass,
                            "artifact_repair_kind": kind,
                            "initial_execution_id": exec_id or "",
                            "artifacts": ",".join(names),
                        },
                        "log_dir": log_dir,
                        "target": target,
                        "on_text": on_text,
                        "prompt_assembly": repair_assembly,
                    }
                    if claude_session is not None:
                        artifact_repair_kwargs.update(
                            claude_session.invocation(
                                repair_assembly.rendered_text,
                                model or prompt.model,
                            )
                        )
                    try:
                        repair_result = cast(
                            CompletedRun,
                            run(
                                repair_assembly.rendered_text, target_dir, **artifact_repair_kwargs
                            ),
                        )
                        if not repair_result.ok or not repair_result.text.strip():
                            break
                        try:
                            repair_blocks = _parse_strict_blocks(repair_result.text, repair_result)
                        except OutsideArtifactTextError:
                            repair_blocks = _parse_repair_artifact_envelopes(repair_result.text)
                        if set(repair_blocks) != set(names):
                            break
                        if all(repair_blocks[name] == repaired_blocks[name] for name in names):
                            break
                        if correcting_examples and not all(
                            _preserves_example_checks(
                                repaired_blocks[name], repair_blocks[name], name, blueprint_dir
                            )
                            for name in names
                        ):
                            break
                        repaired_blocks.update(repair_blocks)
                        candidate_blocks = dict(repaired_blocks)
                        try:
                            plan, warnings = _validate_plan_output(
                                candidate_blocks,
                                blueprint_dir,
                                repair_result,
                                source_text=None,
                                project=target,
                            )
                        except Exception as next_exc:
                            repair_exc = next_exc
                            if isinstance(next_exc, ImportError):
                                break
                            pass_budget = _extended_repair_budget(
                                pass_budget,
                                repair_pass,
                                names,
                                next_exc,
                                repaired_blocks,
                                batch_size=_PLAN_BLUEPRINT_BATCH_SIZE,
                                floor=continue_attempts,
                            )
                            continue
                        blocks = candidate_blocks
                        result = repair_result
                        exec_id = getattr(repair_result, "execution_id", None)
                        blocks_text = None
                        repair_succeeded = True
                        break
                    except Exception as next_exc:
                        repair_exc = next_exc
                        break
            if not repair_succeeded and isinstance(repair_exc, CriteriaDefect):
                # The repair budget is spent and the surviving defect is a criterion, not a
                # broken plan. Accept the plan without the criteria gate: the defect is still
                # reported, and still parks its story as a blocking decision.
                if on_text is not None:
                    on_text("[plan] criteria repair exhausted — recording as blocking decisions\n")
                try:
                    plan, warnings = _validate_plan_output(
                        repaired_blocks,
                        blueprint_dir,
                        result,
                        source_text=None,
                        project=target,
                        enforce_criteria=False,
                    )
                except Exception as next_exc:
                    if isinstance(next_exc, ImportError):
                        repair_exc = next_exc
                else:
                    blocks = repaired_blocks
                    blocks_text = None
                    repair_succeeded = True
            if not repair_succeeded:
                exc = repair_exc
                if isinstance(exc, ImportError):
                    raise _record_plan_import_error(
                        target_dir, target=target, exc=exc, log_dir=log_dir, execution_id=exec_id
                    ) from exc
                record = write_error_record(
                    target_dir,
                    command="plan",
                    phase="post-output validation",
                    classification="plan output validation failed",
                    # ``exec_id`` is the execution that opened the plan, not the one that wrote
                    # the offending artifact: a Stage 2 merge spans several responses. Naming
                    # every contributor points a diagnostician at the right prompt output
                    # instead of at the first call.
                    detail=(
                        f"{exc}\n"
                        + (
                            "  contributing execution ids: "
                            + ", ".join(contributing_execution_ids)
                            + "\n"
                            if contributing_execution_ids
                            else ""
                        )
                        + "  No files were changed."
                    ),
                    execution_id=exec_id,
                    evidence=log_dir,
                    recovery=f"Correct the plan input or model artifact, then run: drydock plan {target}",
                    # Every surviving defect, not the first 800 characters of them. This record
                    # is the whole evidence of a failed plan: a list cut mid-way hid four of the
                    # five defects of a Marina_Luna run from the operator repairing it.
                    detail_limit=None,
                )
                from drydock.quarterdeck_state import refresh_commanders_chair

                refresh_commanders_chair(target_dir)
                raise RecordedError(record) from exc
    else:
        plan, warnings = validated_plan, validated_warnings

    if declared_topology and latest_plan_score is not None and on_text is not None:
        on_text(
            "[plan-score]"
            + replace(latest_plan_score, manifest_serialized=True).progress_block(
                stage="STAGE 3 · MANIFEST",
                result="Manifest validated and serialized",
            )
        )

    requirement_decisions = project_plan_requirement_decisions(
        blocks, target_dir=target_dir, build_dir=build_dir_for(target)
    )
    if requirement_decisions:
        warnings = (
            *warnings,
            "Acceptance tooling authorization required: "
            + ", ".join(item.id for item in requirement_decisions),
        )

    # A fresh import may preserve reusable specs. A replan has full authority over every Plan-owned
    # output, including specifications previously used by Build.
    _protected: frozenset[str] = (
        frozenset() if replanning or overwrite else frozenset(prior_applied_specs)
    )

    emitted_blueprints = {
        name: content for name, content in blocks.items() if name not in _RESERVED_BLOCKS
    }
    context_warnings = _prepare_manifest_in_memory(
        plan,
        blueprint_dir=blueprint_dir,
        emitted_files=emitted_blueprints,
        compass_sources=frozenset(
            path for path, role in source_roles.items() if role.plan_disposition == "compass"
        ),
        prior_applied_specs=prior_applied_specs,
        prior_block_states=prior_block_states,
        schedule_computed=declared_topology,
    )
    plan.path = plan_path
    blocks["MANIFEST.md"] = plan.render()

    # 1. Author the typed Blueprint spec files (everything that is not a reserved block).
    authored: list[Path] = []
    for name, content in blocks.items():
        if name in _RESERVED_BLOCKS:
            continue
        dest = _safe_blueprint_path(blueprint_dir, name)
        if name in _protected:
            authored.append(dest)
            continue
        _write_text(dest, content)
        authored.append(dest)

    # Imported sources remain immutable provenance. Planning projects build-facing assets
    # into Blueprint paths; Analyze owns the sole synthesized Compass.
    promote_imported_sources(blueprint_dir, source_roles, target_dir)

    # 1.5. Reconcile significant design decisions Plan disclosed against retained
    # Commander-authored answers, and persist DECISIONS.json — the sole persistence target for
    # these disclosures (see notes/notes_plan.md §Significant decisions surface as DECISIONS.json).
    fresh_decisions = (
        *parse_plan_decisions(blocks.get(DECISIONS_BLOCK, "[]")),
        *requirement_decisions,
        *malformed_acceptance_decisions(
            _malformed_acceptance_defects(blocks), unattended=unattended
        ),
        *staged_asset_env_decisions(
            _staged_asset_env_defects(blocks, blueprint_dir), unattended=unattended
        ),
        *weak_acceptance_decisions(_weak_acceptance_defects(blocks), unattended=unattended),
    )
    story_for_spec = {
        str(name): block.block_id
        for block in plan.blocks
        if block.block_type == "story"
        for name in (
            block.fields.get("implements", ())
            if isinstance(block.fields.get("implements", ()), tuple)
            else (block.fields.get("implements", ""),)
        )
        if name
    }
    fresh_decisions = tuple(
        replace(item, story=story_for_spec.get(item.blueprint, item.story))
        for item in fresh_decisions
    )
    allowed_blueprints = frozenset(emitted_blueprints) | {ARCHITECTURE_BLUEPRINT}
    fresh_decisions, decision_warnings = validate_decision_blueprints(
        fresh_decisions, allowed_blueprints
    )
    decisions_path = target_dir / DECISIONS_FILENAME
    merged_decisions = reconcile_decisions(fresh_decisions, load_decisions(decisions_path))
    write_decisions(decisions_path, merged_decisions)

    # 2. Persist the already merged, normalized, fully validated executable graph once.
    plan.save(plan_path)
    _record_plan_lineage(
        target_dir,
        blueprint_dir,
        plan,
        runner=runner,
        model=model,
        lineage_model=lineage_model,
        llm_provider=llm_provider,
        log_dir=log_dir,
        target=target,
    )
    # The terminal check. Everything above repairs what it can; this asks whether Build can
    # execute what was written, with the same check ``drydock plan verify`` and ``drydock build``
    # apply. A plan that fails it is kept, because it was paid for and ``drydock plan repair``
    # works from disk. It is left ``draft``, so Build refuses it, and the report is returned
    # rather than raised: ``plan`` writes, ``plan verify`` judges, ``plan repair`` fixes, so
    # ``drydock plan verify <T> || drydock plan repair <T>`` follows a successful plan. No waiver
    # applies — neither ``--override`` nor an unattended run can make a defect buildable.
    try:
        buildability = verify_plan(target, target_dir)
    except ImportError as exc:
        raise _record_plan_import_error(
            target_dir, target=target, exc=exc, log_dir=log_dir, execution_id=exec_id
        ) from exc
    if not buildability.ok:
        set_plan_state(plan_path, "draft")

    from drydock.question_gates import synchronize_manifest_question_gates

    plan = synchronize_manifest_question_gates(plan_path, blueprint_dir)
    _clear_plan_compass_blockers(target_dir)

    # 4. The in-memory graph now reflects the target path and persisted artifact.

    # SOUNDINGS.md is not written here. `drydock score ac` reads the Blueprint, runs the
    # assertions, and emits the board with its verdicts.
    changed = prior_manifest != (plan_path.read_text(encoding="utf-8"))
    quarterdeck = _write_quarterdeck(plan, target_dir)

    increment_version(target_dir)
    set_build_state(target_dir, "planned")
    set_sub_state(target_dir, "approved" if buildability.ok else "unbuildable")
    stamp_last(target_dir, "planned")

    from drydock.quarterdeck_state import refresh_commanders_chair as _refresh_chair

    _refresh_chair(target_dir)

    unique_waivers = dedupe_waivers(waivers)
    stamp_override(target_dir, unique_waivers)

    if not buildability.ok:
        # Recorded like every other plan failure, so ERRORS.md names the unbuildable criteria
        # for the operator and for tooling that repairs from it.
        write_error_record(
            target_dir,
            command="plan",
            phase="plan verify",
            classification="plan cannot be built as written",
            detail=render_verify(buildability),
            execution_id=exec_id,
            evidence=log_dir,
            recovery="\n".join(f"Run: {command}" for command in recovery_commands(buildability)),
            detail_limit=None,
        )
        _refresh_chair(target_dir)

    return PlanCreateResult(
        plan=plan,
        target_dir=target_dir,
        quarterdeck_dir=quarterdeck,
        changed=changed,
        authored_files=tuple(sorted({*authored, *normalized_existing, *conformed_specs})),
        warnings=tuple([
            *([waiver_warning] if waiver_warning else []),
            *stack_warnings,
            *conform_warnings,
            *warnings,
            *context_warnings,
            *decision_warnings,
        ]),
        execution_id=exec_id,
        waiver_execution_id=waiver_execution_id,
        plan_mode=plan_mode,
        conformed_files=tuple(conformed_specs),
        waivers=unique_waivers,
        unbuildable="" if buildability.ok else render_verify(buildability),
    )
