# MEMORY: drydock refit

| Field | Value |
|---|---|
| Version | 2026-11-07 V9 |
| Description | Turn a change to a built Target into ordered work the build implements. |
| Route | refit |
| Modules | `refit.py`, `refit_build.py`, `refit_measurement.py`, `refit_ticket.py`, `refit_records.py`, `refit_transaction.py`, `specification_lineage.py`, `normalized_ticket.py`, `change_ticket.py`, `manifest_edit.py`, `lineage.py`, `refit_governing.py`, `criterion_history.py`, `refit_conflicts.py`, `refit_integration.py`, `refit_routing.py`, `service_contracts.py` |
| Prompts | `refit_conflict_review.md`, `refit.md`, `refit_sources.md`, `refit_sources_route.md` |
| Tests | `tests/test_refit*.py` (`_records`, `_intake`, `_recovery` hold stage 1), `tests/test_change_ticket.py`, `tests/test_normalized_ticket.py` |
| Topics | — |
| Pending spec | 0 |
| Pending impl | 1 |

## Intent

Maintain built software through versioned Core Blueprints and per-Core change tickets. Every change
becomes a Core revision or a ticket with persistent identity; a verified ticket becomes a Manifest
story and Build applies stories in dependency order. Refit never builds. Success means each built
copy selects its own outstanding work, every applicable requirement is verified and measured,
intentional replacement is distinguished from regression, and integration folds tickets into their
Core without losing history or replaying completed work.

A refit starts from one of four inputs (Ed, 2026-11-07):

1. **Conformed change ticket** with usable acceptance: READY_TO_BUILD.
2. **Unconformed ticket on a known Blueprint**: PROPOSED, no story, until revised and verified.
3. **Freeform ticket**: routing through the Manifest/catalog resolves the root Core and converts
   it to a conformed per-Core ticket, or hands it to new-Core planning.
4. **Modified Blueprint**: a direct Core edit is a new Core revision, no synthetic ticket.

Build manages superseded criteria: a later passing requirement retires an earlier one only through
measured, reviewed and published conflict resolution (see Methodology).

## Guardrails

- None.

## Details

### Sources merged here

`2026-11-07` · This file is the single Refit memory. It absorbs the methodology plan and the release
test plan, both renamed as deprecated history: [methodology](../refit_methodology_plan_done.md)
(stage evidence, completion review at `25f7bba`) and
[release test plan](../RefitRelease_Test_Plan_done.md) (full case wording). Their current content
is summarized below; the archived files are not maintained.

### Methodology

**Ownership and identity.** A Core is an authored function, including `DATABASE.md` when the
Manifest gives it ownership; Rigging, sources, compacts and generated context are not Cores.
Blueprint, request and criterion IDs are persistent; paths and sequence numbers are labels.
A ticket belongs to one Core. A multi-Core request splits into per-Core tickets sharing a request
ID; shared request identity creates no dependency, explicit `Depends On` does. Per-Core UTC order
plus a durable ordinal fixes precedence. Criterion ID (UUIDv5 of Blueprint ID + local label) is
distinct from revision, containing file and result; integration transfers it unchanged.

**Records** (`<Target>/refit/`, schema-versioned, strict, never replaced by empty history):
`requests.jsonl` (intake), `specifications.jsonl` (revisions, integration parents, lifecycle),
`catalog.json` (derived routing view), `operations/` (transaction journals), `builds/<id>.json`
(per-copy applied revisions, `last_passing_commit`), `criteria.jsonl` (verification,
existing-behavior, executions, supersession), `traces/` (measurement envelopes). Source commits
precede the records that cite them.

**State dimensions** (independent): ticket readiness PROPOSED → READY_TO_BUILD; ticket integration
active → LOGICAL_DELETE; per-copy unapplied → applied only on passing publication; criterion
verification (UNFIXABLE terminal per unchanged revision; `is_existing_behavior` never changes it);
criterion supersession active → SUPERSEDED only with a passing published step.

**Passing baseline.** Each application copy has its own build ID; a clone starts unapplied, a
continuing workspace keeps its ID. An existing HEAD is not passing until its governing set is
verified. Candidates build privately; failure restores the prior passing software before repair.
Publication journals application, Manifest, applied revisions and resource fingerprints as one
operation. Git recovery is never database rollback; an unsafe store change stops incomplete.

**Governing set.** Active Core criteria + selected and previously applied ticket criteria, by
identity and revision; exclude unselected future tickets and effectively superseded criteria.
Only new/revised criteria are pretested.

**Supersession.** Earlier E retires for later L only when: (1) E's unchanged revision passed on
prior software and fails now under matching conditions; (2) L is active, later in the Core's
order (including within one step), and passes; (3) measured radii intersect on a changed symbol
or file-write target; (4) model review of code, Intent, order, results and overlap finds them
mutually exclusive. 1–3 are deterministic. Retirement is provisional until all remaining criteria
pass, effective per adopting copy, permanent in that lineage, and survives integration.

**Integration.** Explicit selection appends ticket text in request order, transfers criteria with
identities/results/radii, increments the Core and marks tickets LOGICAL_DELETE. Pure integration is
equivalent to prior Core + exact tickets, so the current copy does not replay; lagging copies keep
historical proofs.

**Routing and propagation.** Committed Core IDs/paths and declared provider interfaces match;
description/measurement are candidates only; no match is a new-Core handoff. Service contracts
pin provider UUID/revision; material signature change resets owner, changed consumers and their
closure; DATABASE uses operation fingerprints and its storage-only exclusions.

**Out of scope.** Database service, plugin framework, second build loop, arbitrary migration,
model summary of a new Core version (patent claim 6), confidence refinement (claim 10).

### Release test inventory

`2026-11-07` · Tracking table for the release campaign. Status: `TODO` (not authored), `KIT`
(authored, not run), `LIVE` (oracle passed in a published run), `PRIV` (private deterministic
test passes), `FAIL`, `DROP`. Kit: `Fx` = FxRates_RefitTest, `Cs` = CsvStat_RefitTest (planned),
`Priv` = private pytest only (branching or fault injection, which linear `refit_phases` cannot
express). Old plan IDs are kept for traceability.

**Decision: FxRates_RefitTest covers everything except Go.** FxRates has a `DATABASE.md` Core
with three API consumers (Rates, Convert, History), an independent Health Core, a CLI, an HTTP
surface, SQLite and Python measurement, so intake, supersession, integration, per-copy, DATABASE
and service propagation all fit one Target. LayersTesting is not needed: its cost-centre lane
duplicates FxRates DATABASE coverage. Go native-measurement limits and Go workflow preservation
need a Go Target, so add **CsvStat_RefitTest**. Quakes/DrydockStats/DupFind breadth lanes are
dropped. Branch-only and interruption cases stay private in either kit.

| ID | Item | Kit | Old | Status |
|---|---|---|---|---|
| **Intake — the four entry paths** |||||
| I1 | Modified Blueprint: Core revision once, no ticket, owned work rescheduled | Fx F01 | F01 | LIVE (run 20261105.034406 oracles) |
| I2 | Conformed ticket via `refit add` file: READY, one story, prior work kept | Fx F02 | F02 | LIVE (same run) |
| I3 | Conformed ticket via stdin + `--request-id`; `--add` alias | Fx | intake | TODO |
| I4 | Raw `TICKET-*` in inbox normalized and conformed | Fx | intake | TODO |
| I5 | Unconformed ticket (prose-only/malformed AC) stays PROPOSED, no story; revised → READY | Fx | C10, C12 | TODO |
| I6 | Freeform ticket: `refit route`/`/ddk-refit` resolves root Core, writes conformed ticket | Fx | P01, `/ddk-refit` | TODO |
| I7 | Freeform ambiguous / no match: candidates or new-Core handoff, nothing built | Fx | P02, M07 | TODO |
| I8 | One request across two Cores: one ticket per Core, retry idempotent | Fx | P08, E01 | TODO |
| I9 | Direct edit while tickets active: explicit selection required | Fx | E03 | TODO |
| **Supersession** |||||
| S1 | Yellow passes with real handler measurement; no retirement | Fx F03 | F03 | TODO |
| S2 | Blue: prior yellow fails, blue passes, reviewed retirement published | Fx F04 | F04 | TODO |
| S3 | Green: blue retired, yellow stays retired, exactly two retired | Fx F05 | F05 | TODO |
| S4 | Queue Y/B/G before one build: chained blocks retire in order | Fx | C01, C02 | TODO |
| S5 | Later criterion fails, or unrelated regression: no retirement | Priv | C04, C05 | PRIV (verify) |
| S6 | Ineligible pair (never passed, env change, no overlap) never reviewed | Priv | C06 | PRIV (verify) |
| S7 | Overlap but compatible (color + heading): both kept | Fx | C07 | TODO |
| S8 | Malformed/unresolved review reply: bounded recovery, baseline kept | Priv | C08 | PRIV (verify) |
| S9 | File-write overlap branch retires (`<file-write>` in overlap) | Priv, then Fx | C13 | TODO |
| S10 | Same-step later order (claim 5) | Priv | C02a, C03 | TODO |
| S11 | Unselected later ticket and retired criteria excluded from governing set | Fx | C15 | TODO |
| S12 | Existing-behavior flag true/false, verification unchanged | Fx | C14 | TODO |
| **Integration and copies** |||||
| N1 | Integrate READY tickets: identities/results/radii kept, LOGICAL_DELETE, no replay | Fx F06 | F06 | TODO |
| N2 | Lagging copy B catches up; clone C starts unapplied; retired never reactivate | Fx F07 | F07 | TODO |
| N3 | New ticket on integrated Core; second integration; lineage walk lists all | Fx F08–F09 | F08, F09 | TODO |
| N4 | Invalid selections (PROPOSED, wrong Core, duplicate) refused | Priv | E04 | PRIV (verify) |
| **DATABASE and service propagation** |||||
| D1 | Additive DATABASE operation + consumer ticket: provider first, exact output | Fx | D02 | TODO |
| D2 | Additive table on populated store: preserved or explicit recovery stop | Fx | D03 | TODO |
| D3 | Incompatible column change: stop incomplete, rows and applied state kept | Fx | D04 | TODO |
| D4 | Storage-only change (index/length): callers not rebuilt | Fx | D05 | TODO |
| D5 | Provider implementation-only edit: consumers stay satisfied | Fx | P03 | TODO |
| D6 | Material signature change: Rates/Convert/History owed, Health not | Fx | P04, D06 | TODO |
| D7 | Failed consumer; lagging B keeps owed work | Fx | P06, D07 | TODO |
| D8 | Malformed contract / unknown pin stops before model | Priv | P05, P07 | PRIV (verify) |
| **Measurement** |||||
| M1 | One-Core step KNOWN, multi-Core POSSIBLE | Fx | M01, M02 | TODO |
| M2 | Deleted element/file recorded; prior trace usable | Fx | M03 | TODO (claim 3 labels unimplemented) |
| M3 | One envelope per criterion; file + network interactions; rollup union | Fx | M04–M06 | TODO |
| **Go** |||||
| G1 | Direct edit `--with-total` → ticket `--sort-columns` → ticket `--exclude-column` → integrate → no replay; 22/22 originals | Cs | C-G01..03 | TODO |
| G2 | Go native coverage limitation envelope; no fabricated trace; native conflict stays unresolved | Cs | §10 | TODO |
| **Recovery and identity** |||||
| R1 | Rename, metadata-only edit, duplicate IDs | Priv | E02 | PRIV (verify) |
| R2 | Deleted Core/ticket source; pinned historical build loads | Priv | E06 | TODO (caveat open) |
| R3 | Concurrent intake / lock wait 60 s | Priv | E07 | TODO (caveat open) |
| R4 | Staged/unstaged operator files preserved | Priv | E08 | PRIV (verify) |
| R5 | Interrupted source op, publication, integration recover once | Priv | E09, E10, E13 | PRIV (verify) |
| R6 | Candidate failure restores baseline; UNFIXABLE/0-0/provider stop finite | Priv | E11, E12 | PRIV (verify) |
| **Release** |||||
| X1 | Repeat main sequence fresh; installed-wheel slice | Fx | §13.7 | TODO |
| X2 | PostgreSQL isolation, or explicit unverified restriction | — | §8 | TODO |

`PRIV (verify)` means the methodology plan cites a permanent test; map the exact test name before
marking `PRIV`. Gate rules carried from the test plan: product and Refit-state oracles are separate;
expected answers are frozen before the run; missing checks are `UNVERIFIED`, never passed; no
`--reset`, weakened acceptance or patched product code converts a failure.

### Current contract

`2026-11-02` · The Python measurement producer runs on every call in a check, so it decides each
file once and never touches the disk per call. Proof: `tests/test_refit_measurement.py`; run
evidence in [FxRates_RefitTest](../skills/ddk-uat/targets/FxRates_RefitTest.md).

`2026-11-02` · Ed selected a separate `uat/FxRates_RefitTest/` kit, using existing `inputs/`
and `tests/` conventions rather than a `refit_tests/` laboratory. UAT's `--original-run` copies
an explicitly selected passing FxRates run into that kit with its original directory name.
The first authored sequence establishes an independent passing baseline, directly edits History
for positive `limit=N`, then intakes a read-only CSV validator against Load with a fixed UUID.
Original and new checks run independently at each checkpoint. Runtime Refit behavior is unchanged;
see [uat](uat.md) for bootstrap, path relocation, provenance and replay limits. No live result exists.


`2026-11-02` · Test plan review against the runner and the Refit patent application: sequential
campaigns now run as published `drydock uat` runs through `refit_phases` (see
[uat](uat.md)). The plan corrects C01/C02 (chained blocks publish per block) and adds F09, C02a,
C13-C15, M01-M07 and a claim map.

`2026-11-02` · [The release test plan](../RefitRelease_Test_Plan_done.md) defines an isolated
`refit_tests/` laboratory, staged FxRates direct-edit/ticket/color changes, ledger schema/report
experiments, Python/Go coverage, per-copy integration/propagation and adversarial recovery cases.
Independent phase-owned product oracles and Refit-state invariants are separate gates. Original
UAT kits remain read-only sources; no campaign, fixture driver, UAT tooling change or live provider
call is implemented by this planning work. Ed owns live execution. Existing runtime contracts and
open limitations remain authoritative; passing implementation regressions do not establish a
release campaign result. Documentation validation passes 48 Memory File checks plus local
link, fence, case-ID and diff checks.

`2026-11-02` · Completeness review against baseline `25f7bba` finds all six methodology
stage deliverables implemented, with runtime wiring and permanent tests mapped in
[the completed plan](../refit_methodology_plan_done.md). The plan now carries a three-paragraph
implementation summary and stage evidence index. Its `_done` suffix closes implementation,
not PostgreSQL service verification or live provider convergence. Existing deleted-Core,
late-readiness ordering and Target-lock caveats remain recorded below. No runtime or master
specification behavior changes in this documentation closeout. Fresh verification: 244 focused
Refit/Memory File checks pass; the post-edit Memory File check passes 48 tests. Rename/link
validation and diff checks pass.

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

`2026-10-31` · `change_ticket_directory` accepts absolute and Target-relative paths, including
`..`. External directories are read-only inboxes: Refit imports immutable path/content-addressed
copies into `blueprint/changes/`, with source/hash receipts under `refit/inbox/`. Repeated input
reuses its snapshot; edited input creates new work. Missing or altered captured inputs stop intake.
Configured internal directories retain their location. Plan reads the configured inbox; Refit
prompts, artifact keys, story `implements:` and change context use the actual Blueprint-relative
reference. Refit owns imported copies and Git commits; it never stamps external originals.
No backwards compatibility is required. The master specification remains unchanged.

`2026-10-31` · Stage 1 of [the methodology plan](../refit_methodology_plan_done.md) is implemented.
Stages 2–6 are not: per-build passing state, measurement, conflict review, integration and routing
do not exist, and Build still advances `applied_specs` under its existing rule.

- **Authority.** `specification_lineage.py` owns identity and revisions, `refit_ticket.py::intake_ticket`
  owns ticket intake, `refit_transaction.py` owns the lock and journal, `refit_records.py` owns
  byte and record formats, and `refit.py` coordinates. `add_ticket` is a story-writing primitive
  with no versioning and is not the command path.
- **Preconditions.** Every mutation holds the Target lock, `.git/drydock-refit.lock`, after
  recovering incomplete operations. `drydock plan` and `drydock build` run `version_preflight`
  before any model. It is a no-op without a Git repository or Manifest.
- **Allowed mutations.** Refit stamps `drydock_blueprint_id`, `drydock_core_id` and
  `drydock_request_id` into front matter, commits owned paths by pathspec and appends to
  `refit/`. The CLI's post-command checkpoint for `refit` is path-scoped too.
- **Invariants.** Identity is assigned once and survives renames. Criterion IDs are UUIDv5 of the
  originating Blueprint ID and local ID. Authored content excludes `MANAGED_FIELDS`, so metadata,
  `drydock_status`, repeat runs and relocation create no revision. `digest_matches` keeps stamping
  from staling `applied_specs` or compact provenance. Source commits precede records that cite
  them. A direct Core edit creates a revision and no ticket. A ticket is READY_TO_BUILD only when
  every criterion parses, can fail, has no excluded recorded status and verifies VALID against
  the empty-tree baseline. Ambiguity stays PROPOSED. A PROPOSED ticket has no story. A revised
  ticket returns to PROPOSED, and preflight refuses its pending story until `refit` re-verifies it.
- **Failure and recovery.** An ordinary failure before the source commit restores owned writes and
  deletes the journal. A crash leaves the journal, and the next Refit, plan or build completes it
  once with its recorded identities. Competing file changes and rewritten source commits stop
  recovery. An unterminated record is set aside only under an incomplete journal; otherwise it
  is corruption and history is untouched. After the source commit, the commit is preserved.
  A stdin retry reuses an interrupted intake until a readiness verdict is recorded; afterward an
  identical invocation with no ID is a new request.
- **Direct edit with active tickets.** Refit, plan and build stop with an actionable message and
  record nothing until stage 5 selection exists. Derived `blueprint-diff` and `blueprint-comment`
  tickets do not count as attached work.
- **Proof.** `tests/test_refit_records.py`, `tests/test_refit_intake.py` and
  `tests/test_refit_recovery.py` use real temporary Git Targets, fake runners and crash injection.

### Approved implementation handoff

`2026-10-31` · Ed approved the clarifications in the methodology plan. Stage 1 delivers its intake,
retry, direct-edit and build-copy-free parts. Permanent retirement, same-Core integration, build
IDs and measured attribution remain planned behavior for later stages.

### Syntax

```text
drydock refit <Target> [--model <model>] [--llm-provider <p>]
drydock refit add <Target> <Blueprint> <File|-> [--request-id <UUID>]
drydock refit <Target> --add <Blueprint> <File|-> [--request-id <UUID>]
```

`refit add` reports ticket ID, request ID, Core, revision, readiness and created/unchanged. It
invents no acceptance. Reusing a request ID for the same Core and text is an idempotent retry,
changed text is exit 1, and the same ID on another Core is a related ticket with the same receipt
time and its own per-Core ordinal.

### Rules

`2026-10-23` · **Only a contract change rebuilds a `DATABASE.md` caller.** An operation's
fingerprint (`database_operation_fingerprints`) hashes its name, Kind, Match, rows, return shape,
and each Input and Output field's name and caller type (`caller_type`: `str`, `int`, `float`,
`bool`, `bytes`). Length, nullability, `Required`, `DEFAULT`, indexes, and SQL are excluded.
`changed_operation_contracts` also accepts the legacy fingerprint, so a Manifest recorded before
this rule reads an unchanged declaration as unchanged. *Broken:* widening `VARCHAR(12)` marked
every citing Feature changed.

`2026-10-31` · **A REFIT filename is a label.** `blueprint/<Blueprint>_refit_<NNN>.md` names its
Blueprint and chain position; `drydock_*` metadata and records own identity. No ticket text claims
that a later ticket retires earlier requirements. *Replaces:* the 2026-09-22 filename-identity and
later-ticket-overrules rule.

`2026-10-31` · **`refit add` never builds and schedules only verified work.** It resolves an authored
Blueprint (never a compact or ticket), numbers the ticket, commits it, verifies it, and appends one
`pending` story only when READY_TO_BUILD, depending on the nearest earlier ticket's story (or every
story implementing the Blueprint). The story inherits
type, kind, stack, context, and rules, adds the Blueprint and earlier tickets to context, and sets
`acceptance: yes` when the ticket has `=== AC` blocks. A Blueprint no story implements is rejected.

`2026-09-22` · **`/ddk-refit` resolves ownership before writing.** It maps a URL, route, command,
screen, or behavior to the owning Blueprint, asks one question when ownership is unclear, and calls
`refit add`. `drydock init` syncs it into the workspace.

`2026-10-26` · **Refit preserves dependency gates when optimizing pending work.** Shared files
count once and compact context is preferred. Successive tickets depend on one another and therefore
occupy separate new blocks; only independent ready tickets can share one. A legacy block with any
non-pending story is frozen, including its pending members. Optimization failure rolls back the
transaction, including a newly added ticket. This uses the same dependency-frontier grouping as Plan.

`2026-09-12` · **Change tickets are normalized, not applied.** `blueprint/changes/TICKET-*.md`
(the `change_ticket_directory`, Target-relative) is normalized by one call per ticket with exactly
one `Amends:` home; Blueprint content is not modified. An unincorporated source ticket is recorded
in `BLOCKERS.md` as a decision blocker owned by `refit <Target>` and fails the refit.
`2026-10-31`: raw and normalized tickets are committed and registered before any model call. Only
READY normalized tickets reach the model, and a failed conformance keeps them committed. Both
forms record through the same request, revision and readiness events as `refit add`.

`2026-09-22` · **A changed Blueprint resets what consumed it.** `applied_specs` drift resets consumer
blocks and transitive dependents to `pending`; only already-built work resets. `DATABASE.md`
resets per changed operation: `compatibility: rebuild` rebuilds owner, callers, and dependents;
`data` rebuilds database work; `unchanged` rebuilds nothing.

`2026-09-22` · **A refit voids every rung above `PLAN REPAIRED`**, and every artifact written is
committed to the Target repository.

### Mechanism

1. **Recover** — lock the Target and complete interrupted journals.
2. **Capture** — normalize raw tickets and Feature comments.
3. **Sync** — `sync_registry` stamps new sources, records revisions and commits owned inputs.
4. **Verify** — `refresh_readiness` evaluates committed tickets, records verdicts and appends stories.
5. **Conform** — each READY pending normalized ticket gets one LLM call for story rows.
6. **Reconcile** — `applied_specs` drift resets consumer blocks, and changed `DATABASE.md` operations
   get migration records, except for refused edits.
7. **Optimize and checkpoint** — pending work is regrouped, then Refit-owned paths are committed.
8. **Report** — one line per ticket, revision and reset, then a `RESULT:` tally.

### Exit codes

| Code | Condition |
|---|---|
| `0` | Intake or version recording succeeded, including a reported PROPOSED ticket or a no-op. It does not mean built or ready. |
| `1` | Conformance failed, ownership is unresolved, a direct edit was refused, or validation or recovery failed. |
| `2` | Usage error, including a missing `refit add` ticket file or an invalid `--request-id`. |

### Spec divergence

- The specification names `blueprint/changes/TICKET-NNN-{Name}.md` as the change form and does not
  describe REFIT tickets (`blueprint/<Blueprint>_refit_<NNN>.md`), `drydock refit add`, or
  `/ddk-refit`.
- The specification says Feature-ticket Blueprint comments are a change source; any authored
  Blueprint accepts REFIT tickets.

## Decisions

### Three ways in, one ticket form
`2026-09-22` · *Replaced 2026-10-31 by the approved direct-edit version path in the methodology
plan.* A direct edit is a Core revision and creates no ticket.

Chat (`/ddk-refit`), a direct Blueprint edit, and a CHANGE ticket all produce REFIT tickets through
the deterministic `add_ticket()`. Chat is implemented. `drydock refit` still writes normalized
`TICKET-NNN-slug.md` files to `blueprint/changes/` for Blueprint edits and CHANGE tickets and must
move to `add_ticket()`.

### Blueprints are editable; internally they are a table plus a transaction log
`2026-09-22` · *Direct-edit-as-ticket replaced 2026-10-31 by Core revisions in
`specifications.jsonl`.* Blueprints remain directly editable.

Users edit Blueprints directly. Refit diffs the edit against the Manifest snapshot, records it as
a REFIT ticket, and advances the snapshot. Internally a Blueprint plus its chain is immutable
state plus an ordered log. This supersedes "Blueprints are immutable" as a user rule.

### Source refit is dropped; replan reads the chains
`2026-09-22` · `spec:approved` · `impl:unimplemented`

`refit --sources` is dropped: planning stands between sources and Blueprints, and the enriched
Blueprint cannot be recovered from a source edit. A replan's analyze step reads each Blueprint's
REFIT chain so regeneration does not lose it. Backfilling the original sources from the tickets is
a one-off operator LLM call, not part of refit. The guardrail "every decision is written back to
the authoritative external source" is withdrawn.

*2026-10-15 code state:* `--sources` is absent from the parser; a replan does not yet read REFIT chains.

## Questions

- Deferred: two branches or developers each allocate the same `<Blueprint>_refit_<NNN>`.
  Git reports an add/add conflict; renumbering changes the parent and the story id. Who renumbers
  (a deterministic refit pass, or the developer) is undecided.

Future work carried from notes:

- On failure applying a refit ticket during build, fall back to rebuilding the Blueprint. Not
  required for MVP.
- One-time replan of the existing Target after `plan` persists lineage. Operator action; Target name
  required at execution time.

## Actions

Test plan omissions, each open until a case passes or Ed drops it:

- `2026-11-02` · Claim 6, model summary of a new Core version: no implementation found by search.
  Closes on implementation with a case, or on dropping the claim from testing.
- `2026-11-02` · Claim 10, confidence refined over time: no implementation found by search. Closes
  the same way.
- `2026-11-02` · Claim 3 created/updated/deleted labels: not found in the Refit build or measurement
  modules. M01 and M03 decide. Closes on those cases.
- `2026-11-02` · Claim 5 shared step: unreachable through `refit`, so C02a is private only. Closes on
  C02a passing.
- `2026-11-02` · Blueprint filenames come from planning, so a copy's `to` path is not known until a
  plan exists. A whole-file delta also discards planner enrichment. The initial FxRates kit now
  freezes the selected run's History/Load Core bytes before applying a derived replacement; closes
  on its live F01 pass.
- `2026-11-02` · Branching cases (C03-C12, P, D variants) have no checkpoint in a run, because phases
  are linear. Run them as private tests or as separate kits. Closes on a per-case assignment.
- `2026-11-02` · Interruption cases E07-E10 and E13 have no fault injection in a run. Closes on the
  private failpoint tests in the plan's section 11.
- `2026-11-02` · `drydock uat resume --from refit` replays every phase from the first, and repeats
  copies. `refit add` steps need a fixed `--request-id` to stay idempotent. Closes on phase-level
  resume or on Ed accepting replay.
- `2026-11-02` · Clone copy C needs a `git clone`, which `drydock` steps cannot do. An oracle step can.
  Closes on F07's fixture.
- `2026-11-02` · Phase results appear only as command records and `refit_copies.jsonl`; receipts have
  no per-phase table. Closes on a report section or Ed accepting that.

- `2026-11-07` · Author CsvStat_RefitTest (Go) for G1–G2 and extend FxRates_RefitTest with
  F03–F09, intake, DATABASE and propagation phases per the Release test inventory. Closes when
  every inventory row is LIVE, PRIV or DROP.
- `2026-11-02` · Prepare and execute [the Refit release campaign](../RefitRelease_Test_Plan_done.md).
  Begin with isolated F00–F02 fixtures and independent expected outputs; then Ed runs the baseline
  and staged live checks. Close with recorded product/state/recovery outcomes, a release decision,
  and disposition of C12/E06/E07's ordering/deletion/lock caveats. This plan creates no fixtures
  and does not close PostgreSQL or live-convergence verification.

- `2026-11-02` · *Closed 2026-11-02.* Stage 6 is implemented by `27ded13`, `62738cf`,
  `d02f739` and the test-process correction `871a1e4`. The packaging stop was an overly broad
  interpretation of Ed's UAT protection; his clarification is persisted in AGENTS.md. Explicit
  release inputs now bound package discovery. Completion proof: 4,505-pass wide regression,
  377-pass focused regression, 17 native/lifecycle checks, 114 adapter tests and source-archive/
  installed-wheel verification. See the methodology plan's Stage 6 completion evidence. UAT
  tooling/evidence and the master specification are unchanged. No stage implementation remains.

- `2026-11-01` · *Closed 2026-11-01.* Stage 5 is implemented by `4acf743`, `f0bcbcc`,
  `c0dfd3a` and `86ef6fa`. The 201-test combined Refit run and final 4,489-pass wide run prove
  explicit integration, exact equivalence, current-copy no-replay, independent lagging catch-up,
  permanent retirement, direct-edit/unbuilt work, readiness and transaction/CLI isolation.
  Native/lifecycle and extracted-wheel proof are recorded in the methodology plan. Stage 6 remains.

- `2026-11-01` · PostgreSQL resource isolation remains unverified: the final stage-5 wide run
  skips two integrations because `DRYDOCK_TEST_POSTGRES_DSN` is unavailable. Close with an isolated
  configured PostgreSQL service and passing Python/Go persistence integration regressions.

- `2026-11-01` · *Closed 2026-11-01.* Stage 4 is implemented by `10bea9f` and
  `47e7069`. Filtered review, atomic passing supersession, permanent/adoption-scoped retirement,
  same-step order, unrelated failures, clone catch-up and publication recovery pass the focused
  checks and 4,452-pass wide run. Wheel/sdist and extracted-wheel review/resource checks pass;
  completion evidence and remaining operator-only live verification are in the methodology plan.

- `2026-11-01` · Live provider convergence remains unverified. Ed owns the stage-2 pass/forced
  failure, stage-3 failing-criterion, stage-4 conflict and stage-5 integration/no-replay/lagging-copy and stage-6 consumer-propagation live scenarios in `design/refit_methodology_plan_done.md`, on a
  disposable built Target outside `uat/` with a subscription provider. Close with recorded live
  outcomes proving passing-state preservation and independent measurement. Local fake-runner
  and native-process tests establish implementation behavior, not model convergence.

- `2026-11-01` · *Closed 2026-11-01.* Stage 2 selection, per-copy baselines, candidate/resource
  recovery, journaled publication and status/report projections are implemented. Stage 3 adds
  independent measurement. The connected two-copy scenario, 4,414-pass wide run, 288-pass final
  focused run and package execution evidence are recorded in the methodology plan.

- `2026-10-31` · *Closed 2026-10-31.* Model-conformed rows on a computed Manifest failed parsing because `type` and `block` are scheduler fields the prompt never asked for. `_patch_computed_manifest` now assigns them from the owning story, ignores model schedule fields and `ac` blocks, then reruns the pending-only scheduler. Fake-runner proof only.
- `2026-10-31` · Stage 1 limits originally assigned to stages 2/5 remain open at closeout:
  a Core file deleted after registration
  records no retirement event, only the existing missing-spec drift. A PROPOSED ticket promoted
  after a later sibling keeps its later-recorded story order. `refit_target` holds the lock during
  model calls, so a concurrent intake waits up to 60 seconds and then fails.
- `2026-10-31` · *Closed 2026-11-02.* Plan refresh and subsequent six-stage implementation
  are complete through `25f7bba`; completeness review maps each deliverable to runtime owners and
  permanent proof in [the completed plan](../refit_methodology_plan_done.md). Per-copy passing
  state, filtered adoption-scoped retirement and immutable lagging-build revisions are implemented.

- `2026-10-17` · *Closed 2026-11-02.* The six methodology slices, component interfaces,
  adapter conformance and state/schema recovery contracts are implemented through `25f7bba`.
  See [the completed plan](../refit_methodology_plan_done.md). Operator checks remain separate
  open actions; the rename does not close them.

- `2026-10-31` · Closed historical optimizer failure: `tests/test_manifest_edit.py::test_computed_manifest_normalization_uses_shared_build_block_optimizer` passed in the post-merge 115-test run. The methodology plan's remaining-design list still carries the obsolete warning.

## Working Notes

- 2026-11-01: Verification of `61940c7`: 96 focused tests pass; the wider private-resource
  regression run passes with 4,392 passed and two skipped (786.40 seconds). Command:
  `python -m pytest -n auto --ignore-glob='tests/test_uat*.py' --ignore=tests/test_lifecycle.py --ignore=tests/test_process_stop.py -k 'not uat'`.
  UAT command paths were excluded; this is not the full stage completion gate. Repository lint,
  changed-file formatting and diff checks pass. No provider or published UAT evidence was used.

-
