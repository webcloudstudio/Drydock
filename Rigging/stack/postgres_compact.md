<!-- Compacted from Rigging/stack/postgres.md sha256=5f6680d2e3ddbdc64e7af464e81d255488a9b407a1795c60029670d526a5f25d on 2026-11-02 by drydock rigging compact — regenerate with: drydock rigging compact --include-file {rel_source} -->

## Foundation Contract

The published Python binding follows. Go callers use the language-native API in
`languages/go/go.md`; Go tests run through the existing Blueprint AC container.
Carried verbatim into `postgres_compact.md`.

- package: persistence
- entry: open_database(dsn) -> Database
- fixture: db_session
- fixture_source: persistence/testing.py

### How is this engine configured and initialized?

Provide a running PostgreSQL server and a `postgresql://` DSN through `DATABASE_URL`; keep
credentials out of source control. The shipped Python binding uses `psycopg` or `psycopg2`;
declare `psycopg[binary]` in project dependencies. Drydock applies generated `schema.sql` at the DATABASE step; later acceptance verifies without
reprovisioning. Explicit Python init uses `persistence.initialize_database(dsn)` to create missing
tables/indexes on the selected store, preserving existing data. Declare schema
changes in `DATABASE.md`; idempotent creation does not migrate existing tables. Provision schema
migrations separately when existing data must be retained.

### How does this engine implement the shared persistence contract?

The shipped Python binding is `Rigging/languages/python/persistence/postgres.py`, used through `persistence.db` and
`open_database(dsn)`. Call declared table operations; configure DATABASE_URL with the PostgreSQL DSN before provisioning and use `db_session()`
against that store. SQLite does not verify PostgreSQL. The
engine binds parameters and returns generated IDs with `RETURNING`. PostgreSQL enforces declared
lengths and types. Shipped-library tests include driver doubles; actual PostgreSQL behavior
requires an integration run against a server. The Go binding is `languages/go/persistence/postgres.go`, verified against this engine.
Use `OpenDatabase(ctx, dsn)` and generated typed methods; `OpenSession(ctx, dsn)` supplies
a test store. The Go library is linked as `drydock.local/persistence`.

**How the Python binding is built.** Drydock builds this foundation deterministically. No build agent writes,
edits, or replaces any file listed below.

1. Plan declares the store in `DATABASE.md`: every table, every column, and each access pattern's
   `Repository operation` as `<table>.<verb>`.
2. Plan emits the story that implements `DATABASE.md`, with `persistence.md` and `postgres.md` in
   `stack:`. That story is the DATABASE step. Its builder writes no persistence code.
3. Before that story's step runs, Drydock writes the package into the build root, so a story in
   the same step can import it:

| Layer | File | Origin |
|---|---|---|
| Library | `persistence/db.py` | shipped `Rigging/languages/python/persistence/db.py`, copied unchanged: `Database`, statement construction, parameter binding, engine selection |
| Engines | `persistence/sqlite.py`, `persistence/postgres.py` | shipped, copied unchanged; the DSN selects one at runtime |
| Builder | `persistence/builder.py` | shipped; store snapshot, restore and reset for Drydock's build harness only, never called by the application |
| Declaration | `persistence/schema.py` | generated from `DATABASE.md`: `SCHEMA` (tables, operations, row dataclasses) and `open_database(dsn)`; contains no SQL |
| Interface | `persistence/__init__.py` | generated; exports `Database`, `PersistenceError`, `UnknownOperation`, `SCHEMA`, `open_database`, `initialize_database` |
| Verification | `schema-verification.json` | generated runtime catalog and count probes |
| Fixture | `persistence/testing.py` | generated; `db_session()` |
| DDL | `schema.sql` | generated from `DATABASE.md`; `CREATE ... IF NOT EXISTS` throughout |

4. Drydock applies `schema.sql` through `open_database` to the configured store — `DATABASE_URL`,
   else `DATABASE_PATH`, else `data/app.db` — at the DATABASE step. Later acceptance verifies
   without provisioning. Explicit Python init can initialize another selected store through
   `initialize_database(dsn)`; the application never authors SQL or replaces generated schema.

Every later story writes callers only: `route → service → db.<table>.<name>(...)`. The package
exposes one attribute per declared table and one method per declared operation. Changing the
store means changing `DATABASE.md` and rebuilding.

Each Kind returns one fixed shape, so a pattern's Output declares the row, never a wrapper
around it:

| Kind | Returns |
|---|---|
| `get` | the Output row, or `None` (Go `nil`) when nothing matches |
| `list` | a list of Output rows, one per record; the Output names the row's columns |
| `create` | the Output row, read back by key; the key when no Output is declared |
| `update` | the Output row, read back by its Match, or `None` when nothing matched; the count when it reaches many rows or no Output is declared |
| `upsert` | the Output row inserted or replaced, read back by its Match |
| `delete` | the Output built from its Match, or `None` when nothing matched; the count when it reaches many rows or no Output is declared |

```python
# persistence/testing.py — generated by Drydock
@contextmanager
def db_session() -> Iterator[Database]: ...
def committed_session() -> Iterator[Database]: ...

# application code
from persistence import open_database

db = open_database(config.database_path)

# a criterion
from persistence.testing import db_session

with db_session() as db:
    row = db.<table>.create(...)  # the declared Output row

# conftest.py
import pytest
from persistence import testing

@pytest.fixture
def db_session():
    with testing.db_session() as db:
        yield db
```

`db_session()` opens the configured application store (DATABASE_URL, else DATABASE_PATH,
else data/app.db). Schema is provisioned only at the DATABASE step. Pass the yielded database into
the feature. Under the acceptance harness, every database the criterion's process opens, including
this fixture, the application behind `web_client()`, and commands run through `cli_runner()`, joins
one transaction that the harness rolls back when the criterion ends, pass or fail. Leaving the
`with` block rolls nothing back, so a later request still sees the setup. Outside the harness (the
project's pytest suite) the fixture starts its own transaction and rolls it back on exit. It never
creates a temporary database or applies schema. `committed_session()` opens the same store with
autocommit for project tests that need committed state, and joins the harness transaction under
acceptance. A process the criterion launches cannot see that transaction and must not depend on
its rows. Never reset the database or delete unrelated records. The store is populated and
shared by every test: assert only rows the test owns, or a change relative to a value read first,
never an absolute aggregate such as the latest date, a total count or a minimum.

---

# PostgreSQL — Contract Surface

## Connection and access

### config_key

The production database is selected from a PostgreSQL DSN.

| Key | Required value |
|---|---|
| DSN | `postgresql://...`, supplied through the typed `Config` class from the environment |

Constraints: Add `psycopg[binary]` to project dependencies for production PostgreSQL access. Credentials must not be stored in the repository.

### db.<table>.<verb>(...)

Callers access generated persistence operations through the table and verb interface.

Constraints: Do not write hand-coded cursors, connection pools, SQL strings, or access layers. PostgreSQL access is supported for Python and Go Targets; other languages declaring `DATABASE.md` fail before planning.

## Schema and validation

### Rule: schema-generation

The persistence schema is generated from `DATABASE.md`, and PostgreSQL is the production schema authority.

Constraints: Explicit initialization may apply an idempotent creation script but never migrates existing tables. Ordinary startup must not create or alter schema.

### Rule: postgres-validation

PostgreSQL enforces declared column lengths, declared types, and foreign-key creation order.

Constraints: Values exceeding `VARCHAR(n)` are rejected; columns accept only their declared types; referenced tables must be created before citing tables; foreign-key cycles are refused.
