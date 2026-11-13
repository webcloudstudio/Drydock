"""Resolve the interpreter used to execute Target-owned Python acceptance."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from drydock.errors import SpecificationError


@dataclass(frozen=True)
class TargetEnvironment:
    interpreter: Path | None
    detail: str
    provisioning_result: str = "not requested"


def _venv_python(build_dir: Path) -> Path:
    windows = build_dir / ".venv" / "Scripts" / "python.exe"
    return windows if windows.is_file() else build_dir / ".venv" / "bin" / "python"


def resolve_target_environment(build_dir: Path) -> TargetEnvironment:
    """Return the best interpreter available for Target acceptance.

    A Target-owned environment is preferred. A new build does not necessarily own one yet, so
    acceptance otherwise uses the active interpreter that is already running Drydock. Strict
    acceptance still replaces ``PYTHONPATH`` and therefore does not inherit repository-local
    modules merely because Drydock can import them.
    """
    interpreter = _venv_python(build_dir)
    if interpreter.is_file():
        return TargetEnvironment(interpreter, "Target .venv selected")
    active = Path(sys.executable)
    if active.is_file():
        return TargetEnvironment(active, "Drydock active Python selected")
    fallback = shutil.which("python3")
    if fallback:
        return TargetEnvironment(Path(fallback), "non-project python3 selected")
    return TargetEnvironment(None, "no Target interpreter or system python3 is available")


def seed_python_project(build_dir: Path, name: str) -> Path | None:
    """Write a standalone ``pyproject.toml`` into a Python build that has none.

    Python Rigging requires uv, and ``uv init`` run inside another uv project registers the build
    as a member of that project's workspace. A build that already holds a ``pyproject.toml`` stays
    its own project: ``uv init`` refuses to run there, and ``uv lock`` writes the build's own
    ``uv.lock``. Returns the file written, or ``None`` when one already exists.
    """
    path = build_dir / "pyproject.toml"
    if path.exists():
        return None
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "target"
    path.write_text(
        f'[project]\nname = "{slug}"\nversion = "0.1.0"\nrequires-python = ">=3.11"\n'
        "dependencies = []\n",
        encoding="utf-8",
        newline="\n",
    )
    return path


def provision_uv_environment(build_dir: Path) -> TargetEnvironment:
    """Validate the lock and provision the Target `.venv` through its uv workflow."""
    if not (build_dir / "pyproject.toml").is_file() or not (build_dir / "uv.lock").is_file():
        return TargetEnvironment(
            None, f"pyproject.toml and uv.lock are required in {build_dir}", "not provisioned"
        )
    uv = shutil.which("uv")
    if uv is None:
        return TargetEnvironment(None, "uv executable is unavailable", "not provisioned")
    environment = {**os.environ, "UV_PROJECT_ENVIRONMENT": str(build_dir.resolve() / ".venv")}
    environment.pop("VIRTUAL_ENV", None)
    completed = subprocess.run(
        [uv, "sync", "--locked"],
        cwd=build_dir,
        env=environment,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=900,
        check=False,
    )
    if completed.returncode != 0:
        detail = completed.stderr.strip() or completed.stdout.strip() or "uv sync failed"
        return TargetEnvironment(None, detail, "uv sync --locked failed")
    from drydock.acceptance_requirements import invalidate_target_environment_inventory

    invalidate_target_environment_inventory()
    resolved = resolve_target_environment(build_dir)
    return TargetEnvironment(
        resolved.interpreter,
        resolved.detail,
        "uv sync --locked succeeded",
    )


_DEPENDENCY_INPUTS = ("pyproject.toml", "uv.lock")


def _same_inputs(left: Path, right: Path) -> bool:
    return all(
        (left / name).is_file()
        and (right / name).is_file()
        and (left / name).read_bytes() == (right / name).read_bytes()
        for name in _DEPENDENCY_INPUTS
    )


def _has_editable_install(venv: Path) -> bool:
    """An editable install points at its owner's source, so sharing it would test that source."""
    for record in venv.glob("lib*/python*/site-packages/*.dist-info/direct_url.json"):
        if '"editable": true' in record.read_text(encoding="utf-8", errors="replace"):
            return True
    for record in venv.glob("Lib/site-packages/*.dist-info/direct_url.json"):
        if '"editable": true' in record.read_text(encoding="utf-8", errors="replace"):
            return True
    return False


def _shared_link(build_dir: Path) -> bool:
    """`.venv` is a symlink to another directory's real `.venv`, as sharing creates."""
    link = build_dir / ".venv"
    if not link.is_symlink():
        return False
    resolved = link.resolve()
    return (
        resolved.name == ".venv"
        and resolved.is_dir()
        and resolved.parent != build_dir.resolve()
        and not (resolved.parent / ".venv").is_symlink()
    )


def _shared_environment(build_dir: Path) -> bool:
    """A shared `.venv` whose owner locks the same dependencies, so it is current."""
    return _shared_link(build_dir) and _same_inputs(
        build_dir, (build_dir / ".venv").resolve().parent
    )


def share_python_environment(candidate: Path, application: Path) -> bool:
    """Link ``candidate/.venv`` to the application's when both lock identical dependencies.

    A candidate is a private copy of the application; rebuilding and deleting an identical
    environment for every Refit step costs minutes on a WSL ``/mnt/c`` Target. The application
    environment must be a real directory with a usable interpreter and no editable install.
    Returns ``False`` when the candidate must synchronize its own environment instead.
    """
    venv = application / ".venv"
    target = candidate / ".venv"
    if (
        venv.is_symlink()
        or not venv.is_dir()
        or not _venv_python(application).is_file()
        or not _same_inputs(candidate, application)
        or _has_editable_install(venv)
        or (candidate / "venv").exists()
        or target.exists()
        or target.is_symlink()
    ):
        return False
    target.symlink_to(venv.resolve(), target_is_directory=True)
    return True


def locked_python_environment(build_dir: Path, *, required: bool = False) -> bool:
    """Require reproducible dependency inputs when a private Python environment is used."""
    for name in (".venv", "venv"):
        if name == ".venv" and _shared_environment(build_dir):
            continue
        if (build_dir / name).is_symlink():
            raise SpecificationError(f"Dependency environment must be application-owned: {name}")
    required = required or any((build_dir / name).exists() for name in (".venv", "venv"))
    locked = (build_dir / "uv.lock").is_file()
    if not locked and not required:
        return False  # A new foundation or non-Python Target has no environment yet.
    if not locked or not (build_dir / "pyproject.toml").is_file():
        raise SpecificationError(
            "Dependency environment requires pyproject.toml and uv.lock; "
            "record dependencies before building"
        )
    return True


def synchronize_python_environment(build_dir: Path, *, required: bool = False) -> bool:
    """Rebuild disposable tool state at its own path from the validated lockfile.

    A shared environment whose inputs still match is current; never sync through the link,
    which would write the owner's environment. A link whose inputs diverged is replaced by an
    environment of the directory's own.
    """
    if _shared_environment(build_dir):
        return True
    link = build_dir / ".venv"
    if link.is_symlink() and _shared_link(build_dir):
        link.unlink()
        required = True
    if not locked_python_environment(build_dir, required=required):
        return False
    try:
        result = provision_uv_environment(build_dir)
    except (OSError, subprocess.SubprocessError) as exc:
        raise SpecificationError(f"Dependency environment synchronization failed: {exc}") from exc
    if result.interpreter != _venv_python(build_dir) or not _venv_python(build_dir).is_file():
        raise SpecificationError(f"Dependency environment synchronization failed: {result.detail}")
    return True
