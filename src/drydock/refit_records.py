"""Validated, schema-versioned Refit records and machine-owned Blueprint metadata.

This module owns byte-level contracts only: which front-matter fields Drydock owns, how they are
added and removed without disturbing authored bytes, and how append-only JSONL records are
validated. It performs no Git or Manifest work.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from drydock.errors import SpecificationError

SCHEMA_VERSION = 1
REFIT_DIR = "refit"
REQUESTS_FILE = "requests.jsonl"
SPECIFICATIONS_FILE = "specifications.jsonl"
CATALOG_FILE = "catalog.json"
CRITERIA_FILE = "criteria.jsonl"
OPERATIONS_DIR = "operations"

BLUEPRINT_ID_FIELD = "drydock_blueprint_id"
CORE_ID_FIELD = "drydock_core_id"
REQUEST_ID_FIELD = "drydock_request_id"
#: Machine-owned fields excluded from authored content. ``drydock_status`` advances when a
#: normalized ticket is incorporated, which is not an authored change.
MANAGED_FIELDS = (BLUEPRINT_ID_FIELD, CORE_ID_FIELD, REQUEST_ID_FIELD, "drydock_status")
#: Fields ``stamp_identity`` may write. Each is assigned once.
IDENTITY_FIELDS = (BLUEPRINT_ID_FIELD, CORE_ID_FIELD, REQUEST_ID_FIELD)

READY_TO_BUILD = "READY_TO_BUILD"
PROPOSED = "PROPOSED"
READINESS_STATES = frozenset({PROPOSED, READY_TO_BUILD})

_REQUIRED: dict[str, tuple[str, ...]] = {
    "criterion": (
        "criterion_id",
        "revision_sha256",
        "blueprint_id",
        "specification_revision",
        "kind",
        "recorded_at",
        "environment_sha256",
    ),
    "request": (
        "request_id",
        "ticket_id",
        "core_id",
        "ordinal",
        "received_at",
        "payload_sha256",
        "text",
        "source_kind",
        "source_ref",
    ),
    "revision": (
        "blueprint_id",
        "core_id",
        "role",
        "revision",
        "source_path",
        "source_sha256",
        "source_commit",
        "criteria",
    ),
    "integrated": (
        "blueprint_id",
        "core_id",
        "core_revision",
        "revision",
        "recorded_at",
        "reason",
        "source_commit",
    ),
    "relocated": ("blueprint_id", "source_path", "source_commit"),
    "readiness": ("blueprint_id", "revision", "state", "reason"),
}
_HEADER_RE = re.compile(rb"\A---(\r?\n)(.*?)(?:\r?\n)---(?:\r?\n|\Z)", re.DOTALL)
_FIELD_RE = re.compile(rb"^[A-Za-z][A-Za-z0-9_-]*:")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _header(data: bytes) -> re.Match[bytes] | None:
    """Match a leading front-matter block, refusing a Markdown rule that merely looks like one."""
    match = _HEADER_RE.match(data)
    if match is None:
        return None
    lines = match.group(2).splitlines()
    return match if lines and all(_FIELD_RE.match(line) for line in lines) else None


def _is_managed(line: bytes) -> bool:
    return any(line.startswith(field.encode() + b":") for field in MANAGED_FIELDS)


def read_managed(data: bytes) -> dict[str, str]:
    """Return the machine-owned front-matter fields present in ``data``."""
    match = _header(data)
    if match is None:
        return {}
    fields: dict[str, str] = {}
    for line in match.group(2).splitlines():
        if _is_managed(line):
            key, _, value = line.decode("utf-8").partition(":")
            fields[key] = value.strip()
    return fields


def authored_bytes(data: bytes) -> bytes:
    """Return ``data`` without machine-owned metadata, byte-identical to what was authored."""
    match = _header(data)
    if match is None:
        return data
    lines = match.group(2).splitlines(keepends=False)
    kept = [line for line in lines if not _is_managed(line)]
    if len(kept) == len(lines):
        return data
    rest = data[match.end() :]
    if not kept:
        return rest
    newline = match.group(1)
    return b"---" + newline + newline.join(kept) + newline + b"---" + newline + rest


def authored_sha256(data: bytes) -> str:
    return sha256_bytes(authored_bytes(data))


def digest_matches(data: bytes, digest: str) -> bool:
    """True when ``digest`` names ``data`` with or without machine-owned metadata."""
    return digest in {sha256_bytes(data), authored_sha256(data)}


def stamp_identity(data: bytes, fields: Mapping[str, str]) -> bytes:
    """Add identity fields to front matter, preserving every upstream field and body byte."""
    match = _header(data)
    existing = read_managed(data)
    additions: list[bytes] = []
    for key, value in fields.items():
        if key not in IDENTITY_FIELDS:
            raise SpecificationError(f"Not a Drydock identity field: {key}")
        if key in existing:
            if existing[key] != value:
                raise SpecificationError(
                    f"Identity is assigned once: {key} is {existing[key]}, not {value}"
                )
            continue
        additions.append(f"{key}: {value}".encode())
    if not additions:
        return data
    if match is None:
        newline = b"\r\n" if b"\r\n" in data[:4096] else b"\n"
        return b"---" + newline + newline.join(additions) + newline + b"---" + newline + data
    newline = match.group(1)
    head = match.group(2) + newline + newline.join(additions)
    return b"---" + newline + head + newline + b"---" + newline + data[match.end() :]


def refit_dir(target_dir: Path) -> Path:
    return target_dir / REFIT_DIR


def validate_record(record: Mapping[str, Any], *, source: str) -> None:
    """Reject unsupported versions and structurally invalid records."""
    version = record.get("schema_version")
    if version != SCHEMA_VERSION:
        raise SpecificationError(f"{source}: unsupported schema_version {version!r}")
    kind = record.get("event")
    required = _REQUIRED.get(str(kind))
    if required is None:
        raise SpecificationError(f"{source}: unknown record event {kind!r}")
    if not record.get("event_id"):
        raise SpecificationError(f"{source}: record has no event_id")
    missing = [name for name in required if name not in record or record[name] is None]
    if missing:
        raise SpecificationError(f"{source}: {kind} record missing {', '.join(missing)}")
    if kind == "criterion":
        from drydock.criterion_history import validate_criterion_event

        validate_criterion_event(record, source=source)
    if kind == "readiness" and record["state"] not in READINESS_STATES:
        raise SpecificationError(f"{source}: invalid readiness state {record['state']!r}")


def read_records(path: Path) -> list[dict[str, Any]]:
    """Read one JSONL store strictly. Corruption is an error and never reads as empty history."""
    if not path.is_file():
        return []
    records: list[dict[str, Any]] = []
    data = path.read_bytes()
    for number, line in enumerate(data.split(b"\n"), start=1):
        if not line.strip():
            continue
        source = f"{path.name}:{number}"
        try:
            record = json.loads(line)
        except ValueError as exc:
            raise SpecificationError(
                f"{source}: corrupt Refit record; history was left untouched ({exc})"
            ) from exc
        if not isinstance(record, dict):
            raise SpecificationError(f"{source}: Refit record is not an object")
        validate_record(record, source=source)
        records.append(record)
    return records


def repair_interrupted_tail(path: Path, preserve_to: Path) -> bool:
    """Set aside an unterminated final line left by an interrupted append.

    Only the operation journal can authorize this: an unterminated line with no incomplete
    operation is corruption. The bytes are preserved for diagnosis.
    """
    if not path.is_file():
        return False
    data = path.read_bytes()
    if not data or data.endswith(b"\n"):
        return False
    keep, _, tail = data.rpartition(b"\n")
    preserve_to.parent.mkdir(parents=True, exist_ok=True)
    preserve_to.write_bytes(tail)
    path.write_bytes(keep + b"\n" if keep else b"")
    return True


def append_records(path: Path, records: Iterable[Mapping[str, Any]]) -> int:
    """Append records not already present by ``event_id``; retries never duplicate an event."""
    seen = {record["event_id"]: record for record in read_records(path)}
    fresh = []
    for record in records:
        validate_record(record, source=path.name)
        identity = record["event_id"]
        if identity in seen:
            if seen[identity] != record:
                raise SpecificationError(f"{path.name}: conflicting event_id {identity}")
            continue
        seen[identity] = dict(record)
        fresh.append(record)
    if not fresh:
        return 0
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = "".join(json.dumps(record, sort_keys=True) + "\n" for record in fresh)
    with path.open("ab") as handle:
        handle.write(payload.encode("utf-8"))
        handle.flush()
        os.fsync(handle.fileno())
    return len(fresh)


def write_json_atomic(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    with temporary.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(value, handle, indent=2, sort_keys=True)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)
