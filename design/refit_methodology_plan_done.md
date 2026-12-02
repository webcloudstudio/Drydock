# Refit methodology implementation plan

> **Deprecated 2026-11-07.** Merged into [design/commands/refit.md](commands/refit.md); retained as history.

| Field | Value |
|---|---|
| Updated | 2026-11-02 |
| Implementation branch | `refit` |
| Status | DONE — stages 1–6 implemented; completeness reviewed 2026-11-02; operator checks remain |
| Baseline | Merge `0eebb23`, followed by language-delivery audit and completed-plan rename |
| Source | `../patents/patent_refit.md` |
| Source SHA-256 | `820230ea16e4578534c4354787569636ad9a1f4bcb487f2207111ee5b4e6f6d7` |

This is an engineering implementation plan, not a patent or legal analysis. The source was
reconciled against its current sections 2–8. The engineering contracts below resolve details
that source leaves unspecified; they record the approved implementation requirements. The
completion review and dated stage evidence distinguish delivered behavior from residual limits.

## Completion review — 2026-11-02

The six stages deliver a versioned maintenance workflow around authored Core Specifications and
per-Core tickets. Persistent Blueprint, request and criterion identities survive renames and
integration; immutable committed revisions, chronological request records and recoverable source
transactions retain history. Canonical intake verifies ticket readiness before scheduling work.
Direct Core edits create new versions rather than synthetic tickets, and explicit integration
transfers selected ticket requirements into their Core without losing identities or dependencies.

Build selects exact governing revisions for each independent application copy and executes them
in a private candidate workspace. Append-only criterion evidence and independent Python
measurements record existing behavior, execution results and exercised application elements.
Only a passing, journaled publication advances the copy's baseline and applied revisions.
Conflict review receives pairs filtered by prior pass, later current pass, chronology and changed
measured overlap; validated retirement becomes effective with successful publication and remains
permanent within the adopting lineage. Integration equivalence prevents current-copy replay while
preserving historical requirements and owed work for lagging copies.

Ownership routing and represented service contracts complete the workflow: exact committed
providers resolve requests, ambiguous impact remains a candidate, and unmatched work receives a
new-Core planning handoff. Related tickets share request identity while explicit references retain
real dependencies. Canonical input/output comparison and per-copy consumed revisions schedule
changed consumers; DATABASE retains its existing operation fingerprints and storage-only policy.
Review of runtime wiring, permanent tests and recorded stage evidence finds no missing stage
deliverable. Local implementation is complete; live provider convergence and PostgreSQL service
verification remain open operator checks, not established results.

| Stage | Implementation owners | Permanent proof |
|---|---|---|
| 1 — Versioned inputs and unified tickets | `refit_records.py`, `specification_lineage.py`, `refit_transaction.py`, `refit_ticket.py`, `refit.py` | `test_refit_records.py`, `test_refit_intake.py`, `test_refit_recovery.py` |
| 2 — Governing criteria and passing state | `criterion_history.py`, `refit_governing.py`, `refit_build.py`, `build_run.py` | `test_refit_governing.py`, `test_refit_build.py` |
| 3 — Measured impact | `refit_measurement.py`, acceptance adapters and packaged Python producer | `test_refit_measurement.py`, connected Build scenarios |
| 4 — Conflict resolution | `refit_conflicts.py`, `refit_conflict_review` prompt and Build publication | `test_refit_conflicts.py`, conflict/publication cases in `test_refit_build.py` |
| 5 — Integration and equivalence | `refit_integration.py`, lineage closure in `refit_governing.py` | `test_refit_integration.py`, including connected current/lagging-copy scenario |
| 6 — Routing and propagation | `refit_routing.py`, `service_contracts.py`, CLI and shipped `ddk-refit` 1.4.0 | `test_refit_routing.py`, extended connected integration/propagation scenario |

Review baseline: `25f7bba`. The recorded final wide regression is **4,505 passed, 2 skipped**;
package roundtrip, installed-wheel, native Python/Go and finite-lifecycle evidence appears in the
stage completion sections below. Fresh closeout verification: **244 passed** in 180.95 seconds
across the nine stage-specific `tests/test_refit_*.py` modules and `tests/test_design_coverage.py`;
the post-edit Memory File check separately passes **48 tests** in 2.38 seconds. Rename/link
validation and `git diff --check` pass. The wide suite was not repeated; these results do not
establish live service/model behavior.

Residual boundaries remain explicit: Go/native/service measurement can be unavailable, unknown
coverage never proves non-impact, and unsafe external resource recovery stops incomplete.
Earlier Refit Memory File caveats concerning deleted-Core retirement, late readiness story order
and lock duration remain recorded for follow-up; this review does not claim those were fixed.
The master specification remains unchanged. Historical stage instructions and progress below
are retained as evidence; they are superseded by this completion review for current status.

## Execution instructions for a fresh session

1. Read repository `AGENTS.md`, this plan, `design/commands/refit.md`, and the Memory Files of
   every affected command/topic. Inspect the branch and working tree; preserve concurrent work.
2. Work on `refit`. Language support is completed under the revised scope in
   [the language topic](topics/language_agnostic.md); its
   [completed original plan](language_agnostic_implementation_plan_done.md) is historical.
3. Execute the six stages below in order. A stage is a tested implementation increment, not a
   separate planning exercise. Begin with stage 1's numbered work and completion tests. Commit
   each coherent, passing increment locally; do not push. Continue to later stages when the
   user's implementation instruction authorizes the whole plan. Keep completed and remaining
   work in this file so context clearing does not lose progress.
4. Reuse existing command adapters, language resources and build orchestration. Do not create
   all proposed components upfront. Deterministic domain functions and small adapters are enough.
5. Change `src/drydock/`, shipped prompts/resources, tests and ordinary documentation as needed.
   Never patch generated Targets to make implementation appear successful. Temporary test
   Targets are required. Do not invoke `drydock uat` in any form or inspect/write published
   `uat/` evidence. Tests must use fake model runners and private resources.
6. Do not edit `docs/Drydock_Specification.md`. Record divergence in Memory Files; prepare
   individually reviewable specification edits only if Ed separately requests them. Such edits
   are not prerequisites for implementing the approved engineering plan.
7. Ed runs one stage per cleared session. End a stage's report with `THIS STAGE IS IMPLEMENTED`
   only when its completion tests and the wide regression run pass and its work is committed.
   Otherwise state what remains and do not print that line. Ask Ed before any major decision the
   plan does not settle. Backwards compatibility is not required.

## Next-session handoff — approved review decisions

Ed confirmed these decisions on 2026-10-31. They govern implementation where older wording or
historical Memory File entries differ.

- Retired criteria never reactivate in the lineage that retired them, including after their
  replacement is revised or retired. Integration retains history without resurrecting work.
  Lagging builds still execute their pinned historical requirements until they adopt that lineage.
- New behavior and changed behavior use the same intake: a new ticket file becomes new scheduled
  work after readiness verification. Subsequent changes do not revise an old request in place.
  Exact retries reuse the existing ticket. Core direct edits retain the separate version path.
- Integration merges explicitly selected tickets belonging to the same Core. Preserve dependency
  references; existing build scheduling owns their execution. Do not add a dependency-closure
  selection gate to integration.
- A new built copy, including a clone, receives a new build ID and independent applied state.
  Continuing the existing copy retains its ID. Candidate workspaces remain attempts of that build.
- Measured attribution is KNOWN for a one-Core build scope; preserve the existing POSSIBLE/HINT
  rules and record measurement limitations separately. No additional attribution model is needed.
- Grow one temporary-Target end-to-end scenario across stages rather than waiting until stage 6.

All six stages are implemented and locally verified. Stage 6 completion evidence is at the end
of this file. Historical progress entries retain their status at the time; they do not reopen
completed stages or the superseded packaging stop. PostgreSQL service verification and live model
convergence remain operator-owned checks, recorded in the command Memory Files.

## Purpose and scope

Maintain built software through versioned Core Specifications and attached change tickets.
Select outstanding work separately for each built copy. Verify all applicable requirements,
measure exercised behavior, distinguish intentional replacement from regression, and integrate
selected tickets back into their Core without losing history or replaying completed work.

The coordinator remains Python. Contracts and evidence are language-neutral; Python measurement
is required first, while existing Go execution and persistence remain working. A supported
execution language does not automatically have full measurement support.

This work does not reopen completed language selection, native application layouts or persistence
library delivery. It does not introduce a database service, a general plugin framework, a second
build loop, or arbitrary existing-database conversion/migration. A schema change that the current
store owner cannot apply safely must stop with an explicit recovery requirement; Git rollback
must never be described as database rollback.

## Current implementation and required changes

| Area | Current baseline | Required Refit change |
|---|---|---|
| Ticket intake | `refit_ticket.py` creates filename-identified REFIT chains; `normalized_ticket.py` and `refit.py` also process normalized `changes/TICKET-*` material | One canonical ticket model with persistent identity, request relationships, revisions and lifecycle |
| Direct edits | `refit.py::_normalize_blueprint_drift` converts edits into normalized tickets | New committed Core version carrying active criteria; selected-ticket integration when applicable (§§2.2,7) |
| Acceptance | Empty/current-tree observations, code digests, terminal states, repair and regression sweeps exist | Independent existing-behavior observation; governing selection by Core/version/build; append-only execution history |
| Applied state | `build_run.py` advances `applied_specs` when aggregate status is neither failed nor blocked | Per-build last passing commit and applied versions advance only under the explicit passing-step contract |
| Evidence | `lineage.py` owns imported-source lineage; `build_lineage.py` records application attempts, file deltas and results | Separate Specification Lineage, criterion revision history, passing baseline, traces and confidence |
| Conflict | Ticket text says later requirements govern; no persistent criterion supersession state | Prior-pass/current-fail eligibility, later current-pass candidates, measured filtering and validated review |
| Impact/contracts | Dependency traversal and caller-facing database operation fingerprints exist | Per-criterion measured radii, Core rollups, request routing and explicit consumed-contract comparison |
| Languages | `Rigging/languages/{python,go}/` ship guidance, compacts, runners, persistence libraries and templates | Reuse them; add measurement capabilities without rebuilding language support |
| Lifecycle/recovery | `Lifecycle.build` owns the bounded loop; `BuildLineage`, managed-store protection and harness rollback exist | Integrate baseline publication/restoration with these owners; preserve finite termination |

The September decisions that every input becomes a ticket and direct edits become ticket deltas
are replaced by the direct-edit version path. Update their implementation status and describe
this replacement in the command Memory File when stage 1 lands. Do not silently treat historical
decisions as current behavior. The previously recorded Manifest optimizer failure passed in the
post-merge 115-test verification and is not an outstanding blocker.

## Engineering contracts

### Identity, ownership and order

- A Core represents an authored software function, including an authored shared provider such as
  `DATABASE.md` when the Manifest gives it implementation ownership. Shipped Rigging, imported
  sources, compacts and generated context are not Cores. Resolve ownership from authored files
  and Manifest relationships, never filename prefixes alone; ambiguous ownership stops intake.
- Use persistent Blueprint IDs for Cores and tickets. Paths and human sequence numbers are labels.
  Rename preserves identity; duplicate IDs are errors. A ticket belongs to exactly one Core.
- Related tickets share a persistent request ID and original timestamped request text. Split a
  multi-Core request into one ticket per Core. Shared request identity imposes no dependency;
  explicit provider/work-reference relationships do impose dependencies (§2.3).
- Preserve UTC request chronology per Core. Use a durable per-Core ordinal to break equal-time
  ties, allocated under a Target lock. Keep that ordinal for retries and internal conformance/proof
  revisions. A subsequent authored change is a new request/ticket, not an edit that silently changes precedence.
- Criterion identity is distinct from revision, current containing file and execution result.
  Integration transfers ownership without allocating new criterion IDs. A semantic criterion
  revision must invalidate prior verification for that revision, including changed Intent,
  executable proof, fixtures or declared prerequisites, not just changed Python text.

### Durable records and state ownership

Keep Markdown and the Manifest. Introduce schema-versioned records under `<Target>/refit/`:

| Artifact | Authority and owner |
|---|---|
| `requests.jsonl` | Intake: immutable request identity, text, timestamps, source references and ticket relationships |
| `specifications.jsonl` | Versioning: immutable Blueprint revisions, criterion identity/revision references, source commits, integration parents and lifecycle events |
| `catalog.json` | Derived routing view; rebuildable from committed records and current ownership, never a second editable source |
| `operations/<operation-id>.json` | Transaction owner: intent, expected heads/digests, affected paths, phase and recovery references |
| `builds/<build-id>.json` | Build publisher, stage 2: applied revisions, last passing application commit and publication operation |
| `criteria.jsonl` | Acceptance owner, stage 2: verification, existing-behavior observations, executions and effective supersession events |
| `traces/` | Measurement owner, stage 3: per-run observations, coverage limitations and raw-evidence references |

Records include `schema_version` and stable operation/event IDs. Validate required fields and
references strictly. Reject unsupported versions and corruption; never replace unreadable
history with an empty store. Treat only a provably interrupted trailing append as recoverable
through its journal; preserve the bytes for diagnosis. Retried operations do not duplicate events.

Source commits precede evidence that cites their full commit IDs. Do not embed a commit's own ID
inside its source content. Source snapshots are available through committed blobs; moving/removing
an active copy cannot destroy a historical revision. Existing `LINEAGE.json` and
`BUILD_LINEAGE.jsonl` retain their responsibilities and reference these records where needed.

Ticket readiness, per-build application, criterion verification and supersession are separate:

| State dimension | Transition contract |
|---|---|
| Ticket readiness | PROPOSED → READY_TO_BUILD only after every required criterion revision is verified usable; changed requirements return readiness to PROPOSED |
| Ticket integration | Active → LOGICAL_DELETE only with committed Core version and lineage; retain date/reason and historical revisions |
| Per-build application | Unapplied → applied only when the governing set passes and publication succeeds |
| Criterion verification | Reuse existing verified/error/terminal meanings; `is_existing_behavior` does not change verification state |
| Criterion supersession | Active → SUPERSEDED for a validated incompatible pair published with the passing step; preserve original verification/results |

UNFIXABLE remains terminal for an unchanged criterion revision and does not re-enter repair.
It is visible in evidence but does not establish story verification. Missing, skipped or
unexecutable required acceptance cannot produce a passing step. Preserve existing independently
governed acceptance gates; reconcile their selection explicitly rather than bypassing them.

### Passing baseline and recovery

A build has a stable ID associated with its application repository/workspace. A second built copy
gets a new independent ID and applied state, including when created by cloning. Continuing an
existing copy retains its ID; private candidate workspaces are attempts of that build. Initially
`last_passing_commit` is null and applied versions are empty. An existing application HEAD is not automatically passing: require an explicit
verification of the recorded governing set before seeding its baseline. Do not infer passing
state from `applied_specs`, file existence or a historical aggregate status alone.

At each step, freeze committed input revisions, governing criteria and the prior passing baseline.
Build candidates in a private recoverable workspace. Persist candidate commits and failed evidence.
If a step fails or is interrupted, leave applied state unchanged and restore the prior passing
software before another repair attempt. Repair receives the failed diff and diagnostics so useful
work is not lost; it starts from the restored baseline. Before the first passing commit, restore
the recorded initial workspace snapshot instead. Never hard-reset unrelated operator changes.

Resource recovery is explicit: the build owner restores tracked and owned untracked application
outputs; the language owner prepares dependencies; harness-owned transactions isolate supported
store operations. Preserve current managed SQLite protection. Remote stores, external services
and irreversible effects need a conforming owner with snapshot/rollback or isolated test resources.
If no safe recovery exists, stop incomplete and identify the resource; do not delete user data.

Publication is journaled across repositories: persist candidate results and provisional conflict
decisions, verify the final governing set, then publish the passing commit and applied revisions
as one logical operation. Recovery completes an evidenced passing publication or abandons the
provisional one; it never reports a failed attempt as applied. Check expected repository heads,
file digests and journal phase before recovery, and stop on concurrent changes.

### Governing criteria and integration equivalence

Pretest only new/revised criterion revisions in an environment without product software; where
eligible, also observe the last passing software and record `is_existing_behavior` independently.
Earlier verified revisions are not pretested again solely because a new ticket exists.

For each involved Core, execute active Core criteria plus criteria for selected tickets and
previously applied changes, deduplicated by persistent identity and resolved revision. Exclude
future unselected tickets and effectively superseded criteria. Preserve wider regression checks
subject to the same eligibility. Never select whichever file happens to be newest on disk when
a build is pinned to an older revision.

Integration selection is explicit. Append selected ticket text in request order, transfer active
criteria and their identities, increment the Core version, retain lineage and mark selected
active tickets LOGICAL_DELETE. Historical ticket revisions remain executable for lagging builds.
A pure integration version is equivalent to its prior Core plus exact integrated ticket revisions;
a concurrent direct semantic edit is additional unapplied work. Use lineage closure to avoid
replaying an integration already satisfied by a build. Integration preserves dependency references
for existing build scheduling; it does not require dependency-closed ticket selection. Optional model summarization is deferred;
deterministic append is required first.

### Conflict selection and publication

For an earlier criterion E and a later criterion L, all these conditions are required:

1. E passed in a recorded prior execution against existing software and now fails on the candidate.
   Its unchanged revision and relevant environment/fixture conditions make the comparison valid.
2. L is active, later in the same Core's recorded request order, selected or previously applied,
   and passes against the current candidate. Later includes order within the same Build Step.
3. Their measured radii intersect on an element or file-write target changed by this step relative
   to its last passing baseline. Retain E's prior passing trace for deleted/unreachable elements.
4. Review of their code, Intent, order, results and measured overlap establishes mutually exclusive
   behavior under the same conditions. Overlap by itself is not incompatibility.

The first three checks are deterministic. Only filtered pairs go to the configured CLI model.
Require a structured result with pair IDs/revisions, incompatible/unresolved verdict, rationale
and evidence references; validate it against the supplied candidates. A later failing criterion,
a newly failing criterion with no prior pass, unrelated regression or incompatible environment
cannot supersede an earlier requirement. Unknown coverage cannot prove no impact.

A supersession event names both exact criterion revisions and the later requirement's version.
It becomes effective only for a build whose governing version set includes that later requirement.
A lagging build pinned to the earlier requirements still has its historical governing set; do
not apply a global retirement flag to every built copy regardless of selected/applied versions.
Within a lineage that has adopted retirement, it is permanent: revising or retiring the replacing
criterion never reactivates the earlier criterion. Integration preserves this retirement history.

Review results are provisional until the remaining governing criteria pass on the candidate.
Record effective SUPERSEDED in the ledger and Build Step only through successful publication.
A later failed attempt cannot leave earlier requirements retired. Malformed/ambiguous reviews
remain unresolved failures within existing repair and lifecycle limits. Retiring one criterion
must not hide another failing active criterion.

## Delivery sequence — six implementation stages

Every stage includes deterministic tests, temporary-repository integration tests, applicable CLI
checks, current Memory Files, truthful user documentation/changelog and a local commit. A stage
is complete only when its acceptance evidence passes; creating interfaces alone is insufficient.

| Stage | Deliverable | Required acceptance evidence |
|---|---|---|
| 1. Versioned inputs and unified tickets | Persistent identity, revision records, canonical intake, direct-edit versioning, committed references and source transaction recovery | IDs survive rename; intake retries are idempotent; direct edits create versions, not tickets; both legacy intake forms converge; invalid criteria never become ready |
| 2. Governing criteria and passing state | Append-only criterion events, independent existing-behavior observations, per-build baseline, revision-aware selection and recoverable publication | Future changes excluded; prior applicable criteria retained; no pass on 0/0 or skipped required checks; failed/interrupted work does not advance state; two builds keep independent baselines |
| 3. Measured impact | Extend native execution with per-criterion measurement, element deltas, interactions, confidence and Core rollups | Application code measured separately per criterion; child/service coverage limitations explicit; deleted elements retained; multi-Blueprint attribution stays POSSIBLE; missing traces mean unknown |
| 4. Conflict resolution | Deterministic filtering, versioned review prompt, validated provisional decisions and effective supersession | Blue→green replacement; prior-pass and later-current-pass gates; same-step chronology; unrelated regressions remain failed; failed publication cannot retire criteria; supersession applies only where the later requirement governs |
| 5. Integration and version equivalence | Explicit ticket selection, chronological append, criterion transfer, logical deletion and lineage closure | IDs/results/radii preserved; current build avoids replay; lagging build still receives changes; unbuilt selected tickets remain owed; failed integration leaves applied state unchanged |
| 6. Routing and contract propagation | Catalog/impact-assisted ownership, related requests, canonical provider contracts, explicit consumers and CLI/skill alignment | One ticket per affected Core; actual reference dependencies preserved; no-match routes to new-Core planning; interface changes schedule consumers; storage-only changes avoid unnecessary caller rebuilds |

### Stage 1: executable work order

Implement these items in order, integrating each with real temporary Targets. Do not expand this
stage into tracing, conflict review, integration execution or a persistence-library rewrite.

1. **Domain records and ownership.** Add cohesive modules `refit_records.py` (validated records
   and serialization), `specification_lineage.py` (versions/identity/derived catalog) and
   `refit_transaction.py` (lock, journal, Git/file adapters). Keep `refit.py` as coordinator and
   `refit_ticket.py` as the canonical intake writer. Extend existing ticket parsers instead of
   creating another public intake path. Inject clock, ID allocator, Git/process and model runners.
2. **Identity assignment.** Assign UUIDs once and persist `drydock_blueprint_id` and
   `drydock_core_id` in managed front matter while preserving upstream fields and body. Core
   identity is its Blueprint ID; ticket identity is distinct. Map existing AC local IDs to stable
   criterion IDs in version records, scoped initially by originating Blueprint ID. Preserve the
   local ID as a label and make transferred ownership explicit later. Reject duplicate local IDs
   inside one Blueprint; do not equate identical labels in different tickets.
3. **Revision definition.** Use monotonically increasing integer revisions per Blueprint. Record
   full source SHA-256, source path, full source commit ID, parent revision, Core, request and
   criterion revision references. Compare authored content excluding machine-owned metadata to
   avoid self-generated revision loops. Preserve actual authored bytes; do not infer semantic
   equivalence from prose. Content changes create a revision; rename-only and evidence-only
   changes do not. Criterion revision digests include Intent, proof and execution prerequisites.
4. **Request chronology and retry identity.** Accept optional `--request-id <UUID>` on `refit add`.
   Store the first UTC receipt time and locked per-Core ordinal. Reusing an explicit request ID
   with the same Core and same payload returns the existing ticket without another story; with
   changed payload, reject the reused identity with exit 1 and require a new request ID.
   Subsequent changes create new ticket files and new scheduled work after readiness verification.
   Internal conformance or proof repair can record revisions without introducing a new request.
   File imports use source identity plus committed revision as their retry key. Without an explicit ID, persist
   an allocated request ID in the operation journal; interrupted resume reuses it. A fresh stdin
   invocation without an ID is a new request, even when its text matches an earlier one. Never
   use content equality alone to merge distinct user requests.
5. **Canonical intake and readiness.** Commit owned raw request inputs before model-assisted
   conformance; commit generated ticket/criterion revisions before verification consumes them.
   Record these source phases in the same journal so recovery never mistakes generated but
   uncommitted material for eligible input. Keep the existing human-readable REFIT filename convention
   as a label; `drydock_*` metadata and version records own identity. Both `refit add` and raw/
   normalized `changes/TICKET-*` imports call the same writer after ownership resolution. Preserve
   original request material and source references. Use existing LLM conformance only where
   needed, through the injectable runner. Remove blanket assertions that later ticket text
   automatically retires all prior criteria. Only stage 4 can publish criterion supersession.
   A ticket without usable verified criteria remains PROPOSED and does not enter executable
   pending work. Conformance invokes existing acceptance verification interfaces; until stage 2
   supplies the complete verification contract, ambiguous readiness remains PROPOSED. Store a
   request-to-Core assignment explicitly; do not claim automatic impact routing before stage 6.
6. **Direct edits and bootstrap.** A committed direct edit creates a new Core revision, carries
   active criteria and schedules its consumers using current dependency gates; it creates no
   synthetic ticket. Preflight first, commit owned source changes, then append source-referencing
   evidence. Register existing Cores/tickets once, preserving original bytes in Git and legacy
   path/story references; do not fabricate prior criteria verification or applied build versions.
   Active attached tickets require explicit integration selection when the modified Core is
   requested for build. Until stage 5 exists, stop that combination with an actionable message;
   do not silently apply the old edit-to-ticket route or ignore attached work.
7. **Source transaction recovery.** Under one Target lock, validate ownership and expected inputs,
   write intent, commit affected source files, append version/request records, update Manifest/
   catalog and commit evidence. Use path-scoped commits through the Git adapter; preserve
   unrelated staged/unstaged work and stop if isolation is impossible. Resume checks committed
   content and operation phase, completes missing records once, and never allocates another
   identity. Failure before source commit restores owned writes; after it, preserve the commit
   and report/recover the journal. Never hide commit failure in a `finally` success path.
8. **Command integration and documentation.** Preserve command forms below, inherited story
   context and dependency-frontier optimization. Planning/build preflight must register or refuse
   missing/uncommitted version inputs before invoking a model. Update help, README, changelog,
   refit/plan/build/acceptance Memory Files and relevant prompts truthfully. Introduce broader
   public options only when their stage is implemented.

Stage 1 command forms:

```text
drydock refit <Target> [--model <model>] [--llm-provider <provider>]
drydock refit add <Target> <Blueprint> <File|-> [--request-id <UUID>]
drydock refit <Target> --add <Blueprint> <File|-> [--request-id <UUID>]
```

`refit` conforms existing intake material and records direct edits. `refit add` is deterministic
for already-authored ticket content and never builds; it does not invent missing acceptance.
`0` means intake/version recording succeeded, including a clearly reported PROPOSED ticket or
idempotent no-op; it does not mean built or ready. `1` means operational/validation/recovery
failure, unresolved ownership or a required unavailable capability. `2` means malformed command
usage, missing explicit input file or invalid UUID. Emit ticket ID, request ID, Core, revision,
readiness and created/revised/unchanged result. Preserve existing model/provider configuration.

Stage 1 completion tests:

- One request targeting two explicitly assigned Cores produces two tickets sharing request ID;
  independent requests do not gain spurious dependencies. A reference ticket retains its actual
  prerequisite. Equal timestamps retain stable per-Core order; concurrent allocation cannot
  create duplicate IDs or ordinals.
- Same request/Core/payload is idempotent; changed payload under that identity is rejected;
  a new explicit request ID with identical text produces distinct work. Interrupted stdin retry uses its journal.
- Rename preserves Blueprint and criterion identity. Authored changes increment once; metadata,
  repeat runs and file relocation do not. User front matter and previous source blobs survive.
- Both existing ticket forms migrate through canonical intake without duplicate stories. Missing,
  malformed, unverified and UNFIXABLE criteria cannot falsely produce READY_TO_BUILD.
- Direct Core edits with no active tickets create committed revisions and pending work, no delta
  ticket. Active-ticket cases stop explicitly until integration selection is implemented.
- Crash injection before/after each source/evidence commit resumes once with correct hashes;
  invalid records fail without erasing history; competing file/Git changes are preserved/refused.
- Fake runner asserts that model execution never precedes required committed/versioned inputs.
  CLI forms, output, exit codes and dependency-frontier tests pass in private temporary Targets.

### Stage 2–6 implementation boundaries

Stage 2 adds `select_governing`, pure state reduction and a build publisher around the existing
`build_run.py`/`BuildLineage` interfaces. Pin input revisions before execution. Extend status and
reports so terminal criteria, incomplete steps and effective applied versions remain distinct.
Do not equate the old aggregate `applied_specs` snapshot with verified passing state.

Stage 3 extends existing Python/Go execution adapters with a versioned JSON/JSONL measurement
envelope. Each record identifies run, criterion/revision, application commit, producer/version,
process/service correlation, observed elements/interactions, coverage dimensions and errors.
Use extensible namespaced attributes; preserve unknown keys and raw references. Redact values
and credentials. Measure application code, not only the Python wrapper. Python is the first
required measurement implementation; demonstrate a non-Python protocol fixture and preserve Go
execution. Report unavailable dimensions explicitly. Select concrete tools by local capability
experiments; no dependency or tracing service is mandated by this plan.

Element identity starts with commit-relative path plus qualified symbol/region where observable.
Record rename mappings only with evidence; retain deleted/historical identities. Confidence is
KNOWN for a one-Blueprint build scope, POSSIBLE for shared scope, HINT for unsupported model
suggestions. Count Blueprints, not stories. Rollups are unions of active relationships/radii;
history is never discarded. Incomplete coverage is a lower bound, not evidence of non-impact.

Stage 4 implements the conflict rules above. Add a versioned `refit_conflict_review` prompt and
its registry entry; use the normal CLI model adapter. Structured validation, bounded recovery
and atomic effective supersession are mandatory. No blanket "later wins" shortcut is permitted.

Stage 5 introduces `drydock refit integrate <Target> <Core> --ticket <ID> [--ticket <ID> ...]`.
Selection is explicit; never silently integrate all tickets. Define its detailed help/output and
exit tests with the implementation. Integration accepts unbuilt selected tickets but does not
mark them applied; lagging builds still owe their work. Transfer active criteria in the current
source while retaining original revisions/results in immutable history. A combined direct edit
and integration records both; equivalence must not erase the direct edit. Recovery retains the
prior coherent source/lineage state or completes the committed operation once.

Stage 6 extends existing `/ddk-refit` ownership resolution and provider/consumer dependency
logic. Compare canonical caller-facing input/output contracts and explicit consumed revisions.
Reuse `changed_operation_contracts` for database calls; changing storage length/defaults alone
must not force callers to rebuild. Generalize only for represented service contracts. A request
with no matching Core routes to new-Core planning rather than attaching to an arbitrary file.
Public CLI and skill behavior must describe actual capabilities and unresolved ownership.

## Component and resource owners

| Responsibility | Existing owner to extend |
|---|---|
| CLI parsing/errors | `cli.py`; no business logic |
| Intake/conformance | `refit.py`, `refit_ticket.py`, `normalized_ticket.py`, `change_ticket.py` |
| Revisions/Specification Lineage | New `refit_records.py`, `specification_lineage.py`; imported-source `lineage.py` stays separate |
| Source transaction/recovery | New `refit_transaction.py` using path-scoped Target Git/file adapters |
| Plan selection and order | `planning_session.py`, `manifest.py`, `manifest_edit.py`, dependency-frontier helpers |
| Criterion verification/execution | `acceptance*.py`, `ac_repair.py`, existing native language runners |
| Candidate builds/passing publication | `build_run.py`, `build_lineage.py`, `build_git.py`, managed resource owners |
| Loop/termination | `lifecycle.py::Lifecycle.build`, existing policy and blocker handling |
| Language selection/resources | `technology_stack.py`, `paths.py`, `Rigging/languages/<language>/` |
| Application persistence | Existing database generators, shipped libraries and harness transaction owners |
| New measurement/conflict/roll-in | Small cohesive modules added in stages 3–5 behind injected adapters |

Language guidance stays in `Rigging/languages/<language>/<language>.md` and its compact. Shared
persistence remains in `Rigging/stack/persistence.md`; engine instructions remain under `stack/`.
Extend existing Foundation Contract questions with actual measurement capabilities/limitations;
do not replace delivered language selection with a second schema or configuration system.
`TECHNOLOGY_STACK.md` remains authoritative. Resolve shipped resources in both source-tree and
installed execution. Do not claim template existence establishes runtime conformance.

## Verification and completion

Inspect test reach before execution. Use fake CLI model replies and private temporary Git
repositories, application copies, databases, process groups and ports. No test/provider call may
spend API credits or mutate canonical operator resources. Never run a command/test that reaches
published `uat/`; Ed alone runs UAT.

Per stage, run the narrow deterministic/CLI/integration checks first, then lint and applicable
regressions. Run `python -m pytest -n auto` only after reviewing its reach and excluding any
prohibited entry points; do not run the full suite blindly. Package verification is required when
changing shipped resources or launch behavior. Record unavailable Go/CGO/PostgreSQL prerequisites
as missing verification, not passes. Local tests do not establish live model convergence.

A final end-to-end temporary-repository scenario must demonstrate: request → conformed ticket →
verified governing set → candidate build → independent measurement → conflict review → passing
publication → ticket integration, followed by current-build no-replay and lagging-build catch-up.
Grow this scenario incrementally: stage 1 proves intake → committed revision → pending work;
stage 2 extends it through passing publication; stages 3–5 add measurement, supersession and
integration; stage 6 adds routing/consumer propagation. Include permanent retirement after a
replacement changes, new-ticket scheduling for subsequent changes, and same-Core integration
that preserves references without a dependency-selection gate.
Failures injected across publication/integration must preserve prior passing state and history.
Completion also requires unchanged Python/Go language workflows and finite lifecycle termination.

### Live Refit test plan

Fake runners do not prove model convergence. Ed runs these against a disposable copy of a built
Target, outside `uat/`, with a subscription provider. A failure is fixed in `src/drydock/`.

| After stage | Scenario | Pass condition |
|---|---|---|
| 1 | `refit add` with verified AC; prose-only ticket; raw file in the ticket directory; direct Blueprint edit | Story only for the READY ticket; PROPOSED has none; raw file conforms into a parsing Manifest; edit creates a revision and no ticket |
| 2 | Build one ticket, once passing and once with a forced failure | Passing baseline moves only on success; failure leaves it unchanged |
| 3 | Rerun a ticket with a failing criterion | Independent measurement decides, not the builder |
| 4 | Two tickets that conflict on one criterion | Conflict stops for review; nothing is silently superseded |
| 5 | Integrate a built ticket, then rerun Refit and build | No replay; a lagging build catches up |
| 6 | Change a Core with consumers | Consumers are routed and rebuilt; unrelated work is not |

## Progress and remaining work

- 2026-10-31: Plan refreshed against merged code and current source; six stages retained. Stage 1
  contracts and command behavior specified. No Refit rewrite code has been implemented.
- Completed prerequisites: revised Python/Go language delivery; merge from `main`; historical
  Manifest optimizer regression passed. Live PostgreSQL and installed-wheel verification from
  the language audit were not rerun by this planning session.
- 2026-10-31: Review decisions approved and captured in the next-session handoff; no runtime
  changes. Stage 1 remains the next implementation task.
- 2026-10-31: Stage 1 implemented: `53180cc` records/identity and `09fc64a` intake/bootstrap, then
  the recovery/preflight commit. Limits and one pre-existing conformance defect are under Actions in
  `design/commands/refit.md`.
- 2026-10-31: Computed-Manifest conformance defect fixed before stage 2; live test plan added.
- Next: stage 2 only when Ed authorizes it.

- 2026-11-01: Stage 2 partial increment implements revision-pinned governing selection and
  append-only criterion events. Refit readiness uses the verification ledger and invalidates reuse
  after semantic or fixture changes. Build integration and passing publication remain unfinished;
  a publisher prototype was removed after review exposed missing Manifest/resource coordination.
  Next: integrate selection, baseline/identity, candidate recovery, publication and status/report
  projections; extend the connected stage-1 Target scenario through success/failure/interruption
  and independent copies. Stage 2 completion is not established by the component tests.

- 2026-11-01: Verification of `61940c7`: 96 focused tests pass; the wider private-resource
  regression run passes with 4,392 passed and two skipped (786.40 seconds). Command:
  `python -m pytest -n auto --ignore-glob='tests/test_uat*.py' --ignore=tests/test_lifecycle.py --ignore=tests/test_process_stop.py -k 'not uat'`.
  UAT command paths were excluded; this is not the full stage completion gate. Repository lint,
  changed-file formatting and diff checks pass. No provider or published UAT evidence was used.

- 2026-11-01: Candidate/publication increment connects Build selection, private candidates,
  per-copy baselines, independent existing-behavior/execution events and read-only status/report
  projections. Temporary-repository publication crash injection covers prepared/files/application/
  complete phases and rejects concurrent edits. Stage-wide verification is still pending; stage 2
  and stage 3 are not declared complete by this increment.

- 2026-11-01: Connected intake → pinned governing execution → private candidate → measured
  passing publication now has temporary-repository coverage for failure, zero-result refusal,
  publication-phase recovery, concurrent edits, ignored outputs, store preservation and a clone
  catching up without changing the original baseline. Python direct/child and failing-criterion
  measurement, native protocol extensions, deleted elements, evidenced renames, credential
  redaction and active Core rollups have focused coverage. Wide regression and final package
  recheck remain the completion gate. Stages 4–6 remain outside this authorization.

- 2026-11-01: Additional passing increment migrates legacy terminal criteria before model work,
  invalidates only derived code-only caches on semantic revision, and journals criterion evidence
  through the existing transaction owner. Crash injection preserves/replays a torn append once.
  The 241-test CLI/build regression passes; installed-wheel application execution/measurement
  passes. Final stage-wide run and completion-record commit remain in progress.

## Stage 2–3 completion evidence — 2026-11-01

Stages 2 and 3 are implemented. Runtime increments are `a57b719` (private candidates,
publication and measurement) and `f7ba463` (terminal revisions and criterion recovery), followed
by the completion commit. Stages 4–6 remain unimplemented and outside this session's scope.

| Contract | Permanent proof |
|---|---|
| Committed Core/selected/applied governing revisions, future-ticket exclusion, historical proofs and stable criterion identity | `tests/test_refit_governing.py`, `tests/test_criterion_history.py` |
| Intake → verified ticket → candidate → independent execution/measurement → passing publication | `tests/test_refit_build.py::test_connected_intake_candidate_pass_fail_and_independent_copy` |
| No current-copy replay; independent clone identity, empty initial baseline and catch-up without changing the original | The connected test above |
| Failed/unexecuted required checks cannot advance baseline; ignored outputs, directories and stores remain private | `tests/test_refit_build.py` zero-result, failed-output and store-mutation scenarios |
| Publication phase interruption, Manifest recovery, concurrent files/indexes and recoverable criterion append | `tests/test_refit_build.py` publication/candidate/criterion crash-injection and concurrency scenarios |
| Legacy UNFIXABLE cannot re-enter repair; semantic revision invalidates only the derived cache and retains terminal history | `tests/test_refit_build.py::test_legacy_unfixable_remains_terminal_before_any_model` |
| Application symbols/lines, call and file-write interactions, Python children, failing criteria, no operand/credential values | `tests/test_refit_measurement.py` real subprocess and connected-build cases |
| Native protocol extensions, missing coverage, shared-scope POSSIBLE attribution, historical/deleted elements and active Core unions | `tests/test_refit_measurement.py` protocol/scope/rename/rollup cases |
| Python/Go native execution and language-resource contracts | `tests/test_native_applications.py`, `tests/test_language_bundles.py`, wide persistence regressions |
| Finite failed/diagnosed/incomplete lifecycle termination | Three explicitly selected non-UAT policy tests in `tests/test_lifecycle.py` |

Verification:

- Wide private-resource regression: **4,414 passed, 2 skipped**, 1040.55 seconds:
  `python -m pytest -n auto --ignore-glob='tests/test_uat*.py' --ignore=tests/test_lifecycle.py --ignore=tests/test_process_stop.py -k 'not uat'`.
- Final affected-command/acceptance regression: **288 passed**, 279.32 seconds. Includes
  `TestPlanInspection`, `test_build_recovery_scenario.py`, `test_build_run.py`,
  `test_refit_build.py`, `test_refit_measurement.py`, `test_acceptance_status.py`,
  `test_criterion_history.py`, and `test_refit_governing.py`.
- Supplemental terminal/cache/journal regression: **86 passed**; latest measurement/protocol/index
  checks: **12 passed**. Repository lint, changed-file formatting and diff checks pass.
- Wheel builds successfully. Extracted-wheel execution, outside the source tree, resolves both
  language resources and measures a real Python application through the packaged acceptance runner.
- The two skipped tests are Go/Python PostgreSQL integration: `DRYDOCK_TEST_POSTGRES_DSN` is absent.
  They are not passes. Native/service tracing remains explicitly unknown/unavailable where no
  producer exists. External/remote resources without a safe recovery owner stop incomplete.
- No UAT invocation, published UAT inspection/mutation, live provider call or API-credit use.
  Ed retains the live convergence scenarios described above. Local completion does not establish
  live model convergence or PostgreSQL resource isolation.


## Stage 4 implementation progress — 2026-11-01

Ed authorized stage 4. `10bea9f` delivers deterministic filtering, validated review and criterion
retirement contracts. `47e7069` connects Build grading, measured changed-symbol selection,
permanent/adoption-scoped retirement and atomic publication. Temporary-Target tests cover
blue→green, lagging catch-up, same-step chronology, later retirement, unresolved/malformed reviews,
unrelated failures and publication phase recovery. The wide private-resource regression and
installed-wheel gate pass; completion evidence follows. Stages 5–6 remain unimplemented.


## Stage 4 completion evidence — 2026-11-01

Stage 4 is implemented. Local increments are `10bea9f` (conflict eligibility, structured review
and retirement contracts) and `47e7069` (Build grading, changed-symbol evidence, publication and
recovery), followed by this completion record. Stages 5–6 remain unimplemented and require a
separately authorized implementation session.

| Contract | Permanent proof |
|---|---|
| Prior last-passing-baseline PASS, unchanged revision/environment, current FAIL, later current PASS, same-Core ordinal, positively measured changed-symbol overlap | `tests/test_refit_conflicts.py` eligibility, changed-revision/environment/correlation and unchanged-shared-symbol cases |
| Unknown coverage never proves non-impact; deleted/unreachable elements retain prior passing trace | Missing-trace and deleted-element cases in `tests/test_refit_conflicts.py`; historical measurement cases in `tests/test_refit_measurement.py` |
| Exact pair/revision/evidence validation, unresolved verdicts and bounded malformed-response recovery through the configured text-only CLI adapter | `tests/test_refit_conflicts.py` review validation, two-call recovery and failed-provider cases; versioned `prompts/refit_conflict_review.md` and its registry entry |
| Connected intake → governing execution → independent measurement → blue→green review → passing publication; current-copy no-replay and independent lagging catch-up | `tests/test_refit_build.py::test_connected_blue_green_review_publication_and_lagging_build` |
| Same-step request chronology; permanent retirement when green is subsequently retired for a new red ticket | `tests/test_refit_build.py::test_same_step_ticket_order_and_permanent_retirement`; replacement-revision adoption case in `tests/test_refit_conflicts.py` |
| Provisional decisions cannot hide unrelated failures; unresolved/malformed or failed final review preserves the prior passing baseline | Unresolved, unrelated-regression and final-review cases in `tests/test_refit_build.py` |
| Four publication phase interruptions recover once; failed publication commit exposes no effective retirement; concurrent ledger edits are preserved/refused | Supersession publication/recovery, commit-failure and concurrent-history cases in `tests/test_refit_build.py` |
| Effective events retain exact result references and original history; passing Build Step names adopted versions and supersession events | `tests/test_criterion_history.py::test_supersession_preserves_results_and_validates_references`; publication recovery checks of `last_step` |
| Native Python/Go execution, existing build recovery/lineage, finite lifecycle termination and shipped prompt/resources | Native/workflow and lifecycle checks below; extracted-wheel smoke test outside the source tree |

Verification:

- Wide private-resource regression: **4,452 passed, 2 skipped**, 846.10 seconds:
  `python -m pytest -n auto --ignore-glob='tests/test_uat*.py' --ignore=tests/test_lifecycle.py --ignore=tests/test_process_stop.py -k 'not uat'`.
- Focused conflict/build/measurement/governing/history run: **73 passed**, 275.15 seconds.
  Six additional permanent checks pass: five supersession-history validation cases and the
  publication commit-failure scenario. They are also included in the final wide run.
- Prompt/registry, Memory File format/coverage, package metadata and three explicitly selected
  non-UAT finite lifecycle checks: **90 passed**. Final Memory File coverage recheck: **48 passed**.
- Python/Go native execution, BuildLineage and existing build-recovery scenario: **20 passed**.
- Repository `ruff check src/ tests/`, changed-file formatting and `git diff --check` pass.
- Wheel and sdist build successfully. Extracted-wheel execution from `/tmp`, outside the source
  tree, resolves the versioned conflict prompt, registry and both language resources and validates
  a configured text-only fake review through the packaged module.
- The two skipped tests are Python/Go PostgreSQL integration: `DRYDOCK_TEST_POSTGRES_DSN` is
  absent. They are not passes. Native/service coverage without a producer remains unknown;
  unsupported impact cannot authorize supersession.
- No UAT invocation, published UAT inspection/mutation, live provider call or API-credit use.
  Ed retains the stage-4 live conflict scenario on a disposable built Target outside `uat/` with
  a subscription provider. Local completion does not establish live model convergence.


## Stage 5 implementation progress — 2026-11-01

Ed authorized stage 5. Explicit same-Core integration, chronological append, persistent criterion
transfer, logical deletion and exact lineage equivalence are implemented in the working increment.
Build continues to own execution/publication; integration never writes passing/applied state.
Temporary-Target tests cover source journal recovery, combined direct edits, unbuilt work,
current-copy no-replay and independent lagging catch-up. Completion verification is in progress;
stage 5 is not declared complete until its focused and wide regressions pass and work is committed.
Stage 6 remains outside this authorization.


- Stage-5 first increment verification: **85 focused tests passed** (118.38 seconds), covering
  integration, governing selection, conflict review and source recovery. Four dedicated
  index/history checks also passed. Repository lint and diff checks pass. Wide regression,
  native/lifecycle checks and package verification are running; completion remains pending.


- First passing stage-5 increment committed locally as `4acf743`. Supplemental native Python/Go,
  language-resource, Memory File, build-recovery and three explicitly selected finite lifecycle
  checks: **65 passed**, 98.05 seconds. A final readiness regression now refuses PROPOSED tickets
  at integration; unbuilt READY_TO_BUILD tickets remain accepted. This preserves the existing
  verification gate rather than laundering missing acceptance through a Core. Real passing-copy
  interruption tests additionally check unchanged application files and per-copy state. Wide
  regression, final focused checks and package verification remain in progress.


- Final focused integration/governing/conflict/recovery run: **89 passed**, 191.34 seconds.
  Wheel and sdist builds pass. Extracted-wheel execution from `/tmp` proves deterministic
  integration, exact equivalence, retained history, no applied-state fabrication, conflict-prompt
  resolution and both Python/Go language resources. The wide regression is still running.


- Legacy Refit/intake/records/ticket regression: **109 passed**, 51.23 seconds. Two historical
  assertions now expect the actionable integration-selection instruction. Five focused
  precommit/staging tests pass, including ordinary failure after a competing source edit;
  cleanup now preserves bytes outside its planned images. Final wide and connected focused
  runs restarted against this frozen source; completion is still pending.


- Combined Refit completion regression: **200 passed**, 209.40 seconds. A further real-configured
  CLI regression proved the common Refit checkpoint staged an unselected inbox file after a
  successful integration. Integration now uses only its transaction's explicit commits; the
  regression passes and preserves the inbox file untracked. Final focused/wide/package checks
  restarted against this correction. The final wide run collects 4,491 tests; earlier partial
  runs are not completion evidence.


- Frozen runtime is committed through `86ef6fa` (preceded by `4acf743`, `f0bcbcc`, `c0dfd3a`).
  Final combined Refit regression: **201 passed**, 207.06 seconds. Final wheel/sdist builds
  pass; an extracted-wheel smoke verifies integration/equivalence/history and both language
  resources, and two installed-wheel chronology/CLI isolation regressions pass (9.79 seconds).
  The 4,491-test wide completion run is still in progress; no stage completion is claimed yet.


## Stage 5 completion evidence — 2026-11-01

Stage 5 is implemented. Passing local runtime increments are `4acf743` (explicit integration,
criterion transfer and lineage equivalence), `f0bcbcc` (readiness and passing-state preservation),
`c0dfd3a` (concurrent source preservation) and `86ef6fa` (CLI checkpoint isolation), followed by
this completion record. Stage 6 remains unimplemented and requires separate authorization.
Historical progress entries above retain their original pending status; this section and the
plan's current Status record the completed stage.

| Contract | Permanent proof |
|---|---|
| Explicit same-Core selection, chronological append, no dependency-closure selection gate, unchanged dependency references, stable criterion UUIDs and exact retry | `tests/test_refit_integration.py` chronology/identity/history and selection cases |
| New Core revision, logical deletion with date/reason, immutable original source/results and historical executable ticket proofs | Integration history/retry and unbuilt-history cases; strict invalid-parent refusal |
| Pure integration closure avoids current-copy replay without fabricating applied state; an unbuilt selected ticket remains owed | Connected conflict/integration/no-replay/lagging scenario and unbuilt roll-in cases |
| Combined direct edit records its own revision and cannot disappear through equivalence; later transferred criterion revisions preserve identity | Direct-edit and transferred-revision cases |
| Request → governing execution → independent measurement → conflict review → passing publication → integration → no-replay and independent lagging catch-up | `test_connected_measurement_conflict_integration_no_replay_and_lagging_catchup` |
| Measured radii/results survive transfer; blue remains permanently retired after green is replaced by a new red ticket and integrated again | Connected scenario above; exact ledger-byte/radius comparisons |
| Six source/evidence interruption phases recover once; ordinary commit failure preserves coherent source, real passing application files and per-copy state | Crash, failed-source-commit and real-passing-build interruption cases |
| Competing source edits and partial source staging survive failure; unrelated index/worktree changes survive recovery | Concurrent-source, ordinary-precommit, staged-work and partial-staging cases |
| PROPOSED/unusable acceptance cannot be laundered through a Core; unbuilt READY_TO_BUILD tickets remain accepted | Proposed-ticket refusal and unbuilt roll-in cases |
| CLI help/output and exits 0/1/2; no model call; no common checkpoint sweep of unselected inbox files | CLI malformed/help/output and real-configured checkpoint-isolation cases |
| Python/Go execution, native language resources, build recovery, finite lifecycle and installed package behavior | Supplemental native/language/recovery/lifecycle run and extracted-wheel smoke/regressions below |

Verification:

- Final wide private-resource regression: **4,489 passed, 2 skipped**, 884.17 seconds:
  `python -m pytest -n auto --ignore-glob='tests/test_uat*.py' --ignore=tests/test_lifecycle.py --ignore=tests/test_process_stop.py -k 'not uat'`.
  Test reach and exclusions were reviewed before execution. Earlier interrupted runs are not
  completion evidence. This final run uses the frozen runtime through `86ef6fa`.
- Final combined Refit/intake/records/tickets/governing/conflict/recovery regression:
  **201 passed**, 207.06 seconds. This includes all stage-5 completion scenarios.
- Supplemental native Python/Go, language bundles, build recovery, Memory File coverage and three
  explicitly selected non-UAT finite lifecycle checks: **65 passed**, 98.05 seconds.
- Repository lint, changed-file formatting and diff checks pass.
- Wheel and sdist build successfully. Extracted-wheel execution from `/tmp` verifies integration,
  exact equivalence, retained history, no applied-state fabrication, conflict-prompt resolution
  and both language resources. Two installed-wheel chronology/history and real-configured CLI
  isolation regressions pass (**2 passed**, 9.79 seconds), using the packaged modules.
- The two skipped tests require `DRYDOCK_TEST_POSTGRES_DSN`; the service is unavailable. They are
  not passes. No PostgreSQL resource-isolation or live-model-convergence claim is made.
- No UAT invocation, published UAT inspection/mutation, live provider call or API-credit use.
  Ed retains the stage-5 live integration/no-replay/lagging-copy scenario on a disposable built
  Target outside `uat/` with a subscription provider. The master specification is unchanged;
  the approved engineering plan and current command memories govern this behavior addition.


## Stage 6 implementation progress — 2026-11-02

Ed authorized stage 6. Read-only committed ownership routing, derived catalog interfaces,
related-request/reference intake, canonical represented service signatures and per-copy consumed
contract publication are implemented in the working increment. The first 87-test Refit/Build/
integration regression passes. The connected scenario now extends through routing and consumer
propagation, with failed-state preservation and independent lagging-copy checks. Stage completion
remains pending focused/wide regressions, native/lifecycle checks, installed-wheel proof and commits.
Shipped `ddk-refit` 1.4.0 is updated; this session's installed `.agents` copy is read-only.
`drydock init` remains the versioned skill upgrade owner. The generic skill validator rejects the
repository-required `version` frontmatter field; package sync tests validate that lifecycle instead.


- First stage-6 increment committed locally as `27ded13`. The 22-test routing/skill/connected
  scenario and 71-test routing/skill/Memory File/blocker-query checks pass. Follow-up crash tests
  exposed Registry initialization order during constructor recovery; the correction and per-copy
  DATABASE fingerprint consumption are under verification. Earlier interrupted focused/wide/package
  runs are not completion evidence. Native Python/Go, language bundles, build recovery and three
  selected finite lifecycle checks: **17 passed**, 115.14 seconds. No UAT/provider invocation.


- Corrected consumption/recovery increment: **43 passed**, 132.74 seconds, across
  `tests/test_refit_routing.py` and `tests/test_refit_build.py`. DATABASE per-copy fingerprints,
  storage-only exclusions and four consumed-signature publication phases pass. Lint, changed-file
  formatting and diff checks pass. Final focused and wide regressions remain pending.


## Stage 6 stopped handoff — 2026-11-02

Historical stop, superseded by Ed's clarification, the resumed work and completion evidence below.
The statements in this section describe the state at that stop, not the current task status.

**Stage 6 is not complete.** Runtime increments are committed locally as `27ded13`
(ownership routing, related/reference intake, represented contracts and publication) and
`62738cf` (DATABASE consumption, pre-model validation and constructor recovery). No push occurred.
The runtime is frozen through `62738cf`; no outstanding code edits remain.

Passing evidence:

- Initial connected routing/skill scenario: **22 passed**, 203.99 seconds.
- Routing/skill/Memory File/blocker-query checks: **71 passed**, 35.29 seconds.
- Corrected routing/Build consumption and recovery: **43 passed**, 132.74 seconds; covers all
  four publication phases and DATABASE per-copy/storage-only behavior.
- Native Python/Go, language resources, existing build recovery and three selected finite
  lifecycle tests: **17 passed**, 115.14 seconds, before the final consumption correction.
- Final wheel builds. Exact byte comparison matches `service_contracts.py`, `refit_build.py`,
  `refit_routing.py` and `cli.py` to frozen source. Extracted-wheel execution outside the source
  tree provisions skill 1.4.0, resolves Python/Go resources and passes **3 tests**, 5.25 seconds:
  routing CLI isolation, per-copy DATABASE consumption and prepared-phase publication recovery.
- Repository lint, changed-file formatting and diff checks pass.

**Stop reason:** `python -m hatchling build -t sdist` uses the project-wide walker because
`pyproject.toml` declares `include`, not `only-include`. Static inspection of installed Hatch
confirms `recurse_selected_project_files` falls back to `recurse_project_files`; its
`directory_is_excluded` applies ignore patterns to directories only with `skip_excluded_dirs`,
whose default is false. No project override is set. Consequently `.gitignore`'s `uat/` entry does
not prevent directory traversal. The running sdist command was interrupted immediately after this
was established; no published UAT evidence was inspected to diagnose it. AGENTS.md requires
reporting and stopping a command that reaches `uat/`. No UAT CLI or provider was invoked.

The fresh wide run and combined focused run were interrupted at this
stop. Their partial dots/skips are not passing completion evidence. Earlier interrupted runs
likewise do not establish completion. The sdist gate has no pass.

Resume only on Ed's instruction. Proposed concrete correction: replace the sdist `include` key
at `pyproject.toml`'s existing explicit list with `only-include`, retaining exactly the same paths.
This bounds traversal to authored package inputs rather than the repository root. Review this
configuration and its safe test reach before running packaging again. Then rerun the full combined
Refit/contract regression, reviewed wide regression, native/lifecycle checks, wheel/sdist builds,
installed-wheel checks, lint/format/diff gates; record completion and commit. Keep master
specification unchanged and published UAT entirely outside the traversal. PostgreSQL service
verification and live provider convergence remain operator-owned, as in earlier stages.


## Stage 6 resumed — 2026-11-02

Ed instructed completion and clarified that the protected boundary is UAT tooling and published
benchmark evidence. No separate repository is needed. The earlier stop interpreted the rule too
broadly: the release builder was performing file discovery, not rewriting test projects. No UAT
code or evidence was changed. AGENTS.md now records Ed's clarified intent to preserve it across
cleared sessions. The same approved release-input list now uses `only-include`; a private-project
regression proves actual source-archive traversal never starts at the repository root or visits
unrelated operator data. This resolves the packaging blocker. Fresh final completion runs follow.
The stopped handoff above is historical and its request for authorization is superseded.


- Resumed gates: **377 focused tests passed** (473.68 seconds); **17 native/language/recovery/
  finite-lifecycle checks passed** (84.19 seconds). Wheel and source archive build successfully;
  rebuilding a wheel from the archive preserves runtime bytes, language resources and skill 1.4.0.
  Three extracted-wheel tests pass (4.97 seconds), including routing CLI, DATABASE consumption and
  publication recovery. Lint, changed-file formatting and diff checks pass.
- The first resumed wide run completed with **4,504 passed, 2 skipped, 1 failed** (957.71 seconds).
  `tests/test_llm.py::test_requested_effort_overrides_the_model_row` used `true` as a fake provider;
  it could exit before the parent closed stdin, producing a timing-dependent BrokenPipeError.
  No production LLM behavior changed. The seven configuration/evidence test stubs now use a local
  Python process that reads the complete prompt before exiting. These are private test processes,
  not provider calls. The affected adapter regression and final wide rerun establish completion.
  Both PostgreSQL skips are independently confirmed as missing `DRYDOCK_TEST_POSTGRES_DSN`.

- Provider adapter regression after the deterministic test-process correction: **114 passed**,
  27.48 seconds. Repository lint and diff checks pass. The final wide rerun is in progress;
  runtime, package and Stage-6 focused evidence remain unchanged.


## Stage 6 completion evidence — 2026-11-02

**Stage 6 is implemented. All six stages are complete.** Local passing runtime increments are
`27ded13` (routing, related/reference intake, represented service contracts and consumed-state
publication) and `62738cf` (per-copy DATABASE consumption, pre-model reference validation and
constructor recovery). `d02f739` bounds release packaging to its existing explicit input list and
records Ed's clarified UAT protection. `871a1e4` removes the unrelated fake-provider stdin race
from configuration/evidence tests without changing production execution. This completion-record
commit closes the handoff. No push occurred.

| Contract | Permanent proof |
|---|---|
| Committed Core/path/provider catalog, method/URL/CLI routing, rename identity and explicit unresolved ownership | `tests/test_refit_routing.py` catalog, ambiguity and CLI cases |
| Measured impact remains a lower-bound ownership candidate; missing measurements cannot establish non-impact | Measured-impact and unknown-path cases |
| One ticket per affected Core, shared request identity, idempotent retry and actual reference prerequisites without spurious request dependencies | Related-request and explicit-reference cases |
| No matching Core returns a new-Core planning handoff without arbitrary intake or planning execution | Route/CLI no-match cases; shipped `ddk-refit` 1.4.0 |
| Canonical input/output comparison, immutable consumed provider revisions, changed/removed interfaces, private-edit narrowing and conservative opaque dependencies | Signature, pin, drift and removed-interface cases |
| DATABASE uses existing caller-facing operation fingerprints and compatibility policy; length/default/nullability edits do not rebuild callers | Per-copy DATABASE consumption case and `tests/test_database_operations.py` |
| Per-copy consumed signatures publish only for executed consumers; failed steps retain prior state and lagging copies still owe changed callers | Extended connected color/conflict/integration scenario in `tests/test_refit_integration.py` |
| Publication interruption recovers consumed signatures once across prepared/files/application/complete phases | Four permanent consumed-signature crash tests and existing Build recovery cases |
| Request → governing verification → private candidate → independent measurement → conflict review → passing publication → integration → routing/propagation → current no-replay and lagging catch-up | Extended `test_connected_measurement_conflict_integration_no_replay_and_lagging_catchup`; includes permanent retirement and subsequent new-ticket work |
| Release file discovery starts only at declared package inputs; resources survive source archive → wheel → extracted installed execution | `tests/test_packaging.py`, actual archive/wheel roundtrip and three extracted-wheel tests |
| Existing Python/Go workflows and finite lifecycle termination | Native/language/recovery and selected non-UAT lifecycle checks |

Verification:

- Final wide private-resource regression: **4,505 passed, 2 skipped**, **856.44 seconds**:
  `python -m pytest -n auto --ignore-glob='tests/test_uat*.py' --ignore=tests/test_lifecycle.py --ignore=tests/test_process_stop.py -k 'not uat'`.
  This passing run uses frozen runtime through `62738cf`, bounded packaging through `d02f739`
  and deterministic adapter test stubs through `871a1e4`. Earlier stopped/failed runs are not
  completion evidence.
- Combined Refit/routing/intake/records/tickets/governing/conflicts/measurement/recovery,
  database-contract/operation, skill, Memory File and package regression: **377 passed**,
  **473.68 seconds**. Includes every stage-6 connected completion scenario.
- Native Python/Go, language bundles, existing Build recovery and three explicitly selected
  finite lifecycle checks: **17 passed**, **84.19 seconds**.
- Provider adapter regression after test-process correction: **114 passed**, **27.48 seconds**.
- Two packaging checks pass, including actual builder traversal in a private project. Wheel and
  source archive build successfully; a wheel rebuilt from the archive preserves runtime bytes,
  both language resources and skill 1.4.0. Extracted-wheel routing CLI, per-copy DATABASE consumption
  and prepared-publication recovery: **3 passed**, **4.97 seconds**, outside the source tree.
- Repository lint, changed-file formatting and diff checks pass. Final completion-record Memory
  File coverage checks: **48 passed**, **1.25 seconds**.
- The two PostgreSQL integrations are skipped because `DRYDOCK_TEST_POSTGRES_DSN` is unavailable;
  a selected `-rs` check confirms both reasons. They are not passes. Live provider convergence
  remains Ed-owned on disposable built Targets outside published evidence; no live provider call
  or API-credit use occurred.
- UAT commands, runners, scripts, diagnostic skills and published evidence are unchanged. No UAT
  invocation occurred. Ordinary package discovery was mistakenly treated as a stop in the prior
  turn; Ed clarified the intended restriction and the instructions now preserve it across cleared
  sessions. The corrected release builder uses only declared inputs. No repository move is needed.
- The master specification is unchanged. The approved plan, current Memory Files, README,
  `docs/refit_contracts.md`, shipped skill and changelog record the implemented capability.

No Stage 6 implementation or required local verification remains. The existing PostgreSQL and
live-model operator checks remain explicit limitations, consistent with stages 1–5.
