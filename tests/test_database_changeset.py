"""Refit DATABASE change sets applied on top of a frozen DATABASE.md (RS-14)."""

import sqlite3
from pathlib import Path

import pytest

from drydock.database_changeset import (
    effective_text,
    migrate_store,
    parse_change_set,
    validate_change_set,
)
from drydock.database_contract import parse_database_contract, schema_sql, sqlite_schema_tables
from drydock.errors import SpecificationError

BASE = (Path(__file__).parent / "fixtures/changeset/DATABASE.md").read_text()

RATES_TABLE = """## `rates`

| Field | Type | Notes |
|-------|------|-------|
| date | TEXT NOT NULL | ECB publication date. |
| currency | TEXT NOT NULL | Currency code. |
| rate | TEXT NOT NULL | Published rate text. |
| source | TEXT NOT NULL DEFAULT 'ECB' | Rate source. |
| id | INTEGER PK | Surrogate key. |

- UNIQUE (date, currency)
- INDEX (currency, date)
"""


def ticket(
    sql="ALTER TABLE rates ADD COLUMN source TEXT NOT NULL DEFAULT 'ECB';", contract=RATES_TABLE
):
    return (
        "---\ndrydock_amends: DATABASE.md\n---\n\n## Summary\n\nAdd source.\n\n"
        f"## Change Set\n\n```sql\n{sql}\n```\n\n"
        f"## Contract Changes\n\n```markdown\n{contract}```\n\n## Questions\n\n- None.\n"
    )


def test_effective_contract_replaces_table_and_leaves_baseline_unchanged():
    change = parse_change_set(ticket(), name="TICKET-004")
    text = effective_text(BASE, [change])
    rates = {t.name: t for t in sqlite_schema_tables(text)}["rates"]
    assert "source" in {c.name for c in rates.columns}
    assert "source" not in {c.name for c in sqlite_schema_tables(BASE)[0].columns}
    assert text.count("## `rates`") == 1 and "## Migrations" in text
    parse_database_contract(text)


def test_valid_change_set_dry_runs_clean():
    assert validate_change_set(BASE, [], parse_change_set(ticket(), name="T")) == ""


def test_unquoted_default_sql_is_refused_at_refit():
    """The R09 build failure class (`near "ECB": syntax error`) is caught before build."""
    bad = parse_change_set(
        ticket(sql="ALTER TABLE rates ADD COLUMN source TEXT NOT NULL DEFAULT ECB x;"), name="T"
    )
    assert "change set SQL failed" in validate_change_set(BASE, [], bad)


def test_sql_and_contract_must_agree():
    drift = parse_change_set(ticket(sql="SELECT 1;"), name="T")
    assert "contract declares" in validate_change_set(BASE, [], drift)


def test_missing_sections_are_refused():
    with pytest.raises(SpecificationError, match="Change Set"):
        parse_change_set("## Summary\n\nx\n", name="T")


def test_store_migrates_once_and_keeps_rows(tmp_path):
    store = tmp_path / "app.db"
    connection = sqlite3.connect(store)
    connection.executescript(schema_sql(BASE))
    connection.execute("INSERT INTO rates(date, currency, rate) VALUES ('2025-01-02','USD','1.03')")
    connection.commit()
    connection.close()
    change = parse_change_set(ticket(), name="T")
    assert migrate_store(store, BASE, [change]) == ["T"]
    assert migrate_store(store, BASE, [change]) == []
    rows = sqlite3.connect(store).execute("SELECT rate, source FROM rates").fetchall()
    assert rows == [("1.03", "ECB")]


def test_failed_migration_leaves_store_untouched(tmp_path):
    store = tmp_path / "app.db"
    connection = sqlite3.connect(store)
    connection.executescript(schema_sql(BASE))
    connection.close()
    before = store.read_bytes()
    bad = parse_change_set(ticket(sql="ALTER TABLE rates ADD COLUMN other TEXT;"), name="T")
    with pytest.raises(SpecificationError):
        migrate_store(store, BASE, [bad])
    assert store.read_bytes() == before and not (tmp_path / "app.db.changeset").exists()
