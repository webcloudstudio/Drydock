"""Project-level unattended acceptance runs for known Drydock fixtures."""

from __future__ import annotations

import codecs
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import textwrap
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, datetime
from importlib import metadata
from pathlib import Path
from typing import IO

from drydock import __version__, sea_trials, technology_stack, uat_transcript
from drydock.acceptance_contract import AcceptanceContract, contract_from_config, write_contract
from drydock.blockers import (
    UAT_STAGE,
    Blockers,
    clear_environmental,
    environmental_blocker,
    now_utc,
    read_blockers,
    summary_for,
    write_blockers,
)
from drydock.build_report import build_score_report
from drydock.compass_sources import mark_compass_authored
from drydock.config import DEFAULT_REPAIR_ATTEMPTS
from drydock.decisions import Decision, load_decisions, write_decisions
from drydock.errors import DrydockError, SpecificationError
from drydock.lifecycle import (
    DEFAULT_DIAGNOSE_ATTEMPTS,
    DEFAULT_MAX_BUILD_PASSES,
    Lifecycle,
    Policy,
    SourceInput,
)
from drydock.lifecycle import STAGES as LIFECYCLE_STAGES
from drydock.llm_usage import executed_models, normalize_tokens, read_records
from drydock.metadata import METADATA_NAME, parse_metadata
from drydock.story_guidance import StoryGuidance, guidance_from_config, write_guidance
from drydock.uat_console import StepSink, render_result
from drydock.uat_phases import (
    RefitPhase,
    apply_copy,
    expand,
    isolated_state,
    phases_from_config,
)
from drydock.uat_report import build_case_kit, local_run_window, write_kit_index

LATEST_RUN_FILENAME = "LATEST_RUN"
#: Read size for the child output pump. Small enough that a chunk reaches the console promptly.
_STREAM_CHUNK_BYTES = 4096

#: Ordered resumable entry points. A run directory holds its own Drydock workspace and build
#: tree, so a lifecycle that failed late can be re-entered at a named stage instead of paying
#: for every earlier LLM pass again. This is a development affordance: a resumed run reuses
#: whatever the prior attempt left on disk and is therefore not a clean-room measurement.
#: The build lifecycle's stages come first; UAT extends them with refit, test, and score.
STAGES = (*LIFECYCLE_STAGES, "refit", "test", "score")


def stage_index(name: str) -> int:
    """Return the ordinal of a resumable stage, rejecting an unknown name."""
    try:
        return STAGES.index(name)
    except ValueError:
        raise SpecificationError(
            f"Unknown UAT stage {name!r}; expected one of: {', '.join(STAGES)}"
        ) from None


@dataclass(frozen=True)
class CommandResult:
    argv: tuple[str, ...]
    returncode: int
    elapsed_ms: int
    stdout_path: str
    stderr_path: str
    label: str = ""
    cwd: str = ""
    #: Identifiers of the LLM executions this command produced, recorded from the workspace's
    #: execution log as the command ran. The report joins model transcripts to steps with these
    #: rather than reconstructing the association from console text a child may never print.
    llm_executions: tuple[str, ...] = ()
    #: Plain-English statement of what the step does, for the console and the report.
    purpose: str = ""


_LIFECYCLE_PURPOSES = (
    ("-unstarted-check", "Confirm nothing was left to build (status --check)"),
    ("-complete", "Confirm every story is implemented (status --check)"),
    ("-ready", "Ask whether any story is ready to build (status --ready)"),
    ("-build-status", "Status snapshot for the report"),
    ("-target-status", "Status snapshot for the report"),
    ("-workspace-status", "Status snapshot for the report"),
)


def step_purpose(label: str) -> str:
    """Name what a lifecycle step does, derived from the label the lifecycle gives it."""
    for suffix, purpose in _LIFECYCLE_PURPOSES:
        if label.endswith(suffix):
            return purpose
    if re.search(r"-build-\d+$", label):
        return "Build every story that is ready, with repair calls on failed checks"
    return ""


@dataclass(frozen=True)
class UATFixture:
    name: str
    target: str
    root: Path
    sources: tuple[Path, ...]
    test_command: tuple[str, ...]
    #: Optional ``TECHNOLOGY_STACK.md`` seeded into the Target after ``init``. A fixture
    #: that declares its stack removes the language choice from the model; one that does
    #: not lets ``analyze`` propose it as usual.
    stack: Path | None = None
    #: Optional frozen ``SEA_TRIALS.md`` seeded into the Target after ``init``. Without it the
    #: model authors the exam it is then graded on, so every run is a fresh random draw of
    #: acceptance criteria and no two runs measure the same thing — which is why a fixture could
    #: stop passing without changing. With it, every run is graded against the same exam and a
    #: regression is finally detectable.
    sea_trials: Path | None = None
    #: Optional ``COMPASS.md`` seeded into the Target after ``init``. The Compass is the first
    #: artifact analyze, plan, and every build step read, so a kit that authors it declares its
    #: governing rules as an input instead of letting analyze compose them from whichever
    #: imported source a model classified as intent.
    compass: Path | None = None
    acceptance: AcceptanceContract = field(default_factory=AcceptanceContract)
    #: Optional Commander story guidance seeded into the Target after ``init``. Declared as
    #: ``acceptance.story_guidance`` in ``uat.json``, it names the stories planning must produce
    #: and, where the kit supplies one, the command that decides each. A kit input precedes every
    #: Drydock command, so every entry it declares is Commander provenance and binding.
    story_guidance: StoryGuidance = field(default_factory=StoryGuidance)
    #: The verdict this fixture is expected to produce. UAT does not ask "did the fixture project
    #: pass" — it asks "did Drydock reach the correct conclusion about it". A fixture with a known
    #: product defect that Drydock correctly reports as FAILED is a UAT *pass*: the harness worked.
    #: Declared as ``"expect": {"verdict": "..."}`` in ``uat.json``; defaults to PASSED.
    expected_verdict: str = "PASSED"
    #: Optional ``METADATA.md`` seeded into the Target after ``init``. ``analyze`` backfills
    #: ``stack``, ``display_name``, and ``short_description`` only when they are blank, so a kit
    #: that declares them here keeps its own project identity for the whole run instead of taking
    #: whatever the model proposed. Lifecycle fields must be left blank; the run owns them.
    metadata: Path | None = None
    #: Ordered changes applied to the built Target before the final test and scores.
    refit_phases: tuple[RefitPhase, ...] = ()
    requires_original_run: bool = False
    #: Optional kit-relative Spec Kit root, declared as ``speckit``. The run copies it to
    #: ``<run>/speckit/`` and binds that copy with ``drydock speckit`` in place of import,
    #: analyze, plan and verify. Refit phases edit the copy through ``{speckit_root}``.
    speckit: Path | None = None
    refit_from_baseline: bool = False


Runner = Callable[[Sequence[str], Path, dict[str, str], Path, str], CommandResult]


def _relativize(value: object, base: Path) -> str:
    """Express a recorded path relative to ``base`` so a written report stays portable."""
    text = str(value or "")
    if not text:
        return text
    try:
        return Path(text).relative_to(base).as_posix()
    except ValueError:
        return text


@dataclass(frozen=True)
class UATResult:
    fixture: str
    target: str
    run_id: str
    status: str
    elapsed_ms: int
    build_passes: int
    output_dir: str
    commands: tuple[CommandResult, ...]
    score_exit_codes: dict[str, int]
    usage: dict[str, int]
    error: str = ""
    evidence_dir: str = ""
    environment: dict[str, str] = field(default_factory=dict)
    #: Stages that failed but did not stop the run. A build that exhausts its repair budget is a
    #: terminal state, not an aborted one: the work it produced is exactly what the remaining
    #: stages measure, so the run continues and reports ``degraded`` rather than discarding the
    #: measurement it was launched to take.
    degraded: tuple[str, ...] = ()
    #: Stage this run was re-entered at, empty for a run executed from the beginning. A resumed
    #: run reuses prior state, so its receipt must not present itself as a clean lifecycle.
    resumed_from: str = ""
    #: Step ``to_step`` truncated the run after, or 0 for a run that was not bounded. A bounded
    #: run is a step replay, never a verdict: its ``error`` names the stages it did not reach.
    stopped_at_step: int = 0
    #: Whether Drydock ran the lifecycle without an infrastructure fault: PASS or ERROR.
    execution_status: str = "PASS"
    #: Whether the product passed governed acceptance: PASS, FAIL, or NOT_RUN.
    acceptance_status: str = "NOT_RUN"
    #: The verdict the fixture declared it should produce, and the one it did. ``status`` is a
    #: comparison of these two, not a copy of the observed one: a fixture with a known defect is
    #: expected to report FAILED, and reporting it is Drydock working.
    expected_verdict: str = "PASSED"
    observed_verdict: str = "PASSED"
    #: Project guardrails the release gate could not settle either way. The run passed — nothing
    #: demonstrated a violation — but each names a prohibition a human must confirm by hand
    #: before the build is released. Reported, never a failure.
    attestations: tuple[str, ...] = ()
    #: The release gate's own verdict over the built tree: PASSED, FAILED, ERROR, or empty when
    #: the gate did not run. ``acceptance_status`` is derived from it, and the two differ — an
    #: ERROR here reads as NOT_RUN there — so the raw verdict is recorded rather than inferred.
    release_verdict: str = ""
    #: PASS/FAIL/UNVERIFIED counts describe observations, not adjudicated defect ownership.
    #: Every failed or unverified check requires diagnosis before assigning responsibility.
    assertions: dict[str, int] = field(default_factory=dict)

    def to_dict(self, base: Path | None = None) -> dict[str, object]:
        """Serialize the result, rewriting absolute paths relative to ``base`` when given."""
        payload = asdict(self)
        payload["commands"] = [asdict(command) for command in self.commands]
        if base is None:
            return payload
        for key in ("output_dir", "evidence_dir"):
            payload[key] = _relativize(payload[key], base)
        for command in payload["commands"]:
            for key in ("stdout_path", "stderr_path", "cwd"):
                command[key] = _relativize(command[key], base)
        return payload


def _environment(model: str, provider: str, effort: str | None) -> dict[str, str]:
    """Capture the provenance a reader needs to judge whether a run is reproducible."""
    try:
        version = metadata.version("drydock")
    except metadata.PackageNotFoundError:  # editable checkout without installed metadata
        version = __version__
    commit = ""
    try:
        commit = subprocess.run(
            ["git", "-C", str(Path(__file__).resolve().parents[2]), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
            check=False,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        commit = ""
    return {
        "drydock_version": version,
        "git_commit": commit,
        "provider": provider,
        "requested_model": model,
        "model": "",
        "effort": effort or "",
        "python_version": platform.python_version(),
        "platform": platform.platform(),
    }


#: The terminal verdicts a run can reach. ``PENDING`` is declared here so a fixture can name it,
#: but nothing produces it yet: the release gate still settles every criterion PASS or FAIL.
VALID_EXPECTED_VERDICTS = ("PASSED", "PENDING", "FAILED", "ERROR")


def _expected_verdict(raw: object, *, where: str) -> str:
    """Read the fixture's declared expected verdict, defaulting to ``PASSED``."""
    if raw is None:
        return "PASSED"
    if not isinstance(raw, dict):
        raise SpecificationError(f"UAT fixture expect must be an object: {where}")
    value = raw.get("verdict", "PASSED")
    if not isinstance(value, str) or value.strip().upper() not in VALID_EXPECTED_VERDICTS:
        raise SpecificationError(
            f"UAT fixture expect.verdict must be one of "
            f"{', '.join(VALID_EXPECTED_VERDICTS)}: {where}"
        )
    return value.strip().upper()


def _observed_verdict(execution_status: str, acceptance_status: str) -> str:
    """Fold the run's two status views into the single verdict a fixture is judged against.

    An infrastructure fault outranks everything: if Drydock could not run the lifecycle it has
    said nothing about the product, which is ERROR and not FAILED. A release gate that never ran
    is the same case — no verdict was produced, so none can be compared.
    """
    if execution_status != "PASS":
        return "ERROR"
    if acceptance_status == "PASS":
        return "PASSED"
    if acceptance_status == "FAIL":
        return "FAILED"
    return "ERROR"


def _fixture_sea_trials(path: Path | None) -> Path | None:
    """Return the fixture's frozen ``SEA_TRIALS.md``, validated, or ``None``.

    Validation is strict for the same reason the stack's is: a contract that will not parse
    degrades into a missing gate long after the run stopped being cheap, and the run would then
    measure nothing while reporting a verdict.
    """
    if path is None:
        return None
    try:
        sea_trials.parse_sea_trials_text(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise SpecificationError(f"Unreadable UAT fixture Sea Trials: {path}") from exc
    except SpecificationError as exc:
        raise SpecificationError(f"Invalid UAT fixture Sea Trials {path}: {exc}") from exc
    return path


def _fixture_stack(path: Path | None) -> Path | None:
    """Return the fixture's declared ``TECHNOLOGY_STACK.md``, validated, or ``None``.

    The technology stack is configuration, not a command-line decision: a fixture that
    must be built in a particular language ships the decision-of-record artifact itself.
    It is seeded into the Target between ``init`` and ``analyze``, where the existing
    never-overwrite contract makes it authoritative for the rest of the lifecycle.

    Validation is strict here because a typo would otherwise degrade silently into a
    missing context file at build time, long after the run stopped being cheap.
    """
    if path is None:
        return None
    try:
        entries = technology_stack.parse(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise SpecificationError(f"Unreadable UAT fixture technology stack: {path}") from exc
    if not entries:
        raise SpecificationError(f"UAT fixture technology stack declares no technologies: {path}")
    catalog = set(technology_stack.rigging_names())
    unknown = sorted({name for name in technology_stack.stack_files_from(entries)} - catalog)
    if unknown:
        raise SpecificationError(
            f"UAT fixture technology stack names unknown Rigging files: {', '.join(unknown)}"
        )
    return path


#: METADATA.md fields the run owns. A kit that declares one would either replay a stale
#: lifecycle state into a fresh Target or, in the case of ``build_dir``, redirect the build out
#: of the run's own build root and destroy its isolation.
_RUN_OWNED_METADATA_FIELDS = (
    "version",
    "build_state",
    "build_sub_state",
    "last_analyzed",
    "last_planned",
    "last_built",
    "build_dir",
)


def _fixture_metadata(path: Path | None, target: str) -> Path | None:
    """Return the fixture's authored ``METADATA.md``, validated, or ``None``.

    The file is copied whole over the scaffold ``init`` wrote, so it must be a complete
    METADATA.md for this Target and must not carry lifecycle state. Both faults are silent
    otherwise: a mismatched ``name`` renames the Target mid-run, and a populated ``build_state``
    would tell every later command the run is further along than it is.
    """
    if path is None:
        return None
    try:
        fields = parse_metadata(path)
    except OSError as exc:
        raise SpecificationError(f"Unreadable UAT fixture metadata: {path}") from exc
    if not fields:
        raise SpecificationError(f"UAT fixture metadata declares no fields: {path}")
    declared_name = fields.get("name", "").strip()
    if declared_name != target:
        raise SpecificationError(
            f"UAT fixture metadata declares name {declared_name!r}, expected {target!r}: {path}"
        )
    populated = [key for key in _RUN_OWNED_METADATA_FIELDS if fields.get(key, "").strip()]
    if populated:
        raise SpecificationError(
            "UAT fixture metadata must leave run-owned fields blank ("
            + ", ".join(populated)
            + f"): {path}"
        )
    return path


def _fixture_compass(path: Path | None) -> Path | None:
    """Return the fixture's authored ``COMPASS.md``, validated, or ``None``.

    Two rules, both of which decide whether ``analyze`` honors the file. It must carry the three
    Compass body sections, and it must not contain an HTML comment: ``analyze`` treats any
    comment as an unfilled template marker and overwrites the file, so a seeded Compass that
    carries one is silently replaced by a model-composed Compass and the kit governs nothing.
    """
    if path is None:
        return None
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise SpecificationError(f"Unreadable UAT fixture Compass: {path}") from exc
    missing = [
        name for name in ("## Compass", "## Constraints", "## Guardrails") if name not in text
    ]
    if missing:
        raise SpecificationError(
            f"UAT fixture Compass is missing required sections {', '.join(missing)}: {path}"
        )
    if "<!--" in text:
        raise SpecificationError(
            "UAT fixture Compass must not contain an HTML comment — analyze reads one as an "
            f"unfilled template and overwrites the file: {path}"
        )
    return path


def _canonical_kit_dir(root: Path, selected: str) -> Path:
    """Return the kit directory as it is spelled on disk, not as the operator typed it.

    A case-insensitive filesystem — every Windows-backed workspace — opens ``uat/Commonmark``
    for a directory named ``CommonMark``. Every path a run records is then built from the typed
    spelling, and the report's attempt to state those paths relative to the kit fails on the
    mismatch, so the published receipt links absolute workspace paths nobody else can open.
    """
    candidate = root / selected
    if candidate.name in {path.name for path in root.iterdir() if path.is_dir()}:
        return candidate
    lowered = selected.lower()
    for path in sorted(root.iterdir()):
        if path.is_dir() and path.name.lower() == lowered:
            return path
    return candidate


def _fixture_speckit(kit: Path, value: object, argv: Sequence[str], *, where: str) -> Path | None:
    """Validate a kit's Spec Kit root: a directory strictly inside the kit with ``specs/``.

    The whole root is admitted, so it may not contain a file the kit's graders or oracles use.
    """
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise SpecificationError(f"UAT fixture speckit must be a kit-relative path: {where}")
    kit = kit.resolve()
    root = (kit / value).resolve()
    if root == kit or not root.is_relative_to(kit):
        raise SpecificationError(f"UAT fixture speckit root must lie inside the kit: {value}")
    if not (root / "specs").is_dir():
        raise SpecificationError(f"UAT fixture speckit root has no specs/ directory: {value}")
    prefix = "{kit}/"
    for item in argv:
        for token in item.split():
            kit_path = (
                (kit / token[len(prefix) :]).resolve()
                if token.startswith(prefix)
                else Path(token).resolve()
                if token.startswith(str(kit) + os.sep)
                else None
            )
            if kit_path is not None and kit_path.is_relative_to(root):
                raise SpecificationError(
                    f"UAT fixture speckit root contains a grader or oracle file: {token}"
                )
    if (root / "uat.json").exists():
        raise SpecificationError(f"UAT fixture speckit root contains uat.json: {value}")
    return root


def discover_fixtures(root: Path, selected: str | None = None) -> tuple[UATFixture, ...]:
    """Discover the configured UAT kits under ``root``.

    A kit is a directory holding ``uat.json``. Sweeping the root skips anything else, because a
    kit's own ``runs/`` history and a published repository's supporting directories live beside
    the kits and are not themselves runnable. Naming a kit explicitly still errors when it has
    no configuration, so a typo is never silently ignored.
    """
    if not root.is_dir():
        raise SpecificationError(f"UAT kit directory does not exist: {root}")
    directories = (
        [_canonical_kit_dir(root, selected)]
        if selected
        else sorted(path for path in root.iterdir() if (path / "uat.json").is_file())
    )
    fixtures: list[UATFixture] = []
    for directory in directories:
        if not directory.is_dir():
            raise SpecificationError(f"Unknown UAT kit: {directory.name}")
        config_path = directory / "uat.json"
        if not config_path.is_file():
            raise SpecificationError(f"UAT kit has no uat.json: {directory}")
        try:
            config = json.loads(config_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise SpecificationError(f"Invalid UAT fixture configuration: {config_path}") from exc
        if not isinstance(config, dict):
            raise SpecificationError(f"UAT fixture configuration must be an object: {config_path}")
        target = str(config.get("target") or directory.name).strip()
        raw_sources = config.get("sources")
        raw_test_command = config.get("test_command")
        raw_acceptance = config.get("acceptance")
        raw_sea_trials = config.get("sea_trials")
        raw_stack = config.get("technology_stack")
        raw_compass = config.get("compass")
        raw_metadata = config.get("metadata")
        expected_verdict = _expected_verdict(config.get("expect"), where=str(config_path))
        raw_speckit = config.get("speckit")
        if raw_speckit is not None and raw_sources is None:
            raw_sources = []
        if (
            not isinstance(raw_sources, list)
            or (not raw_sources and raw_speckit is None)
            or not all(isinstance(item, str) and item.strip() for item in raw_sources)
        ):
            raise SpecificationError(
                f"UAT fixture sources must be a nonempty list of paths: {config_path}"
            )
        if config.get("updates"):
            raise SpecificationError(
                f"UAT fixture updates are replaced by refit_phases: {config_path}"
            )
        refit_phases = phases_from_config(
            config.get("refit_phases"), directory, where=str(config_path)
        )
        requires_original_run = config.get("requires_original_run", False)
        if type(requires_original_run) is not bool:
            raise SpecificationError(f"requires_original_run must be a boolean: {config_path}")
        refit_from_baseline = config.get("refit_from_baseline", False)
        if type(refit_from_baseline) is not bool or (
            refit_from_baseline and (not raw_speckit or not refit_phases or requires_original_run)
        ):
            raise SpecificationError(
                f"Invalid Spec Kit refit_from_baseline declaration: {config_path}"
            )
        acceptance = contract_from_config(raw_acceptance, where=str(config_path))
        # ``{kit}`` names the kit's own directory, so a grader is never copied into build context.
        kit_values = {"kit": str(directory.resolve())}
        acceptance = replace(acceptance, full=expand(acceptance.full, kit_values))
        story_guidance = guidance_from_config(raw_acceptance, where=str(config_path))
        # The scoring entry point and the run's test command are the same command by construction;
        # a fixture only states it twice when it wants them to differ.
        if raw_test_command is None:
            raw_test_command = list(acceptance.full)
        if (
            not isinstance(raw_test_command, list)
            or not raw_test_command
            or not all(isinstance(item, str) and item for item in raw_test_command)
        ):
            raise SpecificationError(
                f"UAT fixture test_command must be a nonempty argv list: {config_path}"
            )
        raw_test_command = list(expand(tuple(raw_test_command), kit_values))

        def resolve_paths(items: list[str], field: str) -> tuple[Path, ...]:
            resolved: list[Path] = []
            for item in items:
                source = (directory / item).resolve()
                if not source.is_relative_to(directory.resolve()) or not source.is_file():
                    raise SpecificationError(f"Invalid UAT fixture {field} path: {item}")
                resolved.append(source)
            return tuple(resolved)

        def resolve_optional_path(value: object, field: str) -> Path | None:
            if value is None:
                return None
            if not isinstance(value, str) or not value.strip():
                raise SpecificationError(f"UAT fixture {field} must be a path: {config_path}")
            return resolve_paths([value], field)[0]

        sources = resolve_paths(raw_sources, "source")
        speckit_root = _fixture_speckit(
            directory,
            raw_speckit,
            (
                *acceptance.full,
                *raw_test_command,
                *(a for p in refit_phases for s in p.steps for a in s.argv),
            ),
            where=str(config_path),
        )
        if speckit_root is None and any(
            "{speckit_root}" in a for p in refit_phases for s in p.steps for a in s.argv
        ):
            raise SpecificationError(
                f"UAT fixture uses {{speckit_root}} without a speckit root: {config_path}"
            )
        if speckit_root is not None:
            outside = [s for s in sources if not s.is_relative_to(speckit_root)]
            if outside:
                raise SpecificationError(
                    f"UAT fixture source lies outside its speckit root: {outside[0]}"
                )
            sources = sources or tuple(sorted(p for p in speckit_root.rglob("*") if p.is_file()))
        declared_sea_trials = resolve_optional_path(raw_sea_trials, "sea_trials")
        declared_stack = resolve_optional_path(raw_stack, "technology_stack")
        declared_compass = _fixture_compass(resolve_optional_path(raw_compass, "compass"))
        declared_metadata = _fixture_metadata(
            resolve_optional_path(raw_metadata, "metadata"), target
        )
        source_names = [source.name for source in sources]
        if speckit_root is None and len(source_names) != len(set(source_names)):
            raise SpecificationError(
                f"UAT fixture sources collide after import flattening: {config_path}"
            )
        if not target:
            raise SpecificationError(f"UAT fixture target is empty: {directory}")
        # A fixture without a governed full gate has no oracle the build cannot author, so
        # ``score release`` grades it on the LLM's judgement alone — and a criterion the grader
        # cannot settle is MANUAL, which never blocks. That is how a Target with four of sixteen
        # stories built recorded PASSED. The declaration is therefore required, not optional.
        if not acceptance.full:
            raise SpecificationError(
                "UAT fixture must declare acceptance.full, the governed scoring entry point: "
                f"{config_path}"
            )
        fixtures.append(
            UATFixture(
                directory.name,
                target,
                directory,
                sources,
                tuple(raw_test_command),
                _fixture_stack(declared_stack),
                _fixture_sea_trials(declared_sea_trials),
                declared_compass,
                acceptance,
                story_guidance,
                expected_verdict,
                declared_metadata,
                refit_phases,
                requires_original_run,
                speckit_root,
                refit_from_baseline,
            )
        )
    if not fixtures:
        raise SpecificationError(f"No UAT kits found under: {root}")
    return tuple(fixtures)


def _pump(
    pipe: IO[bytes], handle: IO[bytes], source: str, sink: StepSink | None
) -> threading.Thread:
    """Copy one child stream to its evidence log and, when watched, to the console.

    The log receives the child's bytes unaltered. The sink receives incrementally decoded text
    as each read completes, so a caller can display output while the command is still running.
    """
    decoder = codecs.getincrementaldecoder("utf-8")("replace")

    def drain() -> None:
        try:
            while True:
                data = pipe.read(_STREAM_CHUNK_BYTES)
                if not data:
                    break
                handle.write(data)
                handle.flush()
                if sink is not None:
                    text = decoder.decode(data)
                    if text:
                        sink.chunk(source, text)
            if sink is not None:
                tail = decoder.decode(b"", True)
                if tail:
                    sink.chunk(source, tail)
        finally:
            pipe.close()

    return threading.Thread(target=drain, daemon=True)


def _application_environment(build_dir: Path, env: dict[str, str]) -> dict[str, str]:
    """Select the existing Target Python for final application observations."""
    venv = build_dir / ".venv"
    if not venv.exists() and not venv.is_symlink():
        return env.copy()
    from drydock.target_environment import resolve_target_environment

    selected = resolve_target_environment(build_dir)
    if selected.detail != "Target .venv selected" or selected.interpreter is None:
        raise DrydockError(
            f"Target environment is incomplete: {venv}; "
            "restore it from the project's declared dependencies before testing"
        )
    executable_dir = str(selected.interpreter.parent.absolute())
    return {**env, "PATH": os.pathsep.join((executable_dir, env.get("PATH", "")))}


def subprocess_runner(
    argv: Sequence[str],
    cwd: Path,
    env: dict[str, str],
    output_dir: Path,
    label: str,
    *,
    sink: StepSink | None = None,
) -> CommandResult:
    """Run one child Drydock command, persisting and optionally streaming its console output.

    Output is teed rather than captured: a UAT step can run for many minutes, and withholding
    its output until the process exits leaves the operator unable to distinguish progress from
    a stall.
    """
    stdout_path = output_dir / f"{label}.stdout.log"
    stderr_path = output_dir / f"{label}.stderr.log"
    if sink is not None:
        sink.step(argv, label)
    started = time.monotonic()
    proc = subprocess.Popen(  # noqa: S603 - argv is built by this module, never a shell string
        list(argv),
        cwd=cwd,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        bufsize=0,
    )
    with stdout_path.open("wb") as out_handle, stderr_path.open("wb") as err_handle:
        assert proc.stdout is not None and proc.stderr is not None  # noqa: S101 - PIPE guarantee
        pumps = (
            _pump(proc.stdout, out_handle, "stdout", sink),
            _pump(proc.stderr, err_handle, "stderr", sink),
        )
        for pump in pumps:
            pump.start()
        returncode = proc.wait()
        for pump in pumps:
            pump.join()
    elapsed_ms = round((time.monotonic() - started) * 1000)
    if sink is not None:
        sink.finish(returncode, elapsed_ms)
    return CommandResult(
        argv=tuple(argv),
        returncode=returncode,
        elapsed_ms=elapsed_ms,
        stdout_path=str(stdout_path),
        stderr_path=str(stderr_path),
        label=label,
        cwd=str(cwd),
    )


def execution_ids(records: Path) -> tuple[str, ...]:
    """Return every LLM execution identifier recorded so far, in the order it was written.

    Reading the log before and after a child command names exactly the executions that command
    produced. The alternative — matching call banners in captured console output — misses every
    call a command makes without printing one, which is all of them for ``drydock build``.
    """
    if not records.is_file():
        return ()
    found: list[str] = []
    try:
        text = records.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ()
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(payload, dict) and payload.get("execution_id"):
            found.append(str(payload["execution_id"]))
    return tuple(found)


def make_streaming_runner(sink: StepSink) -> Runner:
    """Bind ``sink`` to the standard runner so the pipeline stays unaware of the console."""

    def runner(
        argv: Sequence[str], cwd: Path, env: dict[str, str], output_dir: Path, label: str
    ) -> CommandResult:
        return subprocess_runner(argv, cwd, env, output_dir, label, sink=sink)

    return runner


def _file_evidence(path: Path, case_root: Path) -> dict[str, object]:
    """Describe one preserved evidence artifact without relying on absolute paths."""
    content = path.read_bytes()
    return {
        "path": path.relative_to(case_root).as_posix(),
        "bytes": len(content),
        "sha256": hashlib.sha256(content).hexdigest(),
    }


def _collect_evidence(
    case_root: Path, workspace: Path, evidence_dir: Path, commands: Sequence[CommandResult]
) -> Path:
    """Collect command and LLM transcripts into a stable, indexed UAT evidence bundle."""
    llm_logs = workspace / "logs"
    prompts_dir = evidence_dir / "prompts"
    outputs_dir = evidence_dir / "prompt_outputs"
    raw_dir = evidence_dir / "provider_raw"
    activity_dir = evidence_dir / "llm_logs"
    for path in (prompts_dir, outputs_dir, raw_dir, activity_dir):
        path.mkdir(parents=True, exist_ok=True)

    llm_artifacts: list[dict[str, object]] = []
    artifact_groups = (
        ("prompt", "*.prompt.md", prompts_dir),
        ("prompt_output", "*.output.txt", outputs_dir),
        ("provider_raw", "*.raw.jsonl", raw_dir),
        ("llm_log", "*.llm.log", activity_dir),
    )
    if llm_logs.is_dir():
        for kind, pattern, destination in artifact_groups:
            for source in sorted(llm_logs.glob(pattern)):
                target = destination / source.name
                shutil.copyfile(source, target)
                artifact = _file_evidence(target, case_root)
                artifact["kind"] = kind
                llm_artifacts.append(artifact)
        records = llm_logs / "llm.jsonl"
        if records.is_file():
            target = evidence_dir / "llm.jsonl"
            shutil.copyfile(records, target)
            artifact = _file_evidence(target, case_root)
            artifact["kind"] = "llm_execution_records"
            llm_artifacts.append(artifact)

    command_artifacts: list[dict[str, object]] = []
    for index, command in enumerate(commands, start=1):
        entry: dict[str, object] = {
            "sequence": index,
            "label": command.label,
            "argv": list(command.argv),
            "cwd": command.cwd,
            "returncode": command.returncode,
            "elapsed_ms": command.elapsed_ms,
        }
        for stream, value in (("stdout", command.stdout_path), ("stderr", command.stderr_path)):
            path = Path(value)
            if path.is_file() and path.is_relative_to(case_root):
                entry[stream] = _file_evidence(path, case_root)
        command_artifacts.append(entry)

    manifest = {
        "schema_version": 1,
        "commands": command_artifacts,
        "llm_artifacts": llm_artifacts,
    }
    manifest_path = evidence_dir / "manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    lines = [
        "# UAT Evidence",
        "",
        "The manifest records relative paths, byte counts, and SHA-256 hashes for the preserved evidence.",
        "",
        f"- Commands: {len(command_artifacts)} (stdout and stderr captured separately)",
        f"- Prompts: {sum(item['kind'] == 'prompt' for item in llm_artifacts)}",
        f"- Prompt outputs: {sum(item['kind'] == 'prompt_output' for item in llm_artifacts)}",
        f"- Provider raw transcripts: {sum(item['kind'] == 'provider_raw' for item in llm_artifacts)}",
        f"- LLM activity logs: {sum(item['kind'] == 'llm_log' for item in llm_artifacts)}",
        "- Machine index: `manifest.json`",
        "",
    ]
    (evidence_dir / "README.md").write_text("\n".join(lines), encoding="utf-8")
    return manifest_path


def _release_verdict(target_dir: Path) -> str:
    """Return the release gate's own verdict — ``PASSED``, ``FAILED``, ``ERROR`` — or ``""``.

    Read from the Target's score evidence rather than from the command's exit code, which cannot
    carry three states: a run Drydock could not grade and a product that failed both exit 1, and
    charging the first to the product is the mistake the verdict model exists to remove.
    """
    record_path = target_dir / "evidence" / "score-release.json"
    try:
        payload = json.loads(record_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return ""
    verdict = payload.get("verdict") if isinstance(payload, dict) else None
    return str(verdict) if isinstance(verdict, str) else ""


def _release_attestations(target_dir: Path) -> tuple[str, ...]:
    """Return the unproven guardrails the release gate handed back for manual verification.

    Read from the Target's own score evidence rather than the console stream, so a resumed or
    re-reported run recovers the same list. A run that never reached ``score release``, or an
    older record predating the field, simply has none.
    """
    record_path = target_dir / "evidence" / "score-release.json"
    try:
        payload = json.loads(record_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return ()
    if not isinstance(payload, dict):
        return ()
    items = payload.get("attestations")
    return tuple(str(item) for item in items) if isinstance(items, list) else ()


def _assertion_outcomes(target_dir: Path, target: str, records_path: Path) -> dict[str, int]:
    """Count check outcomes without inferring whether the product or oracle is defective."""
    empty = {"passed": 0, "failed": 0, "unverified": 0, "defect_ownership_undetermined": 0}
    try:
        report = build_score_report(target, target_dir, records_path=records_path)
    except (OSError, ValueError):
        return empty
    passed = report.passed_checks
    unverified = report.unverified_checks
    # The build report's denominator already excludes UNVERIFIED checks. Subtracting them
    # again hides real failures whenever the block also contains harness defects.
    failed = max(report.total_checks - passed, 0)
    return {
        "passed": passed,
        "failed": failed,
        "unverified": unverified,
        "defect_ownership_undetermined": failed + unverified,
    }


def _usage_totals(records_path: Path) -> dict[str, int]:
    records, invalid = read_records(records_path)
    totals = {
        "calls": 0,
        "input_tokens": 0,
        "cached_input_tokens": 0,
        "fresh_input_tokens": 0,
        "output_tokens": 0,
        "llm_elapsed_ms": 0,
        "invalid_records": invalid,
    }
    for record in records:
        job = record.get("job") if isinstance(record.get("job"), dict) else {}
        result = record.get("result") if isinstance(record.get("result"), dict) else {}
        stats = result.get("stats") if isinstance(result.get("stats"), dict) else {}
        total, cached, output = normalize_tokens(str(job.get("llm") or ""), stats)
        totals["calls"] += 1
        totals["input_tokens"] += total
        totals["cached_input_tokens"] += cached
        totals["fresh_input_tokens"] += max(total - cached, 0)
        totals["output_tokens"] += output
        try:
            totals["llm_elapsed_ms"] += int(stats.get("elapsed_ms") or 0)
        except (TypeError, ValueError):
            pass
    return totals


def seed_sea_trials(fixture: UATFixture, workspace: Path) -> Path | None:
    """Place the fixture's frozen Sea Trials in the Target before ``analyze`` authors any.

    ``analyze`` never overwrites an existing ``SEA_TRIALS.md``, so seeding it here makes the
    fixture's contract the exam for the whole run. Returns the written path, or ``None`` when
    the fixture is content to let ``analyze`` generate criteria — which is the right choice for
    a real Target, where generating them is the product.
    """
    if fixture.sea_trials is None:
        return None
    target_dir = workspace / "targets" / fixture.target
    target_dir.mkdir(parents=True, exist_ok=True)
    destination = target_dir / sea_trials.FILENAME
    shutil.copyfile(fixture.sea_trials, destination)
    return destination


def seed_compass(fixture: UATFixture, workspace: Path) -> Path | None:
    """Place the fixture's authored Compass in the Target before ``analyze`` composes one.

    The Compass is the earliest artifact every later stage reads: ``analyze`` injects it,
    ``plan`` injects it, and every build step stacks it whole under the ``compass`` role. A kit
    that leaves it to ``analyze`` gets a Compass composed from whichever imported source the
    model classified as intent, which makes the project's governing rules a model output rather
    than a declared input. Seeding it here makes them an input.

    ``analyze`` preserves a populated ``COMPASS.md`` and normalizes only the Drydock-owned Build
    Write Guardrail into it, so the authored body survives the run unchanged. Seed the body
    without a guardrail block: ``analyze`` writes that section itself.
    """
    if fixture.compass is None:
        return None
    target_dir = workspace / "targets" / fixture.target
    target_dir.mkdir(parents=True, exist_ok=True)
    destination = target_dir / "COMPASS.md"
    shutil.copyfile(fixture.compass, destination)
    # One Compass. Imported material routed to the Compass disposition by the Analysis is not
    # appended to a Compass the kit authored.
    mark_compass_authored(target_dir)
    return destination


def seed_metadata(fixture: UATFixture, workspace: Path) -> Path | None:
    """Place the fixture's authored ``METADATA.md`` over the scaffold ``init`` wrote.

    ``analyze`` backfills ``stack``, ``display_name``, and ``short_description`` with
    ``overwrite=False``, so a value present here is the value the whole run uses and the model's
    proposal is discarded. The file is copied whole rather than merged: the kit's copy and the
    Target's copy are then the same artifact, which is what makes a hand-run of the same sequence
    reproduce the harness exactly. Lifecycle fields are validated blank at fixture load, so the
    copy cannot carry state into a Target that has none.
    """
    if fixture.metadata is None:
        return None
    target_dir = workspace / "targets" / fixture.target
    target_dir.mkdir(parents=True, exist_ok=True)
    destination = target_dir / METADATA_NAME
    shutil.copyfile(fixture.metadata, destination)
    return destination


def seed_acceptance_contract(fixture: UATFixture, workspace: Path) -> Path | None:
    """Place the fixture's governed release gate in the Target before the build.

    This is the fixture acting as Commander. The gate is one of only two things in the run that
    can close a story ``closed/verified`` or fail the release, and nothing the model writes can
    reach it — ``ACCEPTANCE.json`` is not a Blueprint artifact and no LLM-assisted command emits
    it. UAT populates the same target-level contract the build and scoring engines read for a
    real Target, so the two cannot drift apart.
    """
    if not fixture.acceptance.full:
        return None
    target_dir = workspace / "targets" / fixture.target
    target_dir.mkdir(parents=True, exist_ok=True)
    return write_contract(target_dir, fixture.acceptance)


def seed_story_guidance(fixture: UATFixture, workspace: Path) -> Path | None:
    """Place the fixture's Commander story guidance in the Target before ``analyze`` runs.

    Seeded at ``init`` rather than later because ``analyze`` reads it: guidance that arrives
    after the Story List exists cannot shape it, which is the whole reason to declare it.
    """
    if not fixture.story_guidance.declared:
        return None
    target_dir = workspace / "targets" / fixture.target
    target_dir.mkdir(parents=True, exist_ok=True)
    return write_guidance(target_dir, fixture.story_guidance)


DECISIONS_FILENAME = "DECISIONS.json"


def prior_decisions(fixture: UATFixture, case_root: Path) -> tuple[Decision, ...]:
    """Return the human-answered decisions from this project's most recent completed run.

    UAT is a process, not a clean room. A question an operator answered once has been answered
    for the project, and making the next run re-ask it would measure the operator's patience
    rather than Drydock. Only ``commander_direction`` carries: that is what a human typed.
    ``system_choice`` is Drydock's own proposal and is re-derived every run, so carrying it
    would cache a machine decision and hide the fact that Drydock stopped making it.
    """
    runs_root = fixture.root / "runs"
    if not runs_root.is_dir():
        return ()
    for run_dir in sorted((path for path in runs_root.iterdir() if path.is_dir()), reverse=True):
        if run_dir == case_root:
            continue
        path = run_dir / "inputs" / DECISIONS_FILENAME
        if not path.is_file():
            continue
        answered = tuple(item for item in load_decisions(path) if item.commander_direction)
        if answered:
            return answered
    return ()


def seed_prior_decisions(fixture: UATFixture, workspace: Path, case_root: Path) -> Path | None:
    """Place previously answered decisions in the Target before any stage reads them."""
    answered = prior_decisions(fixture, case_root)
    if not answered:
        return None
    target_dir = workspace / "targets" / fixture.target
    target_dir.mkdir(parents=True, exist_ok=True)
    path = target_dir / DECISIONS_FILENAME
    current = {item.id: item for item in load_decisions(path)}
    for item in answered:
        current[item.id] = item
    write_decisions(path, tuple(sorted(current.values(), key=lambda record: record.id)))
    return path


def capture_decisions(fixture: UATFixture, workspace: Path, case_root: Path) -> Path | None:
    """Copy the run's decisions into ``inputs/`` so the next run can re-enter them.

    The Target copy is sealed inside the run's workspace, which is a record of what happened,
    not an input to anything. ``inputs/`` is where a run's seeded material lives, so this is the
    file the next run reads.
    """
    source = workspace / "targets" / fixture.target / DECISIONS_FILENAME
    if not source.is_file():
        return None
    destination = case_root / "inputs" / DECISIONS_FILENAME
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, destination)
    return destination


def seed_technology_stack(fixture: UATFixture, workspace: Path) -> Path | None:
    """Place the fixture's declared stack in the Target before ``analyze`` proposes one.

    ``analyze`` never overwrites an existing ``TECHNOLOGY_STACK.md``, so seeding it here
    makes the fixture's declaration the decision of record and ``plan`` reads it as the
    sole stack authority. Returns the written path, or ``None`` when the fixture is
    content to let ``analyze`` choose.
    """
    if fixture.stack is None:
        return None
    target_dir = workspace / "targets" / fixture.target
    target_dir.mkdir(parents=True, exist_ok=True)
    destination = target_dir / technology_stack.FILENAME
    shutil.copyfile(fixture.stack, destination)
    return destination


#: Where a resume moves the steps it is about to replace. The superseded attempt stays inside the
#: run's evidence, but out of the live step listing, so ``NN-label`` means one thing only: the
#: step the current run recorded at position ``NN``.
SUPERSEDED_DIRNAME = "superseded"


def _retained_steps(prior_commands: Sequence[CommandResult], start: int) -> int:
    """Return how many recorded steps a resume at stage index *start* keeps.

    Everything from the first step owned by the resumed stage onward is about to be executed
    again, so it is not carried forward: the resumed run re-records those positions itself. A
    step whose label maps to no stage cannot be attributed, so it is kept.
    """
    for index, command in enumerate(prior_commands):
        stage = stage_for_label(command.label, default="")
        if stage and stage_index(stage) >= start:
            return index
    return len(prior_commands)


def _supersede_steps(command_logs: Path, keep: int, stamp: str) -> Path | None:
    """Move every step log past position *keep* into a timestamped superseded directory.

    A resume rewrites the tail of the run, so the prior tail cannot stay in place: two files
    would claim the same step number. It is moved rather than deleted because the failure that
    made the resume necessary is the evidence an operator came for. Returns the archive
    directory, or ``None`` when there was nothing to supersede.
    """
    if not command_logs.is_dir():
        return None
    stale = sorted(
        path
        for path in command_logs.glob("*.log")
        if path.name.split("-", 1)[0].isdigit() and int(path.name.split("-", 1)[0]) > keep
    )
    if not stale:
        return None
    archive = command_logs / SUPERSEDED_DIRNAME / stamp
    archive.mkdir(parents=True, exist_ok=True)
    for path in stale:
        shutil.move(str(path), str(archive / path.name))
    return archive


def _prior_run(case_root: Path) -> tuple[tuple[CommandResult, ...], int]:
    """Load a prior attempt's commands and build-pass count from its ``result.json``.

    Carrying the earlier commands forward keeps the receipt an honest record of everything the
    run directory actually executed, including the failure that made a resume necessary.
    """
    path = case_root / "result.json"
    if not path.is_file():
        return (), 0
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SpecificationError(f"Unreadable prior UAT result: {path}") from exc
    if not isinstance(payload, dict):
        raise SpecificationError(f"Prior UAT result must be an object: {path}")

    def absolute(value: object) -> str:
        text = str(value or "")
        if not text:
            return text
        candidate = Path(text)
        return text if candidate.is_absolute() else str(case_root / candidate)

    commands = []
    for item in payload.get("commands") or []:
        if not isinstance(item, dict):
            continue
        commands.append(
            CommandResult(
                argv=tuple(str(part) for part in item.get("argv") or ()),
                returncode=int(item.get("returncode") or 0),
                elapsed_ms=int(item.get("elapsed_ms") or 0),
                stdout_path=absolute(item.get("stdout_path")),
                stderr_path=absolute(item.get("stderr_path")),
                label=str(item.get("label") or ""),
                cwd=absolute(item.get("cwd")),
                llm_executions=tuple(
                    str(value) for value in item.get("llm_executions") or () if value
                ),
                purpose=str(item.get("purpose") or ""),
            )
        )
    try:
        passes = int(payload.get("build_passes") or 0)
    except (TypeError, ValueError):
        passes = 0
    return tuple(commands), passes


def run_sort_key(run_id: str) -> str:
    """Order run identifiers chronologically across identifier formats.

    Run identifiers are UTC timestamps, so lexical order is chronological order — except
    that the retired ``20260809T204459.901240Z`` form and the current ``20260809.204459``
    form punctuate differently. Comparing the digits alone is chronological for both.
    """
    return "".join(character for character in run_id if character.isdigit())


def resolve_run_dir(fixture: UATFixture, run: str | None = None) -> Path:
    """Return the recorded run selected explicitly or by the kit's current-run pointer."""
    runs = fixture.root / "runs"
    if run:
        candidate = runs / run
        if not (candidate / "result.json").is_file():
            raise SpecificationError(f"No such run for kit {fixture.name}: {candidate}")
        return candidate
    pointer = fixture.root / LATEST_RUN_FILENAME
    if pointer.is_file():
        run_id = pointer.read_text(encoding="utf-8").strip()
        candidate = runs / run_id
        if run_id and (candidate / "result.json").is_file():
            return candidate
    existing = (
        sorted(
            (path for path in runs.iterdir() if (path / "result.json").is_file()),
            key=lambda path: run_sort_key(path.name),
        )
        if runs.is_dir()
        else []
    )
    if not existing:
        raise SpecificationError(f"No completed run to resume for kit {fixture.name}: {runs}")
    return existing[-1]


def record_latest_run(fixture: UATFixture, run_id: str) -> None:
    """Persist the kit's current run after its result record exists.

    A UAT run identifier is the operator-facing selection, not an inference from directory
    timestamps.  A stale pointer caused by manual removal is deliberately ignored by
    :func:`resolve_run_dir`, which falls back to the latest complete run still on disk.
    """
    destination = fixture.root / LATEST_RUN_FILENAME
    temporary = destination.with_suffix(".tmp")
    temporary.write_text(f"{run_id}\n", encoding="utf-8")
    temporary.replace(destination)


#: The lifecycle stage that owns each recorded step label. An operator reads the step table of a
#: failed run and knows which step to re-enter; this is the translation from that step number back
#: to the stage the resume machinery understands. Exact labels are matched first because ``init``
#: is a prefix of ``initial-ready``.
_EXACT_LABEL_STAGES: dict[str, str] = {
    "init": "init",
    "import-sources": "import",
    "speckit": "import",
    "analyze": "analyze",
    "plan": "plan",
    "test": "test",
}

_PREFIX_LABEL_STAGES: tuple[tuple[str, str], ...] = (
    # Verification and its repair are independently resumable. They consume the generated
    # Blueprint and must complete before Build can resume.
    ("after-speckit-", "import"),
    ("after-plan-", "verify"),
    ("plan-verify", "verify"),
    ("plan-repair", "verify"),
    ("initial-", "build"),
    ("after-initial-", "build"),
    ("refit-", "refit"),
    ("after-refit-", "refit"),
    ("score-", "score"),
)

_STEP_PREFIX_RE = re.compile(r"^\d+-")


def stage_for_label(label: str, *, default: str | None = None) -> str:
    """Return the resumable stage that produced the step recorded as *label*.

    Passing ``default`` returns it instead of raising, for callers classifying a whole recorded
    run where one unattributable label must not stop the work.
    """
    name = _STEP_PREFIX_RE.sub("", label)
    stage = _EXACT_LABEL_STAGES.get(name)
    if stage:
        return stage
    for prefix, candidate in _PREFIX_LABEL_STAGES:
        if name.startswith(prefix):
            return candidate
    if default is not None:
        return default
    raise SpecificationError(
        f"Step {label!r} belongs to no resumable stage; resume with --stage instead."
    )


@dataclass(frozen=True)
class RunStep:
    """One numbered step of a recorded run, with the stage a resume would re-enter."""

    number: int
    label: str
    stage: str
    returncode: int


def run_steps(case_root: Path) -> tuple[RunStep, ...]:
    """Number the steps of a recorded run so an operator can name one instead of a stage."""
    commands, _ = _prior_run(case_root)
    if not commands:
        raise SpecificationError(f"No recorded steps in {case_root}")
    steps: list[RunStep] = []
    for number, command in enumerate(commands, start=1):
        label = command.label or f"step-{number:02d}"
        steps.append(RunStep(number, label, stage_for_label(label), command.returncode))
    return tuple(steps)


def resolve_step_stage(
    fixture: UATFixture, run: str | None, step: int
) -> tuple[str, RunStep, RunStep]:
    """Translate a recorded step number into the stage a resume re-enters.

    A stage is the atomic entry unit: re-entering at the stage that owns the step replays that
    stage from its start. There is no mid-stage entry, because a stage's later commands read
    what its earlier ones produced. The third element is that starting step — the step execution
    actually resumes at, which is the requested one only when it opens its stage.
    """
    case_root = resolve_run_dir(fixture, run)
    steps = run_steps(case_root)
    if step < 1 or step > len(steps):
        raise SpecificationError(
            f"Step {step} is out of range for {case_root.name}: it recorded {len(steps)} steps."
        )
    resolved = steps[step - 1]
    # ``init`` is not a resume: it creates the workspace the run directory already holds. An
    # operator asking to re-enter there wants a new run, which is what plain ``drydock uat`` is.
    if resolved.stage == "init":
        raise SpecificationError(
            f"Step {step} ({resolved.label}) belongs to stage 'init', which creates the run. "
            f"Start a new run with: drydock uat {fixture.name}"
        )
    entry = next(item for item in steps if item.stage == resolved.stage)
    return case_root.name, resolved, entry


def _step_table_lines(steps: Sequence[RunStep]) -> list[str]:
    """Render one step per line, in the exact form both ``--steps`` and ``status`` print it."""
    width = max(len(step.label) for step in steps)
    return [
        f"  {step.number:>3}  {step.label:<{width}}  {step.stage:<8}  exit {step.returncode}"
        for step in steps
    ]


def render_steps(fixture: UATFixture, run: str | None) -> str:
    """Render the recorded step table an operator reads before choosing ``--from-step``."""
    case_root = resolve_run_dir(fixture, run)
    steps = run_steps(case_root)
    lines = [f"{fixture.name} run {case_root.name}", "", *_step_table_lines(steps)]
    lines.extend([
        "",
        f"Resume with: drydock uat {fixture.name} --from-step <n> [--run {case_root.name}]",
    ])
    return "\n".join(lines)


#: The Target artifact each resumable stage consumes, and the stage that produces it. A resume
#: into a stage whose input the prior attempt never produced would otherwise fail several
#: commands later with a message about the missing artifact rather than the wrong entry point.
_STAGE_PREREQUISITES: dict[str, tuple[str, str]] = {
    "import": ("METADATA.md", "init"),
    "analyze": ("METADATA.md", "init"),
    "plan": ("ANALYSIS.md", "analyze"),
    "verify": ("MANIFEST.md", "plan"),
    "build": ("MANIFEST.md", "plan"),
    "refit": ("MANIFEST.md", "plan"),
    "test": ("MANIFEST.md", "plan"),
    "score": ("MANIFEST.md", "plan"),
}


def verify_resume_prerequisite(fixture: UATFixture, case_root: Path, start_stage: str) -> None:
    """Reject a resume whose entry stage has no input, naming the stage that produces it."""
    if fixture.speckit is not None and start_stage in {"analyze", "plan", "verify"}:
        raise SpecificationError(
            f"Cannot resume {fixture.name} at {start_stage!r}: a Spec Kit kit binds its plan "
            "at 'import'. Resume at 'import' or 'build' instead."
        )
    required = _STAGE_PREREQUISITES.get(start_stage)
    if required is None:
        return
    artifact, producer = required
    if fixture.speckit is not None and producer == "plan":
        producer = "import"
    path = case_root / "workspace" / "targets" / fixture.target / artifact
    if path.is_file():
        return
    raise SpecificationError(
        f"Cannot resume {fixture.name} at {start_stage!r}: {artifact} does not exist in "
        f"{case_root.name}. Resume at {producer!r} instead."
    )


class _StepBoundReached(Exception):
    """Internal signal that ``to_step`` was reached; not a failure, never escapes this module."""


class _CampaignStopped(Exception):
    """Internal signal that a campaign check failed; the run ends without final scoring."""


def run_fixture(
    fixture: UATFixture,
    case_root: Path,
    *,
    run_id: str = "",
    start_stage: str = "init",
    model: str,
    provider: str,
    effort: str | None = None,
    plan_model: str | None = None,
    max_build_passes: int = DEFAULT_MAX_BUILD_PASSES,
    repair_attempts: int = DEFAULT_REPAIR_ATTEMPTS,
    runner: Runner = subprocess_runner,
    on_event: Callable[[str], None] | None = None,
    to_step: int | None = None,
) -> UATResult:
    """Execute one initial build and each subsequent specification refit in isolation.

    ``case_root`` is the kit's own run directory — ``<kit>/runs/<run-id>/`` — so a kit and its
    complete run history form one self-contained tree that can be published as its own repository.

    ``start_stage`` re-enters an existing run directory at a named stage, reusing the workspace,
    Blueprint, and build tree the earlier attempt produced.

    ``to_step`` stops the run immediately after that recorded step number executes (inclusive),
    mid-stage if necessary. Every step up to and including it runs exactly as an unbounded run
    would; the ones after it simply never execute, so the result is graded the same way any run
    that stopped there would be — no separate status or verdict path.

    ``plan_model`` is passed to every ``drydock plan`` child command as ``--plan-override-model``;
    every other command runs on ``model``.
    """
    started = time.monotonic()
    started_at = datetime.now(UTC)
    start = stage_index(start_stage)
    campaign = (case_root / "original_run.json").is_file()
    revision = ""
    if fixture.refit_from_baseline:
        from drydock.uat_original import campaign_revision

        revision = campaign_revision(fixture.root)
        pin = case_root / "inputs" / "kit_revision"
        if start:
            if not pin.is_file() or pin.read_text() != revision:
                raise SpecificationError("Kit inputs changed; start a new baseline")
        else:
            pin.parent.mkdir(parents=True, exist_ok=True)
            pin.write_text(revision)
        if (
            campaign
            and start > stage_index("refit")
            and not (case_root / "refit_complete").is_file()
        ):
            raise SpecificationError("Incomplete Refit campaign; retry from the original baseline")
        if start == stage_index("score"):
            prior, _ = _prior_run(case_root)
            if not any(c.label.endswith("-test") and c.returncode == 0 for c in prior):
                raise SpecificationError("Resume at test to establish the governed grader result")
    if start:
        verify_resume_prerequisite(fixture, case_root, start_stage)
    workspace = case_root / "workspace"
    build_root = case_root / "build"
    source_root = case_root / "sources"
    input_root = case_root / "inputs"
    evidence_dir = case_root / "evidence"
    command_logs = evidence_dir / "commands"
    # The application root is created up front, not left for the build to make. The scoring
    # command runs from it, and handing ``subprocess`` a directory that does not exist raises
    # ``FileNotFoundError`` out of the run, destroying the result record and every measurement
    # below it. A build that wrote nothing then fails its scoring command on the evidence, which
    # is a verdict; a missing working directory is a crash, which is not.
    for path in (
        workspace,
        build_root,
        build_root / fixture.target,
        source_root,
        input_root,
        evidence_dir,
        command_logs,
    ):
        path.mkdir(parents=True, exist_ok=True)
    uat_transcript.begin(case_root, resumed=bool(start))
    # Resuming past `import` must not restore the base sources: an update already applied to the
    # bundle is part of the state the resumed stage is expected to see.
    # A Spec Kit kit binds a private copy of its tree. Refit edits apply to the copy only, and a
    # resume after import keeps the copy the Target is bound to.
    speckit_copy = case_root / "speckit"
    if start <= stage_index("import"):
        if fixture.speckit is not None:
            if speckit_copy.exists():
                shutil.rmtree(speckit_copy)
            shutil.copytree(fixture.speckit, speckit_copy, symlinks=False)
        else:
            for source in fixture.sources:
                shutil.copyfile(source, source_root / source.name)
    elif fixture.speckit is not None and not speckit_copy.is_dir():
        raise SpecificationError(
            f"Cannot resume {fixture.name} at {start_stage!r}: the bound Spec Kit copy "
            f"{speckit_copy} does not exist. Resume at 'import' instead."
        )
    if start <= stage_index("init"):
        for lifecycle_input in (fixture.sea_trials, fixture.stack, fixture.metadata):
            if lifecycle_input is not None:
                shutil.copyfile(lifecycle_input, input_root / lifecycle_input.name)

    env = os.environ.copy()
    env["DRYDOCK_WORKSPACE"] = str(workspace)
    env["DRYDOCK_BUILD_DIRECTORY"] = str(build_root)
    env["DRYDOCK_MODEL"] = model
    env["LLM_PROVIDER"] = provider
    # UAT has no Commander at the keyboard.  Child commands use this explicit execution mode to
    # decide within the fixture's governed inputs rather than emitting review questions.
    env["DRYDOCK_UAT"] = "1"
    # Child output is teed to the console as it arrives. Block buffering into a pipe would
    # withhold it until the step exits, which is exactly what the streaming runner prevents.
    env["PYTHONUNBUFFERED"] = "1"
    if effort:
        env["DRYDOCK_EFFORT"] = effort
    env.pop("DRYDOCK_PARENT_TRANSCRIPT", None)

    llm_records = workspace / "logs" / "llm.jsonl"
    prior_commands, prior_passes = _prior_run(case_root) if start else ((), 0)
    # A resume replays the stage it re-enters, so the steps from that stage onward are superseded:
    # their logs move aside and the run renumbers from the retained position. Step numbers stay
    # the ones ``--steps`` printed, which is the only way ``--from-step 16`` can be seen to start
    # at step 16.
    retained = _retained_steps(prior_commands, start) if start else 0
    if start:
        stamp = started_at.strftime("%Y%m%d.%H%M%S")
        superseded = _supersede_steps(command_logs, retained, stamp)
        if superseded and on_event:
            on_event(f"{fixture.name}: superseded steps {retained + 1}+ -> {superseded.name}")
    commands: list[CommandResult] = list(prior_commands[:retained])
    scores: dict[str, int] = {}
    sequence = retained

    def execute(parts: Sequence[str], label: str, *, required: bool = True) -> CommandResult:
        nonlocal sequence
        sequence += 1
        argv = (sys.executable, "-m", "drydock", *parts)
        if on_event:
            on_event(f"{fixture.name}: {label}")
        before = len(execution_ids(llm_records))
        child_env = (
            _application_environment(build_root / fixture.target, env)
            if label.startswith("score-")
            else env
        )
        result = runner(argv, workspace, child_env, command_logs, f"{sequence:02d}-{label}")
        result = replace(
            result,
            llm_executions=execution_ids(llm_records)[before:],
            purpose=result.purpose or step_purpose(label),
        )
        commands.append(result)
        if result.returncode != 0:
            # A child that halted on a fatal provider failure recorded why; that is the cause.
            halt = stopped()
            if halt is not None:
                raise DrydockError(f"{fixture.name}: stopped at {halt.line()}")
            if required:
                raise DrydockError(f"{fixture.name}: {label} exited {result.returncode}")
        if to_step is not None and sequence >= to_step:
            raise _StepBoundReached()
        return result

    def repair_unrunnable_acceptance() -> None:
        """Verify the plan through the lifecycle; it repairs once and halts if still unrunnable.

        Cleared on entry, mirroring ``build_until_no_work_remains``: a resumed run re-plans and
        re-verifies from scratch, so a stop this same stage declared on an earlier attempt must
        not survive to halt a plan that now verifies cleanly.
        """
        clear_environmental(workspace / "targets" / fixture.target)
        lifecycle.verify_plan()

    def declare_stop(stage: str, reason: str, *, explanation: str = "") -> None:
        """Record the halt as an environmental blocker and announce it on the console."""
        target_dir = workspace / "targets" / fixture.target
        if not target_dir.is_dir():
            return
        # The first environmental blocker wins: a child command that stopped on its provider has
        # already named the cause, and this halt is its consequence.
        if stopped() is None:
            declared = now_utc()
            blocker = environmental_blocker(UAT_STAGE, reason, declared=declared, title=stage)
            blocker = replace(blocker, explanation=explanation)
            existing = read_blockers(target_dir)
            write_blockers(
                target_dir,
                Blockers(
                    summary=existing.summary if existing else summary_for(UAT_STAGE),
                    target=fixture.target,
                    source=existing.source if existing else f"drydock uat {fixture.name}",
                    owner=existing.owner if existing else f"uat {fixture.target}",
                    declared=declared,
                    blockers=(blocker, *(existing.decisions() if existing else ())),
                ),
            )
        recorded = stopped()
        if on_event and recorded is not None:
            on_event(f"{fixture.name}: STOP declared by {recorded.line()}")

    def stopped() -> Blockers | None:
        """The run's environmental block. A decision blocker is a failed stage, not a halt."""
        blockers = read_blockers(workspace / "targets" / fixture.target)
        return blockers if blockers is not None and blockers.environmental() else None

    def execute_test() -> None:
        if not fixture.test_command:
            return
        nonlocal test_skipped
        if degraded:
            # Final validation waits for the build to finish. Running the scoring command against
            # a build that stopped part way measures the harness, not the product: the entry point
            # the last stories deliver is simply not there yet, and the resulting nonzero exit
            # would be recorded as a product failure. The shortfall is already named in
            # ``degraded``; adding a fabricated acceptance FAIL on top of it hides the real cause.
            degraded.append("test not run: the build did not complete")
            test_skipped = True
            return
        work_dir = build_root / fixture.target
        if not work_dir.is_dir():
            # The scoring command runs from the application root the build writes. Handing
            # ``subprocess`` a directory that does not exist raises ``FileNotFoundError`` out of
            # the run entirely, losing the result record and every measurement below it. A build
            # that produced no tree is a shortfall to report, not a crash.
            degraded.append(f"test not run: the build produced no application root at {work_dir}")
            test_skipped = True
            return
        nonlocal sequence
        sequence += 1
        if on_event:
            on_event(f"{fixture.name}: test")
        result = runner(
            fixture.test_command,
            work_dir,
            _application_environment(work_dir, env),
            command_logs,
            f"{sequence:02d}-test",
        )
        commands.append(result)
        if result.returncode == 0:
            return
        # The scoring command is the run's headline measurement, and the scores that follow it
        # describe the same application. Record the verdict and let them run: a clean build that
        # fails here fails the run.
        test_failures.append(f"{fixture.name}: test exited {result.returncode}")

    def run_refit_phase(phase: RefitPhase) -> bool:
        """Run one declared phase; False ends the sequence, whose later phases depend on it."""
        nonlocal sequence
        target_dir = workspace / "targets" / fixture.target
        app_dir = build_root / fixture.target
        values = {
            "target": fixture.target,
            "kit": str(fixture.root.resolve()),
            "workspace": str(workspace.resolve()),
            "target_dir": str(target_dir.resolve()),
            "app": str(app_dir.resolve()),
            "run": str(case_root.resolve()),
        }
        if fixture.speckit is not None:
            values["speckit_root"] = str(speckit_copy.resolve())
        if on_event:
            on_event(f"{fixture.name}: phase {phase.id} — {phase.title or 'untitled'}")
        for number, step in enumerate(phase.steps, start=1):
            label = f"refit-{phase.id}-{number}-{step.kind}"
            purpose = step.purpose or (
                "Reconcile changed Blueprints and tickets into the Manifest"
                if step.kind == "drydock" and step.argv[:1] == ("refit",)
                else ""
            )
            first = len(commands)
            if on_event:
                on_event(f"{fixture.name}: step {phase.id}.{number} — {purpose or label}")
            if step.kind == "copy":
                apply_copy(step, target_dir, evidence_dir / "refit_copies.jsonl", phase.id)
            elif step.kind == "drydock":
                parts = expand(step.argv, values)
                result = execute(parts, label, required=False)
                if purpose:
                    commands[first:] = [replace(c, purpose=purpose) for c in commands[first:]]
                if parts[:2] == ("build", fixture.target):
                    lifecycle.build_passes += 1
                if result.returncode != step.expect_exit:
                    raise DrydockError(
                        f"{fixture.name}: {label} exited {result.returncode}, "
                        f"expected {step.expect_exit}"
                    )
            elif step.kind == "build":
                build_until_no_work_remains(f"refit-{phase.id}-{number}")
                # A blocker stops the driver: no further command runs, status snapshots included.
                if degraded or stopped() is not None:
                    return False
                capture_status(f"after-refit-{phase.id}-{number}")
            else:
                sequence += 1
                # Oracles run with the driver's Python first on PATH, so `python3` there
                # imports the same drydock the driver runs, venv activated or not.
                path = env.get("PATH") or os.environ.get("PATH", "")
                result = runner(
                    expand(step.argv, values),
                    app_dir,
                    {
                        **env,
                        "PATH": os.pathsep.join([str(Path(sys.executable).parent), path]),
                        **{f"UAT_{k.upper()}": v for k, v in values.items()},
                    },
                    command_logs,
                    f"{sequence:02d}-{label}",
                )
                commands.append(replace(result, purpose=purpose))
                if result.returncode != 0:
                    test_failures.append(f"{fixture.name}: {label} exited {result.returncode}")
                    return False
        return True

    def capture_status(stage: str) -> None:
        """Preserve all supported status views without turning a snapshot into a gate."""
        execute(("build", "status", fixture.target), f"{stage}-build-status", required=False)
        execute(("status", fixture.target), f"{stage}-target-status", required=False)
        execute(("status",), f"{stage}-workspace-status", required=False)

    def build_until_no_work_remains(stage: str) -> None:
        """Run the lifecycle's build loop for one stage; a halt is recorded as a stop condition.

        A build that exhausts its repair budget has reached its terminal state, and the run ends
        there: scoring a build that stopped part way measures a project nobody asked for. The
        halt is recorded at the Target root so the stages that follow refuse by reading it.

        A stop declared by an earlier attempt is cleared on entry. A resumed run re-enters this
        stage precisely to repair what halted it, so carrying the old semaphore forward would
        halt the repaired build on the strength of a failure it just fixed.
        """
        clear_environmental(workspace / "targets" / fixture.target)
        lifecycle.build(stage)

    def halt(
        stage: str,
        reason: str,
        *,
        summary: str,
        result: CommandResult | None = None,
        explanation: str = "",
    ) -> None:
        if summary:
            degraded.append(summary)
        declare_stop(stage, reason, explanation=explanation)

    lifecycle = Lifecycle(
        fixture.target,
        Policy(
            repair_attempts=repair_attempts,
            max_build_passes=max_build_passes,
            # A failed build gets the same ``diagnose --apply`` recovery as ``run builder``.
            diagnose_attempts=DEFAULT_DIAGNOSE_ATTEMPTS,
            unattended=True,
            plan_model=plan_model,
        ),
        execute=execute,
        halt=halt,
        build_passes=prior_passes,
        target_dir=workspace / "targets" / fixture.target,
        build_failed_explanation=(
            "The build did not complete. UAT stopped before acceptance tests and "
            "scoring because the application is unfinished. Resolve the build "
            "error above before rerunning UAT."
        ),
    )

    error = ""
    status = "passed"
    degraded: list[str] = []
    test_failures: list[str] = []
    test_skipped = False
    campaign_stopped = False
    stopped_at_step = 0
    try:
        if start <= stage_index("init"):
            lifecycle.init()
            seed_metadata(fixture, workspace)
            seed_technology_stack(fixture, workspace)
            seed_sea_trials(fixture, workspace)
            seed_compass(fixture, workspace)
            seed_acceptance_contract(fixture, workspace)
            seed_story_guidance(fixture, workspace)
            seed_prior_decisions(fixture, workspace, case_root)
        if fixture.speckit is not None:
            # init -> speckit -> build: the binding supplies the Manifest and acceptance that
            # import, analyze, plan and verify produce for a native kit.
            if start <= stage_index("import"):
                lifecycle.speckit(speckit_copy.resolve())
                capture_status("after-speckit")
                halted = stopped()
                if halted is not None:
                    raise DrydockError(f"{fixture.name}: stopped at {halted.line()}")
        elif start <= stage_index("import"):
            lifecycle.import_sources((SourceInput(source_root, "markdown"),))
        if fixture.speckit is None and start <= stage_index("analyze"):
            lifecycle.analyze()
        if fixture.speckit is None and start <= stage_index("plan"):
            lifecycle.plan()
        if fixture.speckit is None and start <= stage_index("verify"):
            repair_unrunnable_acceptance()
            capture_status("after-plan")
            # Checked here rather than at the shared halt below: a build over criteria that
            # cannot run spends the full LLM budget to learn nothing, so the run ends at the
            # plan rather than after it.
            halted = stopped()
            if halted is not None:
                raise DrydockError(f"{fixture.name}: stopped at {halted.line()}")
        if start <= stage_index("build"):
            build_until_no_work_remains("initial")
            capture_status("after-initial-build")

        # A refit re-specifies work against a build that completed. Running it over a terminal
        # partial build measures nothing and costs a full LLM pass, and its own `import --update`
        # and `refit` steps are required steps — a failure there would raise and rewrite the run
        # as ``failed``, destroying the degraded verdict this stage exists to preserve.
        if (
            start <= stage_index("refit")
            and not degraded
            and (not fixture.refit_from_baseline or campaign)
        ):
            for phase in fixture.refit_phases:
                if not phase.isolated:
                    if not run_refit_phase(phase):
                        break
                    continue
                with isolated_state(
                    (workspace / "targets" / fixture.target, build_root / fixture.target),
                    case_root / "isolated" / phase.id,
                ):
                    if not run_refit_phase(phase):
                        break
            else:
                if fixture.refit_from_baseline:
                    (case_root / "refit_complete").write_text(revision)
        # A failed campaign check is the run's verdict. Final testing and scoring would grade
        # the application the failed step left behind and print a passing release over it, so
        # the run ends here.
        if test_failures:
            raise _CampaignStopped(test_failures[0])

        # Every stage below observes the finished application. The stop condition is read once,
        # here, rather than tested again inside each of them: a halt is a property of the run,
        # not a special case each measurement has to remember to check.
        halt = stopped()
        if halt is not None:
            raise DrydockError(f"{fixture.name}: stopped at {halt.line()}")

        if start <= stage_index("test"):
            execute_test()

        for name, parts in (
            ("acceptance", ("score", "ac", fixture.target)),
            ("build-report", ("score", "build", fixture.target)),
            ("release", ("score", "release", fixture.target)),
        ):
            if fixture.refit_from_baseline and name == "release":
                release_record = (
                    workspace / "targets" / fixture.target / "evidence/score-release.json"
                )
                release_record.unlink(missing_ok=True)
            result = execute(parts, f"score-{name}", required=False)
            scores[name] = result.returncode
    except _StepBoundReached:
        stopped_at_step = to_step or 0
        # ``to_step`` truncated the run where asked. Fall through to the same post-processing
        # every run gets: whatever scores and verdicts didn't get a chance to run read out as
        # they normally would (NOT_RUN, missing, etc.) rather than a manufactured status.
        pass
    except _CampaignStopped:
        # The failure is already in ``test_failures``; it becomes the run's error below.
        campaign_stopped = True
    except DrydockError as exc:
        status = "failed"
        error = str(exc)

    # Two independent verdicts, because they answer different questions and one must not be
    # able to launder the other. ``execution_status`` asks whether Drydock itself ran the
    # lifecycle: a crashed command, a skipped stage, an unreachable harness. ``acceptance_status``
    # asks whether the product passed its governed acceptance. A product failure is not an
    # infrastructure error — but an infrastructure error must still stop the run reading as a
    # pass, which a single status derived from the final command's exit code would allow.
    # A stopped campaign never scored; a release record on disk belongs to an earlier run.
    release_verdict = (
        "" if campaign_stopped else _release_verdict(workspace / "targets" / fixture.target)
    )
    # Decisions this run recorded — including any Drydock made on the author's behalf —
    # become an input to the next run of this project.
    capture_decisions(fixture, workspace, case_root)
    # A step replay stops before the campaign could score; its absence is not a shortfall.
    if (
        fixture.refit_from_baseline
        and not campaign_stopped
        and not stopped_at_step
        and status != "failed"
    ):
        if scores != {"acceptance": 0, "build-report": 0, "release": 0} or not release_verdict:
            degraded.append("campaign requires completed scores and fresh release evidence")
        if campaign_revision(fixture.root) != revision:
            degraded.append("kit inputs changed during execution")
    if release_verdict == "ERROR":
        degraded.append("score release could not grade the project")
    execution_status = "ERROR" if (status == "failed" or degraded) else "PASS"
    if test_failures:
        acceptance_status = "FAIL"
    elif test_skipped:
        # The build did not finish, so the product was never put to its governed acceptance. That
        # is NOT_RUN, and it must not fall through to a PASS the fallback below would infer from a
        # release gate exiting zero over a tree that is missing its last stories.
        acceptance_status = "NOT_RUN"
    elif scores.get("release") is None:
        acceptance_status = "NOT_RUN"
    elif release_verdict == "ERROR":
        # Drydock could not grade. That says nothing about the product, so it is an execution
        # fault rather than a product failure — the distinction the run record could not make
        # while the verdict was read out of an exit code that meant both.
        acceptance_status = "NOT_RUN"
    elif release_verdict:
        acceptance_status = "PASS" if release_verdict == "PASSED" else "FAIL"
    else:
        # No verdict recorded: an older record, or a gate that wrote nothing. Fall back to the
        # exit code, which still separates a completed gate from one that did not finish.
        acceptance_status = "PASS" if scores.get("release") == 0 else "FAIL"
    if status != "failed" and test_failures:
        status = "failed"
        error = test_failures[0]
    elif status != "failed" and degraded:
        # Every stage ran; one of them ended below completion. The run is a measurement with a
        # named shortfall, not an aborted run and not a clean pass.
        status = "degraded"
        error = "; ".join(degraded)
    if status == "passed" and not (execution_status == "PASS" and acceptance_status == "PASS"):
        status = "failed" if acceptance_status == "FAIL" else "degraded"
        error = error or f"execution {execution_status}, acceptance {acceptance_status}"

    # The fixture's own question, asked last: did Drydock reach the conclusion this fixture was
    # built to elicit? A fixture carrying a known product defect expects FAILED, and Drydock
    # naming that defect is the harness working — so the run passes. Reported failures stay in
    # ``error`` and ``acceptance_status``, because a passing UAT run that contains a demonstrated
    # product failure must still say what the failure was.
    observed_verdict = _observed_verdict(execution_status, acceptance_status)
    expected_verdict = fixture.expected_verdict
    if observed_verdict == expected_verdict and execution_status == "PASS":
        status = "passed"
    elif status == "passed":
        status = "failed"
        error = error or f"expected verdict {expected_verdict}, observed {observed_verdict}"

    attestations = _release_attestations(workspace / "targets" / fixture.target)
    assertions = _assertion_outcomes(
        workspace / "targets" / fixture.target,
        fixture.target,
        workspace / "logs" / "llm.jsonl",
    )
    _collect_evidence(case_root, workspace, evidence_dir, commands)
    elapsed_ms = round((time.monotonic() - started) * 1000)
    environment = _environment(model, provider, effort)
    if fixture.refit_from_baseline:
        environment["kit_revision"] = revision
    environment["plan_model"] = plan_model or ""
    original = case_root / "original_run.json"
    if original.is_file():
        environment["original_run"] = json.loads(original.read_text(encoding="utf-8"))["source"]
    records, _ = read_records(workspace / "logs" / "llm.jsonl")
    environment["model"] = ", ".join(executed_models(records))
    environment["started_at"] = started_at.strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    environment["finished_at"] = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    result = UATResult(
        fixture=fixture.name,
        target=fixture.target,
        run_id=run_id or case_root.name,
        status=status,
        elapsed_ms=elapsed_ms,
        build_passes=lifecycle.build_passes,
        output_dir=str(case_root),
        commands=tuple(commands),
        score_exit_codes=scores,
        usage=_usage_totals(workspace / "logs" / "llm.jsonl"),
        error=error,
        evidence_dir=str(evidence_dir),
        environment=environment,
        resumed_from=start_stage if start else "",
        stopped_at_step=stopped_at_step,
        degraded=tuple(degraded),
        execution_status=execution_status,
        acceptance_status=acceptance_status,
        release_verdict=release_verdict,
        expected_verdict=expected_verdict,
        observed_verdict=observed_verdict,
        attestations=attestations,
        assertions=assertions,
    )
    (case_root / "result.json").write_text(
        json.dumps(result.to_dict(case_root), indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    record_latest_run(fixture, case_root.name)
    # The console transcript closes on the verdict box the terminal prints after checkpointing,
    # so it is complete before sealing hashes it.
    if (transcript := uat_transcript.recorder()) is not None:
        transcript.write("\n" + render_result(result, stream=transcript) + "\n")
    uat_transcript.end()
    # build_case_kit writes README.md and index.html from result.json, so `drydock uat report`
    # reproduces byte-identical reports for a run it did not execute.
    # Sealing (inventory, SHA256SUMS, receipt) attests a completed lifecycle, whatever its
    # verdict. A run stopped by an error keeps result.json and unhashed evidence streams only.
    if execution_status != "ERROR":
        print(f"Sealing evidence: hashing run files into {case_root / 'SHA256SUMS'}", flush=True)
        build_case_kit(case_root)
    else:
        print(
            "Run stopped before completion: evidence not sealed (no SHA256SUMS or receipt).",
            flush=True,
        )
    # The kit landing page indexes the runs, so a completed run must appear on it without
    # requiring a separate `drydock uat report`.
    write_kit_index(case_root.parent.parent)
    return result


def render_status(fixture: UATFixture, run: str | None = None) -> str:
    """Render the concise UAT recovery state for one recorded run."""
    case_root = resolve_run_dir(fixture, run)
    payload = json.loads((case_root / "result.json").read_text(encoding="utf-8"))
    commands, _ = _prior_run(case_root)
    status = str(payload.get("status") or "unknown").upper()
    lines = [f"UAT: {fixture.name}", f"Run: {case_root.name}  {status}"]
    if commands:
        last = commands[-1]
        stage = stage_for_label(last.label, default="unknown")
        outcome = "completed" if last.returncode == 0 else "stopped"
        lines.append(f"{outcome.title()}: {last.label}  exit {last.returncode}")
        if last.returncode != 0 and stage != "init":
            lines.append(f"Resume: drydock uat resume {fixture.name} --run {case_root.name}")
        elif last.returncode == 0:
            lines.append("Resume: not required")
    else:
        lines.append("Recorded commands: none")
    detail = _command_failure_detail(commands[-1]) if commands and commands[-1].returncode else ""
    if detail:
        lines.extend(["Error:", *(f"  {line}" for line in detail.splitlines())])
    elif error := str(payload.get("error") or "").strip():
        lines.append(f"Error: {error}")
    if commands:
        steps = run_steps(case_root)
        lines.extend(["", "Steps:", *_step_table_lines(steps)])
        lines.append(f"Resume from a step with: drydock uat {fixture.name} --from-step <n>")
    completed = _successful_run_times(fixture)
    if completed:
        lines.extend(["", "Completed runs:", *completed])
    return "\n".join(lines)


def _command_failure_detail(command: CommandResult) -> str:
    """Read the decisive stderr record for an unsuccessful lifecycle command."""
    if not command.stderr_path:
        return ""
    try:
        text = Path(command.stderr_path).read_text(encoding="utf-8").strip()
    except OSError:
        return ""
    if not text:
        return ""
    lines = [line.strip() for line in text.splitlines()]
    # Command stderr often starts with a decorative failure banner. Keep the diagnostic body and
    # omit its separators so status is an operator summary rather than a duplicated transcript.
    useful = [line for line in lines if line and not set(line) == {"="}]
    if useful and useful[0].startswith("POST-LLM FAILURE"):
        useful = useful[1:]
    if "Recovery" in useful:
        useful = useful[: useful.index("Recovery")]
    return "\n".join(useful)


def _successful_run_times(fixture: UATFixture) -> list[str]:
    """Return the recorded start and finish times of successful runs, oldest first."""
    runs = fixture.root / "runs"
    if not runs.is_dir():
        return []
    lines: list[str] = []
    for case_root in sorted(runs.iterdir(), key=lambda path: run_sort_key(path.name)):
        result_path = case_root / "result.json"
        if not result_path.is_file():
            continue
        try:
            payload = json.loads(result_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if str(payload.get("status") or "").lower() != "passed":
            continue
        environment = payload.get("environment")
        details = environment if isinstance(environment, dict) else {}
        started = str(details.get("started_at") or "unknown")
        finished = str(details.get("finished_at") or "unknown")
        lines.append(f"  {case_root.name}  {started} — {finished}")
    return lines


def default_resume_stage(fixture: UATFixture, run: str | None = None) -> tuple[str, str]:
    """Select the failed stage of a recorded run for ordinary ``uat resume``."""
    case_root = resolve_run_dir(fixture, run)
    commands, _ = _prior_run(case_root)
    if not commands:
        raise SpecificationError(f"Cannot resume {fixture.name}: {case_root.name} has no commands.")
    last = commands[-1]
    if last.returncode == 0:
        raise SpecificationError(
            f"Cannot infer a resume point for {fixture.name}: {case_root.name} ended successfully. "
            "Use --from <stage> to rerun a lifecycle stage intentionally."
        )
    stage = stage_for_label(last.label)
    if stage == "init":
        raise SpecificationError(
            f"Cannot resume {fixture.name}: {case_root.name} failed during init. "
            f"Start a new run with: drydock uat {fixture.name}"
        )
    return case_root.name, stage


def render_summary(results: Sequence[UATResult], base: Path | None = None) -> str:
    del base  # The terminal handoff is an operator command; its artifact paths must be absolute.
    lines = ["# Drydock UAT Summary", ""]
    for result in results:
        usage = result.usage
        case_root = Path(result.output_dir).resolve()
        target_dir = case_root / "workspace" / "targets" / result.target
        try:
            description = parse_metadata(target_dir / METADATA_NAME).get("short_description", "")
        except OSError:
            description = ""
        heading = f"PROJECT {result.target.upper()} — {result.status.upper()}"
        lines.extend(_summary_banner(heading, description or "Description not recorded."))
        lines.extend([
            f"- Execution: {result.execution_status} · Acceptance: {result.acceptance_status}",
            f"- Verdict: expected {result.expected_verdict}, observed {result.observed_verdict}",
            f"- Run: `{result.run_id}`",
            f"- Ran: {local_run_window(result.environment)}",
            f"- Elapsed: {result.elapsed_ms / 1000:.1f}s",
            f"- Build passes: {result.build_passes}",
            "",
            "## Artifacts",
            "",
            f"- UAT report: `{case_root / 'README.md'}`",
            f"- Proof kit: `{case_root / 'index.html'}`",
            f"- Checksums: `{case_root / 'SHA256SUMS'}` (`sha256sum -c {case_root / 'SHA256SUMS'}`)",
            f"- Evidence: `{Path(result.evidence_dir).resolve()}`",
            f"- Build target: `{target_dir}`",
            "",
            f"- LLM calls: {usage['calls']}",
            f"- Tokens: cached {usage['cached_input_tokens']:,}; "
            f"uncached {usage['fresh_input_tokens']:,}; output {usage['output_tokens']:,}",
            f"- LLM elapsed: {usage['llm_elapsed_ms'] / 1000:.1f}s",
        ])
        if result.error:
            # A kit that expects FAILED passes by reporting a product failure, so the detail is
            # labelled for what it is rather than as a failure of the run.
            label = "Reported" if result.status == "passed" else "Failure"
            lines.append(f"- {label}: {result.error}")
        if result.attestations:
            # The kit passed. These are prohibitions the release gate could not settle from
            # evidence, and the operator reading this summary is the one who must settle them,
            # so they are named here and not left to the written report alone.
            lines.extend([
                "",
                "### Manual verification required",
                "",
                "The release gate completed. It could not settle the following project "
                "guardrails from evidence; each needs a manual test before release.",
                "",
            ])
            lines.extend(f"- {item}" for item in result.attestations)
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _summary_banner(heading: str, description: str) -> list[str]:
    """Render a fixed-width terminal banner for one UAT project's terminal verdict."""
    width = 76
    content = [heading, *textwrap.wrap(description, width=width - 2)]
    border = "━" * width
    return [f"┏{border}┓", *(f"┃ {line:<{width - 2}} ┃" for line in content), f"┗{border}┛", ""]


def result_blockers(result: UATResult) -> Blockers | None:
    """The environmental halt that ended a failed run, if any."""
    if result.status != "failed":
        return None
    target_dir = Path(result.output_dir) / "workspace" / "targets" / result.target
    blockers = read_blockers(target_dir)
    return blockers if blockers is not None and blockers.environmental() else None


def render_stop(result: UATResult) -> str:
    """End console output with the recorded blocker and its actual error."""
    from drydock.blockers import render_banner

    blockers = result_blockers(result)
    if blockers is None:
        return ""
    return f"{render_banner(blockers, result.target)}\nError: {result.error or blockers.line()}"


def run_uat(
    workspace: Path,
    *,
    selected: str | None,
    uat_root: Path,
    model: str,
    provider: str,
    effort: str | None = None,
    plan_model: str | None = None,
    max_build_passes: int = DEFAULT_MAX_BUILD_PASSES,
    repair_attempts: int = DEFAULT_REPAIR_ATTEMPTS,
    runner: Runner = subprocess_runner,
    on_event: Callable[[str], None] | None = None,
    now: datetime | None = None,
    start_stage: str = "init",
    run: str | None = None,
    to_step: int | None = None,
    original_run: Path | None = None,
) -> tuple[str, tuple[UATResult, ...]]:
    """Run the selected kits, each into its own ``<kit>/runs/<run-id>/`` directory.

    Every kit owns its inputs and its complete run history, so ``<uat-root>/<Kit>/`` can be
    published as an independent, self-runnable repository. One invocation stamps every kit it
    runs with the same run id, which is what lets separate repositories be correlated later.

    ``start_stage`` (with optional ``run``) resumes an existing run directory instead of
    creating one, re-entering the lifecycle at that stage.

    ``to_step`` stops each kit's run right after that recorded step number executes; paired with
    ``start_stage``/``run`` derived from ``--from-step``, this runs exactly one recorded step.
    """
    del workspace  # retained in the contract to make caller path ownership explicit
    resuming = stage_index(start_stage) > 0
    if run is not None and not resuming:
        raise SpecificationError("A UAT run can only be selected together with a resume stage.")
    timestamp = now or datetime.now(UTC)
    # UTC to the second: readable at a glance, and two runs of one kit cannot start within
    # the same second.
    run_id = timestamp.strftime("%Y%m%d.%H%M%S")
    fixtures = discover_fixtures(uat_root, selected)
    if selected is None and original_run is None:
        fixtures = tuple(f for f in fixtures if not f.requires_original_run)
        if not fixtures:
            raise SpecificationError("No fresh-build kits found; select a kit with --original-run")
    if original_run is not None and (
        not selected or resuming or run is not None or to_step is not None
    ):
        raise SpecificationError(
            "--original-run requires one kit and cannot combine with resume or step bounds"
        )
    if original_run is None and not resuming and any(f.requires_original_run for f in fixtures):
        raise SpecificationError(
            "This kit requires --original-run <directory>; select it explicitly"
        )
    results: list[UATResult] = []
    for fixture in fixtures:
        fixture_stage = start_stage
        if original_run is not None:
            from drydock.uat_original import copy_original_run

            if on_event:
                on_event(f"{fixture.name}: copying original run {original_run}")
            case_root = copy_original_run(
                original_run,
                fixture.root,
                fixture.target,
                campaign_id=run_id if fixture.refit_from_baseline else None,
                speckit=fixture.speckit if fixture.refit_from_baseline else None,
            )
            run_id = case_root.name
            fixture_stage = "refit"
        elif resuming:
            case_root = resolve_run_dir(fixture, run)
            if (
                fixture.refit_from_baseline
                and (case_root / "original_run.json").exists()
                and (stage_index(start_stage) <= stage_index("refit"))
            ):
                raise SpecificationError(
                    "Retry the Refit campaign with --original-run and its passing baseline"
                )
            run_id = case_root.name
        else:
            case_root = fixture.root / "runs" / run_id
            case_root.mkdir(parents=True, exist_ok=False)
        results.append(
            run_fixture(
                fixture,
                case_root,
                run_id=case_root.name if resuming else run_id,
                start_stage=fixture_stage,
                model=model,
                provider=provider,
                effort=effort,
                plan_model=plan_model,
                max_build_passes=max_build_passes,
                repair_attempts=repair_attempts,
                runner=runner,
                on_event=on_event,
                to_step=to_step,
            )
        )
        if result_blockers(results[-1]) is not None:
            break
    return run_id, tuple(results)
