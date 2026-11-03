"""Dependency environments are rebuilt from owned inputs, never copied or relocated."""

import json
import sys

import pytest
from test_refit_build import Crash, setup

from drydock import build_git, target_environment
from drydock.build_plan import parse_build_plan
from drydock.errors import SpecificationError
from drydock.refit_build import BuildPublication, files, passing_states


@pytest.fixture
def sync_environment(monkeypatch):
    calls = []

    def sync(root):
        calls.append(root)
        env = root / ".venv"
        (env / "bin").mkdir(parents=True, exist_ok=True)
        python = env / "bin/python"
        if not python.exists():
            python.symlink_to(sys.executable)
        (env / "installed").write_text((root / "uv.lock").read_text())
        return target_environment.TargetEnvironment(python, "fixture sync", "succeeded")

    monkeypatch.setattr(target_environment, "provision_uv_environment", sync)
    return calls


def project(root, version="one"):
    root.mkdir(parents=True, exist_ok=True)
    (root / "pyproject.toml").write_text('[project]\nname="demo"\nversion="0.1.0"\n')
    (root / "uv.lock").write_text(version)


def ready(publication, version="one"):
    publication.begin(parse_build_plan(publication.target / "MANIFEST.md").blocks)
    project(publication.candidate, version)
    (publication.candidate / "product.py").write_text("def value(): return 1\n")
    build_git.checkpoint(publication.candidate, "Passing candidate")
    # Exercise publication independently of the acceptance adapter, covered by connected tests.
    publication.measured_files = files(publication.candidate)


def test_successive_blocks_rebuild_environments_without_copying(tmp_path, sync_environment):
    target, app = setup(tmp_path)
    project(app)
    (app / ".venv").mkdir()
    (app / ".venv/operator-local").write_text("must not enter candidate")
    publication = BuildPublication(target, app)
    assert not (publication.candidate / ".venv/operator-local").exists()
    assert (publication.candidate / ".venv/installed").read_text() == "one"
    for version in ("one", "one", "two", "three"):
        ready(publication, version)
        assert not (publication.snapshot / ".venv").exists()
        publication.publish()
        assert (app / ".venv/installed").read_text() == version
        assert not publication.journal_path.exists()
    assert not (publication.directory / "resources").exists()
    assert (app / ".venv/operator-local").read_text() == "must not enter candidate"
    assert app in sync_environment


def test_failed_attempt_rebuilds_the_restored_candidate_only(tmp_path, sync_environment):
    target, app = setup(tmp_path)
    project(app)
    publication = BuildPublication(target, app)
    publication.begin(parse_build_plan(target / "MANIFEST.md").blocks)
    project(publication.candidate, "broken")
    (publication.candidate / ".venv/installed").write_text("broken")
    (publication.candidate / ".venv/leaked").write_text("discard")
    build_git.checkpoint(publication.candidate, "Failed candidate")
    publication.restore_attempt()
    assert (publication.candidate / "uv.lock").read_text() == "one"
    assert (publication.candidate / ".venv/installed").read_text() == "one"
    assert not (publication.candidate / ".venv/leaked").exists()
    assert not (app / ".venv").exists()


@pytest.mark.parametrize("phase", ["prepared", "files", "environment", "application", "complete"])
def test_environment_publication_recovers_without_relocation(tmp_path, sync_environment, phase):
    target, app = setup(tmp_path)
    publication = BuildPublication(target, app)
    ready(publication)
    publication.failpoint = lambda point: (_ for _ in ()).throw(Crash()) if point == phase else None
    with pytest.raises(Crash):
        publication.publish()
    if phase != "complete":
        assert passing_states(target)[0]["last_passing_commit"] is None
    recovered = BuildPublication(target, app)
    assert (app / ".venv/installed").read_text() == "one"
    assert recovered.state["last_passing_commit"] == build_git.head(app)
    assert not recovered.journal_path.exists()


def test_sync_failure_keeps_journal_and_does_not_advance_passing_state(
    tmp_path, sync_environment, monkeypatch
):
    target, app = setup(tmp_path)
    publication = BuildPublication(target, app)
    ready(publication)
    sync = target_environment.provision_uv_environment

    def failed(root):
        if root == app:
            return target_environment.TargetEnvironment(None, "offline", "failed")
        return sync(root)

    monkeypatch.setattr(target_environment, "provision_uv_environment", failed)
    with pytest.raises(SpecificationError, match="offline"):
        publication.publish()
    assert publication.journal_path.exists()
    assert passing_states(target)[0]["last_passing_commit"] is None
    monkeypatch.setattr(target_environment, "provision_uv_environment", sync)
    recovered = BuildPublication(target, app)
    assert recovered.state["last_passing_commit"] is not None
    assert not recovered.journal_path.exists()


@pytest.mark.parametrize("phase", ["prepared", "files", "environment"])
def test_recovery_refuses_concurrent_environment_changes(tmp_path, sync_environment, phase):
    target, app = setup(tmp_path)
    project(app)
    publication = BuildPublication(target, app)
    ready(publication)
    publication.failpoint = lambda point: (_ for _ in ()).throw(Crash()) if point == phase else None
    with pytest.raises(Crash):
        publication.publish()
    (app / ".venv").mkdir(exist_ok=True)
    (app / ".venv/operator").write_text("preserve")
    with pytest.raises(SpecificationError, match="environment.*changed"):
        BuildPublication(target, app)
    assert (app / ".venv/operator").read_text() == "preserve"
    assert passing_states(target)[0]["last_passing_commit"] is None


def test_environment_without_lock_cannot_be_published(tmp_path, sync_environment):
    target, app = setup(tmp_path)
    publication = BuildPublication(target, app)
    ready(publication)
    (publication.candidate / "uv.lock").unlink()
    (publication.candidate / ".venv").mkdir()
    build_git.checkpoint(publication.candidate, "Unlocked candidate")
    publication.measured_files = files(publication.candidate)
    with pytest.raises(SpecificationError, match="uv.lock"):
        publication.publish()
    assert not (app / ".venv").exists()
    assert passing_states(target)[0]["last_passing_commit"] is None


def test_journal_records_environment_recipe_not_staged_directories(tmp_path, sync_environment):
    target, app = setup(tmp_path)
    publication = BuildPublication(target, app)
    ready(publication)
    publication.failpoint = lambda phase: (_ for _ in ()).throw(Crash())
    with pytest.raises(Crash):
        publication.publish()
    journal = json.loads(publication.journal_path.read_text())
    assert journal["environment_sync"] is True
    assert journal["resources"] == {".venv": None, "venv": None}
    assert "staged" not in json.dumps(journal)
