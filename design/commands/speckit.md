# MEMORY: drydock speckit

| Field | Value |
|---|---|
| Version | 2026-12-03 V4 |
| Description | Integrate a Spec Kit tree in place as a Target's Blueprint: pin it, ask its clarifications, derive the Manifest and author acceptance. |
| Route | speckit |
| Modules | `speckit.py`, `speckit_revisions.py`, `build.py` (`StepRoots.speckit_dir`), `build_run.py` (pin check) |
| Prompts | `speckit_accept.md`, `speckit_database.md` |
| Tests | `tests/test_speckit.py` |
| Topics | Plan: `design/topics/speckit.md` (in the main drydock checkout) |
| Pending spec | 0 |
| Pending impl | 0 |

## Intent

Build software directly from Spec Kit specifications without copying or rewriting them. The Spec
Kit tree is the source of truth; the Manifest is the sole executable task list.

## Guardrails

- `2026-11-03` · The Manifest is the only executable task list. A competing list makes completion
  and dependency authority ambiguous.
- `2026-11-03` · Supplied Spec Kit scenarios are kept as criteria in addition to Drydock criteria.
  Replacing them discards acceptance intent.
- `2026-11-03` · No `FEATURE-*.md` copies of Spec Kit features. Duplicates drift.
- `2026-11-03` · Criteria are written from the specifications, never from existing code. Code-shaped
  criteria let a pre-satisfied story close without meeting its specification.

## Details

### Current contract

`2026-12-04` · After authoring, `_verify_companions` runs `plan verify` over the staged Target
(Manifest written first) and sends each defective companion one correction call naming the verify
defects with the companion as `<rejected>`. A correction that still fails, or adds an authoring
defect, restores the prior companion and becomes the blocking `speckit-<node>-acceptance` Question.
`acceptance_defects` now rejects an uncalled helper (`uncalled_function_defect`), as verify does.
Proof: `test_speckit_corrects_a_companion_plan_verify_rejects`,
`test_speckit_blocks_a_companion_plan_verify_still_rejects`,
`test_speckit_rejects_an_uncalled_helper_like_plan_verify`, recorded DupFind reply through
`test_prose_database_interface_is_corrected_before_build` (3 calls).

`2026-12-04` · `speckit_accept` V7: relative path arguments name paths created directly in the
`cwd=` directory; never start the process in a parent of the fixture root. Prompt rule only, no
deterministic check. Proof: `test_acceptance_prompt_starts_relative_arguments_in_the_directory_holding_them`
(frozen case `speckit/relative-args-outside-cwd`, DupFind_speckit 20261204.143747, DFS-004).

`2026-12-04` · `acceptance_defects` parses the companion's `## Database Interface` with
`parse_database_interface`, the parser the build's `consumption_snapshot` uses; a malformed section
(prose, no entry) is a defect that spends the single correction call. `speckit_accept` V6: omit the
section when no stored data is used, else cite operations or write exactly ``- None — <why>.``.
Proof: `test_prose_database_interface_is_corrected_before_build` (frozen case
`speckit/prose-database-interface`, DupFind_speckit 20261204.143747, DFS-003).

`2026-12-04` · The CHECK-in-Notes guard matches only a stated constraint expression (`CHECK (`,
`CHECK:`), not a sentence denying one. The ReadingList_speckit source dictates "declares no CHECK
constraint", which the old `\bCHECK\b` match rejected on both calls. Proof:
`test_database_check_negation_retry_is_accepted_and_passes_the_generated_store` (frozen case
`speckit/database-check-negation`, 20261204.214215, RLS-006).

`2026-12-03` · Database normalization rejects a Notes cell stating a `CHECK` (the grammar has none)
and, through `plan verify`, any criterion that misreads a returned row (`operation-row-shape`); the
single retry carries both. `speckit_database.md` V4 states return shapes, that the store writes
values as given, and that value rules belong to the calling story. Proof:
`test_database_row_shape_is_retried_and_the_correction_passes_the_generated_store` (recorded
replies through intake and the generated store), `test_database_notes_may_not_claim_check_constraints`.

`2026-12-03` · A companion reply whose last code fence is open at its end is closed there and the
repair reported (`close_final_fence`). Before an uncovered `FR-`/`SC-` obligation becomes a blocking
Question, `_cover_obligations` sends each ungated owner one correction call naming the uncovered ids
with its current companion as `<rejected>`; a correction with defects is discarded and the prior
companion and Question stand. Proof: `test_unterminated_final_criterion_is_kept_and_uncited_obligation_is_asked_once`,
`test_correction_without_the_criterion_keeps_the_companion_and_the_question` (CSS-004).

`2026-12-03` · Intake fills an empty `METADATA.md` `short_description` with the features' `spec.md`
titles (`project_description`, `; `-joined, `Feature Specification:` stripped); a set value is kept.
`METADATA.md` is an owned write and rolls back with the rest. `speckit_accept` V4 requires a
criterion that runs an entry file to assert the file exists before its exit status, because Python
exits 2 with empty stdout for a missing script. Proof: `test_bound_target_validates_without_native_deliverables`,
`test_bound_intake_keeps_an_existing_description`, `test_acceptance_prompt_requires_the_entry_file_before_an_exit_status`.

`2026-12-03` · `speckit_accept` V5: a criterion that starts the application with `cwd=` another directory resolves `entry = os.path.abspath("<entry file>")` at the application root first. Prompt-only; no validator rejects a relative entry with `cwd=`. Cause: DupFind_speckit 20261204.032004, all 12 criteria ran `python dupfind.py` in a temp tree and failed a correct build; build and diagnose cannot amend companions. Proof: `tests/fixtures/regressions/speckit/relative-entry-with-cwd/`, `test_acceptance_prompt_requires_an_absolute_entry_before_changing_directory` (recorded criterion fails a stub, absolute variant passes).

`2026-12-03` · Model replies for DATABASE.md and story companions pass through `acceptance.repair_acceptance_markers` before validation. The single retry for either now carries the rejected candidate in a `<rejected path="...">` block and asks for that candidate with only the named defects corrected. Cause: RLS-002 attempt 2 regenerated DATABASE.md and introduced a new defect. Proof: `tests/test_speckit.py::test_sqlite_normalization_refuses_unusable_or_unexercised_proof`, `test_acceptance_retry_carries_the_rejected_candidate`.

`2026-12-02` · `drydock import <Target> <dir>` reaches the same intake when `<dir>` holds both
`.specify/` and `specs/`. See [import](import.md). `drydock speckit` remains the explicit form,
and the UAT runner still invokes it.

`2026-12-02` · Initial intake binds a Target once. It captures the admitted inputs as bytes and
prepares derived artifacts and any requested application seed before publishing. Repeat intake
refuses an existing binding. New buildable Python bindings with no database or an admitted
SQLite owner record stable work owners, a semantic source revision and a raw inventory identity.
`drydock refit <Target>` reconciles supported changes to the bound sources.

| Concern | Contract |
|---|---|
| Authority | The live Spec Kit tree (`specs/<feature>/`, `.specify/memory/constitution.md`) at the pinned digests. |
| Preconditions | Initialized Target without an existing binding, recognized native Manifest, or native Blueprint owner (`FEATURE-*`, `SCREEN-*`, `ARCHITECTURE.md`, `DATABASE.md`), with at least one `specs/<dir>/spec.md`. `--code` validates the destination before authoring. Intake rechecks ownership before activation. |
| Mutations | `MANIFEST.md`, `METADATA.md` (`short_description` when empty), `SPECKIT.json`, `SPECKIT_COVERAGE.md`, `DECISIONS.json` (`origin: speckit` records only), `blueprint/speckit/<node>.md`, `blueprint/DATABASE.md` (SQLite), the technology stack, and with `--code` an empty build directory. Never the Spec Kit tree. |
| Invariants | One companion per node; criterion ids start with the node id; scenario criteria are `<node>-s<k>`; obligation ids are `<feature>/<local>`, so local `FR-001`/`T001` never collide. |
| Failure | Usage error exit 2. Admission failure, unsupported scope, graph defects, rejected database replies and detected intake drift exit 1 and preserve the prior Target and application. Initial promotion rolls back its owned writes on an exception. Build refuses drift before reset and through publication. |
| Proof | `tests/test_speckit.py`: fake agents, real acceptance execution, real build. |

### Syntax

```text
drydock speckit <Target> <speckit-root> [--code <app-dir>] [--model <m>] [--llm-provider <p>]
```

### Rules

- **Admission.** Every `specs/<dir>/` holding `spec.md` is a feature. Its `spec.md`, `plan.md`,
  `tasks.md`, `research.md`, `data-model.md`, `quickstart.md` and `contracts/**` are admitted and
  pinned by SHA-256 in `SPECKIT.json`. Feature identity is the slug of the directory name.
- **Stack.** Language comes from `plan.md` `**Language/Version**`, else the constitution, else the
  Target stack. Missing language is a blocking Question for every node. Only Python is supported;
  storage is none or SQLite. Other values fail with `unsupported:`.
- **Graph.** `tasks.md` Setup/Foundational tasks form `<feature>-foundation`; `[USn]` tasks or a
  `User Story n` phase form `<feature>-us<n>`; remaining tasks form `<feature>-polish`, which depends
  on the stories. Without tasks, each user story is one node; a spec without stories is one node.
  `US2 depends on US1` lines in `tasks.md` add edges. A line with `depend`/`prerequisite`/`requires`
  naming another feature directory makes that feature a prerequisite. More than one feature adds
  an `integration` node depending on every feature's terminal nodes. SQLite adds a `database` node
  implementing `DATABASE.md` that every feature node depends on. Phases are longest-path depth.
  Ordering, verification and blocking use `plan_graph.compute_plan`; rendering uses
  `plan_topology.render_manifest` (`source: speckit` preamble). Upstream checkboxes are recorded as
  `upstream_checked` and never treated as completion.
- **Task prerequisites.** Explicit `T014 depends on T012 and T013` declarations and inline task
  prerequisites resolve within the feature. Intake rejects duplicate IDs, unknown IDs and task
  cycles before authoring. Prerequisites across owners become Manifest dependencies. The adapter
  index records each namespaced task prerequisite, including those within one owner.
- **Context.** Each node's `context:` lists its original Spec Kit paths and the constitution. Build
  resolves them against the Spec Kit root (`StepRoots.speckit_dir`), so the builder reads original
  bytes in place.
- **Questions.** Each `[NEEDS CLARIFICATION: …]` in admitted UTF-8 source text becomes a blocking
  `DECISIONS.json` record citing `path:line`. A marker inside a user story in `spec.md` blocks that
  story. Other feature markers, including those in nested contracts, research and quickstarts,
  block the feature's work. Constitution markers gate all execution nodes. Binary assets keep
  their pins. Initial intake preserves non-Spec Kit records and leaves `DECISIONS.json`
  byte-identical when its records are unchanged.
- **Acceptance.** `speckit_accept` runs once per node with the original sources and the interface
  ledger, never the existing code. The module keeps `## Programmatic Acceptance` and
  `## Database Interface`, prefixes a machine-owned header and the verbatim source scenarios, and
  validates runnable proof, one criterion per source scenario and node-prefixed IDs. A distinct
  supplemental check exercises a source-supported boundary, error or interaction. Copies of
  scenario code and vacuous checks do not satisfy supplemental readiness. One retry carries the
  defects. Initial residual defects create a blocking Question for that node. Refit holds a
  candidate whose acceptance still has defects after correction.
- **Coverage.** Each `FR-`/`SC-` obligation is `automated` when a feature criterion's Intent cites
  it; each scenario obligation is `automated` when its `-s<k>` criterion exists. An obligation's
  owners are its scenario story, else the stories or tasks whose source text cites its ID, else
  every non-database node of the feature. Each owner of an uncovered obligation that has no open
  Question gets its own blocking `speckit-<node>-uncovered-<id>` Question. The row's `questions`
  lists every owner Question, including the ones created. Refit refuses when any owner of an
  uncovered obligation is ungated. An unrelated open Question on an owner still counts as its gate.
  `SPECKIT_COVERAGE.md` lists obligations, nodes, acceptance defects and open Questions.
- **Interface ledger.** Per feature in `SPECKIT.json`: `provides` (contract files), `consumes`
  (prerequisite features), `routes` (HTTP lines in `plan.md`/contracts), `description`, plus
  `existing` names read from `--code` (argparse subcommands/options, route decorators, `CREATE
  TABLE`). Names only; behavior comes from the specification.
- **Database.** SQLite features without `data-model.md` raise a blocking Question and no
  `DATABASE.md` is generated. Otherwise `speckit_database` normalizes data models and contracts
  into `DATABASE.md`. Intake validates schema, contract and acceptance readiness before
  activation. Each declared repository operation needs a criterion calling it through the
  generated `persistence.testing.db_session` fixture. One retry carries the defects, then the
  command fails. `2026-12-02` · The prompt states the operation grammar the database owner
  enforces: a non-verb name declares `| Kind |`, the per-Kind Match/Input table (an `update`
  Input carries the Match plus at least one column it sets, so a fixed-value write such as
  mark-read passes `status`), and `| Order |` for a stated list order. Regression
  `tests/fixtures/regressions/speckit/database-operation-grammar` (ReadingList_speckit
  20261203.040659). `2026-12-02` · Before validation the candidate's acceptance blocks pass
  `acceptance.close_unterminated_acceptance_blocks` (shared with plan): a block whose only
  defect is an omitted `=== END AC <id> ===` with one possible boundary is closed and reported,
  not retried. Regression `tests/fixtures/regressions/speckit/database-final-ac-unterminated`.
  Build executes the checks against generated persistence. `--code` with SQLite
  is unsupported.
- **Existing code.** `--code` copies the application (without `.git`, caches, virtualenvs) into an
  empty build directory. Build pretests each node; nodes whose criteria all show existing behavior
  close pre-satisfied (see [build](build.md)).
- **Pinning.** Build compares the live inventory of admitted paths and their digests to its
  captured binding before reset and through closure and publication. Drift aborts the active work
  and preserves prior published output and evidence. Versioned bindings use Refit to take in
  supported edits. Earlier bindings can retry Build after restoring the pinned source bytes.

## Decisions

- None.

## Questions


## Actions

- `2026-11-05` · Decisions 5 and 6 (Refit re-entry) and slice 4 stay open for Ed after `refit`
  merges. Closure: Ed closes them.
- `2026-11-05` · Live compatibility is unproved: no real Spec Kit project or live model has run
  through `drydock speckit`. Closure: an Ed-owned live run on a pinned upstream template commit.

## Working Notes

- None.
