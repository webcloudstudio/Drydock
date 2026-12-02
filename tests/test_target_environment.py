"""Target build environment: a Python build is its own uv project."""

import os
import shutil
import subprocess
import sys
import tomllib

import pytest

from drydock.errors import SpecificationError
from drydock.target_environment import (
    locked_python_environment,
    seed_python_project,
    synchronize_python_environment,
)


def test_a_python_build_is_seeded_with_a_standalone_project(tmp_path):
    written = seed_python_project(tmp_path, "FxRates")

    assert written == tmp_path / "pyproject.toml"
    project = tomllib.loads(written.read_text(encoding="utf-8"))["project"]
    assert project == {
        "name": "fxrates",
        "version": "0.1.0",
        "requires-python": ">=3.11",
        "dependencies": [],
    }
    assert "tool" not in tomllib.loads(written.read_text(encoding="utf-8"))


def test_an_existing_project_is_never_overwritten(tmp_path):
    (tmp_path / "pyproject.toml").write_text("[project]\nname = 'mine'\n", encoding="utf-8")

    assert seed_python_project(tmp_path, "FxRates") is None
    assert (tmp_path / "pyproject.toml").read_text(encoding="utf-8") == "[project]\nname = 'mine'\n"


def test_a_target_name_becomes_a_valid_project_name(tmp_path):
    seed_python_project(tmp_path, "Drydock Stats_2")

    text = (tmp_path / "pyproject.toml").read_text(encoding="utf-8")
    assert tomllib.loads(text)["project"]["name"] == "drydock-stats-2"


def test_unlocked_environment_and_external_symlink_are_refused(tmp_path):
    seed_python_project(tmp_path, "Demo")
    assert not locked_python_environment(tmp_path)
    (tmp_path / ".venv").mkdir()
    with pytest.raises(SpecificationError, match="uv.lock"):
        synchronize_python_environment(tmp_path)
    (tmp_path / ".venv").rmdir()
    (tmp_path / ".venv").symlink_to(tmp_path.parent, target_is_directory=True)
    with pytest.raises(SpecificationError, match="application-owned"):
        synchronize_python_environment(tmp_path)


def test_success_without_an_owned_interpreter_does_not_fall_back(tmp_path, monkeypatch):
    from drydock import target_environment

    seed_python_project(tmp_path, "Demo")
    (tmp_path / "uv.lock").touch()
    monkeypatch.setattr(
        target_environment,
        "provision_uv_environment",
        lambda root: target_environment.TargetEnvironment(sys.executable, "no local interpreter"),
    )
    with pytest.raises(SpecificationError, match="no local interpreter"):
        synchronize_python_environment(tmp_path)


def test_uv_sync_uses_the_owned_environment_despite_parent_activation(tmp_path, monkeypatch):
    from drydock import target_environment

    seed_python_project(tmp_path, "Demo")
    (tmp_path / "uv.lock").touch()
    interpreter = tmp_path / ".venv/bin/python"
    interpreter.parent.mkdir(parents=True)
    interpreter.touch()
    monkeypatch.setenv("VIRTUAL_ENV", "/operator/environment")
    monkeypatch.setenv("UV_PROJECT_ENVIRONMENT", "/operator/environment")
    monkeypatch.setattr(target_environment.shutil, "which", lambda name: "/uv")

    def sync(argv, **kwargs):
        assert argv == ["/uv", "sync", "--locked"]
        assert kwargs["cwd"] == tmp_path
        assert kwargs["env"]["UV_PROJECT_ENVIRONMENT"] == str(tmp_path / ".venv")
        assert "VIRTUAL_ENV" not in kwargs["env"]
        return subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr(target_environment.subprocess, "run", sync)
    assert synchronize_python_environment(tmp_path)
    assert os.environ["VIRTUAL_ENV"] == "/operator/environment"
    assert os.environ["UV_PROJECT_ENVIRONMENT"] == "/operator/environment"


def test_real_uv_creates_independent_path_correct_environments_offline(tmp_path, monkeypatch):
    uv = shutil.which("uv")
    if not uv:
        pytest.skip("uv is unavailable")
    monkeypatch.setenv("UV_OFFLINE", "1")
    monkeypatch.setenv("UV_PYTHON_DOWNLOADS", "never")
    monkeypatch.setenv("UV_PYTHON", sys.executable)
    monkeypatch.setenv("UV_CACHE_DIR", str(tmp_path / "cache"))
    roots = [tmp_path / "candidate", tmp_path / "application"]
    for root in roots:
        root.mkdir()
        seed_python_project(root, "Demo")
        subprocess.run([uv, "lock", "--offline"], cwd=root, check=True, capture_output=True)
        assert synchronize_python_environment(root)
        completed = subprocess.run(
            [str(root / ".venv/bin/python"), "-c", "import sys; print(sys.prefix)"],
            check=True,
            capture_output=True,
            text=True,
        )
        assert completed.stdout.strip() == str(root / ".venv")
    (roots[0] / ".venv/private-marker").touch()
    assert synchronize_python_environment(roots[1])
    assert not (roots[1] / ".venv/private-marker").exists()


def test_provision_failure_names_the_build_directory(tmp_path):
    from drydock.target_environment import provision_uv_environment

    result = provision_uv_environment(tmp_path)

    assert result.interpreter is None
    assert str(tmp_path) in result.detail


def _locked_pair(tmp_path):
    from drydock import target_environment

    application, candidate = tmp_path / "application", tmp_path / "candidate"
    for root in (application, candidate):
        root.mkdir()
        seed_python_project(root, "Demo")
        (root / "uv.lock").write_text("lock-1\n", encoding="utf-8")
    interpreter = application / ".venv/bin/python"
    interpreter.parent.mkdir(parents=True)
    interpreter.touch()
    return target_environment, application, candidate


def test_a_candidate_shares_the_application_environment_without_uv(tmp_path, monkeypatch):
    """FxRates_RefitTest: each Refit step rebuilt and deleted an identical `.venv` on /mnt/c."""
    from drydock.target_environment import share_python_environment

    target_environment, application, candidate = _locked_pair(tmp_path)
    monkeypatch.setattr(
        target_environment.subprocess, "run", lambda *a, **k: pytest.fail("uv sync ran")
    )

    assert share_python_environment(candidate, application)
    assert (candidate / ".venv").resolve() == (application / ".venv").resolve()
    assert locked_python_environment(candidate)
    assert synchronize_python_environment(candidate)  # current: never syncs through the link


def test_diverged_inputs_replace_the_link_with_an_own_environment(tmp_path, monkeypatch):
    from drydock.target_environment import share_python_environment

    target_environment, application, candidate = _locked_pair(tmp_path)
    assert share_python_environment(candidate, application)
    (candidate / "uv.lock").write_text("lock-2\n", encoding="utf-8")
    monkeypatch.setattr(target_environment.shutil, "which", lambda name: "/uv")

    def sync(argv, **kwargs):
        assert not (candidate / ".venv").is_symlink()
        (candidate / ".venv/bin").mkdir(parents=True)
        (candidate / ".venv/bin/python").touch()
        return subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr(target_environment.subprocess, "run", sync)
    assert synchronize_python_environment(candidate)
    assert not (candidate / ".venv").is_symlink()
    assert (application / ".venv/bin/python").is_file()


@pytest.mark.parametrize("case", ["inputs", "editable", "missing"])
def test_environment_is_not_shared_when_it_would_be_wrong(tmp_path, case):
    from drydock.target_environment import share_python_environment

    _, application, candidate = _locked_pair(tmp_path)
    if case == "inputs":
        (candidate / "uv.lock").write_text("lock-2\n", encoding="utf-8")
    elif case == "editable":
        record = application / ".venv/lib/python3.12/site-packages/demo-0.1.dist-info"
        record.mkdir(parents=True)
        (record / "direct_url.json").write_text(
            '{"url": "file:///app", "dir_info": {"editable": true}}', encoding="utf-8"
        )
    else:
        (application / ".venv/bin/python").unlink()

    assert not share_python_environment(candidate, application)
    assert not (candidate / ".venv").exists()
