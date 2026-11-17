---
drydock_blueprint_id: 279bb521-d2f0-4273-841f-0f4bedaeffcf
drydock_core_id: 279bb521-d2f0-4273-841f-0f4bedaeffcf
---
# DATABASE: FxRates

| Field | Value |
|-------|-------|
| Version | 20261105 V1 |
| Description | Persistence contract for ECB currency rates. |
| Depends On | ARCHITECTURE.md |
| Provides | rates.get, rates.list, rates.upsert |

## Persistence Boundary

| Boundary | Rule |
|----------|------|
| Raw storage access | Only the generated `persistence/` package reaches the store. |
| Caller dependency | Features use the declared rate access patterns and DTOs, not the schema. |
| Implementation | Generated from this file at the DATABASE build step; application code does not write persistence code or SQL. |

## Access Patterns

### FEATURE-ECB-001 — Retrieve a rate by publication date and currency

| Field | Value |
|-------|-------|
| Owner | DATABASE.md |
| Access | read |
| Repository operation | `rates.get` |
| Compatibility | unchanged |

Input: `RatesGetInput`

| Field | Type |
|-------|------|
| date | str |
| currency | str |

Output: `RatesGetOutput`

| Field | Type |
|-------|------|
| date | str |
| currency | str |
| rate | str |

### FEATURE-ECB-002 — List rates with optional date and currency filters

| Field | Value |
|-------|-------|
| Owner | DATABASE.md |
| Access | read |
| Repository operation | `rates.list` |
| Kind | list |
| Match | `date`, `currency` |
| Order | `date` asc, `currency` asc |
| Compatibility | unchanged |

Input: `RatesListInput`

| Field | Type |
|-------|------|
| date | str |
| currency | str |

Output: `RatesListOutput`

| Field | Type |
|-------|------|
| date | str |
| currency | str |
| rate | str |

### FEATURE-ECB-003 — Insert or replace a rate

| Field | Value |
|-------|-------|
| Owner | DATABASE.md |
| Access | write |
| Repository operation | `rates.upsert` |
| Kind | upsert |
| Match | `date`, `currency` |
| Compatibility | unchanged |

Input: `RatesUpsertInput`

| Field | Type |
|-------|------|
| date | str |
| currency | str |
| rate | str |

Output: `RatesUpsertOutput`

| Field | Type |
|-------|------|
| date | str |
| currency | str |
| rate | str |

## Schemas

## `rates`

| Field | Type | Notes |
|-------|------|-------|
| date | TEXT NOT NULL | ECB publication date in YYYY-MM-DD form. |
| currency | TEXT NOT NULL | Three-letter uppercase currency code. |
| rate | TEXT NOT NULL | Published ECB rate text, preserved exactly. |
| id | INTEGER PK | Generated surrogate primary key. |

- UNIQUE (date, currency)
- INDEX (currency, date)

## Migrations

Each relational change has one staged record in `migrations/MIGRATION-<AccessPatternId>.md`. The record carries upgrade and downgrade snippets and progresses from planned to built when the DATABASE build story completes.

| Access Pattern | Revision | State |
|----------------|----------|-------|
| FEATURE-ECB-001 | 1 | planned |
| FEATURE-ECB-002 | 2 | planned |
| FEATURE-ECB-003 | 3 | planned |

## Config (.env)

| Key | Type | Required | Notes |
|-----|------|----------|-------|
| DATABASE_URL | SQLite DSN or path | No | Takes precedence when set. |
| DATABASE_PATH | SQLite path | No | Used when DATABASE_URL is unset. |
| — | — | No | Defaults to `data/app.db` when neither variable is set. |

## File Stores

| Store | Root dir | Notes |
|-------|----------|-------|
| — | — | None. |

## External Services

| Service | Wrapper | Notes |
|---------|---------|-------|
| — | — | None. |

## External Libraries

| Library | Ownership | Distribution | Consumer Contract |
|---------|-----------|--------------|-------------------|
| Generated persistence package | Persistence boundary | Shipped library and generated schema | All application database access uses `open_database` and declared `db.rates` operations; explicit initialization uses `initialize_database`. |

## Programmatic Acceptance

=== AC rates-get-roundtrip ===
Intent: The generated get operation retrieves a rate by its unique date and currency key after it has been stored.
Requires: python-package=pytest; scope=test

from persistence.testing import db_session

with db_session() as db:
    date = "2099-01-02"
    currency = "ZZZ"
    rate = "0.943"
    db.rates.upsert(date=date, currency=currency, rate=rate)
    row = db.rates.get(date=date, currency=currency)
    assert row is not None
    assert (row.date, row.currency, row.rate) == (date, currency, rate)
=== END AC rates-get-roundtrip ===

=== AC rates-list-roundtrip ===
Intent: The generated list operation returns stored rates in ascending date and currency order and preserves the supplied rate text.
Requires: python-package=pytest; scope=test

from persistence.testing import db_session

with db_session() as db:
    rows_to_store = [
        ("2099-01-03", "ZZZ", "1.5"),
        ("2099-01-02", "YYY", "0.943"),
        ("2099-01-02", "ZZZ", "7.45"),
    ]
    for date, currency, rate in rows_to_store:
        db.rates.upsert(date=date, currency=currency, rate=rate)
    observed = db.rates.list()
    expected = sorted(rows_to_store, key=lambda item: (item[0], item[1]))
    actual = [(row.date, row.currency, row.rate) for row in observed if (row.date, row.currency) in {(d, c) for d, c, _ in rows_to_store}]
    assert actual == expected
=== END AC rates-list-roundtrip ===

=== AC rates-upsert-replaces ===
Intent: The generated upsert operation atomically replaces the stored text for an existing date and currency key.
Requires: python-package=pytest; scope=test

from persistence.testing import db_session

with db_session() as db:
    date = "2099-01-04"
    currency = "ZZZ"
    first_rate = "0.943"
    replacement_rate = "0.9430"
    db.rates.upsert(date=date, currency=currency, rate=first_rate)
    db.rates.upsert(date=date, currency=currency, rate=replacement_rate)
    row = db.rates.get(date=date, currency=currency)
    assert row is not None
    assert row.rate == replacement_rate
=== END AC rates-upsert-replaces ===

## User Acceptance

- None.

## Guardrails

- Store rates as text and preserve the ECB's published spelling exactly.
- Declare the natural unique key as `(date, currency)`; replacing that key must not create a duplicate.
- Application code accesses SQLite only through the generated persistence library and never opens a driver directly.
- Initialization is performed through the persistence initializer and preserves existing data.
