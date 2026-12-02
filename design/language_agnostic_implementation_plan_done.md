# Language-Agnostic Target Generation and Library Encapsulation

| Field | Value |
|---|---|
| Date | 2026-10-19 |
| Status | Historical proposal; narrowed by `design/topics/language_agnostic.md`; revised scope implemented |
| Implementation destination | `main` |
| Initial Target languages | Python and Go |
| Initial database engines | SQLite and PostgreSQL |

## Implementation assessment — 2026-10-31

The merged implementation delivers the revised scope in
[the language topic](topics/language_agnostic.md), which explicitly defers per-criterion
coverage/tracing and replaces general dependency resolution with shared type counts and language
prerequisite checks. This original proposal is not a remaining implementation checklist.

Implemented: approved stack selection, Python/Go language context, native CLI/HTTP guidance,
language-specific persistence generation, SQLite/PostgreSQL adapters, native outcome handling,
and process-group timeout cleanup. The original broader promises of transitive prerequisite
resolution/cycle detection, automatic per-criterion application coverage and persistence-operation
observations are not delivered by that revised scope. SQL, rather than duplicated runtime
required-column metadata, enforces schema constraints. Live PostgreSQL verification requires an
explicit test DSN; absent prerequisites are skips, not delivery evidence.

## Objective and boundaries

Drydock remains a Python application. It generates Target application code in the explicitly
selected language. Every relevant planning, build, repair and verification operation uses the
same persisted selection and compatible Rigging contracts.

Reusable persistence and acceptance/measurement support ship as tested language libraries and
adapters. Drydock generates bindings from declarations; build agents write application callers,
not replacement persistence libraries. Shared methodology remains language-neutral, while
language bundles own native implementation details.

This plan covers language selection, compatibility, prompt context, native application
foundations, fresh-database persistence, acceptance execution and per-criterion measurement.
It excludes Refit methodology and state-machine changes, impact analysis, existing-database
conversion, migration generation and migration execution. Ordered database changesets belong
to future Refit work. No changes to the protected master specification are authorized here.

## Settled decisions

- `TECHNOLOGY_STACK.md` in the Target directory remains the authoritative selection. Do not add
  a second editable language selection to `METADATA.md`.
- Exactly one language is required. Zero or one database engine is permitted; two are rejected.
- Other foundation types permit at most one selection and require one when the approved
  application design needs that capability.
- Python and Go ship initially. Additional languages require conforming libraries/adapters and
  compatible foundation guidance; a language name alone does not establish support.
- Required prompt content is resolved and included by Drydock. Correctness does not depend on
  an LLM following references or reading additional files.
- Build execution currently sets `allow_tools=True`; other LLM calls can be text-only. The
  prompt contract works in either case.
- Tracing means per-criterion application coverage and declared persistence-operation evidence.
  Ordered function-call histories and correlated external-service tracing are excluded.
- Database support covers fresh initialization and repeatable same-schema resume. This work
  does not implement migration or conversion of existing databases.

## Ordered implementation

### 1. Selection and compatibility

Add machine-readable Rigging declarations for supported languages and required prerequisites.
Multiple supported languages are alternatives; named prerequisites are required dependencies.
Resolve dependencies transitively, deduplicate them, and reject missing references, cycles and
incompatible selections before planning or building.

Prerequisites may include shared guidance automatically. They must not silently choose a
language, database or application framework for the user. Missing required selections produce
actionable errors.

Use the same validation in QuarterDeck, stack approval, planning and build preflight. Change
database selection from checkboxes to an optional exclusive choice. Remove silent Python
fallbacks when language selection is missing or contradictory.

Acceptance:

- Two languages or two database engines are rejected.
- A Target without database requirements can select no database.
- A Target declaring relational persistence must select an engine.
- Go plus FastAPI is rejected with the incompatible prerequisite identified.
- Missing dependencies and dependency cycles fail before invoking an LLM.

### 2. Minimal, mandatory language context

Maintain a concise build contract within each language's Rigging file: language identity,
source layout, dependencies, native build/test commands and application boundaries. Inject it
into every build and repair prompt regardless of the block's `stack:` entries. Include it in
planning prompts that author Target code or acceptance criteria.

Attach detailed foundation instructions where needed; subsequent consumers receive the
published interface contract. Persistence and measurement instructions accompany steps using
those capabilities. Resolve references into prompt content in Drydock, deduplicate inclusions,
and account for their size during planning and prompt assembly.

Record the resolved selection and contract digests in execution evidence. Preserve essential
contracts through compaction. Audit prompts, templates and shared Rigging for Python-specific
Target assumptions and obsolete SQLAlchemy/Alembic requirements.

Acceptance:

- A Go block omitting `go.md` still receives the Go build contract.
- Required instructions are present even for a text-only runner.
- Go application prompts do not prescribe Python application modules or Python-only frameworks.
- Shared references appear once, and prompt sizing includes the injected contracts.

### 3. Native application foundations

Keep shared application rules language-neutral. Put native entry points, dependency setup and
test fixtures in the selected language's guidance. Ship Go CLI guidance using the standard
library and a Go web foundation using `net/http`, with native testing fixtures. Mark FastAPI,
Flask and Django as requiring Python; the Go web foundation requires Go.

Ensure language initialization precedes dependent foundations. The root Go module must exist
before persistence generation. Reconcile shared guidance with the generated layout, including
the Go persistence module and language-specific return types.

Acceptance:

- Python and Go fixtures each demonstrate a command-line application and an HTTP application.
- Generated code uses native entry points and native tests for the selected language.
- Dependency ordering prevents persistence generation before language initialization.

### 4. Library-based persistence encapsulation

Retain the shipped driver architecture. Python currently uses `sqlite3` and
`psycopg`/`psycopg2`; older guidance still mentions SQLAlchemy and Alembic. Go ships native
SQLite/PostgreSQL drivers. The selected engine governs Target initialization and acceptance
fixtures; PostgreSQL tests must not silently fall back to SQLite.

Preserve requiredness in generated and runtime operation declarations. Reject missing required
inputs before SQL execution. In particular, an omitted required delete predicate must not
become an unrestricted DELETE. Define common observable behavior across language bindings for
declared operations, nulls, identifiers, returned keys, errors and transaction handling.

Drydock owns the shipped libraries and generated interfaces. Application code calls declared
operations through those interfaces; raw database access and alternate agent-written
persistence layers violate the boundary. Keep database drivers and implementation details
inside the library. Provide a shared integration point for measurement and future migrations
without implementing migration behavior now.

Preserve repeatable fresh initialization and same-schema resume behavior. Do not claim that
`CREATE IF NOT EXISTS` migrates an existing schema. Unsupported schema evolution is outside
this delivery and must not be reported as successfully applied migration work.

Acceptance:

- Common fixtures run against Python/Go × SQLite/PostgreSQL.
- Missing required inputs, nulls, text keys, binary values, constraints, rollback and concurrency
  have explicit regression coverage.
- Calling a delete operation without its required identifier fails without removing rows.
- Undeclared operations and inputs are rejected.
- Application callers use the generated interface; native fixtures use the selected engine.

### 5. Native acceptance outcomes and measurement

Retain the Python orchestration container where useful. Define a common adapter result that
distinguishes pass, assertion failure, skipped/not-run, unavailable environment, execution
error and timeout. Preserve these distinctions through baseline classification, reporting and
repair selection. Missing or skipped tests cannot establish acceptance or become ordinary
product failures merely because a wrapper asserted on a Boolean result.

Provide per-criterion application coverage and persistence observations for both languages.
Use language-native coverage adapters and instrumentation in the shipped persistence
libraries. Coverage must measure application code, not just the orchestration wrapper.

Store evidence under the Target's evidence directory, keyed by criterion and attempt. Include
criterion/source identity, observed source regions, declared persistence operation IDs,
outcomes and coverage limitations. Exclude parameter values and credentials. Missing evidence
is unknown, not proof that code or an operation was unused.

Collect measurement during acceptance execution. Normal application operation does not require
tracing. Preserve available evidence from failed and timed-out runs without claiming complete
coverage. Explicitly identify unobserved processes and services.

Acceptance:

- Passing, failing, absent and skipped native tests retain their distinct meanings.
- Missing tools, compilation failures and timeouts are classified correctly.
- Timeout handling terminates child processes.
- Each criterion has independent application coverage and persistence-operation evidence.
- Baseline, repair and regression sweeps retain correct verdicts with tracing enabled.

### 6. Regression verification and delivery

Implement one coherent, tested slice per local commit on `main`; do not push. Preserve other
contributors' work. Update README, changelog and affected design behavior with implemented
behavior. Leave the protected master specification and Refit methodology unchanged.

Verify selection, dependency resolution, prompt inclusion, foundation ordering, native results
and persistence semantics deterministically. Exercise fresh builds and resumes for both
languages with no database, SQLite and PostgreSQL, including native CLI and HTTP fixtures.
Use fake LLM runners for automated orchestration tests; do not spend API credits.

Verify installed-wheel resource resolution and execution outside the source checkout. Run
lint and the applicable regression suite after checking that test paths do not reach published
UAT evidence. Report missing integration prerequisites explicitly; skipped required integration
checks do not establish delivery readiness.

Ed runs UAT after implementation and automated verification. Agents do not inspect or execute
UAT as part of this plan.

## Completion criteria

- One persisted language selection controls every relevant step without Python fallback.
- Compatible native foundations are available for Python and Go.
- Required build context remains small, explicit and independent of model file access.
- Bundled persistence libraries provide tested native implementations of the same declared
  operation contract, with application access encapsulated behind generated interfaces.
- Native acceptance outcomes remain accurate and produce per-criterion coverage and persistence
  evidence with explicit limitations.
- Regression and package verification pass; unavailable integration verification is reported.
- Refit and database migration implementation remain separate work.
