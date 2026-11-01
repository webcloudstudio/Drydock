"""Append-only criterion verification, observation and execution projections.

Verification is keyed by persistent criterion identity, semantic revision and environment.
An observation of existing software never changes verification. Results never imply publication.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from drydock.acceptance_status import STATUS_UNFIXABLE, STATUSES
from drydock.errors import SpecificationError

_DIGEST = re.compile(r"[0-9a-f]{64}\Z")
_COMMIT = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?\Z")


def validate_criterion_event(record: Mapping[str, Any], *, source: str) -> None:
    def require(condition: bool, message: str) -> None:
        if not condition:
            raise SpecificationError(f"{source}: {message}")

    for name in ("criterion_id", "blueprint_id", "recorded_at"):
        require(isinstance(record.get(name), str) and bool(record[name]), f"invalid {name}")
    for name in ("revision_sha256", "environment_sha256"):
        require(bool(_DIGEST.fullmatch(str(record.get(name, "")))), f"invalid {name}")
    require(
        type(record.get("specification_revision")) is int and record["specification_revision"] > 0,
        "invalid specification_revision",
    )
    kind = record.get("kind")
    require(
        kind in {"verification", "existing_behavior", "execution", "supersession"},
        "invalid criterion kind",
    )
    if kind == "verification":
        require(record.get("status") in STATUSES, "invalid verification status")
    elif kind == "supersession":
        for name in (
            "build_id",
            "publication_operation",
            "replacement_criterion_id",
            "replacement_blueprint_id",
            "pair_id",
            "rationale",
        ):
            require(isinstance(record.get(name), str) and bool(record[name]), f"invalid {name}")
        require(
            bool(_DIGEST.fullmatch(str(record.get("replacement_revision_sha256", "")))),
            "invalid replacement revision",
        )
        require(
            type(record.get("replacement_specification_revision")) is int
            and record["replacement_specification_revision"] > 0,
            "invalid replacement version",
        )
        require(record["criterion_id"] != record["replacement_criterion_id"], "self supersession")
        refs = record.get("evidence_refs")
        require(
            isinstance(refs, list)
            and len(refs) == 3
            and all(isinstance(ref, str) and ref for ref in refs),
            "invalid conflict evidence",
        )
        require(record.get("state") == "SUPERSEDED", "invalid retirement state")
    else:
        for name in ("build_id", "run_id"):
            require(isinstance(record.get(name), str) and bool(record[name]), f"invalid {name}")
        require(
            bool(_COMMIT.fullmatch(str(record.get("application_commit", "")))),
            "invalid application_commit",
        )
        require(
            record.get("outcome") in {"PASS", "FAIL", "UNVERIFIED", "DISPUTED"}, "invalid outcome"
        )
        if kind == "existing_behavior":
            require(
                type(record.get("is_existing_behavior")) is bool, "invalid is_existing_behavior"
            )
            require(
                record["is_existing_behavior"] == (record["outcome"] == "PASS"),
                "existing behavior contradicts observation",
            )


@dataclass
class CriterionHistory:
    verification: dict[tuple[str, str, str], dict[str, Any]] = field(default_factory=dict)
    observations: list[dict[str, Any]] = field(default_factory=list)
    executions: list[dict[str, Any]] = field(default_factory=list)
    supersessions: list[dict[str, Any]] = field(default_factory=list)


def reduce_criteria(events: Iterable[Mapping[str, Any]]) -> CriterionHistory:
    """Reduce without mutating history; refuse conflicting retry IDs and terminal rewrites."""
    from drydock.refit_records import validate_record

    state = CriterionHistory()
    seen: dict[str, dict[str, Any]] = {}
    terminal: set[tuple[str, str]] = set()
    for event in events:
        validate_record(event, source="criteria.jsonl")
        if event["event"] != "criterion":
            raise SpecificationError("Non-criterion event in criteria.jsonl")
        row = dict(event)
        identity = row["event_id"]
        if identity in seen:
            if seen[identity] != row:
                raise SpecificationError(f"Conflicting criterion event ID: {identity}")
            continue
        seen[identity] = row
        key = (row["criterion_id"], row["revision_sha256"], row["environment_sha256"])
        if row["kind"] == "verification":
            if key[:2] in terminal and row["status"] != STATUS_UNFIXABLE:
                raise SpecificationError(
                    f"UNFIXABLE criterion revision cannot reactivate: {key[0]}"
                )
            state.verification[key] = row
            if row["status"] == STATUS_UNFIXABLE:
                terminal.add(key[:2])
        elif row["kind"] == "existing_behavior":
            state.observations.append(row)
        elif row["kind"] == "supersession":
            refs = [seen.get(ref) for ref in row["evidence_refs"]]
            if any(ref is None for ref in refs):
                raise SpecificationError("Supersession references missing execution evidence")
            prior, failure, replacement = refs
            if (
                any(ref.get("kind") not in {"execution", "existing_behavior"} for ref in refs)
                or any(ref.get("build_id") != row["build_id"] for ref in refs)
                or any(
                    ref.get("criterion_id") != row["criterion_id"]
                    or ref.get("revision_sha256") != row["revision_sha256"]
                    for ref in (prior, failure)
                )
                or [ref.get("outcome") for ref in refs] != ["PASS", "FAIL", "PASS"]
                or replacement.get("criterion_id") != row["replacement_criterion_id"]
                or replacement.get("revision_sha256") != row["replacement_revision_sha256"]
                or replacement.get("blueprint_id") != row["replacement_blueprint_id"]
                or replacement.get("specification_revision")
                != row["replacement_specification_revision"]
                or failure.get("application_commit") != replacement.get("application_commit")
                or len({ref.get("execution_environment_sha256") for ref in refs}) != 1
                or not prior.get("execution_environment_sha256")
            ):
                raise SpecificationError("Supersession contradicts execution evidence")
            state.supersessions.append(row)
        else:
            state.executions.append(row)
    return state


def verification_environment(target_dir: Path) -> str:
    """Bind verification reuse to the declared stack and supplied fixture bytes."""
    paths = [target_dir / "TECHNOLOGY_STACK.md", target_dir / "SEA_TRIALS.md"]
    sources = target_dir / "blueprint" / "sources"
    if sources.is_dir():
        paths.extend(path for path in sources.rglob("*") if path.is_file())
    digest = hashlib.sha256()
    for path in sorted(paths):
        digest.update(path.relative_to(target_dir).as_posix().encode() + b"\0")
        digest.update(path.read_bytes() if path.is_file() else b"<absent>")
        digest.update(b"\0")
    return digest.hexdigest()


def freeze_verification_environment(target_dir: Path) -> str | None:
    """Commit verification inputs by owned path before any verifier consumes them."""
    from drydock import target_git

    paths = [target_dir / "TECHNOLOGY_STACK.md", target_dir / "SEA_TRIALS.md"]
    sources = target_dir / "blueprint" / "sources"
    if sources.is_dir():
        paths.extend(path for path in sources.rglob("*") if path.is_file())
    owned = [path.relative_to(target_dir).as_posix() for path in paths if path.is_file()]
    if owned:
        return target_git.commit_source_paths(
            target_dir, owned, "Capture criterion verification inputs"
        )
    return target_git.full_head(target_dir)
