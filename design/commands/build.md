# MEMORY: drydock build

| Field | Value |
|---|---|
| Version | 2026-11-23 V7 |
| Description | Execute the dependency-ready frontier of `MANIFEST.md` one block at a time and close each story only on evidence the model did not write. |
| Route | build |
| Modules | `build.py`, `build_run.py`, `build_baseline.py`, `build_state.py`, `build_snapshots.py`, `build_plan.py`, `acceptance.py`, `artifact_blocks.py`, `lineage.py`, `model_config.py`, `refit_build.py`, `refit_governing.py`, `criterion_history.py`, `refit_measurement.py` |
| Prompts | `build.md` |
| Tests | `tests/test_build*.py`, `tests/test_acceptance*.py`, `tests/test_lineage*.py` |
| Topics | [acceptance_criteria](../topics/acceptance_criteria.md), [foundations](../topics/foundations.md) |
| Pending spec | 0 |
| Pending impl | 0 |

## Intent

Execute the dependency-ready frontier of `MANIFEST.md` one block at a time and close each story
only on evidence the model did not write. Code, tests, and criteria share one author, so Build
spends a bounded repair budget on model signal and hands the verdict to independent evidence.

## Guardrails

- `2026-11-02` · The application never creates, drops, resets, snapshots or restores its store.
  These are builder operations. Only Drydock's build harness invokes them, through the generated
  builder entry points, never through Blueprint operations. Breaking it lets generated product code
  destroy or rewind data that Build and acceptance evidence depend on.

## Details

- Candidate baseline (2026-11-03): `refit_build.files()` excludes SQLite sidecars (`*.db-wal`, `*.db-shm`,
  `*.db-journal`, `.sqlite` equivalents); the managed-store fingerprint owns store integrity, so
  opening the store no longer fails resume with `Application files differ from passing baseline`.

### Current contract

`2026-12-04` · `service_contracts.consumption_snapshot` parses the executed owner's
`## Database Interface` with `require_entry` only when `blueprint/DATABASE.md` is registered. Without a
repository a prose-only section pins no database consumption. Malformed bullets still stop the step.
Authoring gates (`drydock plan`, `drydock speckit`) stay strict. Proof:
`test_prose_database_interface_pins_nothing_without_a_repository` (frozen case
`tests/fixtures/regressions/build/prose-database-interface-no-repository/`) and its two neighbors (DFS-003).

`2026-12-03` · Versioned Build reports `ALWAYS_PASSES` and `PREBUILD_PASSES` by criterion and excludes them from publication proof. A step with only excluded criteria needs a passing independent governed gate. A usable criterion still requires valid pinned verification and a passing execution. A no-proof failure lists the excluded criteria.

`2026-12-02` · Versioned Spec Kit SQLite Build uses an application-owned store and a private
Refit candidate. The published store must be checkpointed at candidate preparation,
publication and recovery. If user rows changed since the passing record, a passing `score ac`
captures the current copy. The native snapshot and candidate records preserve accepted rows on
failure and successful behavior-only Refit.

`2026-12-02` · Programmatic Acceptance isolates Python bytecode reads from the application cache.
The native Refit control forces the pretest and edited file to share size and timestamp and
asserts that the failed candidate preserves the passing application and copy record.

`2026-12-02` · Versioned Spec Kit binds Manifest stories to native committed Core and criterion
revisions. Build uses the private candidate, existing acceptance authority and publication
journal. Each passing step applies its selected owner revisions to the application copy. The
copy's `speckit_accepted_source` advances when its applied versions satisfy the whole binding.

`2026-12-02` · A Spec Kit Build checks its bound source inventory and digests before mutating
the application, Manifest, or evidence, including destructive reset. It retains that binding
throughout execution and verifies it before closure and publication. Drift refuses the build,
preserves prior accepted state, and names the affected sources. Native Build uses its existing
Blueprint preflight. Proof is recorded under SK-01 in the
[Spec Kit gap register](../plans/speckit/review-results.md).

- 2026-11-23: The managed SQLite guard (`build_state.AgentStore`) fingerprints the main file and a non-empty `-wal`. An empty or absent WAL fingerprints identically, because a read-only open (including the guard's own) creates one and the next clean read-write close deletes it. An agent read of the canonical store proceeds. Schema, row, rowid or pragma changes still stop with the snapshot retained. Proof: `tests/test_build_state.py` WAL read/write cases and the `wal-read` case in `tests/test_build_run.py`. Origin: ReadingList RL-001.

- 2026-11-19: Failed block summaries identify empty scoped selection and end with a copyable workspace-bound Diagnose command in stdout and stderr. Structured Blueprint decisions stay outside the blocker text. Acceptance classification and candidate publication are governed by the existing checks.

`2026-11-19` · Build and Refit share the same verification input inventory for path-scoped Git capture and fingerprinting. It includes the declared stack, Sea Trials, and staged fixture files, including hidden fixtures, and excludes Python caches. A cache-free Target retains its prior fingerprint. Evidence recorded with cache bytes remains keyed to its original fingerprint. Current proof follows the normal verification path, and completed blocks retain their applied revision state. See [Acceptance criteria](../topics/acceptance_criteria.md).

`2026-11-19` · Build identifies disputed failed checks as unverified agent claims, states when consecutive repairs made no acceptance progress, and labels cleanup as removal of temporary build working copies. Failure banners omit the raw agent summary; the execution and block evidence retain the full report.

`2026-11-17` · **No retest of unchanged criteria (Ed, 2026-11-17; confirms 2026-11-03).** Build
runs step → step → step. A step runs only its own criteria; an earlier block's criterion has a
recorded result and nothing it depends on changed, so it is not re-run. Only a new criterion, or one
whose inputs changed, runs. A change resets its owner plus dependents whose contract changed. Ed
rules both behaviors correct and the earlier sweep/cascade wrong; no gap is recorded. The
`build_run` regression-sweep code (`regression_checks`, `proven_green`, `_render_regression_detail`,
regression repair feedback) is inert and remains; its sweep tests were replaced by
`test_build_run.py::test_a_step_runs_only_its_own_criteria` and
`test_build_recovery_scenario.py::test_partial_recovery_stall_and_resume`.

`2026-11-10` · Private Refit candidates reside in a build-identity-scoped directory beside the
published application, outside its Git worktree. The published tree still rejects concurrent
changes at publication. Recovery accepts in-flight journals from the former `.git` location;
cleanup scopes both locations to the owning build. This prevents the nested candidate layout from
presenting the published repository as an enclosing working tree to agent patch tools. UAT proof
remains pending; placement alone does not sandbox an agent with unrestricted filesystem access.

`2026-11-03` · Candidate write authority (FxRates FX-014): Build re-renders Compass's managed
Build Write Guardrail at prompt assembly (`build._step_file_text` → `compass_guardrail.rebind_guardrail`)
so the authorized build directory is the active `build_dir`. A candidate step gets the normal
guardrail unchanged except for that directory; the published application is never named
(`2026-11-04`, FX-014 recurrence: an absolute published path listed as protected was copied
into the agent's Write paths). Published-path builds keep the analyze-time text
byte-for-byte. Publication refuses a published-tree change during the step naming each
added/changed/removed path and the candidate; the passing-baseline refusal names the differing
paths. No per-agent-call check exists; detection is at publication of the same step.
Proof: `tests/test_build.py`, `tests/test_compass_guardrail.py`, `tests/test_refit_build.py`.

`2026-11-03` · Foundation verification (FxRates FX-012/FX-013): Build observes each usable
pre-step criterion even when authorized prerequisites await provisioning. Missing authorized
Python packages are dependency deliverables at this boundary; baseline error attribution treats
their missing imports as product-missing, while Blueprint declarations and post-build enforcement
remain intact. Before a Target owns `.venv`, a temporary stdlib-only interpreter outside the
application executes these baselines without inherited Drydock packages. It neither creates the
Target environment nor installs dependencies. Current-tree and empty-tree observations use the
same bootstrap interpreter; unavailable external executables skip only their dependent checks.
Unusable runners never supply VALID verification. Empty-tree/vacuity and UNFIXABLE protection
remain enforced. Publication failures list each absent/nonpassing execution, missing/invalid
pinned verification and failed gate. Deterministic recovery names framework/tooling ownership,
preserves evidence and skips inline model diagnosis. No CLI syntax or source/AC assertion changes.
Proof: `tests/test_foundation_verification.py`; UAT outcome remains unverified.

`2026-11-02` · Python environments are disposable, path-specific tool state. Build copies only
application files into its private candidate, reproduces `.venv` with `uv sync --locked` from
`pyproject.toml` and `uv.lock`, and synchronizes again before post-agent acceptance. No environment
is copied, relocated, backed up or included in per-step snapshots. Failed attempts restore
candidate files, discard candidate environments and synchronize the restored dependency inputs.
An environment without both dependency files is refused; a new foundation without an environment
or lock can proceed. Go/non-Python builds without Python dependency inputs do not invoke uv.
The adapter pins the owned `.venv`, ignoring parent activation and environment-location overrides.

`2026-11-13` · Supersedes "no environment is copied or relocated" for Refit candidates only: a
candidate `.venv` is a symlink to the application's real `.venv` when `pyproject.toml` and `uv.lock`
are byte-identical and the application environment has no editable install
(`target_environment.share_python_environment`). `synchronize_python_environment` treats a current
shared link as synchronized and never syncs through it; diverged inputs replace the link with an
own `uv sync`. Any other symlinked `.venv` is still refused. An agent that mutates the shared
environment is caught at publish by the application environment digest (fails closed).
`refit_build.environment_digest` hashes path, size and mtime (one `lstat` per entry), not content.
Reason: per-candidate sync and `rmtree` plus content digests were ~70% of Refit build time on
`/mnt/c` (FxRates_RefitTest RT-PERF-01). Proof: `tests/test_target_environment.py`.

Target Git evidence checkpoints (`target_git.commit_evidence_paths`, used by Build publication,
Refit transactions and Refit checkpoints) are non-fatal: a failure prints `warning: Target Git
checkpoint skipped; build continues: <cause>` and the next checkpoint commits outstanding paths.
Source-provenance commits (`commit_source_paths`) still raise. Git timeouts and launch errors
are named in the diagnostic. Lock files named by Git are removed and the call retried up to
three times; Targets are not assumed single-writer (Ed, 2026-11-03).

Passing publication writes application files, synchronizes the application environment at its
actual path, then advances Git/Manifest/passing state. Journal schema 2 adds an `environment`
phase; sync failure retains the journal at `files` and leaves passing state unadvanced. Recovery
retries against the pinned inputs, checking environment fingerprints before writes. A caught sync
failure records its partial environment image for retry. An abrupt kill inside uv with an
unrecorded changed image is refused as a possible concurrent edit; reconcile rather than overwrite.
Old schema-1 in-flight journals are refused; existing passing states remain readable. The failed
FxRates run 20261103.033142 has no publication journal and can resume Build after repair.
`2026-11-03` · Gates (`acceptance_contract.run_gate`) run against a disposable copy of the
application-owned SQLite store: the child receives `DATABASE_URL` set to a temporary copy (with
`-wal`/`-shm`) and `DATABASE_PATH` removed, so project tests using `committed_session` never
write the provisioned store. The original store is fingerprinted before and after; any change
FAILs the gate with `gate changed the provisioned store <path>; tests must use db_session() or a
tmp_path store`. Remote, external or unprovisioned stores are untouched. Publication's refusal of a
changed provisioned store now names the cause and remedy (FxRates FX-007).
Proof: `tests/test_acceptance_contract.py` disposable-store regressions and
`test_candidate_store_mutation_never_reaches_existing_application_data`.

Proof: `tests/test_refit_environments.py`, `tests/test_target_environment.py` and existing
candidate/consumer/supersession crash regressions. This supersedes historical environment-copy
and relocation details below. UAT verification remains pending; published evidence is unchanged.

`2026-11-03` · Step scope, candidate cleanup, traces (Ed, 2026-11-03).
- A step runs only the criteria of the Blueprint families it implements: `BuildPublication.begin`
  keeps governing criteria whose `core_id` is in `executed_owners` (the Core plus its tickets, so
  Refit supersession still sees the Core it retires). Other Blueprints are not re-run; the
  `build_run` per-step regression sweep set is empty; `finish()` rechecks the last step's set.
- Candidates are deleted in `abandon()` (always runs in `build_target`'s `finally`) via
  `cleanup()`: every `.git/drydock-candidates/<op>/` except one named by
  `drydock-publication.json` or the active record; an unreadable record removes nothing. Prints
  `cleanup: removed N candidate(s)`. Each step's `snapshot-*` is removed when the next step
  begins. `outcome.json` (no reader) is no longer written.
- `target_git.setup_target` writes `refit/traces/` into the Target `.gitignore`; traces stay on
  disk, never committed. Existing Targets are rebuilt from init (no migration).
Proof: `test_each_step_runs_only_its_own_criteria` (fails without the filter),
`test_build_leaves_no_candidates_after_publish_or_failure`,
`test_cleanup_keeps_candidate_named_by_publication_journal`, `test_traces_never_enter_target_git`.

`2026-11-03` · Step/acceptance store contract (Ed, 2026-11-03): a step may change the database
(tables, procedures, data); publication carries the candidate store forward and no longer refuses
a changed provisioned store. Acceptance is observation: `run_programmatic_acceptance` wraps every
run in `acceptance_contract.store_snapshot` (snapshot store and `-wal`/`-shm`/`-journal` → run all
criteria → restore), so writes by criteria or processes they launch (`bin/test.sh` with
`committed_session`) never reach the measured candidate. One snapshot per run; per-criterion
rollback unchanged. Gates keep their disposable copy. Step loop: do the work, run the acceptance
workflow, advance on pass, else retry (FxRates FX-010).
Proof: `test_store_snapshot_rolls_back_acceptance_writes`, `test_store_snapshot_without_store_is_a_no_op`,
`test_step_store_change_publishes`.

`2026-11-02` · Builder-owned store snapshot/restore/reset (branch `refit`). Shipped
`persistence/builder.py` runs `python -m persistence.builder snapshot <file>|restore <file>|reset`
(exit 0/1/2) over `snapshot_store`/`restore_store`/`reset_store` in `db.py`. They are not
Blueprint operations or package exports, and refuse inside the acceptance transaction. SQLite
uses the backup API (uncheckpointed `-wal` round trip tested); other engines refuse as
unsupported. `reset` drops every table and reapplies `schema.sql`. `build_snapshots.py` snapshots
after a step lands, immediately before its acceptance (also for generated-only steps), to
`targets/<T>/snapshots/<step>.db` (gitignored), keeping the newest `KEEP_SNAPSHOTS = 5`. Before
every repair attempt it restores the newest snapshot. A failed snapshot warns; a failed restore
raises before the agent call, writes `ERRORS.md` as a managed-state fault and exits 1. No
snapshot is taken without Drydock provenance, without `builder.py` (Go), or for a PostgreSQL
DSN. Proof: `tests/test_build_snapshots.py`, builder tests in `tests/test_database_emit.py`.

`2026-11-02` · `persistence.initialize_database` is idempotent and never deletes data: matching
tables are untouched, missing tables created, and a declared table whose existing columns differ
raises `PersistenceError` naming both column lists before any DDL. `Rigging/stack/persistence*.md`
states init stories never empty the store and tests isolate by rollback, never a second init.

`2026-11-02` · A time or memory kill stops the repair loop as `reason=resource-limit`, because
product, harness and host overruns look identical. Other terminal check failures stop as
`kit-fault`.

`2026-11-02` · Stage 6 is complete under the approved methodology plan. Committed ownership
routing, related/reference intake, canonical represented service signatures and per-copy service/
DATABASE consumption pass the final 4,505-test wide regression (two PostgreSQL prerequisites
unavailable), 377 focused tests and installed-package/native/lifecycle checks. The passing
increments and contract-by-contract evidence are in the plan's Stage 6 completion record.
The earlier packaging stop is closed; Ed's clarified UAT protection is persisted in AGENTS.md.
No UAT tooling or published evidence was changed, and no UAT command was invoked.

`2026-11-02` · Ed clarified that UAT tooling and published evidence must remain untouched;
ordinary release packaging and private verification may continue. Source archives now use the
existing explicit `only-include` release-input list, preventing whole-repository file discovery.
The package owner still includes every forced wheel resource; source files and resource owners
are unchanged. `tests/test_packaging.py` checks resources and the builder's actual traversal in a
private project, failing if it starts from the project root or visits unrelated operator data.
Stage-6 completion verification is resumed; earlier stopped runs remain non-evidence.

`2026-11-02` · Stage-6 follow-up extends `consumed_contracts` to DATABASE operations using
existing caller-facing fingerprints and `changed_operation_contracts`; no second database schema
is introduced. Passing consumer execution records its exact provider Core revision. Continuing
lagging copies retain owed rebuilding operations after another copy closes the shared Manifest;
length/default/nullability changes remain non-impacting for callers. Provider compatibility policy
remains authoritative. Consumed provider references validate before model execution. Publication
recovery loads its Registry before recomputing consumed snapshots, including during constructor
recovery; four-phase crash tests permanently cover the initialization boundary. Consumption is
owned by Cores, so historical integrated ticket rows cannot reopen independently through it.

`2026-11-02` · Stage 6 of the approved methodology plan adds read-only ownership routing
through `refit_routing`: committed Core IDs/paths and exact declared provider interfaces resolve
ownership; description/measurement matches remain candidates. Missing impact never proves
non-impact. `drydock refit route <Target> <query>` emits JSON with matched/new_core (exit 0),
ambiguous (exit 1), or malformed usage (exit 2). No-match returns a new-Core planning handoff
without intake or planning execution. Routing bypasses model selection, Target initialization,
activity recording and Git checkpoints; ordinary command transcripts remain supported. The derived
catalog includes declared ownership and rebuilds from immutable committed sources.

Related per-Core tickets share `--request-id`; exact retries do not duplicate work. Explicit
`Depends On` headers resolve ticket UUIDs or Blueprint filenames to executable story prerequisites;
unknown/unready references stop before creation. Shared request identity creates no dependency.
The shipped `ddk-refit` 1.4.0 skill groups one ticket per resolved Core, preserves references,
uses the shared request ID, and hands unmatched work to new-Core planning. Build alone owns
execution and validated supersession; chronology does not retire criteria.

Represented service providers declare canonical caller input/output field/type maps in one
versioned `## Service Contracts` JSON block; consumers pin exact provider Core UUID/revision and
interface. Field ordering is immaterial; changed names/types and removed interfaces are material.
Malformed contracts/pins stop; unrepresented dependencies remain conservative. Refit resets the
owner and only changed consumers plus their dependent closure. Private service edits leave
represented callers closed. DATABASE retains `changed_operation_contracts` and its existing
storage-only exclusions. Dependencies are retained, never synthesized from request identity.
Each copy's passing publication journals executed consumers' exact provider signatures/revisions
in `consumed_contracts` and `last_step`; provider-only publication cannot advance consumer
consumption. Recovery rechecks these snapshots against pinned evidence. Clone identity remains
independent; continuing lagging copies reproject owed consumers even after another copy passes.
Proof: `tests/test_refit_routing.py` and the extended connected stage-5 integration scenario.
See [the contract format](../../docs/refit_contracts.md). The approved engineering plan governs
these additions; `docs/Drydock_Specification.md` is unchanged.

`2026-11-01` · Stage 5 adds `drydock refit integrate <Target> <Core> --ticket <ID>`
(repeat `--ticket` for explicit selection). `refit_integration` owns deterministic chronological
append and active-criterion transfer through `refit_transaction`; the Registry owns exact
integration parents and LOGICAL_DELETE lifecycle events. Criterion UUIDs, original revisions,
request order, dependency references, results and measured radii survive. Local criterion labels
are namespaced on transfer; future semantic edits preserve the transferred identity. Delimited
acceptance is required for integration; legacy fenced acceptance is refused with a conversion
instruction. Unknown, duplicate, mixed-Core or partially deleted selections fail without roll-in.
An exact completed selection retries without another revision. Selection needs no dependency closure.

Integration accepts unbuilt READY_TO_BUILD tickets; PROPOSED or stale-readiness tickets
are refused so roll-in cannot bypass criterion usability. Integration never writes per-copy passing/applied state. The governing
selector expands exact integration parents and loads transferred criteria from committed Core
blobs; historical ticket proofs remain available to pinned builds. Build projects pure integration
equivalence into owed work without publishing a fabricated pass. A combined direct edit records
its own committed revision before integration; it remains owed by older builds. Effective permanent
retirements transfer into the Core and never reactivate after replacement changes. Refit skips
logically deleted tickets; subsequent requests create new IDs/stories. Existing source journals
recover source/evidence interruptions once and refuse competing source changes. Precommit
cleanup restores only planned images, preserving competing writer bytes. Partially staged
owned sources are refused while their index/worktree and unrelated staged work survive.
The integration CLI skips the common Refit checkpoint because its transaction already commits
explicit inputs/evidence; unselected inbox files remain untracked and untouched. Integration drops
only the Core's stale Manifest source provenance; execution dependencies remain untouched.
CLI exit 0 means integrated/unchanged, 1 means validation/recovery failure and 2 means malformed
usage; output names Core/revision, selected IDs, lifecycle and unchanged applied state. Integration
uses no model. The master specification remains unchanged; the approved methodology plan governs
this addition. Temporary-Target completion tests are in `tests/test_refit_integration.py`.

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

`2026-10-31` · Build runs `refit.version_preflight` before status, staging or any model. It recovers interrupted Refit journals, registers uncommitted Core and ticket revisions, and refuses a Core edit with active tickets, an unresolved ticket owner, or a pending story on a ticket that is not READY_TO_BUILD. Applied state is unchanged until Refit stage 2. Stamped identity metadata does not stale `applied_specs` or compact provenance. `plan_graph` block optimization now keeps frozen numbers, numbers work after the frozen blocks already scheduled, and fills unused numbers before them, which fixes the non-contiguous Manifest left when a lower block was reset. A pending block scheduled after a frozen block can still leave a lower gap when an unrelated earlier block has no remaining work.

`2026-11-05` · Pre-satisfied stories close without an agent call (all Targets). When a fresh
(non-resumed, non-dry-run) unit has no excluded criteria and every criterion its own stories own
is current `VALID existing-behavior` (red in the empty directory, green on the current tree), Build
runs the unit's governed gates, grades its criteria and skips the agent. A red gate cancels the
shortcut and the unit builds normally. Criteria that pass on the empty tree (`PREBUILD_PASSES`),
vacuous criteria (`ALWAYS_PASSES`), unobserved criteria and red criteria never qualify. The unit
appends a `presatisfied` event to `BUILD_LINEAGE.jsonl`, emits `presatisfied: <id> has no agent work`
and closes through the existing finding rules: `closed/implemented` with the prepassed finding, or
`closed/verified` when a governed gate passes. It is a finished dependency provider; regression
sweeps include it and the code-digest rule invalidates it. Proof: `tests/test_build_run.py`
(`presatisfied`, `red_governed_gate_overrides_presatisfied`).

`2026-10-28` · Repair guidance groups related failures by cause and asks the agent to fix each
coherent cluster feasible within a call; representative examples diagnose causes, not a one-case
limit. Independent acceptance, staged corpus, expected values and stall policy remain authoritative.
This instruction change is unverified in live UAT.

`2026-10-27` · SQLite agent-call guards compare a retained pre-call backup with a consistent logical image when main/WAL fingerprints change. Harmless WAL checkpointing proceeds; changed or unreadable state stops and keeps the backup. The build-agent environment includes `drydock_acceptance.database_environment` for fresh-store tests; canonical acceptance remains authoritative. Logical comparison does not sandbox arbitrary file access or establish UAT success.


| Concern | Contract |
|---|---|
| Authority | Approved Blueprints, source constraints and generated foundation contracts. |
| Preconditions | Buildable plan, delivered prerequisites and provisioned persistence after its owner step. |
| Mutations | Agent changes implementation; development tests use disposable SQLite state after provisioning. |
| Invariants | Canonical managed state and unrelated records survive; model SUCCESS is advisory; generated criteria do not override source intent; repair quotes AC intent verbatim and never licenses changing an expected result. |
| Recovery | Retain private pre-call store snapshot on detected mutation; never automatically overwrite concurrent state; identify DATABASE owner. |
| Proof | Real temporary-store write/deletion/concurrency regressions, per-test pytest isolation and build integration; PostgreSQL and process isolation remain explicit gaps. |

`2026-10-26` · Corpus repair feedback carries one bounded input/expected/actual example beside
the assertion, retains the case inventory/full log, and explicitly flags an unchanged passing
case count. Repair instructions use representative failures to diagnose shared causes, direct the
agent to fix coherent clusters within each call, add red regressions, run passing neighbors, and
revise ineffective edits within the call. Test claims must name executed commands/results;
unrun checks remain unrun. This is prompt guidance, not enforcement that a provider executed tests;
deterministic acceptance and the two-flat-call stop still own the verdict.

Prose criterion-dispute inference requires the failing check, defect language and a criterion
noun in the same sentence/report field. A product's malformed reference definitions no longer
combine with a different field's suite name to route product failures to Plan. Explicit
`AC_BROKEN` claims and genuine local prose claims remain advisory and retain existing recovery.

`2026-10-27` · Explicit source-required Python init delegates to generated
`persistence.initialize_database(dsn)`: apply DATABASE-owned idempotent creation DDL to the
selected store, return the open database, preserve existing records/definitions, never reset or
migrate. Ordinary opens/startup still do not provision. DATABASE continues generating/provisioning
its build store; later deterministic verification remains read-only. Generated initializer
creation DDL joins acceptance rollback; ordinary execute_script remains forbidden in rollback.
The implementation validates the whole initialization script as CREATE TABLE/INDEX IF NOT
EXISTS before executing any statement. Canonical managed-state protection is unchanged.

Historical dated entries follow; where behavior has changed, this current contract and the
newest dated entry describe the implemented behavior. See [stabilization](../topics/stabilization.md).

`2026-10-26` · **Repair feedback quotes AC intent verbatim.** `_render_repair_feedback` adds a
`### Criterion intent` section listing each failing or regressed criterion's original `Intent:`
lines (`AcceptanceRunResult.intent_lines`), never the ID fallback. The instructions and this
section are never truncated; `_REPAIR_FEEDBACK_CAP` applies only to the diagnostics after them.
The repair instructions state that fixtures are Plan-selected, a failure does not authorize
changing an expected result, and a demonstrated contradiction is reported with `AC_BROKEN`
(`tests/test_ac_intent.py`).

`2026-10-26` · **Regression-led repairs are labelled as measured.** The repair line counts the
block's failing checks plus checks the regression sweep found broken:
`repair: attempt N/M · K failing check(s) (R regressed)`; `agent-reported` appears only when
Drydock measured nothing failing. Stabilization S4 scenario
`tests/test_build_recovery_scenario.py` connects partial gains, a green-but-regressed call,
recovery, stall exhaustion, owner recovery (`drydock build <Target>`, never the earlier block) and
resume with retained lineage. The sweep runs only on a call whose own checks are green, by design.
The disputed-criterion banner is asserted to match the persisted recovery.

`2026-10-26` · **Imported sources resolve as context.** `StepRoots.roots_for("context")` is
`(blueprint, target, blueprint/sources)`: a bare `INSTRUCTIONS.md` reaches the governed source brief
with its `path=` provenance instead of `Missing context`; an authored Blueprint or Target file of the
same name wins; absent files stay missing; sources are read only (FxRates `20261026.011843`).

`2026-11-13` · **SQLite sidecars hidden from Git.** `Rigging/gitignore` ignores `*.db-wal`, `*.db-shm`, `*-journal` and sqlite variants; `build_git.prepare` rewrites its trailing Drydock block in `.git/info/exclude` on every call so existing build and candidate repositories receive contract additions. A visible WAL sidecar made `git status` show `?? data/` and an agent deleted the managed store as clutter (FxRates_RefitTest RT-STORE-01). Regression `test_wal_store_sidecars_stay_hidden_from_git_status`.

`2026-11-12` · **Harness folder hidden from Git.** `AgentStore` writes `.drydock-tests/.gitignore`
(`*`) so the disposable store folder never appears in `git status`. A FxRates copy-B agent saw it
as untracked clutter and deleted it plus `data/app.db`, which the managed-state guard correctly
stopped (RT-017). Regression `test_harness_test_store_folder_is_invisible_to_git_status`.

`2026-10-26` · **Per-test store isolation inside an agent call.** `AgentStore` stages Drydock's
`pytest_store_isolation.py` as `drydock_store_isolation` in the call directory and gives only the
provider child `PYTHONPATH`, `PYTEST_ADDOPTS=-p drydock_store_isolation` and
`DRYDOCK_STORE_TEMPLATE`. An autouse fixture copies the provisioned call store into each test's
`tmp_path` and points `DATABASE_URL`/`DATABASE_PATH` at the copy, so committed rows and
`cli_runner` writes cannot reach another test (FxRates `20261026.173232`). Nothing is written into
the product; operator pytest runs and canonical acceptance keep their own lifecycle. Limit: code
that resolves the DSN at import time keeps the shared call store; PostgreSQL is unchanged.

`2026-10-26` · **Absent acceptance results are never passes.** `_run_valid_criteria` returns one
result per declared criterion: excluded ones as before, and a selected criterion the executor
returned nothing for as UNVERIFIED `not executed (no result returned)`. A story whose criteria
all vanished therefore closes `closed/implemented` with the unexamined finding, not verified.
The `AC_BROKEN` dispute line is indented under its call and passes the normal console filter
(FxRates `20261024.051856`). Stabilization S1 matrix: `tests/test_build_truthful_closure.py`
connects execution, outcomes, Manifest state, console tally and `completion_check` for success,
no-run, partial, agent failure and verification-only (prepassed → implemented) cases.

`2026-10-26` · `build_state.AgentStore` isolates agent-call SQLite tests after persistence
provenance exists. It provisions a fresh schema in a unique `.drydock-tests` subdirectory and
passes both DSNs only to the provider child, without changing the parent process environment.
Managed canonical stores inside the build tree receive a private SQLite backup under Target
`evidence/managed-state`; main-file/WAL changes retain the backup and stop as managed-state
violation before acceptance. No automatic restore clobbers concurrent data. External SQLite
stores are not read or backed up; agent tests still receive a disposable store. PostgreSQL is
unchanged, and per-test isolation within an agent call remains the project's fixture obligation.
Recovery identifies the DATABASE owner and requires data preservation before continuation;
post-call persistence failures use managed state verification phase. Inline diagnosis does not
replace this deterministic action. See stabilization for remaining resource classes.

`2026-10-25` · The build prompt requires a current-file read before contextual patches
and a reread/rebased patch after a verification failure. A repeated stale patch is not a repair.
The FastAPI foundation keeps the published TestClient API, uses httpx2 for Starlette >=1.2,
and locks a compatible dependency set without suppressing deprecations; older selected stacks
may retain httpx. This is authoring guidance, not a vendor pin or a change to existing Targets.
The current Starlette TestClient documentation confirms the transport preference:
https://www.starlette.io/testclient/ . Warning-free execution in a newly generated Target remains
to be verified by Ed's next UAT.


`2026-10-25` · CLI failure banners and stderr choose one representative per execution,
preferring a story that owns a failed binding acceptance check over an earlier sibling that
shares the block failure. Aggregate block status and Manifest states remain authoritative;
no passing sibling is reclassified. A provider failure without an owned failing check retains
its first story. Synthetic regressions cover a later conversion owner, independent executions,
and failures with no owned check. FxRates `20261025.200850` previously named initialization
as the cause of a conversion assertion failure.


`2026-10-26` · **Measured status is grouped by story.** Each call prints the total passing
check count, then each owning story and each check's PASS/FAIL/DISPUTED/UNVERIFIED result.
Suite tallies are labeled `cases=<passed>/<selected> passed` with `change=<signed count>`
relative to the preceding measurement. Case counts remain per check: overlapping scopes are
never added into a story or project case total. Checks without tallies show only their outcome.
An ungraded call still prints `status not measured` with its cause.

`2026-10-26` · **One acceptance verdict belongs to Drydock.** The build agent reads existing
failure logs, changes implementation, and runs targeted tests. It need not repeat every declared
acceptance suite before Drydock executes those same checks. Silence from a running suite does not
establish a hang. Repair feedback gives measured case decreases priority over remaining failures;
previous agent notes remain advisory. This revises the duplicate full-scope execution instructions
in build prompt V11 and the repair preamble. No timeout, acceptance gate, or budget is weakened.

`2026-10-25` · **An agent's interrupted verification is advisory, like its self-reported
failure.** With checks declared, deterministic acceptance still runs and decides the pass.
Progress is compared against the last measured pass, an ungraded pass leaves the flat-pass count
unchanged, and it keeps the last measured failures as the next repair's work queue. CommonMark
`20261025.023211`: call 3 was skipped, call 4 got no failing checks, and its +22 was counted flat,
stopping the block at call 5 of 22. *Broken:* real progress ends a block as `stall`.

`2026-10-25` · **A failed `assert` renders as an acceptance result.** The `BUILD FAILED` block
prints `AC FAILED  <id>  <passed>/<selected> passed (<n> failed)` with Intent and Source, without
exit code, `Error: AssertionError`, or traceback. Any other exception or classified error keeps
the full Code/Result/Stderr rendering.

`2026-10-25` · A successful, non-dry-run build whose `execution_state` is `complete`
ends with a green `BUILD COMPLETE: <Target>` box: the completion reason, the count built this run,
and the elapsed time. A partial build (`--step`, open frontier) prints no box.

`2026-10-24` · Repair feedback renders actionable check diagnostics before excluded checks.
Exclusions are summarized by count with pointers to `evidence/acceptance-status.json` and the
block's pre-build observation instead of consuming the 4,000-character feedback budget with
repeated status messages. Regression and resource diagnostics retain priority. Native Go
`not-run` at baseline records `VALID product-missing`, so newly written tests execute after the
build; absent tests after the build still report `UNVERIFIED`. This extends the absent-file
baseline distinction from `c6a910f` for CsvStat `20261025.011759`.

`2026-10-24` · No-op verification steps run their declared acceptance even when the agent
reports failure and changes no files. The report remains advisory; provider/execution failures
remain terminal. Already-green criteria retain their existing PREPASSED attribution, and only a
governed story gate can override that attribution. The build prompt permits SUCCESS without
edits when the step is already satisfied. Attempt evidence labels bypassed grading as
`checks not executed (<n> declared)` and labels an agent report advisory only when it did not
determine the failure. This revises the file-delta restriction from `98c2f82`; it does not change
the master specification. CsvStat `20261025.001433` previously spent seven calls without grading.

`2026-10-25` · `drydock_build_loop.sh` is removed. `drydock run builder` drives the build loop
through `Lifecycle.build` ([lifecycle](../topics/lifecycle.md)) and settles `BLOCKERS.md`
before each pass and after any failing step; the entry below is historical.

`2026-10-24` · The normal `drydock_build_loop.sh` driver checks the resolved Target's
`BLOCKERS.md` before building and before or after recovery diagnosis. Any blocker ends the
driver with exit `1`, no further diagnosis/build call, and the blocked cause last. The parent
`helpers/build_runner.sh` also stops on that exit. Temporary fake-CLI scenarios verify pre-existing,
build-time, and diagnosis-time provider blocks in `tests/test_diagnose_recovery.py`.

- `2026-11-04` · Baseline: a pre-build pass whose stderr shows its launched script/command is
  absent is product-missing (VALID), not PREBUILD_PASSES (`acceptance_status._launch_target_missing`).
  Governing-set defect lines carry `[story <id>]` of the criterion owner (FxRates FX-016/017).

### Syntax

```text
drydock build <Target> [--step <id|name> | --story <id|name>] [--continue | --reset]
                       [--ungate] [--override] [--normalize-order] [--dry-run [--show-prompt]]
                       [--build-dir <path>] [--repair-attempts <n>] [--repair-stall-limit <n>]
                       [--model <model>] [--llm-provider <p>]
drydock build status <Target>
```

Options may precede or follow `<Target>`. `--step`/`--story` and `--continue`/`--reset` are
mutually exclusive. `--continue` is the default behavior. `--ungate` releases prior
acceptance-only failures as `UNVERIFIED` before continuing.

### Rules

`2026-10-22` · **A provider stop is not a stall.** When a fatal provider failure ends the build, the console prints `BUILD STOPPED — <kind>` in place of `BUILD STALLED`, the Target's `BLOCKERS.md` names the cause in an environmental blocker owned by the build, and the failed block stays `closed/failed`, which a plain `drydock build` resumes ([process_stops](../process_stops_done.md)). Cost when broken: a quota stop reads as a planning deadlock.

`2026-10-24` · **A build never joins an enclosing uv workspace.** Before anything observes the build directory, a Python Target's build without a `pyproject.toml` receives a standalone one (`target_environment.seed_python_project`), so an agent's `uv init` refuses to run and `uv lock` writes the build's own `uv.lock`. Every tool-using agent call snapshots each `pyproject.toml` and `uv.lock` above its working directory; when one gains a workspace member reaching the working directory, `llm.run_prompt` restores that project's two files and fails the call naming them. Other changes to an enclosing project belong to concurrent writers and are kept. This replaces the `uv` PATH shim of `39e4e10`, which a login shell (Codex's `bash -lc`) bypasses by re-sourcing `~/.profile`. Cost when broken: the build registers in the Drydock repository's `pyproject.toml`, its dependencies lock into Drydock's `uv.lock`, and a second same-name build breaks every `uv add` and `uv lock` (FxRates 20261024.073528, 20261024.164835).

`2026-11-16` · **Refit DATABASE change sets (RS-14).** A step whose stories implement a `changes/` ticket amending `DATABASE.md` is a DATABASE step (`database_changeset.step_change_sets`). Before the agent runs, `_write_persistence` migrates the existing SQLite store with the step's `## Change Set` SQL (on a copy, swapped in only when the SQL ran and every table's columns equal the effective contract; skipped when the store already matches, so a resumed step is safe), then generates `persistence/` and `schema.sql` from the effective contract: frozen `DATABASE.md` plus every built change set (carrying story in `FINISHED_STATES`) plus the step's own, in ticket order (`effective_database`). Every later DATABASE step also generates from baseline plus built change sets. `DATABASE.md` is never edited. Since RS-16 (2026-11-17) the change set's `## Contract Changes` is derived by Refit from the SQL, so a whole-row Output gains an added column and the generated repository returns it (`::test_a_derived_change_set_serves_its_store_ac_through_generated_persistence`). `## Contract Changes` may be `- None.` (an index or data change no caller sees). Only SQLite is migrated; Go/Postgres change sets are not supported. Proof: `tests/test_build_run.py::test_a_change_set_step_migrates_the_store_and_regenerates_persistence`, `::test_a_built_change_set_stays_in_later_generated_persistence`, `tests/test_database_changeset.py`.

`2026-10-22` · **Acceptance uses the provisioned application store.** The DATABASE step emits
runtime catalog/count probes, applies schema, verifies declared columns, keys, constraints and
indexes, and records `evidence/persistence-verification.json`; these probes are a precondition, and the persistence story verifies only on `DATABASE.md`'s own criteria. Later acceptance runs verify without
applying DDL and refuse a missing or incompatible store. Verification starts only at the
provenance record `.drydock-persistence.json` that Drydock writes when it emits persistence
(`2026-10-24`); `schema.sql`, `schema-verification.json`, or a `persistence/` package written by an
earlier step is not checked, and step close prints `persistence: <files> written by the agent
before the DATABASE step; that step regenerates it`. A missing artifact after that step names the
missing files. Provisioning (`score`, the DATABASE step) still starts at `schema.sql` or
`schema-verification.json`. Criterion isolation is one harness-owned rollback
transaction per Python criterion (`2026-10-24`); see
[acceptance_criteria](../topics/acceptance_criteria.md). Cost when broken: criteria test an
unprovisioned store or leave shared residue.


`2026-10-22` · **A DATABASE-only step is graded, not built.** When every story in a step
implements only `DATABASE.md` and the persistence package was generated, no model is called. The
step's criteria run against the generated package and decide the close: `closed/verified`,
`closed/implemented` when unexamined, `closed/failed` on a red criterion or when no criterion
runs, since 0/0 grades nothing. Persistence is generated
after the criteria baseline, so those criteria are red before the step. Cost when broken: the agent
can only report that it wrote nothing, and every repair fails the same way (ReadingList
`20261022.231143`).

`2026-10-19` · **A `postgres.md` stack requires `postgres_dsn`.** Build refuses before any
mutation or model call when it is unset, and otherwise exports it as `DATABASE_URL` to schema
application, acceptance runs and the application. Cost when broken: the build silently falls back
to SQLite and never exercises PostgreSQL.

`2026-10-19` · Build requires a valid approved stack before mutation or model execution. The language foundation receives full language guidance; all other build and repair prompts receive the shipped compact once, included in prompt costing. Keyed persistence operations require their declared key; keyless deletes fail before SQL. SQL owns schema validation. Breaking these rules risks wrong-language code or unintended deletion.

**Guards**

`2026-06-26` · **Blueprint drift halts before any mutation** and directs the Commander to
`drydock refit`.

`2026-09-19` · **Build refuses a plan it cannot execute.** The `plan verify` check runs first; an
unrunnable criterion or unreadable `DATABASE.md` refuses the build. `2026-10-22`: so does a story
with no criterion (`criteria-missing`, including a story naming no Blueprint or a file outside
`blueprint/`) and a declared repository operation no `DATABASE.md` criterion calls
(`operation-untested`). Plan refuses both too; Build repeats the check because a Manifest can be
approved past Plan's gate (Refit, a hand edit, an older plan). *Broken:* stories closed on
criteria that tested nothing, or on none.

`2026-07-22` · **Staged assets are read-only.** Copied to `<build_dir>/sources/`, digested, and
restored before grading. *Broken:* a block graded against tests it rewrote.

**Verdict**

`2026-07-23` · **The agent's own verdict is advisory.** A self-reported `FAILURE` does not fail a
block that wrote files and carries criteria; `AC_BROKEN:` is evidence, not a stop.
The repair feedback says the same (`_render_repair_feedback`, `2026-10-20`). *Broken:* feedback
that promised `AC_BROKEN:` ends the budget spent a call the agent expected not to run (LayersTesting
`20261020.183046`).

`2026-08-13` · **A governed gate outranks model-authored criteria.** `ACCEPTANCE.json` is
Commander-owned and runs directly; where it covers a story it decides. Without evidence a story
closes `implemented`, never verified. See [acceptance_criteria](../topics/acceptance_criteria.md).

`2026-10-14` · **No story closes on a failed step.** Group-mates of a failed check are
`closed/failed` with `finding: step <id> failed`, and the step rebuilds whole. Failures are
attributed per story (`2026-07-23`).

`2026-08-15` · **Each green block is swept against everything proven before it**; a regression is
repaired in the block that caused it.

**Repair and cost**

`2026-08-11` · **Repair is bounded by progress.** Continue while the passing set grows without
regression or a case tally improves. Stop after `repair_stall_limit` flat passes (default 2) or
`repair_attempts` passes (default 6; `0` disables).

`2026-10-13` · **The model row decides tokens, cost, and routing.** `model_config.jsonl` gives each
family `bytes_per_token`, fixed CLI overhead, `prompt_target_tokens` (70000),
`prompt_warning_tokens` (120000), and optional `prompt_limit_tokens` with `escalate_model`; a call
over 98% of the limit runs on `escalate_model` (Haiku → `sonnet`). *Broken:* a step silently billed
at the upper tier.

`2026-10-23` · **A model row may set a default effort.** A row's optional `effort` applies when
no effort is requested by `--effort`, `drydock_effort`, or prompt frontmatter, and is read from
the row of the model that runs, after escalation. The seed sets `low` for `opus` and `sol`. *Broken:*
an unflagged Opus or Sol run spends the provider's default effort.

`2026-10-13` · **A builder gets builder tools only.** Claude builds run
`--tools Bash,Read,Edit,Write,Glob,Grep --strict-mcp-config`; codex disables non-build features.

`2026-10-13` · **Calibration is evidence; configuration changes only on request.** Each call logs
its first-request size; `drydock config calibrate --apply` writes proposals.

**Context**

`2026-09-22` · **A stack or rules file is compact once an earlier finished block used it.** No git
state enters the decision; `implements:` is never compacted; a stale compact falls back to the full
file with a warning; a refit ticket's lineage enters in full.

**Persistence**

`2026-09-19` · **The persistence layer is shipped and generated, never agent-written.**
`Rigging/database/{db,sqlite,postgres}.py` is copied in; `schema.py` and `schema.sql` are emitted
from `DATABASE.md`, before the step that implements it (`2026-10-14`). Indexes are derived: FK
child columns and `read` pattern inputs. *Broken:* a schema reinterpreted on every build.

`2026-10-20` · **A create returns its declared Output row.** Python and Go read the row back by its
key (the supplied key, else the engine's generated one); a create with no Output, or a Go table
with no key, returns the key. *Broken:* criteria written against `DATABASE.md` fail on a SQLite
rowid (LayersTesting `20261020.132808`).

`2026-10-23` · **A delete returns its declared Output, built from the key.** Python and Go return
the Output row from the supplied key when a row was removed, and `None`/`nil` when none was. An
update with an Output returns the row read back by key, or `None`/`nil` when no row matched. A
delete or update with no Output returns the count. *Broken:* criteria written against `DATABASE.md` fail on
an int (ReadingList `20261023.200606`).

`2026-10-20` · **Persistence autocommits by default.** Python connections open in
autocommit mode and Go executes every statement, schema included, outside a transaction. Explicit acceptance rollback scopes suspend autocommit on their owned connection. A rejected command changes nothing by
validating before its first write. *Broken:* builds hand-roll driver wrappers to fake a scope.

**Lineage**

`2026-10-05` · **Git deltas supply build lineage.** Every agent execution commits application
changes, appends `BUILD_LINEAGE.jsonl`, and commits Target evidence; receipts carry Manifest
fields, spec hashes, usage, and acceptance. Checkpoint identity survives interruption and reset;
reset preserves `.git`. *Broken:* specification versions severed from code.

`2026-10-18` · Persistence generation dispatches on the selected language. Python templates and libraries come from its bundle; Go receives a linked local module with generated typed repositories. The Go language foundation must create go.mod before the DATABASE step. Go schema application runs the generated command. Cost when broken: the selected stack and generated runtime disagree.

`2026-10-22` · Build progress reports the persisted per-story state rather than the aggregate step verdict; grouped summaries omit a single state and list each member story. Cost when broken: the console claims verification the Manifest does not record.

`2026-10-24` · **A failed block reports its complete acceptance set.** Failure summaries,
assertion details, baseline movement, and recovery selection use the block's checks; story-owned
checks remain available for attribution. Cost when broken: a block failing five criteria reports
4/4 passing from its first story (DupFind `20261024.073506`).

`2026-10-24` · **Criterion disputes survive subsequent repair calls.** Build retains the IDs
reported defective during any attempt and filters them to still-failing criteria at completion.
The claim remains advisory and does not change repair budgets or verdicts. Terminal and recorded
error recovery direct inspection through `plan verify`, with `plan repair` for confirmed mechanical
defects, before rebuilding. Cost when broken: a later report omits `AC_BROKEN` and recovery advises
an unchanged rebuild against the same immutable criterion.

### Mechanism

1. **Guard** — Manifest present, specs current, plan verifiable.
2. **Reset** (`--reset`) — checkpoint, reset blocks, clear the build directory except `.git`.
3. **Stage** assets; **select** the next block whose dependencies are `closed/verified`, or the
   `--step`/`--story` target.
4. **Assemble** — Compass, rules, stack guidance (compact per rule), context, `implements:`.
5. **Baseline** criteria, then the **attempt loop**: agent, file delta, restore assets, grade,
   sweep, checkpoint, repair while progressing.
6. **Close** — per-story state and `finding:`, evidence, proven set grows.
7. **Checkpoint** — completed-step receipt; epilogue outputs committed separately.

### Exit codes

| Code | Condition |
|---|---|
| `0` | Selected work built and closed, or `--dry-run`. |
| `1` | A block failed or stalled; Blueprint drift; `plan verify` refusal; operational failure. |
| `2` | Usage error (exclusive options, negative `--repair-attempts`, provider/model conflict). |

### Spec divergence

- The approved-stack precondition and shared type-count policy are implemented here; the master specification is unchanged.

- The specification documents `--escalate-model`; it was removed `2026-10-13`. Escalation is now
  per-model in `model_config.jsonl` (`escalate_model`, `prompt_limit_tokens`).
- The specification's syntax omits `--override`, `--normalize-order`, `--show-prompt`, and
  `--repair-stall-limit`.
- The specification's configuration table lists `drydock_build_escalate_model`; no such key exists. Escalation
  is the model-row setting above.

## Decisions

- None.

## Questions

- None.

## Actions

- `2026-11-19` · `tests/test_refit_build.py::test_build_leaves_no_candidates_after_publish_or_failure` fails independently: its second build exits 0 where the test expects 1. This wording-only change does not change build decisions; investigate the ticket/acceptance behavior and establish whether the assertion is current.

- `2026-11-03` · Existing step-only behavior leaves five prior-sweep tests incompatible:
  `tests/test_build_recovery_scenario.py:88` and `tests/test_build_run.py:1645,1673,1727,1756`.
  The full FX-012/FX-013 verification run reports 4,958 passed, 2 skipped and these five failures.
  All five reproduce with the source modules captured before the foundation repair loaded through
  an in-memory import hook (no checkout changes), with the same assertion failures. The captured
  `build_run.py` already sets `regression_checks = ()`. Close in the owning step-only change by
  reconciling its regression tests with the approved scope; no tests were weakened in this repair.

- `2026-11-02` · Snapshot/restore and idempotent init are unverified live. Close on a built
  Target whose failed-step retry log shows `state: store restored from <step>.db` and on the
  FxRates rebuild replacing the stale `FEATURE-Init.md` that empties the store (RT-004).

- `2026-11-02` · *Closed 2026-11-02.* Stage 6 is implemented by `27ded13`, `62738cf`,
  `d02f739` and the test-process correction `871a1e4`. The packaging stop was an overly broad
  interpretation of Ed's UAT protection; his clarification is persisted in AGENTS.md. Explicit
  release inputs now bound package discovery. Completion proof: 4,505-pass wide regression,
  377-pass focused regression, 17 native/lifecycle checks, 114 adapter tests and source-archive/
  installed-wheel verification. See the methodology plan's Stage 6 completion evidence. UAT
  tooling/evidence and the master specification are unchanged. No stage implementation remains.

- `2026-11-01` · Live provider convergence remains unverified. Ed owns the stage-2 pass/forced
  failure, stage-3 failing-criterion, stage-4 conflict and stage-5/6 integration/consumer-propagation live scenarios in `design/refit_methodology_plan_done.md`, on a
  disposable built Target outside `uat/` with a subscription provider. Close with recorded live
  outcomes proving passing-state preservation and independent measurement. Local fake-runner
  and native-process tests establish implementation behavior, not model convergence.

- `2026-11-01` · *Closed 2026-11-01.* Stage 2–3 build integration, independent
  measurement and publication are complete; proof is in `design/refit_methodology_plan_done.md`.


- `2026-10-26` · CommonMark convergence review: story status, regression feedback and one
  deterministic acceptance owner are implemented with synthetic build regressions. Ed must
  verify live convergence across the UAT kits; local tests do not establish model compliance.
  Automatic best-candidate restoration is deferred: counts do not identify which cases changed,
  and restoring an application tree must preserve generated files and evidence. Close this action
  only on measured clean runs, or an explicit decision to retain the current repair policy.


- `2026-10-25` · CommonMark `20261025.023211`: interrupted-verification grading, last-measured
  stall comparison, and scoped case denominators are fixed locally
  (`test_interrupted_agent_verification_is_still_graded_and_counts_as_progress`). Unverified:
  Ed's next CommonMark resume must show a `status` line for every call and `/286`, `/356`, `/655`
  denominators. Also open: the agent's 60-second no-output watchdog kills the multi-minute full
  suite; the build prompt does not say the suite is long-running.

- `2026-10-24` · CsvStat `20261025.011759`: local fixes address the five diagnosis ledger
  findings; Ed must verify a fresh run with valid CSV fixtures, post-build native checks,
  complete actionable repair feedback, visible planning warnings, and accurate receipt counts.
  Published evidence is unchanged; close on later clean stage evidence.

- `2026-10-24` · CsvStat `20261025.001433`: local regressions cover no-op grading, measured
  failed-check repairs, governed story verification, and bypassed-grading evidence. Ed's next
  UAT must pass the verification step without empty repair calls; the diagnosis ledger records
  the fix as unverified until that evidence exists.

- `2026-10-20` · The acceptance-failure Recovery still says `drydock build <Target>` when the agent
  disputes the criterion in prose that neither `_defective_acceptance_claim` (`build_run.py`) nor
  `_BLUEPRINT_REPAIR_SIGNALS` (`cli.py`) recognizes. LayersTesting `20261020.161323` blocker: "The
  `load-transactions-valid` acceptance setup omits required account/category fixtures." A rerun
  repeats the failure. Deferred: phrase matching on agent prose is fragile.
- `2026-10-20` · An `AC_BROKEN:` claim on a binding criterion has no route to AC repair:
  `ac_repair.select_repairs` selects only `malformed` and `DISPUTED` criteria, so Recovery says
  rerun `drydock build`, which cannot pass. LayersTesting `20261020.183046`, `transaction-post-read`.
  Deferred: reverses the `90757da` decision that the claim is evidence, not a verdict.

## Working Notes

- `2026-10-26` · Dependency/reporting cleanup verification: full regression run completed with
  4,517 passed, two skipped and seven failures. Four refit expectations were updated to preserve
  sequential ticket gates; two stale status/feedback expectations were corrected; one checkout
  casing failure was retested from canonical `drydock`. All seven and four additional regressions
  pass in the final 11-case run. Prompt/memory contracts: 83 passed. Lint, changed-file formatting,
  wheel build and packaged prompt smoke pass. No UAT or provider call was run. Concurrent gate
  prerequisite work remains outside this change's commit and verification claim.

-
