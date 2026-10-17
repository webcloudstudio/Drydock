# Refit methodology implementation plan

Date: 2026-10-17. Branch inspected: `Refit`. Status: proposal; implementation has not started.

Source: `../patents/patent_refit.md`, SHA-256
`d4e7096bc9e7c2bac557a3225df494a29e80c564a5937a897cb6ec12297cb420`.
This is an engineering interpretation of the methodology, not a patent analysis.

## Readiness

The source defines the workflow and principal invariants sufficiently to plan implementation.
It does not define runtime tracing coverage, storage schemas, transaction recovery, or every
state transition. Ed has clarified the direction: language-neutral contracts, a working Python
implementation, separate components, and preservation of UNFIXABLE as a terminal criterion state.
The proposed engineering interfaces below implement that direction; they are not current code.

## Current implementation and required changes

| Area | Inspected implementation | Required methodology |
|---|---|---|
| Tickets | `refit_ticket.py` uses filename identity and chains; `refit.py` also normalizes `changes/TICKET-*` | One conformed ticket model, persistent IDs, request relationships, revisions and lifecycle |
| Direct edits | `refit.py::_normalize_blueprint_drift` converts drift into tickets | Commit a new Core Specification version with active criteria carried forward (§7) |
| Acceptance | Empty baseline, current-tree observations, code digests, repair and regression sweeps exist | Separate verification state from `is_existing_behavior`; select the complete applicable set by Core Specification and applied versions (§§3–5) |
| Completion | `build_run.py` advances `applied_specs` for steps neither failed nor blocked; terminal criteria leave execution; `status --check` independently requires verified work | Preserve terminal states and bounded termination; advance passing/applied state under the explicit step verification contract (§5) |
| Build evidence | `build_lineage.py` records attempt commits, file deltas, spec hashes and results | Persistent Blueprint versions, passing baseline, element changes, individual traces and confidence (§8) |
| Specification evidence | `lineage.py` tracks imported source versions and consumption | Separate Specification Lineage for Core versions and integrated tickets (§7) |
| Conflict | Ticket text says later ticket governs; no criterion supersession mechanism found | Measured candidate filtering, incompatibility review, persistent SUPERSEDED state (§6) |
| Impact | Dependency traversal and database operation fingerprints exist | Per-criterion measured radius, Core rollups, catalog routing, general provider contracts (§§2,8) |

The September design decisions that all input paths produce tickets and direct edits become
ticket deltas conflict with §7. Their replacements must be recorded explicitly when implemented.
Existing source-lineage history and build-attempt receipts remain distinct from Specification
Lineage and the last passing baseline.

## Proposed engineering contracts

1. **Identity and ownership.** A functional authored Blueprint maps to one Core Specification;
   conformed tickets are also Blueprints. Stack, rules and compact context are not automatically
   Core Specifications. Use persistent IDs independent of paths. Preserve criterion IDs through
   integration; record revisions and code digests separately from identity.
2. **Order.** Store request ID, UTC timestamp and an explicit per-Core order, including order
   within a shared step. Detect concurrent allocation conflicts rather than silently changing
   precedence. Related tickets share a request ID; they impose no cross-Core chronology dependency.
   Specify revision ordering and equal-time tie handling in the first slice.
3. **Storage.** Retain Markdown authoring and the Manifest. Use versioned JSON/JSONL records for
   specification lineage, acceptance events, traces and per-build applied state. No graph database
   is needed. Derived catalog and status views must be reproducible from authoritative records.
4. **Lifecycle.** PROPOSED means criteria authored; READY_TO_BUILD means verified; BUILT is a
   per-Target-Build fact; LOGICAL_DELETE retains the integrated ticket, date and reason. Integration
   cannot erase the work still owed by a lagging Target Build. Ticket lifecycle, build execution
   status and criterion verification/supersession are separate state dimensions.
5. **Committed inputs.** Commit Blueprint and criterion revisions before planning consumes them.
   Store source commit IDs in a subsequent evidence record to avoid a self-referencing commit ID.
   Use idempotent operation IDs and recovery journals across source and application repositories.
6. **Applied state.** Each built copy has a stable build identity, last passing application commit
   and applied Blueprint versions. Treat a roll-in as equivalent to the prior Core plus integrated
   ticket versions; compare lineage closure to identify outstanding work. A direct semantic edit
   is new work. A roll-in alone must not replay already applied changes.
7. **Criteria.** Pretest only new/revised criteria against an empty acceptance environment and,
   where eligible, last passing software. Record existing behavior independently of verification.
   Post-test active Core criteria plus selected and previously built ticket criteria, deduplicated
   by persistent identity. Exclude future unselected changes and superseded criteria. Preserve
   the existing wider regression sweep as additional protection, subject to the same eligibility.
   UNFIXABLE remains terminal for an unchanged criterion revision and does not re-enter repair.
   Retain its evidence. Criterion termination is separate from step verdict and process completion.
8. **Failure recovery.** Preserve failed commits and evidence; restore passing software before
   repair and leave Applied Version unchanged. Use an isolated build worktree or equivalent
   recoverable workspace. Define treatment of untracked outputs, database state and external
   effects explicitly; Git restoration alone cannot restore those resources.
9. **Trace evidence.** Record each criterion independently, its revision, software commit,
   observed elements and interactions, and coverage limitations. The contract is language-neutral;
   Python is the first required implementation. Other languages use conforming adapters.
   Include application child processes and instrumented services in coverage design;
   tracing only the criterion wrapper is insufficient. Missing traces are unknown, not empty.
10. **Conflicts.** Candidates must be later, same-Core criteria with an intersection among the
    failed criterion's measured radius, candidate radius and current step's changed elements or
    file-write targets. Retain prior passing traces for deleted/unreachable elements. Send only
    filtered pairs to the configured CLI model; validate its structured result. Record the pair,
    evidence and reason before retiring the earlier criterion. Overlap alone never proves conflict.
    Ambiguous results remain unresolved failures. Re-evaluate remaining governing criteria before
    advancing the passing baseline. Define transactional handling of decisions from failed attempts.
11. **Attribution.** Record created/updated/deleted/uses with KNOWN for one-Blueprint build scope,
    POSSIBLE for shared scope, and HINT for unsupported model suggestions. Count Blueprints, not
    Manifest stories. Rollups are unions of active relationships; preserve historical evidence.
12. **Contracts.** Represent provider inputs/outputs in a canonical comparable form and record
    consumers explicitly. Schedule consumers when the consumed contract changes. Reuse database
    operation fingerprints where applicable; general services need an equivalent contract schema.

## Delivery sequence

Each slice includes deterministic tests, temporary-repository integration tests, command tests
where relevant, current design Behavior updates, user documentation and a local commit.

| Slice | Deliverable | Acceptance evidence |
|---|---|---|
| 1. Versioned inputs and unified tickets | Identity/schema contracts; catalog seed; one conformed ticket path; direct-edit versioning; committed source references | Requests split by Core; IDs survive rename; repeat invocation is idempotent; direct edits create versions rather than tickets; missing/unverified criteria cannot masquerade as ready |
| 2. Governing criteria and passing state | Append-only criterion events; separate existing-behavior flag; per-build Applied Version; complete applicable criteria selection; restore/recovery | Future tickets excluded; prior applicable criteria retained; failed steps do not advance state; interruption resumes consistently; two builds retain independent baselines |
| 3. Measured impact | Trace adapter boundary; first supported runtime; element delta extraction; interaction capture; confidence and rollups | Each criterion has an independent trace; multi-Blueprint attribution stays POSSIBLE; absent coverage is explicit; deleted elements and file-write targets are retained |
| 4. Conflict resolution | Deterministic candidate filter; versioned review prompt; validated decisions; SUPERSEDED ledger state | Blue-to-green replacement retires only the incompatible earlier criterion; unrelated regression stays failed; same-step chronology works; superseded criteria never enter repair or later execution |
| 5. Integration and version equivalence | Explicit ticket selection; deterministic chronological append; criterion transfer; logical deletion; Specification Lineage traversal | Roll-in preserves IDs/results/radii; current builds avoid duplicate work; lagging builds still receive integrated changes; failed consolidation cannot advance applied state |
| 6. Routing and contract propagation | Impact/catalog-assisted request routing; provider contract comparison; consumer scheduling; public CLI and skill alignment | Multi-Core requests retain related IDs; no-match request enters new-Core planning; contract changes schedule consumers; implementation-only changes avoid gratuitous dependency resets |

Suggested CLI ownership: `refit` conforms requests and detects source versions; an explicit
`refit integrate` operation selects tickets for roll-in; `plan` selects unapplied versions and
orders steps; `build` owns pretest, execution, traces, conflict handling and applied-state advancement.
Exact syntax, file formats and exit behavior are deliverables of slice 1. These are proposals.

## Directions confirmed by Ed — 2026-10-17

- This is a major rewrite of Refit and its planning, building, acceptance, lineage and foundation
  integration. Keep explicit processes and subroutines for each component.
- Provide a generic architecture for all languages. Python must work. Language and library
  differences belong in adapters, including persistence. This does not imply that every runtime
  adapter is already implemented or can be delivered without runtime-specific work.
- Preserve UNFIXABLE as terminal. The earlier recommendation to keep it blocking until repair
  or operator retirement is withdrawn. Criterion repair has a finite outcome.
- Language instructions belong in configurable Rigging language files with a common format and
  common questions. Retain available telemetry as extensible key/value observations. Non-Python
  persistence templates may be authored, but their untested status must remain explicit.

## Component architecture

The coordinator sequences typed operations and handles their results. Ticket parsing, trace
interpretation, persistence generation and conflict decisions live in separate components.
Existing command modules receive narrow integration calls rather than absorbing the rewrite.
Choose packaging in slice 1, with one module per cohesive responsibility.

| Component / proposed entry point | Input → output | Responsibility |
|---|---|---|
| Intake / `normalize_request` | Text and source → identified, timestamped request | Request identity and revision |
| Routing / `resolve_cores` | Request, catalog and impact → assignments or unresolved result | Ownership and new-Core handoff |
| Conformance / `conform_ticket` | One Core assignment → validated ticket and criteria | Ticket structure and model-output validation |
| Versioning / `record_version` | Committed source and prior version → version record | Direct edits and source identity |
| Selection / `select_unapplied` | Specification Lineage and Applied Version → required versions | Equivalence and outstanding work |
| Planning / `plan_steps` | Versions, chronology and contracts → steps | Dependencies, grouping and order |
| Verification / `verify_criteria` | New/revised criteria and baseline → verification events | Pretest, repair selection and terminal states |
| Eligibility / `select_governing` | Core, selected/prior work and states → criterion versions | Pure selection without execution |
| Building / `execute_step` | Committed inputs and baseline → candidate software commit | Existing CLI builder adapter |
| Execution / `execute_criterion` | Criterion, commit and runtime → result and raw evidence | Process lifecycle, timeout and correlation |
| Tracing / `normalize_trace` | Adapter evidence → normalized observations and coverage | Runtime evidence conversion |
| Impact / `compute_impact` | Observations and commit delta → radii and relationships | Set operations and confidence |
| Conflict filter / `select_conflicts` | Results, order, radii and changes → candidate pairs | Deterministic filtering |
| Conflict review / `review_conflicts` | Pairs and evidence → validated decisions or unresolved result | Configured CLI model invocation |
| State transitions / `apply_events` | Prior state and events → next state and permitted actions | Legal transitions and idempotence |
| Publication / `publish_step` | Verdict and durable evidence → new baseline or incomplete outcome | Applied Version and commit consistency |
| Recovery / `restore_baseline` | Journal and baseline → restored execution environment | Failed/interrupted attempt recovery |
| Integration / `integrate_tickets` | Selected tickets and Core → new Core and lineage edges | Ordered append, criterion transfer and logical deletion |
| Catalog / `project_catalog` | Versions, contracts and impact → routing catalog | Reproducible query view |

Keep model calls, filesystem/Git writes and subprocess execution behind separate adapters.
Selection, ordering, eligibility, filtering and state reduction are deterministic functions.
Components exchange versioned records; designated writers own artifact mutation. Avoid a generic
framework that hides these domain operations.

## Language-neutral adapter contract

Use a versioned process protocol with JSON requests and JSON/JSONL results. An adapter can be
implemented in any runnable language; the Drydock coordinator can remain Python. Configuration
selects commands and capabilities. Core logic does not infer capabilities from a language name.
Execution, tracing, source mapping and persistence are separate capabilities; compose adapters
instead of requiring one plugin to implement everything.

- **Lifecycle:** describe capabilities, prepare, execute one criterion, collect evidence and
  clean up. Requests identify run, criterion, revision, software commit, working directory,
  timeout and resources. Responses separate execution verdict from measurement status.
- **Evidence:** element identity, source location, operation, interaction target, criterion
  correlation, runtime/process identity, coverage dimensions and raw evidence references.
  Report unsupported, partial and complete measurement explicitly, with reasons.
- **Measurement:** source coverage/runtime probes identify exercised elements; boundary
  instrumentation observes file/database/network interactions. Correlate child processes and
  services to the criterion run. OS observations can supplement evidence but do not establish
  arbitrary function coverage. Missing coverage cannot prove absence of impact.
- **Capability checks:** preflight validates the selected stack's actual capabilities. Ordinary
  execution may work with reduced measurement; automated conflict resolution cannot claim
  evidence unavailable from the adapter. Report the limitation and retain unresolved failures
  for bounded recovery.
- **Conformance:** shared fixtures test schemas, correlation, child-process evidence, unsupported
  dimensions, timeout, cleanup and recovery. A non-Python fixture adapter proves the protocol is
  independent of Python; it does not establish full production coverage for that language.

OpenTelemetry is a candidate for service correlation and interaction transport, not an assumed
source of complete code coverage. Its language implementations vary. Python coverage tools also
need explicit subprocess handling. Select tools after capability experiments; this plan adds no
dependencies. References: [OpenTelemetry languages](https://opentelemetry.io/docs/languages/),
[OpenTelemetry traces](https://opentelemetry.io/docs/concepts/signals/traces/), and
[Coverage.py subprocesses](https://coverage.readthedocs.io/en/7.14.1/subprocess.html).

## Persistence across languages

Define common schema, operation IDs, typed inputs/outputs, nullability, constraints, transaction
boundaries, errors, migrations and fixture lifecycle. Each language/database adapter implements
those semantics using its native driver. Existing Python persistence is the first implementation.

Run the same contract fixtures against each implementation, including rollback, constraint errors
and type conversion. Generated bindings may differ; observable semantics must agree. Diagnose
unsupported semantics during stack validation. Database access through a shared service can be
an optional architecture, but is not required for every Target. The JSON process protocol controls
build/test operations; it does not require application database calls to become subprocess calls.

## Rigging ownership and common language format

`Rigging/stack/python.md` and `Rigging/stack/go.md` already publish a `Foundation Contract`.
Extend that boundary. A selected language file is the authoritative entry point for its language
instructions and adapter references. Shared contracts are referenced rather than copied into
every language file. This is proposed structure, not a claim that the current parser supports it.

| Location | Owns |
|---|---|
| `Rigging/stack/<language>.md` | Language conventions, structured capability answers and binding references |
| Proposed `Rigging/contracts/language.schema.json` | Common questions, required keys, types and schema version |
| `Rigging/stack/persistence.md` | Shared persistence semantics and encapsulation invariant |
| Proposed `Rigging/contracts/measurement.schema.json` | Common evidence envelope and normalized observations |
| Shipped runtime resources/templates | Executable adapters and language/database bindings referenced by Rigging |
| `TECHNOLOGY_STACK.md` | Target selection of language/platform files and explicit configuration |
| `src/drydock/` | Contract validation, adapter dispatch, evidence normalization and methodology |
| `design/` | Planned boundaries, state machines, decisions and implementation sequence |

Recommended format: one versioned JSON block inside `## Foundation Contract`, with explanatory
language guidance elsewhere in the same Markdown file. It is the single machine-readable
declaration; avoid maintaining duplicate bullet and JSON values. Preserve the entire contract
verbatim during compaction. The schema is common across languages and validated before planning.

Each language file answers these questions explicitly:

| Group | Required questions |
|---|---|
| Identity | Which language, contract version, runtime/toolchain versions and operating systems? |
| Layout | Where are source, tests, dependencies, generated code and executable entry points? |
| Environment | How are dependencies installed/locked and the environment prepared and checked? |
| Build | How is software compiled or prepared; what artifacts and failures result? |
| Acceptance | How is one criterion rendered and executed, and how is the full suite executed? |
| Lifecycle | How are setup, teardown, timeout, cancellation and child processes handled? |
| Measurement | Which adapter runs; what elements/interactions can it observe; how are services and child processes correlated? |
| Source mapping | How do observations resolve to files/functions/sections at the recorded commit? |
| Persistence | Which bindings implement the shared contract for the selected engines; where are templates, generators and fixtures? |
| Verification | Which conformance tests were run, against which adapter/toolchain versions, and where is the evidence? |
| Limitations | Which capabilities are unavailable, partial or untested, and what happens when they are requested? |

Store executable commands as argument vectors with defined substitutions; distinguish them from
instructional prose. References resolve through packaged/source resource resolution. Target
overrides use the same schema and are validated against the selected language/platform combination.
Record the resolved contract and its digest in build evidence. Do not invent missing answers.

Represent capability availability separately from validation: a template can exist while its
conformance remains untested. Missing measurement limits conclusions; missing required execution
or persistence capability prevents that operation. An untested template is never labelled verified.

Current implementation gaps: `rigging_contract.py` retains only a small fixed set of fields and
contains Python-specific import/fixture interpretation. `database_emit.py` copies `db.py`,
`sqlite.py` and `postgres.py`, and emits Python modules. `persistence.md` mixes its shared invariant
with Python binding details. Separate those details into the Python binding during implementation;
retain shared behavior and references in the common contract. Go templates can be drafted and
schema-checked without claiming execution or semantic conformance until they are tested.

## Telemetry as extensible observations

Interpret the proposed NoSQL approach as a document/key-value evidence model. Start with
append-only JSONL and derived indexes; a database service is not required. Each event has a small
stable envelope and an extensible `attributes` object containing the observations available.
This evidence store is separate from the Target application's persistence implementation.

Proposed envelope: schema version, event ID, run ID, criterion ID/revision, software commit,
producer/version, event kind and timestamp. Producers may add namespaced attributes without
requiring a common column for every runtime observation. Preserve raw evidence and provenance.
Example observation attributes might include `code.file`, `code.function`, `file.target`,
`file.operation`, `network.peer` or `database.operation`; none is universal or always available.

Each run also records its measurement coverage and errors, including when it emits no observations.
Normalize recognized attributes for impact queries while retaining unknown attributes. Missing
keys mean unobserved/unknown, not false, zero, or proof that no interaction occurred. Keep observed
impact as a lower bound when coverage is partial. Use the evidence available for routing and
conflict candidates; an absence of overlap under incomplete measurement cannot establish safety.
Preserve unresolved failures within the existing bounded state machine.

This permits incremental instrumentation: adding a producer or attribute enriches evidence without
rewriting the workflow or discarding earlier observations. It does not require OpenTelemetry as
the storage engine or as the only producer.

## Criterion and process termination

`acceptance_status.py` makes UNFIXABLE terminal while the criterion code digest is unchanged.
An edited revision can be reclassified. `status.py::completion_check` excludes UNFIXABLE from
outstanding disputed repair while separately requiring executable Manifest work to be verified.
An unfixable criterion does not itself prove a story or make a build pass.

`drydock_build_loop.sh` bounds attempts with `DRYDOCK_RUNNER_MAX_BUILDS` (default 5). It exits on
completion and stops unsuccessfully if diagnosis fails, work remains stalled, or the bound is
exhausted. Preserve these finite exits. SUPERSEDED is a separate terminal reason for an incompatible
earlier requirement; it is not failed criterion repair.

Specify and test transition tables for criteria, tickets, steps and the outer process separately.
Terminal criterion results remain visible in the ledger and final reports.

## Remaining design work

- Finalize component interfaces, runtime capability matrix, adapter conformance fixtures,
  persistence contracts and state-transition tables before dependent implementation.
- Finalize Core eligibility for shared artifacts such as `DATABASE.md`, contract schemas, stable
  element IDs across renames, criterion revision chronology and mixed direct-edit/ticket ordering.
- Define initial-build baseline before any passing commit exists, multi-build storage and selection,
  recovery of external test state, and publication of conflict decisions after an incomplete step.
- Define ticket revision versus new ticket, integration of unbuilt tickets, and the user selection
  path when a modified Core is requested for build. Preserve semantic identity during optional
  model consolidation; implement deterministic append first.
- Resolve the existing recorded Manifest optimizer failure before relying on its grouping behavior:
  `tests/test_manifest_edit.py::test_computed_manifest_normalization_uses_shared_build_block_optimizer`.
  Its current failure has not been reproduced in this planning session.
- Prepare exact master-specification block edits for Ed's individual approval under AGENTS.md.
  Design divergence remains explicit until those edits are approved.

## Verification and completion

Use fake CLI runners for model-assisted tests and temporary repositories for build/version tests.
Inspect test reach before execution: no test may invoke `drydock uat` or reach published `uat/`.
Run focused unit/CLI/integration checks per slice, lint, and the permitted regression suite after
reviewing its reach. Package verification is required when changing shipped prompts/resources or
launch behavior. Ed alone performs UAT.

The methodology is complete only when a request can be routed, conformed, pretested, built,
traced, conflict-reviewed and integrated while preserving per-build applied versions and audit
history. Shipping ticket syntax alone does not meet that completion criterion.
