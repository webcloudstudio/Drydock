"""Attempt ledger used by helpers/uat_repair_loop.sh."""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location(
    "uat_ledger", Path(__file__).resolve().parents[1] / "helpers" / "uat_ledger.py"
)
ledger_mod = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(ledger_mod)


def _run(kit: Path, run_id: str, *, labels: list[str], error: str = "", mtime: int = 0, **extra):
    case = kit / "runs" / run_id
    case.mkdir(parents=True)
    payload = {
        "status": "failed" if error else "passed",
        "error": error,
        "commands": [{"label": label, "returncode": 0} for label in labels],
        "observed_verdict": extra.pop("verdict", "FAILED" if error else "PASSED"),
        "assertions": extra.pop("assertions", {}),
    }
    path = case / "result.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    if mtime:
        os.utime(path, (mtime, mtime))
    return case


def _record(capsys, ledger: Path, kit: Path, iteration: int) -> dict:
    assert ledger_mod.main(["record", str(ledger), str(kit), str(iteration)]) == 0
    out = capsys.readouterr().out
    return dict(line.split("=", 1) for line in out.splitlines())


def test_signature_ignores_paths_numbers_and_build_pass(tmp_path):
    first = _run(
        tmp_path / "a",
        "r1",
        labels=["init", "initial-build-1"],
        error="X: stopped at initial-build-1: exited 1. /home/u/runs/20261104.1/x.log",
    )
    second = _run(
        tmp_path / "b",
        "r2",
        labels=["init", "initial-build-2"],
        error="X: stopped at initial-build-2: exited 1. /home/u/runs/20261105.9/x.log",
    )
    a, b = ledger_mod.observe(first), ledger_mod.observe(second)
    assert a["signature"] == b["signature"]
    assert a["stage"] == "build" and a["step"] == 2


def test_record_classifies_first_same_improved_regressed_and_stall(tmp_path, capsys):
    ledger, kit = tmp_path / "ledger.json", tmp_path / "kit"
    build_fail = dict(labels=["init", "plan", "initial-build-1"], error="stopped at build: boom")
    _run(kit, "r1", mtime=1, **build_fail)
    assert _record(capsys, ledger, kit, 1)["outcome"] == "first"

    _run(kit, "r2", mtime=2, **build_fail)
    assert _record(capsys, ledger, kit, 2)["outcome"] == "same"

    _run(
        kit,
        "r3",
        mtime=3,
        labels=["init", "plan", "initial-build-1", "test"],
        error="test failed: grader",
    )
    assert _record(capsys, ledger, kit, 3)["outcome"] == "improved"

    _run(kit, "r4", mtime=4, labels=["init", "plan"], error="plan exited 1")
    recorded = _record(capsys, ledger, kit, 4)
    assert recorded["outcome"] == "regressed"
    assert recorded["stall"] == "1"
    assert "| 4 | run | r4 |" in (tmp_path / "ledger.md").read_text(encoding="utf-8")


def test_completed_failing_run_outranks_any_errored_stage(tmp_path, capsys):
    ledger, kit = tmp_path / "ledger.json", tmp_path / "kit"
    _run(kit, "r1", mtime=1, labels=["init", "plan", "initial-build-1"], error="boom")
    _record(capsys, ledger, kit, 1)
    _run(kit, "r2", mtime=2, labels=["init"], verdict="FAILED", assertions={"passed": 3})
    recorded = _record(capsys, ledger, kit, 2)
    assert recorded["outcome"] == "improved"
    assert recorded["stage"] == "verdict" and recorded["step"] == "0"


def test_record_without_result_reports_unobserved(tmp_path, capsys):
    (tmp_path / "kit" / "runs").mkdir(parents=True)
    assert _record(capsys, tmp_path / "l.json", tmp_path / "kit", 1) == {"observed": "0"}


@pytest.mark.parametrize(
    ("labels", "error", "ok"),
    [
        (["init", "plan", "initial-build-1"], "", "1"),
        (["init", "plan", "initial-build-1"], "stopped at build: boom", "0"),
        (["init", "plan"], "", "0"),
    ],
)
def test_step_check_requires_reaching_the_step_without_error(tmp_path, capsys, labels, error, ok):
    kit, ledger = tmp_path / "kit", tmp_path / "ledger.json"
    _run(kit, "r1", labels=labels, error=error)
    assert ledger_mod.main(["step-check", str(ledger), str(kit), "r1", "3", "1"]) == 0
    assert f"step_ok={ok}" in capsys.readouterr().out


@pytest.mark.parametrize(("returncode", "ok"), [(0, "1"), (1, "0")])
def test_step_check_judges_a_bounded_replay_by_the_replayed_steps_exit(
    tmp_path, capsys, returncode, ok
):
    kit, ledger = tmp_path / "kit", tmp_path / "ledger.json"
    case = _run(kit, "r1", labels=["init", "speckit"], error="execution PASS, acceptance NOT_RUN")
    payload = json.loads((case / "result.json").read_text(encoding="utf-8"))
    payload.update(status="degraded", stopped_at_step=2)
    payload["commands"][1]["returncode"] = returncode
    (case / "result.json").write_text(json.dumps(payload), encoding="utf-8")
    assert ledger_mod.main(["step-check", str(ledger), str(kit), "r1", "2", "1"]) == 0
    assert f"step_ok={ok}" in capsys.readouterr().out


def test_note_attaches_to_the_iterations_last_entry(tmp_path, capsys):
    kit, ledger = tmp_path / "kit", tmp_path / "ledger.json"
    _run(kit, "r1", labels=["init", "plan"], error="plan exited 1")
    _record(capsys, ledger, kit, 1)
    assert ledger_mod.main(["note", str(ledger), "1", "commits", "abc123"]) == 0
    assert ledger_mod.main(["note", str(ledger), "1", "verdict", "DEFECT"]) == 0
    entries = json.loads(ledger.read_text(encoding="utf-8"))
    assert entries[-1]["commits"] == "abc123" and entries[-1]["verdict"] == "DEFECT"
    assert ledger_mod.main(["render", str(ledger)]) == 0
    assert "| abc123 | DEFECT |" in capsys.readouterr().out


def test_repair_rows_record_each_attempt(tmp_path, capsys):
    kit, ledger = tmp_path / "kit", tmp_path / "ledger.json"
    _run(kit, "r1", labels=["init", "plan"], error="plan exited 1")
    _record(capsys, ledger, kit, 1)
    assert ledger_mod.main(["repair", str(ledger), "1", "1", "DEFECT", "abc \n"]) == 0
    assert ledger_mod.main(["repair", str(ledger), "1", "2", "", ""]) == 0
    entries = json.loads(ledger.read_text(encoding="utf-8"))
    assert [(e["kind"], e.get("verdict"), e.get("commits")) for e in entries[1:]] == [
        ("repair", "DEFECT", "abc"),
        ("repair", "none", ""),
    ]
    assert "| attempt 2 |" in (tmp_path / "ledger.md").read_text(encoding="utf-8")


_LOOP = Path(__file__).resolve().parents[1] / "helpers" / "uat_repair_loop.sh"

# Trimmed from uat/DupFind_speckit/runs/20261204.032004 (BLOCKERS.md and loop console).
_UAT_STAGE_BLOCKER = """# Blockers: Uat Stage
- target: DupFind_speckit
- source: drydock uat DupFind_speckit

## blocker-001: initial-build-2
- kind: environmental
- class: uat stage
- auto-continue: no

### Error

drydock build DupFind_speckit exited 1.
"""


def _abort_on_halt(tmp_path: Path, blockers: str | None) -> tuple[int, str]:
    """Run the loop's own ``abort_on_halt`` against a console log naming ``BLOCKERS.md``."""
    import subprocess

    stop = tmp_path / "workspace" / "targets" / "DupFind_speckit" / "BLOCKERS.md"
    stop.parent.mkdir(parents=True)
    if blockers is not None:
        stop.write_text(blockers, encoding="utf-8")
    log = tmp_path / "1-uat.log"
    log.write_text(
        f" ! Blocker details: {stop}\n"
        "│ Error: DupFind_speckit: stopped at initial-build-2: drydock build exited 1. │\n",
        encoding="utf-8",
    )
    script = (
        'source <(sed -n "/^abort_on_halt()/,/^}/p" "$1")\n'
        'target=DupFind_speckit max_iterations=5 uat_args=(DupFind_speckit) log_dir="$3"\n'
        'abort_on_halt "$2" 1\necho CONTINUED\n'
    )
    result = subprocess.run(
        ["bash", "-c", script, "loop", str(_LOOP), str(log), str(tmp_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    return result.returncode, result.stdout


def test_a_uat_stage_halt_goes_to_repair_instead_of_aborting_the_loop(tmp_path):
    code, out = _abort_on_halt(tmp_path, _UAT_STAGE_BLOCKER)
    assert code == 0
    assert "uat stage halt; going to repair" in out
    assert "CONTINUED" in out and "LOOP ABORTED" not in out


@pytest.mark.parametrize(
    "blockers",
    [
        _UAT_STAGE_BLOCKER.replace("class: uat stage", "class: provider rate limit"),
        _UAT_STAGE_BLOCKER
        + "\n## blocker-002: x\n- kind: environmental\n- class: provider outage\n",
        None,
    ],
    ids=["provider", "provider-beside-uat-stage", "no-blockers-file"],
)
def test_a_provider_or_unclassified_halt_still_aborts_and_prints_the_blockers(tmp_path, blockers):
    code, out = _abort_on_halt(tmp_path, blockers)
    assert code == 1
    assert "LOOP ABORTED" in out and "CONTINUED" not in out
    if blockers is not None:
        assert "Contents of " in out and "provider" in out


def test_record_since_ignores_runs_kept_from_before_the_iteration(tmp_path, capsys):
    """The loop keeps every prior run; a fresh run that wrote no result.json is unobserved."""
    ledger, kit = tmp_path / "ledger.json", tmp_path / "kit"
    _run(kit, "old", labels=["init"], error="stopped at init: boom", mtime=100)
    started = tmp_path / "1-started"
    started.write_text("")
    os.utime(started, (200, 200))
    args = ["record", str(ledger), str(kit), "1", str(started)]
    assert ledger_mod.main(args) == 0
    assert "observed=0" in capsys.readouterr().out
    _run(kit, "new", labels=["init", "plan"], mtime=300)
    assert ledger_mod.main(args) == 0
    assert "run_id=new" in capsys.readouterr().out


def test_loop_keeps_prior_runs():
    script = _LOOP.read_text(encoding="utf-8")
    assert "rm -rf" not in script and 'record "$ledger" "$kit" "$iteration" "$started"' in script
