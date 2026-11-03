<!-- Compacted from Rigging/stack/persistence.md sha256=95b2a88c252ac4ea1c1013883f21bbed0eefca25986461c9c1a26857c5c41b5a on 2026-11-02 by drydock rigging compact — regenerate with: drydock rigging compact --include-file {rel_source} -->

# Persistence & Service Encapsulation — Contract Surface

## Database

### function `persistence.initialize_database(dsn)`

Initializes missing tables and indexes in the selected store and returns an open database.

**Returns:** `Database`

**Constraints:** Applies generated idempotent DDL only; preserves existing data; does not migrate, reset, or delete rows; callers close the returned database.

### function `persistence.open_database(dsn)`

Opens an existing store without initializing its schema.

**Returns:** `Database`

**Constraints:** Uses `DATABASE_URL`, then `DATABASE_PATH`, then `data/app.db`; callers close the returned database.

### `Database.<table>.<operation>`

Executes a declared generated persistence operation.

| Input | Type |
|---|---|
| Declared operation `Input` fields | `str`, `int`, `float`, `bool`, or `bytes` |

**Returns:** A frozen row dataclass, `None`, a list of rows, or an integer row count according to the operation contract.

**Constraints:** Only declared keyword arguments are accepted. Unknown operations raise `UnknownOperation`. Callers use synchronous methods and do not access connections, threads, locks, schemas, or SQL.

### `db.<table>.get`

Retrieves a row selected by a unique-key match.

**Returns:** Row or `None`.

### `db.<table>.list`

Retrieves rows using optional declared filters.

**Returns:** List of rows in the declared order, or unspecified order when no order is declared.

### `db.<table>.create`

Creates one row using every declared input field.

**Returns:** Created row.

### `db.<table>.update`

Updates rows selected by the declared match, defaulting to the primary key.

**Returns:** Updated row or `None` for a unique match; integer count for a many-row match.

### `db.<table>.upsert`

Inserts or replaces a row selected by exactly one unique-key match.

**Returns:** Upserted row.

### `db.<table>.delete`

Deletes rows selected by the declared match.

**Returns:** Output built from the match or `None` for a unique match; integer count for a many-row match.

### Rule: operation-surface-contract

Each declared operation exposes its table and name, kind, match terms, input fields, output fields, row cardinality, order, SQL, and a 12-hex-digit SHA-256 contract fingerprint.

**Constraints:** Callers build against `DATABASE_compact.md`'s generated `Operation Surface`; they must not depend on schema details or compose read-then-write operations.

### Rule: operation-matching

Match fields select rows using AND semantics. Bare fields use equality; comparison terms support `=`, `<`, `<=`, `>`, and `>=`.

**Constraints:** No OR, joins, unsupported operators, or SQL outside `persistence/`. Unique-key matches reach at most one row; other matches may reach many rows.

### Rule: persistence-boundary

All persistence and external-service access passes through typed encapsulation classes.

**Constraints:** Application code must not execute raw SQL, read `os.environ`, open application files directly, import `sqlite3`, `psycopg`, or cloud SDKs, or write repositories, DAOs, ORM models, session factories, migrations, or DDL.

## Configuration

### `Config.load`

Loads and validates one immutable environment-derived configuration.

| Field | Source | Type | Required |
|---|---|---:|---:|
| `secret_key` | `SECRET_KEY` | `str` | Yes |
| `database_path` | `DATABASE_PATH` | `str` | No; defaults to `data/app.db` |
| `port` | `APP_PORT` | `int` | No; defaults to `5001` |
| `debug` | `APP_DEBUG` | `bool` | No; true only when value is `1` |

**Returns:** Frozen `Config`.

**Constraints:** Missing required variables or malformed typed values fail at startup. No `Dev`, `Prod`, or `Test` subclasses exist; only `Config` reads environment variables.

## Files

### `FileStore.__init__(root: str)`

Creates a typed file store rooted at the supplied directory.

### `FileStore.read(name: str)`

Reads a UTF-8 application file by name.

**Returns:** `str`.

### `FileStore.write(name: str, data: str)`

Writes UTF-8 application data by name.

**Returns:** `None`.

### `FileStore.list(pattern: str = "*")`

Lists files matching a glob pattern.

**Returns:** `list[str]` of file names.

**Constraints:** Callers must not construct application paths or call `open()` or `shutil`; path-traversal validation and atomic writes belong to `FileStore`.

## External Services

### `ServiceClient.__init__(backend, name: str | None = None)`

Creates a service wrapper with a backend handle and named logger.

### `ServiceClient._guard(op, *args, **kwargs)`

Executes a backend operation and logs failures before re-raising exceptions.

### `MessageBus.publish(topic: str, payload: dict)`

Publishes a typed payload to a topic.

**Returns:** `str`.

### `MessageBus.subscribe(topic: str, handler)`

Registers a handler for a topic.

**Returns:** `None`.

**Constraints:** Service wrappers extend `ServiceClient`, expose typed methods, and never expose SDK clients to callers.

## Acceptance

### function `drydock_acceptance.database_environment`

Creates an isolated SQLite configuration context for acceptance criteria.

| Parameter | Type | Constraint |
|---|---|---|
| `url` | relative file name | May use the `sqlite://` prefix |
| `path` | relative file name | Fallback database path |

**Returns:** Temporary root path context.

**Constraints:** Sets absolute `DATABASE_URL` and `DATABASE_PATH`, changes cwd to the yielded `Path`, creates no schema or parent directory, and restores both variables and cwd on exit. Empty values unset neither variable; only `url` accepts `sqlite://`.

### function `persistence.testing.db_session()`

Provides a test database session for ordinary persistence tests.

**Returns:** Database context.

**Constraints:** Uses the harness-owned disposable store; callers must not hardcode or inspect `data/app.db`, commit, clean up, or open transactions.

### Rule: acceptance-transaction

Each Python acceptance criterion runs inside one harness-owned transaction that rolls back on success or failure.

**Constraints:** Databases opened by `db_session()`, `web_client()`, and `cli_runner()` join that transaction. Seed through `db_session()` and pass the database into feature operations. Process-launched criteria cannot depend on rows written in the transaction.

### Rule: configuration-acceptance

Acceptance criteria must verify configured URL priority, prefix stripping, fallback behavior, default `data/app.db`, explicit initialization, repeatability, and preservation through the declared product interface.

**Constraints:** Criteria must not replace `DATABASE_URL` or `DATABASE_PATH`, create temporary schemas, apply DDL directly, assume an empty store, or use unrelated CRUD against unprovisioned paths.
