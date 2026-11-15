from __future__ import annotations

import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

from drydock.errors import SpecificationError
from drydock.refit_records import authored_bytes, read_managed
from drydock.uat import CommandResult, run_uat
from drydock.uat_phases import PhaseStep, apply_copy, isolated_state, phases_from_config


def _kit(root: Path, phases: list[dict]) -> Path:
    kit = root / "kits" / "Demo"
    (kit / "sources").mkdir(parents=True)
    (kit / "deltas").mkdir()
    (kit / "sources" / "spec.md").write_text("# spec\n", encoding="utf-8")
    (kit / "deltas" / "CORE.md").write_text("---\ntitle: new\n---\nnew body\n", encoding="utf-8")
    (kit / "uat.json").write_text(
        json.dumps({
            "target": "Demo",
            "sources": ["sources/spec.md"],
            "acceptance": {"full": ["sh", "full.sh"]},
            "refit_phases": phases,
        }),
        encoding="utf-8",
    )
    return kit


def _run(tmp_path: Path, kit: Path, *, failing: tuple[str, ...] = (), effect=None):
    seen: list[tuple[str, tuple[str, ...], dict]] = []

    def runner(argv, cwd, env, output_dir, label):
        output_dir.mkdir(parents=True, exist_ok=True)
        if "plan-verify" in label or label.endswith("-init"):
            blueprint = Path(env["DRYDOCK_WORKSPACE"]) / "targets" / "Demo" / "blueprint"
            blueprint.mkdir(parents=True, exist_ok=True)
            (blueprint / "CORE.md").write_text(
                "---\ndrydock_blueprint_id: abc\ntitle: old\n---\nold\n", encoding="utf-8"
            )
        seen.append((label, tuple(argv), dict(env)))
        if effect is not None:
            effect(label, env)
        stdout = output_dir / f"{label}.out"
        stderr = output_dir / f"{label}.err"
        stdout.write_text("", encoding="utf-8")
        stderr.write_text("", encoding="utf-8")
        code = next((c for name, c in _failures(failing) if name in label), 0)
        if tuple(argv[3:])[:1] == ("status",) and "--ready" in argv:
            code = 0 if sum("ready" in item[0] for item in seen) <= 1 else 1
        return CommandResult(
            label=label,
            argv=tuple(argv),
            cwd=str(cwd),
            returncode=code,
            elapsed_ms=1,
            stdout_path=str(stdout),
            stderr_path=str(stderr),
        )

    _, results = run_uat(
        tmp_path,
        selected="Demo",
        uat_root=kit.parent,
        model="m",
        provider="codex",
        runner=runner,
        now=datetime(2026, 8, 10, tzinfo=UTC),
    )
    return results[0], seen


def _failures(failing):
    return [(name, 1) for name in failing]


def test_copy_retains_identity_and_records_hashes(tmp_path):
    source = tmp_path / "CORE.md"
    source.write_text("---\ntitle: new\n---\nnew\n", encoding="utf-8")
    target = tmp_path / "t"
    (target / "blueprint").mkdir(parents=True)
    destination = target / "blueprint" / "CORE.md"
    destination.write_text(
        "---\ndrydock_blueprint_id: abc\ntitle: old\n---\nold\n", encoding="utf-8"
    )
    evidence = tmp_path / "e" / "copies.jsonl"

    apply_copy(PhaseStep("copy", source=source, to="blueprint/CORE.md"), target, evidence, "F1")

    data = destination.read_bytes()
    assert read_managed(data)["drydock_blueprint_id"] == "abc"
    assert authored_bytes(data) == source.read_bytes()
    assert json.loads(evidence.read_text())["phase"] == "F1"


def test_copy_refuses_a_missing_destination_unless_declared_new(tmp_path):
    source = tmp_path / "x.md"
    source.write_text("x\n", encoding="utf-8")
    evidence = tmp_path / "e.jsonl"
    with pytest.raises(SpecificationError, match="does not exist"):
        apply_copy(PhaseStep("copy", source=source, to="blueprint/x.md"), tmp_path, evidence, "F")
    apply_copy(
        PhaseStep("copy", source=source, to="blueprint/x.md", create=True), tmp_path, evidence, "F"
    )
    assert (tmp_path / "blueprint" / "x.md").is_file()


@pytest.mark.parametrize(
    "phases",
    [
        "nope",
        [{"id": "A", "steps": []}],
        [{"id": "A", "steps": [{"build": True}]}, {"id": "A", "steps": [{"build": True}]}],
        [{"id": "A", "steps": [{"build": True, "oracle": ["x"]}]}],
        [{"id": "A", "steps": [{"drydock": ["uat", "Demo"]}]}],
        [{"id": "A", "steps": [{"copy": "missing.md", "to": "blueprint/x.md"}]}],
        [{"id": "A", "steps": [{"copy": "ok.md", "to": "../x.md"}]}],
        [{"id": "A", "steps": [{"copy": "ok.md", "to": ".git/config"}]}],
        [{"id": "A", "isolated": "yes", "steps": [{"drydock": ["refit", "Demo"]}]}],
        [{"id": "A", "isolated": True, "steps": [{"build": True}]}],
    ],
)
def test_invalid_phases_are_rejected_before_the_run(tmp_path, phases):
    (tmp_path / "ok.md").write_text("x\n", encoding="utf-8")
    with pytest.raises(SpecificationError):
        phases_from_config(phases, tmp_path, where="uat.json")


def test_phase_steps_run_in_order_and_expand_arguments(tmp_path):
    kit = _kit(
        tmp_path,
        [
            {
                "id": "F01",
                "steps": [
                    {"copy": "deltas/CORE.md", "to": "blueprint/CORE.md"},
                    {"drydock": ["refit", "{target}"]},
                    {"build": True},
                    {"oracle": ["sh", "{kit}/oracles/f01.sh"]},
                ],
            }
        ],
    )

    result, seen = _run(tmp_path, kit)

    labels = [label for label, _, _ in seen]
    refit = next(i for i, name in enumerate(labels) if "refit-F01-2-drydock" in name)
    oracle = next(i for i, name in enumerate(labels) if "refit-F01-4-oracle" in name)
    final = next(i for i, name in enumerate(labels) if name.endswith("-test"))
    assert refit < oracle < final
    assert seen[oracle][1] == ("sh", f"{kit.resolve()}/oracles/f01.sh")
    assert seen[oracle][2]["UAT_TARGET"] == "Demo"
    # `python3` in an oracle is the driver's own Python, venv activated or not.
    assert seen[oracle][2]["PATH"].split(os.pathsep)[0] == str(Path(sys.executable).parent)
    assert (
        "drydock_blueprint_id"
        in next(Path(result.output_dir).rglob("blueprint/CORE.md")).read_text()
    )


def test_failed_oracle_ends_the_run_without_final_test_or_scoring(tmp_path):
    step = {"oracle": ["sh", "o.sh"]}
    kit = _kit(tmp_path, [{"id": "A", "steps": [step]}, {"id": "B", "steps": [step]}])

    result, seen = _run(tmp_path, kit, failing=("refit-A-1-oracle",))

    labels = [label for label, _, _ in seen]
    assert result.status == "failed"
    assert result.acceptance_status == "FAIL"
    assert result.error.endswith("refit-A-1-oracle exited 1")
    assert result.release_verdict == ""
    assert not any("refit-B" in label for label in labels)
    assert not any("score-" in label for label in labels)
    assert not any(label.endswith("-test") for label in labels)


def test_expected_refusal_passes_and_unexpected_exit_stops(tmp_path):
    refuse = {"drydock": ["refit", "{target}"], "expect_exit": 1}
    kit = _kit(tmp_path, [{"id": "A", "steps": [refuse]}])
    result, seen = _run(tmp_path, kit)
    assert result.status == "failed"
    assert "expected 1" in result.error
    assert not any("score-" in label for label, _, _ in seen)


def test_titles_and_purposes_are_validated_strings(tmp_path):
    phases = phases_from_config(
        [{"id": "A", "title": " Edit ", "steps": [{"build": True, "purpose": " Build it "}]}],
        tmp_path,
        where="uat.json",
    )
    assert phases[0].title == "Edit"
    assert phases[0].steps[0].purpose == "Build it"
    with pytest.raises(SpecificationError, match="purpose must be a string"):
        phases_from_config(
            [{"id": "A", "steps": [{"build": True, "purpose": 1}]}], tmp_path, where="uat.json"
        )


def test_every_recorded_step_carries_a_plain_purpose(tmp_path):
    kit = _kit(
        tmp_path,
        [
            {
                "id": "F01",
                "title": "Direct edit",
                "steps": [
                    {"drydock": ["refit", "{target}"]},
                    {"build": True},
                    {"oracle": ["sh", "o.sh"], "purpose": "Probe the HTTP limit"},
                ],
            }
        ],
    )

    result, _ = _run(tmp_path, kit)

    purposes = {c.label.split("-", 1)[1]: c.purpose for c in result.commands}
    assert purposes["refit-F01-1-drydock"].startswith("Reconcile changed Blueprints")
    assert purposes["refit-F01-2-ready"].startswith("Ask whether any story is ready")
    assert purposes["refit-F01-3-oracle"] == "Probe the HTTP limit"
    payload = json.loads(Path(result.output_dir, "result.json").read_text())
    assert any(c.get("purpose") == "Probe the HTTP limit" for c in payload["commands"])


def test_isolated_state_restores_every_root_after_a_failure(tmp_path):
    target, app = tmp_path / "target", tmp_path / "app"
    for root in (target, app):
        root.mkdir()
        (root / "kept.txt").write_text("before\n", encoding="utf-8")
    with pytest.raises(RuntimeError), isolated_state((target, app), tmp_path / "saved"):
        (target / "kept.txt").write_text("after\n", encoding="utf-8")
        (app / "BLOCKERS.md").write_text("stuck\n", encoding="utf-8")
        raise RuntimeError("expected failure")
    assert (target / "kept.txt").read_text(encoding="utf-8") == "before\n"
    assert not (app / "BLOCKERS.md").exists()
    assert not (tmp_path / "saved").exists()


def test_an_isolated_phase_leaves_nothing_for_the_next_phase(tmp_path):
    refuse = {"drydock": ["refit", "{target}"], "expect_exit": 1}
    probe = {"oracle": ["sh", "probe.sh"]}
    kit = _kit(
        tmp_path,
        [{"id": "A", "isolated": True, "steps": [refuse]}, {"id": "B", "steps": [probe]}],
    )
    leftover: list[bool] = []

    def effect(label, env):
        marker = Path(env["DRYDOCK_WORKSPACE"]) / "targets" / "Demo" / "stuck.md"
        if "refit-A-1-drydock" in label:
            marker.write_text("stuck\n", encoding="utf-8")
        if "refit-B-1-oracle" in label:
            leftover.append(marker.exists())

    result, _ = _run(tmp_path, kit, failing=("refit-A-1-drydock",), effect=effect)

    assert leftover == [False]
    assert result.status != "failed" or "refit-A" not in result.error
