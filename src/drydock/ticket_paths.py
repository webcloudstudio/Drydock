"""Ticket inbox resolution and immutable imports into the Target's Git ownership boundary."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

from drydock.config import blueprint_dir_for, change_ticket_directory_for
from drydock.errors import SpecificationError
from drydock.refit_records import authored_bytes, write_json_atomic


def managed_ticket_directory(target_dir: Path) -> Path:
    inbox = change_ticket_directory_for(target_dir)
    if inbox.is_relative_to(target_dir.resolve()):
        return inbox
    return blueprint_dir_for(target_dir) / "changes"


def imported_ticket_path(target_dir: Path, source: Path, data: bytes) -> Path:
    identity = str(source.resolve()).encode() + b"\0" + data
    digest = hashlib.sha256(identity).hexdigest()
    return managed_ticket_directory(target_dir) / f"TICKET-INBOX-{digest}-{source.name[:100]}"


def ticket_reference(path: Path, blueprint_dir: Path) -> str:
    """Use the same Blueprint-relative reference in prompts, context and implements."""
    return Path(os.path.relpath(path, blueprint_dir)).as_posix()


def import_ticket_inbox(target_dir: Path) -> None:
    """Snapshot outside inputs once; never write, stamp or commit the external originals.

    Content and absolute source identity name each import. Repeated reads are idempotent;
    changed source material is a new input. The Target lock is held by the caller.
    """
    inbox = change_ticket_directory_for(target_dir)
    destination = managed_ticket_directory(target_dir)
    if inbox == destination or not inbox.is_dir():
        return
    for source in sorted(inbox.glob("*.md")):
        if not source.is_file():
            continue
        data = source.read_bytes()
        path = imported_ticket_path(target_dir, source, data)
        receipt = target_dir / "refit" / "inbox" / f"{path.stem}.json"
        if path.exists():
            # Stamping identity and incorporation status is allowed after import.
            if authored_bytes(path.read_bytes()) != authored_bytes(data):
                raise SpecificationError(f"Imported ticket changed after capture: {path}")
        else:
            if receipt.exists():
                raise SpecificationError(f"Imported ticket is missing: {path}")
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary = path.with_suffix(".capturing")
            with temporary.open("wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        write_json_atomic(
            receipt,
            {
                "schema_version": 1,
                "source": str(source.resolve()),
                "source_sha256": hashlib.sha256(data).hexdigest(),
                "snapshot": path.relative_to(target_dir).as_posix(),
            },
        )
