# MEMORY: language_agnostic

| Field | Value |
|---|---|
| Version | 2026-10-19 V1 |
| Description | Generate Python and Go Targets that call Drydock's shipped libraries. |
| Modules | `technology_stack.py`, `Rigging/languages/` |
| Status | Revised implementation delivered; audited 2026-10-31 |
| Target languages | Python and Go |
| Databases | SQLite and PostgreSQL |

## Intent

Drydock remains Python. It generates a Target in the language selected in
`TECHNOLOGY_STACK.md`. Planning, compaction, build and repair use that selection.

## Guardrails

- `2026-10-19` · Work lands on `main` only. Refit methodology is out of scope.

## Details

### Current contract

`2026-11-24` · Python and Go Targets receive startup environment-check examples; Python launchers select the project interpreter before imports. Compiled Go binaries check only declared runtime resources.

`2026-11-01` · Stages 2–3 are implemented under the approved methodology plan: Build pins the
Core/ticket governing set and runs it in a private application repository. The existing build
loop remains the execution owner. Failed candidates retain diffs/commits and restore their private
baseline before repair; application files stay at their prior passing version. Per-copy identity
lives in Git-local metadata, so a clone begins unapplied and reprojects owed Manifest stories.
Verification is semantic-revision/environment scoped; terminal revisions remain visible and cannot
publish. Independent existing-behavior observations and executions append to `criteria.jsonl`.
Publication journals application/Manifest images, applied revisions, Python environments and
resource fingerprints; interrupted candidates recover only evidenced Manifest images. Generated
README/environment outputs are independently rechecked before final publication. Managed SQLite
mutations and external/remote stores without a safe owner stop incomplete; a newly provisioned
owned SQLite schema can publish after owner verification. Git recovery does not roll back stores.

Stage 3 measurement uses the acceptance subprocess adapter and the packaged Python producer.
Each criterion retains a versioned envelope under `refit/traces/`, exact application commit,
semantic revision, process/service correlation, structural elements/call/file-write interactions,
coverage limitations, errors and credential-redacted raw references. Python children inheriting
startup instrumentation participate; native/service coverage remains explicit unknown/unavailable.
Go execution retains its native result contract and emits a limitation envelope. Historical
criterion radii retain deleted identities; Core rollups union explicitly active revisions. Git
rename evidence is required; one selected Core is KNOWN, multiple Cores POSSIBLE. No model hints
or conflict/supersession behavior is introduced. Status/build reports distinguish effective passing
versions, terminal criteria, incomplete Manifest progress and lower-bound measured coverage.
Master-specification differences are recorded here; no specification block was edited.

`2026-10-31` · This topic records the narrowed language-delivery scope. The historical
[original plan](../language_agnostic_implementation_plan_done.md) includes work explicitly deferred here;
its tracing and general prerequisite-graph requirements are not implementation obligations of
this slice. `TECHNOLOGY_STACK.md` owns selection; shared type policy and language-prerequisite
checks govern approval, planning and build. Bundles own native guidance, runners and persistence;
Drydock owns orchestration, evidence and timeouts. This audit changes documentation only.
Assessment uses code inspection and offline tests; no UAT or provider calls were run.
PostgreSQL integration remains conditional on a configured test DSN.

### Objective and scope

The supported workflow is: select the stack, approve it, plan, then build. This work delivers
that workflow for Python and Go. Changing languages on an already planned or built Target is
outside scope; the operator starts a fresh Target. No language-switch recovery, plan fingerprints,
automatic resets or new compact invalidation system are required.

Reuse the shipped language bundles, persistence generators, libraries and acceptance runners.
Agents write application code that calls the libraries. Keep the existing Python implementation
and correct-call behavior.

Also excluded: Refit methodology, database migrations/versioning, impact analysis, per-criterion
coverage/tracing, and new gates that reject pre-existing Target code.

### 1. Select a valid stack

`TECHNOLOGY_STACK.md` remains the only selection record. Add `**Type:**` to selectable Rigging
files and use one count table, `Rigging/rigging_types.json`:

```json
{
  "language":   {"min": 1, "max": 1},
  "database":   {"min": 0, "max": 1},
  "web-server": {"min": 0, "max": 1},
  "cli":        {"min": 0, "max": 1}
}
```

Types absent from the table have no count limit. Rename `persistence-engine` to `database`.
Existing `Foundation`, `Tier` and `Category` fields retain their ordering and grouping roles.
Adding a count rule requires one table row, not another validator.

One function in `technology_stack.py` validates counts, shipped language availability and
language prerequisites. Save, approval, planning and build use it. Resolve language from the
selected Rigging file, never from a free-text technology name. Python and Go are selectable
because each ships its language file, compact and libraries under `Rigging/languages/`.

Use existing `Prerequisite:`/`Prerequisites:` declarations to reject incompatible selections
such as Go plus FastAPI. Remove incidental Python prerequisites from language-independent
infrastructure guidance. Keep CLI, FastAPI, Flask and Django guidance Python-specific.

QuarterDeck renders each `max: 1` type as a radio group; optional types include None. The table
excludes those files from its dropdown. Autosave may retain an invalid draft and shows the
shared validator's errors. Approval, planning and build require a valid stack; planning and
build also require approval before an LLM call. Changing language or database clears approval.

### 2. Supply the selected language everywhere

The language foundation receives the full language file. Every other build and repair prompt
receives its shipped compact, even when the block's `stack:` omits the language. Include it once
and count it in prompt sizing. Missing required guidance is an ordinary resource error.

Pass the selected language into Target compaction jobs so database, architecture and contract
compacts describe interfaces in that language. Keep the existing compaction lifecycle and
freshness rules. Rigging compaction remains unchanged: `go.md` supplies `go_compact.md`, and
`python.md` supplies `python_compact.md`.

Use existing planning context and language resolution; close omissions rather than add a
parallel context mechanism. Existing Python fallbacks can remain behind validated selection.

### 3. Build native applications with shipped libraries

Complete Go guidance with standard-library CLI and `net/http` application layouts and native
test fixtures. Keep the root application module and nested persistence module consistent.
The language foundation initializes the project before persistence generation; Go's root
`go.mod` must exist before linking the persistence module.

Use the existing generators and shipped Python/Go persistence libraries for SQLite and
PostgreSQL. SQL enforces required columns, nullability, defaults and other schema constraints.
The library returns useful errors; it does not duplicate schema validation or add required-column
metadata.

Keep basic interface checks: declared operations and inputs only, and required keys for keyed
operations. A keyless delete must fail without deleting rows. Verify database failures reach
callers and valid calls retain their existing behavior. Do not redesign the library.

### 4. Preserve native test results

Carry native runner results through the outer acceptance executor: pass, failure, skipped or
not-run, unavailable tool, compilation error and timeout. A skipped Go test is neither a pass
nor an ordinary assertion failure. Timeouts terminate child processes. Reuse existing result
and error handling rather than create another execution framework.

### Verification and delivery

Deliver one tested slice per local commit on `main`; no push. Use fake LLM runners only.

| Area | Required evidence |
|---|---|
| Selection | Zero/two languages and two databases fail; selecting no database succeeds; Go plus FastAPI fails; a new count-table row is enforced |
| QuarterDeck and CLI | Draft errors are visible; invalid approval fails; unapproved/invalid plan and build stop before an LLM call |
| Context | Python and Go guidance reaches build/repair even without a block-level language entry; each Target compaction role receives the language |
| Native applications | Temporary Python and Go CLI/HTTP fixtures work; language initialization precedes persistence generation |
| Persistence | Both language libraries work with SQLite and PostgreSQL; keyless delete changes no rows; database errors reach callers |
| Acceptance | Native outcomes remain distinguishable; timed-out child processes terminate |
| Packaging | Installed-wheel language resources resolve correctly |

Run lint and the regression suite. Report unavailable Go, CGO/C compiler or PostgreSQL DSN
prerequisites as missing verification, never as passes. Do not run UAT or touch its evidence.

Update README, changelog and affected design behavior in `foundations.md`, `run.md`, `plan.md`,
`rigging.md`, `build.md` and `acceptance_criteria.md` with the implementation. Leave the master
specification unchanged unless separately authorized.

The work is complete when the supported select → approve → plan → build workflow passes these
checks for Python and Go, with correct existing Python calls unchanged.

## Decisions

- None.

## Questions

- None.

## Actions

- `2026-11-24` · Startup-check changes: focused Python/Go tests, lint, and wheel resource inspection pass. Full suite showed failures in the sandbox and did not finish; identify failures and complete regression verification. The FxRates launcher remains unchanged until its Target is rebuilt and independently verified.

- None.

## Working Notes

- `2026-10-31` · Post-merge audit: stack selection, native Python/Go CLI/HTTP fixtures,
  Go generation/SQLite execution, shipped Python persistence, native outcome propagation,
  compaction language context, packaging declarations and process-group timeout regression:
  87 passed; two live PostgreSQL cases skipped because `DRYDOCK_TEST_POSTGRES_DSN` was unset.
  Six additional cases passed for mandatory/costed language context, planning preflight,
  QuarterDeck approval and invalid drafts. The prior merge verification also passed 115 cases
  covering refit, Manifest editing, bundles and packaging declarations. These checks do not
  establish a newly installed-wheel smoke test or end-to-end model build convergence.
