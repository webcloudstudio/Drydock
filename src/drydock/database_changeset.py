"""Refit DATABASE change sets: SQL applied on top of the frozen ``DATABASE.md`` baseline.

After build, ``DATABASE.md`` is the baseline and is never edited by Refit. A change ticket that
amends ``DATABASE.md`` is a change set (Liquibase model): ``## Change Set`` holds the SQL that
migrates a built store, and ``## Contract Changes`` holds replacement ``DATABASE.md`` sections
(tables and Access Patterns) in a fenced ``markdown`` block. The effective contract the
persistence package is generated from is the baseline with every built change set, plus the
step's own, applied in ticket order.
"""

from __future__ import annotations

import os
import re
import shutil
import sqlite3
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

from drydock.errors import SpecificationError

CHANGE_SET_HEADING = "## Change Set"
CONTRACT_CHANGES_HEADING = "## Contract Changes"
_TICKET_NUMBER_RE = re.compile(r"TICKET-(\d+)")
_AMENDS_RE = re.compile(r"(?m)^drydock_amends:\s*(\S+)\s*$")
_HEADING_RE = re.compile(r"^(#{2,6})\s+(.+?)\s*$")
_TABLE_HEADING_RE = re.compile(r"^`[^`]+`$")


@dataclass(frozen=True)
class ChangeSet:
    name: str
    sql: str
    contract: str


def is_change_set(path: Path) -> bool:
    """A ``changes/`` ticket whose ``drydock_amends`` is ``DATABASE.md``."""
    if not path.is_file():
        return False
    found = _AMENDS_RE.search(path.read_text(encoding="utf-8"))
    return bool(found) and found.group(1).split("#", 1)[0] == "DATABASE.md"


def _section_body(text: str, heading: str) -> str:
    lines = text.splitlines()
    try:
        start = next(i for i, line in enumerate(lines) if line.strip() == heading)
    except StopIteration:
        return ""
    body: list[str] = []
    fenced = False
    for line in lines[start + 1 :]:
        if line.lstrip().startswith("```"):
            fenced = not fenced
        if not fenced and re.match(r"^##\s", line):
            break
        body.append(line)
    return "\n".join(body)


def _fenced(body: str, language: str) -> str:
    match = re.search(rf"```{language}\s*\n(.*?)\n```", body, re.DOTALL)
    return match.group(1).strip() if match else ""


def parse_change_set(text: str, *, name: str = "change set") -> ChangeSet:
    """Read the SQL and contract sections; both are required."""
    sql = _fenced(_section_body(text, CHANGE_SET_HEADING), "sql")
    contract = _fenced(_section_body(text, CONTRACT_CHANGES_HEADING), "markdown")
    missing = [
        heading
        for heading, value in ((CHANGE_SET_HEADING, sql), (CONTRACT_CHANGES_HEADING, contract))
        if not value
    ]
    if missing:
        raise SpecificationError(
            f"{name}: a DATABASE change set requires "
            + " and ".join(f"`{h}`" for h in missing)
            + " (a fenced ```sql block of migration statements; a fenced ```markdown block of "
            "replacement DATABASE.md table and Access Pattern sections)"
        )
    return ChangeSet(name, sql, contract)


def _split_sections(text: str) -> list[tuple[int, str, list[str]]]:
    """Top-level replacement sections of a contract block: (level, heading, lines)."""
    sections: list[tuple[int, str, list[str]]] = []
    for line in text.splitlines():
        match = _HEADING_RE.match(line)
        if match and (not sections or len(match.group(1)) <= sections[0][0]):
            sections.append((len(match.group(1)), line.strip(), [line]))
        elif sections:
            sections[-1][2].append(line)
    return sections


def _span(lines: Sequence[str], start: int, level: int) -> int:
    end = start + 1
    while end < len(lines):
        match = _HEADING_RE.match(lines[end])
        if match and len(match.group(1)) <= level:
            break
        end += 1
    return end


def _index(lines: Sequence[str], heading: str) -> int | None:
    return next((i for i, line in enumerate(lines) if line.strip() == heading), None)


def apply_contract(base: str, change: ChangeSet) -> str:
    """Replace each contract section by exact heading; add new tables and Access Patterns."""
    lines = base.splitlines()
    for level, heading, body in _split_sections(change.contract):
        while body and not body[-1].strip():
            body.pop()
        body = [*body, ""]
        at = _index(lines, heading)
        if at is not None:
            lines[at : _span(lines, at, level)] = body
            continue
        title = _HEADING_RE.match(heading).group(2)
        if level == 3:
            parent = _index(lines, "## Access Patterns")
            if parent is None:
                raise SpecificationError(f"{change.name}: DATABASE.md has no ## Access Patterns")
            insert = _span(lines, parent, 2)
        elif level == 2 and _TABLE_HEADING_RE.match(title):
            schemas = _index(lines, "## Schemas")
            if schemas is None:
                raise SpecificationError(f"{change.name}: DATABASE.md has no ## Schemas")
            insert = schemas + 1
            while insert < len(lines):
                match = _HEADING_RE.match(lines[insert])
                if (
                    match
                    and len(match.group(1)) <= 2
                    and not _TABLE_HEADING_RE.match(match.group(2))
                ):
                    break
                insert += 1
        else:
            raise SpecificationError(
                f"{change.name}: contract section {heading!r} names no DATABASE.md section; "
                "replace an existing heading exactly, or add a `## `table`` or a ### Access Pattern"
            )
        lines[insert:insert] = body
    return "\n".join(lines).rstrip() + "\n"


def effective_text(base: str, changes: Iterable[ChangeSet]) -> str:
    text = base
    for change in changes:
        text = apply_contract(text, change)
    return text


def ticket_number(name: str) -> int:
    match = _TICKET_NUMBER_RE.search(name)
    return int(match.group(1)) if match else 0


def _columns(connection: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in connection.execute(f'PRAGMA table_info("{table}")')}


def migrate_defects(connection: sqlite3.Connection, effective: str, change: ChangeSet) -> str:
    """Run the change set SQL, then prove the store's columns match the effective contract."""
    from drydock.database_contract import sqlite_schema_tables

    try:
        connection.executescript(change.sql)
    except sqlite3.Error as exc:
        return f"{change.name}: change set SQL failed: {exc}"
    for table in sqlite_schema_tables(effective, source=change.name):
        declared = {column.name for column in table.columns}
        stored = _columns(connection, table.name)
        if stored and declared != stored:
            return (
                f"{change.name}: after the change set SQL, table {table.name} has columns "
                f"{sorted(stored)} but the contract declares {sorted(declared)}"
            )
    return ""


def validate_change_set(base: str, prior: Sequence[ChangeSet], change: ChangeSet) -> str:
    """Dry-run on an in-memory store built from the baseline and prior change sets.

    Returns ``""`` when the change set parses, its SQL runs, and the resulting columns equal the
    effective contract's; otherwise one defect line for the refit retry.
    """
    from drydock.database_contract import database_contract_defects, schema_sql

    before = effective_text(base, prior)
    try:
        after = effective_text(before, [change])
        defects = database_contract_defects(after, source=change.name)
        if defects:
            return "; ".join(defects)
        ddl = schema_sql(before)
    except SpecificationError as exc:
        return str(exc)
    connection = sqlite3.connect(":memory:")
    try:
        connection.executescript(ddl)
        return migrate_defects(connection, after, change)
    finally:
        connection.close()


def store_matches(store: Path, effective: str) -> bool:
    """True when every declared table already has exactly its declared columns."""
    from drydock.database_contract import sqlite_schema_tables

    connection = sqlite3.connect(store)
    try:
        return all(
            _columns(connection, table.name) == {column.name for column in table.columns}
            for table in sqlite_schema_tables(effective)
        )
    finally:
        connection.close()


def migrate_store(store: Path, before: str, changes: Sequence[ChangeSet]) -> list[str]:
    """Apply pending change sets to an existing SQLite store in one transaction.

    Skips when the store already matches the effective contract (a resumed or repaired step).
    Returns the applied change set names.
    """
    after = effective_text(before, changes)
    if not store.is_file() or store_matches(store, after):
        return []
    # ``executescript`` commits implicitly, so atomicity comes from migrating a copy and
    # replacing the store only when every change set and column check succeeded.
    scratch = store.with_name(store.name + ".changeset")
    shutil.copy2(store, scratch)
    connection = sqlite3.connect(scratch)
    try:
        text = before
        for change in changes:
            text = apply_contract(text, change)
            defect = migrate_defects(connection, text, change)
            if defect:
                raise SpecificationError(f"persistence: {defect}")
        connection.commit()
    except Exception:
        connection.close()
        scratch.unlink(missing_ok=True)
        raise
    connection.close()
    os.replace(scratch, store)
    return [change.name for change in changes]


def _load(blueprint_dir: Path, names: Iterable[str]) -> list[ChangeSet]:
    return [
        parse_change_set((blueprint_dir / name).read_text(encoding="utf-8"), name=name)
        for name in sorted(set(names), key=ticket_number)
    ]


def step_change_sets(blueprint_dir: Path, implements: Iterable[str]) -> tuple[str, ...]:
    """The change set tickets among a step's ``implements`` names, in ticket order."""
    return tuple(
        sorted(
            {
                name
                for name in implements
                if name.startswith("changes/") and is_change_set(blueprint_dir / name)
            },
            key=ticket_number,
        )
    )


def built_change_sets(blueprint_dir: Path, manifest_path: Path) -> tuple[str, ...]:
    """Change sets whose carrying story finished: they are part of the built store."""
    from drydock.build_plan import parse_build_plan
    from drydock.manifest import FINISHED_STATES

    if not manifest_path.is_file():
        return ()
    names: set[str] = set()
    for block in parse_build_plan(manifest_path).blocks:
        if block.block_type == "story" and block.state in FINISHED_STATES:
            value = block.fields.get("implements", ())
            names.update(
                step_change_sets(blueprint_dir, value if isinstance(value, tuple) else (value,))
            )
    return tuple(sorted(names, key=ticket_number))


def effective_database(
    blueprint_dir: Path, manifest_path: Path, pending: Sequence[str] = ()
) -> tuple[str, list[ChangeSet], list[ChangeSet]]:
    """Baseline-plus-built text, the built change sets, and the step's pending change sets."""
    base = (blueprint_dir / "DATABASE.md").read_text(encoding="utf-8")
    built = _load(
        blueprint_dir,
        [n for n in built_change_sets(blueprint_dir, manifest_path) if n not in pending],
    )
    return effective_text(base, built), built, _load(blueprint_dir, pending)


__all__ = [
    "CHANGE_SET_HEADING",
    "CONTRACT_CHANGES_HEADING",
    "ChangeSet",
    "apply_contract",
    "built_change_sets",
    "effective_database",
    "step_change_sets",
    "effective_text",
    "is_change_set",
    "migrate_store",
    "parse_change_set",
    "ticket_number",
    "validate_change_set",
]
