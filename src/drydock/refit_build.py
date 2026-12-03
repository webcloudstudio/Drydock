"""Per-copy passing state and recoverable publication of private build candidates.

The ordinary build loop owns execution. This adapter supplies its workspace, pinned checks,
append-only receipts and publication boundary. Candidate repositories remain available on failure.
"""

from __future__ import annotations

import base64
import json
import os
import shutil
from collections.abc import Mapping
from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

from drydock import build_git, target_git
from drydock.acceptance_status import PREPASSED_STATUSES
from drydock.build_lineage import now
from drydock.criterion_history import reduce_criteria, verification_environment
from drydock.errors import SpecificationError
from drydock.refit_governing import governing_versions, load_governing, select_governing
from drydock.refit_records import read_records, write_json_atomic
from drydock.specification_lineage import Registry
from drydock.target_environment import (
    locked_python_environment,
    share_python_environment,
    synchronize_python_environment,
)

# Dependency/tool state is prepared by its language owner, never published as product output.
_EXCLUDED = {
    ".git",
    ".venv",
    "venv",
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    ".mypy_cache",
    ".drydock-tests",
}


_SQLITE_SIDECARS = (
    ".db-wal",
    ".db-shm",
    ".db-journal",
    ".sqlite-wal",
    ".sqlite-shm",
    ".sqlite-journal",
)


def files(root: Path) -> dict[str, str]:
    result = {}
    for directory, dirs, names in os.walk(root):
        dirs[:] = sorted(name for name in dirs if name not in _EXCLUDED)
        for name in sorted(names):
            path = Path(directory) / name
            if path.is_symlink():
                raise SpecificationError(
                    f"Candidate publication requires an owned regular file: {path}"
                )
            if path.suffix in {".pyc", ".pyo"}:
                continue
            # SQLite sidecars appear on any open of a WAL store; the managed-store fingerprint,
            # not the application file set, owns store integrity.
            if name.endswith(_SQLITE_SIDECARS):
                continue
            result[path.relative_to(root).as_posix()] = sha256(path.read_bytes()).hexdigest()
    return result


def directories(root):
    result = set()
    for directory, dirs, _ in os.walk(root):
        dirs[:] = sorted(name for name in dirs if name not in _EXCLUDED)
        for name in dirs:
            path = Path(directory) / name
            if path.is_symlink():
                raise SpecificationError(f"Candidate directory must be owned: {path}")
            result.add(path.relative_to(root).as_posix())
    return result


ENVIRONMENT_DIGEST_VERSION = "stat1"


def environment_digest(root):
    """Versioned identity of disposable tool state: each entry's path, size and modification time.

    Environments are reproduced, never edited, so metadata detects every rebuild or operator
    change without reading the files; a content read costs ~19 s per `.venv` on a WSL ``/mnt/c``
    Target. A shared candidate environment digests the application environment it links to.
    """
    if not root.exists():
        return None
    root = root.resolve()
    digest = sha256()
    pending = [""]
    while pending:
        relative = pending.pop()
        # One lstat per entry: the directory listing supplies the type, which matters on 9P.
        with os.scandir(root / relative if relative else root) as listing:
            entries = sorted(listing, key=lambda entry: entry.name)
        for entry in entries:
            name = entry.name
            if name.endswith((".pyc", ".pyo")) or name in {"__pycache__", ".cache"}:
                continue
            path = f"{relative}/{name}" if relative else name
            digest.update(path.encode() + b"\0")
            if entry.is_symlink():
                digest.update(b"link:" + os.readlink(entry.path).encode())
            elif entry.is_dir(follow_symlinks=False):
                pending.append(path)
            else:
                stat = entry.stat(follow_symlinks=False)
                digest.update(f"{stat.st_size}:{stat.st_mtime_ns}".encode())
            digest.update(b"\0")
    return f"{ENVIRONMENT_DIGEST_VERSION}:{digest.hexdigest()}"


def resources_changed(recorded, current):
    """True when a comparable recorded environment digest differs from the current one.

    A digest written by another ``environment_digest`` version is not comparable; the next
    recorded pass replaces it.
    """
    prefix = f"{ENVIRONMENT_DIGEST_VERSION}:"
    return any(
        current.get(name) != digest
        for name, digest in recorded.items()
        if digest is None or digest.startswith(prefix)
    )


def _git_path(root: Path, name: str) -> Path:
    path = Path(build_git.git(root, "rev-parse", "--git-path", name).strip())
    return path if path.is_absolute() else root / path


def _candidate_root(application: Path, build_id: str) -> Path:
    # A candidate inside the published .git tree can cause agent patch tools to resolve
    # relative paths against the enclosing published worktree instead of the candidate.
    return application.parent / ".drydock-candidates" / build_id


def read_state(path: Path) -> dict:
    try:
        row = json.loads(path.read_text())
        if (
            row["schema_version"] != 1
            or not isinstance(row["applied"], dict)
            or not row["build_id"]
            or not row["workspace"]
        ):
            raise ValueError("invalid build state")
        if any(type(value) is not int or value < 1 for value in row["applied"].values()):
            raise ValueError("invalid applied revision")
        consumed = row.get("consumed_contracts", {})
        if not isinstance(consumed, dict):
            raise ValueError("invalid consumed contracts")
        for identity, uses in consumed.items():
            if not isinstance(identity, str) or not isinstance(uses, list):
                raise ValueError("invalid consumed Core")
            for use in uses:
                if (
                    not isinstance(use, dict)
                    or set(use) != {"provider", "revision", "interface", "signature"}
                    or not isinstance(use["provider"], str)
                    or not use["provider"]
                    or type(use["revision"]) is not int
                    or use["revision"] < 1
                    or not isinstance(use["interface"], str)
                    or not use["interface"]
                    or (use["signature"] is not None and not isinstance(use["signature"], dict))
                ):
                    raise ValueError("invalid consumed signature")
        commit = row["last_passing_commit"]
        if commit is not None and (
            len(commit) != 40 or any(c not in "0123456789abcdef" for c in commit)
        ):
            raise ValueError("invalid passing commit")
        return row
    except (ValueError, KeyError, TypeError) as exc:
        raise SpecificationError(f"Invalid passing state {path}: {exc}") from exc


def passing_states(target: Path) -> list[dict]:
    states = []
    for path in sorted((target / "refit/builds").glob("*.json")):
        state = read_state(path)
        application = Path(state["workspace"])
        if (application / ".git").exists():
            journal = _git_path(application, "drydock-publication.json")
            if journal.exists():
                pending = json.loads(journal.read_text())
                if pending.get("phase") != "complete":
                    state = pending["prior_state"]
        states.append(state)
    return states


def record_verified_pass(target: Path, application: Path) -> str | None:
    """Record a fully passing ``score ac`` run as the copy's last passing commit.

    Only a committed, clean application tree is recorded: the record names a commit, so
    uncommitted edits would claim a pass for code no commit contains. Returns the recorded
    commit, or None when nothing was recorded (no Refit record or uncommitted changes).
    """
    application = application.resolve()
    matches = [
        path
        for path in sorted((target / "refit/builds").glob("*.json"))
        if Path(read_state(path)["workspace"]).resolve() == application
    ]
    if len(matches) != 1 or not (application / ".git").exists():
        return None
    if build_git.git(application, "status", "--porcelain").strip():
        return None
    head = build_git.head(application)
    if head is None:
        return None
    state = read_state(matches[0])
    state.update(
        last_passing_commit=head,
        files=files(application),
        directories=sorted(directories(application)),
        resources={name: environment_digest(application / name) for name in (".venv", "venv")},
    )
    write_json_atomic(matches[0], state)
    return head


def projection(target: Path) -> list[str]:
    lines = []
    for state in passing_states(target):
        lines.append(
            f"Build {state['build_id']}: passing={state['last_passing_commit'] or 'none'} "
            f"applied={len(state['applied'])} superseded={len(state.get('retired_criteria', ()))} "
            f"workspace={state['workspace']}"
        )
    ledger = target / "refit/criteria.jsonl"
    history = reduce_criteria(read_records(ledger))
    terminal = len({
        key[:2] for key, row in history.verification.items() if row["status"] == "UNFIXABLE"
    })
    if lines or terminal:
        lines.append(f"Criteria: terminal={terminal}; executions={len(history.executions)}")
    from drydock.refit_governing import select_governing
    from drydock.refit_measurement import core_rollups, read_measurements

    traces = read_measurements(target)
    if traces:
        unknown = sum(trace["coverage"] == "unknown" for trace in traces)
        lines.append(
            f"Measurement: {len(traces)} criterion runs; unknown={unknown}; coverage is a lower bound"
        )
        dimensions = sorted({
            f"{name}={value}"
            for trace in traces
            for observation in trace["observations"]
            for name, value in observation["coverage"].items()
        })
        lines.append("Coverage dimensions: " + ", ".join(dimensions))
        registry = Registry.load(target)
        for state in passing_states(target):
            from drydock.refit_conflicts import published_supersessions

            active = select_governing(
                registry,
                applied=state["applied"],
                selected={},
                supersessions=published_supersessions(target),
                retired=state.get("retired_criteria", ()),
            )
            for core_id, radius in sorted(core_rollups(target, active).items()):
                lines.append(
                    f"Core {core_id}: active measured radius={len(radius)}; build={state['build_id']}"
                )
    return lines


def owed_block_updates(
    target: Path, registry: Registry, state: Mapping, *, skip=()
) -> dict[str, dict]:
    """Manifest updates reopening closed stories whose Blueprint revision one copy still owes.

    A story is owed when a Blueprint it implements has a later revision than this copy's passing
    state satisfies (pure integration counts as satisfied), or consumes a changed contract.
    Refit and Build share this rule, so status shows the work before a build starts. ``skip``
    names Blueprint files whose stories stay closed (edits Refit refused).
    """
    from drydock.build_plan import parse_build_plan
    from drydock.refit_governing import equivalent_versions
    from drydock.service_contracts import consumer_owed

    plan = parse_build_plan(target / "MANIFEST.md")
    satisfied = equivalent_versions(registry, state["applied"])
    updates: dict[str, dict] = {}
    for block in plan.blocks:
        if block.block_type not in {"story", "spike"}:
            continue
        names = block.fields.get("implements", ())
        if isinstance(names, str):
            names = (names,)
        if set(names) & set(skip):
            continue
        identities = [registry.id_at_path("blueprint/" + name) for name in names]
        owed = any(
            identity and satisfied.get(identity) != registry.latest(identity)["revision"]
            for identity in identities
        )
        owed = owed or any(
            identity
            and consumer_owed(
                target, registry, identity, satisfied, state.get("consumed_contracts", {})
            )
            for identity in identities
        )
        if owed and block.state.startswith("closed/"):
            updates[block.block_id] = {"state": "pending", "finding": None}
            for child in plan.blocks:
                if child.parent == block.block_id and child.block_type == "ac":
                    updates[child.block_id] = {"state": "pending"}
            if block.parent:
                updates[block.parent] = {"state": "pending"}
    return updates


def _describe_changes(before: dict, after: dict, limit: int = 10) -> str:
    """Name added, changed and removed paths between two file-digest maps."""
    rows = [
        f"{'added' if name not in before else 'removed' if name not in after else 'changed'} {name}"
        for name in sorted(set(before) | set(after))
        if before.get(name) != after.get(name)
    ]
    more = f" (+{len(rows) - limit} more)" if len(rows) > limit else ""
    return ", ".join(rows[:limit]) + more


class BuildPublication:
    def __init__(self, target: Path, application: Path, *, failpoint=None, source_pins=None):
        self.target = target.resolve()
        self.application = application.resolve()
        self.failpoint = failpoint or (lambda phase: None)
        self.source_pins = source_pins
        if self.target.is_relative_to(self.application) or self.application.is_relative_to(
            self.target
        ):
            raise SpecificationError(
                "Refit candidate requires separate Target and application repositories"
            )
        from drydock.technology_stack import POSTGRES_RIGGING, stack_files

        if POSTGRES_RIGGING in stack_files(self.target):
            raise SpecificationError(
                "Refit candidate cannot recover PostgreSQL writes: isolated resource ownership is unavailable; the build remains incomplete"
            )
        self.speckit_sqlite = self._bound_sqlite_store()
        self._require_quiescent_sqlite()
        build_git.prepare(self.application)
        identity = _git_path(self.application, "drydock-build-identity.json")
        if identity.exists():
            value = json.loads(identity.read_text())
            self.build_id = (
                value["build_id"] if value["workspace"] == str(self.application) else str(uuid4())
            )
        else:
            self.build_id = str(uuid4())
        write_json_atomic(identity, {"build_id": self.build_id, "workspace": str(self.application)})
        self.state_path = self.target / "refit/builds" / f"{self.build_id}.json"
        self.journal_path = _git_path(self.application, "drydock-publication.json")
        self.active_path = _git_path(self.application, "drydock-active-candidate.json")
        self.recover()
        self.recover_candidate()
        self.state = (
            read_state(self.state_path)
            if self.state_path.exists()
            else {
                "schema_version": 1,
                "build_id": self.build_id,
                "workspace": str(self.application),
                "applied": {},
                "last_passing_commit": None,
                "publication_operation": None,
            }
        )
        # An initial HEAD is only a snapshot, never a passing baseline.
        if build_git.git(self.application, "diff", "--cached", "--name-only").strip():
            raise SpecificationError("Candidate build requires an unstaged application index")
        self.initial = files(self.application)
        self.initial_directories = directories(self.application)
        if (
            self.state.get("directories") is not None
            and sorted(self.initial_directories) != self.state["directories"]
        ):
            raise SpecificationError("Application directories differ from passing baseline")
        self.initial_head = build_git.head(self.application)
        self.initial_resources = {
            name: environment_digest(self.application / name) for name in (".venv", "venv")
        }
        if self.state.get("resources") is not None and resources_changed(
            self.state["resources"], self.initial_resources
        ):
            raise SpecificationError(
                "Application dependency environment changed since its passing baseline"
            )
        if (
            self.state["last_passing_commit"]
            and self.initial_head != self.state["last_passing_commit"]
        ):
            raise SpecificationError(
                "Application HEAD differs from its last passing acceptance run "
                f"({self.state['last_passing_commit'][:12]}); commit the changes and run "
                f"`drydock score ac` to rescore before Refit"
            )
        if self.state.get("files") is not None and self.initial != self.state["files"]:
            raise SpecificationError(
                "Application files differ from passing baseline: "
                + _describe_changes(self.state["files"], self.initial)
                + "; commit the changes and run `drydock score ac` to rescore before Refit"
            )
        if not self.state_path.exists():
            write_json_atomic(self.state_path, self.state)
        self.operation_id = str(uuid4())
        self.directory = _candidate_root(self.application, self.build_id) / self.operation_id
        self.candidate = self.directory / "application"
        self.candidate.mkdir(parents=True)
        for name in sorted(self.initial_directories):
            (self.candidate / name).mkdir(parents=True, exist_ok=True)
        for name in self.initial:
            dest = self.candidate / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(self.application / name, dest)
        if self.speckit_sqlite is not None:
            try:
                self._require_quiescent_sqlite()
                name = self.speckit_sqlite.relative_to(self.application).as_posix()
                if (
                    name in self.initial
                    and sha256((self.candidate / name).read_bytes()).hexdigest()
                    != self.initial[name]
                ):
                    raise SpecificationError("Spec Kit SQLite store changed during candidate copy")
            except (OSError, SpecificationError):
                shutil.rmtree(self.directory)
                raise
        # Environments are disposable; share the application's when the inputs match, otherwise
        # reproduce one from the candidate's own inputs.
        if not share_python_environment(self.candidate, self.application):
            synchronize_python_environment(
                self.candidate,
                required=any(value is not None for value in self.initial_resources.values()),
            )
        if (self.application / ".git").is_dir():
            shutil.copytree(
                self.application / ".git",
                self.candidate / ".git",
                ignore=shutil.ignore_patterns(
                    "drydock-candidates", "drydock-publication.json", "drydock-build-identity.json"
                ),
            )
        build_git.prepare(self.candidate)
        build_git.checkpoint(self.candidate, "Capture private candidate initial snapshot")
        self.registry = Registry.load(self.target)
        self.pending_pass = False
        self.last_gates = {}
        self.criteria = ()
        self.checks = ()
        self.versions = {}
        from drydock.criterion_history import freeze_verification_environment

        freeze_verification_environment(self.target)
        self.environment = verification_environment(self.target)
        self.baseline_manifest = None
        self.measured_files = None
        self.last_results = None
        self.last_executions = {}
        write_json_atomic(
            self.directory / "attempt.json",
            {
                "schema_version": 1,
                "build_id": self.build_id,
                "operation_id": self.operation_id,
                "initial_head": self.initial_head,
                "initial_files": self.initial,
                "phase": "candidate",
            },
        )

    def _bound_sqlite_store(self):
        revision = self.source_pins.revision if self.source_pins is not None else None
        if revision is None or not any(
            owner.path == "blueprint/DATABASE.md" for owner in revision.owners
        ):
            return None
        from drydock.database_apply import DEFAULT_DSN

        configured = (
            os.environ.get("DATABASE_URL") or os.environ.get("DATABASE_PATH") or DEFAULT_DSN
        )
        scheme, separator, location = configured.partition("://")
        if separator and scheme != "sqlite":
            raise SpecificationError(
                "Spec Kit SQLite publication requires a local application-owned store"
            )
        path = Path(location if separator else configured).expanduser()
        path = (self.application / path).resolve()
        if not path.is_relative_to(self.application):
            raise SpecificationError(
                "Spec Kit SQLite publication requires an application-owned store"
            )
        return path

    def _require_quiescent_sqlite(self, candidate=None):
        if self.speckit_sqlite is None:
            return
        store = (
            candidate / self.speckit_sqlite.relative_to(self.application)
            if candidate is not None
            else self.speckit_sqlite
        )
        # SQLite readers can leave a zero-byte WAL and a shared-memory index after
        # Score. They hold no rows. An outstanding transaction journal can hold state
        # absent from the main file and must never be silently left behind by a copy.
        for suffix in ("-wal", "-journal"):
            journal = Path(f"{store}{suffix}")
            try:
                has_data = journal.stat().st_size > 0
            except FileNotFoundError:
                has_data = False
            if has_data:
                raise SpecificationError(
                    "Spec Kit SQLite candidate requires a closed, checkpointed application store; "
                    "close active connections before retrying"
                )

    @contextmanager
    def resource_environment(self):
        saved = {name: os.environ.get(name) for name in ("DATABASE_URL", "DATABASE_PATH")}
        updates = {}
        for name, value in saved.items():
            if not value:
                continue
            if value.startswith(("postgres://", "postgresql://")):
                raise SpecificationError(
                    "Refit cannot recover the configured remote store; isolated resource ownership is unavailable"
                )
            prefix, separator, location = value.partition("://")
            raw = Path(location if separator else value).expanduser()
            if raw.is_absolute():
                if not raw.resolve().is_relative_to(self.application):
                    raise SpecificationError(
                        "Refit cannot recover the configured external SQLite store; use an application-owned disposable store"
                    )
                mapped = str(self.candidate / raw.resolve().relative_to(self.application))
                updates[name] = prefix + separator + mapped if separator else mapped
        os.environ.update(updates)
        try:
            yield
        finally:
            for name, value in saved.items():
                if value is None:
                    os.environ.pop(name, None)
                else:
                    os.environ[name] = value

    def reconcile_manifest(self):
        """Project this copy's owed revisions into the existing scheduler, including clones."""
        from drydock.manifest_edit import batch_set_block_fields

        updates = owed_block_updates(self.target, self.registry, self.state)
        if updates:
            batch_set_block_fields(self.target / "MANIFEST.md", updates)

    def append_criteria(self, rows):
        """Reuse source-transaction recovery so a torn ledger append can be replayed once."""
        if not rows:
            return
        from drydock.refit_transaction import Operation, RefitEnv, execute

        operation_id = str(uuid4())
        events = []
        for row in rows:
            events.append({
                "file": "criteria.jsonl",
                "record": {
                    **row,
                    "operation_id": operation_id,
                    "build_operation_id": self.operation_id,
                },
            })
        execute(
            self.target,
            Operation(
                operation_id=operation_id,
                kind="build-criteria",
                events=events,
                message="Record independent build criterion evidence",
            ),
            RefitEnv(failpoint=self.failpoint),
        )

    def import_terminal_statuses(self):
        """Carry existing repair-owned terminal statuses into persistent criterion identity."""
        from drydock.acceptance_status import TERMINAL_STATUSES, code_digest, read_acceptance_status

        known = read_acceptance_status(self.target / "evidence")
        history = reduce_criteria(read_records(self.target / "refit/criteria.jsonl"))
        for item, check in zip(self.criteria, self.checks, strict=True):
            status = known.get(item.criterion_id) or known.get(item.local_id)
            if (
                status is None
                or status.status not in TERMINAL_STATUSES
                or status.code_sha256 != code_digest(check.code)
            ):
                continue
            current = history.verification.get((
                item.criterion_id,
                item.revision_sha256,
                self.environment,
            ))
            previous = [
                row for key, row in history.verification.items() if key[0] == item.criterion_id
            ]
            changed_semantics = any(
                row["revision_sha256"] != item.revision_sha256 for row in previous
            )
            if changed_semantics and (
                current is None
                or datetime.fromisoformat(status.updated_at)
                <= datetime.fromisoformat(current["recorded_at"])
            ):
                from drydock.acceptance_status import invalidate_semantic_status

                cache_id = item.criterion_id if item.criterion_id in known else item.local_id
                invalidate_semantic_status(
                    self.target / "evidence", cache_id, code_sha256=status.code_sha256
                )
                continue  # Only the new semantic revision's cache is invalidated; history stays terminal.
            if previous and current is None:
                continue
            if current is not None:
                try:
                    if datetime.fromisoformat(status.updated_at) <= datetime.fromisoformat(
                        current["recorded_at"]
                    ):
                        continue
                except (TypeError, ValueError) as exc:
                    raise SpecificationError(
                        "Cannot reconcile undated terminal criterion evidence"
                    ) from exc
            if (
                item.criterion_id not in known
                and sum(other.local_id == item.local_id for other in self.criteria) != 1
            ):
                raise SpecificationError(
                    f"Ambiguous legacy terminal criterion ownership: {item.local_id}"
                )
            self.append_criteria(
                [
                    {
                        "schema_version": 1,
                        "event": "criterion",
                        "event_id": str(uuid4()),
                        "operation_id": self.operation_id,
                        "criterion_id": item.criterion_id,
                        "revision_sha256": item.revision_sha256,
                        "blueprint_id": item.blueprint_id,
                        "specification_revision": item.specification_revision,
                        "environment_sha256": self.environment,
                        "kind": "verification",
                        "recorded_at": now(),
                        "status": status.status,
                    }
                ],
            )
        history = reduce_criteria(read_records(self.target / "refit/criteria.jsonl"))
        for item in self.criteria:
            if any(
                key[:2] == (item.criterion_id, item.revision_sha256)
                and row["status"] == "UNFIXABLE"
                for key, row in history.verification.items()
            ):
                raise SpecificationError(
                    f"Required criterion is terminal UNFIXABLE: {item.local_id}; its semantic revision cannot re-enter repair"
                )

    def begin(self, steps):
        selected = {}
        for block in steps:
            names = block.fields.get("implements", ())
            if isinstance(names, str):
                names = (names,)
            for name in names:
                identity = self.registry.id_at_path(f"blueprint/{name}")
                if identity:
                    selected[identity] = self.registry.latest(identity)["revision"]
        if not selected:
            raise SpecificationError("Build step has no registered authored implementation owner")
        self.executed_owners = {self.registry.latest(identity)["core_id"] for identity in selected}
        self.versions = governing_versions(
            self.registry, applied=self.state["applied"], selected=selected
        )
        from drydock.service_contracts import consumption_snapshot

        # Validate consumed revisions before any model or application execution.
        self.step_consumption = {
            identity: consumption_snapshot(self.target, self.registry, identity, self.versions)
            for identity in self.executed_owners
        }
        from drydock.refit_conflicts import published_supersessions, retired_criteria

        supersessions = published_supersessions(self.target)
        self.retired = set(self.state.get("retired_criteria", ())) | retired_criteria(
            supersessions, self.versions
        )
        self.provisional = []
        self.criteria = select_governing(
            self.registry,
            applied=self.state["applied"],
            selected=selected,
            supersessions=supersessions,
            retired=self.retired,
        )
        # A step runs only the criteria of the Blueprint families it implements (each Core with
        # its tickets); other Blueprints proved theirs in earlier steps (Ed, 2026-11-03).
        self.criteria = tuple(
            item
            for item in self.criteria
            if self.registry.latest(item.blueprint_id)["core_id"] in self.executed_owners
        )
        loaded = load_governing(self.target, self.registry, self.criteria)
        self.checks = tuple(
            replace(loaded[item.criterion_id], check_id=item.criterion_id) for item in self.criteria
        )
        self.import_terminal_statuses()
        self.measured_files = None
        self.last_results = None
        self.last_executions = {}
        self.source_files = {
            str(path.relative_to(self.target)): sha256(path.read_bytes()).hexdigest()
            for path in (self.target / "blueprint").rglob("*")
            if path.is_file()
        }
        self.baseline_manifest = (self.target / "MANIFEST.md").read_bytes()
        self.step_files = files(self.candidate)
        self.step_directories = directories(self.candidate)
        if getattr(self, "snapshot", None) is not None:
            shutil.rmtree(self.snapshot, ignore_errors=True)  # the prior step is settled
        self.snapshot = self.directory / f"snapshot-{uuid4().hex}"
        for name in self.step_files:
            dest = self.snapshot / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(self.candidate / name, dest)
        self.step_head = build_git.head(self.candidate)
        self.pin = {
            "versions": self.versions,
            "executed_owners": sorted(self.executed_owners),
            "criteria": [vars(item) for item in self.criteria],
            "baseline": self.state,
            "manifest_sha256": sha256(self.baseline_manifest).hexdigest(),
        }
        write_json_atomic(self.directory / "pin.json", self.pin)
        write_json_atomic(
            self.active_path,
            {
                "schema_version": 1,
                "candidate": str(self.candidate),
                "previous_manifest": base64.b64encode(self.baseline_manifest).decode(),
                "allowed_manifests": [sha256(self.baseline_manifest).hexdigest()],
            },
        )
        from drydock.refit_measurement import MEASUREMENT_CONTEXT

        self.measurement_token = MEASUREMENT_CONTEXT.set({
            "execution_run_id": getattr(self, "run_id", self.operation_id),
            "phase": "existing_behavior",
            "build_id": self.build_id,
            "workspace": str(self.candidate.resolve()),
            "criteria": {item.criterion_id: vars(item) for item in self.criteria},
            "scope_blueprints": sorted({
                self.registry.latest(identity)["core_id"] for identity in selected
            }),
        })
        return self.checks

    def recover_candidate(self):
        if not self.active_path.exists():
            return
        row = json.loads(self.active_path.read_text())
        if row.get("schema_version") != 1:
            raise SpecificationError("Invalid interrupted candidate journal")
        manifest = self.target / "MANIFEST.md"
        if sha256(manifest.read_bytes()).hexdigest() not in row["allowed_manifests"]:
            raise SpecificationError(
                "Interrupted candidate Manifest changed concurrently; preserve and reconcile it"
            )
        manifest.write_bytes(base64.b64decode(row["previous_manifest"]))
        self.active_path.unlink()

    def manifest_update(self, update):
        """Journal the exact post-image before a Manifest state mutation becomes visible."""
        manifest = self.target / "MANIFEST.md"
        preview = self.directory / "MANIFEST.preview.md"
        preview.write_bytes(manifest.read_bytes())
        update(preview)
        row = json.loads(self.active_path.read_text())
        row["allowed_manifests"].append(sha256(preview.read_bytes()).hexdigest())
        write_json_atomic(self.active_path, row)
        preview.replace(manifest)

    def close(self):
        from drydock.refit_measurement import MEASUREMENT_CONTEXT

        MEASUREMENT_CONTEXT.set(None)
        self.active_path.unlink(missing_ok=True)

    def needs_verification(self, check):
        history = reduce_criteria(read_records(self.target / "refit/criteria.jsonl"))
        item = next(item for item in self.criteria if item.criterion_id == check.check_id)
        key = (item.criterion_id, item.revision_sha256, self.environment)
        terminal = any(
            key[:2] == prior_key[:2] and row["status"] == "UNFIXABLE"
            for prior_key, row in history.verification.items()
        )
        return not terminal and history.verification.get(key, {}).get("status") != "VALID"

    def verification(self, statuses):
        history = reduce_criteria(read_records(self.target / "refit/criteria.jsonl"))
        for item in self.criteria:
            key = (item.criterion_id, item.revision_sha256, self.environment)
            previous = next(
                (
                    row
                    for prior_key, row in history.verification.items()
                    if prior_key[:2] == key[:2] and row["status"] == "UNFIXABLE"
                ),
                history.verification.get(key),
            )
            fresh = statuses.get(item.criterion_id)
            # A vacuity verdict the current proof analysis no longer reaches is stale: record the
            # fresh classification instead of reusing it.
            if (
                previous is not None
                and previous["status"] == "ALWAYS_PASSES"
                and fresh is not None
                and fresh.status != "ALWAYS_PASSES"
            ):
                previous = None
            if previous is not None:
                if item.criterion_id in statuses:
                    statuses[item.criterion_id] = replace(
                        statuses[item.criterion_id], status=previous["status"]
                    )
                continue
            status = statuses.get(item.criterion_id)
            if status is None:
                continue
            self.append_criteria(
                [
                    {
                        "schema_version": 1,
                        "event": "criterion",
                        "event_id": str(uuid4()),
                        "operation_id": self.operation_id,
                        "criterion_id": item.criterion_id,
                        "revision_sha256": item.revision_sha256,
                        "blueprint_id": item.blueprint_id,
                        "specification_revision": item.specification_revision,
                        "environment_sha256": self.environment,
                        "kind": "verification",
                        "recorded_at": now(),
                        "status": status.status,
                    }
                ],
            )
        return statuses

    def events(self, results, kind, commit, run_id):
        by_id = {result.check_id: result for result in results}
        execution_environment = sha256(
            json.dumps(
                {
                    "verification_environment": self.environment,
                    "python": {
                        name: environment_digest(self.candidate / name)
                        for name in (".venv", "venv")
                    },
                    "declarations": {
                        name: sha256((self.candidate / name).read_bytes()).hexdigest()
                        for name in ("pyproject.toml", "uv.lock", "go.mod", "go.sum")
                        if (self.candidate / name).is_file()
                    },
                },
                sort_keys=True,
            ).encode()
        ).hexdigest()
        rows = []
        for item in self.criteria:
            result = by_id.get(item.criterion_id)
            outcome = getattr(
                result, "outcome", "PASS" if result and result.passed else "UNVERIFIED"
            )
            if (
                result
                and (getattr(result, "skipped", False) or getattr(result, "error", None))
                and outcome == "PASS"
            ):
                outcome = "UNVERIFIED"
            row = {
                "schema_version": 1,
                "event": "criterion",
                "event_id": str(uuid4()),
                "operation_id": self.operation_id,
                "criterion_id": item.criterion_id,
                "revision_sha256": item.revision_sha256,
                "blueprint_id": item.blueprint_id,
                "specification_revision": item.specification_revision,
                "environment_sha256": self.environment,
                "kind": kind,
                "recorded_at": now(),
                "build_id": self.build_id,
                "run_id": run_id,
                "application_commit": commit,
                "outcome": outcome,
                "execution_environment_sha256": execution_environment,
            }
            if kind == "existing_behavior":
                row["is_existing_behavior"] = outcome == "PASS"
                reused = getattr(self, "reused_baselines", {}).get(item.criterion_id)
                if reused:
                    # The measured run is the earlier execution; its traces stay its evidence.
                    row["reused_from"] = reused["event_id"]
            if kind == "execution":
                row["element_delta"] = self.delta_reference
                carried = getattr(self, "reused_executions", {}).get(item.criterion_id)
                if carried:
                    row["reused_from"] = carried["event_id"]
                    reused = carried
            if kind in {"execution", "existing_behavior"} and "reused_from" in row:
                # Traces stay the evidence of the run that measured them.
                row["measured_run_id"] = reused.get("measured_run_id", reused["run_id"])
                row["measured_commit"] = reused.get("measured_commit", reused["application_commit"])
                row["measurement_runs"] = list(reused.get("measurement_runs", ()))
            elif kind in {"execution", "existing_behavior"}:
                from drydock.refit_measurement import read_measurements

                row["measurement_runs"] = [
                    trace["run_id"]
                    for trace in read_measurements(self.target)
                    if trace["criterion_id"] == item.criterion_id
                    and trace["application_commit"] == commit
                    and trace["build_id"] == self.build_id
                    and trace.get("execution_run_id") == run_id
                    and trace.get("phase") == kind
                ]
            rows.append(row)
        self.append_criteria(rows)
        if kind == "execution":
            self.recorded_executions = {row["criterion_id"]: row for row in rows}

    def known_baselines(self, checks):
        """Reuse recorded results for criteria whose revision and code have not changed.

        The previous build's final execution of a criterion against the last passing commit is
        the baseline result for this build: re-running it measures the same code again. Only
        new or revised criteria still need a pre-build run.
        """
        from drydock.acceptance import AcceptanceObservation
        from drydock.run_stats import add

        commit = self.state.get("last_passing_commit")
        if not commit:
            return {}
        revisions = {item.criterion_id: item.revision_sha256 for item in self.criteria}
        latest = {}
        for row in read_records(self.target / "refit/criteria.jsonl"):
            if (
                row.get("kind") in {"execution", "existing_behavior"}
                and row.get("application_commit") == commit
                and row.get("build_id") == self.build_id
                and row.get("environment_sha256") == self.environment
                and row.get("revision_sha256") == revisions.get(row.get("criterion_id"))
                and row.get("outcome") in {"PASS", "FAIL"}
            ):
                latest[row["criterion_id"]] = row
        known = {
            check.check_id: AcceptanceObservation(
                check.check_id,
                check.source,
                check.intent,
                latest[check.check_id]["outcome"] == "PASS",
                0 if latest[check.check_id]["outcome"] == "PASS" else 1,
                "",
                "",
                intent_lines=getattr(check, "intent_lines", ()),
            )
            for check in checks
            if check.check_id in latest
        }
        self.reused_baselines = {key: latest[key] for key in known}
        add(checks_reused=len(known))
        return known

    def observe(self, results, run_id):
        if self.state["last_passing_commit"]:
            self.events(results, "existing_behavior", self.state["last_passing_commit"], run_id)

    def record(self, results, run_id):
        commit = build_git.head(self.candidate)
        if commit:
            from drydock.refit_measurement import element_deltas

            path = self.target / "refit/traces/deltas" / f"{uuid4().hex}.json"
            write_json_atomic(
                path,
                {
                    "schema_version": 1,
                    "build_id": self.build_id,
                    "run_id": run_id,
                    "before_commit": self.step_head,
                    "application_commit": commit,
                    "changes": element_deltas(self.candidate, self.step_head, commit),
                },
            )
            self.delta_reference = str(path.relative_to(self.target))
            self.events(results, "execution", commit, run_id)

    def review(self, results, run_id, *, runner=None, model=None, llm=None, on_text=None):
        from drydock.refit_conflicts import filter_conflicts, review_conflicts
        from drydock.refit_measurement import element_deltas, read_measurements

        self.record(results, run_id)
        self.provisional = []
        pairs = filter_conflicts(
            self.registry,
            self.criteria,
            read_records(self.target / "refit/criteria.jsonl"),
            read_measurements(self.target),
            build_id=self.build_id,
            run_id=run_id,
            commit=build_git.head(self.candidate),
            baseline_commit=self.state["last_passing_commit"],
            changes=element_deltas(self.candidate, self.step_head, build_git.head(self.candidate)),
        )
        if not pairs:
            return
        decisions = review_conflicts(
            pairs,
            {check.check_id: check for check in self.checks},
            target=self.target,
            runner=runner,
            model=model,
            llm=llm,
            on_text=on_text,
        )
        supplied = {pair["pair_id"]: pair for pair in pairs}
        for decision in decisions:
            if decision["verdict"] != "incompatible":
                continue
            pair = supplied[decision["pair_id"]]
            earlier, later = pair["earlier"], pair["later"]
            self.provisional.append({
                "schema_version": 1,
                "event": "criterion",
                "kind": "supersession",
                "event_id": str(uuid4()),
                "operation_id": self.operation_id,
                "publication_operation": self.operation_id,
                "build_id": self.build_id,
                "criterion_id": earlier["criterion_id"],
                "revision_sha256": earlier["revision_sha256"],
                "blueprint_id": earlier["blueprint_id"],
                "specification_revision": earlier["specification_revision"],
                "environment_sha256": self.environment,
                "recorded_at": now(),
                "replacement_criterion_id": later["criterion_id"],
                "replacement_revision_sha256": later["revision_sha256"],
                "replacement_blueprint_id": later["blueprint_id"],
                "replacement_specification_revision": later["specification_revision"],
                "pair_id": pair["pair_id"],
                "rationale": decision["rationale"],
                "evidence_refs": decision["evidence_refs"],
                "state": "SUPERSEDED",
            })
        write_json_atomic(
            self.directory / "conflict-review.json",
            {
                "schema_version": 1,
                "application_commit": build_git.head(self.candidate),
                "pairs": pairs,
                "decisions": decisions,
                "provisional": self.provisional,
            },
        )
        if on_text:
            on_text(
                f"refit conflict review: {len(pairs)} pair(s), {len(self.provisional)} provisional retirement(s)"
            )

    def passing_defects(self, results, gates, *, on_excluded=None):
        """Explain every unmet publication precondition without changing its evidence."""
        by_id = {result.check_id: result for result in results}
        retired = {row["criterion_id"] for row in self.provisional}
        required = tuple(item for item in self.criteria if item.criterion_id not in retired)
        defects = [] if required else ["governing criterion set is empty"]
        history = reduce_criteria(read_records(self.target / "refit/criteria.jsonl"))
        excluded = []
        for item in required:
            identity = item.criterion_id
            status = history.verification.get(
                (identity, item.revision_sha256, self.environment), {}
            ).get("status")
            unfixable = any(
                key[:2] == (identity, item.revision_sha256) and row["status"] == "UNFIXABLE"
                for key, row in history.verification.items()
            )
            if status in PREPASSED_STATUSES and not unfixable:
                excluded.append(f"{item.local_id} ({identity}): {status}")
                continue
            result = by_id.get(identity)
            if result is None:
                defects.append(f"{identity}: execution missing")
            elif result.outcome != "PASS" or result.skipped:
                defects.append(
                    f"{identity}: execution {result.outcome}: {result.error or 'not passing'}"
                )
            if status != "VALID":
                defects.append(
                    f"{identity}: verification {status or 'missing'} for pinned revision/environment"
                )
            if unfixable:
                defects.append(f"{identity}: verification UNFIXABLE for pinned revision")
        if excluded and on_excluded is not None:
            for criterion in excluded:
                on_excluded(f"warning: {criterion}; excluded from publication proof")
        if (
            excluded
            and len(excluded) == len(required)
            and not any(gate.passed for gate in gates.values())
        ):
            defects.append(
                "No usable publication proof: every criterion passed without proving behavior "
                "and no independent governed gate passed. Excluded criteria: " + "; ".join(excluded)
            )
        for identity, gate in gates.items():
            if not gate.passed:
                defects.append(f"{identity}: governed gate not passing")
        return tuple(defects)

    def passes(self, results, gates, *, on_excluded=None):
        passing = not self.passing_defects(results, gates, on_excluded=on_excluded)
        if passing:
            self.last_gates = gates
            self.last_results = tuple(results)
            self.last_executions = dict(getattr(self, "recorded_executions", {}))
            self.measured_files = files(self.candidate)
        return passing

    def restore_attempt(self):
        # Failed commits stay reachable by a ref. Restore only this private candidate.
        current = build_git.head(self.candidate)
        if current:
            self.failed_diff = build_git.git(
                self.candidate, "diff", self.step_head or current, current, "--"
            )
            (self.directory / f"failed-{current}.diff").write_text(self.failed_diff)
            build_git.git(
                self.candidate, "update-ref", f"refs/drydock/failed/{uuid4().hex}", current
            )
        if self.step_head:
            build_git.git(self.candidate, "reset", "--hard", self.step_head)
        for name in set(files(self.candidate)) - set(self.step_files):
            (self.candidate / name).unlink()
        # Restore ignored outputs as well as tracked ones from the previous passing copy.
        if self.speckit_sqlite is not None:
            private_store = self.candidate / self.speckit_sqlite.relative_to(self.application)
            for suffix in ("-wal", "-shm", "-journal"):
                Path(f"{private_store}{suffix}").unlink(missing_ok=True)
        for name, digest in self.step_files.items():
            source = self.snapshot / name
            if source.exists() and sha256(source.read_bytes()).hexdigest() == digest:
                dest = self.candidate / name
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, dest)

        for name in sorted(
            directories(self.candidate) - self.step_directories,
            key=lambda name: (-name.count("/"), name),
        ):
            path = self.candidate / name
            if path.exists():
                shutil.rmtree(path)
        for name in self.step_directories:
            (self.candidate / name).mkdir(parents=True, exist_ok=True)
        for name in (".venv", "venv"):
            path = self.candidate / name
            if path.is_symlink():
                path.unlink()
            elif path.exists():
                shutil.rmtree(path)
        if not share_python_environment(self.candidate, self.application):
            synchronize_python_environment(self.candidate)

    def publish(self):
        self._require_quiescent_sqlite()
        self._require_quiescent_sqlite(self.candidate)
        if build_git.git(self.application, "diff", "--cached", "--name-only").strip():
            raise SpecificationError(
                "Application index changed concurrently; staged work preserved"
            )
        if self.measured_files is None or files(self.candidate) != self.measured_files:
            raise SpecificationError("Candidate has no unchanged passing governing measurement")
        for name, digest in self.source_files.items():
            path = self.target / name
            if not path.is_file() or sha256(path.read_bytes()).hexdigest() != digest:
                raise SpecificationError(f"Pinned Blueprint changed during execution: {name}")
        current = files(self.application)
        if current != self.initial:
            raise SpecificationError(
                "Published application changed concurrently during the build: "
                + _describe_changes(self.initial, current)
                + f"; build work belongs in the candidate {self.candidate}; candidate preserved"
            )
        if (
            directories(self.application) != self.initial_directories
            or build_git.head(self.application) != self.initial_head
        ):
            raise SpecificationError("Application changed concurrently; candidate preserved")
        post = files(self.candidate)
        changed = sorted(
            name
            for name in set(self.initial) | set(post)
            if self.initial.get(name) != post.get(name)
        )
        environment_sync = locked_python_environment(self.candidate)
        for name, pre in self.initial_resources.items():
            if environment_digest(self.application / name) != pre:
                raise SpecificationError(
                    f"Application dependency environment changed concurrently: {name}"
                )
        consumed = {**self.state.get("consumed_contracts", {}), **self.step_consumption}
        state = {
            **self.state,
            "consumed_contracts": consumed,
            "applied": self.versions,
            "retired_criteria": sorted(
                self.retired | {event["criterion_id"] for event in self.provisional}
            ),
            "last_passing_commit": build_git.head(self.candidate),
            "last_step": {
                "operation_id": self.operation_id,
                "application_commit": build_git.head(self.candidate),
                "versions": self.versions,
                "supersessions": [event["event_id"] for event in self.provisional],
                "consumed_contracts": consumed,
                "governing": [
                    vars(item)
                    for item in self.criteria
                    if item.criterion_id
                    not in {event["criterion_id"] for event in self.provisional}
                ],
            },
            "publication_operation": self.operation_id,
            "files": post,
            "directories": sorted(directories(self.candidate)),
            "resources": self.initial_resources,
        }
        source_revision = self.source_pins.revision if self.source_pins is not None else None
        if source_revision is not None and source_revision.accepted_by(state["applied"]):
            state["speckit_accepted_source"] = source_revision.source_id
        ledger = self.target / "refit/criteria.jsonl"
        before = ledger.read_bytes() if ledger.exists() else b""
        from drydock.refit_records import validate_record

        for event in self.provisional:
            validate_record(event, source="publication supersession")
        after = before + b"".join(
            (json.dumps(event, sort_keys=True) + "\n").encode() for event in self.provisional
        )
        journal = {
            "schema_version": 2,
            "phase": "prepared",
            "criteria_before": base64.b64encode(before).decode(),
            "criteria_after": base64.b64encode(after).decode(),
            "state": state,
            "prior_state": self.state,
            "resources": self.initial_resources,
            "environment_sync": environment_sync,
            "candidate": str(self.candidate),
            "initial": self.initial,
            "initial_directories": sorted(self.initial_directories),
            "post_directories": sorted(directories(self.candidate)),
            "post": post,
            "initial_head": self.initial_head,
            "changed": changed,
            "manifest": base64.b64encode((self.target / "MANIFEST.md").read_bytes()).decode(),
            "previous_manifest": base64.b64encode(self.baseline_manifest).decode(),
            "target_head": build_git.head(self.target),
            "governing": self.pin,
            "measured_files": self.measured_files,
            "source_files": self.source_files,
        }
        if self.source_pins is not None:
            self.source_pins.verify()
            journal["speckit"] = {
                "root": str(self.source_pins.root),
                "digests": dict(self.source_pins.digests),
                "revision": source_revision.payload() if source_revision is not None else None,
            }
        write_json_atomic(self.journal_path, journal)
        self.failpoint("prepared")
        self.recover()
        self.state = read_state(self.state_path)
        self.initial = files(self.application)
        self.initial_directories = directories(self.application)
        self.initial_head = build_git.head(self.application)
        self.initial_resources = {
            name: environment_digest(self.application / name) for name in (".venv", "venv")
        }
        self.baseline_manifest = None

    def discard_superseded_speckit(self, row, binding, previous_revision):
        """An untouched prepared candidate can yield to a newer journaled Refit."""
        if (
            row["phase"] != "prepared"
            or previous_revision is None
            or self.source_pins is None
            or self.source_pins.revision is None
            or str(self.source_pins.root) != binding["root"]
            or self.source_pins.revision == previous_revision
        ):
            return False
        old_owners = {owner.identity: owner.revision for owner in previous_revision.owners}
        new_owners = {owner.identity: owner.revision for owner in self.source_pins.revision.owners}
        if (
            not old_owners.keys() <= new_owners.keys()
            or (
                new_owners == old_owners
                and self.source_pins.revision.source_id != previous_revision.source_id
            )
            or any(new_owners[identity] < version for identity, version in old_owners.items())
            or files(self.application) != row["initial"]
            or directories(self.application) != set(row["initial_directories"])
            or build_git.head(self.application) != row["initial_head"]
            or read_state(self.state_path) != row["prior_state"]
            or any(
                environment_digest(self.application / name) != digest
                for name, digest in row["resources"].items()
            )
        ):
            return False
        from drydock.speckit_revisions import verify_owner_registry

        self.source_pins.verify()
        verify_owner_registry(self.target, self.source_pins.revision)
        self.journal_path.unlink()
        self.active_path.unlink(missing_ok=True)
        return True

    def recover(self):
        if not self.journal_path.exists():
            return
        if build_git.git(self.application, "diff", "--cached", "--name-only").strip():
            raise SpecificationError(
                "Publication recovery refused concurrent staged application work"
            )
        row = json.loads(self.journal_path.read_text())
        if row.get("schema_version") != 2 or row.get("phase") not in {
            "prepared",
            "files",
            "environment",
            "application",
            "complete",
        }:
            raise SpecificationError("Invalid build publication journal")
        candidate = Path(row["candidate"])
        roots = (
            _candidate_root(self.application, self.build_id),
            _git_path(self.application, "drydock-candidates"),  # in-flight older journals
        )
        if not any(candidate.resolve().is_relative_to(root.resolve()) for root in roots):
            raise SpecificationError("Invalid candidate publication ownership")
        if row["state"]["build_id"] != self.build_id or row["state"]["workspace"] != str(
            self.application
        ):
            raise SpecificationError("Invalid publication build identity")
        if (
            row["post"] != row["measured_files"]
            or row["state"]["applied"] != row["governing"]["versions"]
            or row["state"].get("consumed_contracts", {})
            != row["state"].get("last_step", {}).get("consumed_contracts", {})
        ):
            raise SpecificationError("Publication state differs from its passing evidence")
        binding = row.get("speckit")
        source_revision = None
        if binding is not None:
            from drydock.speckit_revisions import binding_revision

            source_revision = binding_revision(binding.get("revision"))
        if source_revision is not None:
            accepted = row["prior_state"].get("speckit_accepted_source")
            if source_revision.accepted_by(row["state"]["applied"]):
                accepted = source_revision.source_id
            if row["state"].get("speckit_accepted_source") != accepted:
                raise SpecificationError(
                    "Publication accepted Spec Kit source differs from applied owners"
                )
            if self.discard_superseded_speckit(row, binding, source_revision):
                return
        if "executed_owners" in row["governing"]:
            from drydock.service_contracts import consumption_snapshot

            recovery_registry = Registry.load(self.target)
            expected_consumption = dict(row["prior_state"].get("consumed_contracts", {}))
            for identity in row["governing"]["executed_owners"]:
                expected_consumption[identity] = consumption_snapshot(
                    self.target, recovery_registry, identity, row["governing"]["versions"]
                )
            if row["state"].get("consumed_contracts") != expected_consumption:
                raise SpecificationError(
                    "Publication consumed contracts differ from pinned evidence"
                )
        for name, digest in row["source_files"].items():
            path = self.target / name
            if not path.is_file() or sha256(path.read_bytes()).hexdigest() != digest:
                raise SpecificationError(f"Publication pinned source changed: {name}")
        ledger = self.target / "refit/criteria.jsonl"
        before = base64.b64decode(row.get("criteria_before", ""))
        after = base64.b64decode(row.get("criteria_after", ""))
        if "criteria_after" in row:
            current_ledger = ledger.read_bytes() if ledger.exists() else b""
            if current_ledger not in (before, after):
                raise SpecificationError("Publication criterion ledger changed concurrently")
            reduce_criteria(json.loads(line) for line in after.splitlines() if line.strip())
        current = files(self.application)
        if directories(self.application) - (
            set(row["initial_directories"]) | set(row["post_directories"])
        ):
            raise SpecificationError("Publication directories changed concurrently")
        # Every owned file must still be either its evidenced pre-image or post-image.
        for name in set(current) | set(row["initial"]) | set(row["post"]):
            if current.get(name) not in {row["initial"].get(name), row["post"].get(name)}:
                raise SpecificationError(
                    f"Publication recovery refused concurrent application change: {name}"
                )
        if row["phase"] != "prepared" and current != row["post"]:
            raise SpecificationError("Publication completed file image changed concurrently")
        manifest = self.target / "MANIFEST.md"
        expected = {base64.b64decode(row["manifest"]), base64.b64decode(row["previous_manifest"])}
        if manifest.read_bytes() not in expected:
            raise SpecificationError("Publication recovery refused concurrent Manifest change")
        if build_git.head(self.application) not in {
            row["initial_head"],
            row["state"]["last_passing_commit"],
        }:
            raise SpecificationError("Publication recovery refused concurrent application HEAD")
        for name, digest in row["resources"].items():
            if environment_digest(self.application / name) != digest:
                raise SpecificationError(
                    f"Publication dependency environment changed concurrently: {name}"
                )
        if row["phase"] == "prepared":
            self._require_quiescent_sqlite(candidate)
            if build_git.head(self.target) != row["target_head"]:
                raise SpecificationError("Publication recovery refused concurrent Target HEAD")
            if current == row["initial"] and binding is not None:
                from drydock.speckit import BuildPins, SpecKitDrift

                pins = BuildPins(
                    self.target,
                    Path(binding["root"]),
                    tuple(sorted(binding["digests"].items())),
                    source_revision,
                )
                try:
                    pins.verify()
                except SpecKitDrift:
                    self.recover_candidate()
                    self.journal_path.unlink()
                    raise
            for name in row["changed"]:
                dest = self.application / name
                if name not in row["post"]:
                    dest.unlink(missing_ok=True)
                else:
                    source = candidate / name
                    if sha256(source.read_bytes()).hexdigest() != row["post"][name]:
                        raise SpecificationError(f"Candidate changed before publication: {name}")
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(source, dest)
            for name in row["post_directories"]:
                (self.application / name).mkdir(parents=True, exist_ok=True)
            for name in sorted(
                set(row["initial_directories"]) - set(row["post_directories"]), reverse=True
            ):
                path = self.application / name
                if path.exists():
                    path.rmdir()
            row["phase"] = "files"
            write_json_atomic(self.journal_path, row)
            self.failpoint("files")
        if row["phase"] == "files" and build_git.head(self.target) != row["target_head"]:
            raise SpecificationError("Publication recovery refused concurrent Target HEAD")
        if row["phase"] == "files":
            # The journal remains pending until uv completes. A failed sync may have changed
            # disposable tool state: record that image so recovery detects later operator edits.
            try:
                if row["environment_sync"]:
                    synchronize_python_environment(self.application, required=True)
            finally:
                row["resources"] = {
                    name: environment_digest(self.application / name) for name in row["resources"]
                }
                write_json_atomic(self.journal_path, row)
            row["state"]["resources"] = row["resources"]
            row["phase"] = "environment"
            write_json_atomic(self.journal_path, row)
            self.failpoint("environment")
        if row["phase"] == "environment":
            commit = row["state"]["last_passing_commit"]
            build_git.git(self.application, "fetch", "--no-tags", str(candidate), commit)
            build_git.git(self.application, "reset", "--mixed", commit)
            row["phase"] = "application"
            write_json_atomic(self.journal_path, row)
            self.failpoint("application")
        if row["phase"] == "application":
            current_head = build_git.head(self.target)
            if current_head != row["target_head"]:
                subject = build_git.git(self.target, "log", "-1", "--format=%B")
                parent = build_git.git(self.target, "rev-parse", "HEAD^").strip()
                if (
                    f"Refit-Publication: {row['state']['publication_operation']}" not in subject
                    or parent != row["target_head"]
                ):
                    raise SpecificationError("Publication recovery refused concurrent Target HEAD")
            manifest.write_bytes(base64.b64decode(row["manifest"]))
            if "criteria_after" in row:
                temporary = ledger.with_suffix(".publication.tmp")
                temporary.write_bytes(after)
                temporary.replace(ledger)
            write_json_atomic(self.state_path, row["state"])
            target_git.commit_evidence_paths(
                self.target,
                [
                    "MANIFEST.md",
                    str(self.state_path.relative_to(self.target)),
                    "refit/criteria.jsonl",
                ],
                "Publish verified Refit build baseline\n\nRefit-Publication: "
                + row["state"]["publication_operation"],
            )
            row["phase"] = "complete"
            write_json_atomic(self.journal_path, row)
            self.failpoint("complete")
        self.journal_path.unlink()
        self.active_path.unlink(missing_ok=True)

    def finish(self):
        if not self.pending_pass:
            return
        # The deterministic epilogue can materialize README/environment files. Recheck the
        # completed candidate including those owner writes before publishing the final step.
        from drydock.acceptance import run_programmatic_acceptance
        from drydock.acceptance_contract import run_gate

        reuse = self.last_results is not None and files(self.candidate) == self.measured_files
        if reuse:
            # Nothing changed since the passing verification: its results, traces and conflict
            # decisions are this tree's. Record them at the final commit without re-measuring.
            results, gates = self.last_results, self.last_gates
        else:
            # Recheck the measured criteria. Excluded criteria remain diagnostic on this tree.
            measured = {result.check_id for result in self.last_results or () if not result.skipped}
            results = run_programmatic_acceptance(
                tuple(check for check in self.checks if check.check_id in measured),
                build_dir=self.candidate,
                target_dir=self.target,
                blueprint_dir=self.target / "blueprint",
                strict_target=True,
            )
            gates = {
                identity: run_gate(gate.name, gate.argv, build_dir=self.candidate)
                for identity, gate in self.last_gates.items()
            }
        if reuse:
            self.reused_executions = self.last_executions
            try:
                self.record(results, self.run_id)
            finally:
                self.reused_executions = {}
        else:
            self.review(results, self.run_id, **self.review_options)
        if not self.passes(results, gates):
            detail = "\n".join(self.passing_defects(results, gates))
            self.recover_candidate()
            raise SpecificationError(
                "Final candidate failed independent governing verification; "
                f"prior passing state preserved.\n{detail}"
            )
        self.publish()
        self.pending_pass = False

    def abandon(self):
        from drydock.refit_measurement import MEASUREMENT_CONTEXT

        MEASUREMENT_CONTEXT.set(None)
        self.cleanup()

    def cleanup(self) -> int:
        """Delete every candidate except one a publication journal or active record still names.

        A candidate is a working copy for one Build run. Once its steps published or were
        discarded nothing reads it again; only crash recovery of an in-flight publication does.
        """
        keep = set()
        for marker in (self.journal_path, self.active_path):
            if not marker.exists():
                continue
            try:
                keep.add(Path(json.loads(marker.read_text())["candidate"]).resolve().parent)
            except (OSError, ValueError, KeyError, TypeError):
                return 0  # an unreadable recovery record is recovery's to judge; remove nothing
        removed = 0
        for root in (
            _candidate_root(self.application, self.build_id),
            _git_path(self.application, "drydock-candidates"),
        ):
            for path in sorted(root.iterdir()) if root.is_dir() else ():
                if path.is_dir() and path.resolve() not in keep:
                    shutil.rmtree(path, ignore_errors=True)
                    removed += 1
        if removed:
            print(
                f"cleanup: removed {removed} temporary build working {'copies' if removed != 1 else 'copy'}"
            )
        return removed
