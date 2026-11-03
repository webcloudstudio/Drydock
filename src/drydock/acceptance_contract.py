"""Governed acceptance commands: the oracles Drydock trusts to decide state.

The problem this exists for. A build's acceptance criteria are written by the same model that
writes the implementation, in the same call, before any code exists — and it writes the input, the
expected output, and the code that must satisfy them. When such a criterion fails, no analysis can
recover whether the criterion or the product is at fault, because both came from one author with
one set of assumptions. Drydock spent a long time trying to recover it anyway, from the criterion's
text, and every attempt was a heuristic that failed correct builds.

Authority cannot be inferred from an artifact the model wrote. It has to come from data the model
does not author:

* the **full gate** — one command that decides whether the project is acceptable;
* optional **story gates** — one command per story, deciding whether that story's slice is done.

Both are argv arrays Drydock executes directly. It does not generate a wrapper and then inspect the
wrapper's text: a criterion that declares ``Suite:`` or mentions ``sources/`` proves nothing, since
a model can type either string.

The two live in different files because they are different things. ``ACCEPTANCE.json`` in the
Target root carries ``full`` alone — one whole-project release gate, which is not a story. Story
gates are one column of ``STORY_GUIDANCE.json`` (see ``drydock.story_guidance``), whose subject is
the story list rather than acceptance, and only its Commander-provenance entries are oracles.
Both files are Commander-owned and appear in ``RESERVED_ARTIFACTS`` so no LLM-assisted command may
write them; ``drydock uat`` seeds them from the fixture's own declaration, exactly as it seeds
``SEA_TRIALS.md`` and ``TECHNOLOGY_STACK.md``.

Where no contract exists, nothing here blocks anything. Model-authored criteria still run and still
drive the repair loop; their blocks close ``closed/implemented`` rather than ``closed/verified``,
because "verified" is a claim about an oracle and there was none.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

from drydock.child_sandbox import CaptureOverflow, run_bounded
from drydock.config import get_capture_output_limit_mb, get_sandbox_mem_limit_mb
from drydock.errors import SpecificationError
from drydock.story_guidance import guidance_from_config, load_guidance

#: The Commander-owned release gate, in the Target root beside ``SEA_TRIALS.md``.
FILENAME = "ACCEPTANCE.json"

#: A governed gate runs a whole conformance suite, not a unit test.
GATE_TIMEOUT_SECONDS = 1800

#: The exit status a governed command uses to say it could not run. Drydock's own commands reserve
#: 2 for a usage error, and the shipped gate scripts follow it, so a gate is held to the same
#: contract. A Commander-supplied command that means something else by 2 is misread as a kit fault
#: rather than a product failure -- the safe direction, since a kit fault never fails a release.
GATE_USAGE_EXIT = 2

# The three things a gate execution can mean. The distinction is the point: a command that ran and
# reported failure is evidence about the product, while a command that could not run is evidence
# about the kit and must never be charged to the build.
OUTCOME_PASS = "PASS"
OUTCOME_FAIL = "FAIL"
OUTCOME_ERROR = "ERROR"


@dataclass(frozen=True)
class GateResult:
    """One governed command execution, classified and fully recorded.

    Every field a later reader needs to confirm the verdict was produced by the command it claims,
    against the artifact it claims. Without the identity fields, "the same authoritative suite"
    is an assumption rather than a fact.
    """

    name: str
    outcome: str
    argv: tuple[str, ...]
    return_code: int | None = None
    stdout: str = ""
    stderr: str = ""
    duration_ms: int = 0
    detail: str = ""
    timed_out: bool = False
    build_identity: str = ""

    @property
    def passed(self) -> bool:
        return self.outcome == OUTCOME_PASS

    @property
    def blocks(self) -> bool:
        """Only a product failure blocks. A kit fault is reported and never charged."""
        return self.outcome == OUTCOME_FAIL

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "outcome": self.outcome,
            "argv": list(self.argv),
            "return_code": self.return_code,
            "duration_ms": self.duration_ms,
            "detail": self.detail,
            "timed_out": self.timed_out,
            "build_identity": self.build_identity,
            "stdout": self.stdout,
            "stderr": self.stderr,
        }

    @property
    def rendered(self) -> str:
        argv = " ".join(self.argv)
        suffix = f" — {self.detail}" if self.detail else ""
        return f"{self.name}: {self.outcome} (exit {self.return_code}) · {argv}{suffix}"


@dataclass(frozen=True)
class AcceptanceContract:
    """The governed oracles for one Target. Absent file means an empty contract, never an error."""

    full: tuple[str, ...] = ()
    story_gates: dict[str, tuple[str, ...]] = field(default_factory=dict)
    source: str = ""

    @property
    def declared(self) -> bool:
        return bool(self.full or self.story_gates)

    def story_gate_for(self, *story_ids: str) -> tuple[str, tuple[str, ...]] | None:
        """Return the first declared story gate among ``story_ids``, or ``None``.

        A block may expose its generated story id plus stable analyzed ids from ``covers:``;
        the first selector with a governed gate owns the block's verdict. Callers put stable
        selectors first so a Commander-owned identity wins over a generated implementation id.
        """
        for story_id in story_ids:
            argv = self.story_gates.get(story_id)
            if argv:
                return story_id, argv
        return None


def _argv(value: object, *, where: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not value:
        raise SpecificationError(f"{FILENAME}: {where} must be a non-empty argv list")
    if not all(isinstance(item, str) and item for item in value):
        raise SpecificationError(f"{FILENAME}: {where} argv entries must be non-empty strings")
    return tuple(value)


def load_contract(target_dir: Path) -> AcceptanceContract:
    """Read the Target's governed oracles, or an empty contract when none are declared.

    ``full`` comes from ``ACCEPTANCE.json``. Story gates come from ``STORY_GUIDANCE.json``, and
    only its Commander-provenance entries qualify: a gate Drydock derived is a criterion the model
    effectively authored, so it drives repair like any other criterion but cannot confer
    ``closed/verified``.
    """
    path = target_dir / FILENAME
    full: tuple[str, ...] = ()
    source = ""
    if path.is_file():
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise SpecificationError(f"{FILENAME} is not readable JSON: {exc}") from exc
        if not isinstance(payload, dict):
            raise SpecificationError(f"{FILENAME} must contain a JSON object")
        full = _argv(payload["full"], where="full") if payload.get("full") is not None else ()
        source = str(path)
    guidance = load_guidance(target_dir)
    return AcceptanceContract(
        full=full,
        story_gates=guidance.governed_gates,
        source=source or guidance.source,
    )


def write_contract(target_dir: Path, contract: AcceptanceContract) -> Path:
    """Persist the release gate into the Target. Used by ``drydock uat`` to seed from a fixture.

    Story gates are not written here; they belong to ``STORY_GUIDANCE.json`` and are written by
    ``drydock.story_guidance.write_guidance``.
    """
    path = target_dir / FILENAME
    payload: dict[str, object] = {}
    if contract.full:
        payload["full"] = list(contract.full)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8", newline="\n")
    return path


def contract_from_config(payload: object, *, where: str) -> AcceptanceContract:
    """Build a contract from a fixture's ``acceptance`` block. Rejects a malformed declaration.

    A fixture declares story gates under ``story_guidance`` (or the retired ``stages`` key); both
    are Commander-supplied because a kit input precedes every Drydock command.
    """
    if payload is None:
        return AcceptanceContract()
    if not isinstance(payload, dict):
        raise SpecificationError(f"{where}: acceptance must be an object")
    full = _argv(payload["full"], where=f"{where}.full") if payload.get("full") is not None else ()
    guidance = guidance_from_config(payload, where=where)
    return AcceptanceContract(full=full, story_gates=guidance.governed_gates, source=where)


def build_identity(build_dir: Path) -> str:
    """Return a digest over the built tree, so a verdict names the artifact it judged."""
    digest = hashlib.sha256()
    if not build_dir.is_dir():
        return ""
    for path in sorted(build_dir.rglob("*")):
        name = path.relative_to(build_dir).as_posix()
        if any(part in {".git", ".venv", "node_modules", "__pycache__"} for part in path.parts):
            continue
        if not path.is_file():
            continue
        digest.update(name.encode("utf-8"))
        try:
            digest.update(path.read_bytes())
        except OSError:  # pragma: no cover - unreadable file mid-build
            continue
    return digest.hexdigest()[:16]


def run_gate(
    name: str,
    argv: tuple[str, ...],
    *,
    build_dir: Path,
    timeout: int = GATE_TIMEOUT_SECONDS,
    record_identity: bool = True,
) -> GateResult:
    """Execute one governed command and classify the result as PASS, FAIL, or ERROR.

    Exit zero is the product passing. A non-zero exit from a command that ran is the product
    failing. Everything that prevented the command from running — an absent executable, a
    timeout, a signal, a permission refusal, or an exit of ``GATE_USAGE_EXIT`` — is ERROR, which
    is evidence about the kit and is never charged against the build. Collapsing that third case
    into FAIL is how a missing harness becomes a product defect in the record.
    """
    identity = build_identity(build_dir) if record_identity else ""
    if not build_dir.is_dir():
        return GateResult(
            name,
            OUTCOME_ERROR,
            argv,
            detail=f"build directory not found: {build_dir}",
            build_identity=identity,
        )
    if shutil.which(argv[0]) is None and not (build_dir / argv[0]).exists():
        return GateResult(
            name,
            OUTCOME_ERROR,
            argv,
            detail=f"command not found: {argv[0]}",
            build_identity=identity,
        )
    from drydock.database_apply import apply_schema

    application = apply_schema(build_dir, verify_only=True)
    if application is not None and not application.applied:
        return GateResult(
            name, OUTCOME_ERROR, argv, detail=application.detail, build_identity=identity
        )
    with disposable_store(build_dir) as (env, store, fingerprint):
        result = _run_gate_child(name, argv, build_dir, timeout, identity, env)
    if store is not None and _store_fingerprint(store) != fingerprint:
        detail = (
            f"gate changed the provisioned store {store.relative_to(build_dir).as_posix()}; "
            "tests must use db_session() or a tmp_path store, never write the provisioned store"
        )
        return GateResult(
            name,
            OUTCOME_FAIL,
            argv,
            return_code=result.return_code,
            stdout=result.stdout,
            stderr=result.stderr,
            duration_ms=result.duration_ms,
            detail=detail,
            build_identity=identity,
        )
    return result


def _store_fingerprint(store: Path) -> tuple[str | None, ...]:
    return tuple(
        hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None
        for path in (store, Path(f"{store}-wal"))
    )


def _application_store(build_dir: Path) -> Path | None:
    configured = os.environ.get("DATABASE_URL") or os.environ.get("DATABASE_PATH") or "data/app.db"
    if configured.startswith(("postgres://", "postgresql://")):
        return None
    raw = Path(configured.split("://", 1)[-1])
    store = raw if raw.is_absolute() else build_dir / raw
    if not store.is_file():
        return None
    try:
        store.resolve().relative_to(build_dir.resolve())
    except ValueError:
        return None
    return store


@contextmanager
def store_snapshot(build_dir: Path):
    """Snapshot the application-owned SQLite store, run the block, then roll the store back.

    Acceptance is observation: whatever criteria or the processes they launch write to the store
    (for example ``bin/test.sh`` running project tests that use ``committed_session``) is
    discarded, so the store after acceptance is exactly the store the step produced.
    """
    store = _application_store(build_dir)
    if store is None:
        yield
        return
    with tempfile.TemporaryDirectory(prefix="drydock-store-snapshot-") as scratch:
        saved = {}
        for suffix in ("", "-wal", "-shm", "-journal"):
            source = Path(f"{store}{suffix}")
            if source.is_file():
                saved[suffix] = Path(scratch) / f"store{suffix or '-main'}"
                shutil.copy2(source, saved[suffix])
        try:
            yield
        finally:
            for suffix in ("", "-wal", "-shm", "-journal"):
                live = Path(f"{store}{suffix}")
                if suffix in saved:
                    shutil.copy2(saved[suffix], live)
                elif live.is_file():
                    live.unlink()


@contextmanager
def disposable_store(build_dir: Path):
    """Point a gate child at a throwaway copy of the provisioned SQLite store.

    Project tests may legitimately commit (``committed_session``). The provisioned store is
    owned by the DATABASE step and publication refuses any change to it, so the child sees a
    copy with identical contents. Yields ``(env, store, fingerprint)``; ``store`` is ``None``
    when no application-owned SQLite store exists (remote, external, or not yet provisioned).
    """
    configured = os.environ.get("DATABASE_URL") or os.environ.get("DATABASE_PATH") or "data/app.db"
    raw = Path(configured.split("://", 1)[-1])
    store = raw if raw.is_absolute() else build_dir / raw
    if configured.startswith(("postgres://", "postgresql://")) or not store.is_file():
        yield None, None, None
        return
    try:
        store.resolve().relative_to(build_dir.resolve())
    except ValueError:
        yield None, None, None
        return
    fingerprint = _store_fingerprint(store)
    with tempfile.TemporaryDirectory(prefix="drydock-gate-store-") as scratch:
        copy = Path(scratch) / store.name
        for suffix in ("", "-wal", "-shm"):
            source = Path(f"{store}{suffix}")
            if source.is_file():
                shutil.copy2(source, Path(f"{copy}{suffix}"))
        env = {**os.environ, "DATABASE_URL": str(copy)}
        env.pop("DATABASE_PATH", None)
        yield env, store, fingerprint


def _run_gate_child(name, argv, build_dir, timeout, identity, env) -> GateResult:
    started = time.monotonic()
    capture_limit_mb = get_capture_output_limit_mb()
    try:
        # A gate hands control to the code under test, so it gets the same bounds a build-time
        # acceptance check gets: an address-space ceiling the child cannot escape, and a ceiling
        # on what Drydock will hold from it. Without the second one a target that emits without
        # end kills the process grading it instead of failing its own gate.
        completed = run_bounded(
            list(argv),
            cwd=build_dir,
            timeout=timeout,
            limit_mb=get_sandbox_mem_limit_mb(),
            capture_limit_bytes=capture_limit_mb * 1024 * 1024,
            env=env,
        )
    except CaptureOverflow as exc:
        # A verdict, not a kit fault. The gate ran and the product under it produced unbounded
        # output, which is a defect in the product exactly as a wrong answer would be. Calling
        # it ERROR would excuse the build from a failure it caused.
        return GateResult(
            name,
            OUTCOME_FAIL,
            argv,
            stdout=exc.stdout,
            stderr=exc.stderr,
            duration_ms=round((time.monotonic() - started) * 1000),
            detail=(
                f"gate produced more than {capture_limit_mb} MB on {exc.stream} and was stopped "
                "— raise with 'drydock config set capture_output_limit <MB>' if the gate is "
                "legitimately this loud"
            ),
            build_identity=identity,
        )
    except subprocess.TimeoutExpired as exc:
        return GateResult(
            name,
            OUTCOME_ERROR,
            argv,
            stdout=_text(exc.stdout),
            stderr=_text(exc.stderr),
            duration_ms=round((time.monotonic() - started) * 1000),
            detail=f"timed out after {timeout}s",
            timed_out=True,
            build_identity=identity,
        )
    except OSError as exc:
        return GateResult(
            name,
            OUTCOME_ERROR,
            argv,
            duration_ms=round((time.monotonic() - started) * 1000),
            detail=f"could not execute: {exc}",
            build_identity=identity,
        )
    duration = round((time.monotonic() - started) * 1000)
    # A negative return code is POSIX for "killed by signal N". The command did not decide
    # anything; something else stopped it.
    if completed.returncode < 0:
        return GateResult(
            name,
            OUTCOME_ERROR,
            argv,
            return_code=completed.returncode,
            stdout=completed.stdout,
            stderr=completed.stderr,
            duration_ms=duration,
            detail=f"terminated by signal {-completed.returncode}",
            build_identity=identity,
        )
    # Exit 2 is a usage error, not a verdict: the command is saying it could not run. This is the
    # `diff` and `grep` convention -- 1 is a legitimate negative answer, 2 is trouble -- and the
    # one Drydock's own commands follow. A gate script reports it for an unset variable, a bad
    # argument, or a harness that is not the version the run named, none of which observed the
    # product.
    if completed.returncode == GATE_USAGE_EXIT:
        return GateResult(
            name,
            OUTCOME_ERROR,
            argv,
            return_code=completed.returncode,
            stdout=completed.stdout,
            stderr=completed.stderr,
            duration_ms=duration,
            detail=f"exited {GATE_USAGE_EXIT} (usage error): the gate could not run",
            build_identity=identity,
        )
    outcome = OUTCOME_PASS if completed.returncode == 0 else OUTCOME_FAIL
    return GateResult(
        name,
        outcome,
        argv,
        return_code=completed.returncode,
        stdout=completed.stdout,
        stderr=completed.stderr,
        duration_ms=duration,
        build_identity=identity,
    )


def _text(value: bytes | str | None) -> str:
    if value is None:
        return ""
    return value.decode(errors="replace") if isinstance(value, bytes) else value
