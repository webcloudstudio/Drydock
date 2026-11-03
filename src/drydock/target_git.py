"""Target repository process contract.

Every git invocation against a Target Workspace goes through this module. Keeping process
execution in its own contract lets the lineage, refit, and import capabilities stay testable
without shelling out, and gives one place to enforce the rules a Target repository must obey:

- Every initialized Target is its own repository. Existing Targets are upgraded before command
  execution so refit and lineage operations always have a local history to inspect.
- Failures are reported as ``None`` or an empty result, never as ``CalledProcessError`` escaping
  into a command. A missing or broken git installation must not abort an import.
- Drydock never pushes. Amending the tip commit is therefore safe: the commit being rewritten is
  local and unpublished by construction.
"""

from __future__ import annotations

import hashlib
import re
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from drydock.errors import SpecificationError

_TIMEOUT = 30
_LOCK_RETRIES = 3

_LOCK_PATTERN = re.compile(r"Unable to create '([^']+\.lock)'")


@dataclass(frozen=True)
class SourceVersion:
    """One recorded version of a source file in the Target repository."""

    commit: str
    date: str
    subject: str


def is_repo(target_dir: Path) -> bool:
    return (target_dir / ".git").exists()


def _clear_lock(target_dir: Path, output: str) -> bool:
    """Delete the lock file a failed git invocation named, and report whether one was removed.

    Several Drydock processes may write one Target concurrently, and a killed process can leave a
    lock behind on a Windows-mounted workspace. Git holds a lock only for the duration of one
    short invocation, so a lock that blocks this invocation is removed and the invocation retried.
    """
    match = _LOCK_PATTERN.search(output)
    if not match:
        return False
    lock = Path(match.group(1))
    if not lock.is_absolute():
        lock = target_dir / lock
    try:
        lock.unlink()
    except OSError:
        return False
    print(f"Target - cleared stale git lock {lock.name}")
    return True


def _run(target_dir: Path, *args: str, timeout: int = _TIMEOUT) -> tuple[int, str]:
    code, output = _invoke(target_dir, *args, timeout=timeout)
    for _ in range(_LOCK_RETRIES):
        if code == 0 or not _clear_lock(target_dir, output):
            break
        code, output = _invoke(target_dir, *args, timeout=timeout)
    return code, output


def _invoke(target_dir: Path, *args: str, timeout: int) -> tuple[int, str]:
    try:
        completed = subprocess.run(
            ["git", *args],
            cwd=target_dir,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return 1, f"git {args[0] if args else ''} timed out after {timeout}s"
    except (OSError, subprocess.SubprocessError) as exc:
        return 1, f"git {args[0] if args else ''} could not run: {exc}"
    output = completed.stdout if completed.stdout.strip() else completed.stderr
    return completed.returncode, output


IGNORED_PATHS = ("refit/traces/",)


def ensure_ignored(target_dir: Path) -> None:
    """Keep per-run measurement traces out of Target Git; they are disk-only working data."""
    ignore = target_dir / ".gitignore"
    lines = ignore.read_text(encoding="utf-8").splitlines() if ignore.is_file() else []
    missing = [path for path in IGNORED_PATHS if path not in lines]
    if missing:
        ignore.write_text("\n".join([*lines, *missing]) + "\n", encoding="utf-8")


def setup_target(target_dir: Path) -> bool:
    """Quietly initialize ``target_dir`` as a Git repository when needed."""
    if is_repo(target_dir):
        return False
    code, out = _run(target_dir, "init", "-q")
    if code != 0 or not is_repo(target_dir):
        raise SpecificationError(
            f"Cannot setup Target project workspace Git store: {out.strip() or 'git failed'}"
        )
    ensure_ignored(target_dir)
    print("Target - setup project workspace git store")
    return True


def head_commit(target_dir: Path) -> str | None:
    """Short sha of the Target's current tip, or ``None`` when there is no repository or commit."""
    if not is_repo(target_dir):
        return None
    code, out = _run(target_dir, "rev-parse", "--short", "HEAD")
    if code != 0 or not out.strip():
        return None
    return out.strip()


def commit_target(target_dir: Path, message: str, *, quiet: bool = False) -> str | None:
    """Commit a Target repository when one exists; never commit the parent workspace.

    The commit stages every pending change in the Target, not only the files the calling command
    wrote. Success is reported in one line unless ``quiet``, for a caller that reports the sha
    itself. A Git failure aborts the calling command rather than allowing it to report success
    without the required checkpoint. Returns the new short sha, or ``None`` when nothing was
    committed.
    """
    if not is_repo(target_dir):
        return None
    code, out = _run(target_dir, "status", "--short")
    if code != 0:
        raise SpecificationError(f"Cannot inspect Target Git status: {out.strip() or 'git failed'}")
    if not out.strip():
        return None
    code, out = _run(target_dir, "add", "-A", timeout=15)
    if code != 0:
        raise SpecificationError(
            f"Cannot stage Target Git checkpoint: {out.strip() or 'git failed'}"
        )
    code, out = _run(target_dir, "commit", "-m", message)
    if code != 0:
        raise SpecificationError(
            f"Cannot commit Target Git checkpoint: {out.strip() or 'git failed'}"
        )
    commit = head_commit(target_dir)
    if commit is None:
        raise SpecificationError("Cannot resolve Target Git checkpoint after commit")
    if not quiet:
        print("Target - committed project workspace git store")
    return commit


def commit_paths(target_dir: Path, paths: Sequence[str], message: str) -> str | None:
    """Commit only ``paths``, quietly, and return the resulting sha.

    A lineage record names the commit that introduced a source version, so that commit has to
    exist before the record can be written — and it must stay reachable afterwards. Amending it
    to fold the record in would orphan the very sha the record points at, so the stamp lands as
    its own small follow-up commit instead.
    """
    if not is_repo(target_dir) or not paths:
        return None
    if _run(target_dir, "add", "--", *paths, timeout=15)[0] != 0:
        return None
    code, _ = _run(target_dir, "diff", "--cached", "--quiet", "--", *paths)
    if code == 0:
        return None
    if _run(target_dir, "commit", "-m", message, "--", *paths)[0] != 0:
        return None
    return head_commit(target_dir)


def full_head(target_dir: Path) -> str | None:
    """Full commit ID of the tip, or ``None`` before the first commit."""
    code, out = _run(target_dir, "rev-parse", "--verify", "-q", "HEAD")
    return out.strip() if code == 0 and out.strip() else None


def last_commit_touching(target_dir: Path, paths: Sequence[str]) -> str | None:
    """Full ID of the newest commit that changed any of ``paths``."""
    code, out = _run(target_dir, "log", "-1", "--format=%H", "--", *paths)
    return out.strip() if code == 0 and out.strip() else None


def is_ancestor(target_dir: Path, commit: str) -> bool:
    return _run(target_dir, "merge-base", "--is-ancestor", commit, "HEAD")[0] == 0


def committed_bytes(target_dir: Path, commit: str, rel_path: str) -> bytes:
    """Read a pinned source blob without newline conversion; failures never read as empty."""
    try:
        completed = subprocess.run(
            ["git", "show", f"{commit}:{rel_path}"],
            cwd=target_dir,
            capture_output=True,
            check=False,
            timeout=_TIMEOUT,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise SpecificationError(f"Cannot read committed source {rel_path}: {exc}") from exc
    if completed.returncode:
        raise SpecificationError(f"Cannot read committed source {commit}:{rel_path}")
    return completed.stdout


def committed_sha256(target_dir: Path, commit: str, rel_path: str) -> str | None:
    """SHA-256 of a committed blob's exact bytes, or ``None`` when the path is absent there."""
    try:
        completed = subprocess.run(
            ["git", "show", f"{commit}:{rel_path}"],
            cwd=target_dir,
            capture_output=True,
            check=False,
            timeout=_TIMEOUT,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if completed.returncode != 0:
        return None
    return hashlib.sha256(completed.stdout).hexdigest()


def _commit_scoped(target_dir: Path, paths: Sequence[str], message: str) -> str | None:
    """Stage and commit exactly ``paths``; a failure raises, and ``None`` means no change."""
    code, out = _run(target_dir, "add", "-A", "--", *paths, timeout=15)
    if code != 0:
        raise SpecificationError(f"Cannot stage Refit paths: {out.strip() or 'git failed'}")
    code, out = _run(target_dir, "diff", "--cached", "--name-only", "--no-renames", "--", *paths)
    if code != 0:
        raise SpecificationError(f"Cannot inspect Refit paths: {out.strip() or 'git failed'}")
    staged = [line.strip().strip('"') for line in out.splitlines() if line.strip()]
    if not staged:
        return None
    code, out = _run(target_dir, "commit", "-q", "-m", message, "--", *staged)
    if code != 0:
        raise SpecificationError(
            "Cannot isolate a path-scoped Refit commit; operator work was preserved: "
            f"{out.strip() or 'git failed'}"
        )
    return full_head(target_dir)


def commit_source_paths(target_dir: Path, paths: Sequence[str], message: str) -> str:
    """Commit owned source files and return the full commit ID that contains them.

    Unchanged paths resolve to the commit that last changed them, so a record always cites a
    real commit. Unrelated staged and unstaged work stays exactly as it was.
    """
    commit = _commit_scoped(target_dir, paths, message)
    commit = commit or last_commit_touching(target_dir, paths)
    if commit is None:
        raise SpecificationError(f"No commit contains Refit source paths: {', '.join(paths)}")
    return commit


def commit_evidence_paths(target_dir: Path, paths: Sequence[str], message: str) -> str | None:
    """Checkpoint Refit-owned evidence paths that exist or are tracked.

    A checkpoint is history, not state: the files are already written. A Git failure is reported
    as a warning and the command continues; the next checkpoint commits the outstanding paths.
    """
    present = [
        path
        for path in paths
        if (target_dir / path).exists() or _run(target_dir, "ls-files", "--", path)[1].strip()
    ]
    if not present:
        return None
    try:
        return _commit_scoped(target_dir, present, message)
    except SpecificationError as exc:
        print(f"warning: Target Git checkpoint skipped; build continues: {exc}")
        return None


def file_versions(target_dir: Path, rel_path: str) -> tuple[SourceVersion, ...]:
    """Every recorded version of ``rel_path``, oldest first.

    ``--follow`` tracks the file across renames. Order is the commit graph order produced by
    ``--reverse``, not author-date order; author dates can move backwards and are recorded as
    reported rather than re-sorted.
    """
    if not is_repo(target_dir):
        return ()
    code, out = _run(
        target_dir,
        "log",
        "--follow",
        "--reverse",
        "--format=%h%x09%ad%x09%s",
        "--date=short",
        "--",
        rel_path,
    )
    if code != 0:
        return ()
    versions: list[SourceVersion] = []
    for line in out.splitlines():
        parts = line.split("\t", 2)
        if len(parts) == 3 and parts[0].strip():
            versions.append(SourceVersion(parts[0].strip(), parts[1].strip(), parts[2].strip()))
    return tuple(versions)


def show(target_dir: Path, commit: str, rel_path: str) -> str | None:
    """File content at ``commit``, or ``None`` when the path did not exist there."""
    if not is_repo(target_dir):
        return None
    code, out = _run(target_dir, "show", f"{commit}:{rel_path}")
    if code != 0:
        return None
    return out


def diff(target_dir: Path, base: str | None, rel_path: str) -> str:
    """Unified diff of ``rel_path`` between ``base`` and the working tree.

    With no ``base`` the whole file is the delta, so the file is rendered as an all-addition diff
    against the empty tree. That is the first-import case: nothing has consumed the file yet.
    """
    if not is_repo(target_dir):
        return ""
    args = ["diff", "--no-color"]
    if base:
        args.append(base)
    else:
        args.append("--no-index")
        args.extend(["--", "/dev/null", rel_path])
        return _run(target_dir, *args)[1]
    args.extend(["--", rel_path])
    return _run(target_dir, *args)[1]


def tracked_sources(target_dir: Path, sources_dir: str = "blueprint/sources") -> tuple[str, ...]:
    """Every source path git has ever recorded under ``sources_dir``, including deleted ones.

    A ``HEAD``-anchored listing would omit a source that was withdrawn upstream, and a withdrawn
    source still has lineage worth replaying. Selecting on the add filter over full history keeps
    those paths visible.
    """
    if not is_repo(target_dir):
        return ()
    code, out = _run(
        target_dir, "log", "--diff-filter=A", "--name-only", "--format=", "--", sources_dir
    )
    if code != 0:
        return ()
    seen: dict[str, None] = {}
    for line in out.splitlines():
        path = line.strip()
        if path.startswith(f"{sources_dir}/") and not any(
            part.startswith(".") for part in Path(path).parts
        ):
            seen.setdefault(path[len(sources_dir) + 1 :], None)
    return tuple(sorted(seen))


def require_source_index_isolation(target_dir: Path, paths: Sequence[str]) -> None:
    """Refuse partially staged owned sources before a transaction could overwrite their index."""
    for path in paths:
        code, staged = _run(target_dir, "diff", "--cached", "--name-only", "--", path)
        if code:
            raise SpecificationError("Cannot inspect staged integration sources")
        code, unstaged = _run(target_dir, "diff", "--name-only", "--", path)
        if code:
            raise SpecificationError("Cannot inspect integration source worktree")
        if staged.strip() and unstaged.strip():
            raise SpecificationError(
                f"Integration cannot isolate partially staged source {path}; index and worktree preserved"
            )
