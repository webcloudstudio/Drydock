"""``drydock diagnose`` — explain why the latest run stopped, and offer to stop it recurring.

The command is three things in order, and the order matters. It prints what Drydock already
knows, for free, before spending anything. It then makes exactly one model call. It then asks the
operator, one amendment at a time, whether to apply what came back.

Every exit says what to do next. That is the contract this command is held to: an operator who
runs it and is left holding a report with no idea what happens now has not been helped, however
accurate the report was.
"""

from __future__ import annotations

import json
import re
import shlex
import sys
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

from drydock.diagnose import should_diagnose
from drydock.diagnose_apply import Outcome, amendment_files, resolve
from drydock.diagnose_console import (
    BOLD,
    DIM,
    GREEN,
    INDENT,
    RED,
    YELLOW,
    Style,
    render_banner,
    render_findings,
    render_ladder_lines,
    render_report_paths,
)
from drydock.diagnose_evidence import BLUEPRINT_PREFIX, collect
from drydock.diagnose_report import Diagnosis, diagnose_run, write_report
from drydock.errors import UsageError, read_error_record
from drydock.recovery_templates import EMPTY_SELECTION, REPAIR

#: Printed when the operator has to do something before this command can work.
NEXT_STEP = "Next: {command}"


@dataclass(frozen=True)
class Result:
    """What the command did, so the CLI can report it without re-deriving anything."""

    exit_code: int
    report_path: Path | None = None
    outcome: Outcome | None = None


def run(
    target: str = "",
    *,
    run_stamp: str = "",
    mode: str = "confirm",
    llm: str | None = None,
    model: str | None = None,
    runner: Callable[..., object] | None = None,
    confirm: Callable[[str], bool] | None = None,
    out: Callable[[str], None] = print,
    style: Style | None = None,
) -> Result:
    """Diagnose a Target's latest run.

    ``mode`` is ``"confirm"``, ``"apply"``, or ``"none"``; see :func:`drydock.diagnose_apply.resolve`.
    ``runner`` and ``confirm`` are injected so tests spend nothing and touch no terminal;
    ``style`` defaults to what stdout supports.
    """
    from drydock.config import get_target_directory, get_workspace

    workspace = get_workspace()
    targets_root = get_target_directory()
    target = target or _last_target(targets_root)
    if not target:
        out("No Target to diagnose.")
        out(NEXT_STEP.format(command="drydock status"))
        return Result(exit_code=2)

    target_dir = targets_root / target
    if not target_dir.is_dir():
        out(f"Target '{target}' does not exist under {targets_root}.")
        out(NEXT_STEP.format(command=f"drydock init {target}"))
        return Result(exit_code=2)

    style = style or Style.detect()
    bundle = collect(target, workspace, target_dir, run=run_stamp)
    headline = (
        bundle.stop.headline if bundle.stop else f"Drydock recorded no live failure for {target}"
    )
    out(render_banner(target, headline, bundle.stop is not None, style))
    out("")
    out(render_ladder_lines(bundle.ladder, style))
    out("")

    if (
        not bundle.commands
        and not any(row.state != "not run" for row in bundle.ladder)
        and not (target_dir / "MANIFEST.md").is_file()
    ):
        out(f"Target '{target}' has recorded no commands, so there is nothing to diagnose.")
        out(NEXT_STEP.format(command=f"drydock analyze {target}"))
        return Result(exit_code=2)

    record = read_error_record(target_dir)
    if (
        bundle.stop is not None
        and record is not None
        and not record.classification.startswith("programmatic acceptance failed")
        and not should_diagnose(record=record)
    ):
        return _recorded_failure(out, style, bundle, record)

    if runner is None and mode == "none":
        from drydock.config import get_model
        from drydock.llm import resolve_provider

        model = get_model(model)
        llm = resolve_provider(llm, model)
    reason = _provider_unavailable(llm)
    if reason:
        out(reason)
        out(NEXT_STEP.format(command="drydock config set llm-provider <name>"))
        return Result(exit_code=2)

    if mode == "apply" or (mode == "confirm" and _interactive(confirm)):
        accept = None
        if mode == "confirm":
            from drydock.diagnose_apply import _terminal_confirm

            accept = confirm if confirm is not None else _terminal_confirm
        repaired = _ac_repair(bundle, llm, model, runner, out, style, accept)
        if repaired is not None:
            return repaired

    out(style.rule("Diagnosing"))
    try:
        diagnosis = diagnose_run(bundle, llm=llm, model=model, runner=runner)
    except Exception as error:  # noqa: BLE001 — a failed call still owes the operator a next step
        out(INDENT + style.paint(f"✗ Diagnosis could not run: {error}", RED, BOLD))
        _next(out, style, f"drydock diagnose {target}")
        return Result(exit_code=1)

    written = write_report(bundle, diagnosis)
    report_path = written.markdown
    out("")
    out(render_findings(bundle, diagnosis, style))
    out("")
    out(render_report_paths(written.markdown, written.html, style))

    if not diagnosis.ok:
        out("")
        out(
            INDENT
            + style.paint(
                "✗ Diagnosis incomplete — the model's answer did not satisfy the output contract.",
                RED,
                BOLD,
            )
        )
        _next(out, style, f"drydock diagnose {target}")
        return Result(exit_code=1, report_path=report_path)

    if not diagnosis.amendments:
        out("")
        out(
            INDENT
            + style.paint(
                "No amendments proposed."
                if not diagnosis.unapplicable
                else _unapplicable_line(diagnosis),
                DIM,
            )
        )
        from drydock.status import execution_state

        state, reason = execution_state(target_dir)
        summary = f"Repair outcome: no repair applied; {state} — {reason}."
        out(f"{INDENT}{summary}")
        write_report(bundle, replace(diagnosis, repair_history=(summary,)), stamp=written.stamp)
        return Result(exit_code=_verdict(bundle), report_path=report_path)

    if mode == "confirm" and not _interactive(confirm):
        out("")
        out(
            f"{INDENT}{len(diagnosis.amendments)} amendment(s) proposed; this session cannot prompt."
        )
        out(f"{INDENT}They are recorded in {target_dir / 'DECISIONS.json'}.")
        mode = "none"

    originals = {
        excerpt.name.removeprefix(BLUEPRINT_PREFIX): excerpt.text for excerpt in bundle.blueprints
    }
    outcome = resolve(
        diagnosis.amendments,
        target_dir,
        mode=mode,
        confirm=confirm,
        report_path=report_path,
        style=style,
    )
    rebuild = _rebuild_repaired_blueprints(outcome, target_dir)
    from drydock.diagnose_repair import retire_repaired_decisions

    applied_sources = {
        file.removeprefix(BLUEPRINT_PREFIX)
        for item in outcome.applied
        for file in amendment_files(item)
        if file.startswith(BLUEPRINT_PREFIX)
    }
    retired = retire_repaired_decisions(
        target_dir, {name: body for name, body in originals.items() if name in applied_sources}
    )
    if retired:
        out(
            f"{INDENT}Retired {len(retired)} repaired acceptance blocker(s); rebuild verifies checks."
        )
    command = _report_outcome(
        outcome, target, target_dir, report_path, out, rebuild, style, unreviewed=mode == "apply"
    )
    from drydock.status import execution_state

    state, reason = execution_state(target_dir)
    out(f"{INDENT}Repair outcome: {state} — {reason}.")
    code = 1 if outcome.failed or outcome.declined or outcome.review_error else 0
    if state == "stalled" or not outcome.applied:
        code = 1
    history = [
        *(
            f"Applied ({item.importance}): {item.file} — {item.summary}."
            for item in outcome.applied
        ),
        *(f"Deferred: {item.file} — {item.summary}." for item in outcome.declined),
        *(f"Failed: {item.file} — {item.summary}. {error}" for item, error in outcome.failed),
        *(f"Reset for rebuild: {block}." for block in rebuild),
        *(f"Retired repaired authoring blocker: {item}." for item in retired),
        f"Repair outcome: {state} — {reason}.",
    ]
    if outcome.review_error:
        history.append(f"Important decision recording failed: {outcome.review_error}.")
    if command:
        history.append(f"Next: {command}")
    write_report(bundle, replace(diagnosis, repair_history=tuple(history)), stamp=written.stamp)
    _commit_repairs(outcome, target_dir, out, style)
    if command:
        _next(out, style, command)
    return Result(exit_code=code, report_path=report_path, outcome=outcome)


def _ac_repair(
    bundle,
    llm: str | None,
    model: str | None,
    runner: Callable[..., object] | None,
    out: Callable[[str], None],
    style: Style,
    accept: Callable[[str], bool] | None = None,
) -> Result | None:
    """Repair DISPUTED and malformed criteria first; return a Result when that settles the run.

    ``accept`` confirms each verified repair; ``None`` keeps every one (``--apply``).

    Selection is deterministic, so a Target with nothing to repair spends nothing and falls
    through to the diagnosis. A repaired criterion changes its Blueprint, which resets the stories
    consuming it so the next build runs the new criterion. ``None`` means continue diagnosing.
    """
    from drydock import ac_repair
    from drydock.status import completion_check, execution_state

    target, target_dir = bundle.target, bundle.target_dir
    candidates = ac_repair.select_repairs(target_dir)
    if not candidates:
        return None
    out(style.rule(f"{REPAIR} · AC repair"))
    result = ac_repair.repair(
        target,
        target_dir,
        runner=runner,
        on_text=lambda message: out(INDENT + message),
        model=model,
        llm_provider=llm,
        candidates=candidates,
        accept=accept,
    )
    if result.error:
        out(INDENT + style.paint(f"✗ AC repair could not run: {result.error}", RED, BOLD))
        return None
    reset_ids = ()
    if result.changed_files:
        from drydock.config import blueprint_dir_for
        from drydock.refit import reset_blueprint_consumers

        blueprint_dir = blueprint_dir_for(target_dir)
        for name in result.changed_files:
            (blueprint_dir / f"{Path(name).stem}_compact.md").unlink(missing_ok=True)
        resets = reset_blueprint_consumers(
            target_dir / "MANIFEST.md", blueprint_dir, list(result.changed_files)
        )
        reset_ids = tuple(
            dict.fromkeys(block_id for reset in resets for block_id in reset.reset_ids)
        )
        if reset_ids:
            out(f"{INDENT}Reset for rebuild: {', '.join(reset_ids)}.")
    commit = None
    if result.items:
        from drydock.target_git import commit_target

        commit = commit_target(
            target_dir,
            f"Apply drydock AC repair: {len(result.repaired)} of {len(result.items)} criteria",
            quiet=True,
        )
        if commit:
            out(f"{INDENT}{style.paint('✓', GREEN)} Committed AC repair as {commit}.")
    state, reason = execution_state(target_dir)
    if result.repaired or completion_check(target, target_dir).complete:
        history = [item.rendered for item in result.items]
        history.extend(f"Reset for rebuild: {block}." for block in reset_ids)
        if commit:
            history.append(f"Target commit: {commit}")
        command = f"drydock build {target}" if result.repaired else ""
        if command:
            history.append(f"Next: {command}")
        written = write_report(
            bundle,
            Diagnosis(
                ok=True,
                sections={
                    "Root Cause": "Acceptance criteria required repair.",
                    "Details": f"Repair outcome: {state} — {reason}.",
                    "Commander Feedback Requested": "None.",
                },
                amendments=(),
                unapplicable=(),
                raw="",
                repair_history=tuple(history),
            ),
        )
        out(render_report_paths(written.markdown, written.html, style))
        out(f"{INDENT}Repair outcome: {state} — {reason}.")
        if command:
            _next(out, style, command)
        return Result(
            exit_code=int(bool(result.repaired) and state == "stalled"),
            report_path=written.markdown,
        )
    return None


def parse_mode(*, apply_all: bool, no_apply: bool) -> str:
    """Translate the two flags into one mode, rejecting the contradictory pair."""
    if apply_all and no_apply:
        raise UsageError("--apply and --no-apply cannot be used together.")
    if apply_all:
        return "apply"
    if no_apply:
        return "none"
    return "confirm"


def _verdict(bundle) -> int:
    """A historical success cannot hide current unfinished, stalled work."""
    from drydock.status import execution_state

    state, _ = execution_state(bundle.target_dir)
    return 1 if bundle.stop is not None or state != "complete" else 0


def _rebuild_repaired_blueprints(outcome: Outcome, target_dir: Path) -> tuple[str, ...]:
    """Reset every Manifest block that consumes a repaired Blueprint; return the reset ids.

    A repaired Blueprint's ``_compact.md`` derivative is deleted: build never regenerates an
    existing compact, so a later consumer would otherwise read the unrepaired text.
    """
    from drydock.config import blueprint_dir_for
    from drydock.refit import reset_blueprint_consumers

    names = list(
        dict.fromkeys(
            file.removeprefix(BLUEPRINT_PREFIX)
            for amendment in outcome.applied
            for file in amendment_files(amendment)
            if file.startswith(BLUEPRINT_PREFIX)
        )
    )
    if not names:
        return ()
    blueprint_dir = blueprint_dir_for(target_dir)
    for name in names:
        (blueprint_dir / f"{Path(name).stem}_compact.md").unlink(missing_ok=True)
    resets = reset_blueprint_consumers(target_dir / "MANIFEST.md", blueprint_dir, names)
    return tuple(dict.fromkeys(block_id for reset in resets for block_id in reset.reset_ids))


def _commit_repairs(
    outcome: Outcome, target_dir: Path, out: Callable[[str], None], style: Style
) -> None:
    """Checkpoint applied repairs in the Target repository as their own commit."""
    if not outcome.applied:
        return
    from drydock.target_git import commit_target

    summary = "; ".join(amendment.summary for amendment in outcome.applied)
    commit = commit_target(target_dir, f"Apply drydock diagnose repairs: {summary}", quiet=True)
    if commit:
        out(
            f"{INDENT}{style.paint('✓', GREEN)} Committed repairs to the Target repository as {commit}."
        )


def _report_outcome(
    outcome: Outcome,
    target: str,
    target_dir: Path,
    report_path: Path,
    out: Callable[[str], None],
    rebuild: tuple[str, ...] = (),
    style: Style | None = None,
    *,
    unreviewed: bool = False,
) -> str:
    """Print what happened to each amendment; return the next command, or ``""`` for none."""
    style = style or Style()
    out("")
    out(style.rule(REPAIR))
    if outcome.applied:
        out(
            f"{INDENT}{style.paint('✓', GREEN)} Applied {len(outcome.applied)} amendment(s) to "
            f"{', '.join(outcome.changed_files)}."
        )
        if unreviewed and any(item.importance == "important" for item in outcome.applied):
            if outcome.review_error:
                out(f"{INDENT}Important decision recording failed: {outcome.review_error}")
            else:
                out(
                    f"{INDENT}{style.paint('•', YELLOW)} Logged them for review in "
                    f"{target_dir / 'DECISIONS.json'}."
                )
        routine = sum(item.importance == "routine" for item in outcome.applied)
        if routine:
            out(
                f"{INDENT}{routine} routine repair(s) annotated in {report_path}; no review needed."
            )
    if rebuild:
        out(
            f"{INDENT}{style.paint('✓', GREEN)} Reset {len(rebuild)} Manifest block(s) to pending "
            "for rebuild:"
        )
        for line in style.wrap(", ".join(rebuild) + ".", first=INDENT * 3):
            out(style.paint(line, DIM))
    for amendment, error in outcome.failed:
        out(f"{INDENT}{style.paint('✗', RED)} Could not apply '{amendment.summary}': {error}")
    if outcome.declined:
        out(
            f"{INDENT}{style.paint('•', YELLOW)} Recorded {len(outcome.declined)} declined "
            f"amendment(s) in {target_dir / 'DECISIONS.json'}."
        )
        return f"drydock diagnose {target} --apply"
    if rebuild:
        return f"drydock build {target}"
    if not outcome.applied:
        out(f"{INDENT}Nothing changed. The report stands at {report_path}.")
    return ""


def _next(out: Callable[[str], None], style: Style, command: str) -> None:
    """The closing line of every exit that leaves work to do."""
    out("")
    out(INDENT + style.paint(NEXT_STEP.format(command=command), BOLD))


def _kit_selector_recovery(target_dir: Path, detail: str) -> tuple[str, str] | None:
    """Identify a kit-owned story gate from its receipt and frozen command."""
    from drydock.errors import SpecificationError
    from drydock.story_guidance import load_guidance

    case = target_dir.parent.parent.parent
    kit = case.parent.parent
    if case.parent.name != "runs":
        return None
    try:
        receipt = json.loads((case / "result.json").read_text(encoding="utf-8"))
        if not isinstance(receipt, dict) or (
            receipt.get("fixture"),
            receipt.get("run_id"),
            receipt.get("target"),
        ) != (kit.name, case.name, target_dir.name):
            return None
        gates = load_guidance(target_dir).governed_gates
    except (OSError, ValueError, SpecificationError):
        return None
    stories = dict.fromkeys(re.findall(r"selector matched zero cases \[story ([^\]]+)\]", detail))
    matches = [story for story in stories if story in gates]
    if not matches:
        return None
    actions = [
        f"Inspect {kit / 'uat.json'} · acceptance.stages.{story}\n"
        f"Recorded gate: {shlex.join(gates[story])}"
        for story in matches
    ]
    return (
        "\n".join(actions),
        "After correcting the kit selector and checking its case count, start a fresh run: "
        + shlex.join(["drydock", "uat", kit.name, "--uat-root", str(kit.parent)]),
    )


def _recorded_failure(out: Callable[[str], None], style: Style, bundle, record) -> Result:
    """Print a recorded deterministic failure without spending another model call."""
    empty_scope = bool(record.detail) and all(
        "selector matched zero cases" in defect for defect in record.detail.splitlines()
    )
    cause = EMPTY_SELECTION if empty_scope else record.classification
    recovery = (
        "Check the selector against the suite and verify it runs the intended cases."
        if empty_scope
        else record.recovery
    )
    command = record.command.strip()
    retry = f"drydock {command} {bundle.target}" if command else f"drydock status {bundle.target}"
    action = f"after completing the required action, run: {retry}"
    if empty_scope:
        action = (
            "Correct the owning kit selector and start a fresh kit run, or repair the "
            "Target-authored Blueprint selector and rebuild its consuming block."
        )
        kit_action = _kit_selector_recovery(bundle.target_dir, record.detail)
        if kit_action:
            recovery, action = kit_action

    out(style.rule("Recorded evidence · Model Diagnosis Not Run"))
    out(INDENT + style.paint(cause or "recorded failure", RED, BOLD))
    if record.detail:
        out(INDENT + record.detail)
    out(INDENT + "No LLM call was made.")
    if recovery:
        out("")
        out(style.rule(REPAIR))
        for line in recovery.splitlines():
            out(INDENT + line)
    diagnosis = Diagnosis(
        ok=True,
        sections={
            "Root Cause": cause,
            "Details": record.detail,
            "Commander Feedback Requested": "None.",
        },
        amendments=(),
        unapplicable=(),
        raw="",
        repair_history=tuple(
            filter(
                None,
                [
                    f"{record.timestamp} · {record.phase} stopped.",
                    recovery,
                    f"Evidence: {record.evidence}" if record.evidence else "",
                    f"Next: {action}",
                ],
            )
        ),
    )
    written = write_report(bundle, diagnosis)
    out(render_report_paths(written.markdown, written.html, style))
    _next(out, style, action)
    return Result(exit_code=1, report_path=written.markdown)


def _unapplicable_line(diagnosis) -> str:
    count = len(diagnosis.unapplicable)
    return (
        f"No amendments could be offered: {count} proposal(s) did not verify against the "
        "current files. See the report's Not Offered section."
    )


def _interactive(confirm: Callable[[str], bool] | None) -> bool:
    """Whether this session can ask a human. An injected confirmer always can."""
    return confirm is not None or sys.stdin.isatty()


def _provider_unavailable(llm: str | None = None) -> str:
    """The reason no model call can be made, or ``""`` when one can.

    Drydock always resolves *a* provider — the config default stands in when none is set — so
    the failure worth catching here is the CLI agent not being installed. Discovering that
    after assembling a prompt would report it as a diagnosis failure rather than a setup one.
    """
    import shutil

    try:
        from drydock.config import get_llm_provider

        provider = get_llm_provider(llm)
    except Exception as error:  # noqa: BLE001 — a bad provider setting is a setup problem
        return str(error)
    if shutil.which(provider) is None:
        return f"The '{provider}' CLI agent is not installed or not on PATH."
    return ""


def _last_target(targets_root: Path) -> str:
    """The Target to diagnose when the operator named none.

    The last Target a command touched, falling back to the most recently modified Target
    directory. Resolution never guesses between equals: with no recorded activity and no
    Targets on disk, it returns nothing and the caller reports that.
    """
    from drydock.config import get_last_activity

    recorded = (get_last_activity().get("target") or "").strip()
    if recorded and (targets_root / recorded).is_dir():
        return recorded
    if not targets_root.is_dir():
        return ""
    candidates = [path for path in targets_root.iterdir() if path.is_dir()]
    if not candidates:
        return ""
    return max(candidates, key=lambda path: path.stat().st_mtime).name
