"""Repository ownership and checkpoints for independent UAT kits."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from collections.abc import Generator, Sequence
from contextlib import contextmanager
from pathlib import Path

from drydock.errors import SpecificationError

_TIMEOUT = 60
# Staging and committing a finished run's tree over a WSL ``/mnt/c`` mount takes minutes; a
# 60-second limit killed ``git add`` mid-write and left ``index.lock`` behind (FxRates_RefitTest
# 20261105.034406, 2026-11-13).
_STAGE_TIMEOUT = 1800
PARKED_STORE = ".git-run-parked"
_LOCK_RETRIES = 3
_LOCK_PATTERN = re.compile(r"Unable to create '([^']+\.lock)'")


def _clear_lock(kit_root: Path, output: str) -> bool:
    """Delete the lock a failed git invocation named, and report whether one was removed.

    Ed (2026-11-22): a kit checkpoint never fails on a Git lock. Only Drydock writes a kit
    repository, so a lock that blocks the checkpoint is stale and is removed.
    """
    match = _LOCK_PATTERN.search(output)
    if not match:
        return False
    lock = Path(match.group(1))
    if not lock.is_absolute():
        lock = kit_root / lock
    try:
        lock.unlink()
    except OSError:
        return False
    print(f"UAT kit - cleared stale git lock {lock}", flush=True)
    return True


def _run(kit_root: Path, *args: str, timeout: int = _TIMEOUT) -> tuple[int, str]:
    code, output = _invoke(kit_root, *args, timeout=timeout)
    for _ in range(_LOCK_RETRIES):
        if code == 0 or not _clear_lock(kit_root, output):
            break
        code, output = _invoke(kit_root, *args, timeout=timeout)
    return code, output


def _invoke(kit_root: Path, *args: str, timeout: int) -> tuple[int, str]:
    lock = kit_root / ".git" / "index.lock"
    held = lock.exists()
    try:
        completed = subprocess.run(
            ["git", *args],
            cwd=kit_root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        # A killed git leaves its own lock; a pre-existing one is cleared on retry by ``_run``.
        if not held:
            lock.unlink(missing_ok=True)
        return 1, str(exc)
    except (OSError, subprocess.SubprocessError) as exc:
        return 1, str(exc)
    output = completed.stdout if completed.stdout.strip() else completed.stderr
    return completed.returncode, output.strip()


def ensure_kit_repository(kit_root: Path) -> bool:
    """Initialize the directly owned ``uat/<Kit>`` repository when absent."""
    if (kit_root / ".git").is_dir():
        return False
    code, output = _run(kit_root, "init", "-q")
    if code != 0 or not (kit_root / ".git").is_dir():
        raise SpecificationError(
            f"Cannot initialize UAT kit repository {kit_root}: {output or 'git failed'}"
        )
    return True


def _run_stores(kit_root: Path, name: str) -> list[Path]:
    """Find control stores named ``name`` below ``runs/`` without descending into any store."""
    found: list[Path] = []
    for directory, subdirectories, files in os.walk(kit_root / "runs"):
        if name in subdirectories or name in files:
            found.append(Path(directory) / name)
        subdirectories[:] = [item for item in subdirectories if item not in {".git", PARKED_STORE}]
    return found


def _restore_run_stores(kit_root: Path) -> None:
    for parked in _run_stores(kit_root, PARKED_STORE):
        parked.rename(parked.with_name(".git"))


@contextmanager
def _parked_run_stores(kit_root: Path) -> Generator[None, None, None]:
    """Hide run repositories from the kit's Git while staging, then put them back untouched.

    Git records a directory holding ``.git`` as an opaque gitlink, so the kit commit would not
    contain the run's files. Renaming keeps each run's history and lets the kit hash its files.
    """
    _restore_run_stores(kit_root)  # An interrupted checkpoint left these parked.
    exclude = kit_root / ".git" / "info" / "exclude"
    exclude.parent.mkdir(parents=True, exist_ok=True)
    existing = exclude.read_text(encoding="utf-8") if exclude.is_file() else ""
    if f"{PARKED_STORE}/" not in existing.splitlines():
        exclude.write_text(f"{existing}{PARKED_STORE}/\n{PARKED_STORE}\n", encoding="utf-8")
    for store in _run_stores(kit_root, ".git"):
        store.rename(store.with_name(PARKED_STORE))
    try:
        yield
    finally:
        _restore_run_stores(kit_root)


def _remove_run_gitlinks(kit_root: Path) -> None:
    """Clear stale embedded-repository index entries so their files can replace them."""
    code, output = _run(kit_root, "ls-files", "--stage", "runs/")
    if code != 0:
        raise SpecificationError(
            f"Cannot inspect UAT kit index {kit_root}: {output or 'git failed'}"
        )
    for line in output.splitlines():
        fields = line.split(maxsplit=3)
        if len(fields) != 4 or fields[0] != "160000":
            continue
        path = fields[3]
        code, detail = _run(kit_root, "rm", "--cached", "--force", "--", path)
        if code != 0:
            raise SpecificationError(
                f"Cannot remove UAT run gitlink {kit_root / path}: {detail or 'git failed'}"
            )


def checkpoint_kit_repository(kit_root: Path, message: str = "Complete drydock uat") -> str | None:
    """Stage the whole kit with each run's files, keep run repositories, and commit."""
    ensure_kit_repository(kit_root)
    _remove_run_gitlinks(kit_root)
    with _parked_run_stores(kit_root):
        code, output = _run(kit_root, "add", "--all", timeout=_STAGE_TIMEOUT)
    if code != 0:
        raise SpecificationError(f"Cannot stage UAT kit {kit_root}: {output or 'git failed'}")
    code, output = _run(kit_root, "diff", "--cached", "--quiet")
    if code == 0:
        return None
    if code != 1:
        raise SpecificationError(f"Cannot inspect UAT kit {kit_root}: {output or 'git failed'}")
    code, output = _run(kit_root, "commit", "--no-verify", "-m", message, timeout=_STAGE_TIMEOUT)
    if code != 0:
        raise SpecificationError(f"Cannot commit UAT kit {kit_root}: {output or 'git failed'}")
    code, output = _run(kit_root, "rev-parse", "--short", "HEAD")
    if code != 0 or not output:
        raise SpecificationError(f"Cannot resolve UAT kit commit for {kit_root}")
    return output


def ensure_kit_repositories(kit_roots: Sequence[Path]) -> None:
    for kit_root in kit_roots:
        try:
            ensure_kit_repository(kit_root)
        except (OSError, SpecificationError):
            pass  # Git ownership is best effort; the UAT result governs the exit status.


def checkpoint_kit_repositories(kit_roots: Sequence[Path]) -> None:
    for kit_root in kit_roots:
        try:
            checkpoint_kit_repository(kit_root)
        except (OSError, SpecificationError) as exc:
            # A failed checkpoint must not replace the UAT result, but the run's evidence is then
            # uncommitted, which the operator has to know.
            print(f"WARNING: UAT kit not committed: {exc}", file=sys.stderr, flush=True)
