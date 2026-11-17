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
    """Read the SQL (required) and the derived contract sections (empty when nothing changes)."""
    sql = _fenced(_section_body(text, CHANGE_SET_HEADING), "sql")
    contract = _fenced(_section_body(text, CONTRACT_CHANGES_HEADING), "markdown")
    if not sql:
        raise SpecificationError(
            f"{name}: a DATABASE change set requires `{CHANGE_SET_HEADING}` with a fenced "
            "```sql block of migration statements"
        )
    return ChangeSet(name, sql, contract)


def declares_tables(blueprint_dir: Path) -> bool:
    """True when ``DATABASE.md`` declares a table, so a ticket amending it is a change set."""
    from drydock.database_contract import sqlite_schema_tables

    database = blueprint_dir / "DATABASE.md"
    if not database.is_file():
        return False
    try:
        return bool(sqlite_schema_tables(database.read_text(encoding="utf-8")))
    except SpecificationError:
        return True


# ---------------------------------------------------------------------------
# Contract derivation: the DATABASE.md sections a change set's SQL implies
# ---------------------------------------------------------------------------

_RENAME_COLUMN_RE = re.compile(
    r'ALTER\s+TABLE\s+"?(\w+)"?\s+RENAME\s+(?:COLUMN\s+)?"?(\w+)"?\s+TO\s+"?(\w+)"?',
    re.IGNORECASE,
)
_ROW_RE = re.compile(r"^\|(.*)\|\s*$")
_ROW_VERBS = frozenset({"get", "list", "create", "update", "upsert"})


@dataclass(frozen=True)
class _Column:
    name: str
    sql_type: str
    not_null: bool
    default: str | None
    primary_key: bool


@dataclass(frozen=True)
class _Shape:
    columns: tuple[_Column, ...]
    #: ``(unique, columns)`` for every index SQLite holds, excluding the rowid key.
    indexes: frozenset[tuple[bool, tuple[str, ...]]]
    references: dict[str, tuple[str, str]]


def _store_shape(connection: sqlite3.Connection) -> dict[str, _Shape]:
    shapes: dict[str, _Shape] = {}
    tables = [
        row[0]
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        )
    ]
    for table in tables:
        columns = tuple(
            _Column(row[1], (row[2] or "").upper(), bool(row[3]), row[4], bool(row[5]))
            for row in connection.execute(f'PRAGMA table_info("{table}")')
        )
        indexes: set[tuple[bool, tuple[str, ...]]] = set()
        for row in connection.execute(f'PRAGMA index_list("{table}")'):
            if row[3] == "pk":
                continue
            names = tuple(
                info[2] for info in sorted(connection.execute(f'PRAGMA index_info("{row[1]}")'))
            )
            indexes.add((bool(row[2]), names))
        references = {
            row[3]: (row[2], row[4])
            for row in connection.execute(f'PRAGMA foreign_key_list("{table}")')
        }
        shapes[table] = _Shape(columns, frozenset(indexes), references)
    return shapes


def _cell(column: _Column, shape: _Shape) -> str:
    """Render one column in the DATABASE.md type-cell grammar."""
    parts = [column.sql_type]
    if column.primary_key:
        parts.append("PK")
    elif column.not_null:
        parts.append("NOT NULL")
    if (True, (column.name,)) in shape.indexes:
        parts.append("UNIQUE")
    if column.default is not None:
        parts.append(f"DEFAULT {column.default}")
    if column.name in shape.references:
        target, target_column = shape.references[column.name]
        parts.append(f"REFERENCES {target}({target_column})")
    return " ".join(parts)


def _section_span(lines: Sequence[str], heading: str) -> tuple[int, int] | None:
    at = _index(lines, heading)
    if at is None:
        return None
    level = len(_HEADING_RE.match(lines[at]).group(1))
    return at, _span(lines, at, level)


def _cells(line: str) -> list[str] | None:
    match = _ROW_RE.match(line.strip())
    return [cell.strip() for cell in match.group(1).split("|")] if match else None


def _row(cells: Sequence[str]) -> str:
    return "| " + " | ".join(cells) + " |"


def _edit_field_table(
    body: list[str],
    after_label: str | None,
    edit,
) -> bool:
    """Apply ``edit(rows) -> rows`` to the first ``| Field | ...`` table (after ``after_label``).

    ``rows`` are cell lists without the header and separator. Returns True when it changed.
    """
    start = 0
    if after_label is not None:
        start = next(
            (i for i, line in enumerate(body) if line.strip().startswith(after_label)), None
        )
        if start is None:
            return False
    header = next(
        (
            i
            for i in range(start, len(body))
            if (cells := _cells(body[i])) and cells[0].casefold() == "field"
        ),
        None,
    )
    if header is None or header + 1 >= len(body):
        return False
    end = header + 2
    while end < len(body) and _cells(body[end]) is not None:
        end += 1
    rows = [_cells(line) for line in body[header + 2 : end]]
    edited = edit([list(row) for row in rows])
    if edited == rows:
        return False
    body[header + 2 : end] = [_row(row) for row in edited]
    return True


def derive_contract_changes(
    before: str, sql: str, *, name: str = "change set"
) -> tuple[str, tuple[str, ...]]:
    """Derive the replacement ``DATABASE.md`` sections a change set's SQL implies.

    The SQL runs on an in-memory store built from ``before`` (baseline plus built change sets);
    the store's columns and indexes before and after are compared, and only those deltas are
    written: each changed table section, and each Access Pattern on a changed table whose Input
    or Output changes, with ``Compatibility`` set to ``rebuild``. An Output naming every non-key
    column of its table returns the whole row, so it gains an added column. Write Inputs never
    gain one: an added column has a default or is nullable. Returns the fenced-block body for
    ``## Contract Changes`` (``""`` when nothing a caller or the schema declares changed) and the
    changed Access Pattern ids. A delta ``DATABASE.md`` has no form for raises with the
    form it accepts, so a model retry is told what to write.
    """
    from drydock.database_contract import (
        caller_type,
        parse_database_contract,
        schema_sql,
        sqlite_schema_tables,
    )

    declared = {table.name: table for table in sqlite_schema_tables(before, source=name)}
    connection = sqlite3.connect(":memory:")
    try:
        connection.executescript(schema_sql(before, source=name))
        shape_before = _store_shape(connection)
        try:
            connection.executescript(sql)
        except sqlite3.Error as exc:
            raise SpecificationError(
                f"{name}: change set SQL failed: {exc}. Write SQLite-compatible standard SQL; "
                "quote string literals (DEFAULT 'ECB'); a NOT NULL column added by ALTER TABLE "
                "needs a DEFAULT"
            ) from exc
        shape_after = _store_shape(connection)
    finally:
        connection.close()

    created = sorted(set(shape_after) - set(shape_before))
    dropped = sorted(set(shape_before) - set(shape_after))
    if created or dropped:
        raise SpecificationError(
            f"{name}: the change set "
            + ("creates table(s) " + ", ".join(created) if created else "")
            + (" and " if created and dropped else "")
            + ("drops table(s) " + ", ".join(dropped) if dropped else "")
            + ". A change set alters existing tables only (ADD/DROP/RENAME COLUMN, indexes, "
            "data); a table is added or removed with its Access Patterns by planning, not Refit"
        )
    renames: dict[str, dict[str, str]] = {}
    for table, old, new in _RENAME_COLUMN_RE.findall(sql):
        renames.setdefault(table, {})[old] = new

    try:
        contract = parse_database_contract(before)
        patterns = contract.patterns
    except SpecificationError:
        patterns = ()
    lines = before.splitlines()
    sections: dict[int, list[str]] = {}
    changed_ids: list[str] = []

    for table, after in shape_after.items():
        old = shape_before[table]
        rename = renames.get(table, {})
        before_names = [rename.get(column.name, column.name) for column in old.columns]
        before_by_name = {rename.get(c.name, c.name): c for c in old.columns}
        after_names = [column.name for column in after.columns]
        added = [c for c in after.columns if c.name not in before_by_name]
        removed = [n for n in before_names if n not in after_names]
        altered = {
            c.name
            for c in after.columns
            if c.name in before_by_name
            and (
                _cell(c, after)
                != _cell(
                    _Column(
                        c.name,
                        before_by_name[c.name].sql_type,
                        before_by_name[c.name].not_null,
                        before_by_name[c.name].default,
                        before_by_name[c.name].primary_key,
                    ),
                    old,
                )
            )
        }
        old_indexes = {(u, tuple(rename.get(n, n) for n in cols)) for u, cols in old.indexes}
        added_indexes = sorted(set(after.indexes) - old_indexes)
        removed_indexes = sorted(old_indexes - set(after.indexes))
        if not (added or removed or altered or rename or added_indexes or removed_indexes):
            continue
        spec = declared.get(table)
        if spec is None:
            raise SpecificationError(f"{name}: table {table} is not declared in DATABASE.md")
        composite = {(c.kind == "UNIQUE", c.columns) for c in spec.constraints}
        for unique, cols in [*added_indexes, *removed_indexes]:
            if len(cols) == 1 and not unique:
                raise SpecificationError(
                    f"{name}: a one-column non-unique index on {table}.{cols[0]} has no "
                    "DATABASE.md form; DATABASE.md derives one-column indexes from read "
                    "patterns. Index two or more columns (CREATE INDEX ... ON "
                    f"{table} (a, b)) or make the column UNIQUE"
                )
        span = _section_span(lines, f"## `{table}`")
        if span is None:
            raise SpecificationError(f"{name}: DATABASE.md has no `## `{table}`` section")
        body = list(lines[span[0] : span[1]])
        after_by_name = {c.name: c for c in after.columns}

        def edit_columns(rows, *, _rename=rename, _added=added, _removed=removed):
            result = []
            for row in rows:
                column = _rename.get(row[0], row[0])
                if column in _removed:
                    continue
                row = [column, *row[1:]]
                if column in altered or (True, (column,)) in {*added_indexes, *removed_indexes}:
                    row[1] = _cell(after_by_name[column], after)
                result.append(row)
            width = len(rows[0]) if rows else 3
            for column in _added:
                cells = [column.name, _cell(column, after)]
                cells += [f"Added by {name}."] if width >= 3 else []
                result.append(cells + [""] * (width - len(cells)))
            return result

        _edit_field_table(body, None, edit_columns)
        # Composite UNIQUE/INDEX bullets: rename columns, drop removed, append added.
        kept: list[str] = []
        for line in body:
            match = re.match(r"^-\s+(UNIQUE|INDEX)\s*\(([^)]*)\)\s*$", line.strip(), re.I)
            if match:
                cols = tuple(
                    rename.get(part.strip().strip("`"), part.strip().strip("`"))
                    for part in match.group(2).split(",")
                )
                key = (match.group(1).upper() == "UNIQUE", cols)
                if key in removed_indexes or any(c in removed for c in cols):
                    continue
                line = f"- {match.group(1).upper()} ({', '.join(cols)})"
            kept.append(line)
        body = kept
        new_bullets = [
            f"- {'UNIQUE' if unique else 'INDEX'} ({', '.join(cols)})"
            for unique, cols in added_indexes
            if len(cols) > 1 and (unique, cols) not in composite
        ]
        if new_bullets:
            last = max(
                (i for i, line in enumerate(body) if line.strip().startswith(("- ", "|"))),
                default=len(body) - 1,
            )
            gap = [] if body[last].strip().startswith("- ") else [""]
            body[last + 1 : last + 1] = [*gap, *new_bullets]
        while body and not body[-1].strip():
            body.pop()
        sections[span[0]] = body

        for pattern in patterns:
            if table not in pattern.tables:
                continue
            uses = {field.name for field in pattern.inputs} | set(pattern.match)
            uses |= {column for column, _ in pattern.order}
            gone = sorted(uses & set(removed))
            if gone:
                raise SpecificationError(
                    f"{name}: {pattern.identifier} Input, Match or Order uses dropped column(s) "
                    f"{', '.join(gone)}. Dropping a column an operation selects by changes that "
                    "operation; keep the column or change the operation through planning"
                )
            head = next(
                (line for line in lines if line.startswith(f"### {pattern.identifier}")), None
            )
            pspan = _section_span(lines, head) if head else None
            if pspan is None:
                continue
            pbody = list(lines[pspan[0] : pspan[1]])
            non_key = {c.name for c in old.columns if not c.primary_key}
            whole_row = pattern.kind in _ROW_VERBS and non_key <= {
                field.name for field in pattern.outputs
            }

            def edit_io(rows, *, _rename=rename, _removed=removed, _added=added, _whole=False):
                result = [
                    [_rename.get(row[0], row[0]), *row[1:]]
                    for row in rows
                    if _rename.get(row[0], row[0]) not in _removed
                ]
                if _whole:
                    # The caller type only: nullability is a storage fact (``caller_type``),
                    # and the I/O table grammar has no cell form for ``str | None``.
                    result.extend([column.name, caller_type(column.sql_type)] for column in _added)
                return result

            changed = _edit_field_table(pbody, "Input:", edit_io)
            changed = (
                _edit_field_table(
                    pbody, "Output:", lambda rows, _w=whole_row: edit_io(rows, _whole=_w)
                )
                or changed
            )
            if rename:
                for index, line in enumerate(pbody):
                    cells = _cells(line)
                    if cells and cells[0].casefold() in {"match", "order"}:
                        value = cells[1]
                        for old_name, new_name in rename.items():
                            value = re.sub(rf"`{old_name}\b", f"`{new_name}", value)
                        if value != cells[1]:
                            pbody[index] = _row([cells[0], value, *cells[2:]])
                            changed = True
            if not changed:
                continue
            for index, line in enumerate(pbody):
                cells = _cells(line)
                if cells and cells[0].casefold() == "compatibility":
                    pbody[index] = _row([cells[0], "rebuild", *cells[2:]])
            while pbody and not pbody[-1].strip():
                pbody.pop()
            sections[pspan[0]] = pbody
            changed_ids.append(pattern.identifier)

    text = "\n\n".join("\n".join(sections[at]) for at in sorted(sections))
    return text, tuple(changed_ids)


def render_change_set(sql: str, contract: str, acceptance: str) -> str:
    """The ticket sections a change set carries: SQL, derived contract, store acceptance."""
    contract_body = f"```markdown\n{contract.strip()}\n```" if contract.strip() else "- None."
    return (
        f"{CHANGE_SET_HEADING}\n\n```sql\n{sql.strip()}\n```\n\n"
        f"{CONTRACT_CHANGES_HEADING}\n\n{contract_body}\n\n"
        f"## Programmatic Acceptance\n\n{acceptance.strip()}\n"
    )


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
    "declares_tables",
    "derive_contract_changes",
    "effective_database",
    "render_change_set",
    "step_change_sets",
    "effective_text",
    "is_change_set",
    "migrate_store",
    "parse_change_set",
    "ticket_number",
    "validate_change_set",
]
