"""Target lock and journaled source transactions for Refit.

An operation commits its owned source files first, then appends records citing that commit, then
commits the evidence. Failure before the source commit restores owned writes. A crash leaves the
journal in place, and :func:`recover_operations` completes the operation once with the identities
it already recorded. Commits are path-scoped so unrelated operator work is never swept in.
"""

from __future__ import annotations

import base64
import contextlib
import json
import os
import time
from collections.abc import Callable, Generator, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from drydock import target_git
from drydock.errors import SpecificationError
from drydock.refit_records import (
    CATALOG_FILE,
    CRITERIA_FILE,
    OPERATIONS_DIR,
    REQUESTS_FILE,
    SCHEMA_VERSION,
    SPECIFICATIONS_FILE,
    append_records,
    refit_dir,
    repair_interrupted_tail,
    sha256_bytes,
    write_json_atomic,
)

PHASE_INTENT = "intent"
PHASE_SOURCE_COMMITTED = "source_committed"
PHASE_RECORDED = "recorded"
PHASE_COMPLETE = "complete"
_PHASES = (PHASE_INTENT, PHASE_SOURCE_COMMITTED, PHASE_RECORDED, PHASE_COMPLETE)
_LOCK_NAME = "drydock-refit.lock"
_LOCK_TIMEOUT_SECONDS = 60.0

Failpoint = Callable[[str], None]


def _utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="microseconds")


@dataclass(frozen=True)
class RefitEnv:
    """Injected nondeterminism: clock, ID allocator, crash failpoint and criterion verifier."""

    clock: Callable[[], str] = _utc_now
    new_id: Callable[[], str] = lambda: str(uuid4())
    failpoint: Failpoint | None = None
    verifier: Any = None

    def hit(self, name: str) -> None:
        if self.failpoint is not None:
            self.failpoint(name)


@contextlib.contextmanager
def target_lock(
    target_dir: Path, *, timeout: float = _LOCK_TIMEOUT_SECONDS
) -> Generator[None, None, None]:
    """Hold the one Target lock that serializes identity and ordinal allocation."""
    # Inside .git the lock can never be staged by a Refit or whole-Target checkpoint.
    directory = target_dir / ".git" if (target_dir / ".git").is_dir() else refit_dir(target_dir)
    directory.mkdir(parents=True, exist_ok=True)
    lock = directory / _LOCK_NAME
    deadline = time.monotonic() + timeout
    while True:
        try:
            handle = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            if _holder_is_dead(lock):
                with contextlib.suppress(FileNotFoundError):
                    lock.unlink()
                continue
            if time.monotonic() >= deadline:
                raise SpecificationError(
                    f"Another Refit operation holds {lock}; retry when it finishes."
                ) from None
            time.sleep(0.02)
            continue
        with os.fdopen(handle, "w") as stream:
            stream.write(str(os.getpid()))
        break
    try:
        yield
    finally:
        with contextlib.suppress(FileNotFoundError):
            lock.unlink()


def _holder_is_dead(lock: Path) -> bool:
    try:
        pid = int(lock.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        # The holder writes its pid immediately after creation; an empty file is a live race.
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    except OSError:
        return False
    return False


@dataclass
class Operation:
    """One journaled source transaction, recoverable from its JSON file alone."""

    operation_id: str
    kind: str
    phase: str = PHASE_INTENT
    #: Target-relative path -> {pre (base64|None), pre_sha256, post (base64), post_sha256}.
    writes: dict[str, dict[str, Any]] = field(default_factory=dict)
    #: Records to append, as ``{"file": <store>, "record": {...}}``; source_commit is filled in.
    events: list[dict[str, Any]] = field(default_factory=list)
    #: Kind-specific data consumed by the effects step and retry matching.
    payload: dict[str, Any] = field(default_factory=dict)
    expected_head: str | None = None
    source_commit: str | None = None
    message: str = "Record Refit source revision"

    def to_json(self) -> dict[str, Any]:
        return {
            "schema_version": SCHEMA_VERSION,
            "operation_id": self.operation_id,
            "kind": self.kind,
            "phase": self.phase,
            "writes": self.writes,
            "events": self.events,
            "payload": self.payload,
            "expected_head": self.expected_head,
            "source_commit": self.source_commit,
            "message": self.message,
        }

    @classmethod
    def from_json(cls, value: Mapping[str, Any], *, source: str) -> Operation:
        if value.get("schema_version") != SCHEMA_VERSION:
            raise SpecificationError(
                f"{source}: unsupported schema_version {value.get('schema_version')!r}"
            )
        if value.get("phase") not in _PHASES or not value.get("operation_id"):
            raise SpecificationError(f"{source}: invalid operation journal")
        return cls(
            operation_id=value["operation_id"],
            kind=value["kind"],
            phase=value["phase"],
            writes=value.get("writes", {}),
            events=value.get("events", []),
            payload=value.get("payload", {}),
            expected_head=value.get("expected_head"),
            source_commit=value.get("source_commit"),
            message=value.get("message", "Record Refit source revision"),
        )


def planned_write(target_dir: Path, rel_path: str, post: bytes) -> dict[str, Any]:
    """Journal entry capturing a path's pre-image, including uncommitted operator edits."""
    current = target_dir / rel_path
    pre = current.read_bytes() if current.is_file() else None
    return {
        "pre": base64.b64encode(pre).decode("ascii") if pre is not None else None,
        "pre_sha256": sha256_bytes(pre) if pre is not None else None,
        "post": base64.b64encode(post).decode("ascii"),
        "post_sha256": sha256_bytes(post),
    }


def operation_path(target_dir: Path, operation_id: str) -> Path:
    return refit_dir(target_dir) / OPERATIONS_DIR / f"{operation_id}.json"


def _save(target_dir: Path, operation: Operation) -> None:
    write_json_atomic(operation_path(target_dir, operation.operation_id), operation.to_json())


def load_operations(target_dir: Path) -> list[Operation]:
    directory = refit_dir(target_dir) / OPERATIONS_DIR
    if not directory.is_dir():
        return []
    operations = []
    for path in sorted(directory.glob("*.json")):
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except ValueError as exc:
            raise SpecificationError(f"{path.name}: corrupt operation journal ({exc})") from exc
        operations.append(Operation.from_json(value, source=path.name))
    return operations


def incomplete_operations(target_dir: Path) -> list[Operation]:
    return [op for op in load_operations(target_dir) if op.phase != PHASE_COMPLETE]


def _check_no_competing_change(target_dir: Path, operation: Operation) -> None:
    for rel_path, write in operation.writes.items():
        path = target_dir / rel_path
        current = sha256_bytes(path.read_bytes()) if path.is_file() else None
        if current not in {write["pre_sha256"], write["post_sha256"]}:
            raise SpecificationError(
                f"Refit operation {operation.operation_id} cannot resume: {rel_path} changed "
                "concurrently. The file was preserved; resolve it and rerun drydock refit."
            )


def _restore_owned_writes(target_dir: Path, operation: Operation) -> None:
    for rel_path, write in operation.writes.items():
        if operation.kind == "speckit-refit":
            from drydock.refit_speckit import verify_refit_paths

            root, digests = Path(operation.payload["root"]), operation.payload["digests"]
            try:
                verify_refit_paths(target_dir, root, digests, (rel_path,))
            except SpecificationError:
                continue  # A competing alias never becomes a rollback destination.
        path = target_dir / rel_path
        current = sha256_bytes(path.read_bytes()) if path.is_file() else None
        if current not in {write["pre_sha256"], write["post_sha256"]}:
            # A failed operation owns its planned bytes, never a competing writer's edit.
            continue
        if write["pre"] is None:
            path.unlink(missing_ok=True)
        else:
            path.write_bytes(base64.b64decode(write["pre"]))


def _verify_bound_source(target: Path, operation: Operation) -> None:
    if operation.kind == "speckit-refit":
        from drydock.refit_speckit import verify_refit_paths
        from drydock.speckit import verify_source_inventory

        root, digests = Path(operation.payload["root"]), operation.payload["digests"]
        verify_refit_paths(target, root, digests, operation.writes)
        verify_source_inventory(root, digests, operation="Refit")


def _commit_source(target_dir: Path, operation: Operation, env: RefitEnv) -> None:
    _check_no_competing_change(target_dir, operation)
    paths = sorted(operation.writes)
    if operation.kind.startswith("integration") or operation.kind == "speckit-refit":
        if target_git.full_head(target_dir) != operation.expected_head:
            label = "Spec Kit Refit" if operation.kind == "speckit-refit" else "Integration"
            raise SpecificationError(f"{label} cannot resume: repository HEAD changed concurrently")
        if operation.kind == "speckit-refit":
            from drydock import build_git

            staged = build_git.git(target_dir, "diff", "--cached", "--name-only", "--", *paths)
            if staged.strip():
                raise SpecificationError("Spec Kit Refit cannot replace staged owned Target files")
        else:
            target_git.require_source_index_isolation(target_dir, paths)
    _verify_bound_source(target_dir, operation)
    for rel_path in paths:
        write = operation.writes[rel_path]
        path = target_dir / rel_path
        path.parent.mkdir(parents=True, exist_ok=True)
        data = base64.b64decode(write["post"])
        if not path.is_file() or path.read_bytes() != data:
            path.write_bytes(data)
    env.hit("before_source_commit")
    _verify_bound_source(target_dir, operation)
    try:
        operation.source_commit = target_git.commit_source_paths(
            target_dir, paths, operation.message
        )
    except SpecificationError:
        if (
            operation.kind == "speckit-refit"
            and target_git.full_head(target_dir) == operation.expected_head
        ):
            from drydock import build_git

            # The index isolation check proved these paths had no staged operator changes.
            build_git.git(target_dir, "reset", "-q", "HEAD", "--", *paths)
        raise
    env.hit("after_source_commit")
    # Pre-images and post bytes are recoverable from Git now; evidence does not carry copies.
    operation.writes = {
        rel_path: {"post_sha256": write["post_sha256"], "pre_sha256": write["pre_sha256"]}
        for rel_path, write in operation.writes.items()
    }
    operation.phase = PHASE_SOURCE_COMMITTED
    _save(target_dir, operation)


def _resume_source_commit(target_dir: Path, operation: Operation) -> bool:
    """Adopt a source commit a crash left behind before its phase could be recorded."""
    paths = sorted(operation.writes)
    if not paths:
        return False
    for rel_path, write in operation.writes.items():
        if target_git.committed_sha256(target_dir, "HEAD", rel_path) != write["post_sha256"]:
            return False
        path = target_dir / rel_path
        if not path.is_file() or sha256_bytes(path.read_bytes()) != write["post_sha256"]:
            return False
    if operation.expected_head == target_git.full_head(target_dir):
        return False
    commit = target_git.last_commit_touching(target_dir, paths)
    if commit is None:
        return False
    operation.source_commit = commit
    operation.writes = {
        rel_path: {"post_sha256": write["post_sha256"], "pre_sha256": write["pre_sha256"]}
        for rel_path, write in operation.writes.items()
    }
    operation.phase = PHASE_SOURCE_COMMITTED
    _save(target_dir, operation)
    return True


def _append_events(target_dir: Path, operation: Operation) -> None:
    by_store: dict[str, list[dict[str, Any]]] = {}
    for entry in operation.events:
        record = dict(entry["record"])
        if "source_commit" in record and record["source_commit"] is None:
            record["source_commit"] = operation.source_commit
        by_store.setdefault(entry["file"], []).append(record)
    for store in (REQUESTS_FILE, SPECIFICATIONS_FILE, CRITERIA_FILE):
        if store in by_store:
            append_records(refit_dir(target_dir) / store, by_store[store])


def _evidence_paths(target_dir: Path, operation: Operation) -> list[str]:
    prefix = refit_dir(target_dir).name
    paths = [f"{prefix}/{OPERATIONS_DIR}/{operation.operation_id}.json", f"{prefix}/{CATALOG_FILE}"]
    for store in (REQUESTS_FILE, SPECIFICATIONS_FILE, CRITERIA_FILE):
        if (refit_dir(target_dir) / store).is_file():
            paths.append(f"{prefix}/{store}")
    paths.extend(operation.payload.get("evidence_paths", ()))
    tails = refit_dir(target_dir) / OPERATIONS_DIR
    paths.extend(
        f"{prefix}/{OPERATIONS_DIR}/{path.name}"
        for path in tails.glob(f"{operation.operation_id}.*.tail")
    )
    return paths


def _finish(target_dir: Path, operation: Operation, env: RefitEnv) -> None:
    from drydock.refit_ticket import apply_operation_effects
    from drydock.specification_lineage import write_catalog

    if operation.kind in {"integration", "speckit-refit"} and operation.phase in {
        PHASE_SOURCE_COMMITTED,
        PHASE_RECORDED,
    }:
        for rel_path, write in operation.writes.items():
            path = target_dir / rel_path
            if not path.is_file() or sha256_bytes(path.read_bytes()) != write["post_sha256"]:
                label = "Spec Kit Refit" if operation.kind == "speckit-refit" else "Integration"
                raise SpecificationError(
                    f"{label} cannot resume: {rel_path} changed concurrently; file preserved"
                )
    if operation.phase == PHASE_SOURCE_COMMITTED:
        if operation.source_commit and not target_git.is_ancestor(
            target_dir, operation.source_commit
        ):
            raise SpecificationError(
                f"Refit operation {operation.operation_id} cannot resume: source commit "
                f"{operation.source_commit} is no longer in this history."
            )
        _append_events(target_dir, operation)
        env.hit("after_records")
        apply_operation_effects(target_dir, operation)
        write_catalog(target_dir)
        operation.phase = PHASE_RECORDED
        _save(target_dir, operation)
    if operation.phase == PHASE_RECORDED:
        env.hit("before_evidence_commit")
        operation.phase = PHASE_COMPLETE
        _save(target_dir, operation)
        target_git.commit_evidence_paths(
            target_dir, _evidence_paths(target_dir, operation), f"{operation.message} evidence"
        )
        env.hit("after_evidence_commit")


def execute(target_dir: Path, operation: Operation, env: RefitEnv | None = None) -> Operation:
    """Run a new operation. An ordinary failure before the source commit restores owned writes."""
    env = env or RefitEnv()
    operation.expected_head = target_git.full_head(target_dir)
    _check_no_competing_change(target_dir, operation)
    _save(target_dir, operation)
    env.hit("after_intent")
    try:
        if operation.writes:
            _commit_source(target_dir, operation, env)
        else:
            operation.source_commit = operation.expected_head
            operation.phase = PHASE_SOURCE_COMMITTED
            _save(target_dir, operation)
    except Exception:
        if operation.kind != "speckit-refit" or operation.source_commit is None:
            _restore_owned_writes(target_dir, operation)
            operation_path(target_dir, operation.operation_id).unlink(missing_ok=True)
        raise
    _finish(target_dir, operation, env)
    return operation


def recover_operations(target_dir: Path, env: RefitEnv | None = None) -> list[Operation]:
    """Complete every interrupted operation exactly once, without allocating new identities."""
    env = env or RefitEnv()
    recovered = []
    pending = incomplete_operations(target_dir)
    if pending:
        for store in (REQUESTS_FILE, SPECIFICATIONS_FILE, CRITERIA_FILE):
            repair_interrupted_tail(
                refit_dir(target_dir) / store,
                refit_dir(target_dir) / OPERATIONS_DIR / f"{pending[0].operation_id}.{store}.tail",
            )
    for operation in pending:
        if operation.phase == PHASE_INTENT:
            if not operation.writes:
                operation.source_commit = operation.expected_head
                operation.phase = PHASE_SOURCE_COMMITTED
                _save(target_dir, operation)
            elif not _resume_source_commit(target_dir, operation):
                from drydock.speckit import SpecKitDrift

                try:
                    _commit_source(target_dir, operation, env)
                except SpecKitDrift:
                    _restore_owned_writes(target_dir, operation)
                    operation_path(target_dir, operation.operation_id).unlink()
                    raise
        _finish(target_dir, operation, env)
        recovered.append(operation)
    _commit_unrecorded_evidence(target_dir)
    return recovered


def _commit_unrecorded_evidence(target_dir: Path) -> None:
    """Commit evidence of an operation that reached ``complete`` but crashed before committing."""
    for operation in load_operations(target_dir):
        rel_path = f"{refit_dir(target_dir).name}/{OPERATIONS_DIR}/{operation.operation_id}.json"
        if target_git.committed_sha256(target_dir, "HEAD", rel_path) is None:
            target_git.commit_evidence_paths(
                target_dir, _evidence_paths(target_dir, operation), f"{operation.message} evidence"
            )
