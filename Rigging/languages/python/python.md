# Python Foundation

**Type:** language
**Version:** 20261018 V5
**Foundation:** language
**Tier:** language
**Category:** Language
**Description:** Python project foundation and cross-package contracts

Prerequisite: `stack/common.md`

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

## Rules

- Target Python 3.11 or newer. Declare the supported version in `pyproject.toml`.
- Keep runtime settings in one typed configuration boundary. Document supported environment
  variables in `.env.example`; keep `.env` and secrets out of Git. Use project-specific names and
  defaults from the Blueprint rather than examples in Rigging.
- Use modern type hints on public interfaces and named types for data exchanged between packages.
- Put application behavior in importable modules; launchers in `bin/` activate `.venv` and invoke
  those modules. Launchers do not contain business logic.
- Use named Python loggers for application events. Never log secrets.
- Use pytest for behavior and acceptance tests. Isolate external state and dependencies in tests.
  Every launcher and CI test gate runs the published `test_command`.
- Use `uv` for environment and dependency management. Commit `pyproject.toml` and `uv.lock`;
  do not commit `.venv/`.
