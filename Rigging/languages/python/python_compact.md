<!-- Compacted from Rigging/languages/python/python.md sha256=b25b6649d6fe1d57e285ad76f8845adc57b8bfe99849dedd2710adf20fea6b4a on 2026-11-24 by Rigging maintenance -->

## Foundation Contract

- source_root: ./
- test_command: pytest -q
- environment: `.venv`, created by `uv venv` and activated by launchers in `bin/`
- dependencies: `pyproject.toml` and committed `uv.lock`

The language foundation owns the project root, environment, dependency manifest, and test runner.
Later foundations add their packages to this tree without replacing those contracts.

### Startup environment check

Copy `Rigging/languages/python/check_environment.py` into the application and call
`require_environment` before third-party imports, passing the import names required for startup.
Stop with its diagnostic on failure. Root executables as well as `bin/` launchers must select
`.venv/bin/python` (Windows: `.venv\Scripts\python.exe`) before starting Python; do not rely
on the caller's PATH. If the environment is missing, explain how to install the declared
project dependencies. Check the actual entry point with an unrelated Python on PATH. Do not
install dependencies automatically at application startup.

### How do we execute and measure Acceptance Criteria in this language?

An Acceptance Criterion (AC) is an executable check of Blueprint-required behavior. Use the
existing Programmatic Acceptance format: a Python script with assertions against the built
product. Drydock executes each criterion through `languages/python/acceptance/runner.py`; `pytest -q`
runs the project test suite. Retain the criterion ID, observed values, stdout/stderr and result;
an assertion failure fails the check. The harness reports failure operands and available case
counts. Code coverage and persistence interactions require explicit instrumentation; record
available observations as key/value data associated with the criterion. Missing observations
are unknown, not proof that code or an interaction was unused.

Versioned Refit builds measure each criterion independently with the shipped
`acceptance/measurement.py` producer. It observes application Python symbols/lines, call edges
and application-relative file-write targets. Python children inheriting the measurement
bootstrap share criterion/service correlation. Traces omit argument, local and return values.
Native code, already-running services and children bypassing Python startup remain unknown;
file-write coverage is partial. Missing traces establish no absence of impact. Envelopes retain
producer/version, exact criterion revision, application commit and raw evidence references.

### How does this language provide the shared persistence contract?

Use `stack/persistence.md`. Drydock copies `Rigging/languages/python/persistence/{db,sqlite,postgres}.py` and generates
`persistence/{schema,__init__,testing}.py` plus `schema.sql` from `DATABASE.md`. Call
`open_database(dsn)` and `db.<table>.<operation>(...)`; use `persistence.testing.db_session()`
for criteria. Explicit init commands use `persistence.initialize_database(dsn)` to apply generated
creation DDL to the selected store and preserve existing data; close the returned database.
Ordinary opens do not initialize. SQLite uses the standard library; PostgreSQL needs `psycopg[binary]` in the project
dependencies. Both engines ship together and the DSN selects the engine. Library verification
lives in `tests/test_shipped_database.py`; a Target still verifies its own schema and operations.

## Consumer Rules

- Python >=3.11; use modern type hints on public interfaces and named cross-package data shapes.
- Centralize typed runtime settings; use Blueprint names and defaults. Keep secrets out of Git and logs.
- Keep behavior in importable modules; launchers activate `.venv` and invoke modules.
- Use pytest with isolated external state; all test gates run `pytest -q`.
