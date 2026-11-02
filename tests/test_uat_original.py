from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from drydock.errors import SpecificationError
from drydock.uat import CommandResult, run_uat
from drydock.uat_original import copy_original_run


def original(tmp_path):
    run = tmp_path / "Base/runs/20261026.202600"
    target = run / "workspace/targets/Demo"
    target.mkdir(parents=True)
    (target / "MANIFEST.md").write_text("# Manifest\n")
    (target / "METADATA.md").write_text(f"build_dir: {run}/build/Demo\n")
    app = run / "build/Demo"
    app.mkdir(parents=True)
    (app / "program.py").write_text("print('original')\n")
    (app / "database.db").write_bytes(b"SQLite\x00" + str(run).encode())
    (app / "internal").symlink_to(app / "program.py")
    (run / "result.json").write_text(
        json.dumps({
            "target": "Demo",
            "status": "passed",
            "execution_status": "PASS",
            "acceptance_status": "PASS",
            "commands": [],
            "build_passes": 99,
        })
    )
    (run / "workspace/logs").mkdir()
    (run / "workspace/logs/llm.jsonl").write_text('{"original":true}\n')
    (run / "evidence/commands").mkdir(parents=True)
    (run / "evidence/commands/old.log").write_text(str(run))
    return run


def digests(root):
    return {
        str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in root.rglob("*")
        if p.is_file() and not p.is_symlink()
    }


def test_copy_preserves_source_and_name_relocates_active_paths_archives_evidence(tmp_path):
    source = original(tmp_path)
    before = digests(source)
    copied = copy_original_run(source, tmp_path / "Refit", "Demo")
    assert copied.name == source.name
    assert digests(source) == before
    assert str(copied) in (copied / "workspace/targets/Demo/METADATA.md").read_text()
    assert (copied / "build/Demo/internal").resolve() == copied / "build/Demo/program.py"
    assert (copied / "build/Demo/database.db").read_bytes() == (
        source / "build/Demo/database.db"
    ).read_bytes()
    assert (copied / "original/evidence/commands/old.log").read_text() == str(source)
    assert not (copied / "result.json").exists()
    assert not (copied / "workspace/logs/llm.jsonl").exists()
    assert json.loads((copied / "original_run.json").read_text())["source"] == str(source)
    (copied / "build/Demo/program.py").write_text("changed")
    assert digests(source) == before


def test_existing_destination_is_never_overwritten(tmp_path):
    source = original(tmp_path)
    copy_original_run(source, tmp_path / "Refit", "Demo")
    with pytest.raises(SpecificationError, match="already exists"):
        copy_original_run(source, tmp_path / "Refit", "Demo")


def test_copy_keeps_standalone_git_history_and_source_head(tmp_path):
    source = original(tmp_path)
    app = source / "build/Demo"

    def git(root, *args):
        return subprocess.run(
            [
                "git",
                "-c",
                "user.name=Test",
                "-c",
                "user.email=test@example.invalid",
                "-c",
                "commit.gpgsign=false",
                "-c",
                "core.hooksPath=/dev/null",
                *args,
            ],
            cwd=root,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

    git(app, "init", "-q")
    git(app, "add", "program.py")
    git(app, "commit", "-qm", "Baseline")
    initial_head = git(app, "rev-parse", "HEAD")
    copied = copy_original_run(source, tmp_path / "Refit", "Demo")
    new_app = copied / "build/Demo"
    assert git(new_app, "rev-parse", "HEAD") == initial_head
    (new_app / "program.py").write_text("changed\n")
    git(new_app, "add", "program.py")
    git(new_app, "commit", "-qm", "Independent change")
    assert git(app, "rev-parse", "HEAD") == initial_head
    assert git(new_app, "rev-parse", "HEAD") != initial_head


@pytest.mark.parametrize(
    "change",
    [
        {"target": "Other"},
        {"status": "failed"},
        {"execution_status": "ERROR"},
        {"acceptance_status": "FAIL"},
    ],
)
def test_invalid_baseline_is_rejected_before_copy(tmp_path, change):
    source = original(tmp_path)
    path = source / "result.json"
    path.write_text(json.dumps({**json.loads(path.read_text()), **change}))
    with pytest.raises(SpecificationError):
        copy_original_run(source, tmp_path / "Refit", "Demo")
    assert not (tmp_path / "Refit").exists()


@pytest.mark.parametrize(
    "kind",
    [
        "external_git",
        "source_kit_link",
        "missing_manifest",
        "pending_publication",
        "pending_candidate",
        "parked_git",
    ],
)
def test_unsafe_or_incomplete_baseline_is_rejected(tmp_path, kind):
    source = original(tmp_path)
    if kind == "external_git":
        (source / "build/Demo/.git").write_text("gitdir: /elsewhere\n")
    elif kind == "source_kit_link":
        (source / "build/Demo/shared").symlink_to(source.parent.parent / "inputs")
    elif kind.startswith("pending_"):
        store = source / "build/Demo/.git"
        store.mkdir()
        name = (
            "drydock-publication.json"
            if kind == "pending_publication"
            else "drydock-active-candidate.json"
        )
        (store / name).write_text("{}\n")
    elif kind == "parked_git":
        (source / "build/Demo/.git-run-parked").mkdir()
    else:
        (source / "workspace/targets/Demo/MANIFEST.md").unlink()
    with pytest.raises(SpecificationError):
        copy_original_run(source, tmp_path / "Refit", "Demo")
    assert not (tmp_path / "Refit").exists()


def kit(tmp_path):
    root = tmp_path / "kits/Refit"
    root.mkdir(parents=True)
    (root / "source.md").write_text("# input\n")
    (root / "uat.json").write_text(
        json.dumps({
            "target": "Demo",
            "requires_original_run": True,
            "sources": ["source.md"],
            "acceptance": {"full": ["sh", "full.sh"]},
            "refit_phases": [{"id": "F1", "steps": [{"drydock": ["refit", "{target}"]}]}],
        })
    )
    return root


def test_original_run_enters_refit_with_fresh_command_history_and_isolated_environment(tmp_path):
    source = original(tmp_path)
    fixture = kit(tmp_path)
    seen = []

    def runner(argv, cwd, env, output_dir, label):
        seen.append((argv, cwd, env, label))
        output_dir.mkdir(parents=True, exist_ok=True)
        out = output_dir / f"{label}.out"
        err = output_dir / f"{label}.err"
        out.write_text("")
        err.write_text("")
        return CommandResult(tuple(argv), 0, 0, str(out), str(err), label, str(cwd))

    run_id, results = run_uat(
        tmp_path,
        selected="Refit",
        uat_root=fixture.parent,
        original_run=source,
        model="fake",
        provider="codex",
        runner=runner,
    )
    assert run_id == source.name
    assert seen[0][0][3:] == ("refit", "Demo")
    assert seen[0][3].startswith("01-refit-F1")
    assert all("init" not in item[0][3:] for item in seen)
    assert all(
        item[2]["DRYDOCK_WORKSPACE"] == str(fixture / "runs" / run_id / "workspace")
        for item in seen
    )
    assert results[0].build_passes == 0
    assert results[0].environment["original_run"] == str(source)
    assert results[0].usage["calls"] == 0


def test_declared_bootstrap_build_is_counted_without_old_build_passes(tmp_path):
    source = original(tmp_path)
    fixture = kit(tmp_path)
    config_path = fixture / "uat.json"
    config = json.loads(config_path.read_text())
    config["refit_phases"][0]["steps"].append({"drydock": ["build", "{target}"]})
    config_path.write_text(json.dumps(config))

    def runner(argv, cwd, env, output_dir, label):
        output_dir.mkdir(parents=True, exist_ok=True)
        out = output_dir / f"{label}.out"
        err = output_dir / f"{label}.err"
        out.write_text("")
        err.write_text("")
        return CommandResult(tuple(argv), 0, 0, str(out), str(err), label, str(cwd))

    _, results = run_uat(
        tmp_path,
        selected="Refit",
        uat_root=fixture.parent,
        original_run=source,
        model="fake",
        provider="codex",
        runner=runner,
    )
    assert results[0].build_passes == 1


@pytest.mark.parametrize(
    "kwargs", [{}, {"selected": None}, {"start_stage": "refit"}, {"to_step": 1}]
)
def test_required_baseline_and_incompatible_options_are_rejected(tmp_path, kwargs):
    source = original(tmp_path)
    fixture = kit(tmp_path)
    options = dict(selected="Refit", uat_root=fixture.parent, model="fake", provider="codex")
    if kwargs:
        options["original_run"] = source
    options.update(kwargs)
    with pytest.raises(SpecificationError):
        run_uat(tmp_path, **options)
    assert not (fixture / "runs").exists()


def test_fresh_sweep_skips_kits_requiring_a_copied_baseline(tmp_path, monkeypatch):
    fixture = kit(tmp_path)
    fresh = fixture.parent / "Fresh"
    fresh.mkdir()
    (fresh / "source.md").write_text("# input\n")
    config = json.loads((fixture / "uat.json").read_text())
    config["requires_original_run"] = False
    (fresh / "uat.json").write_text(json.dumps(config))
    seen = []

    def run(fixture, case_root, **kwargs):
        seen.append(fixture.name)
        return SimpleNamespace(status="passed")

    monkeypatch.setattr("drydock.uat.run_fixture", run)
    run_uat(tmp_path, selected=None, uat_root=fixture.parent, model="fake", provider="codex")
    assert seen == ["Fresh"]
    assert not (fixture / "runs").exists()


@pytest.mark.parametrize("flag", ["--original-run", "--original_run"])
def test_cli_parses_original_run_without_executing_uat(flag):
    from drydock.cli import _build_parser

    args = _build_parser().parse_args(["uat", "Refit", flag, "/tmp/baseline"])
    assert args.original_run == Path("/tmp/baseline")
