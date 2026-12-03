"""``drydock build`` — execute the Manifest's buildable frontier.

Build walks the MANIFEST.md work graph and, for each story or spike whose
``depends:`` are all ``closed/verified``, assembles one prompt (the same stack the
compass costs) and runs a tool-enabled agent that writes the application into the
build working directory. After each step it writes reviewable evidence and
transitions the block's state through the decision writer: a step with child
acceptance checks goes to ``implemented`` (a review gate); a step with none closes
automatically. A step advances only when the agent returns a structured success
report and the build directory shows real file changes.

The module owns evidence and state writes. The agent writes application files and
returns a summary. Mechanical lineage checkpoints application changes and Target
evidence after every execution and completed step. Tests inject a fake runner so
no credits or network are used.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from drydock import build_git
from drydock.acceptance import (
    EXCLUDED_FAILURE_PREFIX,
    FLAKY_FAILURE_PREFIX,
    MALFORMED_FAILURE_PREFIX,
    MEMORY_FAILURE_PREFIX,
    OUTCOME_DISPUTED,
    TIMEOUT_FAILURE_PREFIX,
    UNVERIFIED_FAILURE_PREFIX,
    AcceptanceObservation,
    AcceptanceRequirement,
    AcceptanceRunResult,
    ProgrammaticAcceptance,
    assertion_summary,
    case_tally,
    failure_detail,
    is_resource_limit_failure,
    is_terminal_check_failure,
    observe_programmatic_acceptance,
    programmatic_acceptance_for_step,
    run_programmatic_acceptance,
)
from drydock.acceptance_contract import (
    GateResult,
    load_contract,
    run_gate,
)
from drydock.acceptance_env import read_staged_assets, repair_staged_asset_env
from drydock.acceptance_requirements import (
    authorization_for,
    discover_missing_requirement,
    is_automatic_test_requirement,
    record_requirement_decision,
    requirement_available,
    unavailable_requirement_detail,
)
from drydock.acceptance_status import (
    ERROR_VERDICT_CHANGED,
    OUTCOME_PASS,
    PREPASSED_STATUSES,
    STATUS_FLAKY,
    CriterionStatus,
    acceptance_history,
    classify_baseline,
    excluded_criteria,
    observe_empty_baseline,
    presatisfied,
    read_acceptance_status,
    record_baseline_status,
    record_status,
)
from drydock.acceptance_status import (
    prepassed_ids as recorded_prepassed_ids,
)
from drydock.build import (
    StepAssembly,
    StepFile,
    StepGroup,
    StepRoots,
    assemble_step,
    compact_stack_for,
    make_step_group,
    render_build_group_prompt_assembly,
    render_build_prompt_assembly,
    reusable_build_compact_sources,
    work_kind_of,
)
from drydock.build_decisions import (
    record_acceptance_env_decisions,
    record_build_decisions,
    record_derived_indexes,
    record_skipped_acceptance_decisions,
)
from drydock.build_environment import EnvMaterialization, materialize_env_file
from drydock.build_lineage import BuildLineage, node_record
from drydock.build_lineage import now as lineage_now
from drydock.build_plan import (
    FINISHED_STATES,
    AppliedSpecRecord,
    BuildPlan,
    PlanBlock,
    build_relevant_sha256,
    parse_build_plan,
    set_applied_specs,
    stale_applied_specs,
)
from drydock.build_snapshots import restore_last_good, take_snapshot
from drydock.build_state import AgentStore, database_owner, persistence_recovery
from drydock.config import (
    DEFAULT_REPAIR_ATTEMPTS,
    blueprint_dir_for,
    build_dir_for,
    get_llm_provider,
    get_sandbox_mem_limit_mb,
    max_consecutive_stalls,
)
from drydock.database_apply import DEFAULT_DSN, apply_schema, premature_artifacts
from drydock.database_changeset import effective_database, step_change_sets
from drydock.database_contract import (
    database_operation_fingerprints,
    derived_indexes,
    parse_database_contract,
    sqlite_schema_tables,
)
from drydock.database_emit import write_persistence_package
from drydock.decisions import load_decisions, render_commander_guidance
from drydock.dependency_gate import (
    DependencyGateResult,
    RegistryClient,
    canonicalize_package_name,
    check_python_dependency_manifests,
)
from drydock.errors import SpecificationError, clear_error_record, write_error_record
from drydock.llm import (
    ClaudePromptSession,
    format_token_summary,
    render_rate_limit_error_block,
    run_prompt,
)
from drydock.manifest_edit import batch_set_block_fields, optimize_build_blocks, reset_all_states
from drydock.metadata import set_build_state, set_sub_state, stamp_last
from drydock.model_config import calibration_notice
from drydock.override import (
    ACCEPTANCE_AUTHORIZATION,
    WaivedGate,
    dedupe_waivers,
    stamp_override,
)
from drydock.paths import get_repo_root, get_rigging_root, get_stack_dir
from drydock.prompt_assembly import PromptAssembly, part, section_heading_part
from drydock.prompts import load_prompt
from drydock.recovery_templates import EMPTY_SELECTION
from drydock.source_roles import (
    SourceRole,
    StagedAsset,
    parse_source_roles,
    stage_build_assets,
    verify_staged_assets,
)
from drydock.speckit import BuildPins, SpecKitDrift, build_pins
from drydock.target_environment import provision_uv_environment

BUILD_FAILURE_HINT = (
    "rerun drydock build to continue this step (repairs in place); "
    "add --reset to discard its work and rebuild from scratch"
)

UNGATED_FINDING_PREFIX = "UNVERIFIED: acceptance bypassed by --ungate"
#: A story whose criteria could not be graded because they cannot pass by construction. It is
#: deliberately not the ``--ungate`` prefix: that marker records an operator decision to release
#: Recorded on a block that finished with no governed command able to judge it. The work is
#: done; nothing with standing examined it. Printed rather than silently reading as verified.
UNGOVERNED_FINDING = (
    "ADVISORY: implemented, not verified — no governed acceptance command covers this story. "
    "Declare one in ACCEPTANCE.json to gate it."
)

#: Recorded on a block whose every criterion settled UNVERIFIED. The product may be correct and
#: the criteria broken, so it is not a failure; nothing measured it, so it is not verification.
UNEXAMINED_FINDING = (
    "ADVISORY: implemented, not verified — every criterion this story declared settled "
    "UNVERIFIED, so nothing was measured against the built code. Repair the criteria in "
    "the Blueprint and rebuild to obtain a verdict."
)

#: Recorded on a block whose criteria ran but none binds: each re-typed its expected value, so a
#: pass is as likely to be the criterion agreeing with itself as the product being right.
NON_BINDING_FINDING = (
    "ADVISORY: implemented, not verified — no criterion this story declared is binding; each "
    "re-typed its expected value instead of deriving it. Repair the criteria in the Blueprint "
    "to derive their expectations and rebuild to obtain a verdict."
)

#: Recorded on a block whose every passing binding criterion was already green before the block
#: built. A criterion that passes without the work proves nothing about the work.
PREPASSED_FINDING = (
    "ADVISORY: implemented, not verified — every binding criterion this story passed was "
    "already green before the story built, so none measured the work. Repair the criteria in "
    "the Blueprint to exercise this story and rebuild to obtain a verdict."
)


def _unverified_finding(
    own_checks: tuple[AcceptanceRunResult, ...], prepassed_ids: frozenset[str]
) -> str | None:
    """Return why a story's own criteria cannot verify it, or ``None`` when they can.

    A story verifies only on a binding criterion that passed and was not green before the build.
    The three findings name three different repairs, so they are kept apart.
    """
    if not own_checks:
        return None
    ran = tuple(check for check in own_checks if not check.skipped)
    if not ran:
        return UNEXAMINED_FINDING
    binding = tuple(check for check in ran if check.binding)
    if not binding:
        return NON_BINDING_FINDING
    if any(check.passed and check.check_id not in prepassed_ids for check in binding):
        return None
    if any(check.passed for check in binding):
        return PREPASSED_FINDING
    return UNEXAMINED_FINDING


def _settle_flaky(
    acceptance: tuple[AcceptanceRunResult, ...],
    checks: tuple[ProgrammaticAcceptance, ...],
    *,
    rerun: Callable[[tuple[ProgrammaticAcceptance, ...]], tuple[AcceptanceRunResult, ...]],
    tree_before: Mapping[str, object],
    snapshot: Callable[[], Mapping[str, object]],
) -> tuple[tuple[AcceptanceRunResult, ...], tuple[str, ...]]:
    """Rerun each binding FAIL once and settle the ones that disagree with themselves as FLAKY.

    FLAKY needs the build tree identical before the first run and after the rerun: a changed tree
    means the code moved, and the original FAIL stands. Suite-bound criteria are not rerun, since a
    staged runner can cost minutes and is rarely the flaky party. A FLAKY result settles as
    UNVERIFIED with a terminal prefix, so it is charged to nothing and never repaired.
    """
    check_by_id = {check.check_id: check for check in checks}
    candidates = tuple(
        check_by_id[result.check_id]
        for result in acceptance
        if not result.passed
        and not result.skipped
        and result.binding
        and result.check_id in check_by_id
        and not check_by_id[result.check_id].suite_bound
    )
    if not candidates:
        return acceptance, ()
    rerun_results = rerun(candidates)
    if snapshot() != tree_before:
        return acceptance, ()
    flaky = tuple(result.check_id for result in rerun_results if result.passed)
    if not flaky:
        return acceptance, ()
    settled = tuple(
        replace(
            result,
            passed=False,
            skipped=True,
            error=f"{FLAKY_FAILURE_PREFIX}: failed, then passed on an unchanged build tree",
        )
        if result.check_id in flaky
        else result
        for result in acceptance
    )
    return settled, flaky


def _run_valid_criteria(
    checks: tuple[ProgrammaticAcceptance, ...],
    excluded: Mapping[str, CriterionStatus],
    run: Callable[[tuple[ProgrammaticAcceptance, ...]], tuple[AcceptanceRunResult, ...]],
) -> tuple[AcceptanceRunResult, ...]:
    """Run the criteria that can measure the product; settle the rest UNVERIFIED unrun.

    An excluded criterion still appears in the results, in declaration order, so the story that
    owns it reports why nothing measured it rather than silently losing a criterion. A selected
    criterion the executor returned no result for settles UNVERIFIED as not executed: an absent
    result is never a pass, and a story whose criteria all vanished must not close verified.
    """
    selected = tuple(check for check in checks if check.check_id not in excluded)
    ran = {result.check_id: result for result in run(selected)} if selected else {}
    results: list[AcceptanceRunResult] = []
    for check in checks:
        entry = excluded.get(check.check_id)
        result = ran.get(check.check_id)
        if entry is None and result is not None:
            results.append(result)
            continue
        error = (
            f"{EXCLUDED_FAILURE_PREFIX}: {entry.status} {entry.error_code}".strip()
            if entry is not None
            else f"{UNVERIFIED_FAILURE_PREFIX}: not executed (no result returned)"
        )
        results.append(
            AcceptanceRunResult(
                check_id=check.check_id,
                source=check.source,
                intent=check.intent,
                intent_lines=check.intent_lines,
                passed=False,
                return_code=None,
                stdout="",
                stderr="",
                error=error,
                skipped=True,
                binding=check.binding,
            )
        )
    return tuple(results)


def _drives_repair(check: AcceptanceRunResult) -> bool:
    """True when an unmet criterion is evidence a repair pass can act on.

    A DISPUTED miss is withheld: feeding a possibly wrong expectation to the agent invites it to
    fit the product to the criterion, which is exactly what binding exists to prevent.
    """
    return not check.passed and check.outcome != OUTCOME_DISPUTED


def _ungoverned_finding(gate: GateResult | None) -> str | None:
    """Advisory for a block no governed command verified, or ``None`` when one passed."""
    return None if gate is not None and gate.passed else UNGOVERNED_FINDING


def _story_ids(block: PlanBlock) -> tuple[str, ...]:
    """Return the analyzed story ids a block delivers, for matching a governed stage gate."""
    covers = block.fields.get("covers", ())
    values = covers if isinstance(covers, tuple) else (covers,)
    return tuple(str(value) for value in values if value)


PROMPT_NAME = "build"
RunnerFn = Callable[..., object]
TextCallback = Callable[[str], None]


def _with_owning_story(defects, story_by_check):
    """Name the story that owns each defective criterion; the block's first story may not."""
    named = []
    for line in defects:
        identity = line.split(":", 1)[0]
        owner = story_by_check.get(identity)
        named.append(f"{line} [story {owner.block_id}]" if owner is not None else line)
    return tuple(named)


def _emit(on_text: TextCallback | None, message: str = "") -> None:
    if on_text is not None:
        on_text(message)


def _wall_time() -> str:
    return datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %Z")


def _clock() -> str:
    """Short wall-clock stamp for events inside a build block (the full date lives in the header)."""
    return datetime.now().astimezone().strftime("%H:%M:%S %Z")


_RULE_WIDTH = 72


def _block_header(name: str, block_id: str) -> str:
    """One separator line naming the block: ``──── Name [block-id] ─────…``."""
    label = f"──── {name} [{block_id}] "
    fill = max(0, _RULE_WIDTH - len(label))
    return label + "─" * fill


def _elapsed_text(seconds: float) -> str:
    seconds = max(0.0, seconds)
    if seconds < 1:
        return f"{seconds:.1f} seconds"
    total = int(seconds)
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    parts: list[str] = []
    if hours:
        parts.append(f"{hours} hour{'s' if hours != 1 else ''}")
    if minutes:
        parts.append(f"{minutes} minute{'s' if minutes != 1 else ''}")
    if secs or not parts:
        parts.append(f"{secs} second{'s' if secs != 1 else ''}")
    return " ".join(parts)


@dataclass(frozen=True)
class FileFingerprint:
    size: int
    digest: str


def _stale_compact_warnings(assemblies: Iterable[StepAssembly]) -> list[str]:
    """Return one warning per stale compact a step fell back from, in first-seen order."""
    seen: dict[str, StepFile] = {}
    for assembly in assemblies:
        for step_file in assembly.files:
            if step_file.stale_compact and step_file.stale_compact not in seen:
                seen[step_file.stale_compact] = step_file
    return [
        f"WARNING: {compact} is stale ({f.name} changed) — using full file; "
        f"run drydock rigging compact --include-file {f.source or f.name}"
        for compact, f in seen.items()
    ]


def _git_file_commit(path: Path) -> str:
    """Return the latest commit that touched ``path``, or ``-`` when unavailable."""
    try:
        root_result = subprocess.run(
            ["git", "-C", str(path.parent), "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
        )
        if root_result.returncode != 0:
            return "-"
        root = Path(root_result.stdout.strip())
        rel = path.relative_to(root)
        log_result = subprocess.run(
            ["git", "-C", str(root), "log", "-n", "1", "--format=%H", "--", str(rel)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
        )
        if log_result.returncode == 0 and log_result.stdout.strip():
            return log_result.stdout.strip()
    except (OSError, ValueError, subprocess.TimeoutExpired):
        pass
    return "-"


@dataclass(frozen=True)
class BuildStepResult:
    block_id: str
    name: str
    block_type: str
    status: str  # built | implemented | failed | dry-run
    state: str  # resulting manifest block state
    story_points: int
    # The build unit may be a feature/block containing one or more stories. Keep the
    # container provenance on each emitted story result so terminal diagnostics can name
    # both identities without parsing the evidence prose.
    container_block_id: str | None = None
    container_name: str | None = None
    execution_id: str | None = None
    evidence_path: Path | None = None
    error: str | None = None
    failure_detail: str = ""
    recovery: str = ""
    written_files: tuple[str, ...] = ()
    pre_acceptance: tuple[AcceptanceObservation, ...] = ()
    acceptance: tuple[AcceptanceRunResult, ...] = ()
    owned_pre_acceptance: tuple[AcceptanceObservation, ...] = ()
    owned_acceptance: tuple[AcceptanceRunResult, ...] = ()
    agent_summary: str = ""
    agent_blockers: str = ""
    reported_defective_acceptance: tuple[str, ...] = ()
    prompt: str | None = None
    # Why the repair loop stopped short of its budget, and what it spent. Without these the
    # failure report shows a run that ended at call 2 of 4 and no reason for the shortfall.
    stop_reason: str = ""
    calls_used: int = 0
    calls_budget: int = 0
    # Wall time of the whole build unit (every call and acceptance run); ``None`` in dry runs.
    elapsed_seconds: float | None = None


@dataclass(frozen=True)
class BuildResult:
    target: str
    build_dir: Path
    steps: list[BuildStepResult]
    readme_path: Path | None = None
    dry_run: bool = False
    env_result: EnvMaterialization | None = None
    waivers: tuple[WaivedGate, ...] = ()
    # Work the Manifest still owes that this run could not advance: blocked, or pending behind an
    # unverified dependency. A build that ends with such work has stalled, not succeeded.
    stalled_blocks: tuple[str, ...] = ()

    def built(self) -> list[BuildStepResult]:
        return [s for s in self.steps if s.status in ("built", "implemented")]

    def failed(self) -> list[BuildStepResult]:
        return [s for s in self.steps if s.status == "failed"]

    def stalled(self) -> bool:
        """True when the run finished with work outstanding that it could not advance.

        A build that parks every remaining story on a question, or that finds nothing buildable
        while the Manifest is unfinished, used to exit 0 — indistinguishable from a completed
        Target. That silence is the failure mode this reports.
        """
        return bool(self.stalled_blocks) and not self.built()

    def exit_code(self) -> int:
        if self.dry_run:
            return 0
        return 1 if self.failed() or self.stalled() else 0


@dataclass(frozen=True)
class BuildUnit:
    block_id: str
    name: str
    block_type: str
    steps: tuple[PlanBlock, ...]
    already_verified: tuple[PlanBlock, ...] = ()

    @property
    def is_group(self) -> bool:
        return self.block_type in {"feature", "block"}

    @property
    def has_manifest_container(self) -> bool:
        return self.block_type == "feature"

    @property
    def resume(self) -> bool:
        """True when a selected step is being continued in place from a prior failure.

        A ``closed/failed`` step keeps its partial work in the build directory; the
        build resumes it — re-running acceptance live and seeding the first pass with
        the failure — rather than restarting from a clean prompt.
        """
        return any(step.state == "closed/failed" for step in self.steps)


def _rel(path: Path, base: Path) -> str:
    try:
        return str(path.relative_to(base))
    except ValueError:
        return str(path)


def _has_child_acs(blocks: tuple[PlanBlock, ...], block_id: str) -> bool:
    return any(b.block_type == "ac" and b.parent == block_id for b in blocks)


def _child_ac_ids(blocks: tuple[PlanBlock, ...], block_id: str) -> tuple[str, ...]:
    return tuple(b.block_id for b in blocks if b.block_type == "ac" and b.parent == block_id)


def _ungate_acceptance_plan(plan: BuildPlan) -> tuple[BuildPlan, int]:
    """Return a plan with acceptance-only failures explicitly marked unverified.

    ``--ungate`` is deliberately narrower than resetting failed work: it releases only stories
    whose persisted finding says programmatic acceptance failed, and it never releases provider,
    dependency, environment, or agent execution failures.
    """
    blocks = list(plan.blocks)
    changed = 0
    marker = UNGATED_FINDING_PREFIX

    for story in tuple(blocks):
        if story.block_type not in {"story", "spike"} or story.state != "closed/failed":
            continue
        finding = str(story.fields.get("finding", ""))
        if not finding.lower().startswith("programmatic acceptance failed"):
            continue
        for index, block in enumerate(blocks):
            if block.block_id == story.block_id:
                fields = dict(block.fields)
                fields["finding"] = marker
                blocks[index] = replace(block, state="closed/verified", fields=fields)
                changed += 1

    return replace(plan, blocks=tuple(blocks)), changed


def _ungate_acceptance_failures(manifest_path: Path) -> int:
    """Persist the explicit ``--ungate`` transition and return changed node count."""
    plan, changed = _ungate_acceptance_plan(parse_build_plan(manifest_path))
    if not changed:
        return 0
    original = parse_build_plan(manifest_path).by_id()
    updates: dict[str, dict[str, str | None]] = {}
    for block in plan.blocks:
        before = original.get(block.block_id)
        if before is None or before.state == block.state and before.fields == block.fields:
            continue
        updates[block.block_id] = {"state": block.state, "finding": block.fields.get("finding")}
    batch_set_block_fields(manifest_path, updates)
    return changed


# A step is a selection candidate when it is unbuilt (``pending``) or when it failed a
# prior pass (``closed/failed``). A failed step is resumed in place: continue is the
# default, and the reset path (``--reset``, optionally with ``--step``/``--story``) flips a
# block back to ``pending`` before selection, so a reset block is selected as a fresh build.
SELECTABLE_STATES = frozenset({"pending", "closed/failed"})


def _is_buildable(block: PlanBlock, by_id: dict[str, PlanBlock]) -> bool:
    def verified(block_id: str) -> bool:
        dependency = by_id.get(block_id)
        return dependency is not None and dependency.state in FINISHED_STATES

    return block.state in SELECTABLE_STATES and all(verified(dep) for dep in block.depends)


def _block_label(block: PlanBlock) -> str:
    return f"{block.name} [{block.block_id}]"


def _dependency_labels(dependencies: tuple[str, ...], by_id: dict[str, PlanBlock]) -> str:
    labels: list[str] = []
    for dep in dependencies:
        block = by_id.get(dep)
        labels.append(_block_label(block) if block is not None else dep)
    return ", ".join(labels)


def _blocked_options(
    dependencies: tuple[str, ...], by_id: dict[str, PlanBlock], target: str
) -> str:
    known_dependencies = [dep for dep in dict.fromkeys(dependencies) if dep in by_id]
    if not known_dependencies:
        return (
            "\nOptions:"
            f"\n  - Review in QuarterDeck: drydock run quarterdeck {target}"
            f"\n  - Inspect build state: drydock build status {target}"
        )
    first = known_dependencies[0]
    return (
        "\nOptions:"
        f"\n  - Review and normalize in QuarterDeck: drydock run quarterdeck {target}"
        f"\n  - Story Retry: drydock build {target} --step {first}"
        f"\n  - Inspect build state: drydock build status {target}"
    )


def _blocked_dependency_details(dependencies: tuple[str, ...], by_id: dict[str, PlanBlock]) -> str:
    lines: list[str] = []
    fatal_blocks: list[str] = []
    for dep in dict.fromkeys(dependencies):
        block = by_id.get(dep)
        if block is None:
            lines.append(f"  - {dep}: missing from MANIFEST.md")
            continue
        detail = f"  - {_block_label(block)}: state={block.state}"
        finding = block.fields.get("finding", "").strip()
        if finding:
            detail += f"; finding={finding}"
            if "rate limit" in finding.lower() or "session limit" in finding.lower():
                fatal_blocks.append(render_rate_limit_error_block(error=finding))
        lines.append(detail)
    if not lines:
        return ""
    block_text = "\nBlocking dependency status:\n" + "\n".join(lines)
    if fatal_blocks:
        block_text += "\n\n" + "\n\n".join(fatal_blocks)
    return block_text


def _verified_dependency(block_id: str, by_id: dict[str, PlanBlock]) -> bool:
    dependency = by_id.get(block_id)
    return dependency is not None and dependency.state in FINISHED_STATES


def _external_unverified_dependencies(
    feature: PlanBlock,
    pending: tuple[PlanBlock, ...],
    executable: tuple[PlanBlock, ...],
    by_id: dict[str, PlanBlock],
) -> tuple[str, ...]:
    """Return dependencies outside this block that are not yet verified.

    Dependencies between children of the same block are internal sequencing for
    the build agent. They do not split the block or make it unbuildable.
    """
    internal_ids = {child.block_id for child in executable}
    dependency_ids: list[str] = []
    dependency_ids.extend(dep for dep in feature.depends if dep not in internal_ids)
    for child in pending:
        dependency_ids.extend(dep for dep in child.depends if dep not in internal_ids)
    return tuple(
        dict.fromkeys(dep for dep in dependency_ids if not _verified_dependency(dep, by_id))
    )


def _first_pending_work_run(pending: tuple[PlanBlock, ...]) -> tuple[PlanBlock, ...]:
    """Return the first contiguous run of pending steps with the same work kind."""
    if not pending:
        return ()
    first_kind = work_kind_of(pending[0])
    run: list[PlanBlock] = []
    for child in pending:
        if work_kind_of(child) != first_kind:
            break
        run.append(child)
    return tuple(run)


def _feature_build_unit(plan: BuildPlan, feature: PlanBlock) -> BuildUnit | None:
    by_id = plan.by_id()
    executable = tuple(
        child for child in plan.children(feature.block_id) if child.block_type in {"story", "spike"}
    )
    if not executable:
        return None
    already_verified = tuple(child for child in executable if child.state in FINISHED_STATES)
    pending = tuple(child for child in executable if child.state in SELECTABLE_STATES)
    if not pending:
        return None
    pending = _first_pending_work_run(pending)
    if _external_unverified_dependencies(feature, pending, pending, by_id):
        return None
    return BuildUnit(
        block_id=feature.block_id,
        name=feature.name,
        block_type="feature",
        steps=pending,
        already_verified=already_verified,
    )


def _computed_block_label(number: int, steps: tuple[PlanBlock, ...]) -> str:
    story_type = steps[0].story_type.title() if steps else "Stories"
    return f"Block {number} · {story_type}"


def _computed_block_parts(
    plan: BuildPlan, number: int
) -> tuple[tuple[PlanBlock, ...], tuple[PlanBlock, ...], tuple[str, ...]]:
    by_id = plan.by_id()
    executable = next((steps for group, steps in plan.computed_groups() if group == number), ())
    pending = tuple(block for block in executable if block.state in SELECTABLE_STATES)
    verified = tuple(block for block in executable if block.state in FINISHED_STATES)
    available = {block.block_id for block in (*pending, *verified)}
    blockers = tuple(
        dict.fromkeys(
            dep
            for block in pending
            for dep in block.depends
            if dep not in available and not _verified_dependency(dep, by_id)
        )
    )
    return pending, verified, blockers


def _computed_build_unit(plan: BuildPlan, number: int) -> BuildUnit | None:
    pending, verified, blockers = _computed_block_parts(plan, number)
    if not pending or blockers:
        return None
    all_steps = next(steps for group, steps in plan.computed_groups() if group == number)
    return BuildUnit(
        block_id=f"block-{number}",
        name=_computed_block_label(number, all_steps),
        block_type="block",
        steps=pending,
        already_verified=verified,
    )


def _blocked_computed_block_message(plan: BuildPlan, number: int, target: str) -> str:
    pending, _, blockers = _computed_block_parts(plan, number)
    by_id = plan.by_id()
    label = f"Block {number}"
    if blockers:
        return (
            f"Build block {label} is blocked by unverified external dependencies: "
            + _dependency_labels(blockers, by_id)
            + _blocked_dependency_details(blockers, by_id)
            + _blocked_options(blockers, by_id, target)
        )
    states = ", ".join(f"{block.block_id}={block.state}" for block in pending) or "no pending work"
    return f"Build block {label} is not buildable; {states}"


def _blocked_block_message(plan: BuildPlan, feature: PlanBlock, target: str) -> str:
    by_id = plan.by_id()
    executable = tuple(
        child for child in plan.children(feature.block_id) if child.block_type in {"story", "spike"}
    )
    pending = tuple(child for child in executable if child.state in SELECTABLE_STATES)
    pending = _first_pending_work_run(pending)
    blockers = _external_unverified_dependencies(feature, pending, pending, by_id)
    if blockers:
        return (
            f"Build block {_block_label(feature)} is blocked by unverified external dependencies: "
            + _dependency_labels(blockers, by_id)
            + _blocked_dependency_details(blockers, by_id)
            + _blocked_options(blockers, by_id, target)
        )
    return (
        f"{_block_label(feature)} is not buildable; state={feature.state!r}, "
        "dependencies must be closed/verified"
    )


def _containing_feature(block: PlanBlock, by_id: dict[str, PlanBlock]) -> PlanBlock | None:
    if not block.parent:
        return None
    parent = by_id.get(block.parent)
    if parent is None or parent.block_type != "feature":
        return None
    return parent


def _resolve_step_selector(plan: BuildPlan, selector: str) -> str:
    """Resolve a ``--step`` token to a canonical block id.

    Accepts the block id exactly, the block id case-insensitively, or the block
    display name case-insensitively, matched against feature/story/spike blocks.
    On no match, raises with the valid selectors so the operator can retry.
    """
    by_id = plan.by_id()
    if selector in by_id:
        return selector
    lowered = selector.strip().lower()
    if plan.uses_computed_blocks:
        computed_ids = {f"block-{number}" for number, _ in plan.computed_groups()}
        if lowered in computed_ids:
            return lowered
        computed_names = {
            _computed_block_label(number, steps).lower(): f"block-{number}"
            for number, steps in plan.computed_groups()
        }
        if lowered in computed_names:
            return computed_names[lowered]
    selectable = [b for b in plan.blocks if b.block_type in {"feature", "story", "spike"}]
    for block in selectable:
        if block.block_id.lower() == lowered:
            return block.block_id
    name_matches = [b for b in selectable if b.name.strip().lower() == lowered]
    if len(name_matches) == 1:
        return name_matches[0].block_id
    if len(name_matches) > 1:
        ids = ", ".join(b.block_id for b in name_matches)
        raise SpecificationError(
            f"--step {selector!r} matches multiple blocks by name; use an id: {ids}"
        )
    valid = ", ".join(b.block_id for b in selectable) or "(none)"
    raise SpecificationError(
        f"Build step {selector!r} not found in MANIFEST.md.\n  Valid --step ids: {valid}"
    )


def _select_build_unit(
    plan: BuildPlan, step_id: str | None, target: str, story_id: str | None = None
) -> BuildUnit | None:
    by_id = plan.by_id()
    if story_id is not None:
        # Single-story selection: build exactly this story/spike, even when it sits inside a
        # feature. This deliberately bypasses feature-group promotion so the operator can
        # rebuild one story alone; buildability (verified dependencies) is still enforced.
        block = by_id.get(story_id)
        if block is None:
            raise SpecificationError(f"Build step {story_id!r} not found in MANIFEST.md")
        if block.block_type not in {"story", "spike"} or not _is_buildable(block, by_id):
            raise SpecificationError(
                f"{_block_label(block)} is not buildable; state={block.state!r}, "
                "dependencies must be closed/verified"
            )
        return BuildUnit(
            block_id=block.block_id,
            name=block.name,
            block_type=block.block_type,
            steps=(block,),
        )
    if step_id is not None:
        if plan.uses_computed_blocks:
            if step_id.startswith("block-") and step_id.removeprefix("block-").isdigit():
                number = int(step_id.removeprefix("block-"))
            else:
                selected = by_id.get(step_id)
                if selected is None or selected.computed_block is None:
                    raise SpecificationError(f"Build step {step_id!r} not found in MANIFEST.md")
                number = selected.computed_block
            unit = _computed_build_unit(plan, number)
            if unit is None:
                raise SpecificationError(_blocked_computed_block_message(plan, number, target))
            return unit
        block = by_id.get(step_id)
        if block is None:
            raise SpecificationError(f"Build step {step_id!r} not found in MANIFEST.md")
        if block.block_type == "feature":
            unit = _feature_build_unit(plan, block)
            if unit is None:
                raise SpecificationError(_blocked_block_message(plan, block, target))
            return unit
        parent = _containing_feature(block, by_id)
        if parent is not None:
            unit = _feature_build_unit(plan, parent)
            if unit is None:
                raise SpecificationError(_blocked_block_message(plan, parent, target))
            return unit
        if block.block_type not in {"story", "spike"} or not _is_buildable(block, by_id):
            raise SpecificationError(
                f"{_block_label(block)} is not buildable; state={block.state!r}, "
                "dependencies must be closed/verified"
            )
        return BuildUnit(
            block_id=block.block_id,
            name=block.name,
            block_type=block.block_type,
            steps=(block,),
        )

    if plan.uses_computed_blocks:
        for number, executable in plan.computed_groups():
            if not any(block.state in SELECTABLE_STATES for block in executable):
                continue
            unit = _computed_build_unit(plan, number)
            if unit is None:
                raise SpecificationError(_blocked_computed_block_message(plan, number, target))
            return unit
        return None

    for block in plan.blocks:
        if block.block_type == "feature":
            unit = _feature_build_unit(plan, block)
            if unit is not None:
                return unit
            if any(
                child.block_type in {"story", "spike"} and child.state in SELECTABLE_STATES
                for child in plan.children(block.block_id)
            ):
                raise SpecificationError(_blocked_block_message(plan, block, target))
        if (
            block.block_type in {"story", "spike"}
            and _containing_feature(block, by_id) is None
            and block.state in SELECTABLE_STATES
        ):
            if not _is_buildable(block, by_id):
                raise SpecificationError(
                    f"Build block {_block_label(block)} is blocked by unverified external dependencies: "
                    + _dependency_labels(block.depends, by_id)
                    + _blocked_dependency_details(block.depends, by_id)
                    + _blocked_options(block.depends, by_id, target)
                )
            return BuildUnit(
                block_id=block.block_id,
                name=block.name,
                block_type=block.block_type,
                steps=(block,),
            )
    return None


# Transient or generated paths that are not build output. They are excluded from the
# change-detection snapshot so bytecode caches, tool caches, and version-control metadata
# never register as "files changed" or pollute the build's file delta.
_SNAPSHOT_IGNORE_DIRS = frozenset({
    ".git",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".hypothesis",
    ".tox",
    ".venv",
    "node_modules",
})
_SNAPSHOT_IGNORE_SUFFIXES = (".pyc", ".pyo")


def _snapshot_store(
    build_dir: Path, target_dir: Path, step_id: str, on_text: TextCallback | None
) -> None:
    """Snapshot the store the step landed on, before its acceptance runs."""
    taken = take_snapshot(build_dir, target_dir, step_id)
    if taken.ok and taken.path is not None:
        _emit(on_text, f"state: store snapshot {taken.path.name}")
    elif taken.detail:
        # No snapshot means a retry restores the previous one; acceptance still decides.
        _emit(on_text, f"warning: {taken.detail}")


def _is_ignored_snapshot_path(rel: Path) -> bool:
    """True for transient/generated paths that are not tracked build output."""
    if any(part in _SNAPSHOT_IGNORE_DIRS for part in rel.parts):
        return True
    return rel.suffix in _SNAPSHOT_IGNORE_SUFFIXES


def _snapshot_files(root: Path) -> dict[str, FileFingerprint]:
    """Return a stable fingerprint map for regular files under ``root``.

    Transient and generated paths (``__pycache__``, ``*.pyc``, tool caches, ``.git``) are
    excluded so they never register as build output.
    """
    snapshots: dict[str, FileFingerprint] = {}
    if not root.is_dir():
        return snapshots
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(root)
        if _is_ignored_snapshot_path(rel):
            continue
        data = path.read_bytes()
        snapshots[str(rel)] = FileFingerprint(size=len(data), digest=sha256(data).hexdigest())
    return snapshots


def _written_files(
    before: dict[str, FileFingerprint],
    after: dict[str, FileFingerprint],
) -> tuple[str, ...]:
    """Return created, modified, or deleted files under the build directory."""
    changed: list[str] = []
    for rel, fp in after.items():
        if before.get(rel) != fp:
            changed.append(rel)
    changed.extend(rel for rel in before if rel not in after)
    return tuple(changed)


def _source_roles(target_dir: Path) -> dict[str, SourceRole]:
    """Read the Analysis source-role table. No analysis means no declared assets to stage."""
    analysis = target_dir / "ANALYSIS.md"
    if not analysis.is_file():
        return {}
    return parse_source_roles(analysis.read_text(encoding="utf-8"))


def _file_sha256(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


def _blueprint_spec_files(
    assembly: StepAssembly, blueprint_dir: Path
) -> tuple[tuple[str, Path], ...]:
    """Return Blueprint files from implements/context for applied-spec tracking."""
    files: list[tuple[str, Path]] = []
    seen: set[str] = set()
    for step_file in assembly.files:
        if step_file.missing or step_file.source is None:
            continue
        if step_file.role not in {"implements", "context"}:
            continue
        try:
            rel = str(step_file.source.relative_to(blueprint_dir))
        except ValueError:
            continue
        if rel not in seen:
            files.append((rel, step_file.source))
            seen.add(rel)
    return tuple(files)


def _stale_applied_specs(plan_path: Path, blueprint_dir: Path) -> tuple[str, ...]:
    plan = parse_build_plan(plan_path)
    details: list[str] = []
    for spec in stale_applied_specs(plan, blueprint_dir):
        if spec.reason == "missing":
            details.append(
                f"{spec.rel_path}: missing (applied_by={spec.record.applied_by}, "
                f"recorded_commit={spec.record.commit})"
            )
            continue
        current_commit = _git_file_commit(blueprint_dir / spec.rel_path)
        details.append(
            f"{spec.rel_path}: recorded_commit={spec.record.commit}, "
            f"current_commit={current_commit}, "
            f"recorded_sha256={spec.record.sha256[:12]}, "
            f"current_sha256={spec.current_sha256[:12]}"
        )
    return tuple(details)


def _ensure_applied_specs_current(plan_path: Path, blueprint_dir: Path) -> None:
    """Block a build until ``drydock refit`` reconciles every applied Blueprint change.

    Build must never choose an invalidation scope or execute against an unapplied source. Refit
    owns that decision: it resets the affected Manifest frontier and removes stale provenance.
    """
    plan = parse_build_plan(plan_path)
    stale = stale_applied_specs(plan, blueprint_dir)
    if not stale:
        return
    lines = ["Build blocked: previously applied Blueprint specifications changed or are missing."]
    lines.extend(f"  - {detail}" for detail in _stale_applied_specs(plan_path, blueprint_dir))
    lines.extend(("Run:", f"  drydock refit {plan.project}"))
    raise SpecificationError("\n".join(lines))


_RESULT_RE = re.compile(r"RESULT:\s*(SUCCESS|FAILURE|FAIL|ERROR)", re.IGNORECASE)


def _reported_result(summary: str) -> str | None:
    """Return the agent's self-reported RESULT token, or ``None`` if absent.

    The report contract asks the agent to end with ``RESULT: SUCCESS|FAILURE``. Streaming can
    concatenate output without line breaks, so the token is matched anywhere in the text, not
    only at the start of a line. A missing token is not treated as failure — the observed file
    delta and programmatic acceptance are the authority for whether a step succeeded.
    """
    match = _RESULT_RE.search(summary)
    if not match:
        return None
    return "FAILURE" if match.group(1).upper() in {"FAILURE", "FAIL", "ERROR"} else "SUCCESS"


# Signatures that classify a build failure so a rerun is informed rather than opaque.
# The execution-environment signatures name the specific codex sandbox breakage
# (missing ``codex-linux-sandbox`` helper invoked via ``bwrap``) so it self-identifies
# if it ever recurs, instead of collapsing to "no build files written".
_SANDBOX_SIGNATURES = (
    "codex-linux-sandbox",
    "bwrap: execvp",
    "execvp codex",
    "landlock",
    "seccomp",
    "sandbox denied",
    "failed to spawn sandbox",
)
_SECURITY_POLICY_SIGNATURES = (
    "not inside a trusted directory",
    "--skip-git-repo-check was not specified",
    "unsafe repository",
)
_TOKEN_SIGNATURES = (
    "context length",
    "maximum context",
    "context window",
    "token limit",
    "prompt is too long",
    "too many tokens",
    "exceeds the maximum",
    "context_length_exceeded",
)

_FAILURE_SUMMARY_RE = re.compile(r"^\s*FAILURE_SUMMARY:\s*(.+)$", re.IGNORECASE | re.MULTILINE)
_FAILURE_DETAIL_RE = re.compile(
    r"^\s*FAILURE_DETAIL:\s*(.+)", re.IGNORECASE | re.MULTILINE | re.DOTALL
)
_REUSABLE_COMPACT_RE = re.compile(
    r'<reusable-compact\s+filename="(?P<filename>[^"]+)">\s*'
    r"(?P<body>.*?)\s*</reusable-compact>",
    re.IGNORECASE | re.DOTALL,
)
_BUILD_REPORT_SECTION_RE = re.compile(
    r"^\s*(?P<name>SUMMARY|BLOCKERS):\s*\n?(?P<body>.*?)"
    r"(?=^\s*(?:RESULT|FILES CHANGED|SUMMARY|BLOCKERS|FAILURE_SUMMARY|FAILURE_DETAIL):|^\s*<(?:blueprint-decisions|reusable-compact)\b|\Z)",
    re.IGNORECASE | re.MULTILINE | re.DOTALL,
)

# Category prefix for a build agent's own declared failure. Such a self-report is advisory:
# when the agent still wrote files, the deterministic acceptance gate is the authority.
_AGENT_REPORTED_PREFIX = "agent-reported failure"
# Category for a step whose observed file delta is empty. Like the self-report above it is
# advisory whenever the block carries acceptance criteria: an empty delta is a statement about
# the agent's work, not about the environment, and a step that rewrites a correct file with
# identical bytes produces one.
_NO_FILES_WRITTEN = "no build files written"


def _parse_agent_failure(summary: str) -> tuple[str, str]:
    """Extract the agent's structured ``FAILURE_SUMMARY`` / ``FAILURE_DETAIL`` report."""
    summary_match = _FAILURE_SUMMARY_RE.search(summary)
    detail_match = _FAILURE_DETAIL_RE.search(summary)
    agent_summary = summary_match.group(1).strip() if summary_match else ""
    agent_detail = detail_match.group(1).strip() if detail_match else ""
    return agent_summary, agent_detail


def _parse_build_report(summary: str) -> tuple[str, str]:
    """Return the build agent's human summary and blockers for terminal reporting."""
    sections = {
        match.group("name").upper(): " ".join(match.group("body").strip().split())
        for match in _BUILD_REPORT_SECTION_RE.finditer(summary)
    }
    return sections.get("SUMMARY", ""), sections.get("BLOCKERS", "")


def _persist_reusable_compacts(
    summary: str,
    sources: tuple[Path, ...],
    *,
    blueprint_dir: Path,
    today: str,
) -> tuple[str, ...]:
    """Persist valid same-response compacts requested for later build blocks.

    Compact payloads are advisory: malformed, unexpected, duplicate, and no-surface
    payloads are ignored so they can never alter the build outcome.
    """
    allowed = {source.name: source for source in sources}
    written: list[str] = []
    seen: set[str] = set()
    for match in _REUSABLE_COMPACT_RE.finditer(summary):
        filename = match.group("filename").strip()
        body = match.group("body").strip()
        source = allowed.get(filename)
        if source is None or filename in seen or not body or body.startswith("COMPACT_ERROR:"):
            continue
        seen.add(filename)
        compact = source.with_name(f"{source.stem}_compact.md")
        if compact.is_file():
            continue
        digest = sha256(source.read_bytes()).hexdigest()
        provenance = (
            f"<!-- Compacted from {source.relative_to(blueprint_dir).as_posix()} sha256={digest} "
            f"on {today} by drydock build agent -->"
        )
        compact.write_text(f"{provenance}\n\n{body}\n", encoding="utf-8", newline="\n")
        written.append(compact.name)
    return tuple(written)


def _result_provider_error(result: object) -> str | None:
    """Return the provider-level error persisted on the execution record, if any."""
    record = getattr(result, "record", None)
    if isinstance(record, Mapping):
        res = record.get("result")
        if isinstance(res, Mapping) and res.get("error"):
            return str(res["error"]).strip()
    return None


def _classify_failure(
    summary: str,
    *,
    ok: bool,
    wrote_files: tuple[str, ...],
    stderr: str = "",
    provider_error: str | None = None,
) -> tuple[str, str] | None:
    """Classify a build step's failure, or return ``None`` when it succeeded.

    Returns ``(category, detail)``: a concise category for the manifest ``finding:`` and a
    fuller detail for the evidence ``## Failure`` section. Signature matching runs before the
    coarse pass/fail authority so a run that exits cleanly but could not execute any command
    (e.g. a missing OS sandbox helper) names the real cause instead of "no build files written".
    """
    text = summary or ""
    haystack = "\n".join(part for part in (text, stderr, provider_error or "") if part).lower()

    if provider_error:
        low = provider_error.lower()
        if "rate limit" in low:
            return "provider rate limit", provider_error
        if "timed out" in low:
            return "execution timed out", provider_error
        if "provider error" in low or "api" in low:
            return "provider error", provider_error

    if any(sig in haystack for sig in _SANDBOX_SIGNATURES):
        detail = (
            "The build agent could not execute commands in this environment: the codex OS "
            "sandbox helper (codex-linux-sandbox) is unavailable. Set codex_sandbox to "
            "'danger-full-access' (runs in the invoking shell) or install the helper, then rerun."
        )
        return "execution environment unavailable", detail

    if any(sig in haystack for sig in _SECURITY_POLICY_SIGNATURES):
        detail = (
            "Codex rejected the Drydock-selected working directory before agent execution "
            "because its repository security policy was not satisfied. Correct the local Codex "
            "execution configuration, then rerun; another build attempt cannot change this "
            "condition."
        )
        return "execution security policy blocked", detail

    if any(sig in haystack for sig in _TOKEN_SIGNATURES):
        detail = (
            "The model reported a context or token limit. Reduce the step's stacked context "
            "(split the block or compact its sources), then rerun."
        )
        return "context/token limit", detail

    if not ok:
        detail = stderr.strip() or provider_error or "The provider process exited non-zero."
        return "LLM execution failed", detail

    if not text.strip():
        return "empty output", "The build agent returned no output."

    if _reported_result(text) == "FAILURE":
        agent_summary, agent_detail = _parse_agent_failure(text)
        interruption = "keyboardinterrupt" in haystack or "interrupted" in haystack
        if interruption:
            detail = (
                "A target verification command was interrupted inside the build-agent session. "
                "The build agent stopped that command itself; Drydock does not own or time out "
                "commands the agent runs. Identify the interrupted command in the execution "
                "evidence before rerunning: a verification that outgrows its step is usually "
                "scoped too broadly for the story, not hung. "
                + (agent_detail or agent_summary or "Inspect execution evidence for the command.")
            )
            return INTERRUPTED_VERIFICATION_PREFIX, detail
        category = (
            f"{_AGENT_REPORTED_PREFIX}: {agent_summary}"
            if agent_summary
            else _AGENT_REPORTED_PREFIX
        )
        detail = agent_detail or agent_summary or text.strip()
        return category, detail

    if not wrote_files:
        return _NO_FILES_WRITTEN, "The build agent completed but changed no files."

    return None


def _resource_verdict(result: AcceptanceRunResult) -> bool:
    """True when a check failed by exhausting memory or time, not by missing an expectation."""
    error = result.error or ""
    return error.startswith((MEMORY_FAILURE_PREFIX, TIMEOUT_FAILURE_PREFIX))


def _malformed_verdict(result: AcceptanceRunResult | AcceptanceObservation) -> bool:
    """True when a check failed inside its own snippet rather than in the code under test."""
    return (result.error or "").startswith(MALFORMED_FAILURE_PREFIX)


def _assertion_summary(result: AcceptanceRunResult) -> str:
    """The concrete reason a programmatic check failed, in one line."""
    return assertion_summary(
        result.stderr,
        result.error,
        override=str(result.error) if _resource_verdict(result) else None,
    )


def _render_ac_failure_chain(
    unit: BuildUnit,
    failed: tuple[AcceptanceRunResult, ...],
    story_by_check: dict[str, PlanBlock],
) -> str:
    """Render a Block → Story → AC failure chain naming the story that missed its own DoD.

    The build unit is one step, but every acceptance check maps back to the story whose spec
    declared it, so the report attributes each failure to the story that owns it and states the
    concrete assertion that failed.
    """
    by_story: dict[str, list[AcceptanceRunResult]] = {}
    order: list[str] = []
    for result in failed:
        story = story_by_check.get(result.check_id)
        key = story.block_id if story is not None else "?"
        if key not in by_story:
            by_story[key] = []
            order.append(key)
        by_story[key].append(result)

    lines = [f'Block "{unit.name}" [{unit.block_id}] failed its acceptance criteria.']
    for key in order:
        story = next(
            (s for r in by_story[key] if (s := story_by_check.get(r.check_id)) is not None), None
        )
        label = f'"{story.name}" [{story.block_id}]' if story is not None else "(unattributed)"
        lines.append(f"  Story {label} does not meet its own acceptance criteria:")
        for result in by_story[key]:
            intent = result.intent.strip() or result.check_id
            lines.append(f"    - AC {result.check_id} — {intent}")
            # The assertion alone does not say why it failed. The check prints what it captured
            # before asserting, so the runner's own account of the run is already in stdout —
            # carry its tail into the report rather than making the reader open the evidence file.
            lines.extend(
                failure_detail(
                    stderr=result.stderr,
                    stdout=result.stdout,
                    return_code=result.return_code,
                    error=result.error,
                    override=str(result.error) if _resource_verdict(result) else None,
                    indent="        ",
                )
            )
    return "\n".join(lines)


def _build_outcome(
    summary: str,
    *,
    ok: bool,
    wrote_files: tuple[str, ...],
    stderr: str = "",
    provider_error: str | None = None,
) -> tuple[str, str, str | None, str]:
    """Map provider result + observed file delta + optional self-report to an outcome.

    Returns ``(state, status, error, detail)``. ``error`` is the classified category carried
    onto the manifest ``finding:``; ``detail`` is the fuller explanation written to the evidence
    ``## Failure`` section. A missing or unparsable report does not fail the step: the filesystem
    delta already records what changed, and programmatic acceptance is the real gate.
    """
    classified = _classify_failure(
        summary, ok=ok, wrote_files=wrote_files, stderr=stderr, provider_error=provider_error
    )
    if classified is None:
        return "", "", None, ""
    category, detail = classified
    return "closed/failed", "failed", category, detail


def _dependency_gate_failure(result: DependencyGateResult) -> tuple[str, str]:
    summary = f"dependency legitimacy gate failed: {len(result.issues)} issue(s)"
    lines = [
        "Changed Python dependency manifests introduced unverified package names.",
        "Blocked packages:",
    ]
    for issue in result.issues:
        detail = (
            f"- {issue.package_name} [{issue.verdict}] in {issue.source_file}; "
            f"registry={issue.registry_url}"
        )
        if issue.first_published_at is not None and issue.age_days is not None:
            detail += (
                f"; first_published={issue.first_published_at.date().isoformat()}; "
                f"age_days={issue.age_days}"
            )
        detail += f"; detail={issue.detail}"
        lines.append(detail)
    return summary, "\n".join(lines)


def _clip(text: str, limit: int = 240) -> str:
    """Collapse whitespace to a single line and truncate to ``limit`` characters."""
    collapsed = " ".join(text.split())
    return collapsed if len(collapsed) <= limit else collapsed[: limit - 1].rstrip() + "…"


@dataclass(frozen=True)
class AttemptRecord:
    """One build pass over a block: attempt 0 is the initial build, 1.. are repairs."""

    index: int
    execution_id: str | None
    model: str | None
    passed_checks: int
    total_checks: int
    passed_check_ids: tuple[str, ...]
    passed_cases: int | None
    total_cases: int | None
    case_tallies: tuple[tuple[str, int, int], ...]
    status: str
    stop_reason: str | None = None
    #: Binding criteria that ran (not UNVERIFIED) on this pass. Progress compares two passes only
    #: over the same executed set, so a criterion dropping out cannot read as movement.
    executed_check_ids: tuple[str, ...] = ()
    #: Why this pass did not close the block. A pass can meet every acceptance criterion and
    #: still be overturned — by a governed gate, a regression sweep, a dependency gate — and
    #: without this the record reads as a bare contradiction: failed, all criteria green.
    reason: str = ""
    #: Observations returned by grading; zero means grading was bypassed, not red checks.
    observed_checks: int | None = None


#: Calls a block may spend and still be considered correctly sized: the initial build plus three
#: repairs. Beyond this the block went green, but only after the model rediscovered the work
#: several times, which is a Manifest problem rather than a build problem.
_SIZING_ADVISORY_CALLS = 4

_REPAIR_FEEDBACK_CAP = 6000
#: Characters of one check's failing-case inventory; the full list is in its output log.
_FAILED_CASE_INVENTORY_CAP = 1000
#: Case headers a conformance runner prints for a failure: the CommonMark ``spec_tests.py``
#: ``Example N (lines a-b) Section`` form and pytest's ``FAILED path::test`` summary.
_SPEC_EXAMPLE_RE = re.compile(r"^Example (?P<case>\d+) \(lines \d+-\d+\) (?P<group>.+?)\s*$")
_PYTEST_FAILED_RE = re.compile(r"^(?:FAILED|ERROR) (?P<group>[^\s:]+)::(?P<case>\S+)")


#: Names a block failed by its governed stage gate rather than by a model-authored criterion.
GOVERNED_FAILURE_PREFIX = "governed acceptance failed"
#: A block that broke a criterion an earlier block had already proven. Repairable by
#: construction: working code for it existed in this same tree one block ago.
REGRESSION_FAILURE_PREFIX = "acceptance regression"
#: A block whose agent stopped one of its own verification commands. The build directory holds
#: the work, the declared criteria still name the gate, and the interruption says nothing about
#: whether the code is right — so this is a repairable pass, not a terminal classification.
INTERRUPTED_VERIFICATION_PREFIX = "target verification interrupted by build agent"


def _is_repairable(error: str | None) -> bool:
    """True when a failed block can be driven green by another informed LLM pass.

    A governed gate failure, a programmatic-acceptance miss, or a surviving agent-reported
    failure is repairable: the build directory holds the partial work and the failing gate or
    checks name what remains. A red governed gate is the most repairable signal there is — it
    is the authoritative statement of what the product still gets wrong — so it must buy passes
    rather than end the block with the budget unspent. An interrupted verification is repairable
    for the same reason: the agent stopped its own command, which is a statement about that
    command's scope and not about the product, and ending the block there spends nothing and
    learns nothing. Every other classification (token/context limit, sandbox unavailable,
    provider error, dependency gate, staged-asset tamper, no files written) is terminal
    and never loops — re-running it only wastes a pass. ``no files written`` reaches here
    only for a block with no acceptance criteria; with criteria it is downgraded to advisory
    before this point and the acceptance verdict is what gets classified.
    """
    if not error:
        return False
    return error.startswith((
        "programmatic acceptance failed",
        REGRESSION_FAILURE_PREFIX,
        GOVERNED_FAILURE_PREFIX,
        INTERRUPTED_VERIFICATION_PREFIX,
        _AGENT_REPORTED_PREFIX,
    ))


# Structured criterion dispute. The claim is retained for recovery, without changing the
# verdict or repair budget. Prose inference remains a fallback for agents that omit the token.
_AC_BROKEN_RE = re.compile(r"^\s*AC[_ -]?BROKEN:\s*(?P<ids>.*)$", re.IGNORECASE | re.MULTILINE)


def _ac_broken_claim(
    summary: str,
    failed_checks: tuple[AcceptanceRunResult, ...],
) -> tuple[str, ...]:
    """Return failing check ids the agent declared broken via the ``AC_BROKEN:`` token.

    The token carries a comma-separated id list. Ids that are not currently failing are
    ignored: an agent cannot condemn a criterion that passed. A token with no recognizable id
    claims every failing check. The claim remains advisory and never changes the repair budget.
    """
    if not failed_checks:
        return ()
    matches = tuple(_AC_BROKEN_RE.finditer(summary))
    if not matches:
        return ()
    failing = {check.check_id for check in failed_checks}
    claimed: list[str] = []
    for match in matches:
        for raw in match.group("ids").replace(";", ",").split(","):
            candidate = raw.strip().strip("`\"'[]")
            if candidate in failing and candidate not in claimed:
                claimed.append(candidate)
    if claimed:
        return tuple(check.check_id for check in failed_checks if check.check_id in claimed)
    return tuple(check.check_id for check in failed_checks)


# Vocabulary that distinguishes "this criterion is itself broken" from an agent merely
# mentioning the check it failed. Naming a check is not a claim about it; these words are.
_DEFECT_CLAIM_TERMS = (
    "malformed",
    "defective",
    "mis-authored",
    "misauthored",
    "mis-written",
    "incorrectly written",
    "broken",
    "invalid",
    "cannot pass",
    "can never pass",
    "cannot be satisfied",
    "can never be true",
    "always fails",
    "always fail",
    "incorrectly reject",
    "unsatisfiable",
)


def _normalize_words(text: str) -> list[str]:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).split()


def _names_check(words: list[str], check_id: str) -> bool:
    """True when ``words`` contains the check id, or a distinctive tail of it.

    Agents name a criterion the way a reader would — ``scoped-number`` for
    ``verification-scoped-number`` — so an exact-id match alone would almost never fire. Any
    contiguous run of two or more trailing id tokens counts, which keeps the match specific
    without demanding the full identifier.
    """
    tokens = _normalize_words(check_id)
    if not tokens:
        return False
    for start in range(len(tokens) - 1):
        tail = tokens[start:]
        span = len(tail)
        if any(words[i : i + span] == tail for i in range(len(words) - span + 1)):
            return True
    return False


def _defective_acceptance_claim(
    agent_report: tuple[str, ...] | None,
    failed_checks: tuple[AcceptanceRunResult, ...],
) -> tuple[str, ...]:
    """Return the failing check ids the agent reported as defective criteria.

    A repair pass cannot rewrite a criterion: staged acceptance assets are restored before
    grading, so a genuinely broken assertion consumes the whole budget and fails identically
    every time. A claim that names a failing check is retained for recovery instructions.
    The self-report stays advisory: it never changes the verdict or repair budget.
    """
    if agent_report is None or not failed_checks:
        return ()
    # A defect word in a different sentence or report field can describe the product's
    # malformed input, rather than the criterion. Require a local statement about a check.
    clauses = [
        _normalize_words(clause)
        for field in agent_report
        for clause in re.split(r"[.!?;\n]+", field)
    ]
    return tuple(
        check.check_id
        for check in failed_checks
        if any(
            _names_check(words, check.check_id)
            and any(term.replace("-", " ") in " ".join(words) for term in _DEFECT_CLAIM_TERMS)
            and bool({"check", "criterion", "criteria", "acceptance", "invocation"} & set(words))
            for words in clauses
        )
    )


def _output_tail(result: AcceptanceRunResult, max_lines: int = 6) -> list[str]:
    """Return the most informative tail of a failed check's captured output.

    A conformance suite prints its ``N passed, M failed`` tally to stdout; a bare
    assertion carries its traceback on stderr. Prefer whichever stream has content.
    """
    source = result.stdout if result.stdout.strip() else result.stderr
    lines = [line.rstrip() for line in source.splitlines() if line.strip()]
    return lines[-max_lines:]


def _failed_cases(result: AcceptanceRunResult) -> tuple[tuple[str, str], ...]:
    """Return ``(group, case)`` for every failing case the check's runner named, in order.

    A tail shows one failing case out of a corpus; the inventory shows them all, so a repair
    pass can pick a root-cause cluster without rerunning the corpus to rediscover it. A
    ``spec_tests.py --track`` header followed by ``fixed!`` reports a pass and is skipped.
    """
    lines = f"{result.stdout}\n{result.stderr}".splitlines()
    cases: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for index, line in enumerate(lines):
        match = _SPEC_EXAMPLE_RE.match(line) or _PYTEST_FAILED_RE.match(line)
        if match is None:
            continue
        following = next((later.strip() for later in lines[index + 1 :] if later.strip()), "")
        if following == "fixed!":
            continue
        case = (match.group("group"), match.group("case"))
        if case not in seen:
            seen.add(case)
            cases.append(case)
    return tuple(cases)


def _failed_case_lines(result: AcceptanceRunResult) -> list[str]:
    """Render the failing-case inventory grouped by section, bounded per check."""
    cases = _failed_cases(result)
    if not cases:
        return []
    groups: dict[str, list[str]] = {}
    for group, case in cases:
        groups.setdefault(group, []).append(case)
    lines = [f"    failing cases ({len(cases)}):"]
    used = 0
    shown = 0
    for group, members in groups.items():
        line = f"      {group}: {', '.join(members)}"
        if used + len(line) > _FAILED_CASE_INVENTORY_CAP:
            break
        lines.append(line)
        used += len(line)
        shown += len(members)
    if shown < len(cases):
        lines.append(f"      … (+{len(cases) - shown} more cases in the full output)")
    return lines


def _write_failure_logs(directory: Path, results: Iterable[AcceptanceRunResult]) -> dict[str, Path]:
    """Write each failed check's complete captured output; return the path per check id.

    The repair prompt carries a bounded excerpt. The full output lets the next pass read every
    failing case instead of rerunning the declared scope, which for a corpus can outlast the
    agent's command window. Each pass overwrites the previous pass's logs.
    """
    directory.mkdir(parents=True, exist_ok=True)
    paths: dict[str, Path] = {}
    for result in results:
        path = directory / f"{re.sub(r'[^A-Za-z0-9_.-]', '_', result.check_id)}.log"
        body = result.stdout.rstrip()
        if result.stderr.strip():
            body += "\n\n--- stderr ---\n" + result.stderr.rstrip()
        path.write_text(body + "\n", encoding="utf-8")
        paths[result.check_id] = path
    return paths


def _case_tally(result: AcceptanceRunResult) -> tuple[int, int] | None:
    """Return the ``passed/total`` subcase tally an acceptance check reported, if any.

    Delegates to :func:`drydock.acceptance.case_tally`, shared with ``score ac`` so a check that
    selected zero cases from its corpus is classified identically by both.
    """
    return case_tally(result.stdout, result.stderr)


def _acceptance_case_totals(
    acceptance: tuple[AcceptanceRunResult, ...],
) -> tuple[int | None, int | None]:
    """Aggregate quantitative subcase tallies without inventing cases for scalar ACs."""
    tallies = [tally for result in acceptance if (tally := _case_tally(result)) is not None]
    if not tallies:
        return None, None
    return sum(tally[0] for tally in tallies), sum(tally[1] for tally in tallies)


def _acceptance_case_tallies(
    acceptance: tuple[AcceptanceRunResult, ...],
) -> tuple[tuple[str, int, int], ...]:
    """Return stable per-AC ``(check_id, passed, total)`` quantitative progress."""
    return tuple(
        (result.check_id, tally[0], tally[1])
        for result in acceptance
        if (tally := _case_tally(result)) is not None
    )


def _settle_empty_selections(
    results: tuple[AcceptanceRunResult, ...],
) -> tuple[AcceptanceRunResult, ...]:
    """Demote a cleanly-completed, zero-case acceptance result to UNVERIFIED.

    A scoped conformance check that selects ``total == 0`` cases from its corpus produced no
    evidence about the product either way -- it can no more prove the story broken than it can
    prove it correct. Left alone, ``fail == 0`` reads as a false PASS and ``sum(...) > 0`` reads
    as a false FAIL; both are corrected here, unconditionally, once a tally is available.

    Only a check that ran to completion and printed its own tally qualifies. A check already
    carrying a terminal classification -- timeout, resource limit, malformed snippet, missing
    fixture -- keeps that classification: a killed process can print a partial or zero tally on
    its way out, and that is still the failure it already is, not an empty selection.
    """
    settled: list[AcceptanceRunResult] = []
    for result in results:
        if result.skipped or result.error is not None:
            settled.append(result)
            continue
        tally = _case_tally(result)
        if tally is not None and tally[1] == 0:
            settled.append(
                replace(
                    result,
                    passed=False,
                    skipped=True,
                    error=f"{UNVERIFIED_FAILURE_PREFIX}: selector matched zero cases",
                )
            )
        else:
            settled.append(result)
    return tuple(settled)


def _binding_progress_view(
    acceptance: tuple[AcceptanceRunResult, ...],
) -> tuple[tuple[str, ...], tuple[str, ...], tuple[tuple[str, int, int], ...]]:
    """Return the executed ids, passed ids, and case tallies of the binding criteria only.

    A non-binding criterion flipping says nothing about the product, so it never counts as
    progress or as its absence.
    """
    binding = tuple(check for check in acceptance if check.binding and not check.skipped)
    return (
        tuple(check.check_id for check in binding),
        tuple(check.check_id for check in binding if check.passed),
        _acceptance_case_tallies(binding),
    )


def _acceptance_progress(
    previous: AttemptRecord | None, acceptance: tuple[AcceptanceRunResult, ...]
) -> tuple[bool, bool]:
    """Return ``(criterion_progress, case_progress)`` of a pass against the one before it.

    Both compare binding criteria only and require the identical executed set. Criterion progress
    is a strict superset of passed ids; case progress is a per-criterion tally gain with the
    passed ids unchanged.
    """
    if previous is None:
        return False, False
    executed, passed, tallies = _binding_progress_view(acceptance)
    if frozenset(executed) != frozenset(previous.executed_check_ids):
        return False, False
    previous_passed = frozenset(previous.passed_check_ids)
    current_passed = frozenset(passed)
    return (
        current_passed > previous_passed,
        current_passed == previous_passed
        and _quantitative_acceptance_progress(previous.case_tallies, tallies),
    )


def _quantitative_acceptance_progress(
    previous: tuple[tuple[str, int, int], ...],
    current: tuple[tuple[str, int, int], ...],
) -> bool:
    """True only when every comparable AC is non-regressing and at least one improves."""
    previous_by_id = {check_id: (passed, total) for check_id, passed, total in previous}
    current_by_id = {check_id: (passed, total) for check_id, passed, total in current}
    if not previous_by_id or current_by_id.keys() != previous_by_id.keys():
        return False
    improved = False
    for check_id, (previous_passed, previous_total) in previous_by_id.items():
        current_passed, current_total = current_by_id[check_id]
        if current_total != previous_total or current_passed < previous_passed:
            return False
        improved = improved or current_passed > previous_passed
    return improved


def _attempt_acceptance_summary(
    acceptance: tuple[AcceptanceRunResult, ...],
    baseline: Mapping[str, int] | None = None,
    story_by_check: Mapping[str, PlanBlock] | None = None,
) -> str:
    """Report checks by owning story; suite cases are never summed across checks."""
    passed = sum(result.passed for result in acceptance)
    lines = [f"    status  {passed}/{len(acceptance)} checks passed"]
    owners: dict[str, list[AcceptanceRunResult]] = {}
    for result in acceptance:
        story = (story_by_check or {}).get(result.check_id)
        owner = story.block_id if story is not None else "unassigned"
        owners.setdefault(owner, []).append(result)
    for owner, results in owners.items():
        lines.append(
            f"      story={owner}  {sum(r.passed for r in results)}/{len(results)} checks passed"
        )
        for result in results:
            detail = f"        check={result.check_id}  {result.outcome}"
            tally = _case_tally(result)
            if tally is not None:
                detail += f"  cases={tally[0]}/{tally[1]} passed"
                prior = (baseline or {}).get(result.check_id)
                if prior is not None:
                    detail += f"  change={tally[0] - prior:+d}"
            lines.append(detail)
    if any(_case_tally(result) is not None for result in acceptance):
        lines.append("      Case counts are per check; scopes may overlap and are not additive.")
    return "\n".join(lines)


def _passed_case_counts(acceptance: tuple[AcceptanceRunResult, ...]) -> dict[str, int]:
    """Passing case count per check that reported a tally: the baseline for the next ``+N``."""
    return {check_id: passed for check_id, passed, _ in _acceptance_case_tallies(acceptance)}


def _console_failure_lines(result: AcceptanceRunResult, max_lines: int = 5) -> list[str]:
    """Lines that show an operator what a failed check was doing when it failed.

    Both streams matter and they carry different halves of the story: a runner prints its
    ``N passed, M failed`` tally to stdout while the assertion that tripped lands on stderr.
    A reader who sees only the assertion cannot tell a two-case shortfall from a runner
    invoked against the wrong case count; seeing the tally next to it makes that obvious at a
    glance. Each stream is tailed separately so one long stream cannot crowd out the other.
    """
    lines: list[str] = []
    for label, stream in (("stdout", result.stdout), ("stderr", result.stderr)):
        tail = [line.rstrip() for line in stream.splitlines() if line.strip()][-max_lines:]
        if not tail:
            continue
        lines.append(f"{label}:")
        lines.extend(f"  {line}" for line in tail)
    if not lines and result.error:
        lines.append(result.error)
    return lines


def _render_regression_detail(
    regressed: tuple[AcceptanceRunResult, ...],
    owners: dict[str, PlanBlock],
) -> str:
    """Name each previously proven criterion this block turned red, and who owns it."""
    lines = [
        "This block broke acceptance criteria that earlier blocks had already proven.",
        "They were green when the previous block finished and are red now.",
    ]
    for result in regressed:
        owner = owners.get(result.check_id)
        label = f' — story "{owner.name}" [{owner.block_id}]' if owner is not None else ""
        lines.append(f"  - {result.check_id} ({result.source}){label}")
        lines.extend(
            failure_detail(
                stderr=result.stderr,
                stdout=result.stdout,
                return_code=result.return_code,
                error=result.error,
                override=str(result.error) if _resource_verdict(result) else None,
                indent="      ",
            )
        )
    return "\n".join(lines)


def _check_detail_lines(
    result: AcceptanceRunResult, failure_logs: Mapping[str, Path] | None
) -> list[str]:
    """One failed check's assertion, output tail, failing-case inventory, and full-output log."""
    lines = [f"    assertion: {_assertion_summary(result)}"]
    # Keep one complete counterexample near the instruction, rather than only the last
    # diff's tail. The full log and inventory still carry the remaining root-cause clusters.
    output = result.stdout.splitlines()
    for index, line in enumerate(output):
        if _SPEC_EXAMPLE_RE.match(line):
            end = next(
                (i for i in range(index + 1, len(output)) if _SPEC_EXAMPLE_RE.match(output[i])),
                len(output),
            )
            excerpt = "\n".join(output[index:end]).strip()
            if "--- expected HTML" in excerpt and "+++ actual HTML" in excerpt:
                lines.append("    failing example (input, expected, actual):")
                lines.extend(f"      {line}" for line in excerpt[:1800].splitlines())
                if len(excerpt) > 1800:
                    lines.append("      … (example truncated; read full output)")
                break
    tail = _output_tail(result)
    if tail:
        lines.append("    output:")
        lines.extend(f"      {line}" for line in tail)
    lines.extend(_failed_case_lines(result))
    log = (failure_logs or {}).get(result.check_id)
    if log is not None:
        lines.append(f"    full output: {log}")
    return lines


def _render_repair_feedback(
    unit: BuildUnit,
    failed_checks: tuple[AcceptanceRunResult, ...],
    agent_report: tuple[str, str] | None,
    changed_files: tuple[str, ...],
    story_by_check: dict[str, PlanBlock],
    regressed_checks: tuple[AcceptanceRunResult, ...] = (),
    failure_logs: Mapping[str, Path] | None = None,
    case_baseline: Mapping[str, int] | None = None,
) -> str:
    """Compose the repair-pass feedback appended as the prompt's recency anchor.

    The build directory already holds the previous attempt's partial work; this block
    tells the agent to iterate it toward green, names each failing check with its
    distilled assertion, output tail, failing-case inventory, and full-output log, and
    echoes the agent's own failure note. Content is capped so the repair prompt cannot
    itself trip the token gate.
    """
    lines: list[str] = [
        "## Repair pass",
        "",
        "Repair the existing implementation against the measured failures below.",
        "Keep the specifications and staged assets fixed. Restore regressed behavior first;",
        "preserve passing behavior while fixing the underlying cause.",
        "",
        "The diagnostic excerpts below are truncated. Read each named `full output` log",
        "before editing; it is the complete previous deterministic result. If no log is",
        "available, run the failing check to obtain its diagnostics. Use section or example",
        "filters to diagnose coherent root-cause clusters, then test the changed behavior",
        "and its neighbors. Do not add example-specific exceptions.",
        "Group related failures by underlying cause. Reproduce representative failures and",
        "trace the failing branches against the governing source rules. Fix each coherent",
        "cluster you can address in this call, not just one example; avoid example-specific",
        "patches. Add failing regressions for the causes, then run them and passing neighbors.",
        "If a regression stays red, revise the edit in this call instead of handing the same",
        "failed hypothesis to the next pass.",
        "Report the executed command and before/after result; label unrun checks as unrun.",
        "",
        "Drydock runs every declared acceptance check after this call. Do not repeat all",
        "acceptance suites merely to return a verdict. If you run a suite, wait for completion",
        "or its declared timeout; silence alone is not evidence of a hang. Report unfinished",
        "verification accurately. An earlier agent note is advisory; measured results govern.",
        "",
        "If a check below cannot pass however the code is written — the command it runs",
        "succeeds and the assertion still fails — report it with `AC_BROKEN: <check-id>`",
        "and explain the contradiction in `FAILURE_DETAIL`. If the gate requires a capability",
        "assigned to a later story, name that provider and the conflicting scope; do not silently",
        "implement future stories or weaken the gate. The report is recorded as",
        "evidence and stops nothing: the repair budget is spent as for any other failure,",
        "so keep the code correct and every other check green.",
        "",
        "Fixture values are intentional examples selected during Plan. A failure does not",
        "authorize changing an expected result. Preserve each criterion's intent. Report a",
        "demonstrated contradiction with the specification with `AC_BROKEN`; do not infer a",
        "new policy from unfamiliar literals.",
        "",
    ]
    lines.extend(_criterion_intent_lines(regressed_checks + failed_checks))
    # The instructions and intent above are kept whole; only the diagnostics below are capped.
    preserved = len(lines)
    falling = tuple(
        result
        for result in failed_checks
        if (tally := _case_tally(result)) is not None
        and (prior := (case_baseline or {}).get(result.check_id)) is not None
        and tally[0] < prior
    )
    if falling:
        lines.extend(["### Case regressions — restore these first", ""])
        for result in falling:
            tally = _case_tally(result)
            prior = (case_baseline or {})[result.check_id]
            lines.append(
                f"- {result.check_id}: {prior} -> {tally[0]} passing cases "
                f"({tally[0] - prior:+d}); inspect the previous edit before adding behavior."
            )
        lines.append("")
    flat = tuple(
        result
        for result in failed_checks
        if (tally := _case_tally(result)) is not None
        and (case_baseline or {}).get(result.check_id) == tally[0]
    )
    if flat:
        lines.extend(["### No measured improvement", ""])
        for result in flat:
            lines.append(
                f"- {result.check_id}: passing case count is unchanged. The previous edit has "
                "not established a repair; test the failing branch before extending that edit."
            )
        lines.append("")
    if regressed_checks:
        # A regression outranks this block's own red criteria. The block already had working
        # code for these and deleted or broke it, so the repair is a restoration, not a new
        # implementation — and saying so stops the pass rewriting a subsystem that was correct.
        lines.extend([
            "### Regression — fix this first",
            "",
            "The criteria below belong to earlier stories that were already proven. They were",
            "green before this block ran and are red now, so this block's edits broke them.",
            "Restore the behavior they assert without discarding this block's own work, and do",
            "not edit the criteria.",
            "",
        ])
        for result in regressed_checks:
            lines.append(f"- {result.check_id} ({result.source}): {result.intent.strip()}")
            lines.extend(_check_detail_lines(result, failure_logs))
        lines.append("")
    exhausted = tuple(result for result in failed_checks if _resource_verdict(result))
    if exhausted:
        # State the resource fact before the check list. A pass that reads only "the check
        # failed" tunes behavior, and no expectation is reachable while the code is being
        # killed. Each check's own error carries what the kill established; the heading must
        # not upgrade that into a diagnosis the harness cannot support from a timeout alone.
        lines.extend([
            "### Resource exhaustion — fix this first",
            "",
            "The following checks did not fail an expectation. The code under test was",
            "stopped by the harness for exhausting memory or time. Read each error below for",
            "what that establishes; where it points at an unbounded loop or allocation, fix",
            "that first. Tuning output to match an expectation will not clear this.",
            "",
        ])
        for result in exhausted:
            lines.append(f"- {result.check_id}: {result.error}")
        lines.append("")
    excluded_checks = tuple(
        result
        for result in failed_checks
        if (result.error or "").startswith(EXCLUDED_FAILURE_PREFIX)
    )
    actionable_checks = tuple(
        result
        for result in failed_checks
        if not (result.error or "").startswith(EXCLUDED_FAILURE_PREFIX)
    )
    if actionable_checks:
        lines.append("### Still failing")
        for result in actionable_checks:
            story = story_by_check.get(result.check_id)
            owner = f" (story {story.block_id})" if story is not None else ""
            intent = result.intent.strip() or result.check_id
            lines.append(f"- {result.check_id}{owner}: {intent}")
            lines.extend(_check_detail_lines(result, failure_logs))
        lines.append("")
    if excluded_checks:
        lines.extend([
            "### Excluded checks — not executed",
            f"{len(excluded_checks)} checks were excluded by their recorded acceptance status; "
            "application edits cannot clear an exclusion.",
            "In the Target directory, inspect evidence/acceptance-status.json and the block's "
            "pre-build observation "
            "for the original cause; exclusions are not failed product assertions.",
            "",
        ])
    if agent_report is not None and (agent_report[0] or agent_report[1]):
        lines.append("### Previous agent note")
        if agent_report[0]:
            lines.append(f"- {agent_report[0]}")
        if agent_report[1]:
            lines.extend(f"  {line}" for line in agent_report[1].strip().splitlines())
        lines.append("")
    if changed_files:
        preview = list(changed_files[:12])
        lines.append("### Files written so far")
        lines.extend(f"- {name}" for name in preview)
        if len(changed_files) > len(preview):
            lines.append(f"- ... (+{len(changed_files) - len(preview)} more)")
        lines.append("")
    head = "\n".join(lines[:preserved]).rstrip()
    body = "\n".join(lines[preserved:]).rstrip()
    budget = max(_REPAIR_FEEDBACK_CAP - len(head), 0)
    if len(body) > budget:
        body = body[:budget].rstrip() + "\n… (feedback truncated)"
    return f"{head}\n\n{body}".rstrip() + "\n\n"


def _criterion_intent_lines(results: tuple[AcceptanceRunResult, ...]) -> list[str]:
    """Quote each failing criterion's ``Intent:`` declarations exactly as authored.

    The normalized :attr:`intent` joins repeated declarations and falls back to the criterion
    ID, so it cannot stand in for what the author wrote. A criterion with no declaration is
    omitted rather than given its ID as an intent.
    """
    seen: set[str] = set()
    lines: list[str] = []
    for result in results:
        if result.check_id in seen or not result.intent_lines:
            continue
        seen.add(result.check_id)
        lines.append(f"- {result.check_id}")
        lines.extend(f"  {line}" for line in result.intent_lines)
    return ["### Criterion intent", "", *lines, ""] if lines else []


def _repair_prompt_assembly(base: PromptAssembly, feedback: str) -> PromptAssembly:
    """Layer the repair feedback onto the block prompt as the final recency anchor."""
    return replace(
        base,
        parts=(
            *base.parts,
            section_heading_part("# Repair Feedback"),
            part("Repair feedback", feedback, kind="repair"),
        ),
    )


def _failure_finding(
    status: str,
    error: str | None,
    result: object,
    acceptance: tuple[AcceptanceRunResult, ...],
) -> str | None:
    """Build a single-line failure reason to persist on a failed block's ``finding:`` field.

    The concise ``error`` classifies the failure; a trailing detail is appended from the first
    failing acceptance check, or from the provider's stderr tail for an execution failure, so
    the compass can surface *why* a step failed without opening the evidence file.
    """
    if status != "failed":
        return None
    reason = error or "build failed"
    if reason.startswith("dependency legitimacy gate failed:"):
        return _clip(reason)
    detail = ""
    failed = [check for check in acceptance if not check.passed]
    if failed:
        first = failed[0]
        detail = (first.error or first.stderr or first.stdout or "").strip()
    elif not bool(getattr(result, "ok", False)):
        detail = str(getattr(result, "stderr", "") or "").strip()
    if detail:
        lines = [line for line in detail.splitlines() if line.strip()]
        if lines:
            reason = f"{reason}: {lines[-1].strip()}"
    return _clip(reason)


def _write_evidence(
    path: Path,
    block: PlanBlock,
    assembly: StepAssembly,
    *,
    state: str,
    execution_id: str | None,
    summary: str,
    written_files: tuple[str, ...],
    pre_acceptance: tuple[AcceptanceObservation, ...],
    acceptance: tuple[AcceptanceRunResult, ...],
    today: str,
) -> None:
    lines = [
        f"# Evidence: {block.name} ({block.block_id})",
        "",
        f"- step type: {block.block_type}",
        f"- date: {today}",
        f"- resulting state: {state}",
        f"- story points (assembled cost): {assembly.total_story_points}",
        f"- execution id: {execution_id or '-'}",
        "",
    ]
    missing = assembly.missing_files()
    if missing:
        lines.append("## Missing context")
        lines.extend(f"- {f.role}: {f.name}" for f in missing)
        lines.append("")
    lines.append("## Stacked context")
    lines.extend(
        f"- {f.role}: {f.name} (SP {f.story_points})" for f in assembly.files if not f.missing
    )
    lines.append("")
    if written_files:
        lines.append("## Build directory changes")
        lines.extend(f"- {changed}" for changed in written_files)
        lines.append("")
    if pre_acceptance:
        lines.append("## Pre-build acceptance observation")
        for check in pre_acceptance:
            lines.append(f"- {_observation_mark(check)}: {check.check_id} ({check.source})")
            if check.intent:
                lines.append(f"  intent: {check.intent}")
            if check.return_code is not None:
                lines.append(f"  return code: {check.return_code}")
            if check.integrity_reasons:
                lines.append(f"  note: {'; '.join(check.integrity_reasons)}")
            if check.error:
                lines.append(f"  error: {check.error}")
            if check.stdout.strip():
                lines.append("  stdout:")
                lines.extend(f"    {line}" for line in check.stdout.strip().splitlines())
            if check.stderr.strip():
                lines.append("  stderr:")
                lines.extend(f"    {line}" for line in check.stderr.strip().splitlines())
        lines.append("")
    if acceptance:
        lines.append("## Post-build programmatic acceptance")
        for check in acceptance:
            mark = check.outcome
            lines.append(f"- {mark}: {check.check_id} ({check.source})")
            if check.intent:
                lines.append(f"  intent: {check.intent}")
            if check.interpreter:
                lines.append(f"  target interpreter: {check.interpreter}")
            lines.append(f"  provisioning: {check.provisioning_result}")
            if check.return_code is not None:
                lines.append(f"  return code: {check.return_code}")
            if check.error:
                lines.append(f"  error: {check.error}")
            if check.stdout.strip():
                lines.append("  stdout:")
                lines.extend(f"    {line}" for line in check.stdout.strip().splitlines())
            if check.stderr.strip():
                lines.append("  stderr:")
                lines.extend(f"    {line}" for line in check.stderr.strip().splitlines())
        lines.append("")
    lines.append("## Build summary")
    lines.append(summary.strip() or "(no summary returned)")
    path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8", newline="\n")


def _write_group_evidence(
    path: Path,
    unit: BuildUnit,
    group: StepGroup,
    *,
    state: str,
    execution_id: str | None,
    summary: str,
    written_files: tuple[str, ...],
    pre_acceptance: tuple[AcceptanceObservation, ...],
    acceptance: tuple[AcceptanceRunResult, ...],
    today: str,
    failure_summary: str = "",
    failure_detail: str = "",
    agent_report: tuple[str, str] | None = None,
    attempts: tuple[AttemptRecord, ...] = (),
    reusable_compacts: tuple[str, ...] = (),
    dependency_overrides: tuple[str, ...] = (),
    requirement_evidence: tuple[str, ...] = (),
) -> None:
    lines = [
        f"# Evidence: {unit.name} ({unit.block_id})",
        "",
        f"- block type: {unit.block_type}",
        f"- date: {today}",
        f"- resulting state: {state}",
        f"- story points (combined assembled cost): {group.total_story_points}",
        f"- execution id: {execution_id or '-'}",
        "",
        "## Stories built",
    ]
    lines.extend(f"- {step.name} ({step.block_id}) [{step.block_type}]" for step in group.steps)
    lines.append("")
    if dependency_overrides:
        lines.append("## Commander dependency overrides")
        lines.extend(f"- {item}" for item in dependency_overrides)
        lines.append("")
    if requirement_evidence:
        lines.append("## Acceptance tooling authorization")
        lines.extend(f"- {item}" for item in requirement_evidence)
        lines.append("")
    if reusable_compacts:
        lines.append("## Reusable compacts")
        lines.extend(f"- {name}" for name in reusable_compacts)
        lines.append("")
    if unit.already_verified:
        lines.append("## Stories already verified")
        lines.extend(f"- {block.name} ({block.block_id})" for block in unit.already_verified)
        lines.append("")
    missing = group.missing_files()
    if missing:
        lines.append("## Missing context")
        lines.extend(f"- {f.role}: {f.name}" for f in missing)
        lines.append("")
    lines.append("## Stacked context")
    seen: set[tuple[str, str]] = set()
    for step in group.steps:
        for step_file in step.files:
            if step_file.missing:
                continue
            key = (step_file.role, str(step_file.source or step_file.name))
            if key in seen:
                continue
            seen.add(key)
            lines.append(f"- {step_file.role}: {step_file.name} (SP {step_file.story_points})")
    lines.append("")
    if written_files:
        lines.append("## Build directory changes")
        lines.extend(f"- {changed}" for changed in written_files)
        lines.append("")
    if pre_acceptance:
        lines.append("## Pre-build acceptance observation")
        for check in pre_acceptance:
            lines.append(f"- {_observation_mark(check)}: {check.check_id} ({check.source})")
            if check.intent:
                lines.append(f"  intent: {check.intent}")
            if check.return_code is not None:
                lines.append(f"  return code: {check.return_code}")
            if check.integrity_reasons:
                lines.append(f"  note: {'; '.join(check.integrity_reasons)}")
            if check.error:
                lines.append(f"  error: {check.error}")
            if check.stdout.strip():
                lines.append("  stdout:")
                lines.extend(f"    {line}" for line in check.stdout.strip().splitlines())
            if check.stderr.strip():
                lines.append("  stderr:")
                lines.extend(f"    {line}" for line in check.stderr.strip().splitlines())
        lines.append("")
    if acceptance:
        lines.append("## Post-build programmatic acceptance")
        for check in acceptance:
            mark = check.outcome
            lines.append(f"- {mark}: {check.check_id} ({check.source})")
            if check.intent:
                lines.append(f"  intent: {check.intent}")
            if check.interpreter:
                lines.append(f"  target interpreter: {check.interpreter}")
            lines.append(f"  provisioning: {check.provisioning_result}")
            if check.return_code is not None:
                lines.append(f"  return code: {check.return_code}")
            if check.error:
                lines.append(f"  error: {check.error}")
            if check.stdout.strip():
                lines.append("  stdout:")
                lines.extend(f"    {line}" for line in check.stdout.strip().splitlines())
            if check.stderr.strip():
                lines.append("  stderr:")
                lines.extend(f"    {line}" for line in check.stderr.strip().splitlines())
        lines.append("")
    # A single pass that stopped for a stated reason still owes the reader that reason — a
    # terminal verdict reached on call 1 is exactly the case an operator will question.
    if len(attempts) > 1 or any(
        record.stop_reason or (record.total_checks and record.observed_checks == 0)
        for record in attempts
    ):
        lines.append("## Repair attempts")
        for record in attempts:
            label = "initial build" if record.index == 0 else f"repair {record.index}"
            checks_note = (
                f"checks not executed ({record.total_checks} declared)"
                if record.total_checks and record.observed_checks == 0
                else f"{record.passed_checks}/{record.total_checks} checks"
                if record.total_checks
                else "no checks"
            )
            cases_note = (
                f"; {record.passed_cases}/{record.total_cases} cases"
                if record.passed_cases is not None and record.total_cases is not None
                else ""
            )
            model_note = f" model={record.model}" if record.model else ""
            lines.append(
                f"- attempt {record.index} ({label}): {record.status}; {checks_note}"
                f"{cases_note}{model_note}; execution {record.execution_id or '-'}"
                + (f"; stopped: {record.stop_reason}" if record.stop_reason else "")
                # Last, and unescaped: the reason is prose from the failing gate and may hold
                # any punctuation, so nothing may be parsed after it.
                + (f"; reason: {record.reason}" if record.reason else "")
            )
        lines.append("")
    if agent_report is not None and (agent_report[0] or agent_report[1]):
        agent_summary, agent_detail = agent_report
        authoritative = failure_summary.startswith(_AGENT_REPORTED_PREFIX)
        lines.append("## Agent self-report" + ("" if authoritative else " (advisory)"))
        lines.append(
            "The build agent's failure report determined this block's outcome; "
            "no deterministic acceptance verdict superseded it."
            if authoritative
            else "The build agent declared a failure. This report is advisory; "
            "Drydock's execution and deterministic checks determine the block's outcome."
        )
        if agent_summary:
            lines.append(f"- summary: {agent_summary}")
        if agent_detail:
            lines.append("- detail:")
            lines.extend(f"    {line}" for line in agent_detail.strip().splitlines())
        lines.append("")
    if (state.endswith("failed") or state == "blocked/questions") and (
        failure_summary or failure_detail
    ):
        lines.append("## Failure" if state.endswith("failed") else "## Prerequisite authorization")
        if failure_summary:
            lines.append(f"- summary: {failure_summary}")
        if failure_detail:
            lines.append("- detail:")
            lines.extend(f"    {line}" for line in failure_detail.strip().splitlines())
        lines.append("")
    lines.append("## Build summary")
    lines.append(summary.strip() or "(no summary returned)")
    path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8", newline="\n")


def _observation_mark(check: AcceptanceObservation) -> str:
    if check.unverified:
        return "UNVERIFIED"
    if not check.passed:
        return "RED"
    if not check.integrity_ok:
        return "GREEN (vacuous)"
    return "GREEN (prepassed)"


def _reset_step_for_rebuild(manifest_path: Path, step_id: str) -> None:
    """Reset one story/spike or feature group and its child ACs to pending."""
    plan = parse_build_plan(manifest_path)
    block = plan.by_id().get(step_id)
    if block is None:
        raise SpecificationError(f"Build step {step_id!r} not found in {manifest_path}")
    reset_ids: list[str]
    if block.block_type == "feature":
        reset_ids = [
            child.block_id
            for child in plan.children(step_id)
            if child.block_type in {"story", "spike"}
        ]
    elif block.block_type in {"story", "spike"}:
        reset_ids = [step_id]
    else:
        raise SpecificationError(f"{step_id!r} is not a build step or feature block")
    updates: dict[str, dict[str, str | None]] = {}
    for reset_id in reset_ids:
        updates[reset_id] = {"state": "pending", "finding": None}
        for child in plan.children(reset_id):
            if child.block_type == "ac":
                updates[child.block_id] = {"state": "pending"}
    batch_set_block_fields(manifest_path, updates)


def _preview_reset(plan: BuildPlan, step_id: str) -> BuildPlan:
    """Return an in-memory plan with the same reset semantics as a scoped ``--reset``."""
    block = plan.by_id().get(step_id)
    if block is None:
        raise SpecificationError(f"Build step {step_id!r} not found in {plan.path}")

    reset_ids: set[str]
    if block.block_type == "feature":
        reset_ids = {
            child.block_id
            for child in plan.children(step_id)
            if child.block_type in {"story", "spike"}
        }
        reset_ids.add(step_id)
    elif block.block_type in {"story", "spike"}:
        reset_ids = {step_id}
    else:
        raise SpecificationError(f"{step_id!r} is not a build step or feature block")

    for reset_id in tuple(reset_ids):
        for child in plan.children(reset_id):
            if child.block_type == "ac":
                reset_ids.add(child.block_id)

    return replace(
        plan,
        blocks=tuple(
            replace(block, state="pending") if block.block_id in reset_ids else block
            for block in plan.blocks
        ),
    )


def _emit_dry_run_file_list(on_text: TextCallback | None, group: StepGroup) -> None:
    seen: set[tuple[str, str, str | None]] = set()
    files = []
    for assembly in group.steps:
        for step_file in assembly.files:
            key = (
                step_file.role,
                step_file.name,
                str(step_file.source) if step_file.source else None,
            )
            if key in seen:
                continue
            seen.add(key)
            files.append(step_file)

    _emit(on_text, "dry run assembled files")
    if not files:
        _emit(on_text, "  (none)")
        return
    _emit(on_text, f"  {'Role':<10} {'File':<34} {'Cost':>8}  Source")
    _emit(on_text, f"  {'-' * 10} {'-' * 34} {'-' * 8}  {'-' * 40}")
    for step_file in files:
        cost = "MISSING" if step_file.missing else f"SP {step_file.story_points}"
        name = f"{step_file.name}*" if step_file.compact_substituted else step_file.name
        source = _dry_run_display_path(step_file.source) if step_file.source is not None else "-"
        _emit(
            on_text,
            f"  {step_file.role:<10} {name:<34} {cost:>8}  {source}",
        )
    if any(step_file.compact_substituted for step_file in files):
        _emit(on_text, "  * compact substitute")


def _dry_run_display_path(path: Path) -> str:
    try:
        return str(path.relative_to(get_repo_root()))
    except (FileNotFoundError, ValueError):
        return str(path)


def _outstanding_blocks(manifest_path: Path) -> tuple[str, ...]:
    """Executable blocks the Manifest still owes after a run, in Manifest order.

    Only meaningful for an unscoped build: ``--step`` and ``--story`` are explicitly partial, so
    the work they leave behind is intended, not a stall.
    """
    try:
        from drydock.manifest import DrydockManifest

        manifest = DrydockManifest.load(manifest_path, compatibility=True)
    except Exception:  # noqa: BLE001 - a manifest we cannot read is reported by the caller's path
        return ()
    return tuple(
        block.block_id
        for block in manifest.blocks
        if block.block_type in {"story", "spike"} and block.state not in FINISHED_STATES
    )


def _generated_only(unit: object) -> bool:
    """True when every story in ``unit`` implements only DATABASE.md, whose code is generated."""
    from drydock.plan_verify import implements_of

    steps = getattr(unit, "steps", ())
    return bool(steps) and all(implements_of(block) == ("DATABASE.md",) for block in steps)


def _write_persistence(
    blueprint_dir: Path,
    build_dir: Path,
    target_dir: Path,
    on_text: object,
    change_sets: Sequence[str] = (),
) -> tuple[Path, ...]:
    """Emit the Target's persistence package before the DATABASE step runs.

    The schema is declared by Plan, so the package depends on nothing the step produces. Running
    it first lets a story in the same step consume ``open_database`` under acceptance; it is
    idempotent, so a resumed step regenerates the same package. Copying the shipped engines and
    generating the schema module here is what makes the declaration the source of the persistence layer rather than a description
    checked against one a build agent wrote from prose.
    """
    database_path = blueprint_dir / "DATABASE.md"
    if not database_path.is_file():
        return ()
    from drydock.database_changeset import effective_text, migrate_store

    try:
        # Refit change sets (RS-14): DATABASE.md stays the frozen baseline. The store is migrated
        # by the step's change sets, and the package is generated from the baseline plus every
        # built change set plus the step's own, so no agent edits generated persistence.
        before, _built, pending = effective_database(
            blueprint_dir, target_dir / "MANIFEST.md", change_sets
        )
        text = effective_text(before, pending)
        applied = migrate_store(build_dir / DEFAULT_DSN, before, pending) if pending else []
        if applied:
            _emit(on_text, "persistence: change set applied to store: " + ", ".join(applied))
        written = write_persistence_package(blueprint_dir, build_dir, text=text)
        if not written:
            return ()
        tables = sqlite_schema_tables(text)
        contract = parse_database_contract(text)
    except SpecificationError as exc:
        # The schema story just closed on a declaration nothing can generate from. Continuing
        # would let every later story build against a persistence layer that does not exist.
        raise SpecificationError(f"persistence: not generated — {exc}") from exc
    application = apply_schema(build_dir)
    if application is not None:
        if not application.applied:
            raise SpecificationError(f"persistence: {application.detail}")
        evidence_dir = target_dir / "evidence"
        evidence_dir.mkdir(parents=True, exist_ok=True)
        (evidence_dir / "persistence-verification.json").write_text(
            application.detail + "\n", encoding="utf-8"
        )
        _emit(on_text, "persistence: schema applied and runtime catalog/count probes passed")
    return written + record_derived_indexes(
        derived_indexes(tables, contract), target_dir=target_dir
    )


def _build_target(
    target: str,
    target_dir: Path,
    *,
    build_dir: Path | None = None,
    runner: RunnerFn | None = None,
    on_text: TextCallback | None = None,
    on_step: Callable[[BuildStepResult], None] | None = None,
    model: str | None = None,
    llm_provider: str | None = None,
    log_dir: Path | None = None,
    step_id: str | None = None,
    story_id: str | None = None,
    reset: bool = False,
    dry_run: bool = False,
    show_prompt: bool = False,
    repair_attempts: int = DEFAULT_REPAIR_ATTEMPTS,
    dependency_registry_client: RegistryClient | None = None,
    ungate: bool = False,
    override: bool = False,
    _refit=None,
    _speckit_pins: BuildPins | None = None,
    _lineage: BuildLineage | None = None,
    _normalize_order: bool = False,
) -> BuildResult:
    """Build every currently buildable step, stopping at acceptance review gates.

    Application changes and Target evidence are checkpointed after each execution and
    step. Existing changes receive a separate baseline checkpoint before attribution.
    """
    run = runner if runner is not None else run_prompt
    waivers: list[WaivedGate] = []
    verify_sources = _speckit_pins.verify if _speckit_pins is not None else lambda: None
    verify_sources()

    manifest_path = target_dir / "MANIFEST.md"
    if not manifest_path.is_file():
        raise SpecificationError(
            f"MANIFEST.md not found: {manifest_path}\n  Run: drydock plan {target}"
        )

    from drydock.technology_stack import require_approved, require_database_connection

    require_approved(target_dir)
    require_database_connection(target_dir)

    # This guard precedes every state, error-record, asset, and reset mutation. Refit is the
    # exclusive reconciliation point for Blueprint drift; no build option may erase its evidence.
    blueprint_dir = blueprint_dir_for(target_dir)
    _ensure_applied_specs_current(manifest_path, blueprint_dir)

    # Build executes only a plan it can execute, judged by the check ``drydock plan`` ends on. A
    # criterion that cannot run fails in its own code before it reaches the product, so no build
    # can turn it green; a DATABASE.md that cannot be read generates no persistence layer for the
    # stories after it. Both are refused before anything is spent. A criterion that merely might
    # fail is graded as usual — only a defect in the criterion's own text is refused here.
    from drydock.plan_verify import render as render_verify
    from drydock.plan_verify import verify as verify_plan

    # A story with no criterion, or a declared repository operation none calls, is refused here
    # as well as by Plan: a Manifest approved past Plan's gate (Refit, a hand edit, an older plan)
    # would otherwise close that story on the builder's word, and 0/0 grades nothing.
    buildability = verify_plan(target, target_dir) if blueprint_dir.is_dir() else None
    if buildability is not None and not buildability.ok:
        raise SpecificationError(
            "Build refused: the plan cannot be built as written.\n" + render_verify(buildability)
        )

    verify_sources()
    # A build owns the current Target error record. Remove the prior run's recovery signal before
    # any new run is observed; a new terminal failure writes a fresh record below.
    if not dry_run:
        clear_error_record(target_dir)
        if _normalize_order:
            optimize_build_blocks(manifest_path)

    resolved_build_dir = build_dir or build_dir_for(target)
    lineage = _lineage or BuildLineage(target, target_dir, resolved_build_dir, on_text)

    # Full reset (``--reset`` with no selector): a clean slate. Reset every block to pending
    # and wipe the build directory before anything is staged or observed, so the rebuild
    # starts from scratch with no prior work to resume. Scoped resets (``--step``/``--story``
    # + ``--reset``) reset only the selected block and are applied after selection below.
    if reset and step_id is None and story_id is None:
        if dry_run:
            _emit(
                on_text,
                f"dry run: would reset all blocks to pending and wipe {resolved_build_dir}",
            )
        else:
            if target_dir.resolve().is_relative_to(resolved_build_dir.resolve()):
                raise SpecificationError("Full reset requires a build directory outside the Target")
            verify_sources()
            lineage.prepare()
            reset_count = reset_all_states(manifest_path)
            for child in resolved_build_dir.iterdir():
                if child.name == ".git":
                    continue
                if child.is_dir() and not child.is_symlink():
                    shutil.rmtree(child)
                else:
                    child.unlink()
            # Applied-spec provenance describes work that no longer exists: every block is
            # pending and the build directory is gone. Keeping the stamps would block the
            # rebuild on Blueprint drift against code that was just discarded.
            set_applied_specs(manifest_path, {})
            _emit(
                on_text,
                f"full reset: {reset_count} block(s) to pending; wiped {resolved_build_dir}",
            )

    if not dry_run:
        resolved_build_dir.mkdir(parents=True, exist_ok=True)
        evidence_dir = target_dir / "evidence"
        evidence_dir.mkdir(parents=True, exist_ok=True)
    else:
        evidence_dir = target_dir / "evidence"

    stack_dir = get_stack_dir()
    from drydock.question_gates import synchronize_manifest_question_gates

    synchronized_plan = synchronize_manifest_question_gates(
        manifest_path,
        blueprint_dir,
        persist=not dry_run,
        override=override,
        waivers=waivers,
    )
    for waived in waivers:
        _emit(on_text, waived.warning())
    if ungate:
        if dry_run:
            synchronized_plan, ungated_count = _ungate_acceptance_plan(synchronized_plan)
        else:
            ungated_count = _ungate_acceptance_failures(manifest_path)
            synchronized_plan = parse_build_plan(manifest_path)
        _emit(
            on_text,
            (
                f"ungate: released {ungated_count} acceptance node(s) as UNVERIFIED"
                if ungated_count
                else "ungate: no acceptance-only failure found"
            ),
        )

    # Place the imported build assets the Analysis marked `stage` before anything observes the
    # build directory. Acceptance checks run with the build directory as their working
    # directory, so a test kit that exists only in the prompt cannot be executed — and an agent
    # that finds it missing will author a substitute to satisfy an existence assertion.
    staged_assets: tuple[StagedAsset, ...] = ()
    if not dry_run:
        staged_assets, restaged = stage_build_assets(
            blueprint_dir, _source_roles(target_dir), resolved_build_dir
        )
        if staged_assets:
            _emit(on_text, f"staged build assets: {len(staged_assets)}")
        for path in restaged:
            _emit(on_text, f"restored modified build asset: {path}")
        from drydock.target_environment import seed_python_project
        from drydock.technology_stack import declared_language

        if declared_language(target_dir) == "python" and seed_python_project(
            resolved_build_dir, target
        ):
            _emit(on_text, "seeded standalone pyproject.toml")

    roots = StepRoots(
        target_dir=target_dir,
        blueprint_dir=blueprint_dir,
        stack_dir=stack_dir,
        rigging_dir=get_rigging_root(),
        speckit_dir=_speckit_pins.root if _speckit_pins is not None else None,
    )

    plan = synchronized_plan
    if step_id is not None:
        step_id = _resolve_step_selector(plan, step_id)
    if story_id is not None:
        story_id = _resolve_step_selector(plan, story_id)
        story_block = plan.by_id().get(story_id)
        if story_block is None or story_block.block_type not in {"story", "spike"}:
            raise SpecificationError(
                f"--story {story_id!r} is not a story or spike; use --step for a feature block"
            )
    if dry_run:
        _emit(on_text, "dry run: no reusable compacts are written")
    prompt = load_prompt(PROMPT_NAME)
    today = date.today().isoformat()
    if not dry_run:
        set_build_state(target_dir, "building")
        set_sub_state(target_dir, "running")

    preview_plan: BuildPlan | None = None
    scoped_selector = story_id if story_id is not None else step_id
    if reset and scoped_selector is not None:
        if dry_run:
            _emit(on_text, f"dry run: would reset {scoped_selector} and child ACs to pending")
            preview_plan = _preview_reset(parse_build_plan(manifest_path), scoped_selector)
        else:
            verify_sources()
            _reset_step_for_rebuild(manifest_path, scoped_selector)

    steps: list[BuildStepResult] = []
    # Criteria earlier blocks proved, and the set of them that was green when the previous block
    # finished. A block grades only its own stories, so without this a later block can silently
    # undo an earlier block's deliverable and nothing notices until final scoring — which is how
    # Toml shipped ten blocks with its decoder's argument guard deleted at block 3. Re-running the
    # proven set after each block turns that into a regression attributable to the block that
    # caused it, because nothing but that block ran in between.
    proven_checks: dict[str, ProgrammaticAcceptance] = {}
    proven_owner: dict[str, PlanBlock] = {}
    proven_green: set[str] = set()
    guard = 0
    while True:
        verify_sources()
        plan = preview_plan if preview_plan is not None else parse_build_plan(manifest_path)
        unit = _select_build_unit(plan, step_id, target, story_id=story_id)
        if unit is None:
            break
        guard += 1
        if guard > len(plan.blocks) + 1:  # defensive; state always advances per step
            break

        reusable_compact_sources = reusable_build_compact_sources(plan, unit.steps, blueprint_dir)

        block_started = time.monotonic()
        block_started_at = _wall_time()
        assemblies = tuple(
            assemble_step(block, roots, compact_stack=compact_stack_for(plan, block))
            for block in unit.steps
        )
        regression_assemblies = tuple(
            assemble_step(block, roots, compact_stack=compact_stack_for(plan, block))
            for block in unit.already_verified
        )
        group = make_step_group(
            feature_id=unit.block_id if unit.is_group else None,
            name=unit.name,
            steps=assemblies,
        )
        story_points_summary = f"{group.total_story_points} SP"
        if group.story_point_savings:
            story_points_summary += f", saved {group.story_point_savings}"
        _emit(on_text, "")
        _emit(on_text, _block_header(unit.name, unit.block_id))
        _emit(
            on_text,
            f"kind: {unit.block_type} · {len(unit.steps)} run / "
            f"{len(unit.already_verified)} verified · {story_points_summary}",
        )
        _emit(on_text, f"workdir: {resolved_build_dir}")
        for stale in _stale_compact_warnings((*assemblies, *regression_assemblies)):
            _emit(on_text, stale)
        _emit(on_text, f"started at {block_started_at}")
        if unit.already_verified:
            _emit(
                on_text,
                "built: " + ", ".join(f"{v.name} ({v.block_id})" for v in unit.already_verified),
            )
        _emit(
            on_text,
            "run: " + ", ".join(f"{a.name} ({a.block_id})" for a in assemblies),
        )
        if unit.is_group:
            prompt_assembly = render_build_group_prompt_assembly(
                prompt.body,
                group,
                target=target,
                build_dir=resolved_build_dir,
                today=today,
                reusable_compacts=reusable_compact_sources,
                regression_steps=regression_assemblies,
                staged_assets=staged_assets,
            )
        else:
            prompt_assembly = render_build_prompt_assembly(
                prompt.body,
                assemblies[0],
                target=target,
                build_dir=resolved_build_dir,
                today=today,
                reusable_compacts=reusable_compact_sources,
                staged_assets=staged_assets,
            )
        commander_guidance = render_commander_guidance(
            load_decisions(target_dir / "DECISIONS.json")
        )
        if commander_guidance:
            prompt_assembly = PromptAssembly(
                parts=(
                    *prompt_assembly.parts,
                    part(
                        "Active Commander guidance",
                        "# Active Commander guidance\n\n" + commander_guidance + "\n",
                        kind="commander-guidance",
                    ),
                )
            )
        if dry_run:
            _emit(on_text, "-" * _RULE_WIDTH)
            _emit_dry_run_file_list(on_text, group)
            _emit(on_text, "-" * _RULE_WIDTH)
            _emit(on_text, "dry run: LLM execution skipped")
            _emit(
                on_text,
                (
                    "dry run prompt: assembled "
                    f"{prompt_assembly.total_bytes} B  "
                    f"~{prompt_assembly.total_tokens_estimate} tok  "
                    f"parts={len(prompt_assembly.records())}"
                ),
            )
            if show_prompt:
                _emit(on_text, "dry run prompt begin")
                _emit(on_text, prompt_assembly.rendered_text.rstrip())
                _emit(on_text, "dry run prompt end")
            else:
                _emit(on_text, "dry run prompt: hidden; use --show-prompt to print it")
            _emit(on_text, "result: dry-run complete")
            for block, assembly in zip(unit.steps, assemblies):
                step_result = BuildStepResult(
                    block_id=block.block_id,
                    name=block.name,
                    block_type=block.block_type,
                    status="dry-run",
                    state=block.state,
                    story_points=assembly.total_story_points,
                    prompt=prompt_assembly.rendered_text,
                )
                steps.append(step_result)
                if on_step is not None:
                    on_step(step_result)
            break
        verify_sources()
        if _refit is not None:
            _refit.run_id = lineage.run_id
        pinned_checks = _refit.begin(unit.steps) if _refit is not None else None
        story_by_check: dict[str, PlanBlock] = {}
        story_by_source_check: dict[tuple[str, str], PlanBlock] = {}
        gathered_checks: list[ProgrammaticAcceptance] = []
        # A spec whose acceptance container cannot be read grades nothing. That silently lowers
        # the criterion count for the unit, so it is announced on every build that touches the
        # file rather than left for the operator to notice as an absence.
        acceptance_defects: list[str] = []
        graded_blocks = (*unit.steps, *unit.already_verified)
        for block in graded_blocks:
            for check in programmatic_acceptance_for_step(
                block, blueprint_dir, defects=acceptance_defects
            ):
                gathered_checks.append(check)
                story_by_check[check.check_id] = block
                story_by_source_check[(check.source, check.check_id)] = block
        if acceptance_defects and on_text is not None:
            for message in dict.fromkeys(acceptance_defects):
                on_text(f"[build] WARNING {message}\n")
        checks = tuple(gathered_checks)
        if pinned_checks is not None:
            owners = {check.source: story_by_check[check.check_id] for check in checks}
            if _speckit_pins is not None and _speckit_pins.revision is not None:
                for owner in _speckit_pins.revision.owners:
                    if (block := plan.by_id().get(owner.node)) is not None:
                        owners[owner.path.removeprefix("blueprint/")] = block
            checks = pinned_checks
            story_by_check = {
                check.check_id: owners.get(check.source, unit.steps[0]) for check in checks
            }
            story_by_source_check = {
                (check.source, check.check_id): story_by_check[check.check_id] for check in checks
            }
        # Every finished block's criteria join the sweep, not only those this invocation proved:
        # the outer loop starts a new build per pass, and an in-memory set alone would sweep
        # nothing a previous pass delivered. The lineage says which were green when last run.
        graded_ids = {block.block_id for block in graded_blocks}
        finished = [
            block
            for block in plan.blocks
            if block.state in FINISHED_STATES and block.block_id not in graded_ids
        ]
        if finished and _refit is None:
            history = acceptance_history(target_dir)
            seeded: dict[str, ProgrammaticAcceptance] = {}
            for block in finished:
                for check in programmatic_acceptance_for_step(block, blueprint_dir, defects=[]):
                    if check.check_id in proven_checks or check.check_id in seeded:
                        continue
                    seeded[check.check_id] = check
                    proven_owner[check.check_id] = block
                    past = history.get(check.check_id)
                    if past is not None and past.last_outcome == OUTCOME_PASS:
                        proven_green.add(check.check_id)
            unrunnable = excluded_criteria(
                read_acceptance_status(target_dir / "evidence"), seeded.values()
            )
            proven_checks.update(
                (check_id, check)
                for check_id, check in seeded.items()
                if check_id not in unrunnable
            )
        # A criterion that invokes a staged asset without the environment that asset declares
        # required cannot be satisfied by any build: a repair pass may not rewrite a criterion,
        # and the asset is restored before grading. Left alone it spends the whole repair budget
        # against an assertion nothing can move, and then reports the result as a product defect.
        # Supply the environment here, in memory, for this grading only — the criterion then runs
        # and yields a real verdict, which is strictly more evidence than reporting it unverified.
        # Nothing is cached: this is recomputed from the criterion text on every build, so a
        # repaired Blueprint simply stops producing repairs.
        staged_asset_text = read_staged_assets(blueprint_dir)
        checks, env_repairs, env_shortfalls = repair_staged_asset_env(checks, staged_asset_text)
        if env_repairs or env_shortfalls:
            regression_repaired, _, _ = repair_staged_asset_env(
                tuple(proven_checks.values()), staged_asset_text
            )
            proven_checks = {check.check_id: check for check in regression_repaired}
            record_acceptance_env_decisions(
                env_repairs,
                env_shortfalls,
                target_dir=target_dir,
                story_for={check_id: block.block_id for check_id, block in story_by_check.items()},
            )
            for repair in env_repairs:
                _emit(
                    on_text,
                    f"ac-env: {repair.check_id} calls {repair.asset} without {repair.name} — "
                    f"supplied {repair.name}={repair.value} from the {repair.origin} "
                    f"(recorded in DECISIONS.json; repair {repair.source})",
                )
            for shortfall in env_shortfalls:
                _emit(on_text, f"ac-env: {shortfall.check_id} {shortfall.reason} — UNVERIFIED")
        unresolved_env_checks = {shortfall.check_id for shortfall in env_shortfalls}
        # A step runs only its own criteria; earlier steps' criteria are not re-run
        # (Ed, 2026-11-03). The sweep machinery below stays inert with an empty set.
        regression_checks: tuple[ProgrammaticAcceptance, ...] = ()
        # Criteria owned by the stories being built now. Only these may be recorded as
        # baseline-green: a criterion carried in from an earlier block is green because that
        # block proved it, which is the opposite of the claim ``prepassed`` makes.
        owned_check_ids = {
            check.check_id
            for check in checks
            if (owner := story_by_check.get(check.check_id)) is not None
            and owner.block_id in {block.block_id for block in unit.steps}
        }
        # The governed contract is read once per unit, from the Target root. Absent, every
        # block in this unit will close ``implemented``: model-authored criteria still run and
        # still drive repair, but nothing that could establish authority is present to verify.
        acceptance_contract = load_contract(target_dir)
        if acceptance_contract.declared:
            covered = sum(
                1
                for block in unit.steps
                if acceptance_contract.story_gate_for(*_story_ids(block), block.block_id)
            )
            _emit(
                on_text,
                f"governed acceptance: {covered}/{len(unit.steps)} "
                f"{'story' if len(unit.steps) == 1 else 'stories'} carry a governed gate",
            )
            # Guidance keyed to a story id the plan never produced gates nothing at all, and it
            # does so silently — the story ids are model-chosen, so a Commander writing the
            # guidance against a previous run's names is the expected way to get this wrong.
            known_ids = {block.block_id for block in plan.blocks} | {
                story for block in plan.blocks for story in _story_ids(block)
            }
            orphaned = sorted(set(acceptance_contract.story_gates) - known_ids)
            if orphaned:
                _emit(
                    on_text,
                    "governed acceptance: no story matches "
                    + ", ".join(orphaned)
                    + " — these story gates will never run",
                )
        unauthorized = []
        authorized_missing = []
        requirement_evidence: list[str] = []
        for check in checks:
            owner = story_by_source_check.get((check.source, check.check_id))
            current_approval = False
            for requirement in check.requirements:
                if requirement_available(requirement, resolved_build_dir):
                    requirement_evidence.append(
                        f"{check.source}#{check.check_id}: {requirement.kind}={requirement.name}; "
                        f"scope={requirement.scope}; authorization=existing Target environment"
                    )
                    continue
                authorization = authorization_for(
                    requirement,
                    target_dir=target_dir,
                    build_dir=resolved_build_dir,
                    current_manifest_approved=current_approval,
                )
                if authorization.authorized:
                    authorized_missing.append((check, requirement, authorization))
                    commander = (
                        f"; Commander text={authorization.commander_text}"
                        if authorization.commander_text
                        else ""
                    )
                    requirement_evidence.append(
                        f"{check.source}#{check.check_id}: {requirement.kind}={requirement.name}; "
                        f"scope={requirement.scope}; authorization={authorization.source}{commander}"
                    )
                else:
                    unauthorized.append((check, requirement))
        if unauthorized:
            for check, requirement in unauthorized:
                blueprint_path = blueprint_dir / check.source
                if blueprint_path.is_file():
                    record_requirement_decision(
                        target_dir,
                        check,
                        requirement,
                        story=owner.block_id if owner is not None else None,
                    )
            synchronize_manifest_question_gates(
                manifest_path,
                blueprint_dir,
                persist=not dry_run,
                override=override,
                waivers=waivers,
            )
            requirement_names = ", ".join(f"{r.kind}={r.name}" for _, r in unauthorized)
            if override:
                # The decision is still recorded — the authorization was never granted — but the
                # unit proceeds. An override run reaches for undeclared prerequisites, so it is
                # not hermetic; that is the cost of an unattended regression build.
                for check, requirement in unauthorized:
                    waived = WaivedGate(
                        kind=ACCEPTANCE_AUTHORIZATION,
                        subject=f"{check.source}#{check.check_id}",
                        detail=f"{requirement.kind}={requirement.name}",
                    )
                    waivers.append(waived)
                    _emit(on_text, waived.warning())
            else:
                _emit(
                    on_text,
                    "blocked/questions: acceptance prerequisite requires authorization — "
                    + requirement_names,
                )
                continue
        if authorized_missing:
            _emit(
                on_text,
                "authorized acceptance prerequisites pending Target provisioning: "
                + ", ".join(f"{r.kind}={r.name}" for _, r, _ in authorized_missing),
            )
        runtime_schema = None
        from drydock.build_baseline import observe_build_baselines

        pre_acceptance, empty_by_id = (
            observe_build_baselines(
                checks,
                missing=authorized_missing,
                build_dir=resolved_build_dir,
                target_dir=target_dir,
                blueprint_dir=blueprint_dir,
                staged=staged_assets,
                needs_verification=(
                    _refit.needs_verification if _refit is not None else lambda check: True
                ),
                observer=observe_programmatic_acceptance,
                empty_observer=observe_empty_baseline,
                known=_refit.known_baselines(checks) if _refit is not None else None,
            )
            if not dry_run
            else ((), {})
        )
        verify_sources()
        if _refit is not None:
            _refit.observe(pre_acceptance, lineage.run_id)
        # A baseline observation that died inside its own snippet is not a red baseline, and it
        # is not a reason to refuse the build either. It settles as UNVERIFIED wherever it is
        # read, so it costs the story nothing; the other assertions on the same story are still
        # worth running. Reported loudly so the author repairs the assertion.
        malformed = tuple(check for check in pre_acceptance if _malformed_verdict(check))
        if malformed:
            _emit(
                on_text,
                f"pre-ac: {len(malformed)} assertion"
                f"{'' if len(malformed) == 1 else 's'} fail in their own frame and will report "
                f"UNVERIFIED — repair the assertion in the Blueprint specification",
            )
            for check in malformed:
                _emit(on_text, f"  - {check.source} [{check.check_id}]: {check.error}")
        # Persist the baseline-green set for ``drydock score ac``, which grades a built tree and
        # so cannot observe it. Recording only — a criterion green here is either exercising
        # nothing or measuring a deliverable that legitimately already existed, and the baseline
        # cannot tell those apart, so failing on it would break correct builds.
        # Each criterion's baseline status is recorded for later blocks, ``score ac``, and AC
        # repair. A resumed block's tree already holds its own partial work, so a criterion green
        # now may be green because of it; the status recorded when the block first built stands.
        check_by_id = {check.check_id: check for check in checks}
        # The same criteria in an empty directory separate "passes with nothing" from "measures
        # what an earlier block delivered", which the current tree alone cannot.
        baseline_statuses = {
            observation.check_id: status
            for observation in pre_acceptance
            if (check := check_by_id.get(observation.check_id)) is not None
            and (
                status := classify_baseline(
                    observation, check, empty=empty_by_id.get(observation.check_id)
                )
            )
            is not None
        }
        if _refit is not None:
            baseline_statuses = _refit.verification(baseline_statuses)
        acceptance_statuses = (
            record_baseline_status(evidence_dir, baseline_statuses, resume=unit.resume)
            if not dry_run
            else baseline_statuses
        )
        prepassed_ids = recorded_prepassed_ids(
            acceptance_statuses,
            (check for check in checks if check.check_id in owned_check_ids),
        )
        excluded = excluded_criteria(acceptance_statuses, checks)
        if _refit is not None:
            refit_prepasses = {
                identity: entry
                for identity, entry in baseline_statuses.items()
                if entry.status in PREPASSED_STATUSES
            }
            prepassed_ids = frozenset(refit_prepasses)
            excluded.update(refit_prepasses)
        if excluded:
            _emit(
                on_text,
                "excluded: "
                + ", ".join(
                    f"{check_id} ({entry.status})" for check_id, entry in sorted(excluded.items())
                )
                + " — cannot measure the product; not run",
            )
        if pre_acceptance:
            baseline_red = sum(1 for check in pre_acceptance if not check.passed)
            weak_checks = [check.check_id for check in pre_acceptance if check.passed]
            vacuous_checks = [
                check.check_id
                for check in pre_acceptance
                if check.passed and not check.integrity_ok
            ]
            _emit(
                on_text,
                "pre-ac: "
                f"{baseline_red} red baseline · {len(weak_checks)} prepassed"
                + (f" · {len(vacuous_checks)} vacuous" if vacuous_checks else ""),
            )
            if vacuous_checks:
                _emit(on_text, "vacuous: " + ", ".join(vacuous_checks))
            remaining_weak = [check for check in weak_checks if check not in vacuous_checks]
            if remaining_weak:
                _emit(on_text, "prepassed: " + ", ".join(remaining_weak))
        persistence_written: tuple[Path, ...] = ()
        step_sets = step_change_sets(
            blueprint_dir,
            [name for step in unit.steps for name in step.fields.get("implements", ())],
        )
        if step_sets or any(
            "DATABASE.md" in step.fields.get("implements", ()) for step in unit.steps
        ):
            # Plan writes DATABASE.md and the builder writes no persistence code, so the package
            # is generated before the step runs. A story in the same step that consumes
            # ``open_database`` is accepted against it; nothing orders stories within a step.
            # Generated after the baseline, so DATABASE.md's own criteria are red before the
            # step that delivers them and can verify it.
            persistence_written = _write_persistence(
                blueprint_dir, resolved_build_dir, target_dir, on_text, step_sets
            )
            for written in persistence_written:
                _emit(on_text, f"persistence: wrote {_rel(written, target_dir)}")
        if _refit is not None:
            from drydock.refit_measurement import MEASUREMENT_CONTEXT

            MEASUREMENT_CONTEXT.set({**MEASUREMENT_CONTEXT.get(), "phase": "execution"})
        lineage.begin(unit.block_id, unit.name, unit.steps, assemblies)
        # Snapshot once before the first attempt so ``changed_files`` reflects everything
        # the block wrote across all passes.
        before_files = _snapshot_files(resolved_build_dir)

        base_model = model or prompt.model
        claude_session = (
            ClaudePromptSession()
            if (llm_provider or get_llm_provider()).lower() == "claude"
            else None
        )
        max_attempt = max(0, repair_attempts)
        attempt_records: list[AttemptRecord] = []
        reported_defective_ids: set[str] = set()
        gate_results: dict[str, GateResult] = {}
        # Consecutive flat passes. Reset by any pass that moves the deterministic acceptance
        # score, so progress/flat/progress/flat never accumulates into a stop.
        consecutive_stalls = 0
        # The last pass that was actually graded. Progress is measured against it, never against
        # an ungraded pass, whose empty record would turn real movement into a flat pass.
        last_measured: AttemptRecord | None = None
        # Passing cases per check at the last measurement: the base of each ``+N`` on ``status``.
        case_baseline: dict[str, int] = {}
        repair_case_baseline: dict[str, int] = {}
        # Loop invariant: each attempt runs one full LLM pass and grades it. A failed pass
        # whose classification is repairable, whose deterministic acceptance score improved,
        # and whose budget remains feeds its diagnostics back and re-runs against the persisted
        # partial work. Any other outcome (green, a terminal failure, or ``max_consecutive_stalls``
        # flat passes in a row) ends the loop. Progress is what buys another pass; the budget is
        # only the outer bound on how much progress is worth paying for.
        state = status = error = failure_detail = ""
        acceptance: tuple[AcceptanceRunResult, ...] = ()
        regressed_checks: tuple[AcceptanceRunResult, ...] = ()
        swept: tuple[AcceptanceRunResult, ...] = ()
        agent_report: tuple[str, str] | None = None
        changed_files: tuple[str, ...] = ()
        execution_id: str | None = None
        summary = ""
        result: object | None = None
        feedback_checks: tuple[AcceptanceRunResult, ...] = ()
        seed_feedback: str | None = None
        dependency_overrides: tuple[str, ...] = ()
        # A step whose every story implements only DATABASE.md has no code for an agent to
        # write: the package was generated above. Its criteria are graded directly. A model
        # call here could only report that it wrote nothing (ReadingList 20261022.231143).
        generated_only = bool(persistence_written) and _generated_only(unit)
        # A story whose own criteria all show existing behavior (red on the empty tree, green on
        # this one) is already delivered: it is graded and closed with no agent call.
        presatisfied_unit = (
            not generated_only
            and not unit.resume
            and not dry_run
            and not excluded
            and presatisfied(
                acceptance_statuses,
                (check for check in checks if check.check_id in owned_check_ids),
            )
        )
        if presatisfied_unit:
            # A governed gate outranks the criteria: a red gate means the story is not delivered.
            for gated_block in unit.steps:
                stage = acceptance_contract.story_gate_for(
                    *_story_ids(gated_block), gated_block.block_id
                )
                if stage is None:
                    continue
                stage_name, argv = stage
                gate = run_gate(stage_name, argv, build_dir=resolved_build_dir)
                gate_results[gated_block.block_id] = gate
                _emit(on_text, f"gate: {gate.rendered}")
            if any(gate.blocks for gate in gate_results.values()):
                presatisfied_unit = False
                gate_results = {}
        if generated_only or presatisfied_unit:
            _snapshot_store(resolved_build_dir, target_dir, unit.block_id, on_text)
            acceptance = _run_valid_criteria(
                checks,
                excluded,
                lambda selected: _settle_empty_selections(
                    run_programmatic_acceptance(
                        selected,
                        build_dir=resolved_build_dir,
                        target_dir=target_dir,
                        blueprint_dir=blueprint_dir,
                        strict_target=True,
                    )
                ),
            )
            verify_sources()
            failed_checks = tuple(
                check for check in acceptance if _drives_repair(check) and not check.skipped
            )
            if failed_checks:
                state, status = "closed/failed", "failed"
                error = "programmatic acceptance failed: " + ", ".join(
                    check.check_id for check in failed_checks
                )
                failure_detail = _render_ac_failure_chain(unit, failed_checks, story_by_check)
            elif not acceptance:
                # Nothing graded means nothing verified, and no repair can author a criterion.
                state, status = "closed/failed", "failed"
                error = "no acceptance criteria graded"
                failure_detail = (
                    f"{unit.block_id} ran no criteria; author them in its Blueprint with "
                    f"`drydock plan {target}`"
                )
            elif _unverified_finding(acceptance, prepassed_ids) is not None:
                state, status, error, failure_detail = "closed/implemented", "built", None, ""
            else:
                state, status, error, failure_detail = "closed/verified", "built", None, ""
            _emit(
                on_text,
                f"{'presatisfied' if presatisfied_unit else 'generated'}: {unit.block_id} has "
                f"no agent work — {len(acceptance) - len(failed_checks)}/{len(acceptance)} "
                "criteria pass",
            )
            if presatisfied_unit:
                lineage.record(
                    started_at=lineage_now(),
                    result=None,
                    attempt=None,
                    status="presatisfied" if not failed_checks else "failed",
                    event="presatisfied",
                    details={
                        "acceptance": acceptance,
                        "pre_acceptance": pre_acceptance,
                        "error": error,
                    },
                )
        elif unit.resume:
            # A resumed step keeps its prior partial work in the build directory. Re-run its
            # acceptance live so the first pass is seeded with the real, current failure — the
            # same feedback repair passes use — rather than a clean prompt that must rediscover
            # it. If the checks already pass (a step fixed out of band), close green with no
            # LLM pass.
            resume_live = _run_valid_criteria(
                checks,
                excluded,
                lambda selected: _settle_empty_selections(
                    run_programmatic_acceptance(
                        selected,
                        build_dir=resolved_build_dir,
                        target_dir=target_dir,
                        blueprint_dir=blueprint_dir,
                        strict_target=True,
                    )
                ),
            )
            resume_failed = tuple(
                check for check in resume_live if _drives_repair(check) and not check.skipped
            )
            case_baseline = _passed_case_counts(resume_live)
            if not resume_failed:
                acceptance = resume_live
                unexamined_resume = _unverified_finding(resume_live, prepassed_ids) is not None
                state = "closed/implemented" if unexamined_resume else "closed/verified"
                status, error, failure_detail = "built", None, ""
                _emit(
                    on_text,
                    "resume: acceptance settled UNVERIFIED — no rebuild needed"
                    if unexamined_resume
                    else "resume: acceptance already green — no rebuild needed",
                )
            else:
                seed_feedback = _render_repair_feedback(
                    unit,
                    resume_failed,
                    None,
                    (),
                    story_by_check,
                    failure_logs=_write_failure_logs(
                        evidence_dir / "repair" / unit.block_id, resume_failed
                    ),
                )
                feedback_checks = resume_failed
                _emit(
                    on_text,
                    f"resume: seeding first pass with {len(resume_failed)} failing check(s)",
                )
        attempt = 0
        while True:
            if generated_only or presatisfied_unit or (unit.resume and seed_feedback is None):
                # Resume found the step already green, or the step is generated: skip the build
                # and grade what exists.
                break
            if attempt == 0:
                active_assembly = (
                    _repair_prompt_assembly(prompt_assembly, seed_feedback)
                    if seed_feedback is not None
                    else prompt_assembly
                )
                attempt_model = base_model
            else:
                attempt_model = base_model
                # A regression the sweep found is Drydock's measurement, not the agent's report,
                # even when every check the block owns passed.
                failing = len(feedback_checks) + len(regressed_checks)
                _emit(
                    on_text,
                    f"repair: attempt {attempt}/{max_attempt} · "
                    f"{failing or 'agent-reported'} failing check(s)"
                    + (f" ({len(regressed_checks)} regressed)" if regressed_checks else ""),
                )
                # Claude resumes the block session, so every prior repair instruction stays in
                # the conversation prefix and this pass is a strict append. Other providers start
                # each call fresh: stacking earlier passes would only resend stale tallies and
                # notes, so the latest feedback replaces them on the base prompt.
                active_assembly = _repair_prompt_assembly(
                    active_assembly if claude_session is not None else prompt_assembly,
                    _render_repair_feedback(
                        unit,
                        feedback_checks,
                        agent_report,
                        changed_files,
                        story_by_check,
                        regressed_checks,
                        failure_logs=_write_failure_logs(
                            evidence_dir / "repair" / unit.block_id,
                            (*feedback_checks, *regressed_checks),
                        ),
                        case_baseline=repair_case_baseline,
                    ),
                )
            if attempt == 0:
                # The block header prints once; each call beneath it is one ``[call N/M]`` step.
                _emit(
                    on_text,
                    f'BLOCK {unit.block_id}  name="{unit.name}"  calls_max={max_attempt + 1}',
                )
                for block in unit.steps:
                    _emit(on_text, f'  story={block.block_id}  "{block.name}"')
                if unit.already_verified:
                    _emit(
                        on_text,
                        "  gates=" + ",".join(block.block_id for block in unit.already_verified),
                    )
                call_kind = "resume" if unit.resume else "initial"
            else:
                call_kind = f"repair({attempt}/{max_attempt})"
            call_line = (
                f"  [call {attempt + 1}/{max_attempt + 1}]  kind={call_kind}  "
                f"llm={llm_provider}/{attempt_model or '-'}"
            )
            _emit(on_text, call_line)
            _emit(on_text, f"{_clock()}  calling {llm_provider}/{attempt_model or '-'} …")
            if _refit is not None and attempt > 0 and getattr(_refit, "failed_diff", ""):
                active_assembly = _repair_prompt_assembly(
                    active_assembly,
                    "The failed candidate was restored to its prior baseline. Reapply useful changes from this failed diff:\n"
                    + _refit.failed_diff,
                )
            verify_sources()
            execution_started_at = lineage_now()
            agent_store = AgentStore(resolved_build_dir, target_dir)
            try:
                if attempt > 0 and (_refit is None or _refit.speckit_sqlite is None):
                    # Versioned Spec Kit SQLite already restores the copy's own private step
                    # snapshot. A Target-wide snapshot may belong to a different copy.
                    # A retry starts from the store the step last landed on, not from whatever
                    # the failed pass or its acceptance left behind.
                    restored = restore_last_good(resolved_build_dir, target_dir)
                    if restored.detail:
                        raise RuntimeError(restored.detail)
                    if restored.ok:
                        _emit(on_text, f"state: store restored from {restored.path.name}")
                runner_kwargs: dict[str, object] = {
                    "llm": llm_provider,
                    "model": attempt_model,
                    "command_name": "build",
                    "parameters": {
                        "step": unit.block_id,
                        "step_type": unit.block_type,
                        "steps": tuple(block.block_id for block in unit.steps),
                        "attempt": attempt,
                        "build_run_id": lineage.run_id,
                        "build_step_id": lineage.context["step_id"],
                    },
                    "allow_tools": True,
                    "log_dir": log_dir,
                    "target": target,
                    "on_text": None,
                    "announce": False,
                    "announce_completion": False,
                    "prompt_assembly": active_assembly,
                }
                if claude_session is not None:
                    runner_kwargs.update(
                        claude_session.invocation(
                            active_assembly.rendered_text,
                            attempt_model,
                        )
                    )
                with agent_store:
                    if agent_store.environment:
                        runner_kwargs["environment"] = agent_store.environment
                        _emit(on_text, "state: agent tests use a fresh disposable SQLite store")
                    result = run(
                        active_assembly.rendered_text,
                        resolved_build_dir,
                        **runner_kwargs,
                    )
            except Exception as exc:
                verify_sources()
                evidence_path = evidence_dir / f"{unit.block_id}.md"
                state_fault = not agent_store.ready or bool(agent_store.violation)
                detail = agent_store.violation or str(exc)
                write_error_record(
                    target_dir,
                    command="build",
                    phase="managed state precheck" if state_fault else "LLM execution",
                    classification="test store isolation failed"
                    if state_fault
                    else "LLM execution failed",
                    detail=detail,
                    evidence=evidence_path,
                    recovery=(
                        persistence_recovery(target, database_owner(plan), detail)
                        if state_fault
                        else f"Inspect the execution evidence, then run: drydock build {target}"
                    ),
                    state="Error",
                )
                from drydock.quarterdeck_state import refresh_commanders_chair as _refresh_chair

                _refresh_chair(target_dir)
                lineage.record(
                    started_at=execution_started_at,
                    result=None,
                    attempt=attempt,
                    status="error",
                    event="execution_error",
                    details={
                        "error": str(exc),
                        "model": attempt_model,
                        "llm": llm_provider,
                        "evidence": evidence_path,
                    },
                )
                raise
            verify_sources()
            if _refit is not None:
                lineage.record(
                    started_at=execution_started_at,
                    result=result,
                    attempt=attempt,
                    status="candidate",
                    event="candidate_prepared",
                    details={"pinned": _refit.pin},
                )
            after_files = _snapshot_files(resolved_build_dir)
            changed_files = _written_files(before_files, after_files)

            ok = bool(getattr(result, "ok", False))
            summary = str(getattr(result, "text", "") or "")
            execution_id = getattr(result, "execution_id", None)
            returncode = getattr(result, "returncode", None)
            execution_bits = [f"result={'ok' if ok else 'failed'}"]
            if returncode is not None:
                execution_bits.append(f"rc={returncode}")
            if execution_id:
                execution_bits.append(f"execution={execution_id}")
            record = getattr(result, "record", None)
            job = record.get("job") if isinstance(record, dict) else None
            escalation = (job or {}).get("parameters", {}).get("escalation")
            if escalation:
                execution_bits.append(str(escalation))
            _emit(on_text, "    " + "  ".join(execution_bits))
            notice = calibration_notice(log_dir) if log_dir is not None else None
            if notice:
                _emit(on_text, "    " + notice)
            # Token accounting is not build progress. The execution's own ``.llm.log`` already
            # carries it, and the receipt links that log beside the command's streams.
            token_line = format_token_summary(getattr(result, "stats", None), llm=llm_provider)
            if token_line:
                artifacts = getattr(result, "artifacts", None)
                if artifacts is not None and hasattr(artifacts, "record_activity"):
                    artifacts.record_activity(f"  tokens: {token_line}")
            state, status, error, failure_detail = _build_outcome(
                summary,
                ok=ok,
                wrote_files=changed_files,
                stderr=str(getattr(result, "stderr", "") or ""),
                provider_error=_result_provider_error(result),
            )
            if agent_store.violation:
                state, status = "closed/failed", "failed"
                error, failure_detail = "managed-state violation", agent_store.violation
            # A build agent's self-declared FAILURE is advisory, not authoritative. When the
            # block carries programmatic acceptance criteria, including an unchanged tree,
            # the deterministic gate below decides the outcome and produces a measured result.
            # This stops an agent from failing a block whose own acceptance criteria it actually
            # met by editorializing about work that is not this block's definition of done. With
            # no checks to measure, the self-report stands; hard failures (sandbox, token limit,
            # non-zero exit, empty/no output) are not prefixed ``agent-reported failure`` and
            # stay terminal.
            # An agent that stopped its own verification command said nothing about the code, so
            # it is graded the same way: skipping acceptance there left the next repair pass with
            # no failing checks and the stall counter comparing against an unmeasured call
            # (CommonMark 20261025.023211, call 3).
            agent_report = None
            if (
                status == "failed"
                and (error or "").startswith((
                    _AGENT_REPORTED_PREFIX,
                    INTERRUPTED_VERIFICATION_PREFIX,
                ))
                and checks
            ):
                agent_report = _parse_agent_failure(summary)
                _emit(
                    on_text,
                    (
                        "agent interrupted its own verification (advisory) "
                        if (error or "").startswith(INTERRUPTED_VERIFICATION_PREFIX)
                        else "agent self-reported failure (advisory) "
                    )
                    + "— deterministic acceptance is authoritative",
                )
                state, status, error, failure_detail = "", "", None, ""
            elif status == "failed" and (error or "").startswith(_AGENT_REPORTED_PREFIX):
                # A surviving agent-reported failure without checks carries the note
                # into the repair feedback so a rerun sees what the agent claimed went wrong.
                agent_report = _parse_agent_failure(summary)
            # An empty file delta is measured by content hash, so a step that rewrites an
            # already-correct file with identical bytes reports zero changes while having done
            # exactly the right thing. Treating that as terminal skips acceptance entirely,
            # which also discards the agent's ``AC_BROKEN`` evidence. With checks to
            # measure, let the deterministic gate decide; with none, an agent that changed
            # nothing has genuinely produced nothing and the failure stands.
            if status == "failed" and error == _NO_FILES_WRITTEN and checks:
                _emit(
                    on_text,
                    "no files changed (advisory) — deterministic acceptance is authoritative",
                )
                state, status, error, failure_detail = "", "", None, ""
            if changed_files:
                preview = ", ".join(changed_files[:5])
                suffix = "" if len(changed_files) <= 5 else f", ... (+{len(changed_files) - 5})"
                _emit(on_text, f"files: {len(changed_files)} changed — {preview}{suffix}")
            else:
                _emit(on_text, "files: 0 changed")

            # Restore any staged asset the step rewrote, before acceptance runs. A step that
            # edits its own test kit would otherwise be graded against a test suite of its own
            # making. The snapshot above already recorded the write, so evidence survives it.
            if staged_assets and status != "failed":
                tampered = verify_staged_assets(staged_assets, resolved_build_dir)
                if tampered:
                    state, status = "closed/failed", "failed"
                    error = "staged build asset modified: " + ", ".join(tampered)
                    failure_detail = (
                        "The step rewrote imported build assets, which have been restored from "
                        "the Blueprint. Staged assets are read-only inputs.\n  "
                        + "\n  ".join(tampered)
                    )
                    _emit(on_text, f"staged asset modified — {len(tampered)} restored")

            acceptance = ()
            if status != "failed":
                try:
                    dependency_gate = check_python_dependency_manifests(
                        resolved_build_dir,
                        changed_files,
                        client=dependency_registry_client,
                        today=date.today(),
                    )
                except Exception as exc:
                    state, status = "closed/failed", "failed"
                    error = "dependency legitimacy gate failed: registry lookup error"
                    failure_detail = str(exc)
                else:
                    if dependency_gate.blocked:
                        remaining_issues = []
                        overrides = []
                        for issue in dependency_gate.issues:
                            declared = next(
                                (
                                    requirement
                                    for check in checks
                                    for requirement in check.requirements
                                    if requirement.kind == "python-package"
                                    and canonicalize_package_name(requirement.name)
                                    == issue.normalized_name
                                ),
                                None,
                            )
                            requirement = declared or AcceptanceRequirement(
                                "python-package", issue.package_name, "runtime"
                            )
                            authorization = authorization_for(
                                requirement,
                                target_dir=target_dir,
                                build_dir=resolved_build_dir,
                            )
                            if authorization.authorized and authorization.commander_text:
                                overrides.append(
                                    f"{issue.package_name}: {issue.verdict}; overridden by "
                                    f"{authorization.source}: {authorization.commander_text}"
                                )
                            else:
                                remaining_issues.append(issue)
                        dependency_overrides = tuple(overrides)
                        if dependency_overrides:
                            for override in dependency_overrides:
                                _emit(on_text, "dependency override: " + override)
                        dependency_gate = DependencyGateResult(
                            dependency_gate.scanned_files,
                            dependency_gate.checked_dependencies,
                            tuple(remaining_issues),
                        )
                    if dependency_gate.blocked:
                        state, status = "closed/failed", "failed"
                        error, failure_detail = _dependency_gate_failure(dependency_gate)
                        _emit(
                            on_text,
                            f"dependency gate failed — {len(dependency_gate.issues)} issue(s)",
                        )
                    else:
                        provisioning_result = "not required"
                        if _refit is not None:
                            from drydock.target_environment import synchronize_python_environment

                            try:
                                synchronize_python_environment(resolved_build_dir)
                            except SpecificationError as exc:
                                state, status = "closed/failed", "failed"
                                error = "acceptance environment provisioning failed"
                                failure_detail = str(exc)
                        missing_after_build = [
                            requirement
                            for check in checks
                            for requirement in check.requirements
                            if status != "failed"
                            and not requirement_available(requirement, resolved_build_dir)
                        ]
                        if any(item.kind == "python-package" for item in missing_after_build):
                            provisioned = provision_uv_environment(resolved_build_dir)
                            if provisioned.interpreter is None:
                                state, status = "closed/failed", "failed"
                                error = "acceptance environment provisioning failed"
                                failure_detail = provisioned.detail
                            else:
                                provisioning_result = provisioned.provisioning_result
                                _emit(
                                    on_text,
                                    f"acceptance environment: {provisioned.provisioning_result}",
                                )
                        unavailable_after_provision = [
                            item
                            for item in missing_after_build
                            if not requirement_available(item, resolved_build_dir)
                        ]
                        if unavailable_after_provision and status != "failed":
                            state, status = "closed/failed", "failed"
                            error = "authorized acceptance prerequisite unavailable"
                            failure_detail = unavailable_requirement_detail(
                                checks, unavailable_after_provision, resolved_build_dir
                            )
                        if status != "failed":
                            _snapshot_store(resolved_build_dir, target_dir, unit.block_id, on_text)
                        tree_before_acceptance = (
                            _snapshot_files(resolved_build_dir) if status != "failed" else {}
                        )
                        acceptance = (
                            _run_valid_criteria(
                                checks,
                                excluded,
                                lambda selected: _settle_empty_selections(
                                    run_programmatic_acceptance(
                                        selected,
                                        build_dir=resolved_build_dir,
                                        target_dir=target_dir,
                                        blueprint_dir=blueprint_dir,
                                        strict_target=True,
                                    )
                                ),
                            )
                            if status != "failed"
                            else ()
                        )
                        if acceptance:
                            acceptance = tuple(
                                replace(item, provisioning_result=provisioning_result)
                                for item in acceptance
                            )
                        # A criterion whose staged-asset environment could not be resolved never
                        # reaches the code under test, whatever its exit status. Settle it as
                        # UNVERIFIED so it neither drives a repair pass nor is charged to the
                        # product; the decision recorded above carries the repair back to the
                        # author.
                        if unresolved_env_checks and acceptance:
                            acceptance = tuple(
                                replace(item, skipped=True)
                                if item.check_id in unresolved_env_checks and not item.passed
                                else item
                                for item in acceptance
                            )
                        skipped_checks = tuple(check for check in acceptance if check.skipped)
                        if skipped_checks:
                            record_skipped_acceptance_decisions(
                                tuple(
                                    (
                                        check,
                                        next(
                                            item
                                            for item in checks
                                            if item.check_id == check.check_id
                                        ),
                                        (
                                            owner.block_id
                                            if (
                                                owner := story_by_source_check.get((
                                                    check.source,
                                                    check.check_id,
                                                ))
                                            )
                                            is not None
                                            else None
                                        ),
                                    )
                                    for check in skipped_checks
                                ),
                                target_dir=target_dir,
                            )
                        acceptance, flaky_ids = _settle_flaky(
                            acceptance,
                            checks,
                            rerun=lambda selected: _settle_empty_selections(
                                run_programmatic_acceptance(
                                    selected,
                                    build_dir=resolved_build_dir,
                                    target_dir=target_dir,
                                    blueprint_dir=blueprint_dir,
                                    strict_target=True,
                                )
                            ),
                            tree_before=tree_before_acceptance,
                            snapshot=lambda: _snapshot_files(resolved_build_dir),
                        )
                        for check in checks:
                            if check.check_id in flaky_ids:
                                excluded = {
                                    **excluded,
                                    check.check_id: CriterionStatus(
                                        STATUS_FLAKY, ERROR_VERDICT_CHANGED, "", ""
                                    ),
                                }
                                record_status(
                                    evidence_dir,
                                    check,
                                    STATUS_FLAKY,
                                    ERROR_VERDICT_CHANGED,
                                    "failed, then passed on an unchanged build tree",
                                )
                        if flaky_ids:
                            _emit(
                                on_text,
                                "flaky: " + ", ".join(flaky_ids) + " — verdict changed on an "
                                "unchanged build tree; settled UNVERIFIED, repair the criterion",
                            )
                        # A criterion that missed its expectation splits two ways. If its
                        # expected value is one it could not have invented, the miss is evidence
                        # about the product and fails the block. If the author re-typed the
                        # expected bytes by hand, the miss is as likely to be the criterion's
                        # fault, so it settles DISPUTED: reported in full, charged to nothing.
                        missed = tuple(
                            check for check in acceptance if not check.passed and not check.skipped
                        )
                        failed_checks = tuple(check for check in missed if check.binding)
                        disputed_checks = tuple(check for check in missed if not check.binding)
                        if failed_checks:
                            undeclared = next(
                                (
                                    (check, requirement)
                                    for check in failed_checks
                                    if (
                                        requirement := discover_missing_requirement(
                                            check.stderr, build_dir=resolved_build_dir
                                        )
                                    )
                                    is not None
                                    and all(
                                        declared.kind != requirement.kind
                                        or declared.name != requirement.name
                                        for declared in next(
                                            item
                                            for item in checks
                                            if item.check_id == check.check_id
                                        ).requirements
                                    )
                                ),
                                None,
                            )
                            if undeclared is not None and not is_automatic_test_requirement(
                                undeclared[1]
                            ):
                                failed_result, requirement = undeclared
                                declared_check = next(
                                    item
                                    for item in checks
                                    if item.check_id == failed_result.check_id
                                )
                                owner = story_by_source_check.get((
                                    declared_check.source,
                                    declared_check.check_id,
                                ))
                                record_requirement_decision(
                                    target_dir,
                                    declared_check,
                                    requirement,
                                    story=owner.block_id if owner is not None else None,
                                )
                                synchronize_manifest_question_gates(
                                    manifest_path,
                                    blueprint_dir,
                                    persist=True,
                                    override=override,
                                    waivers=waivers,
                                )
                                if override:
                                    waived = WaivedGate(
                                        kind=ACCEPTANCE_AUTHORIZATION,
                                        subject=(
                                            f"{declared_check.source}#{declared_check.check_id}"
                                        ),
                                        detail=(
                                            f"undeclared {requirement.kind}={requirement.name} "
                                            "discovered during acceptance"
                                        ),
                                    )
                                    waivers.append(waived)
                                    _emit(on_text, waived.warning())
                                    # The prerequisite is genuinely absent and acceptance has
                                    # already failed on it. Override makes that loud (a failure)
                                    # rather than parking the story on an unanswerable question.
                                    state, status = "closed/failed", "failed"
                                else:
                                    state, status = "blocked/questions", "blocked"
                                    error = "acceptance prerequisite requires authorization"
                                    failure_detail = (
                                        f"Undeclared {requirement.kind}={requirement.name} was "
                                        "discovered during acceptance. Partial work is preserved; "
                                        "answer the blocking DECISIONS.json authorization to "
                                        "resume this story."
                                    )
                                    _emit(on_text, "blocked/questions: " + failure_detail)
                            else:
                                state, status = "closed/failed", "failed"
                            # Keep the repairable prefix — a resource kill is still driven
                            # green by another informed pass — but name the category so the
                            # manifest finding does not read as an ordinary missed assertion.
                            if status != "blocked":
                                category = (
                                    " (resource exhaustion)"
                                    if any(_resource_verdict(check) for check in failed_checks)
                                    else ""
                                )
                                error = f"programmatic acceptance failed{category}: " + ", ".join(
                                    check.check_id for check in failed_checks
                                )
                                failure_detail = _render_ac_failure_chain(
                                    unit, failed_checks, story_by_check
                                )
                        elif status != "failed":
                            # No missed check verifies the block only when the checks ran. A
                            # gate that failed before them (an unavailable prerequisite, failed
                            # provisioning) left nothing measured; erasing it here closed FxRates
                            # 20261026.011843 block-3 verified with 20 criteria never executed.
                            state, status, error = "closed/verified", "built", None
                            failure_detail = ""
                        # ── Regression sweep ─────────────────────────────────────────────
                        #
                        # Re-run what earlier blocks proved. Only when this block's own
                        # criteria are green: a block that is still red repairs anyway, and
                        # it cannot close without reaching this point green, so nothing
                        # escapes the sweep. Attribution needs no second baseline run — the
                        # previous sweep established the state, and only this block has run
                        # since, so a criterion that was green then and is red now was broken
                        # here.
                        regressed_checks = ()
                        swept = ()
                        if regression_checks and status == "built":
                            swept = _settle_empty_selections(
                                run_programmatic_acceptance(
                                    regression_checks,
                                    build_dir=resolved_build_dir,
                                    target_dir=target_dir,
                                    blueprint_dir=blueprint_dir,
                                    strict_target=True,
                                )
                            )
                            # Only a binding criterion can attribute a regression: a
                            # DISPUTED miss is as likely the criterion's fault as this block's.
                            regressed_checks = tuple(
                                result
                                for result in swept
                                if not result.passed
                                and not result.skipped
                                and result.binding
                                and result.check_id in proven_green
                            )
                            # The observed state replaces the recorded one, so a criterion
                            # that stays red is reported against the block that broke it and
                            # not again against every block that follows.
                            proven_green -= {result.check_id for result in swept}
                            proven_green |= {result.check_id for result in swept if result.passed}
                            _emit(
                                on_text,
                                f"regression sweep: {len(swept)} prior criteria · "
                                + (
                                    f"{len(regressed_checks)} regressed"
                                    if regressed_checks
                                    else "all green"
                                ),
                            )
                            if regressed_checks:
                                state, status = "closed/failed", "failed"
                                error = f"{REGRESSION_FAILURE_PREFIX}: " + ", ".join(
                                    result.check_id for result in regressed_checks
                                )
                                failure_detail = _render_regression_detail(
                                    regressed_checks, proven_owner
                                )
                        if checks:
                            _emit(
                                on_text,
                                _attempt_acceptance_summary(
                                    acceptance, case_baseline, story_by_check
                                ),
                            )
                            repair_case_baseline = dict(case_baseline)
                            case_baseline.update(_passed_case_counts(acceptance))
                            if disputed_checks:
                                # Loud, because silence here would read as coverage the run does
                                # not have. The criterion ran and missed; what is withheld is the
                                # conclusion that the product is what missed.
                                _emit(
                                    on_text,
                                    f"disputed: {len(disputed_checks)} criteri"
                                    f"{'on' if len(disputed_checks) == 1 else 'a'} missed an "
                                    "expectation the author re-typed rather than derived — "
                                    "reported, not charged against the build",
                                )
                                for check in disputed_checks:
                                    _emit(on_text, f"  {check.check_id}: {check.intent}")
                                    for line in _console_failure_lines(check):
                                        _emit(on_text, f"    {line}")
                            if failed_checks:
                                # Show what each check was doing when it failed. Without this
                                # the console carries only check ids, and the tally or failing
                                # cases that make the defect obvious to a reader stay buried in
                                # the evidence file.
                                for check in failed_checks:
                                    _emit(on_text, f"  {check.check_id}: {check.intent}")
                                    for line in _console_failure_lines(check):
                                        _emit(on_text, f"    {line}")
                                # The verdict fed to the repair pass stays about the defect —
                                # an LLM told "raise the limit" would do exactly that. The
                                # operator's escape hatch belongs on the console instead.
                                for check in failed_checks:
                                    if _resource_verdict(check):
                                        _emit(
                                            on_text,
                                            f"  {check.check_id}: code under test exhausted "
                                            "its resource budget — stopped by the harness",
                                        )
                                        _emit(
                                            on_text,
                                            "  bound: "
                                            f"{get_sandbox_mem_limit_mb()} MB · raise with "
                                            "'drydock config set sandbox_mem_limit <MB>' "
                                            "(0 disables; JVM/Go stacks reserve more)",
                                        )

            # The governed gates run on every attempt, not once after the budget is spent.
            # A gate that reports only at the end drives no repair at all: the block simply
            # fails with the whole budget unused. Running it here makes it the red/green signal
            # the repair loop is steering by, which is the point of a stage gate.
            gate_results = {}
            for gated_block in unit.steps:
                stage = acceptance_contract.story_gate_for(
                    *_story_ids(gated_block), gated_block.block_id
                )
                if stage is None:
                    continue
                stage_name, argv = stage
                gate = run_gate(stage_name, argv, build_dir=resolved_build_dir)
                gate_results[gated_block.block_id] = gate
                _emit(on_text, f"gate: {gate.rendered}")
            if any(gate.blocks for gate in gate_results.values()):
                # A red gate is a product failure whatever the criteria said, and it is
                # repairable: another informed pass is exactly what can move it.
                status = "failed"
                error = f"{GOVERNED_FAILURE_PREFIX}: " + ", ".join(
                    gate.name for gate in gate_results.values() if gate.blocks
                )
                failure_detail = "\n".join(
                    f"{gate.rendered}\n{(gate.stdout or gate.stderr)[-4000:]}"
                    for gate in gate_results.values()
                    if gate.blocks
                )
            runtime_schema = (
                None
                if agent_store.violation
                else apply_schema(resolved_build_dir, verify_only=True)
            )
            if early := premature_artifacts(resolved_build_dir):
                _emit(
                    on_text,
                    "persistence: "
                    + ", ".join(early)
                    + " written by the agent before the DATABASE step; that step regenerates it",
                )
            if runtime_schema is not None:
                if not runtime_schema.applied:
                    state, status = "closed/failed", "failed"
                    error = "persistence verification failed"
                    failure_detail = runtime_schema.detail
                else:
                    (target_dir / "evidence").mkdir(parents=True, exist_ok=True)
                    (target_dir / "evidence/persistence-verification.json").write_text(
                        runtime_schema.detail + "\n", encoding="utf-8"
                    )
            verify_sources()
            if _refit is not None:
                _refit.review_options = dict(
                    runner=runner, model=model, llm=llm_provider, on_text=on_text
                )
                _refit.review(acceptance, lineage.run_id, **_refit.review_options)
                if (
                    status == "failed"
                    and (error or "").startswith("programmatic acceptance failed")
                    and not regressed_checks
                    and _refit.passes(acceptance, gate_results)
                ):
                    state, status, error, failure_detail = "closed/verified", "built", "", ""
            measured = bool(acceptance or gate_results)
            if checks and not acceptance:
                _emit(on_text, f"    status  not measured — {_clip(error or 'not graded', 120)}")
            previous_record = last_measured
            passed_checks = sum(1 for check in acceptance if check.passed)
            passed_cases, total_cases = _acceptance_case_totals(acceptance)
            executed_check_ids, passed_check_ids, case_tallies = _binding_progress_view(acceptance)
            ac_progress, quantitative_progress = _acceptance_progress(previous_record, acceptance)
            stalled = (
                status == "failed"
                and _is_repairable(error)
                and measured
                and previous_record is not None
                and not ac_progress
                and not quantitative_progress
            )
            # A flat pass is a signal, not always a verdict: one can be noise between two
            # productive passes. A run of them is the verdict, because a model that has stopped
            # moving the score will not start. Every build tolerates one flat pass as noise and
            # stops on the second consecutive flat pass. An ungraded pass is neither: it leaves
            # the count where it was.
            if measured:
                consecutive_stalls = consecutive_stalls + 1 if stalled else 0
            stall_budget = max_consecutive_stalls()
            stop_on_stall = stalled and consecutive_stalls >= stall_budget
            # An agent's claim that a criterion is broken is evidence, not a verdict. It used to
            # be terminal, which handed the party under test the power to end its own
            # examination — and a criterion still reaches this point only when its expected value
            # is one it could not have invented, so the claim is now the less likely explanation.
            # It is recorded and shown; the loop keeps its budget.
            defective_ids: tuple[str, ...] = ()
            if status == "failed" and _is_repairable(error) and acceptance:
                unmet = tuple(check for check in acceptance if not check.passed)
                # The ``AC_BROKEN:`` token is read straight from the agent's response and does
                # not depend on ``RESULT: FAILED``. An agent that runs a criterion, sees the
                # tool succeed, and concludes the assertion itself is wrong may well report
                # SUCCESS — the token still has to be retained for recovery.
                defective_ids = _ac_broken_claim(summary, unmet)
                if not defective_ids:
                    # Fallback for an agent that describes the defect without the token. The
                    # scan stays confined to the declared failure fields: raw agent output
                    # routinely contains claim vocabulary as ordinary content (a conformance
                    # tally prints "invalid tests: ... failed").
                    _, blockers = _parse_build_report(summary)
                    prose = (agent_report or ("", ""))[:2] + (blockers,)
                    defective_ids = _defective_acceptance_claim(prose, unmet)
            # A repair pass rewrites the implementation, never the criterion or the machine it
            # runs on. When every remaining failure is a kit fault — malformed snippet, absent
            # tool, exhausted memory or time — no further pass can move any of them, and the ids
            # name exactly what a human has to fix instead.
            if defective_ids:
                reported_defective_ids.update(defective_ids)
                sources = sorted({
                    check.source
                    for check in checks
                    if check.check_id in defective_ids and check.source
                })
                _emit(
                    on_text,
                    "    Agent disputes these failed acceptance checks; the claim is unverified: "
                    + ", ".join(defective_ids)
                    + (f" — in {', '.join(sources)}" if sources else ""),
                )
            unmet_checks = tuple(check for check in acceptance if _drives_repair(check))
            terminal_ids = (
                tuple(
                    check.check_id
                    for check in unmet_checks
                    if is_terminal_check_failure(check.error)
                )
                if unmet_checks
                else ()
            )
            all_terminal = bool(unmet_checks) and len(terminal_ids) == len(unmet_checks)
            stop_on_kit_fault = status == "failed" and all_terminal
            stop_reason = None
            if stop_on_kit_fault:
                # A killed check is not known to be the kit's fault. The product, the harness and
                # the host all overrun a limit identically, so do not name one of them.
                if all(is_resource_limit_failure(check.error) for check in unmet_checks):
                    stop_reason = (
                        "every failing criterion hit a time or memory limit; the cause is not "
                        "established (product, harness or host)"
                    )
                    stop_label = "resource-limit"
                else:
                    stop_reason = "every failing criterion is a kit fault, not a product defect"
                    stop_label = "kit-fault"
                _emit(on_text, f"  STOP  reason={stop_label}  criteria=" + ",".join(terminal_ids))
            elif stop_on_stall:
                # A single-pass stop keeps the original wording: naming a count of 1 would read
                # as though a run of passes was measured when only one was.
                stop_reason = "deterministic acceptance score did not improve"
                if consecutive_stalls > 1:
                    stop_reason += f" on {consecutive_stalls} consecutive calls"
                _emit(
                    on_text,
                    f"  STOP: no acceptance improvement in {consecutive_stalls} consecutive repair attempts",
                )
            elif stalled and attempt < max_attempt:
                # No ``stop_reason``: the attempt record must not name a stop that never
                # happened, or the build report reads as though the budget was cut short.
                _emit(
                    on_text,
                    f"repair: no acceptance progress on call {attempt + 1} "
                    f"({consecutive_stalls} of {stall_budget}) — continuing",
                )
            attempt_records.append(
                AttemptRecord(
                    index=attempt,
                    execution_id=execution_id,
                    model=attempt_model,
                    passed_checks=passed_checks,
                    total_checks=len(checks),
                    passed_check_ids=passed_check_ids,
                    passed_cases=passed_cases,
                    total_cases=total_cases,
                    case_tallies=case_tallies,
                    status=status or "built",
                    stop_reason=stop_reason,
                    executed_check_ids=executed_check_ids,
                    reason=_clip(error or "", 160) if status == "failed" else "",
                    observed_checks=len(acceptance),
                )
            )
            if measured:
                last_measured = attempt_records[-1]
            verify_sources()
            lineage.record(
                started_at=execution_started_at,
                result=result,
                attempt=attempt,
                status=status or "built",
                details={
                    "attempt": attempt_records[-1],
                    "llm": llm_provider,
                    "model": attempt_model,
                    "acceptance": acceptance,
                    "pre_acceptance": pre_acceptance,
                    "gates": gate_results,
                    "regressed_checks": regressed_checks,
                    "swept": swept,
                    "error": error,
                    "failure_detail": failure_detail,
                },
            )
            if _refit is not None:
                if status == "failed":
                    _refit.restore_attempt()
                    from drydock import build_git

                    lineage.application_head = build_git.head(resolved_build_dir)
            # An ungraded pass keeps the last measured failures as the next pass's work queue.
            if acceptance or not checks:
                feedback_checks = tuple(check for check in acceptance if _drives_repair(check))
            if (
                status == "failed"
                and _is_repairable(error)
                and not stop_on_stall
                and not stop_on_kit_fault
                and attempt < max_attempt
            ):
                attempt += 1
                continue
            break

        # ── The governed gate decides ────────────────────────────────────────────────────
        #
        # Everything above this point is model-authored: the criteria, their inputs, their
        # expected values, and the code meant to satisfy them, all from one author working from
        # one set of assumptions. It is worth running, worth reporting, and worth spending a
        # bounded repair budget on — it is the only red/green signal the agent has while it
        # works. It is not worth handing the verdict to, because when it disagrees with the
        # product nothing can recover which of the two is wrong.
        #
        # A governed command can. It comes from ``ACCEPTANCE.json``, which the Commander owns and
        # no LLM-assisted command may write, and Drydock executes its argv directly rather than
        # inspecting a wrapper the model generated. Where one exists for this block's story, it
        # is the verdict. Where none exists, the block is *implemented* rather than verified —
        # the work is done and nothing with standing examined it.
        # A model-authored criterion no longer decides whether the run continues. Stopping the
        # build on one is what left Toml with blocks 4-8 unbuilt while a fabricated backslash
        # expectation held the line at block 3; the authoritative suite never got the chance to
        # drive the rest of the implementation. Only a governed FAIL, or a failure that is not
        # about acceptance at all, ends a block now.
        # A governed gate outranks a model-authored criterion; a model-authored criterion
        # outranks nothing at all. Where a gate covers the block, its verdict is the verdict and
        # the criteria are diagnostic — an oracle disagreeing with a criterion means the
        # criterion is wrong. Where no gate covers it, a binding criterion is the only evidence
        # there is, and discarding it would leave an ungoverned project with no failure signal
        # whatsoever. Non-binding criteria never decide anything in either case.
        governed_blocks = {block.block_id for block in unit.steps if block.block_id in gate_results}
        failing_gates = [gate for gate in gate_results.values() if gate.blocks]
        if failing_gates:
            status, state = "failed", "closed/failed"
        elif status == "failed" and _is_repairable(error) and governed_blocks:
            # Every governed gate passed or could not run. The criteria that stayed red belong
            # to a story an oracle already judged, so they are evidence about the criteria.
            overruled = ", ".join(
                check.check_id
                for check in acceptance
                if not check.passed
                and not check.skipped
                and (owner := story_by_check.get(check.check_id)) is not None
                and owner.block_id in governed_blocks
            )
            if overruled:
                status, error, failure_detail = "built", None, ""
                _emit(
                    on_text,
                    f"diagnostic: {overruled} — model-authored criteria red where the governed "
                    "gate passed; recorded against the criteria, not the product",
                )

        verify_sources()
        refit_passing = _refit is None or (
            status not in {"failed", "blocked"}
            and _refit.passes(
                acceptance, gate_results, on_excluded=lambda message: _emit(on_text, message)
            )
        )
        if not refit_passing and status not in {"failed", "blocked"}:
            status, state = "failed", "closed/failed"
            error = "Refit governing set incomplete: every required criterion and governed gate must pass"
            failure_detail = "\n".join(
                _with_owning_story(_refit.passing_defects(acceptance, gate_results), story_by_check)
            )
            _emit(on_text, failure_detail)
            if failure_detail and all(
                "selector matched zero cases" in defect for defect in failure_detail.splitlines()
            ):
                error = EMPTY_SELECTION
        # What this block proved joins the set every later block is swept against. Only green
        # criteria owned by the stories just built: a red one was never proven, and a criterion
        # carried in from an earlier block is already in the set.
        if status not in {"failed", "blocked"}:
            for result in acceptance:
                if (
                    not result.passed
                    or result.check_id not in owned_check_ids
                    or (_refit is not None and result.check_id in prepassed_ids)
                ):
                    continue
                declared = next((item for item in checks if item.check_id == result.check_id), None)
                if declared is None:
                    continue
                proven_checks[result.check_id] = declared
                proven_green.add(result.check_id)
                if (owner := story_by_check.get(result.check_id)) is not None:
                    proven_owner[result.check_id] = owner

        written_reusable_compacts: tuple[str, ...] = ()
        if status not in {"failed", "blocked"} and reusable_compact_sources:
            written_reusable_compacts = _persist_reusable_compacts(
                summary,
                reusable_compact_sources,
                blueprint_dir=blueprint_dir,
                today=today,
            )
            if written_reusable_compacts:
                _emit(on_text, "reusable compacts: " + ", ".join(written_reusable_compacts))

        written_decisions: tuple[Path, ...] = ()
        if status not in {"failed", "blocked"}:
            allowed_specs = frozenset(
                str(name)
                for block in unit.steps
                for name in (
                    block.fields.get("implements", ())
                    if isinstance(block.fields.get("implements", ()), tuple)
                    else (block.fields.get("implements", ""),)
                )
                if name
            )
            written_decisions = record_build_decisions(
                summary,
                blueprint_dir=blueprint_dir,
                allowed_specs=allowed_specs,
                target_dir=target_dir,
            )
            if written_decisions:
                _emit(
                    on_text,
                    "Shipyard decisions: " + ", ".join(path.name for path in written_decisions),
                )

        evidence_path = evidence_dir / f"{unit.block_id}.md"
        _write_group_evidence(
            evidence_path,
            unit,
            group,
            state=state,
            execution_id=execution_id,
            summary=summary,
            written_files=changed_files,
            pre_acceptance=pre_acceptance,
            acceptance=acceptance,
            today=today,
            failure_summary=error or "",
            failure_detail=failure_detail,
            agent_report=agent_report,
            attempts=tuple(attempt_records),
            reusable_compacts=written_reusable_compacts,
            dependency_overrides=dependency_overrides,
            requirement_evidence=tuple(requirement_evidence),
        )
        # A block that needed repeated repair to go green is a decomposition signal, not a build
        # failure: the work inside it was too large or too entangled for one informed pass. Say so
        # where the Manifest author will see it. Advisory only — it never changes the verdict.
        if status != "failed" and len(attempt_records) > _SIZING_ADVISORY_CALLS:
            _emit(
                on_text,
                f"sizing: {unit.block_id} needed {len(attempt_records)} calls to pass its "
                f"acceptance — consider decomposing this block",
            )
        finding = _failure_finding(status, error, result, acceptance)
        step_recovery = ""
        if status == "failed":
            failure_state = (
                "Failed"
                if error
                and (
                    error.startswith("programmatic acceptance failed")
                    or error.startswith(_AGENT_REPORTED_PREFIX)
                    or error.startswith("dependency legitimacy gate failed")
                )
                else "Error"
            )
            # A failed block is left ``closed/failed``; a plain ``drydock build`` resumes it in
            # place, seeding the first pass with the live failure. Name the exact continue command
            # so recovery is one copy-paste; ``--reset`` discards its work instead of continuing.
            rebuild_cmd = f"drydock build {target} --step {unit.block_id}"
            acceptance_recovery = (
                (
                    f"Run: drydock build {target}\n"
                    "  to continue the build. This story resumes where it left off and is "
                    "retried against the checks it failed."
                )
                if failure_state == "Failed"
                and (error or "").startswith("programmatic acceptance failed")
                else None
            )
            if acceptance_recovery and any(
                not check.passed and check.check_id in reported_defective_ids
                for check in acceptance
            ):
                acceptance_recovery = (
                    "The agent disputes failing acceptance criteria; the claim is unverified.\n"
                    f"Run: drydock plan verify {target}\n"
                    "  Inspect the criteria and evidence before rebuilding.\n"
                    f"Run: drydock plan repair {target}\n"
                    "  Repair confirmed mechanical defects, then verify before rebuilding."
                )
            persistence_failure = error in {
                "persistence verification failed",
                "managed-state violation",
            }
            if persistence_failure:
                step_recovery = persistence_recovery(target, database_owner(plan), failure_detail)
            refit_failure = (error or "").startswith("Refit governing set incomplete")
            empty_selection = error == EMPTY_SELECTION
            if empty_selection:
                step_recovery = (
                    "Check the selector against the suite and verify that it runs the intended cases. "
                    "If the selector came from a kit, correct the kit and start a fresh run. "
                    "For a Target-authored selector, repair the owning Blueprint and rebuild."
                )
            elif refit_failure:
                step_recovery = (
                    "Resolve the named verification, execution or gate failures through Drydock. "
                    "Missing verification requires an actual baseline observation by Build; "
                    "preserve evidence and correct the framework/tooling before retrying. "
                    "Do not edit evidence or substitute dependencies to manufacture a pass. "
                    f"Then run: {rebuild_cmd}"
                )
            write_error_record(
                target_dir,
                command="build",
                phase=(
                    "managed state verification"
                    if persistence_failure
                    else "governing verification"
                    if refit_failure or empty_selection
                    else "build step"
                    if failure_state == "Failed"
                    else "LLM execution"
                ),
                classification=error or "build failed",
                detail=failure_detail or finding or "The build block did not complete.",
                execution_id=execution_id,
                evidence=evidence_path,
                recovery=(
                    step_recovery
                    or acceptance_recovery
                    or f"Review the evidence, correct the failure, then run: {rebuild_cmd}"
                    if failure_state == "Failed"
                    else step_recovery
                    or f"Inspect the execution evidence, correct the execution issue, then run: {rebuild_cmd}"
                ),
                state=failure_state,
            )
        # Attribute failure per story: the story that owns a failed check carries its own AC
        # finding. No story closes on a failed step, though: nothing orders stories within a
        # step, so a group-mate whose own checks passed is ``closed/failed`` with a finding that
        # names the step's failed checks, and the step rebuilds whole. A non-AC failure
        # (execution error, tampered asset, dependency gate, or no checks at all) is not
        # attributable to one story, so every member fails with the step's finding.
        ac_attributable = status == "failed" and (
            any(gate.blocks for gate in gate_results.values())
            or any(not check.passed and not check.skipped and check.binding for check in acceptance)
        )
        manifest_updates: dict[str, dict[str, str | None]] = {}
        for block in unit.steps:
            own_checks = tuple(
                check
                for check in acceptance
                if (owner := story_by_check.get(check.check_id)) is not None
                and owner.block_id == block.block_id
            )
            gate = gate_results.get(block.block_id)
            # A story that declared criteria and closed without one of them passing produced no
            # evidence at all: every criterion settled UNVERIFIED, so nothing was measured
            # against the built code. That is not a failure — the product may be entirely
            # correct and the criteria broken — but it is emphatically not verification, and
            # closing it green would report a single-criterion conformance story as verified
            # with its suite never executed. ``implemented`` is the state that already means
            # exactly this: the work is done and nothing with standing examined it.
            unverified_finding = _unverified_finding(own_checks, prepassed_ids)
            unexamined = unverified_finding is not None
            if ac_attributable:
                # Per-block attribution: only the story whose own governed gate failed is
                # closed/failed. A group-mate that passed its own gate, or has none, does not
                # inherit the finding.
                own_failed = tuple(
                    check
                    for check in own_checks
                    if not check.passed and not check.skipped and check.binding
                )
                if gate is not None:
                    # Governed: the gate is the verdict for this story, and its own criteria are
                    # diagnostic whatever they said.
                    if gate.blocks:
                        block_state: str = "closed/failed"
                        block_finding: str | None = _failure_finding(
                            "failed", f"governed acceptance failed: {gate.name}", result, own_checks
                        )
                    elif gate.passed:
                        block_state, block_finding = "closed/verified", None
                    else:
                        block_state = "closed/implemented"
                        block_finding = (
                            f"ADVISORY: governed gate {gate.name} {gate.outcome} — {gate.detail}"
                        )
                elif own_failed:
                    # Ungoverned: a binding criterion is the only evidence there is.
                    block_state = "closed/failed"
                    block_finding = _failure_finding(
                        "failed",
                        "programmatic acceptance failed: "
                        + ", ".join(check.check_id for check in own_failed),
                        result,
                        own_checks,
                    )
                elif unexamined:
                    block_state, block_finding = "closed/implemented", unverified_finding
                elif acceptance_contract.declared:
                    block_state, block_finding = "closed/implemented", UNGOVERNED_FINDING
                else:
                    block_state, block_finding = "closed/verified", None
                if block_state != "closed/failed":
                    block_state = "closed/failed"
                    block_finding = f"step {unit.block_id} failed: " + ", ".join((
                        *(
                            check.check_id
                            for check in acceptance
                            if not check.passed and not check.skipped and check.binding
                        ),
                        *(
                            f"governed acceptance {failed_gate.name}"
                            for failed_gate in gate_results.values()
                            if failed_gate.blocks
                        ),
                    ))
            elif status in {"failed", "blocked"}:
                block_state = state
                block_finding = finding
            elif gate is not None and gate.passed:
                block_state = "closed/verified"
                block_finding = None
            elif gate is None and unexamined:
                block_state = "closed/implemented"
                block_finding = unverified_finding
            elif gate is not None:
                # The gate could not run. That is a fault in the kit, not the product, so it
                # never fails the block — but it also cannot verify it.
                block_state = "closed/implemented"
                block_finding = (
                    f"ADVISORY: governed gate {gate.name} {gate.outcome} — {gate.detail}. "
                    "The product was not judged; repair the harness and rerun."
                )
            elif acceptance_contract.declared and state == "closed/verified":
                # The project declares governed acceptance and this story is not covered by it.
                # Its criteria passed, which is worth recording and is not verification: the
                # same author wrote the criteria and the code. The distinction is only drawn for
                # a project that has opted into governance — telling a project with no contract
                # at all that nothing it builds is verified would be noise, not information.
                block_state = "closed/implemented"
                block_finding = UNGOVERNED_FINDING
            else:
                block_state = state
                block_finding = finding
            block_fields: dict[str, str | None] = {
                "state": block_state,
                "evidence": _rel(evidence_path, target_dir),
            }
            if block_finding is not None:
                block_fields["finding"] = block_finding
            elif block.block_type != "spike":
                # Clear any stale failure reason when a story succeeds; a spike's
                # ``finding:`` records research output and is never cleared here.
                block_fields["finding"] = None
            manifest_updates[block.block_id] = block_fields
            if block_state != "closed/failed" and _has_child_acs(plan.blocks, block.block_id):
                for child_id in _child_ac_ids(plan.blocks, block.block_id):
                    manifest_updates[child_id] = {"state": "closed/verified"}
        if ac_attributable:
            for block in unit.already_verified:
                own_checks = tuple(
                    check
                    for check in acceptance
                    if (owner := story_by_check.get(check.check_id)) is not None
                    and owner.block_id == block.block_id
                )
                own_failed = tuple(
                    check for check in own_checks if not check.passed and not check.skipped
                )
                if not own_failed:
                    continue
                manifest_updates[block.block_id] = {
                    "state": "closed/failed",
                    "evidence": _rel(evidence_path, target_dir),
                    "finding": _failure_finding(
                        "failed",
                        "programmatic acceptance failed: "
                        + ", ".join(check.check_id for check in own_failed),
                        result,
                        own_checks,
                    ),
                }
        if unit.has_manifest_container and status == "failed":
            feature_fields: dict[str, str | None] = {
                "state": "closed/failed",
                "evidence": _rel(evidence_path, target_dir),
            }
            if finding is not None:
                feature_fields["finding"] = finding
            manifest_updates[unit.block_id] = feature_fields
        if unit.has_manifest_container and status not in {"failed", "blocked"}:
            children = plan.children(unit.block_id)
            executable_children = tuple(
                child for child in children if child.block_type in {"story", "spike"}
            )
            if executable_children and all(
                manifest_updates.get(child.block_id, {}).get("state", child.state)
                == "closed/verified"
                for child in executable_children
            ):
                manifest_updates[unit.block_id] = {
                    "state": "closed/verified",
                    "evidence": _rel(evidence_path, target_dir),
                }
        if _refit is None:
            batch_set_block_fields(manifest_path, manifest_updates)
        else:
            _refit.manifest_update(lambda path: batch_set_block_fields(path, manifest_updates))
        if status not in {"failed", "blocked"} and refit_passing:
            applied_specs = dict(parse_build_plan(manifest_path).applied_specs)
            applied_at = datetime.now(UTC).isoformat(timespec="seconds")
            changed = False
            for assembly in assemblies:
                for rel_path, source in _blueprint_spec_files(assembly, blueprint_dir):
                    applied_specs[rel_path] = AppliedSpecRecord(
                        path=rel_path,
                        sha256=_file_sha256(source),
                        commit=_git_file_commit(source),
                        applied_by=unit.block_id,
                        applied_at=applied_at,
                        build_sha256=build_relevant_sha256(source),
                        database_operations=(
                            database_operation_fingerprints(source.read_text(encoding="utf-8"))
                            if rel_path == "DATABASE.md"
                            and "## Access Patterns" in source.read_text(encoding="utf-8")
                            else ""
                        ),
                    )
                    changed = True
            if changed:
                if _refit is None:
                    set_applied_specs(manifest_path, applied_specs)
                else:
                    _refit.manifest_update(lambda path: set_applied_specs(path, applied_specs))

        block_seconds = time.monotonic() - block_started
        block_elapsed = _elapsed_text(block_seconds)
        graded = acceptance or pre_acceptance
        if graded:
            baseline_green_ids = {
                check.check_id for check in pre_acceptance if check.passed and check.integrity_ok
            }
            vacuous_ids = {
                check.check_id
                for check in pre_acceptance
                if check.passed and not check.integrity_ok
            }
            _emit(on_text, "")
            _emit(on_text, "Definition of Done")
            for check in graded:
                # "X" reads as a ticked checkbox under Markdown convention — exactly wrong
                # directly above "result: FAILED". "!" cannot be misread as done.
                mark = "ok" if check.passed else "!!"
                if check.check_id in baseline_green_ids:
                    note = "  (prepassed)"
                elif check.check_id in vacuous_ids:
                    note = "  (vacuous)"
                else:
                    note = ""
                detail = f"  {check.error}" if not check.passed and check.error else ""
                _emit(on_text, f"[{mark}] {check.check_id}  {check.intent}{note}{detail}")
        _emit(on_text, "")
        if status == "failed":
            _emit(
                on_text,
                f"result: FAILED — {error or 'build failed'} · {block_elapsed}",
            )
        elif status == "blocked":
            _emit(on_text, f"result: BLOCKED/QUESTIONS — {error} · {block_elapsed}")
            _emit(on_text, f"evidence: {_rel(evidence_path, target_dir)}")
        else:
            _emit(on_text, f"result: {status} · {state} · {block_elapsed}")
            _emit(on_text, f"evidence: {_rel(evidence_path, target_dir)}")
        agent_summary, agent_blockers = _parse_build_report(summary)
        last_attempt = attempt_records[-1] if attempt_records else None
        step_stop_reason = (last_attempt.stop_reason or "") if last_attempt is not None else ""
        for block, assembly in zip(unit.steps, assemblies):
            owned_check_ids = {
                check_id
                for check_id, owner in story_by_check.items()
                if owner.block_id == block.block_id
            }
            owned_pre_acceptance = tuple(
                check for check in pre_acceptance if check.check_id in owned_check_ids
            )
            owned_acceptance = tuple(
                check for check in acceptance if check.check_id in owned_check_ids
            )
            step_status = status
            step_state = manifest_updates.get(block.block_id, {}).get("state", state)
            step_error = error
            step_failure_detail = failure_detail
            step_result = BuildStepResult(
                block_id=block.block_id,
                name=block.name,
                block_type=block.block_type,
                container_block_id=unit.block_id,
                container_name=unit.name,
                status=step_status,
                state=step_state,
                story_points=assembly.total_story_points,
                execution_id=execution_id,
                evidence_path=evidence_path,
                error=step_error,
                failure_detail=step_failure_detail,
                recovery=step_recovery,
                written_files=changed_files,
                pre_acceptance=pre_acceptance,
                acceptance=acceptance,
                owned_pre_acceptance=owned_pre_acceptance,
                owned_acceptance=owned_acceptance,
                agent_summary=agent_summary,
                agent_blockers=agent_blockers,
                reported_defective_acceptance=tuple(
                    check.check_id
                    for check in acceptance
                    if not check.passed and check.check_id in reported_defective_ids
                ),
                stop_reason=step_stop_reason,
                calls_used=len(attempt_records),
                calls_budget=max_attempt + 1,
                elapsed_seconds=block_seconds,
            )
            steps.append(step_result)
            if on_step is not None:
                on_step(step_result)
            if not dry_run:
                from drydock.quarterdeck_state import refresh_commanders_chair as _refresh_chair

                _refresh_chair(target_dir)
        final_plan = parse_build_plan(manifest_path)
        lineage.record(
            started_at=str(lineage.context["step_started_at"]),
            result=None,
            attempt=None,
            status=status,
            event="step_completed",
            details={
                "nodes": [node_record(final_plan.by_id()[block.block_id]) for block in unit.steps],
                "attempts": attempt_records,
                "provisional_supersessions": _refit.provisional if _refit is not None else [],
                "acceptance": acceptance,
                "gates": gate_results,
                "evidence": evidence_path,
                "elapsed_seconds": block_seconds,
                "error": error,
                "failure_detail": failure_detail,
            },
        )
        if _refit is not None and refit_passing:
            if (
                step_id is not None
                or story_id is not None
                or _select_build_unit(final_plan, None, target) is None
            ):
                _refit.pending_pass = True
            else:
                _refit.publish()
        if status == "failed" or step_id is not None or story_id is not None:
            break

    verify_sources()
    build_failed = any(step.status == "failed" for step in steps)

    from drydock.quarterdeck_state import refresh_commanders_chair as _refresh_chair

    readme_path: Path | None = None
    env_result: EnvMaterialization | None = None
    if (
        not dry_run
        and not build_failed
        and any(step.status in {"built", "implemented"} for step in steps)
    ):
        set_build_state(target_dir, "built")
        set_sub_state(target_dir, "complete")
        stamp_last(target_dir, "built")
        from drydock.readme_generate import generate_readme

        # The built project's .env is written before the README so the documented setup
        # describes the configuration file that now exists.
        env_result = materialize_env_file(resolved_build_dir)
        readme_path = generate_readme(target_dir, resolved_build_dir)

    if not dry_run:
        _refresh_chair(target_dir)

    unique_waivers = dedupe_waivers(waivers)
    if not dry_run or _speckit_pins is None:
        stamp_override(target_dir, unique_waivers)
    if not dry_run:
        lineage.finish()

    verify_sources()
    return BuildResult(
        target=target,
        build_dir=resolved_build_dir,
        steps=steps,
        readme_path=readme_path,
        dry_run=dry_run,
        env_result=env_result,
        waivers=unique_waivers,
        stalled_blocks=_outstanding_blocks(manifest_path)
        if step_id is None and story_id is None
        else (),
    )


def _copy_build_path(source: Path, destination: Path) -> None:
    if source.is_symlink():
        destination.symlink_to(source.readlink())
    elif source.is_dir():
        shutil.copytree(source, destination, symlinks=True)
    elif source.exists():
        shutil.copy2(source, destination)


def _restore_build_path(saved: Path, live: Path) -> None:
    if live.is_dir() and not live.is_symlink():
        shutil.rmtree(live)
    else:
        live.unlink(missing_ok=True)
    if saved.exists() or saved.is_symlink():
        live.parent.mkdir(parents=True, exist_ok=True)
        _copy_build_path(saved, live)


def _restore_speckit_target_head(lineage: BuildLineage, original_head: str | None) -> None:
    target_dir = lineage.target_dir
    if not lineage.target_commits:
        return
    current = build_git.head(target_dir)
    revisions = [f"{original_head}..{current}"] if original_head else [str(current)]
    commits = set(build_git.git(target_dir, "rev-list", *revisions).splitlines())
    if commits - lineage.target_commits:
        raise SpecificationError("Spec Kit Build Target Git history changed concurrently")
    if current != original_head:
        if original_head is None:
            build_git.git(target_dir, "update-ref", "-d", "HEAD", str(current))
        else:
            build_git.git(target_dir, "update-ref", "HEAD", original_head, str(current))


def _build_initial_speckit(target: str, target_dir: Path, pins: BuildPins, **kwargs) -> BuildResult:
    """Keep preimages while the initial build executes at its normal application path."""
    application = Path(kwargs.pop("build_dir", None) or build_dir_for(target)).absolute()
    if application.is_symlink() or target_dir.resolve().is_relative_to(application.resolve()):
        raise SpecificationError("Spec Kit Build requires a separate application directory")
    target_repository = (target_dir / ".git").exists()
    original_head = build_git.head(target_dir) if target_repository else None
    lineage = BuildLineage(target, target_dir, application, kwargs.get("on_text"))
    owned = [
        application,
        *(
            target_dir / name
            for name in (
                "MANIFEST.md",
                "METADATA.md",
                "ERRORS.md",
                "DECISIONS.json",
                "BUILD_LINEAGE.jsonl",
                "evidence",
                "snapshots",
                "QuarterDeck/commanders_chair.html",
            )
        ),
    ]
    index = (
        Path(build_git.git(target_dir, "rev-parse", "--git-path", "index").strip())
        if target_repository
        else Path(".git/index")
    )
    owned.append(target_dir / index)
    sources = [pins.root, *(pins.root / name for name, _ in pins.digests)]
    if any(
        source.absolute().is_relative_to(path.absolute())
        or source.resolve().is_relative_to(path.resolve())
        for source in sources
        for path in owned
    ):
        raise SpecificationError("Spec Kit Build output overlaps its bound source tree")
    with TemporaryDirectory(prefix="drydock-speckit-build-") as directory:
        backups = [(Path(directory) / str(index), path) for index, path in enumerate(owned)]
        for saved, live in backups:
            _copy_build_path(live, saved)
        try:
            return _build_target(
                target,
                target_dir,
                build_dir=application,
                _speckit_pins=pins,
                _lineage=lineage,
                **kwargs,
            )
        except SpecKitDrift:
            saved, live = backups[0]
            _restore_build_path(saved, live)
            _restore_speckit_target_head(lineage, original_head)
            for saved, live in backups[1:]:
                _restore_build_path(saved, live)
            raise


def build_target(
    target: str, target_dir: Path, *, _speckit_pins: BuildPins | None = None, **kwargs
) -> BuildResult:
    """Run the established build loop with private candidates for versioned Targets."""
    pins = _speckit_pins if _speckit_pins is not None else build_pins(target_dir)
    if pins is not None:
        pins.verify()
    versioned = (target_dir / "refit/specifications.jsonl").exists() or (
        pins is not None and pins.revision is not None
    )
    if versioned and not kwargs.get("dry_run"):
        from drydock.refit import version_preflight

        if pins is not None and pins.revision is not None and not (target_dir / ".git").exists():
            build_git.prepare(target_dir)
        version_preflight(target_dir)
    if kwargs.get("dry_run") or not versioned:
        if pins is not None and not kwargs.get("dry_run"):
            from drydock.refit_transaction import target_lock

            with target_lock(target_dir):
                pins.verify()
                return _build_initial_speckit(target, target_dir, pins, **kwargs)
        return _build_target(target, target_dir, _speckit_pins=pins, **kwargs)
    from drydock.refit_build import BuildPublication
    from drydock.refit_transaction import target_lock

    application = kwargs.pop("build_dir", None) or build_dir_for(target)
    with target_lock(target_dir):
        if pins is not None:
            pins.verify()
            if pins.revision is not None:
                from drydock.speckit_revisions import verify_owner_registry

                verify_owner_registry(target_dir, pins.revision)
        publication = BuildPublication(target_dir, application, source_pins=pins)
        manifest = target_dir / "MANIFEST.md"
        manifest_before = manifest.read_bytes() if pins is not None else None
        try:
            if pins is not None:
                pins.verify()
            publication.reconcile_manifest()
            with publication.resource_environment():
                result = _build_target(
                    target,
                    target_dir,
                    build_dir=publication.candidate,
                    _refit=publication,
                    _speckit_pins=pins,
                    **kwargs,
                )
                publication.finish()
                publication.close()
                readme = (
                    application / result.readme_path.relative_to(publication.candidate)
                    if result.readme_path is not None
                    else None
                )
                env_result = result.env_result
                if env_result is not None and env_result.path is not None:
                    env_result = replace(
                        env_result,
                        path=application / env_result.path.relative_to(publication.candidate),
                    )
                return replace(
                    result, build_dir=application, readme_path=readme, env_result=env_result
                )
        except SpecKitDrift:
            publication.recover_candidate()
            if (
                manifest_before is not None
                and publication.state.get("publication_operation") != publication.operation_id
            ):
                manifest.write_bytes(manifest_before)
            raise
        finally:
            publication.abandon()
