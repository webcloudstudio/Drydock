"""Disposable agent-test stores and detection of changes to managed SQLite state.

This is lifecycle isolation and evidence preservation, not an OS security sandbox. Never
restore over a possibly concurrent writer. External services need their own isolation policy.
"""

from __future__ import annotations

import os
import shutil
import sqlite3
import subprocess
import tempfile
import time
from collections.abc import Generator
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from drydock.build_plan import BuildPlan
from drydock.database_apply import DEFAULT_DSN, PROVENANCE_FILENAME, apply_schema
from drydock.paths import get_language_dir


def _fingerprint(path: Path) -> tuple[str | None, str | None]:
    # WAL contains committed writes that need not have reached the main file yet. An empty WAL
    # holds no frames, so it equals an absent one: a read-only open (including this guard's own)
    # creates it and the next clean read-write close deletes it, with no state change (RL-001).
    wal = Path(str(path) + "-wal")
    frames = wal.read_bytes() if wal.is_file() else b""
    main = sha256(path.read_bytes()).hexdigest() if path.is_file() else None
    return main, sha256(frames).hexdigest() if frames else None


def _logical_state(path: Path) -> tuple[tuple[str, ...], tuple[int, ...], tuple[str, ...]]:
    """Read a consistent logical SQLite image, including committed WAL contents.

    Unsupported or unreadable databases fail closed rather than being treated as unchanged.
    """
    with closing(
        sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)
    ) as source:
        with closing(sqlite3.connect(":memory:")) as copy:
            deadline = time.monotonic() + 5

            def progress(_status: int, _remaining: int, _total: int) -> None:
                if time.monotonic() > deadline:
                    raise TimeoutError("SQLite state comparison timed out")

            source.backup(copy, pages=128, progress=progress, sleep=0.05)
            pragmas = tuple(
                copy.execute(f"PRAGMA {name}").fetchone()[0]
                for name in ("user_version", "application_id", "auto_vacuum")
            )
            rowids = []
            for _, name, kind, _, without_rowid, _ in copy.execute("PRAGMA table_list"):
                if kind != "table" or without_rowid or name.startswith("sqlite_"):
                    continue
                quoted = '"' + name.replace('"', '""') + '"'
                columns = {row[1].lower() for row in copy.execute(f"PRAGMA table_xinfo({quoted})")}
                alias = next(
                    (item for item in ("rowid", "_rowid_", "oid") if item not in columns), None
                )
                if alias is None:
                    raise ValueError("cannot verify shadowed SQLite rowids")
                rowids.extend(
                    repr((name, *row)) for row in copy.execute(f"SELECT {alias}, * FROM {quoted}")
                )
            return tuple(sorted(copy.iterdump())), pragmas, tuple(sorted(rowids))


def _sqlite_store(build_dir: Path, configured: str) -> Path | None:
    raw = Path(configured.split("://", 1)[-1]).expanduser()
    store = raw if raw.is_absolute() else build_dir / raw
    return store if store.is_file() else None


def _sqlite_copy(source: Path, target: Path) -> None:
    with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as src:
        with closing(sqlite3.connect(target)) as dst:
            src.backup(dst)


def _psql(dsn: str, sql: str) -> None:
    subprocess.run(
        ["psql", "-v", "ON_ERROR_STOP=1", "-X", "-q", "-d", dsn, "-c", sql],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


def _postgres_names(dsn: str) -> tuple[str, str, str]:
    """(maintenance DSN, database, snapshot database) for a PostgreSQL URL."""
    parts = urlsplit(dsn)
    database = parts.path.lstrip("/")
    if not database or not database.replace("_", "").isalnum():
        raise ValueError(f"unsupported PostgreSQL database name for snapshot: {database!r}")
    maintenance = urlunsplit(parts._replace(path="/postgres"))
    return maintenance, database, f"{database}_drydock_snapshot"


@contextmanager
def criterion_store_snapshot(
    scratch: Path, build_dir: Path, env: dict[str, str], *, psql=None
) -> Generator[None, None, None]:
    """Restore the one populated store after a criterion, as a rollback a child cannot join.

    The harness rollback lives on one pinned connection inside the criterion's process; a
    process the criterion launches commits on its own connection. Every criterion therefore
    runs against the real, populated store, and the store is returned to its pre-criterion
    state afterwards. No per-test or per-criterion store is ever created for the run itself.
    SQLite restores from a backup only when the file changed; PostgreSQL snapshots the
    database as a template and recreates it from that template after the criterion.
    """
    configured = env.get("DATABASE_URL") or env.get("DATABASE_PATH") or DEFAULT_DSN
    if configured.startswith(("postgres://", "postgresql://")):
        run = psql or _psql
        maintenance, database, snapshot = _postgres_names(configured)
        run(maintenance, f'DROP DATABASE IF EXISTS "{snapshot}"')
        run(maintenance, f'CREATE DATABASE "{snapshot}" TEMPLATE "{database}"')
        try:
            yield
        finally:
            run(maintenance, f'DROP DATABASE "{database}" WITH (FORCE)')
            run(maintenance, f'CREATE DATABASE "{database}" TEMPLATE "{snapshot}"')
            run(maintenance, f'DROP DATABASE "{snapshot}"')
        return
    store = _sqlite_store(build_dir, configured)
    if store is None:
        yield
        return
    backup = scratch / "store-snapshot.db"
    _sqlite_copy(store, backup)
    before = _fingerprint(store)
    try:
        yield
    finally:
        if _fingerprint(store) != before:
            for suffix in ("-wal", "-shm"):
                Path(str(store) + suffix).unlink(missing_ok=True)
            _sqlite_copy(backup, store)


@dataclass
class AgentStore:
    build_dir: Path
    target_dir: Path
    environment: dict[str, str] = field(default_factory=dict)
    violation: str = ""
    ready: bool = False
    backup_path: Path | None = None
    _canonical: Path | None = None
    _before: tuple[str | None, str | None] | None = None
    _temporary: Path | None = None

    def __enter__(self) -> AgentStore:
        if not (self.build_dir / PROVENANCE_FILENAME).is_file():
            self.ready = True
            return self
        dsn = os.environ.get("DATABASE_URL") or os.environ.get("DATABASE_PATH") or DEFAULT_DSN
        if dsn.startswith(("postgres://", "postgresql://")):
            self.ready = True
            return self  # Remote-store isolation is an explicit, separate capability.
        raw = Path(dsn.split("://", 1)[-1]).expanduser()
        canonical = (raw if raw.is_absolute() else self.build_dir / raw).resolve()
        managed = canonical.is_relative_to(self.build_dir.resolve())
        if managed and not canonical.is_file():
            raise RuntimeError(
                "persistence store missing; restore the store or rebuild the DATABASE owner"
            )
        # Snapshots stay outside the disposable tree and are retained only on a violation.
        if managed:
            root = self.target_dir / "evidence" / "managed-state"
            root.mkdir(parents=True, exist_ok=True)
            # Database contents are recovery material, not Target Git history.
            ignore = root / ".gitignore"
            if not ignore.exists():
                ignore.write_text("*\n", encoding="utf-8")
            backup_dir = Path(tempfile.mkdtemp(prefix="sqlite-", dir=root))
            backup_dir.chmod(0o700)
            self.backup_path = backup_dir / "app.db"
            try:
                with sqlite3.connect(canonical.as_uri() + "?mode=ro", uri=True) as source:
                    with sqlite3.connect(self.backup_path) as backup:
                        source.backup(backup)
                self.backup_path.chmod(0o600)
                self._canonical, self._before = canonical, _fingerprint(canonical)
            except BaseException:
                shutil.rmtree(backup_dir)
                raise
        # The agent tests against a disposable copy of the populated store, never an empty
        # one; the canonical store stays untouched. The agent inherits both DSNs.
        root = self.build_dir / ".drydock-tests"
        root.mkdir(exist_ok=True)
        # Hidden from `git status`: an agent that sees it as untracked clutter deletes it and
        # the managed store beside it while "cleaning up" (RT-017).
        (root / ".gitignore").write_text("*\n", encoding="utf-8")
        self._temporary = Path(tempfile.mkdtemp(prefix="store-", dir=root))
        test_path = self._temporary / "app.db"
        self.environment = {"DATABASE_URL": str(test_path), "DATABASE_PATH": str(test_path)}
        try:
            if self.backup_path is not None:
                # The canonical store is already provisioned; its copy needs no schema.
                shutil.copyfile(self.backup_path, test_path)
            else:
                applied = apply_schema(self.build_dir, env={**os.environ, **self.environment})
                if applied is None or not applied.applied:
                    raise RuntimeError(
                        "disposable test store provisioning failed: "
                        + (applied.detail if applied else "no persistence declaration")
                    )
        except BaseException:
            self.__exit__(None, None, None)
            raise
        helper = self._temporary / "helpers"
        helper.mkdir()
        shutil.copyfile(
            get_language_dir("python") / "acceptance" / "drydock_acceptance.py",
            helper / "drydock_acceptance.py",
        )
        self.environment["PYTHONPATH"] = os.pathsep.join(
            part for part in (str(helper), os.environ.get("PYTHONPATH", "")) if part
        )
        self.ready = True
        return self

    def __exit__(self, *exc) -> None:
        try:
            diagnosis = "could not be verified"
            try:
                changed = (
                    self._canonical is not None and _fingerprint(self._canonical) != self._before
                )
            except OSError:
                changed = True  # Retain the snapshot when state cannot be verified.
            if changed and self._canonical is not None and self._canonical.is_file():
                try:
                    before_check = _fingerprint(self._canonical)
                    same = _logical_state(self.backup_path) == _logical_state(self._canonical)
                    # A concurrent physical change makes the comparison inconclusive.
                    stable = before_check == _fingerprint(self._canonical)
                    changed = not same or not stable
                    if stable and not same:
                        diagnosis = "has different schema or data"
                except (OSError, sqlite3.Error, ValueError, TypeError, TimeoutError):
                    changed = True
            elif changed and self._canonical is not None and not self._canonical.exists():
                diagnosis = "is missing"
            if changed:
                self.violation = (
                    f"Managed SQLite state changed or {diagnosis} during agent execution. "
                    f"Retained pre-call snapshot: {self.backup_path}. "
                    "Review the retained evidence through the persistence owner before continuing; "
                    "no automatic overwrite or reprovisioning was performed."
                )
            elif self.backup_path is not None:
                shutil.rmtree(self.backup_path.parent, ignore_errors=True)
        finally:
            if self._temporary is not None:
                shutil.rmtree(self._temporary, ignore_errors=True)


def database_owner(plan: BuildPlan) -> str | None:
    return next(
        (
            story.block_id
            for story in plan.blocks
            if "DATABASE.md" in story.fields.get("implements", ())
        ),
        None,
    )


def persistence_recovery(target: str, owner: str | None, detail: str) -> str:
    """Preserve data first; identify the provisioning owner instead of retrying its consumer."""
    owner_text = f"DATABASE story `{owner}`" if owner else "the story implementing DATABASE.md"
    return (
        f"Review persistence evidence through {owner_text}; restore only if required.\n"
        "Preserve existing data and any retained managed-state snapshot; provisioning an empty "
        "store is not data recovery.\n"
        f"{detail}\n"
        f"After the store is verified and any required recovery is complete, run: drydock build {target}"
    )
