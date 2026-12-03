"""SK-11: Spec Kit UAT fixtures bind a run-local copy and dispatch init -> speckit -> build."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from drydock.errors import SpecificationError
from drydock.uat import (
    CommandResult,
    discover_fixtures,
    run_fixture,
    run_uat,
    stage_for_label,
    verify_resume_prerequisite,
)
from drydock.uat_original import copy_original_run

REPO = Path(__file__).resolve().parents[1]
KITS = (
    "CsvStat_speckit",
    "ReadingList_speckit",
    "DupFind_speckit",
    "FxRates_speckit",
    "WordCount_speckit",
)


def _hash(root: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        if path.is_file():
            digest.update(path.relative_to(root).as_posix().encode())
            digest.update(path.read_bytes())
    return digest.hexdigest()


def _kit(tmp_path: Path, **overrides) -> Path:
    kit = tmp_path / "fx" / "Demo_speckit"
    feature = kit / "speckit" / "specs" / "001-demo"
    feature.mkdir(parents=True)
    (kit / "speckit" / ".specify" / "memory").mkdir(parents=True)
    (kit / "speckit" / ".specify" / "memory" / "constitution.md").write_text("# C\n")
    (feature / "spec.md").write_text("# Spec\n")
    (kit / "grader").mkdir()
    (kit / "grader" / "baseline.py").write_text("raise SystemExit(0)\n")
    config = {
        "target": "Demo_speckit",
        "speckit": "speckit",
        "acceptance": {"full": ["python3", "{kit}/grader/baseline.py", "."]},
        "refit_phases": [
            {
                "id": "R01",
                "steps": [
                    {"oracle": ["edit", "{speckit_root}/specs/001-demo/spec.md", "{kit}"]},
                    {"drydock": ["refit", "{target}"]},
                    {"build": True},
                ],
            }
        ],
        **overrides,
    }
    (kit / "uat.json").write_text(json.dumps(config))
    return kit


class _Runner:
    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[str, ...], Path]] = []
        self.ready = [0, 1, 0, 1]

    def __call__(self, argv, cwd, env, output_dir, label):
        self.calls.append((label, tuple(argv), Path(cwd)))
        output_dir.mkdir(parents=True, exist_ok=True)
        out, err = output_dir / f"{label}.stdout.log", output_dir / f"{label}.stderr.log"
        out.write_text("")
        err.write_text("")
        if argv[0] == "edit":
            # The oracle edits whatever path it was handed; the run-local copy must be that path.
            Path(argv[1]).write_text("# Spec\n\nEdited.\n")
        code = (self.ready.pop(0) if self.ready else 1) if label.endswith("-ready") else 0
        return CommandResult(tuple(argv), code, 1, str(out), str(err), label, str(cwd))

    def labels(self) -> list[str]:
        return [label for label, _, _ in self.calls]

    def argv(self, suffix: str) -> tuple[str, ...]:
        return next(argv for label, argv, _ in self.calls if label.endswith(suffix))


def _run(tmp_path: Path, runner: _Runner) -> None:
    run_uat(
        tmp_path,
        selected=None,
        uat_root=tmp_path / "fx",
        model="m",
        provider="claude",
        runner=runner,
        now=datetime(2026, 12, 2, tzinfo=UTC),
    )


def test_speckit_kit_binds_a_run_local_copy_and_skips_native_planning(tmp_path):
    kit = _kit(tmp_path)
    before = (_hash(kit / "speckit"), _hash(kit / "grader"), (kit / "uat.json").read_bytes())
    runner = _Runner()
    _run(tmp_path, runner)
    labels = runner.labels()
    assert labels[:5] == [
        "01-init",
        "02-speckit",
        "03-after-speckit-build-status",
        "04-after-speckit-target-status",
        "05-after-speckit-workspace-status",
    ]
    assert labels[5] == "06-initial-ready"
    assert not any(
        part in label
        for label in labels
        for part in ("import-sources", "analyze", "-plan", "plan-verify", "after-plan")
    )
    run = next((kit / "runs").iterdir())
    copy = run / "speckit"
    speckit = runner.argv("-speckit")
    assert speckit[-3:] == ("speckit", "Demo_speckit", str(copy.resolve()))
    # Refit edits apply to the copy only. The kit, including its Spec Kit tree, is unchanged.
    edit = runner.argv("refit-R01-1-oracle")
    assert edit == ("edit", f"{copy.resolve()}/specs/001-demo/spec.md", str(kit.resolve()))
    assert (copy / "specs/001-demo/spec.md").read_text() == "# Spec\n\nEdited.\n"
    assert (copy / ".specify/memory/constitution.md").read_text() == "# C\n"
    assert (
        _hash(kit / "speckit"),
        _hash(kit / "grader"),
        (kit / "uat.json").read_bytes(),
    ) == before
    assert not (copy / "grader").exists() and not (copy / "uat.json").exists()
    refit = labels.index(next(label for label in labels if label.endswith("refit-R01-2-drydock")))
    assert labels[refit + 1].endswith("refit-R01-3-ready")
    contract = json.loads((run / "workspace/targets/Demo_speckit/ACCEPTANCE.json").read_text())
    assert contract["full"] == ["python3", f"{kit.resolve()}/grader/baseline.py", "."]


def test_native_kit_keeps_its_stage_sequence_and_ignores_speckit_dispatch(tmp_path):
    kit = tmp_path / "fx" / "Native"
    (kit / "sources").mkdir(parents=True)
    (kit / "sources" / "a.md").write_text("# A\n")
    (kit / "uat.json").write_text(
        json.dumps({
            "target": "Native",
            "sources": ["sources/a.md"],
            "acceptance": {"full": ["sh", "{kit}/full.sh"]},
        })
    )
    runner = _Runner()
    _run(tmp_path, runner)
    labels = runner.labels()
    assert labels[:5] == ["01-init", "02-import-sources", "03-analyze", "04-plan", "05-plan-verify"]
    assert not any("speckit" in label for label in labels)
    run = next((kit / "runs").iterdir())
    assert not (run / "speckit").exists()
    assert (run / "sources" / "a.md").is_file()
    assert discover_fixtures(tmp_path / "fx", "Native")[0].acceptance.full == (
        "sh",
        f"{kit.resolve()}/full.sh",
    )


@pytest.mark.parametrize(
    ("override", "message"),
    [
        ({"speckit": "missing"}, "no specs/"),
        ({"speckit": "../elsewhere"}, "inside the kit"),
        ({"speckit": "."}, "inside the kit"),
        ({"speckit": ""}, "kit-relative path"),
        ({"speckit": 3}, "kit-relative path"),
        (
            {"acceptance": {"full": ["python3", "{kit}/speckit/specs/grade.py"]}},
            "grader or oracle file",
        ),
        ({"sources": ["grader/baseline.py"]}, "outside its speckit root"),
    ],
)
def test_speckit_root_validation(tmp_path, override, message):
    kit = _kit(tmp_path, **override)
    (tmp_path / "fx" / "elsewhere" / "specs").mkdir(parents=True)
    with pytest.raises(SpecificationError, match=message):
        discover_fixtures(kit.parent, kit.name)


def test_speckit_root_placeholder_requires_a_speckit_root(tmp_path):
    kit = _kit(tmp_path, speckit=None, sources=["speckit/specs/001-demo/spec.md"])
    with pytest.raises(SpecificationError, match="speckit_root"):
        discover_fixtures(kit.parent, kit.name)


def test_speckit_sources_default_to_the_whole_admitted_tree(tmp_path):
    kit = _kit(tmp_path)
    fixture = discover_fixtures(kit.parent, kit.name)[0]
    assert fixture.speckit == (kit / "speckit").resolve()
    assert {p.relative_to(fixture.speckit).as_posix() for p in fixture.sources} == {
        ".specify/memory/constitution.md",
        "specs/001-demo/spec.md",
    }


def test_resume_preserves_the_bound_copy_and_refuses_native_planning_stages(tmp_path):
    kit = _kit(tmp_path)
    fixture = discover_fixtures(kit.parent, kit.name)[0]
    case = kit / "runs" / "r1"
    target = case / "workspace/targets/Demo_speckit"
    target.mkdir(parents=True)
    (target / "MANIFEST.md").write_text("# Manifest\n")
    for stage in ("analyze", "plan", "verify"):
        with pytest.raises(SpecificationError, match="Resume at 'import' or 'build'"):
            verify_resume_prerequisite(fixture, case, stage)
    (target / "MANIFEST.md").unlink()
    with pytest.raises(SpecificationError, match="Resume at 'import'"):
        verify_resume_prerequisite(fixture, case, "build")
    (target / "MANIFEST.md").write_text("# Manifest\n")
    runner = _Runner()
    with pytest.raises(SpecificationError, match="bound Spec Kit copy"):
        run_fixture(fixture, case, start_stage="build", model="m", provider="p", runner=runner)
    (case / "speckit/specs/001-demo").mkdir(parents=True)
    (case / "speckit/specs/001-demo/spec.md").write_text("# Spec\n\nR01 already applied.\n")
    runner = _Runner()
    run_fixture(fixture, case, start_stage="refit", model="m", provider="p", runner=runner)
    assert not any(label.endswith("-speckit") for label in runner.labels())
    assert runner.labels()[0].endswith("refit-R01-1-oracle")
    assert (case / "speckit/specs/001-demo/spec.md").read_text() == "# Spec\n\nEdited.\n"


@pytest.mark.parametrize(
    ("label", "stage"),
    [
        ("02-speckit", "import"),
        ("04-after-speckit-target-status", "import"),
        ("02-import-sources", "import"),
    ],
)
def test_speckit_labels_resume_at_import(label, stage):
    assert stage_for_label(label) == stage


def test_original_run_copy_rebinds_the_spec_kit_root(tmp_path):
    from drydock.speckit import speckit_root

    run = tmp_path / "Demo_speckit/runs/20261202.120000"
    target = run / "workspace/targets/Demo"
    target.mkdir(parents=True)
    (target / "MANIFEST.md").write_text("# Manifest\n")
    (target / "SPECKIT.json").write_text(json.dumps({"root": str(run / "speckit"), "digests": {}}))
    (run / "speckit/specs/001-demo").mkdir(parents=True)
    (run / "speckit/specs/001-demo/spec.md").write_text("# Spec\n")
    (run / "build/Demo").mkdir(parents=True)
    (run / "result.json").write_text(
        json.dumps({
            "target": "Demo",
            "status": "passed",
            "execution_status": "PASS",
            "acceptance_status": "PASS",
        })
    )
    copied = copy_original_run(run, tmp_path / "Refit_speckit", "Demo")
    assert speckit_root(copied / "workspace/targets/Demo") == copied / "speckit"
    assert speckit_root(target) == run / "speckit"
    assert (copied / "speckit/specs/001-demo/spec.md").read_text() == "# Spec\n"


@pytest.mark.parametrize("name", KITS)
def test_published_speckit_kits_discover_with_a_bound_root(name):
    kit = REPO / "uat" / name
    if not (kit / "uat.json").is_file():
        pytest.skip("kit not present in this checkout")
    fixture = discover_fixtures(REPO / "uat", name)[0]
    assert fixture.target == name
    assert fixture.speckit == (kit / "speckit").resolve()
    assert all(source.is_relative_to(fixture.speckit) for source in fixture.sources)
    assert "{kit}" not in " ".join(fixture.acceptance.full)
    assert fixture.acceptance.full[1] == f"{kit.resolve()}/grader/baseline.py"
    steps = [a for p in fixture.refit_phases for s in p.steps for a in s.argv]
    assert any("{speckit_root}" in a for a in steps)


def _declared_schedule(config: dict) -> tuple[set[str], set[str]]:
    for phase in config["refit_phases"]:
        for step in phase["steps"]:
            argv = step.get("oracle") or []
            if "scheduled" in argv:
                nodes = argv[argv.index("scheduled") + 1 :]
                return (
                    {n for n in nodes if not n.endswith("?")},
                    {n.rstrip("?") for n in nodes if n.endswith("?")},
                )
    raise AssertionError("kit declares no scheduled check")


@pytest.mark.parametrize("name", KITS)
def test_kit_r01_overlay_schedules_its_declared_refit_set(tmp_path, name):
    """Reproduce Refit's schedule for each kit: changed owners cascaded through the new graph."""
    import shutil

    from drydock import speckit
    from drydock.build_plan import cascade_reset_from_ids, parse_build_plan
    from drydock.refit_speckit import _check_task_continuity
    from drydock.speckit_revisions import semantic_identity

    kit = REPO / "uat" / name
    if not (kit / "uat.json").is_file():
        pytest.skip("kit not present in this checkout")
    revised = tmp_path / "speckit"
    shutil.copytree(kit / "speckit", revised)
    overlay = kit / "changes" / "R01"
    for path in (p for p in overlay.rglob("*") if p.is_file()):
        destination = revised / path.relative_to(overlay)
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, destination)
    before, after = speckit.admit(kit / "speckit"), speckit.admit(revised)
    database = speckit.resolve_stack(after, None).storage == "sqlite"
    old_nodes = speckit.derive_nodes(before, database=database)
    new_nodes = speckit.derive_nodes(after, database=database)
    _, old_model, old_prints = semantic_identity(before, old_nodes)
    _, new_model, new_prints = semantic_identity(after, new_nodes)
    assert not old_prints.keys() - new_prints.keys(), "R01 must not withdraw work"
    _check_task_continuity(
        speckit.binding_inventory(before, old_nodes), speckit.binding_inventory(after, new_nodes)
    )
    if database:
        assert old_model == new_model
        assert all(
            before.digests.get(path) == after.digests.get(path)
            for path in after.digests
            if "/contracts/" in path or path.endswith("/plan.md")
        ), "Refit refuses SQLite plan or contract edits"
    changed = {n for n in new_prints if old_prints.get(n) != new_prints[n]}
    manifest = tmp_path / "MANIFEST.md"
    manifest.write_text(speckit.compute_manifest(name, new_nodes), encoding="utf-8")
    scheduled = set(cascade_reset_from_ids(parse_build_plan(manifest), changed))
    required, optional = _declared_schedule(json.loads((kit / "uat.json").read_text()))
    assert required <= scheduled <= required | optional
    assert "database" not in scheduled


class _CampaignRunner(_Runner):
    """Record actual fixture dispatch; only the overlay is executed against its real inputs."""

    def __init__(self, name, *, fail_label="", write_release=True):
        super().__init__()
        self.name = name
        self.fail_label = fail_label
        self.write_release = write_release
        self.ready = [0, 1]

    def __call__(self, argv, cwd, env, output_dir, label):
        import subprocess
        from dataclasses import replace

        result = super().__call__(argv, cwd, env, output_dir, label)
        target = Path(env["DRYDOCK_WORKSPACE"]) / "targets" / self.name
        if label.endswith("-speckit"):
            (target / "MANIFEST.md").write_text("# Controlled Manifest\n")
            (target / "SPECKIT.json").write_text(json.dumps({"root": argv[-1]}))
        if len(argv) > 1 and Path(argv[1]).name == "apply_change.py":
            subprocess.run(argv, check=True, cwd=cwd, env=env, capture_output=True)
        if label.endswith("-score-release") and self.write_release:
            evidence = target / "evidence"
            evidence.mkdir(exist_ok=True)
            (evidence / "score-release.json").write_text('{"verdict":"PASSED"}')
        return (
            replace(result, returncode=1)
            if self.fail_label and label.endswith(self.fail_label)
            else result
        )


def _campaign_run(kit, runner, second, **kwargs):
    return run_uat(
        kit.parent.parent,
        selected=kit.name,
        uat_root=kit.parent,
        model="fake",
        provider="fake",
        runner=runner,
        now=datetime(2026, 12, 2, 0, 0, second, tzinfo=UTC),
        **kwargs,
    )[1][0]


def _private_kit(tmp_path, name):
    import shutil

    source = REPO / "uat" / name
    kit = tmp_path / "fx" / name
    shutil.copytree(
        source, kit, ignore=shutil.ignore_patterns(".git", "runs", "__pycache__", "view", "assets")
    )
    return kit


@pytest.mark.parametrize("name", KITS)
def test_published_two_run_campaign_trace(tmp_path, name):
    kit = _private_kit(tmp_path, name)
    before = _hash(kit / "speckit")
    baseline = _CampaignRunner(name)
    result = _campaign_run(kit, baseline, 1)
    assert result.status == "passed" and result.release_verdict == "PASSED"
    original = Path(result.output_dir)
    assert _hash(original / "speckit") == before
    baseline_steps = [label.split("-", 1)[1] for label in baseline.labels()]
    scores = ["test", "score-acceptance", "score-build-report", "score-release"]
    assert baseline_steps == [
        "init",
        "speckit",
        "after-speckit-build-status",
        "after-speckit-target-status",
        "after-speckit-workspace-status",
        "initial-ready",
        "initial-build-1",
        "initial-ready",
        "initial-complete",
        "after-initial-build-build-status",
        "after-initial-build-target-status",
        "after-initial-build-workspace-status",
        *scores,
    ]
    campaign = _CampaignRunner(name)
    result = _campaign_run(kit, campaign, 2, original_run=original)
    assert result.status == "passed" and result.release_verdict == "PASSED"
    run = Path(result.output_dir)
    assert run != original
    assert (run / "original/result.json").read_bytes() == (original / "result.json").read_bytes()
    assert json.loads((run / "original_run.json").read_text())["source"] == str(original)
    target = run / "workspace/targets" / name
    assert json.loads((target / "SPECKIT.json").read_text())["root"] == str(run / "speckit")
    assert _hash(run / "speckit") != before
    assert _hash(original / "speckit") == _hash(kit / "speckit") == before
    phase = json.loads((kit / "uat.json").read_text())["refit_phases"][0]
    expected = []
    for i, step in enumerate(phase["steps"], 1):
        prefix = f"refit-R01-{i}"
        if step.get("build"):
            expected.extend([f"{prefix}-{s}" for s in ("ready", "build-1", "ready", "complete")])
            expected.extend([
                f"after-{prefix}-{s}-status" for s in ("build", "target", "workspace")
            ])
        elif "oracle" in step:
            expected.append(prefix + "-oracle")
        else:
            expected.append(prefix + "-drydock")
    assert [s.split("-", 1)[1] for s in campaign.labels()] == expected + scores
    for label, argv, cwd in campaign.calls:
        if label.endswith("-drydock"):
            assert argv[-2:] == ("refit", name)
        if label.endswith("-build-1"):
            assert "build" in argv and name in argv
        if label.endswith(("-oracle", "-test")):
            assert cwd == run / "build" / name
    assert (run / "index.html").is_file() and (run / "SHA256SUMS").is_file()


def test_campaign_rejects_wrong_receipt_and_recovers_from_a_passed_phase(tmp_path):
    kit = _private_kit(tmp_path, "WordCount_speckit")

    def runner(**kwargs):
        return _CampaignRunner(kit.name, **kwargs)

    original = Path(_campaign_run(kit, runner(), 1).output_dir)
    path = original / "result.json"
    saved = path.read_bytes()
    for override in (
        {"fixture": "Other"},
        {"run_id": "other"},
        {"acceptance_status": "FAIL"},
        {"environment": {}},
    ):
        path.write_text(json.dumps({**json.loads(saved), **override}))
        with pytest.raises(SpecificationError):
            _campaign_run(kit, runner(), 2, original_run=original)
    path.write_bytes(saved)
    assert not (kit / "runs/20261202.000002").exists()
    with pytest.raises(SpecificationError):
        _campaign_run(kit, runner(), 2, original_run=kit / "runs/missing")
    result = _campaign_run(kit, runner(fail_label="-test"), 2, original_run=original)
    assert result.acceptance_status == "FAIL"
    run = Path(result.output_dir)
    with pytest.raises(SpecificationError, match="Resume at test"):
        _campaign_run(kit, runner(), 3, start_stage="score", run=run.name)
    recovery = runner()
    result = _campaign_run(kit, recovery, 3, start_stage="test", run=run.name)
    assert result.status == "passed"
    assert [s.split("-", 1)[1] for s in recovery.labels()] == [
        "test",
        "score-acceptance",
        "score-build-report",
        "score-release",
    ]
    assert any(
        p.name.endswith("-test.stderr.log")
        for p in (run / "evidence/commands/superseded").rglob("*")
    )
    fail = runner(fail_label="refit-R01-1-oracle")
    result = _campaign_run(kit, fail, 4, original_run=original)
    assert result.status == "failed" and result.acceptance_status == "FAIL"
    assert not any("score" in label for label in fail.labels())
    with pytest.raises(SpecificationError, match="Incomplete Refit"):
        _campaign_run(kit, runner(), 5, start_stage="test", run=result.run_id)
    with pytest.raises(SpecificationError, match="--original-run"):
        _campaign_run(kit, runner(), 5, start_stage="refit", run=result.run_id)
    result = _campaign_run(kit, runner(write_release=False), 6, original_run=original)
    assert result.status != "passed" and not result.release_verdict
    (kit / "grader/baseline.py").write_text("# revised grader")
    with pytest.raises(SpecificationError, match="revision"):
        _campaign_run(kit, runner(), 7, original_run=original)


def test_campaign_degrades_when_kit_inputs_change_during_execution(tmp_path):
    kit = _private_kit(tmp_path, "CsvStat_speckit")

    class Editor(_CampaignRunner):
        def __call__(self, argv, cwd, env, output_dir, label):
            if label.endswith("-test"):
                (kit / "grader/cases.py").write_text("# edited mid-run\n", encoding="utf-8")
            return super().__call__(argv, cwd, env, output_dir, label)

    result = _campaign_run(kit, Editor(kit.name), 1)
    assert result.status != "passed"
    receipt = json.loads((Path(result.output_dir) / "result.json").read_text())
    assert receipt["execution_status"] == "ERROR"
    assert "kit inputs changed during execution" in json.dumps(receipt)


def test_a_bounded_step_replay_of_a_campaign_kit_is_not_a_campaign_shortfall(tmp_path):
    """A ``--to-step`` replay never reaches scoring; it must not read as a degraded campaign."""
    kit = _private_kit(tmp_path, "ReadingList_speckit")
    result = _campaign_run(kit, _CampaignRunner(kit.name), 1, to_step=2)
    receipt = json.loads((Path(result.output_dir) / "result.json").read_text())
    assert receipt["stopped_at_step"] == 2
    assert [c["label"] for c in receipt["commands"]] == ["01-init", "02-speckit"]
    assert not any("campaign requires" in item for item in receipt["degraded"])
