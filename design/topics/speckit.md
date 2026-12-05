# MEMORY: Native Spec Kit Blueprints

| Field | Value |
|---|---|
| Version | 2026-11-06 V6 |
| Description | Reviewable design for building and evolving Spec Kit specifications directly through Drydock. |
| Modules | `import_speckit.py`, `planning_session.py`, `plan_graph.py`, `build.py`, `build_run.py`, `acceptance*.py`, `database_contract.py`, `refit*.py`, `source_refit.py` |
| Status | Slices 0–3 implemented on branch `speckit` in `/home/barlo/projects/drydock`; live compatibility is unproved. |
| Pending spec | 8 approved decision sections; master specification unchanged |
| Pending impl | 2 unimplemented decision sections (Decisions 5, 6) |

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

- `2026-11-04` · Ed requires Spec Kit work to branch from `main` in the `speckit` branch
  (worktree `/mnt/c/Users/barlo/projects/drydock-feature`). `refit` is a separate project.
  Depending on `refit`-only code would couple two unmerged projects and block delivery.

## Details

### Current contract

The external Spec Kit tree owns authored intent. The Manifest owns execution. Decisions 1–8 govern the target behavior. Initial intake prepares and activates one binding and refuses repeat integration. Build protects the binding through reset, execution and publication. Refit admits supported edits to the bound Python tree, preserves owner and evidence identity, and journals the affected revisions. Each copy advances its accepted semantic revision with passing publication. SQLite Refit supports behavior changes against a checkpointed, scored application-owned store. Source withdrawal and existing-store migration require review. The [gap register and offline regression baseline](../plans/speckit/review-results.md) define the proved scope. Ed owns live validation.

### Coverage: scenario-cited requirements (2026-12-03)

`speckit.py:coverage` marks an `FR-`/`SC-` obligation `automated` when a criterion's Intent cites its id, or when the criterion is a scenario criterion `<story>-sN` whose source acceptance scenario text cites it. A scenario criterion still realizes its own `USn-SN` obligation by id. An uncited scenario realizes no requirement. Regression: `tests/fixtures/regressions/speckit/scenario-cited-requirement/` (CsvStat_speckit 20261203.181212 reply), `test_scenario_criterion_realizes_the_requirements_its_scenario_cites`, `test_uncited_scenario_does_not_realize_the_requirement`.

### Acceptance authoring: closed definitions (2026-12-03)

`prompts/speckit_accept.md` V3 requires a requirement defining a closed set to be measured on both sides: a listed member accepted, a plausible non-member excluded. Prompt-only rule; no deterministic validator can decide that an authored set covers a requirement's excluded side. Regression: `tests/fixtures/regressions/speckit/closed-definition-excluded-side/`, `test_acceptance_prompt_requires_the_excluded_side_of_a_closed_definition`.

### Acceptance authoring: universal guarantees (2026-12-04)

`prompts/speckit_accept.md` V8 requires a requirement that guarantees an outcome in every case of a condition to be measured on an input that meets the condition and triggers an error or diagnostic the sources mention or imply. Prompt-only rule. No deterministic validator can decide which inputs a guarantee covers. The release exam is the backstop. Regression: `tests/fixtures/regressions/speckit/universal-guarantee-error-path/`, `test_acceptance_prompt_measures_a_universal_guarantee_on_its_error_path`.

### Acceptance authoring: an exclusion keeps its target (2026-12-04)

`prompts/speckit_accept.md` V9 says a requirement that excludes one kind of item removes only that item. Every other qualifying item the fixture creates, including a link's regular-file target, belongs in the expected value. Prompt-only rule. No deterministic validator can derive the correct expected output of an authored fixture. The release exam is the backstop. Regression: `tests/fixtures/regressions/speckit/excluded-kind-hides-its-target/`, `test_acceptance_prompt_keeps_the_target_of_an_excluded_link` (also proves the recorded criterion fails a spec-correct program).

### Execution plans (2026-12-01)

Work on `speckit` in `/home/barlo/projects/drydock`. Merge `11db5345` established the common baseline. Execute one plan per session, in order.

1. [02 · Review functionality and inventory gaps](../plans/speckit/02-review.md)
2. [03 · Close confirmed gaps and verify native controls](../plans/speckit/03-close-gaps.md)
3. [04 · Define cases and author five complete UAT kits](../plans/speckit/04-build-kits.md)
4. [05 · Verify offline and prepare Ed’s operator handoff](../plans/speckit/05-verify-handoff.md)

Ed runs the five live baseline and Refit cases after the handoff. The historical branch notes below describe the pre-merge environment.

### Spec Kit UAT kits (2026-12-02, plan 04 authoring)

Each kit is its own git repository under `uat/<kit>/`, with the case table frozen in its README.

| Kit and Target | Config | Kit commit | Shape |
|---|---|---|---|
| `CsvStat_speckit` | `uat/CsvStat_speckit/uat.json` | `65b86fd` | Spec + plan, one story. R01 adds US2 `--range` |
| `ReadingList_speckit` | `uat/ReadingList_speckit/uat.json` | `7597e0c` | SQLite, data model, two stories. R01 adds US3 status filter. `persist.py` seeds and verifies published rows |
| `DupFind_speckit` | `uat/DupFind_speckit/uat.json` | `d4cbc30` | Spec + plan, one story. R01 adds US2 `--min-size` |
| `FxRates_speckit` | `uat/FxRates_speckit/uat.json` | `3bd869d` | spec-kit v0.0.90 (`9111699c`) templates, tasks with prerequisites. R01 adds feature `002-rate-history` |
| `WordCount_speckit` | `uat/WordCount_speckit/uat.json` | `6827e15` | Constitution + spec only; Python from the constitution. R01 adds US2 `--lines` |

Common layout: `speckit/` is the admitted baseline root. `changes/R01/` is an overlay applied by
`bin/apply_change.py R01 <run-local root>`, which refuses the kit's own tree. `grader/baseline.py`
and `grader/delta.py` exit 0/1/2 (pass/fail/absent application). `delta.py --against-baseline`
passes only when every `new` case fails without a crash and every `preserve` case passes.
`neutral` cases are ignored. `bin/scenario.py scheduled|nothing-owed` asserts pending Manifest
nodes. `grader/selftest.py` drives the controls, maps README IDs to assertions, applies the
overlay to a copy, admits both trees through `speckit.admit` and checks kit hashes. All five pass.
`CsvStat_SpecKit` was untracked; it was renamed in two steps to `CsvStat_speckit`, and its first
kit commit `dca08d9` imports the prototype unchanged.

Expected R01 schedules derive from `derive_nodes`: the new story, optionally its feature
siblings. FxRates also schedules the new cross-feature `integration` node, and no `001-*` node.
ReadingList must not schedule `database`.

`uat.json` declares `speckit` (kit-relative root), `{kit}` in `acceptance.full` and the
`{speckit_root}` phase placeholder, implemented by SK-11 ([uat](../commands/uat.md)). The run binds
`<run>/speckit/`, and `apply_change.py` accepts roots under `<kit>/runs/` only. A per-kit test
reproduces Refit's R01 schedule from the overlay. CsvStat, DupFind and WordCount schedule both
stories. ReadingList schedules US1–US3, not `database`, and passes the SQLite migration guard.
FxRates schedules `002-rate-history-us1` and `integration` only.

### Branch baseline (2026-11-04)

Implementation happens on `speckit`, branched from `main`. This plan file stays on `refit` in
`/mnt/c/Users/barlo/projects/drydock`. Read it from there. Code references below were checked
against `main`.

- These exist on `main`: `import_speckit.py`, `planning_session.py`, `plan_graph.py`
  (ownership checks near line 218), `acceptance.py` (`implements` loading near line 2582),
  `acceptance_status.py` (`existing-behavior`, `PREBUILD_PASSES`, `ALWAYS_PASSES`),
  `question_gates.py`, and the database owners.
- These exist only on `refit`: `refit_routing.py` (`ownership_catalog`), `criterion_history.py`,
  `specification_lineage.py`, `build_baseline.py`, `refit_*` modules. The `speckit` branch must
  not import or recreate them.
- Test environment: the shared editable install resolves `drydock` to the `refit` checkout. Tests
  in the worktree must run with `PYTHONPATH=src` or a worktree-local venv
  (`uv venv && uv pip install -e ".[dev]"`). Check this with
  `python -c "import drydock; print(drydock.__file__)"` before you trust any result.

### Historical slice contract (2026-11-05)

On branch `speckit`, `drydock speckit` integrates the original Spec Kit tree in place, pins
admitted inputs, derives the Manifest and acceptance companions, and reports coverage and
Questions. Python with no database or SQLite is supported; existing code with SQLite is not.
Build detects source drift; re-running `drydock speckit` is the current re-entry path. Build can
close pre-satisfied stories without an agent call. Offline tests use fake agents; no real Spec Kit
project or live model has proved compatibility. Refit re-entry and continuous reconciliation
remain unimplemented. The detailed implemented contract is in
`drydock-feature/design/commands/speckit.md`.

Historical baseline evidence inspected before implementation:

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

### Operator workflow (clean boundary)

Ed's direction (2026-11-03): Spec Kit is integrated, not imported. The user keeps writing
specifications with Spec Kit or any authoring tool. Drydock builds them. The Spec Kit tree is the
source of truth and stays in place. `analyze`, `import` and the native `plan` are not part of
this path.

```text
drydock init <Target>                              # unchanged
drydock speckit <Target> <speckit-root> [--code <app-dir>]
drydock build <Target>                             # unchanged command; pretest skips done stories
drydock score / status / report <Target>           # unchanged
# user edits specs with Spec Kit
drydock refit <Target>                             # the only re-entry point
```

`drydock speckit` performs the integration in one pass:

1. **Configure.** Record the Spec Kit root and the optional existing application directory in
   Target configuration. Every feature directory with a `spec.md` is in scope. There is no
   selection flag. Validate the layout. Copy nothing into `blueprint/`. The Spec Kit tree
   is the Blueprint.
2. **Pin.** Record a content digest for every admitted file. Build compares the live tree with
   the pinned digests and refuses on drift, directing the user to `drydock refit`.
3. **Ask.** Turn every `[NEEDS CLARIFICATION]` marker into a Drydock Question with a citation.
   They are the same concept. Required open Questions block build readiness for the affected
   stories. Answers go back into the user's Spec Kit sources, then to `refit`.
4. **Plan.** Derive the Manifest using whatever the feature provides:
   - `spec.md` + `plan.md` + `tasks.md`: tasks and prerequisites feed the Manifest graph.
   - `spec.md` + `plan.md`: Drydock derives the tasks from the user stories.
   - `spec.md` only: Drydock derives one node per user story. Technical context comes from the
     constitution, the existing code (when `--code` is given) and Target configuration. Missing
     language or database decisions become Questions, not guesses.
   - Drydock orders the nodes itself: foundation before services before screens, honoring
     declared prerequisites when present. Directory numbering does not set order. No manual
     ordering or intervention.
   - The constitution (`.specify/memory/constitution.md`) maps to governing constraints in the
     build prompt context. It does not become a product requirement.
5. **Accept.** Keep each Spec Kit Given/When/Then scenario as a criterion, and add Drydock
   criteria for boundaries, errors, dependencies and integration. Every Manifest node gets
   runnable acceptance. Every source obligation gets a disposition.
6. **Report.** Write the Manifest, the adapter index, the acceptance artifacts and a coverage
   report (obligations → nodes → criteria, plus open Questions). Never write to the Spec Kit tree.

**Existing code.** An existing implementation is simply the initial build tree. Example: 20
specifications, an existing application, no `plan.md`. `drydock speckit` produces a 20-story
graph with acceptance. Build pretests each story. Stories that are already done close without an
LLM pass, and only the rest get built.

### Pre-satisfied stories close without a build pass

Ed's direction (2026-11-03): if a story's acceptance criteria all pass at pretest, the story is
done. It needs no LLM pass and no builder call. This is new behavior in Build, and it applies to
native Targets as well as Spec Kit Targets.

The existing baseline classification already separates the cases
(`design/topics/acceptance_criteria.md`, 2026-10-12 entries):

- `VALID existing-behavior` (red on the empty tree, green on the current tree) shows real
  pre-existing behavior. A story whose criteria are all in this state closes as `PRESATISFIED`.
- `PREBUILD_PASSES empty-tree` and `ALWAYS_PASSES` prove nothing, because they pass without the
  product. Such criteria do not count, so a story containing them is built normally.
- A story with no criteria, or with any red criterion, is built normally.

A `PRESATISFIED` node records its pretest receipt in `BUILD_LINEAGE.jsonl`, `SOUNDINGS.md` and the
Manifest. It is a dependency provider like any completed node. Regression sweeps still run its
criteria after later builds. A later code-digest change invalidates the status under the existing
digest rule.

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
and a short path from `drydock speckit` to observable application behavior. Publish the supported input
maturity, stacks, upstream baseline and limitations beside the demonstration. Do not require users
to learn internal Core or acceptance schemas to start a supported build.

Compare delivery outcomes, not feature counts. For any comparative claim, use the same source
revision, explicit workflow/provider/model versions, equivalent resource budgets and an independent
acceptance oracle. Report completion, regressions, operator interventions, elapsed time and actual
usage/cost where available, including failures and run counts. A single successful demonstration
supports a capability claim, not a general reliability or cost advantage. No live comparison or
metered execution is authorized by this plan.

### Known weaknesses of this plan

Recorded 2026-11-03. Each is a risk to design around, not a reason to stop.

1. **Criteria shaped by the code.** If the criterion author sees existing code, `PRESATISFIED`
   can close a story that does not meet its specification. Mitigation (Ed, 2026-11-03):
   criteria come from the specifications only.
2. **Interface guessing on existing code.** Spec Kit specifications rarely fix names, CLI flags,
   routes or schemas. Criteria written from prose guess the interface, so a working feature can
   fail at pretest. Build then rewrites working code to match the guess. Mitigation: the
   interface ledger (below). Criteria take behavior from the spec and names from the ledger.
3. **No partial credit.** One red criterion sends the whole story to the builder, which may
   disturb the parts that already work. Regression sweeps catch damage but do not prevent it.
4. **`spec.md`-only planning relies on model judgment.** Stack, structure and task split are
   inferred. Expect many Questions, and expect plan quality below plan-backed input.
5. **Strict pinning.** Any edit, including a typo fix, blocks Build until `refit`. A
   formatting-only change policy is needed, or Refit must be cheap for no-op changes.
6. **Every feature is built.** Drafts and abandoned feature directories get built too. The user
   removes them from the Spec Kit tree.
7. **Unpinned, customizable upstream format.** Customized templates may not parse. Support is
   limited to the pinned template commit.
8. **Two writers.** A user may still run `/speckit.implement` in the same application
   directory. Drydock's digests and evidence assume it is the only writer of product code.
9. **Benefits are mostly planned.** Only the native-Blueprint items are proved. The marketing
   post can make few factual claims about Spec Kit until slices 0–1 ship.

### Criteria source and interface ledger

Ed's direction (2026-11-03): criteria are written from the specifications, never from the
existing code. Drydock writes its criteria in addition to the supplied Spec Kit scenarios.

Names come from an interface ledger, not from the criterion author's guess. On `main` the
ledger is owned by the adapter index. Each feature entry records `provides`, `consumes`,
`routes` and `description`, the same field set as `refit`'s `ownership_catalog`, so the two can
merge without remapping. Spec Kit features fill these fields from:

1. `contracts/` and `plan.md` when present.
2. The existing application (`--code`): routes, CLI commands and schemas read from the code.
   Only names are read. Behavior still comes from the spec.
3. Otherwise a Question.

Every criterion that names an interface cites a ledger entry. After `refit` merges into `main`,
Refit routing reads the same ledger. A route then resolves to its owning feature for Spec Kit
and native Targets alike.

### Benefits list (input to the marketing post)

Each item is marked by what exists today. Only `proved` items may be stated as facts in a post.
`planned` items wait for the slice that proves them.

| Benefit | State |
|---|---|
| Keep your Spec Kit specifications as the source of truth; nothing is rewritten or duplicated | planned (slice 1) |
| Build from `spec.md` alone; a `plan.md` or `tasks.md` is used when present | planned (slice 1–2) |
| `[NEEDS CLARIFICATION]` becomes a tracked Question that blocks only the affected stories | planned (slice 1) |
| Every story gets runnable acceptance: your scenarios plus boundary, error and integration checks | planned (slice 1); additive AC generation exists for native Blueprints |
| Point it at an existing application: stories that already pass close without an LLM call | planned (pre-satisfied slice) |
| Dependency-ordered build graph with parallel groups and cycle/provider checks | proved for native Blueprints (`plan_graph.py`) |
| Bounded repair, resumable execution and recoverable publication | proved for native Blueprints |
| Evolve by editing specs: `drydock refit` rebuilds affected work with regression sweeps | deferred until `refit` merges into `main` (slice 4) |
| Measured completion: per-criterion ledger, scorecard, usage and cost | proved for native Blueprints |
| Any provider: subscription CLI agents (Claude Code, Codex, Gemini) selected by configuration | proved |
| Generated application documentation | proved for native Blueprints |

### Recommended adapter contracts

These defaults incorporate the 2026-11-03 review at Ed's request. They guide implementation;
they do not claim current behavior or authorize master specification edits.

1. **Admission and ownership.** Identify Spec Kit through explicit format metadata and validated
   layout; retain upstream extensions. Admit every feature directory with a `spec.md`, with its
   governing and supporting artifacts. Drydock derives build order from content, not numbering.
   Reject mixed native/Spec Kit ownership in the first release with an actionable diagnostic.
   External originals remain user-owned and stay in place. `drydock speckit` integrates them
   by reference and pins content digests; it does not copy them into `blueprint/`. Build reads
   the live tree and refuses when it differs from the pinned digests. A content-addressed copy
   may be kept under evidence for reproducibility. It is never an authored input.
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
6. **Revision lifecycle** (deferred until `refit` merges; on `main` only digest pinning and
   Build's drift refusal apply). Capture immutable inputs, validate a proposed plan, execute its candidate,
   then advance accepted source bindings only with existing passing publication. Track accepted
   revisions per published Core/work binding; a Target-wide accepted snapshot advances only when
   all required affected work has published. Failed planning/build leaves prior accepted bindings
   and evidence intact. Publication journals couple source, criterion and product revisions and
   recover interrupted promotion idempotently. Explicit Refit intake compares against accepted
   bindings; Build detects changed inputs and refuses silent refresh. Unchanged retries reuse
   existing proposals/tickets. Match renumbered tasks only through unambiguous recorded identity
   evidence; ambiguous matching stops intake. Deletion does not authorize product removal.
7. **Initial scope.** Start with features with `spec.md` (with or without `plan.md`),
   optional `tasks.md`, one pinned upstream template commit and Python CLI applications without a
   database. An existing application is accepted as the initial build tree. The next slice adds
   Python/SQLite using existing owners. Mixed formats and other stacks receive explicit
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
`2026-11-03` · `spec:approved` · `impl:implemented`

Ed selected direct use of Spec Kit files instead of converting each feature into a duplicate
`FEATURE-*.md`. Keep a stable 1:1 feature identity tied to its original specification, while
allowing many Manifest tasks and multiple supporting files for that feature.

Build receives relevant original documents directly. An adapter supplies the structured identity,
relationships and bindings that Drydock currently obtains from its typed documents. Direct
injection does not remove the need for admission checks and structured execution contracts.

The revised recommended adapter contracts select layout/format identification, sources referenced
in place and pinned by digest, and machine-owned metadata. Upstream file extensions remain
unchanged.

### 2. Manifest owns task execution and dependencies
`2026-11-03` · `spec:approved` · `impl:implemented`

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
`2026-11-03` · `spec:approved` · `impl:implemented`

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
`2026-11-03` · `spec:approved` · `impl:implemented`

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
`2026-11-03` · `spec:approved` · `impl:unimplemented` · open; Ed implements after `refit` testing and merge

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

### 6. `drydock speckit` is the integration entry point; Refit is the only re-entry
`2026-11-03` · `spec:approved` · `impl:unimplemented` · Refit re-entry stays open; Ed implements it after `refit` testing and merge

The workflow is `init` → `speckit` → `build` → `refit`, as described under Operator workflow.
`drydock speckit` configures the Spec Kit tree as the Blueprint, pins it, converts
`[NEEDS CLARIFICATION]` into Questions, derives the Manifest and adds acceptance. It replaces
`import`, `analyze` and `plan` for Spec Kit Targets. `drydock refit` is the only way to take in
later Spec Kit edits. `spec.md` alone is enough to plan.

Until Decision 5 is implemented, the way back in on `main` is to re-run `drydock speckit` on the
Target. It re-pins, re-derives the Manifest and keeps passed nodes through `PRESATISFIED`
pretest.

### 7. Stories that pass at pretest close without a build pass
`2026-11-03` · `spec:approved` · `impl:implemented`

A story whose criteria are all `VALID existing-behavior` at pretest closes as `PRESATISFIED`
with no LLM call. Criteria that pass on the empty tree or are vacuous never count. This is a
Build change for all Targets. It lets Drydock run against existing applications whose Manifest
state is unknown.

### 8. `[NEEDS CLARIFICATION]` is a Drydock Question
`2026-11-03` · `spec:approved` · `impl:implemented`

Each marker becomes a Question with its source citation and blocks only the stories that cite it.
The answer is written by the user into the Spec Kit sources and taken in by `refit`.

## Questions

- None.

## Actions

- `2026-12-03` · Closed-definition acceptance rule (speckit_accept V3) unverified live. Closes when a WordCount_speckit run's companion carries a non-member whitespace criterion (e.g. U+00A0) and `16-score-release` reports FR-002 MET. Evidence: run 20261203.143120 `score-release.json`.

- `2026-12-02` · Plan 05 offline gate passed at `d82a2197`. Kit commits and the operator commands are in the [operator packet](../plans/speckit/uat-handoff.md). Live execution is pending. Close when Ed records five baseline and R01 run IDs with PASSED verdicts in the packet. Release readiness is a separate decision.

- `2026-12-02` · Inherited suite failures BASE-01–BASE-04 and BASE-06 fixed. *Closed 2026-12-02*. Proof: [review register](../plans/speckit/review-results.md), full offline suite 5,300 passed, 0 failed.

- `2026-12-02` · Plan 04 runner (SK-11) and R01 schedule checks are implemented and offline-tested. *Closed 2026-12-02*. Proof: `tests/test_uat_speckit.py`. Five live baseline and Refit receipts remain for Ed after plan 05.

- `2026-12-02` · Plan 02 reviewed HEAD `25bc9a3a` against merge `11db5345`. [Plan 03 backlog and regression controls](../plans/speckit/review-results.md). Close SK-01–SK-10 and SK-12 according to the five-kit scope or explicitly defer with evidence. SK-11 belongs to plan 04. Keep the intermittent native candidate failure (BASE-05) visible alongside the earlier suite failures. Close with repeatable passing publication, source-drift refusal without mutation and recorded native controls.

- `2026-12-01` · Merged baseline from `c7ade854` and `3cb46e88`: 13 Spec Kit and
  205 build-run tests passed. Full suite: 5,176 passed, two skipped, five failed.
  All five failures also reproduced on local main. Before release, reconcile
  `test_help_documents_every_form` and both UAT lock-report tests with their command
  contracts, supply Hatchling for `test_sdist_walks_only_explicit_release_inputs`,
  and stabilize `test_citation_repair_may_rewrite_a_multi_line_declaration`
  (multi-citation case fails on both trees with PYTHONHASHSEED=4). Close with a
  passing full offline suite in the release environment.

- `2026-12-01` · Execute the four linked plans in Details on the merged branch. Close with five independent passing baseline/refit records and the offline/package checks.

- `2026-11-03` · Implement the recommended adapter contracts and delivery slices below.
  Evidence: the current graph ownership and acceptance-loading constraints cited in Details.
  Closure: versioned schemas, matching offline tests, operator documentation and measured
  acceptance for each advertised capability.
- `2026-11-03` · After `refit` merges into `main`, extend `ownership_catalog`
  (`refit:src/drydock/refit_routing.py:33`) to read Spec Kit feature entries from the adapter
  index. Closure: one catalog serves both Target kinds, with a test that routes a Spec Kit route
  to its feature.
- `2026-11-04` · Decisions 5 and 6 (Refit re-entry) and slice 4 stay open. Ed implements them
  after `refit` testing and merge. Speckit sessions do not implement them. Closure: Ed closes them.
- `2026-11-04` · Before slice 0, make worktree tests import worktree code (see Branch baseline).
  Closure: `drydock.__file__` resolves under `drydock-feature/src`.
- `2026-11-03` · Pin an upstream template commit and prepare representative private fixtures.
  Closure: compatibility matrix and reproducible source hashes outside published `uat/`.
- `2026-11-06` · Establish a deterministic acceptance fixture: pin all input files, specify exact
  CLI inputs, outputs and exit codes, and supply an independent executable oracle including edge
  cases. Record the upstream provenance and revision if sourced from GitHub. Closure: the same
  oracle can evaluate repeated builds without relying on model-authored acceptance alone.
- `2026-11-03` · Review affected master specification blocks before implementation documentation
  changes. Closure: individual block approvals and authorized edits, or explicit deferral.
- `2026-11-03` · Fix the Spec Kit prompt/importer path mismatch: `prompts/plan_create_speckit.md`
  expects original paths, but `import_speckit.py` flattens `.specify/`. It goes away when
  `drydock speckit` replaces import (slice 1); fix it now if the import path stays in use.
  Closure: the prompt cites the paths the adapter actually provides, with a test.
- `2026-11-03` · Write the marketing post for Spec Kit users from the Benefits list. Draft under
  `docs/posts/`, stating only `proved` items as facts and naming planned items as roadmap.
  Closure: Ed approves the draft. Revise it as slices prove more benefits.
- `2026-11-03` · Prove the builder value proposition after implementation. Closure: an Ed-owned
  live demonstration and evidence for any comparative claim under the Value and market intent
  protocol. Native support and superiority remain unproved.

## Working Notes

### Implementation sequence

Slices 0–3 are implemented on `speckit` from `main`. Slice 4 (Decisions 5 and 6 re-entry) stays open for Ed after `refit` testing and merge.
Slice 5 then covers only what was proved. Slices are implementation order only. Ed tests the completed whole, not individual slices.
Each slice includes command memories, README, changelog and applicable offline verification.
No slice advertises support outside its demonstrated scope. Existing command syntax is reused;
any new selection or revision flags require CLI contracts and help/exit-code tests.

0. **Pre-satisfied stories (Build, all Targets).** Implement Decision 7 on the existing baseline
   classification. Exit gate: a story with all `existing-behavior` criteria closes with zero
   agent calls; empty-tree or vacuous passes still build; regression sweeps include the node.
1. **First complete build.** Add `drydock speckit` (configure, pin, Questions, plan, accept,
   report) and implement admission, digest pinning,
   adapter identity/schema, graph integration, obligation coverage, acceptance bindings and original
   context injection together for one Python CLI feature without a database, from `spec.md`
   alone and with `plan.md`. Exercise two execution tasks sharing that feature. Deliver
   `speckit` → `build` → score/status, including bounded failure and resume, without duplicate
   feature documents.
   Exit gate: temporary-directory integration with fake agents and real acceptance execution;
   original bytes trace to task/proof/results; native Drydock regression tests still pass.
2. **Multiple features and supplied tasks.** Add optional upstream tasks, explicit prerequisites,
   split/group mappings, local-ID collisions, foundation work and cross-feature integration.
   Remove the old Spec Kit import path and Manifest carrier when replacement behavior passes. Exit gate: multiple features with shared
   prerequisites, separate task criteria, complete obligation coverage and graph failure cases.
3. **Database delivery.** Normalize represented Python/SQLite models and operations into existing
   stack/database contracts. Keep authored constraints and reject absent schema decisions before
   execution. Exit gate: actual provisioning, constraints, acceptance isolation and passing
   publication through existing resource owners. Broader engines/languages remain unsupported.
4. **Source-driven evolution** (deferred until `refit` merges into `main`). Implement explicit Refit intake, accepted-binding comparisons,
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

`drydock speckit` owns admission, pinning, roles, references and work derivation; `plan_graph.py`
owns graph admission; Manifest owns executable state; existing acceptance
owners own grading and evidence; stack/database owners own generated contracts and lifecycle;
Refit owns revisions and reconciliation (after merge); Build owns execution, repair and publication.

The major uncertainty is semantic preservation across a flexible, unpinned upstream format.
Arbitrary customized templates cannot be promised compatible merely because files use Markdown.
The adapter must distinguish proved structural support from model judgment and unresolved intent.

### Candidate claim after proof

"Drydock builds and evolves applications directly from Spec Kit specifications, preserving their
acceptance criteria and adding task-level acceptance, completeness checks and controlled execution."

The existing prototype does not yet justify this claim. Initial claims must name the supported
input/stack scope and distinguish measured implementation from independent verification.
