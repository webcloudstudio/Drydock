"""Declared Refit phases of a UAT kit: parsing, argument expansion and the copy operation."""

from __future__ import annotations

import hashlib
import json
import shutil
from collections.abc import Generator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from drydock.errors import SpecificationError
from drydock.refit_records import IDENTITY_FIELDS, authored_bytes, read_managed, stamp_identity

_KINDS = ("copy", "drydock", "build", "oracle")


@dataclass(frozen=True)
class PhaseStep:
    kind: str
    argv: tuple[str, ...] = ()
    source: Path | None = None
    to: str = ""
    create: bool = False
    expect_exit: int = 0
    #: Plain-English statement of what the step does, shown on the console and in the report.
    purpose: str = ""


@dataclass(frozen=True)
class RefitPhase:
    id: str
    steps: tuple[PhaseStep, ...]
    #: Plain-English name of the change the phase makes and proves.
    title: str = ""
    #: Run against a snapshot: the Target and application are restored when the phase ends, so a
    #: phase that proves an expected failure leaves nothing behind for the phases after it.
    isolated: bool = False


def _text(raw: dict, key: str, where: str) -> str:
    value = raw.get(key, "")
    if not isinstance(value, str):
        raise SpecificationError(f"{where} {key} must be a string")
    return value.strip()


def _argv(value: object, where: str) -> tuple[str, ...]:
    if (
        not isinstance(value, list)
        or not value
        or not all(isinstance(item, str) and item for item in value)
    ):
        raise SpecificationError(f"{where} must be a nonempty argv list")
    return tuple(value)


def _target_relative(value: object, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise SpecificationError(f"{where} needs 'to', a Target-relative path")
    parts = Path(value).parts
    if Path(value).is_absolute() or ".." in parts or ".git" in parts:
        raise SpecificationError(f"{where} 'to' must stay inside the Target: {value}")
    return value


def _step(raw: object, kit: Path, where: str) -> PhaseStep:
    if not isinstance(raw, dict):
        raise SpecificationError(f"{where} must be an object")
    kinds = [kind for kind in _KINDS if kind in raw]
    if len(kinds) != 1:
        raise SpecificationError(f"{where} must declare exactly one of: {', '.join(_KINDS)}")
    kind = kinds[0]
    purpose = _text(raw, "purpose", where)
    if kind == "copy":
        source = (kit / str(raw["copy"])).resolve()
        if not source.is_relative_to(kit.resolve()) or not source.is_file():
            raise SpecificationError(f"{where} copy source is not a kit file: {raw['copy']}")
        return PhaseStep(
            kind,
            source=source,
            to=_target_relative(raw.get("to"), where),
            create=raw.get("create") is True,
            purpose=purpose,
        )
    if kind == "build":
        if raw["build"] is not True:
            raise SpecificationError(f"{where} build must be true")
        return PhaseStep(kind, purpose=purpose)
    argv = _argv(raw[kind], f"{where} {kind}")
    if kind == "drydock":
        if argv[0] == "uat":
            raise SpecificationError(f"{where} cannot invoke drydock uat")
        expect = raw.get("expect_exit", 0)
        if type(expect) is not int:
            raise SpecificationError(f"{where} expect_exit must be an integer")
        return PhaseStep(kind, argv=argv, expect_exit=expect, purpose=purpose)
    return PhaseStep(kind, argv=argv, purpose=purpose)


def phases_from_config(raw: object, kit: Path, *, where: str) -> tuple[RefitPhase, ...]:
    """Validate ``refit_phases`` from ``uat.json`` before any stage of the run spends a model."""
    if raw is None:
        return ()
    if not isinstance(raw, list):
        raise SpecificationError(f"UAT fixture refit_phases must be a list: {where}")
    phases: list[RefitPhase] = []
    seen: set[str] = set()
    for item in raw:
        identity = item.get("id") if isinstance(item, dict) else None
        steps = item.get("steps") if isinstance(item, dict) else None
        if not isinstance(identity, str) or not identity.strip() or identity in seen:
            raise SpecificationError(f"UAT refit phase needs a unique id: {where}")
        if not isinstance(steps, list) or not steps:
            raise SpecificationError(f"UAT refit phase {identity} has no steps: {where}")
        seen.add(identity)
        isolated = item.get("isolated", False)
        if type(isolated) is not bool:
            raise SpecificationError(f"UAT refit phase {identity} isolated must be a boolean")
        parsed = tuple(
            _step(s, kit, f"Refit phase {identity} step {n}") for n, s in enumerate(steps, 1)
        )
        if isolated and any(step.kind == "build" for step in parsed):
            # A lifecycle build that stops ends the whole run. An isolated phase expects failure,
            # so it builds with a plain drydock step whose exit code it declares.
            raise SpecificationError(
                f"UAT refit phase {identity} is isolated: use a drydock build step with "
                "expect_exit instead of build: true"
            )
        phases.append(
            RefitPhase(
                identity, parsed, _text(item, "title", f"UAT refit phase {identity}"), isolated
            )
        )
    return tuple(phases)


@contextmanager
def isolated_state(roots: Sequence[Path], saved: Path) -> Generator[None]:
    """Snapshot each existing root, then restore every one of them however the phase ends."""
    if saved.exists():
        shutil.rmtree(saved)
    copies = []
    for number, root in enumerate(roots):
        if root.exists():
            copy = saved / str(number)
            shutil.copytree(root, copy, symlinks=True)
            copies.append((root, copy))
    try:
        yield
    finally:
        for root, copy in copies:
            if root.exists():
                shutil.rmtree(root)
            shutil.move(copy, root)
        shutil.rmtree(saved, ignore_errors=True)


def expand(argv: tuple[str, ...], values: Mapping[str, str]) -> tuple[str, ...]:
    expanded = []
    for item in argv:
        for name, value in values.items():
            item = item.replace("{" + name + "}", value)
        expanded.append(item)
    return tuple(expanded)


def apply_copy(step: PhaseStep, target_dir: Path, evidence: Path, phase: str) -> None:
    """Overwrite one Target file, retaining its machine-owned identity, and record the hashes.

    A Blueprint keeps its identity across the copy, so the overwrite is a Core revision rather
    than a new Core. Everything authored comes from the kit's file.
    """
    destination = target_dir / step.to
    if not destination.is_file() and not step.create:
        raise SpecificationError(
            f"Refit phase {phase}: copy destination does not exist: {step.to}. "
            "Declare create: true for a new file."
        )
    assert step.source is not None
    data = step.source.read_bytes()
    before = destination.read_bytes() if destination.is_file() else None
    managed = read_managed(before) if before is not None else {}
    managed = {key: value for key, value in managed.items() if key in IDENTITY_FIELDS}
    if managed:
        data = stamp_identity(authored_bytes(data), managed)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(data)
    evidence.parent.mkdir(parents=True, exist_ok=True)
    with evidence.open("a", encoding="utf-8") as handle:
        handle.write(
            json.dumps({
                "phase": phase,
                "source": step.source.name,
                "to": step.to,
                "before_sha256": hashlib.sha256(before).hexdigest() if before is not None else None,
                "after_sha256": hashlib.sha256(data).hexdigest(),
            })
            + "\n"
        )
