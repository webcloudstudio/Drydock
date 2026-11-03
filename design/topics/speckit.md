# MEMORY: Native Spec Kit Blueprints

| Field | Value |
|---|---|
| Version | 2026-11-03 V1 |
| Description | Reviewable design for building and evolving Spec Kit specifications directly through Drydock. |
| Modules | `import_speckit.py`, `planning_session.py`, `plan_graph.py`, `build.py`, `build_run.py`, `acceptance*.py`, `database_contract.py`, `refit*.py`, `source_refit.py` |
| Status | Discussion closed; proposed implementation sequence awaits review; native support is not implemented or proved. |
| Pending spec | 5 approved decision sections; master specification unchanged |
| Pending impl | 5 unimplemented decision sections |

## Intent

Proposed intent for review: build and evolve software directly from Spec Kit specifications,
preserving their authored contracts and adding Drydock's task-level acceptance, completeness
assessment, dependency management, execution, recovery and evidence. The Manifest is the sole
executable task list. A later implementation plan derives from the decisions and unresolved
questions below; this document does not claim implementation or compatibility certification.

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

### Review findings — 2026-11-03

Static review supports the direction but does not establish implementation readiness. Approved
decisions remain unchanged. Findings below are recommendations, not newly approved contracts.

- **P1 — Feature/task ownership must be resolved first.** Decision 1 permits multiple Manifest
  tasks per original specification. `plan_graph.py:220–250` requires exactly one specification
  per story and one owning story per specification. Define feature identity separately from
  execution ownership, including foundation and cross-feature integration tasks. Prove two
  tasks for one original feature and an integration task spanning two features without duplicate
  authored specifications or weakened dependency checks.
- **P1 — Acceptance bindings are an execution interface, not just a storage choice.**
  `acceptance.py:2580–2622` loads criteria from each story's `implements` files and deduplicates by
  source/check ID. Define task-to-criterion selection and feature-wide obligations before planning
  emits executable work. Prove two tasks sharing a feature receive only their assigned checks,
  all source obligations remain covered, and score/regression sweeps use the same bindings.
- **P1 — Increments 2–5 are dependent layers, not independently buildable slices.** Increment 2
  promises buildable work before acceptance binding and Build integration exist. Deliver one
  narrow admitted feature through Plan, acceptance, Build and status first; extend to database
  support and Refit afterward. Choose the admitted input/stack scope before implementation.
- **P2 — Define obligation coverage and conflict handling.** The plan preserves scenarios but
  lacks an explicit disposition for requirements or outcomes that cannot be automated. Task-level
  runnable checks alone do not prove all supplied obligations are represented. Recommend a
  source-obligation coverage map with automated, explicit review, unresolved and unsupported
  dispositions; unresolved required obligations must prevent a completeness claim. Define how
  contradictory spec, plan, tasks and governing constraints stop admission for resolution.
- **P2 — Reconciliation needs a baseline state transition contract.** Distinguish captured,
  proposed and accepted source revisions and define when each advances. Prove failed planning,
  failed candidate execution, interrupted publication and repeated intake retain the last accepted
  revision and evidence. A content hash alone does not decide semantic identity after renumbering.

This review inspected local contracts and implementation only; it did not refresh upstream facts,
execute tests or establish compatibility. Existing Questions already capture the user decisions
needed to settle source ownership, selection, support scope and reconciliation triggers.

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

Supported file formats, source location and metadata storage remain design choices. Ed raised
changing native Blueprint extensions if necessary; the assistant recommended layout/format
identification instead. That recommendation has not been ratified.

### 2. Manifest owns task execution and dependencies
`2026-11-03` · `spec:approved` · `impl:unimplemented`

The Manifest is the sole executable task list and build-state authority. Spec Kit requirements
and design remain authored inputs; the Manifest records Drydock's work to implement them.
This authority does not allow the Manifest to silently override source intent.

When `tasks.md` exists, its required work, explicit prerequisites and constraints contribute to
the Manifest. Drydock structures execution through its own dependency graph and build grouping.
Mappings must explain how upstream work was represented when split or grouped. A source task
does not require one model call, and a feature does not require one task.

Missing build information must be tracked against the affected Manifest work. The boundary between
executable supplemental instructions and durable supplemental requirements remains to be decided.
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
Acceptance storage, stable identity, revisioning and readiness enforcement require implementation
design. Companion acceptance artifacts are a proposal, not a selected file format.

### 4. Database integration is a first-class adapter responsibility
`2026-11-03` · `spec:approved` · `impl:unimplemented`

Spec Kit data models and contracts must connect to Drydock's persistence and acceptance machinery.
Passing data-model prose to the builder alone does not establish the contract required by the
existing database generator and harness.

The adapter must identify declared language and storage choices, entities, fields, relationships,
constraints and represented operations; preserve authored constraints; and expose absent decisions
needed for execution. Reuse existing stack and database owners wherever their contracts apply.

The concrete normalized representation, supported engines/languages and handling of existing
schemas remain unresolved. Database lifecycle, managed-store ownership and publication retain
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
owners. Exact source-to-Core mapping and effects on integrated tickets need design and proof.
Repeated unchanged intake must not duplicate work or erase evidence. Refresh/scan timing and
concurrent edit handling remain open.

## Questions

- `2026-11-03` · Format identity: Ed raised extension separation; the assistant proposed layout
  plus explicit format metadata. Decide how native and Spec Kit Blueprints are identified,
  including mixed trees. Closes with one admitted-format contract and corresponding cases.
- `2026-11-03` · Source location: use original external files, a preserved-layout Target snapshot,
  or an in-Target authoring tree? Decide edit/refresh ownership and how a build pins stable input
  bytes. Closes with a source revision and concurrency contract.
- `2026-11-03` · Supplemental information: which missing facts belong in Manifest instructions,
  acceptance companions or authored source changes? Closes with ownership rules that prevent
  a second competing requirements document.
- `2026-11-03` · Feature scope: import selected features, all active features or an explicit
  project manifest? Decide how prior feature history and superseded requirements are recognized.
  Closes with deterministic selection and ambiguous-history behavior.
- `2026-11-03` · Task synchronization: does Drydock ever update upstream task checkboxes, and
  how are regenerated/renumbered upstream tasks matched? Current agreement establishes only
  Manifest execution authority. Closes with a stable mapping and write-ownership contract.
- `2026-11-03` · Acceptance storage: select the companion representation and how it attaches to
  existing criterion identity, execution and evidence. Closes with a schema and lifecycle contract.
- `2026-11-03` · Support scope: select initial Spec Kit baseline, input maturity (spec only,
  planned, tasked), stack/database combinations and treatment of existing application code.
  Closes with a published compatibility matrix; no language or engine is presumed supported.
- `2026-11-03` · Reconciliation trigger: explicit Refit scan, automatic change detection or both?
  Closes with a defined intake boundary and behavior for edits during Build.

## Actions

- `2026-11-03` · Resolve the review findings in Details before implementation: feature/task
  ownership, acceptance selection, a complete first vertical slice, obligation coverage and
  reconciliation baseline transitions. Evidence: `plan_graph.py:220–250`,
  `acceptance.py:2580–2622` and proposed increments 2–5. Closure: explicit adapter contracts and
  discriminating cases; recommendations require no change to the five approved decisions.

- `2026-11-03` · Review this document and resolve Questions before finalizing implementation
  interfaces. Evidence: this session's five approved decision sections. Closure: reviewed
  contracts with remaining uncertainties explicitly scoped.
- `2026-11-03` · Implement and prove native Spec Kit support through the proposed increments
  below. Existing import/prompt tests establish mechanics only. Closure: matching offline checks,
  documented compatibility and Ed-owned live acceptance evidence for advertised claims.
- `2026-11-03` · Review affected master specification blocks separately after contracts settle.
  Closure: Ed's individual block approvals and authorized edits, or an explicit decision to defer.

## Working Notes

### Proposed implementation sequence for review

This sequence is the requested planning proposal. It is not a record of implemented behavior or
approval of every implementation detail. Each increment should deliver a coherent vertical slice.

1. **Define input admission and stable source identity.** Resolve the input matrix, format
   identification, feature selection, path preservation and revision boundary. Audit current
   `.specify/` flattening, feature-path metadata, nested contract files and refresh behavior.
   Recognize artifact roles before treating content as product requirements; templates, agent
   commands and hooks are not automatically product specifications or executable instructions.
   Deliverable: one adapter contract with explicit malformed/ambiguous/unsupported outcomes.
2. **Plan directly into our graph and Manifest.** Replace translation-to-duplicate-features with
   native source bindings. Feed declared and derived work into existing graph validation and
   deterministic grouping. Keep explicit source task/requirement references and surface conflicts.
   Cover initial planning, resume, replan and overwrite; remove the special legacy Manifest
   carrier only when the new path proves its replacement behavior.
   Deliverable: an admitted original-file feature becomes buildable Manifest work without a
   separately maintained `FEATURE-*.md` copy.
3. **Generate and bind additive acceptance.** Realize upstream scenarios and generate missing
   task/completeness checks, including foundation and integration work. Preserve provenance and
   source expectations; refuse unmeasurable readiness. Reuse criterion identity/revision and
   harness execution rather than introducing a second verdict system.
   Deliverable: every admitted execution task has measurable completion obligations and no
   supplied acceptance obligation silently disappears.
4. **Connect stack and database contracts.** Translate represented model/interface facts into
   the existing stack/persistence boundary without making a duplicate authored specification.
   Surface missing schema/operation decisions and unsupported combinations before expensive
   execution. Exercise provisioning, acceptance isolation and passing publication where applicable.
   Deliverable: supported database cases build and measure through existing resource owners.
5. **Execute original inputs through Build.** Assemble each task's original source context plus
   Manifest instructions, acceptance bindings and relevant governed guidance. Audit typed-header,
   filename, compact-file and `implements` assumptions across Build, status and scoring. Preserve
   candidate isolation, bounded repair, independent verification and resumable publication.
   Deliverable: offline fake-runner integration demonstrates the complete admitted-input path.
6. **Reconcile ongoing changes through Refit.** Compare accepted revisions by artifact role;
   project changed intent/work/constraints into the current Core and Manifest lifecycle. Preserve
   unrelated completed work and evidence; stop unresolved conflicts. Handle additions, deletions,
   task renumbering and same-input retries under the selected identity policy.
   Deliverable: an initial build can be changed through Spec Kit files and rebuilt through Refit.
7. **Publish evidence and the operator workflow.** Update command memories, README, changelog
   and authorized specification blocks truthfully. Document supported baselines and limitations.
   Prepare a representative acceptance proposal for Ed; live execution and UAT changes require
   their existing explicit authorization. Advertise only the scope actually demonstrated.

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
