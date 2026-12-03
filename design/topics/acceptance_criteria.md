# MEMORY: acceptance_criteria

| Field | Value |
|---|---|
| Version | 2026-10-15 V1 |
| Description | How a Programmatic Acceptance criterion is recorded, classified, run, repaired, and counted during staged builds. |
| Route | acceptance_criteria |
| Modules | `acceptance.py`, `acceptance_status.py`, `ac_repair.py`, `proof_integrity.py`, `status.py`, `build_run.py`, `criterion_history.py`, `refit_governing.py`, `refit_measurement.py` |
| Prompts | `diagnose_ac_repair.md` |
| Tests | `tests/test_acceptance*.py`, `tests/test_ac_repair.py` |
| Governs | [build](../commands/build.md), [score](../commands/score.md), [plan](../commands/plan.md), [diagnose](../commands/diagnose.md), [status](../commands/status.md) |
| Pending spec | 0 |
| Pending impl | 1 |

## Intent

How a Programmatic Acceptance criterion is recorded, classified, run, repaired, and counted during
staged builds. A criterion is evidence only when it binds to the product, was red before the build,
and measured something; everything else is reported, not charged.

## Guardrails

- None.

## Details

### Current contract

`2026-12-03` · **One AC delimiter intake.** `acceptance.repair_acceptance_markers` applies every deterministic delimiter repair (omitted terminator, then fused boundary) to model output before it is parsed. Callers: `speckit` DATABASE.md and companion acceptance, `refit` change-set replies, `plan_repair._response_blocks` (also used by `diagnose` AC repair). Plan output keeps its per-file normalizers over the same two functions. Before this, the terminator-requiring regexes in Refit and repair replies dropped an unterminated criterion silently. Proof: `tests/test_acceptance.py::test_repair_acceptance_markers_*`, `tests/test_refit.py::test_change_set_with_an_omitted_ac_terminator_is_repaired_not_retried`, `tests/test_plan_repair.py::test_response_block_with_an_omitted_final_terminator_is_still_read`.

`2026-12-03` · Versioned Build reports and omits `ALWAYS_PASSES` and `PREBUILD_PASSES` criteria from candidate execution and publication proof. The pinned verification records retain both statuses. Publication checks usable criteria and independent governed gates.

`2026-12-02` · Programmatic Acceptance uses a fresh bytecode cache prefix for each check and
suppresses cache writes. Python children that inherit the check environment use the same prefix.
The installed application and its existing caches remain available to the operator. Build and
Score grade against the current source bytes even when an edit preserves size and timestamp.
Proof is recorded under BASE-05 in the [Spec Kit review](../plans/speckit/review-results.md).

`2026-12-02` · Parsed Programmatic Acceptance, the build directory's `pyproject.toml` package set
and `TECHNOLOGY_STACK.md` lookups are keyed on file content, not path, mtime and size. A Plan
repair that rewrites `Cite: sources/spec.txt:9` as `:2` keeps the size and can land inside one
mtime tick. Verification then judged the stale parse and rejected a correct repair (BASE-04).
Proof: `tests/test_acceptance.py::test_same_size_rewrite_with_preserved_mtime_is_parsed_again`,
`test_same_size_manifest_rewrite_with_preserved_mtime_is_read_again`.

2026-11-19 · Selector probes suppress Python bytecode writes. Verification commits and environment fingerprints use the same staged fixture inventory, including existing hidden inputs and excluding Python cache paths. Old evidence keeps its recorded environment identity. A cache-contaminated identity cannot provide a cache hit under the corrected inventory. A change to a real fixture still invalidates the fingerprint. Proof: `test_selector_probe_does_not_write_bytecode_in_staged_sources` and `test_verification_inputs_skip_legacy_tracked_bytecode`.

2026-11-19 · A numbered JSON case listing with section, example and source span binds its AC to an original corpus range through `Cite:`. A correction retains independently executable numbered objectives. Plan and Build retain separate check and case counts. See [Plan](../commands/plan.md).

`2026-11-04` · Vacuity analysis (`proof_integrity.analyze_proof`) treats a live import of a
non-stdlib module, or `import_module`/`__import__` of one, as a failure path; stdlib-only or
`except Exception`-swallowed imports stay vacuous. Tests: `tests/test_proof_integrity.py`
(FxRates FX-019).
A stored `ALWAYS_PASSES`/`vacuous` verdict survives a baseline only while the current analyzer
still reaches it (`record_baseline_status`); otherwise it is replaced, also on resume.
The Refit criteria ledger (`refit_build.verification`) applies the same rule, and on resume a
fresh empty-red/current-green status replaces the stale verdict as VALID.

`2026-11-03` · Build baseline observations use an explicit interpreter override when a fresh
Target must provision authorized Python dependencies. A disposable stdlib-only environment
supplies verification tooling outside the product tree; it cannot satisfy package imports from
Drydock's own installed dependencies. Baseline-only error attribution treats missing authorized
packages as dependency deliverables, without changing criterion source, code digest or post-build
prerequisites. Each usable criterion executes independently; a genuinely unavailable runner or
external executable yields no VALID proof. See [Build](../commands/build.md) and
`tests/test_foundation_verification.py`. Missing verification still blocks publication, even
when all current executions pass; no retrospective RED evidence is synthesized.

`2026-11-02` · Versioned Build synchronizes candidate Python dependencies from the locked inputs
before post-agent acceptance. Failed attempts recreate their environment from restored inputs;
environment copying is removed. Application environment synchronization completes before passing
state advances. See [Build's environment recovery contract](../commands/build.md); existing
criterion assertions, verification history and resource ownership remain authoritative.

`2026-11-01` · Stage 4 conflict review runs inside the existing Build attempt and repair budget.
`refit_conflicts` filters exact prior-pass/current-fail revisions, matching execution/fixture
conditions, a later passing requirement in the same Core's durable ordinal order, and measured
overlap on semantically changed symbols or changed file-write targets. Missing native/service
coverage remains unknown and cannot authorize retirement. The configured text-only CLI review
receives code, Intent, order, results and overlap; exact pair/revision/evidence validation permits
one structural correction retry. Unresolved or malformed replies preserve failures.

Decisions remain provisional in attempt evidence. All surviving criteria must be VALID and pass;
independent governed gates retain authority. Final candidate verification repeats review before
publication. The existing publication journal pins ledger pre/post images, application, Manifest
and passing state; recovery rejects concurrent ledger changes and completes evidenced publication
once. Only committed publication exposes SUPERSEDED events and a passing `last_step` containing
the governing versions and retirement event IDs. Original verification/results/traces survive.
Published retirement excludes the earlier identity only when the replacing version is adopted;
per-copy retirement persists after replacement revisions or subsequent retirement. The regression
sweep respects this same eligibility, including during clone catch-up. Status/build reports show
per-copy superseded counts and active Core radii. No new CLI options are introduced.
Specification divergence: the approved methodology plan supplies these contracts; the master
specification remains unchanged. Stage 4 is implemented: the 4,452-pass wide regression, focused completion checks and
extracted-wheel proof are recorded in `design/refit_methodology_plan_done.md`.

`2026-11-01` · Legacy repair-owned terminal statuses migrate to persistent criterion identity
before any model call. Unchanged UNFIXABLE revisions remain terminal; an Intent/proof/prerequisite
revision invalidates only its code-only status cache, preserving immutable old-revision history.
Criterion writes use `refit_transaction.Operation` journals; torn appends preserve their bytes
and recover once with the original event IDs before another build. Candidate environment and
owned empty-directory recovery retain the prior software baseline.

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

`2026-11-01` · Versioned Build uses `refit_build.BuildPublication` around the existing loop.
Committed governing proofs include selected and applied revisions with persistent criterion IDs.
Application-copy identity lives in local Git metadata; clones begin with empty applied state.
Private candidate repositories retain failed work. Only a nonempty fully passing governing set
and passing declared independent gates authorize publication. Application files (including owned
ignored outputs), candidate commit, Manifest and `refit/builds/<id>.json` are journaled together.
Recovery rejects competing files/heads; SQLite content changes require their resource owner and
cannot be published as a Git rollback. Status/build reports distinguish passing state and terminal
criteria. The stage-wide regression and completion evidence are recorded in the methodology plan.
The master specification is unchanged; these are approved methodology-plan behavior additions.

`2026-11-01` · Stage 2 increment: `refit_governing.select_governing` selects committed Core,
selected ticket and previously applied revisions, excludes future tickets, and loads historical
proofs from Git after source deletion. Persistent criterion IDs prevent local-label collisions.
`criterion_history` independently reduces verification, existing-behavior and execution events;
UNFIXABLE semantic revisions remain terminal. Refit readiness journals `criteria.jsonl` events,
reuses exact revision/environment verification, and re-verifies changed Intent or supplied
fixture bytes. Verification inputs are committed before the verifier runs. Conflicting event-ID
retries are rejected. Build now consumes these selectors through private candidates; stage completion verification is in progress. No backwards compatibility is required.

`2026-10-31` · Refit intake reuses `parse_programmatic_acceptance_text`, `analyze_proof`, `acceptance-status.json` and the empty-tree baseline to decide READY_TO_BUILD. A recorded terminal or excluded status for unchanged code blocks readiness. Revision references in `specifications.jsonl` digest Intent, proof and declared prerequisites, unlike `code_sha256`, which binds only code. Per-build selection and append-only execution history remain Refit stage 2.

`2026-10-28` · Acceptance parsing and probe repair share declaration-boundary detection.
Whitespace-only blanks and blanks between metadata lines do not terminate declarations;
repair replaces all probe declarations while retaining the original proof and other metadata.

`2026-10-28` · Probe repair preserves original Intent, metadata and proof byte-for-byte while
applying only the returned probe declarations; the original selector remains the proof target.

`2026-10-28` · Plan repair can recover a matching full listing command into a flag-only probe,
selecting the supported output protocol and retaining the existing nonempty-selection gate.

`2026-10-27` · Build agents can import the shipped `database_environment` helper for local practice; only the Drydock acceptance runner owns the authoritative verdict. Weak status guidance describes an individual assertion and asks for whole-criterion review; it does not claim later assertions pass.


| Concern | Contract |
|---|---|
| Authority | Source-derived behavior and independent governed evidence. |
| Scope | Each criterion is isolated; project pytest outside the harness has different transaction ownership. |
| Invariants | Preserve supplied published text; Plan-selected fixtures and expected results need no source provenance. |
| Uncertainty | No static provenance check exists; a failed criterion never authorizes changing its expected value. |
| State | Harness rollback remains canonical CRUD isolation; each criterion process runs on the one populated store, snapshotted and restored (`criterion_store_snapshot`); configuration-only SQLite tests use harness-owned disposable cwd/DSNs, without schema; agent-call stores are populated copies. |
| Proof | Serialized-fixture round trips, schema/state isolation and negative oracle regressions. |

`2026-10-26` · `drydock_acceptance.py` is copied beside each Python criterion and runner,
using the Target interpreter without importing Drydock. `database_environment(url=None,
path=None)` allocates a scratch cwd, confines configured file names to it and restores both
DSNs/cwd even on exceptions. It provides no schema and is for configuration/open-failure
assertions, not CRUD. Existing static direct-environment/schema guards remain intact. The
fixture owns the permitted configuration mutation; it is not a filesystem/process sandbox.
Absolute/remote/traversal paths are refused. Tests prove canonical bytes and parent state
survive, including exceptions, and the fixture imports in the real acceptance subprocess.

`2026-10-27` · Source-required explicit init can be exercised through the product
interface within `database_environment`. The fixture still creates no schema; generated Python
initialization validates and applies only CREATE TABLE/INDEX IF NOT EXISTS and participates in
the existing harness transaction. Fresh-store/init-repeat/preservation checks may use that
scratch store, while unrelated CRUD continues against the provisioned canonical store. Ordinary
execute_script and driver escapes remain forbidden inside rollback. No assertion or fixture is
weakened to accommodate the former build-only initialization restriction.

Historical dated entries follow; where behavior has changed, this current contract and the
newest dated entry describe the implemented behavior. See [stabilization](../topics/stabilization.md).

`2026-10-26` · `ProgrammaticAcceptance.intent_lines` keeps each `Intent:` line exactly as authored,
in order; `intent` remains the normalized join with ID fallback. Result types carry the lines into
Build repair. Plan and AC repair already send the raw block (`tests/test_ac_intent.py`).

`2026-10-26` · The unknown-decimal-provenance advisory is removed. Plan may select
inputs and calculate expected results that do not appear in sources (`tests/test_acceptance_oracle.py`).

`2026-10-26` · Unrecognized decimal provenance is advisory, with no semantic repair. Serialized
fixture round trips preserve exact text. Agent test DSNs are disposable for SQLite; canonical
acceptance still uses its harness-owned lifecycle. A private pre-call store snapshot is retained
on detected mutation, never automatically restored over possible concurrent writers.

`2026-10-26` · Staged selection probes share their executable validator between source-aware
planning admission and `plan verify`; a rejected expression can be reauthored inside the bounded
artifact repair loop before serialization and lineage. Mechanical repair preserves its narrower
scope. Recovery routing is shared with execution so authoring faults recommend replanning.
The probe contract explicitly names supported literal arguments and canonical abspath; runtime
f-strings are not evaluated to prove selection. Prompt examples use supported path forms.

`2026-10-25` · Ordered-oracle and process-readiness checks live in
`acceptance_oracle.py` and run at admission and verification without executing proofs. Ordered
rows are checked only when the declared keys, projected columns, and fixture values are statically
resolvable; unsupported expressions remain unjudged. Immediate spawn-only liveness checks are
rejected narrowly, not treated as a general proof of correct readiness. UAT receipts describe
outcomes without automatically assigning product/harness ownership. OutcomeTally uses the same undetermined-ownership field in its serialized counts; the old
product/harness aliases are removed rather than retaining contradictory terminology.


`2026-10-24` · Native Go `not-run` is `VALID product-missing` at baseline, extending
`c6a910f`'s absent-file rule. Skip and unavailable retain `ERROR environment`; post-build
not-run stays UNVERIFIED and cannot pass. A real temporary Go module regression observes the
missing test, runs it unverified, writes the required test, and observes a pass through the same
acceptance executor. Repair feedback summarizes excluded criteria after actionable diagnostics;
receipts count unverified results outside the graded PASS/FAIL denominator. CSV success-fixture
authoring uses a serializer and preserves the declared parser contract, including quoting rules.

`2026-10-24` · Build grades declared criteria after a successful provider call even when the
agent reports failure with no file changes; verification-only steps may report SUCCESS without
edits. Prepassed and governed attribution rules remain unchanged. Evidence distinguishes bypassed
grading from failed assertions. Static exit checks follow a local helper's single directly
returned runner tuple only when every caller asserts its exit, and reject an exit rebound before
assertion. See the build and plan Memory Files for the supported helper boundary.

`2026-10-24` · Staged corpus probes recognize section/selection options and options whose
parsed values feed `re.compile`, rather than treating the first option as a selector.
Program and corpus-path arguments remain in the probe's complete argv. A canonical,
unmodified `import os` permits syntactic resolution of `os.path.abspath("literal-path")`
against the criterion working directory, including argv bound to a module variable; no criterion
expression is evaluated and the proof text is unchanged. Other unresolved arguments fail as
`unresolved-probe-arguments`, naming their one-based runner-argument positions. `plan repair`
reports these unchanged without a model call: declaration edits cannot repair body expressions.
`Probe Count: json` counts JSON array items, including zero for `[]`; JSON arrays/objects are rejected under `lines`. Probe repair
receives only the implicated runner source, preserves non-probe metadata, code and assertions,
and changes listing flags/count formats for `probe-failed`; `empty-selection` retains scoped
selector repair. `BLUEPRINTS_CONTRACT.md` requires flags and protocols the supplied runner
implements. This revises `51a9c2b`; the master specification is unchanged.

### Rules

`2026-10-24` · **An assembled expectation binds unless its typed text is escapable.** The text
typed into an f-string, a `+` concatenation, a `%` template, or a `.format` receiver follows the
literal rule: plain text binds, and a backslash other than `\"`, a carriage return, non-ASCII
text, or a `!r`/`!a` conversion marks it re-typed. A reconstructed `/` path is still re-typed.
This revises the 2026-10-12 Binding rule for assembled strings. Cost when broken: FxRates
`20261024.164835` demoted `body["mean"] == f"{mean:.6f}"`, a source-mandated mean computed from
the seeded rates, to non-binding, so a wrong mean could never fail the build.

`2026-10-24` · **A string calculation compared with a literal is not an assembled expectation.**
For either operand order of `==` or `!=`, the literal supplies the expected bytes and retains
the existing escaping and citation checks; the computed string is not flagged as a second
expectation. Each adjacent pair in a chained comparison is judged separately. An assembled
string compared with a nonliteral still follows the existing binding rule. This revises the
assembled-expression classifier retained by `b7ea20b`; it does not establish product coverage.
Empty-tree passes remain `PREBUILD_PASSES` and cannot verify a story. Cost when broken:
DrydockStats `20261024.155305` reports `f'{usd:.4f}'` as retyped while missing the actual
problem: the criterion tests Python rather than Go.

`2026-10-24` · **Citation validation distinguishes binding expectations from re-typed literals.**
Every declared `Cite:` resolves inside `sources/`. Verbatim matching applies only when the
criterion has re-typed expectations; numeric exit codes and plain ASCII expectations already
bind and do not need literal derivation. This does not establish semantic support for an
already-binding expectation. Citation repair receives only its referenced source files with
one-based line numbers and changes only the existing `Cite:` declaration. Other proof and metadata
changes, removed citations, and still-invalid citations are rejected per criterion. Missing
source evidence yields `REPAIR_IMPOSSIBLE`. This revises `2af2661` alongside `b7ea20b`.
A criterion may cite several ranges, one `Cite:` line each. Every range must resolve, and the
cited text is their concatenation. The declaration is the run of consecutive `Cite:` lines, so
repair may rewrite, add, or drop ranges within it.
Cost when broken: DupFind `20261024.080843` rejects two runnable criteria even with correct
citation ranges, then asks a source-free repair prompt to infer missing source lines. FxRates
`20261024.155325` refuses two-line citations in verify, then rejects their correct repair.

`2026-10-24` · **The acceptance harness owns one rollback transaction per criterion.** The
DATABASE step emits runtime catalog/count probes, applies schema, verifies declared columns, keys,
constraints and indexes, and records `evidence/persistence-verification.json`. Later acceptance
runs verify without applying DDL and refuse a missing or incompatible store. `acceptance.py` sets
`DRYDOCK_ACCEPTANCE_TRANSACTION=1`. The shipped runner removes it from the environment, calls
`persistence.db.begin_acceptance_transaction()` before the criterion, and
`end_acceptance_transaction()` after it. Every `Database` the process opens then shares one pinned
connection per store (keyed by resolved path or DSN) inside `BEGIN`, serialized by a lock across
request threads, with each operation in a savepoint. `close()` and leaving `rollback_session()` are
no-ops, and driver access and schema SQL are refused. A rollback failure fails the criterion. A
crash commits nothing. Outside the harness (project pytest suites), `db_session()` rolls back its
own scope and `committed_session()` autocommits. Plan rejects recognized DSN mutations, schema
calls, and a criterion that both imports `persistence` and launches a process (`subprocess`,
`os.system`/`popen`/`exec*`/`spawn*`, `asyncio` subprocess). Go keeps `OpenSession(ctx, dsn)`
rollback scopes and owned committed records. Cost when broken: setup rolled back before the request
it seeds (FxRates `20261024.051856`: six HTTP criteria 404 against a correct product), shared
residue, or criteria testing an unprovisioned store.

`2026-11-06` · **Every criterion runs against the one populated store, restored afterwards.**
Supersedes the per-test store copies (`93acdf6`, RT-006), which broke Ed's 2026-10-24 decision (one
populated store, rollback per AC, never per-AC or per-test copies) and hid cross-test conflicts
until `score release` (RT-009). A child process cannot join the runner's pinned transaction, so
`acceptance.py` wraps each criterion in `build_state.criterion_store_snapshot`: SQLite is backed up
before and restored only if its fingerprint changed; PostgreSQL is copied with
`CREATE DATABASE <db>_drydock_snapshot TEMPLATE <db>` and recreated from it afterwards (`psql`,
`DROP ... WITH (FORCE)`), on pass, fail or exception. The in-process harness rollback is unchanged.
Stack guidance (`Rigging/stack/{sqlite,postgres}{,_compact}.md`) requires tests to assert owned rows
or changes relative to a value read first, never absolute aggregates. Proof:
`tests/test_criterion_store_snapshot.py`. Uncertainty: PostgreSQL restore is unit-tested with a fake
`psql` only; it needs `CREATEDB` rights and no other open connections.


`2026-10-19` · Native Go statuses survive the outer executor. Skip, not-run and unavailable are UNVERIFIED; compilation errors and native failures remain failures with distinct error text. The outer process group timeout terminates descendants. Breaking this rule counts a skipped test as proof.

`2026-10-12` · **Records.** `SOUNDINGS.md` (from `score ac`) is the per-criterion ledger: id,
Blueprint, result (`PASS`, `FAIL`, `UNVERIFIED`, `PREPASSED`), evidence, time, plus Binding,
Baseline, Previously Passed, Last Block columns read by name. Node state lives in `MANIFEST.md`.
`BUILD_LINEAGE.jsonl` holds one receipt per attempt (`acceptance`, `pre_acceptance`,
`regressed_checks`, `swept`). `evidence/acceptance-status.json` holds each criterion's status,
error code, and code digest.

`2026-10-12` · **A status holds only while its code digest matches.** The pre-build observation
classifies each criterion: pass → `PREBUILD_PASSES` (or `ALWAYS_PASSES` when vacuous); malformed →
`ERROR malformed`; skipped/unverified → `ERROR environment`; missing product → `VALID
product-missing`; other red → `VALID baseline-red`. Timeout and memory stay `VALID`. A resumed
baseline never records `PREBUILD_PASSES`. *Broken:* an edited criterion inherits a stale verdict.

`2026-10-20` · **An absent path at baseline is product-missing.** A pre-build observation that is unverified because the criterion's own frame raised `FileNotFoundError` records `VALID product-missing`, not `ERROR environment`, so the criterion runs after the build; a file still absent then reports `UNVERIFIED`. A declared package absent from the environment stays `ERROR environment`. *Broken:* a criterion reading a deliverable its story creates is excluded from every post-build run and never verifies.

`2026-10-12` · **Vacuity is decided from source only.** Constant branches, code after
`return`/`raise`, swallowing `try` bodies, and `suppress(...)` are pruned; undetermined means live.

`2026-10-12` · **The empty-tree baseline runs without the product.** Criteria run in a temp
directory with staged assets and no `.venv`. Empty pass → `PREBUILD_PASSES empty-tree` (runs, never
verifies); empty red but current green → `VALID existing-behavior`. *Broken:* a criterion satisfied
by an earlier block verifies a story that did nothing.

`2026-10-12` · **Terminal statuses are excluded, not retried.** `ALWAYS_PASSES`, `ERROR`,
`UNFIXABLE`, and `FLAKY` (rerun passes with an identical tree) skip later runs and report
`UNVERIFIED` with an `excluded check:` reason. `PREBUILD_PASSES` still runs. *Broken:* a criterion
that measures nothing counts as evidence.

`2026-10-12` · **Binding.** A criterion is non-binding when it compares against a re-typed or
assembled string not supplied as input. Printable ASCII text with newlines and tabs, whose only
backslash is an escaped quote `\"`, binds as a deterministic known answer (`2026-10-21`; was
identifier-shaped tokens only). Another backslash, a carriage return, or non-ASCII text still
marks a re-typed value. A literal found verbatim at its `Cite: sources/<file>:<line>` counts as
derived, and a bad citation is a `bad-citation` plan defect. *Broken (2026-10-21):* LayersTesting
`20261021.195808` demoted seven known-answer CSV criteria to non-binding. A non-binding miss settles
`DISPUTED`: reported, never charged, never repair feedback, never a regression or progress.

`2026-10-12` · **A story verifies only on its own binding criterion that passed and was red before
the build.** Otherwise `closed/implemented` with `UNEXAMINED`, `NON_BINDING`, or `PREPASSED`
finding. A governed gate decides its own stories. *Broken:* a story verified by a criterion that
measured nothing.

`2026-10-12` · **Build loop per block.** Baseline, build, acceptance. A binding `FAIL` fails the
block and is repairable; terminal-prefix failures alone stop it. Progress is a strict superset of
passed ids or a per-case tally gain over binding criteria; two flat passes stop. A green block
sweeps every criterion of every finished block (`2026-10-13`). *Broken:* regressions from earlier
passes go unseen.

`2026-10-25` · **A case tally counts the cases a check selected.** `acceptance.case_tally` takes the
denominator as `total - skip` from the harness `cases:` line, so a scoped suite that reports its
unselected corpus as `skip` reads `248/286`, not `248/655`, and a filter that selects nothing reads
`0/0` and settles UNVERIFIED. Shared by `build` and `score ac`.

`2026-10-12` · **AC repair is deterministic in selection and validated in memory.** `malformed` and
`DISPUTED` criteria are selected; terminal ones never. One call per run with the AC, fault, spec
text, and numbered sources — never product source or output. A repair keeps its id, must bind, must
not be vacuous, and must run `VALID` on the empty baseline; else the criterion becomes `UNFIXABLE`.
*Broken:* criteria fitted to product output, or an endless loop.

`2026-10-12` · **Completion.** `status --check` is `RETRYABLE` while any criterion is `DISPUTED`;
`UNFIXABLE` is clean. The outer loop (`Lifecycle.build`, driven by `drydock run builder`; see
[lifecycle](lifecycle.md)) owns sequencing: build, then `diagnose --apply`, until `status --check`
passes.

`2026-07-23` · **A deterministic definition of done is the complete suite, never a sample.** A
whole-project suite sits on the block that completes the capability (`Suite: full`) and is mirrored
into Sea Trials; running it as a story criterion is required, not an error. *Broken:* a sampled
suite verified a broken build.

`2026-10-18` · The Python execution harness is shipped in its language bundle. Go native tests run through the staged `drydock_go.run_test` helper inside the existing AC container; skipped and absent tests cannot pass. Cost when broken: valid language resources are omitted or acceptance evidence is misclassified.

`2026-10-22` · Go CLI criteria run through the staged `drydock_go.cli_runner(*args, package=None, input=None)`, which builds the single `./cmd/<name>` main package once with `go build -o` and returns `(exit_code, stdout, stderr)` from the binary. A failed build reports `execution-error`, an absent toolchain `unavailable`. Cost when broken: `go run` rewrites every non-zero exit to 1, so exit-status criteria fail a correct product or pass a wrong one.

`2026-10-26` · **One Target declares one TestClient transport.** `plan verify` reports
`test-transport` on each criterion declaring `python-package=httpx` when any criterion declares
`httpx2` (`acceptance_requirements.transport_conflicts`); plan repair replaces only that
`Requires:` line. A uniform `httpx` Target (older selected stack) passes. A post-provisioning
prerequisite failure (`unavailable_requirement_detail`) names each missing requirement once, its
declaring criteria, and an installed alternative transport. Test-scope packages stay
auto-authorized (`a86fe78`); authorization does not install them — only `uv sync --locked`
provisions, so a test package absent from the Target manifest still fails the block. Cost when
broken: FxRates `20261026.153843` block-3 failed before any criterion ran, and diagnosis
inverted the fix to `httpx`.

### Mechanism

See the build-loop and completion rules. Removing a criterion id is rejected; `FLAKY`,
`ALWAYS_PASSES`, and `UNFIXABLE` are never retried.

### Spec divergence

- The specification does not describe criterion statuses, binding, or AC repair.

## Decisions

### Criteria use the provisioned store with rollback or owned committed state
`2026-10-22` · `spec:approved` · `impl:implemented`

Ed selected default autocommit plus explicit rollback scopes for same-connection database
criteria. This supersedes the proposed SETUP/CHECK/TEARDOWN marker grammar: Python context
managers and Go deferred cleanup own the lifecycle. Cross-connection and durability criteria use
owned committed records and recover from interrupted setup/cleanup; no fresh stores or resets.

### Reject a dishonest or missing full suite at plan (conformance gate)
`2026-07-23` · `spec:approved` · `impl:unimplemented`

When a Blueprint imports an authoritative deterministic suite, plan integrity rejects a criterion
that declares `Suite: full` but samples it (`--pattern`, `--number`, slices, hardcoded subsets,
file-exists stubs), and rejects a plan where no story carries it. Deferred because detecting
"suite present" and sampling risks false positives.

## Questions

2. **What counts as sampling?** The heuristic boundary between a sampled or stubbed suite and a
   genuine full run, in `proof_integrity` or the plan gate.
3. **Residue observation is deferred (UAT gates §35).** Reporting files a criterion leaves in the
   build tree is diagnostic only and noisy; revisit if SETUP/TEARDOWN does not stop self-poisoning.
4. **Criterion isolation:** resolved 2026-10-22 by rollback scopes and owned committed records.

## Actions

- `2026-11-06` · PostgreSQL criterion snapshot/restore (`build_state.criterion_store_snapshot`) is proved only with a fake `psql`; closes on a live run that restores a populated PostgreSQL store after a writing criterion.

- `2026-11-01` · Live provider convergence remains unverified. Ed owns the stage-2 pass/forced
  failure, stage-3 failing-criterion and stage-4 conflict live scenarios in `design/refit_methodology_plan_done.md`, on a
  disposable built Target outside `uat/` with a subscription provider. Close with recorded live
  outcomes proving passing-state preservation and independent measurement. Local fake-runner
  and native-process tests establish implementation behavior, not model convergence.

- `2026-11-01` · *Closed 2026-11-01.* Stage 2–3 build integration, independent
  measurement and publication are complete; proof is in `design/refit_methodology_plan_done.md`.


- `2026-10-24` · CommonMark `20261024.233753`: bounded literal-abspath resolution and
  unresolved-argument repair routing are verified locally in `test_acceptance.py` and
  `test_plan_repair.py`; Ed's later run must pass all scoped probes without the same failure.
  The earlier selector/JSON/runner-context defects are fixed in this run; delimiter generation
  remains open in `design/skills/ddk-uat.md`.

- `2026-10-24` · Go criteria are not under the harness transaction: `drydock_go` runs native tests
  in a separate process, so Go keeps `OpenSession` scopes and owned committed records. Decide
  whether Go gets an equivalent harness-owned transaction.
- `2026-10-24` · Re-run `drydock rigging compact` for `sqlite.md`, `postgres.md` and
  `persistence.md`; their compacts are stale and builds fall back to the full files.
  *Closed 2026-10-26*: all three provenance hashes match their sources.

## Working Notes

Not in scope yet: how the planner authors criteria and maps them to stories; governed gates from
`ACCEPTANCE.json` (see [build](../commands/build.md)).
