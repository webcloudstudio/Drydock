# MEMORY: Native Spec Kit Blueprints

| Field | Value |
|---|---|
| Version | 2026-11-03 V2 |
| Description | Reviewable design for building and evolving Spec Kit specifications directly through Drydock. |
| Modules | `import_speckit.py`, `planning_session.py`, `plan_graph.py`, `build.py`, `build_run.py`, `acceptance*.py`, `database_contract.py`, `refit*.py`, `source_refit.py` |
| Status | Revised implementation plan and builder positioning; native support is not implemented or proved. |
| Pending spec | 5 approved decision sections; master specification unchanged |
| Pending impl | 5 unimplemented decision sections |

## Intent

Build and evolve software directly from Spec Kit specifications while preserving their authored
contracts. Position Drydock as the builder Spec Kit users choose for measured completion,
dependency-aware execution, recoverable delivery and controlled evolution. Users retain their
specification workflow and gain Drydock's execution and evidence workflow. The Manifest remains
the sole executable task list. Success requires demonstrated product outcomes and low adoption
friction within a declared compatibility scope.

## Guardrails

- `2026-11-03` · Ed requires the Manifest to remain the transparently integrated task list.
  A competing active task list would make completion and dependency authority ambiguous.
- `2026-11-03` · Ed requires Spec Kit acceptance criteria in addition to Drydock-generated
  criteria. Replacing supplied criteria would discard acceptance intent and defeat completeness.
- `2026-11-03` · Ed rejects copying Spec Kit feature specifications into separately maintained
  `FEATURE-*.md` files. Duplicate specifications would create reconciliation work and drift.
- `2026-11-03` · This closeout changes design documentation only. It does not authorize master
  specification edits, UAT execution or changes to published UAT evidence. Live compatibility
  remains unproved.

## Details

### Current contract

The current implementation imports Spec Kit sources and translates them into Drydock documents.
Native Spec Kit Blueprints, additive acceptance companions and continuous reconciliation are
proposed here; they are not current behavior.

Evidence inspected during this discussion:

- `src/drydock/import_speckit.py`: explicit Spec Kit import copies `.specify/` and `specs/`
  inputs into `blueprint/sources/`. It flattens the `.specify/` prefix. Its discovery data class
  describes spec, plan, research, data model, contracts and quickstart, but not tasks; the copy
  loop nevertheless copies tasks and other files within those trees.
- `src/drydock/planning_session.py`: detects imported Spec Kit content and selects
  `plan_create_speckit`. The special path still accepts a model-authored Manifest, unlike the
  native staged topology computation. Replan/overwrite mode selection also requires review.
- `prompts/plan_create_speckit.md`: describes translation into feature, architecture and database
  documents, plus `MANIFEST.md` and `CONVERSION_REPORT.md`. Its description of original paths
  does not match the importer's flattened `.specify/` layout.
- `tests/test_import_speckit.py` and Spec Kit cases in `tests/test_planning_session.py`: cover
  import mechanics, prompt selection and legacy Manifest output handling. These are not proof
  that representative Spec Kit specifications produce correct delivered applications.
- `src/drydock/plan_graph.py`: validates declared dependencies, cycles, phase agreement and
  represented provider/consumer paths; computes ordering and dependency-frontier groups.
- `design/commands/build.md` and `design/commands/refit.md`: govern existing execution,
  acceptance authority, revisions, evidence and passing publication. Reuse their owners.

### Value and market intent

The intended audience is Spec Kit users who have invested in specifications and technical plans
and want a dependable path from those artifacts to working, maintainable software. The product
positioning is **a better builder for your Spec Kit specifications**. This is a development and
marketing objective; superiority is not established by the current implementation.

Candidate message after proof: **Keep your Spec Kit specifications. Build, verify and evolve the
application with Drydock.** Demonstrate the existing project entering Drydock without rewriting
its feature specifications, reaching measured completion, recovering from interruption, and
implementing a later specification change with regression evidence.

| User value | Planned capability | Evidence needed to market it |
|---|---|---|
| Preserve the investment in specifications | Original documents remain authoritative; no duplicate authored features | Trace original requirements through a delivered application |
| Know what is complete | Supplied scenarios plus additional acceptance, explicit uncovered obligations | Independent outcome checks and inspectable coverage/results |
| Reduce execution supervision | Dependency ordering, bounded repair and resumable execution | Record interventions and successful recovery on representative builds |
| Change the application with confidence | Revision-aware Refit, affected-work scheduling and regression checks | Deliver a source change while preserving unrelated passing behavior |
| Understand failures | Source/task/criterion provenance and retained execution evidence | Diagnose a deliberately failing requirement from the recorded evidence |

The adoption demonstration should use a recognizable Spec Kit project, ordinary Drydock commands,
and a short path from import to observable application behavior. Publish the supported input
maturity, stacks, upstream baseline and limitations beside the demonstration. Do not require users
to learn internal Core or acceptance schemas to start a supported build.

Compare delivery outcomes, not feature counts. For any comparative claim, use the same source
revision, explicit workflow/provider/model versions, equivalent resource budgets and an independent
acceptance oracle. Report completion, regressions, operator interventions, elapsed time and actual
usage/cost where available, including failures and run counts. A single successful demonstration
supports a capability claim, not a general reliability or cost advantage. No live comparison or
metered execution is authorized by this plan.

### Recommended adapter contracts

These defaults incorporate the 2026-11-03 review at Ed's request. They guide implementation;
they do not claim current behavior or authorize master specification edits.

1. **Admission and ownership.** Identify Spec Kit through explicit format metadata and validated
   layout; retain upstream extensions. Select feature directories explicitly and include their
   required governing/supporting artifacts. Never infer active scope from directory numbering.
   Reject mixed native/Spec Kit ownership in the first release with an actionable diagnostic.
   External originals remain user-owned. Import preserves paths and bytes in immutable,
   content-addressed Target snapshots, including `.specify/`; Build reads a pinned snapshot.
   Templates, scripts, hooks and agent instructions are not executable product requirements.
2. **Identity and graph.** Assign stable internal feature, source-task and execution-task IDs.
   Upstream paths/labels are provenance, not global identity. One feature can own many execution
   tasks. Each task has one execution owner and explicit references to relevant feature obligations;
   foundation and integration work receive their own execution identities with cross-feature
   references. Replace graph file-cardinality assumptions with task-ownership checks, retaining
   cycle, provider/consumer and phase validation. Do not manufacture duplicate authored features
   to satisfy the existing graph (`plan_graph.py:220–250`).
3. **Derived representation.** Store a versioned machine-owned adapter index containing snapshot
   digest, feature/artifact identities, source locations/digests, obligation IDs, upstream task
   mappings, execution bindings and provenance. Use structured JSON for the index and acceptance
   metadata with existing executable proof formats. These are derived contracts, not another
   authored specification or executable task list. The Manifest alone stores execution state.
   Exact paths/schema are implementation deliverables validated before first persistence.
4. **Acceptance and coverage.** Use one shared resolver for task-to-criterion bindings in Plan,
   Build, score, status and regression sweeps; replace direct `implements`-file discovery for
   adapted inputs (`acceptance.py:2580–2622`). Criterion IDs survive task regrouping; revisions
   change with proof or intent. Record source obligations separately from their executable
   realizations and additional checks. Every task has runnable acceptance; every source obligation
   has an automated, explicit-review, unresolved or unsupported disposition. Required unresolved
   or unsupported obligations block build readiness. Required review obligations block a complete
   delivery claim until recorded evidence satisfies them; automatic checks never imply review.
   Generated checks may refine measurement but may not invent product requirements.
5. **Conflicts and supplemental facts.** Contradictory source requirements, plans, tasks or
   governing constraints stop affected work with citations. No silent artifact precedence resolves
   a semantic conflict. Durable missing product decisions return to authored sources; implementation
   sequencing belongs in Manifest instructions; proof details belong in acceptance artifacts.
   A refreshed source snapshot is required after user resolution.
6. **Revision lifecycle.** Capture immutable inputs, validate a proposed plan, execute its candidate,
   then advance accepted source bindings only with existing passing publication. Track accepted
   revisions per published Core/work binding; a Target-wide accepted snapshot advances only when
   all required affected work has published. Failed planning/build leaves prior accepted bindings
   and evidence intact. Publication journals couple source, criterion and product revisions and
   recover interrupted promotion idempotently. Explicit Refit intake compares against accepted
   bindings; Build detects changed inputs and refuses silent refresh. Unchanged retries reuse
   existing proposals/tickets. Match renumbered tasks only through unambiguous recorded identity
   evidence; ambiguous matching stops intake. Deletion does not authorize product removal.
7. **Initial scope.** Start with explicitly selected planned features (`spec.md` plus `plan.md`),
   optional `tasks.md`, one pinned upstream template commit, Python CLI applications and no
   database or existing application code. The next slice adds Python/SQLite using existing owners.
   Spec-only input, mixed formats, other stacks and existing applications receive explicit
   unsupported outcomes until separately proved. Never write upstream task checkboxes; imported
   completion claims do not satisfy acceptance. Choose the actual upstream commit during fixture
   preparation and publish its hash with the compatibility matrix.

### Review disposition

The revised contracts address ownership, acceptance selection, obligation coverage and baseline
transitions at design level. The delivery sequence below replaces the former dependent layers
with complete capability increments. Runtime proof remains outstanding; local inspection alone
establishes neither compatibility nor model convergence.

### Upstream facts and compatibility boundary

Official sources inspected on 2026-11-03, from upstream `main`, not a pinned compatibility release:

- [Specification template](https://github.com/github/spec-kit/blob/main/templates/spec-template.md):
  Markdown user stories, Given/When/Then acceptance scenarios, functional requirements,
  measurable outcomes, entities and assumptions.
- [Plan template](https://github.com/github/spec-kit/blob/main/templates/plan-template.md):
  technical context and structure; supporting research, data model and interface artifacts.
- [Tasks command](https://github.com/github/spec-kit/blob/main/templates/commands/tasks.md):
  derives story-organized work and dependency ordering after specification and technical design;
  test task generation is optional unless requested. Its dependency graph guides implementation;
  this is not a graph that drives initial specification creation.
- [Converge command](https://github.com/github/spec-kit/blob/main/templates/commands/converge.md):
  reviews implementation against documented intent and appends corrective tasks; it does not
  rewrite specifications or establish historical change tracking.
- [Evolving specifications](https://github.com/github/spec-kit/blob/main/docs/guides/evolving-specs.md):
  documents historical, living and reconciled artifact conventions. No single convention is
  mandatory, and core does not automatically reconcile every artifact.

Principal documents use `.md`; supporting contracts may use other formats. The current upstream
workflow can select feature directories independently of Git branches. Compatibility must not
assume that all directories are active, all requirements coexist, or numbering encodes dependency.

### Specification difference

The proposed native-input and Refit contracts are not established by the current translation
implementation. Their exact differences from the master specification require a block-level
review before implementation documentation is applied. No master specification block is changed
or approved for editing by this discussion.

## Decisions

### 1. Original Spec Kit files are native Blueprint inputs
`2026-11-03` · `spec:approved` · `impl:unimplemented`

Ed selected direct use of Spec Kit files instead of converting each feature into a duplicate
`FEATURE-*.md`. Keep a stable 1:1 feature identity tied to its original specification, while
allowing many Manifest tasks and multiple supporting files for that feature.

Build receives relevant original documents directly. An adapter supplies the structured identity,
relationships and bindings that Drydock currently obtains from its typed documents. Direct
injection does not remove the need for admission checks and structured execution contracts.

The revised recommended adapter contracts select layout/format identification, preserved-layout
snapshots and machine-owned metadata; upstream file extensions remain unchanged.

### 2. Manifest owns task execution and dependencies
`2026-11-03` · `spec:approved` · `impl:unimplemented`

The Manifest is the sole executable task list and build-state authority. Spec Kit requirements
and design remain authored inputs; the Manifest records Drydock's work to implement them.
This authority does not allow the Manifest to silently override source intent.

When `tasks.md` exists, its required work, explicit prerequisites and constraints contribute to
the Manifest. Drydock structures execution through its own dependency graph and build grouping.
Mappings must explain how upstream work was represented when split or grouped. A source task
does not require one model call, and a feature does not require one task.

Missing build information must be tracked against the affected Manifest work. The recommended adapter contracts distinguish
execution instructions from durable source requirements.
Neither missing information nor an imported completion claim establishes measured completion.

### 3. Preserve supplied acceptance and add Drydock completeness
`2026-11-03` · `spec:approved` · `impl:unimplemented`

Every executable Manifest task requires usable acceptance criteria. Preserve Spec Kit acceptance
intent and form additional Drydock criteria; these are additive obligations, not alternatives.

Preparation must assess source coverage, task completion, boundaries, errors, dependency
interactions and integration. Foundation and integration tasks require criteria even if no
upstream user scenario names them. Criteria must bind to the task and their source intent.

Written scenarios require executable realization where feasible. Source scenarios and their
generated realizations need provenance without claiming they are independent evidence merely
because they occupy different records. Generated criteria provide measurement and repair signal;
existing independent-verification authority remains governed by Build.

Insufficient intent must be surfaced for resolution, not replaced by invented product behavior.
The recommended adapter contracts define storage, identity, binding and readiness boundaries;
concrete versioned schemas and resolver interfaces remain implementation deliverables.

### 4. Database integration is a first-class adapter responsibility
`2026-11-03` · `spec:approved` · `impl:unimplemented`

Spec Kit data models and contracts must connect to Drydock's persistence and acceptance machinery.
Passing data-model prose to the builder alone does not establish the contract required by the
existing database generator and harness.

The adapter must identify declared language and storage choices, entities, fields, relationships,
constraints and represented operations; preserve authored constraints; and expose absent decisions
needed for execution. Reuse existing stack and database owners wherever their contracts apply.

The initial database slice targets Python/SQLite and excludes existing application schemas.
The normalized representation must satisfy existing database-owner interfaces. Database lifecycle, managed-store ownership and publication retain
their existing contracts unless Ed explicitly approves a change.

### 5. Refit reconciles changes across the Spec Kit tree
`2026-11-03` · `spec:approved` · `impl:unimplemented`

The integration is ongoing, rather than a one-way conversion. Refit accepts Spec Kit changes as
source inputs, reviews the relevant tree against an accepted revision and reconciles affected
work through our Manifest. It must consider specifications, plans, tasks, data models, contracts
and governing constraints rather than watching only `spec.md`.

Changed task descriptions or dependencies can matter even when requirements are unchanged.
Checkbox edits alone do not establish implementation or verification. Removed files or tasks
need interpretation against current intent and delivered behavior; disappearance is not automatic
authorization to delete product behavior.

Reuse existing Core/revision, criterion history, dependency impact, candidate and publication
owners. The recommended revision lifecycle requires per-binding accepted revisions; source-to-Core
mapping and integrated-ticket behavior require implementation proof.
Repeated unchanged intake must not duplicate work or erase evidence. Explicit intake and pinned-input checks govern
refresh and concurrent edits as specified in the recommended contracts.

## Questions

- None. Recommended defaults above allow implementation planning without additional product
  decisions. Unsupported scope is explicit; expansion requires its own design and proof.

## Actions

- `2026-11-03` · Implement the recommended adapter contracts and delivery slices below.
  Evidence: the current graph ownership and acceptance-loading constraints cited in Details.
  Closure: versioned schemas, matching offline tests, operator documentation and measured
  acceptance for each advertised capability.
- `2026-11-03` · Pin an upstream template commit and prepare representative private fixtures.
  Closure: compatibility matrix and reproducible source hashes outside published `uat/`.
- `2026-11-03` · Review affected master specification blocks before implementation documentation
  changes. Closure: individual block approvals and authorized edits, or explicit deferral.
- `2026-11-03` · Prove the builder value proposition after implementation. Closure: an Ed-owned
  live demonstration and evidence for any comparative claim under the Value and market intent
  protocol. Native support and superiority remain unproved.

## Working Notes

### Implementation sequence

Each slice includes command memories, README, changelog and applicable offline verification.
No slice advertises support outside its demonstrated scope. Existing command syntax is reused;
any new selection or revision flags require CLI contracts and help/exit-code tests.

1. **First complete build.** Pin the upstream baseline and implement admission, immutable capture,
   adapter identity/schema, graph integration, obligation coverage, acceptance bindings and original
   context injection together for one planned Python CLI feature without a database. Exercise
   two execution tasks sharing that feature. Deliver import → Plan → Build → score/status through
   existing commands, including bounded failure and resume, without duplicate feature documents.
   Exit gate: temporary-directory integration with fake agents and real acceptance execution;
   original bytes trace to task/proof/results; native Drydock regression tests still pass.
2. **Multiple features and supplied tasks.** Add optional upstream tasks, explicit prerequisites,
   split/group mappings, local-ID collisions, foundation work and cross-feature integration.
   Cover Plan continuation, replan and overwrite against pinned revisions. Remove the old Spec Kit
   Manifest carrier when replacement behavior passes. Exit gate: multiple features with shared
   prerequisites, separate task criteria, complete obligation coverage and graph failure cases.
3. **Database delivery.** Normalize represented Python/SQLite models and operations into existing
   stack/database contracts. Keep authored constraints and reject absent schema decisions before
   execution. Exit gate: actual provisioning, constraints, acceptance isolation and passing
   publication through existing resource owners. Broader engines/languages remain unsupported.
4. **Source-driven evolution.** Implement explicit Refit intake, accepted-binding comparisons,
   changed-work/dependency impact, criterion history and recoverable publication. Cover spec,
   plan, task, contract and governing-constraint changes; preserve unrelated passing state.
   Exit gate: a built fixture changes through its source tree and rebuilds; unchanged retries,
   renumbering ambiguity, withdrawal, failure and interrupted publication preserve valid evidence.
5. **Marketable demonstration.** Prepare the adoption walkthrough and compatibility matrix from
   the completed slices. Propose representative live builds and a source-change/recovery demo
   for Ed to execute. Publish only proved capability claims; stronger comparative positioning
   requires the comparison protocol above. This plan authorizes neither UAT execution nor edits
   to published evidence.

### Verification cases that discriminate correctness

- Original source bytes/paths remain traceable; no duplicate authored feature specification is
  needed; two features with the same local `FR-001` or `T001` do not collide.
- Planned input without tasks produces a Manifest; supplied tasks preserve obligations and
  dependencies; unsupported or conflicting inputs fail before Build rather than guessing success.
- Every task has runnable acceptance; provided scenarios survive alongside added boundary,
  failure and integration checks; added checks do not introduce unauthorized requirements.
- Cycles, missing providers and phase conflicts use existing graph checks; independent work can
  be grouped while genuine prerequisites remain delivery barriers.
- Database inputs exercise actual supported field/relationship/operation semantics and lifecycle
  ownership, not merely successful text extraction.
- Checked upstream tasks do not skip measurement; task-only changes are evaluated; formatting-only
  changes, renumbering and semantic changes follow the selected revision policy without loss.
- Refit preserves unaffected state, schedules affected consumers, handles withdrawn intent
  explicitly and is idempotent for unchanged input. Interrupted planning/build/publication keeps
  source revision and evidence aligned; concurrent edits cannot silently mix input versions.
- Native Drydock input still works through the same execution/acceptance owners. Installed
  resources are checked if adapter prompts, guidance or packaged files change.
- Offline unit/CLI/integration tests use fake agent execution and temporary inputs outside
  published `uat/`. Live model convergence and independent product correctness require separate
  evidence; this documentation closeout performs neither.

### Resource owners and material uncertainties

Import/source lineage owns captured inputs; the Spec Kit adapter identifies roles and references;
Plan owns work derivation and graph admission; Manifest owns executable state; existing acceptance
owners own grading and evidence; stack/database owners own generated contracts and lifecycle;
Refit owns revisions and reconciliation; Build owns execution, repair and publication.

The major uncertainty is semantic preservation across a flexible, unpinned upstream format.
Arbitrary customized templates cannot be promised compatible merely because files use Markdown.
The adapter must distinguish proved structural support from model judgment and unresolved intent.

### Candidate claim after proof

"Drydock builds and evolves applications directly from Spec Kit specifications, preserving their
acceptance criteria and adding task-level acceptance, completeness checks and controlled execution."

The existing prototype does not yet justify this claim. Initial claims must name the supported
input/stack scope and distinguish measured implementation from independent verification.
