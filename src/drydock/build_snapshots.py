"""Builder-owned store snapshots taken and restored by ``drydock build``.

Build snapshots the Target's store after each step lands and before its acceptance, and restores
the last good snapshot before a repair attempt, so a retry starts from the store the step landed
on. Snapshots go to ``targets/<T>/snapshots/<step>.db``; the newest ``KEEP_SNAPSHOTS`` are kept.

Only the generated builder entry point touches the store
(``python -m persistence.builder snapshot <file>|restore <file>``); Drydock never copies the
database file itself. A build without the shipped Python builder, or one configured for a
PostgreSQL store, takes no snapshot.
"""

from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from drydock.database_apply import PROVENANCE_FILENAME
from drydock.target_environment import resolve_target_environment

SNAPSHOT_DIRNAME = "snapshots"
KEEP_SNAPSHOTS = 5
BUILDER_TIMEOUT_SECONDS = 120


@dataclass(frozen=True)
class SnapshotResult:
    """``ok`` false with ``path`` None and empty ``detail`` means not applicable."""

    ok: bool
    path: Path | None = None
    detail: str = ""

    @property
    def applicable(self) -> bool:
        return self.path is not None or bool(self.detail)


def _applicable(build_dir: Path) -> bool:
    if not (build_dir / PROVENANCE_FILENAME).is_file():
        return False
    if not (build_dir / "persistence" / "builder.py").is_file():
        return False
    dsn = os.environ.get("DATABASE_URL") or os.environ.get("DATABASE_PATH") or ""
    return not dsn.startswith(("postgres://", "postgresql://"))


def snapshot_dir(target_dir: Path) -> Path:
    root = target_dir / SNAPSHOT_DIRNAME
    root.mkdir(parents=True, exist_ok=True)
    # Store contents are recovery material, not Target Git history.
    ignore = root / ".gitignore"
    if not ignore.exists():
        ignore.write_text("*\n", encoding="utf-8")
    return root


def _safe(step_id: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", step_id) or "step"


def _invoke(build_dir: Path, *arguments: str) -> tuple[bool, str]:
    environment = resolve_target_environment(build_dir)
    if environment.interpreter is None:
        return False, environment.detail
    env = {**os.environ}
    env["PYTHONPATH"] = os.pathsep.join(
        part for part in (str(build_dir), env.get("PYTHONPATH", "")) if part
    )
    try:
        completed = subprocess.run(
            [str(environment.interpreter), "-m", "persistence.builder", *arguments],
            cwd=build_dir,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=BUILDER_TIMEOUT_SECONDS,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return False, f"timed out after {BUILDER_TIMEOUT_SECONDS}s"
    if completed.returncode != 0:
        lines = (completed.stderr or completed.stdout).strip().splitlines()
        return False, lines[-1] if lines else f"exit {completed.returncode}"
    return True, ""


def latest_snapshot(target_dir: Path) -> Path | None:
    root = target_dir / SNAPSHOT_DIRNAME
    if not root.is_dir():
        return None
    snapshots = sorted(root.glob("*.db"), key=lambda path: path.stat().st_mtime_ns)
    return snapshots[-1] if snapshots else None


def take_snapshot(
    build_dir: Path, target_dir: Path, step_id: str, *, keep: int = KEEP_SNAPSHOTS
) -> SnapshotResult:
    """Snapshot the store as ``<step>.db`` and prune all but the newest ``keep``."""
    if not _applicable(build_dir):
        return SnapshotResult(False)
    path = snapshot_dir(target_dir) / f"{_safe(step_id)}.db"
    ok, detail = _invoke(build_dir, "snapshot", str(path.resolve()))
    if not ok:
        return SnapshotResult(False, None, f"store snapshot failed: {detail}")
    os.utime(path)
    snapshots = sorted(path.parent.glob("*.db"), key=lambda item: item.stat().st_mtime_ns)
    for stale in snapshots[: max(0, len(snapshots) - keep)]:
        stale.unlink(missing_ok=True)
    return SnapshotResult(True, path)


def restore_last_good(build_dir: Path, target_dir: Path) -> SnapshotResult:
    """Restore the newest snapshot into the store; not applicable when none exists."""
    if not _applicable(build_dir):
        return SnapshotResult(False)
    path = latest_snapshot(target_dir)
    if path is None:
        return SnapshotResult(False)
    ok, detail = _invoke(build_dir, "restore", str(path.resolve()))
    if not ok:
        return SnapshotResult(False, path, f"store restore failed: {detail}")
    return SnapshotResult(True, path)


__all__ = [
    "KEEP_SNAPSHOTS",
    "SNAPSHOT_DIRNAME",
    "SnapshotResult",
    "latest_snapshot",
    "restore_last_good",
    "snapshot_dir",
    "take_snapshot",
]
