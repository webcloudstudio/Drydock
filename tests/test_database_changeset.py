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


# ---------------------------------------------------------------------------
# Contract derivation (RS-16): DATABASE.md sections follow from the SQL, not a model
# ---------------------------------------------------------------------------


def _derive(sql: str):
    from drydock.database_changeset import ChangeSet, derive_contract_changes

    contract, changed = derive_contract_changes(BASE, sql, name="T")
    assert validate_change_set(BASE, [], ChangeSet("T", sql, contract)) == ""
    return contract, changed, effective_text(BASE, [ChangeSet("T", sql, contract)])


def test_added_column_reaches_every_whole_row_output_as_rebuild():
    contract, changed, after = _derive(
        "ALTER TABLE rates ADD COLUMN source TEXT NOT NULL DEFAULT 'ECB';"
    )
    assert changed == ("FEATURE-ECB-001", "FEATURE-ECB-002", "FEATURE-ECB-003")
    patterns = parse_database_contract(after).by_id()
    for identifier in changed:
        assert patterns[identifier].compatibility == "rebuild"
        assert [f.name for f in patterns[identifier].outputs][-1] == "source"
    # A write Input never gains a defaulted column: existing writers keep working.
    assert [f.name for f in patterns["FEATURE-ECB-003"].inputs] == ["date", "currency", "rate"]
    rates = sqlite_schema_tables(after)[0]
    assert next(c for c in rates.columns if c.name == "source").default == "'ECB'"


def test_nullable_added_column_has_its_caller_type_and_a_nullable_cell():
    contract, _, after = _derive("ALTER TABLE rates ADD COLUMN note TEXT;")
    assert contract.count("| note | str |") == 3 and "| note | TEXT | Added by T. |" in contract
    note = next(c for c in sqlite_schema_tables(after)[0].columns if c.name == "note")
    assert not note.not_null


def test_already_declared_index_changes_no_contract():
    contract, changed, after = _derive(
        'CREATE INDEX IF NOT EXISTS "rates_currency_date_idx" ON "rates" ("currency", "date");'
    )
    assert (contract, changed) == ("", ())
    assert after == BASE


def test_new_composite_index_is_a_bullet_and_no_caller_change():
    contract, changed, after = _derive("CREATE INDEX rates_rate_date ON rates (rate, date);")
    assert changed == ()
    assert "- INDEX (rate, date)" in contract
    assert any(c.columns == ("rate", "date") for c in sqlite_schema_tables(after)[0].constraints)


def test_renamed_column_is_renamed_in_inputs_outputs_match_and_order():
    _, changed, after = _derive("ALTER TABLE rates RENAME COLUMN currency TO code;")
    assert set(changed) == {"FEATURE-ECB-001", "FEATURE-ECB-002", "FEATURE-ECB-003"}
    listing = parse_database_contract(after).by_id()["FEATURE-ECB-002"]
    assert "code" in listing.match and ("code", "asc") in listing.order
    assert [f.name for f in listing.outputs] == ["date", "code", "rate"]
    assert "- UNIQUE (date, code)" in after


@pytest.mark.parametrize(
    ("sql", "message"),
    [
        ("ALTER TABLE rates ADD COLUMN source TEXT NOT NULL DEFAULT ECB x;", "quote string"),
        ("CREATE TABLE notes (id INTEGER PRIMARY KEY);", r"creates table\(s\) notes"),
        ("ALTER TABLE rates DROP COLUMN rate;", r"dropped column\(s\) rate"),
        ("CREATE INDEX rates_rate ON rates (rate);", "one-column non-unique index"),
    ],
)
def test_underivable_change_is_refused_with_the_accepted_form(sql, message):
    from drydock.database_changeset import derive_contract_changes

    with pytest.raises(SpecificationError, match=message):
        derive_contract_changes(BASE, sql, name="T")
