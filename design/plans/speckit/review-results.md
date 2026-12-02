# Spec Kit builder review and regression baseline

Reviewed 2026-12-01 through 2026-12-02 on `speckit` at `25bc9a3a100fc84554ede695b81324607db23519`. The tree was clean. Its parent is merge `11db5345`. Only plans and topic memory differ from that merge. Python 3.12.13 loaded `/home/barlo/projects/drydock/src/drydock/__init__.py` through the checkout interpreter.

**Plan 03 should start with source-drift protection and revision intake.** A Python greeting app built from external sources and produced the expected output. An edit to its second story produced zero Refit revisions and zero resets. Repeating initial integration discarded both closure states. A drifted full reset erased the product before refusing the build. The initial SQLite normalization test also accepted a database owner that the Build gate rejected.

## Reviewed authority and compatibility

Decisions 1–4 assign authored requirements, technical constraints, tasks and scenario intent to the external tree. Drydock owns one executable Manifest and derives namespaced companions, supplemental proof and the SQLite contract. Decisions 5–6 require a binding with accepted/candidate revisions, Refit-only change intake, scoped impact, recoverable publication and idempotent replay. Decision 7 permits skipping the builder only after genuine existing behavior and subject to governed gates. Decision 8 maps source clarifications to cited, story-scoped blocking Questions. These are the acceptance contracts for the next plan.

The review selected **github/spec-kit v0.0.90**, commit `9111699cd27879e3e6301651a03e502ecb6dd65d`, as one reproducible upstream specimen. The tag's plan template places features under `specs/[###-feature]/` and lists plan, research, data model, quickstart, contracts and tasks. Its spec template has three level-three numbered User Stories with priorities, four numbered single-line bold Given/When/Then scenarios, seven FRs and four SCs. All those counts match the parser. Its tasks template yields 28 numeric checkbox tasks, with optional parallel and story tags. T014 explicitly depends on T012 and T013. The parser consumes the IDs but omits task-to-task edges (SK-06). The placeholder `Phase N` and `TXXX` polish examples are template instructions, not concrete numeric tasks. Materializing the task number without materializing the phase number leaves the previous phase active. Upstream implement marks completed work `[X]`. Drydock records that claim as provenance and schedules its own proof. Upstream also provides a checklist template. Feature checklists, scripts and templates are outside the adapter's admitted inventory. [Pinned upstream templates](https://github.com/github/spec-kit/tree/9111699cd27879e3e6301651a03e502ecb6dd65d/templates)

**Hand-authored inputs.** The Greeter/Farewell fixtures model Python CLI behavior. The existing CsvStat_SpecKit prototype identifies itself as hand-authored. Read-only admission found one story, zero tasks, six obligations, Python/no DB and three pinned files (constitution, spec and plan). Its grader and fixture CSV stayed outside the pins. No completed upstream application, customized heading dialect, other language or broader template release has compatibility evidence here. In particular `parse_stories` requires the numbered level-three heading and numbered bold Given on one line. Plain or multiline variants can lose all or part of a scenario.

## Support matrix

P refers to [the offline review probe](review_probe.py). S refers to `tests/test_speckit.py`, B to `tests/test_build_run.py`. Test names below identify replayable inputs. “Works” applies only to the stated boundary.

| Boundary | Disposition | Observed result and evidence |
|---|---|---|
| Init, usage and input maturity | Works | P admission runs the CLI parser and dispatch. All 11 initializations returned 0. Spec only with Python constitution and spec + Python plan each returned 0 with two pending stories. Missing language returned 0 with two blocking Questions. Missing spec returned 1. S help/usage returned 0/2. |
| Full tree, IDs and graph | Works for explicit story/feature dependencies | P two features reused FR-001 and T001. Six pending nodes. S admission and graph tests trace feature-local requirements/scenarios to criteria, T002 to its story and checked flag, setup → story → polish and a terminal integration node. The reciprocal story cycle failed before any agent call or Manifest write. SK-06 limits prerequisite support. |
| Input ownership and seeding | Works in part | P compared external tree hashes across all 11 attempts. Four CLI refusals preserved Blueprint bytes and wrote no Manifest. Python existing app seeded byte-identical app.py in an empty build directory. Native FEATURE rejected with 1. Native DATABASE alone admitted with 0 (SK-05). Occupied seed on repeated intake returned 1 after partial writes (SK-03). |
| Stack exclusions | Unsupported by design | P Rust and existing app + SQLite each returned 1. Storage allowlist is none/SQLite. No other stack qualified. Absent storage defaults to none in resolve_stack, including the Python constitution-only case. |
| Greenfield SQLite | Works for normalization; broken readiness | S validates typed tables/access patterns, missing data-model Question and rejection after two invalid replies. P sqlite creates database → US1/US2; native verify reports criteria-missing on that very database (SK-08). P sqlbuild adds an executable greetings.create check. Build returns 0, creates data/app.db and verifies the database story. Populated-store Spec Kit Refit publication remains unverified. |
| Source coverage and Questions | Works in part | P uncovered FR-099 yields one blocking Question, US1 blocked, US2 pending. S retains verbatim authored scenario adjacent to executable realization and supplemental criterion. Coverage measures recognized identifiers, not independent semantic truth. P graph admits scenario-only output and ignores a contract clarification (SK-07, SK-09). |
| Build and evidence | Works for Python/no DB | S first builder failure closes failed; retry writes app.py, closes both stories and skips the second builder. P confirms stdout “Hello, Bob”, one builder call, US1 closed/verified, US2 closed/implemented and BUILD_LINEAGE.jsonl. These states are distinct. B presatisfied, empty_tree_pass, vacuous_criterion and red_governed_gate cases check positive/negative controls and gate authority. |
| Pin enforcement | Broken across operation boundaries | P changes then removes bound files. Ordinary Build names drift before calling the builder. In-flight change still closes work. Full reset on a separate closed copy loses the application before refusal (SK-01). |
| Bound Refit | Missing | P edits one story on the built Target: two successive Refit calls return empty items/resets/revisions, unchanged index and unchanged closed states. Independent one-at-a-time task description, checkbox-only edits, dependency declarations, contract edits/deletion, constitution and data-model edits also select nothing. On separate Targets, answering the story marker leaves US2 blocked and changing the SQLite model leaves no revision. SK-02, SK-04. |
| Refit history, candidate, failure, retry and publication for external changes | Unverified downstream of missing intake | No candidate revision exists to select or compare with an accepted one. Ordinary initial-Build failure/retry does execute (S). Native versioned candidate and publication evidence cannot establish external-source publication. |
| Native import/plan/build | Works within private controls | test_lifecycle.py fresh_target checks the ordered command journal from init/import through Analyze/Plan/verify/Build with fake child commands. test_import_markdown.py and test_planning_session.py exercise the corresponding file/plan owners, B the actual application execution. Evidence is compositional. |
| Native Refit, snapshots, score/status/report | Works in part | test_refit_intake.py covers direct/ticket routing and repeat identity. test_refit_build.py covers publication recovery, failed candidate cleanup, independent copies and store publication, with one intermittent failed control (BASE-05). test_criterion_store_snapshot.py checks restoration after writes and exceptions. test_score_refit.py selects published criteria for the requested copy, test_project_status_cli.py and test_report.py exercise state readers. |
| UAT fixture/original run/stage/resume | Works for native offline controls; missing Spec Kit lane | test_uat.py explicit-source discovery, numbered-step resolution and resume supersession preserve prior stage numbers. test_uat_original.py verifies relocation of the selected passing run, same Target, separate directories, retained passing record and source preservation. SK-11. |
| Installation | Works | Outside the checkout a newly built drydock_sdd-0.9.0 wheel installed with 22 offline packages including Drydock. Console help exited 0. Both prompts loaded and Rigging resolved below site-packages/drydock/resources. Checkout Hatchling availability is a separate baseline issue. |
| Five live baseline/Refit cases | Unverified, operator only | Ed owns live UAT. No live model, run receipt, grader outcome, cost or comparative delivery claim follows from these private controls. |

## Artifact ownership and shared callers

| Resource | Writer and consumers | Boundary to preserve |
|---|---|---|
| External .specify/memory/constitution.md, specs/*/{spec,plan,tasks,research,data-model,quickstart}.md and recursive contracts | User authors; admit pins SHA-256; acceptance and StepRoots read originals | Constitution is context. No duplicate FEATURE files. Existing app contributes names and seed bytes. Source checkboxes cannot close work. |
| Target SPECKIT.json, SPECKIT_COVERAGE.md, blueprint/speckit/*.md | integrate creates index, path/digest inventory, ledger, task bindings, obligation dispositions and companions; Build reads through implements/context | One companion per non-database node. Scenario IDs are node-relative; external task identity is feature-relative. Coverage and index do not execute tasks. |
| Target MANIFEST.md, DECISIONS.json, stack and blueprint/DATABASE.md | integrate uses compute_plan/render_manifest, question gates, technology_stack and database contract owners; native Plan/Refit also write these resources | Manifest alone schedules work. Build owns execution states. Preserve non-Spec Kit questions, approved ownership and previous accepted revision. |
| Application, generated persistence, database and acceptance evidence | Build, persistence generator, store snapshot and governed gate owners; score/status/report consume receipts | Build writes app and lineage; criteria execute against the app. Preserve unrelated stories, store contents, SOUNDINGS and accepted evidence on failure. |
| Target refit/specifications.jsonl, refit/criteria.jsonl, applied-copy state, candidate and publication journal | Native refit_target, revision registry, criterion history, BuildPublication and Score | build_target selects private publication for versioned Targets. Initial Spec Kit pins have no external-revision selection path here. Never fabricate applied state. |
| UAT fixture, run workspace, original-run receipt, numbered step history | discover_fixtures, lifecycle.STAGES, uat stage maps and copy_original_run | The original is immutable. Relocate active paths into the private run. Native sequence is init/import/analyze/plan/verify/build, then refit/test/score. |

## Functional gap register

P0 blocks safe evolution or can destroy accepted work. P1 blocks the corresponding supported path. P2 is scoped follow-up. The following table records the Plan 02 baseline. The Plan 03 dispositions below track closure.

| ID, severity, disposition | Expected / observed and minimal reproduction | Fix owner and affected native callers | Regression control and passing condition |
|---|---|---|---|
| SK-01 P0 broken | Build must refuse stale inputs before reset and through closure. P evolution changes contract inside builder; both stories close. On a copy, reset with changed spec returns drift after both states become pending and app.py disappears. | Build pin preflight, BuildPublication and acceptance source assembly. Check before mutation; use immutable input bytes or verify again at commit with failure recovery. Shared by native Build/reset. | P with changed, missing and in-flight sources: prior product, state and accepted evidence intact; stale candidate cannot close. B native reset and governed closure still pass. |
| SK-02 P0 missing | Bound source edit must version its actual owner. P changes only US2 expected output; Refit returns no revisions/resets twice. No criterion history or candidate for that change. | Refit intake, registry, criterion history, impact and publication; dispatch on binding and reuse native mechanisms. Native ticket/edit/score share owners. | P US2 edit reopens US2 and graph dependents only. Force candidate failure then retry; old output/history survive, one accepted revision publishes corrected output; unchanged intake schedules nothing. Run native refit_integration, refit_build, score_refit. |
| SK-03 P0 broken | Initial integration can replace accepted pins and wipe proof. P repeats on closed Target: both pending and two author calls; another unchanged intake makes two more. Refused occupied seed retains Manifest and deletes both companions. | integrate and CLI ownership gate. Reject rebinding, validate preconditions, stage initial outputs and publish together. Native Manifest, stack and initial app must survive admission errors. | Repeat with changed/unchanged root, invalid DB response and occupied seed; no partial mutations, no reauthoring accepted work; native init baseline preserved. |
| SK-04 P1 missing | Refit must classify semantic task/dependency, checkbox-only, contract, constitution, model, clarification and withdrawal changes. P sees neither impact nor revisions, including when a user removes a blocking marker. | Adapter change classification → native graph, Question, database change-set and reset owners; no checkbox-derived completion or automatic destructive withdrawal. | After SK-02, vary one pinned file at a time; assert affected set, preserved passing independent story, unchanged replay and withdrawal held for interpretation. SQLite failed/successful candidate preserves preloaded rows; native database change-set control in B. |
| SK-05 P1 broken | Mixed ownership must fail before writes. P db-owner places native DATABASE.md in initialized Target; integration succeeds. _native_documents only checks FEATURE-/SCREEN-/ARCHITECTURE.md. | Admission and Blueprint ownership inventory. Distinguish initialized scaffolding and genuine native owners. Native database and Refit Targets share the files. | Reject a pre-existing native DB/Manifest without changing hashes; fresh init and adapter-owned DB path remain valid. |
| SK-06 P1 broken | Declared task prerequisites must affect scheduling. P graph has T002 [US2] depend on T001 [US1]; US2 depends list is empty. Same syntax family occurs in upstream template T014. | Adapter graph construction; resolve task IDs within feature and project cross-owner edges into compute_plan. Native topology/cycle verification is shared. | Cross-story T-ID yields edge; same-story reference needs no self-edge; unknown or cyclic prerequisites diagnosed before model calls. Native graph tests and integration terminal edges pass. |
| SK-07 P1 broken | Every admitted clarification must be cited. P graph puts marker in contracts/api.md; pinned, zero Questions. admit enumerates only spec/plan/tasks/data-model plus constitution for clarifications. | Adapter admission and question_gates. Scan admitted text with owner scope, keep native decisions. | Contract/research/quickstart markers each produce cited Question on consuming work. Answer clears just that gate after SK-02. Native questions unchanged. |
| SK-08 P1 broken | Successful SQLite intake can emit an unbuildable DB owner. P sqlite uses the same fake normalized DB as S; verify returns DATABASE.md criteria-missing. database_defects checks schema and contract, not the DB story's executable proof. | Adapter DB normalization plus existing Plan/Build verifier. Reuse operation-coverage acceptance validation before promotion. Native generated-store path shared. | Reject/retry this reply at intake. Valid DB criteria exercising declared operations pass native verification, build and persistence oracle. Invalid schema still rejected. |
| SK-09 P1 broken | Source realization alone can satisfy intake. P graph emits exactly one scenario check per story citing FR-001 and zero supplemental checks. All three obligations marked automated, zero Questions. | acceptance_defects and coverage/companion authoring. Require explicit additional applicable proof/disposition, preserve source realization and native proof integrity. | Reject scenario-only reply or block affected node; prove distinct boundary or interaction failure can turn red. Retain authored text and existing native AC classification. |
| SK-10 P2 broken | A feature obligation without an owner must remain actionable on affected work. P FR-099 has both story nodes listed, only first blocked, stored row has no newly created Question link. coverage runs before the fallback Question loop, which breaks at first node. | Adapter coverage/Questions; bind explicit owners, derive final report after questions settle. Native question gates shared. | Two-story missing requirement gets correct cited owner(s), consistent row/Question IDs and unaffected story state. |
| SK-11 P1 missing, plan 04 | Fixture discovery and lifecycle have no bound-root Spec Kit stage. lifecycle.IMPORT_FORMATS still mentions speckit; import_sources dispatches import; neither the stage sequence nor label/resume maps dispatch initial integration. Prototype has no uat.json. | UAT/lifecycle opted-in fixture dispatch, run-local copy, step lookup and original-run rebinding. Native kit sequence shared. | Private fixture runs init/speckit/build, source edits occur only in copied tree, resume and original-run use same pinned binding. Native stage/replay controls unchanged. Five live receipts require Ed. |
| SK-12 P2 missing | For a name absent from sources/code, interface_ledger marks source unresolved but questions() checks only markers, language and data model. P plan case has no named route/contract or existing-code ledger, zero Questions. No validation requires criteria citing interface names to cite an actual ledger entry. | Adapter ledger and acceptance validation; preserve per-feature provenance when sharing with native ownership catalog. | A criterion naming an unbound interface blocks with a citation request; explicit source name or supported existing-code name resolves it. Ordinary native ticket routing stays green. |

### Plan 03 dispositions

| Gap | Disposition | Evidence |
|---|---|---|
| SK-01 | Fixed in `2d63c7fd` | On the original review probe, a drifted reset deleted `app.py` and an in-flight contract edit allowed both stories to close. The committed tests cover changed, added and missing inputs, binding replacement, first Build drift, versioned reset and prepared-journal recovery. The tests assert application bytes, Manifest, Target HEAD/index and accepted evidence at the appropriate boundaries. The Build/CLI native controls recorded 253 passes. |
| SK-02 | Fixed in `22c5dc2a` with verification in `9fe1b10c` | The original probe returned no revisions or resets on either intake. The connected fixture now reads all three persisted ledgers and compares exact reset IDs, historic evidence, application bytes and per-copy accepted records. It injects failed candidates, interruption before publication, Git source refusal and post-commit interruption. An unchanged replay allocates no revisions or evidence. SK-04 extends this existing-story slice. |
| SK-03 | Fixed in `bcb92f0a` and `2237104c` | The original probe reset both closed stories on repeat and deleted acceptance companions on a refused seed. Tests assert no reauthoring or writes for unchanged, edited and alternate roots. Private preparation preserves native scaffolding and ignores a live edit until the drift check refuses publication. A failure before activation restores the empty seed and unchanged Target, and one retry publishes. Unchanged Commander decisions retain their exact bytes. |
| SK-04 | Fixed in `e458cf44` for the reviewed edit classes | Tests assert exact reset sets for task descriptions, dependency edits, a new feature, a revised contract, constitution edits and clarification resolution. Checkbox-only changes replace raw pins and task provenance while the semantic revision, Manifest and criterion history persist. Source/task withdrawal, renumbering and existing SQLite migration hold read-only. A scored populated store keeps `(7, Lin)` and `(42, Ed)` across a failed candidate, private snapshot restore, a prepared-publication retry and final acceptance. Active or uncheckpointed WAL pages stop before file publication. |
| SK-05 | Fixed in `cb9bd333` | Private CLI fixtures return 1 for a native database, valid Manifest, and damaged Manifest with a recognized header. Target and source hashes remain identical. A database added during authoring blocks activation and remains intact. Fresh Spec Kit SQLite and native initialization controls pass. |
| SK-06 | Fixed in `312bcb2b` | Explicit T-ID prerequisites project only between distinct owners. Intake diagnoses unknown IDs, duplicates and same-owner cycles before authoring. The storyless fixture gives each task one owner. The pinned upstream specimen retains 28 concrete tasks and records both T014 predecessors. |
| SK-07 | Fixed in `3e59cd77` | Captured research, quickstart and nested contracts produce path-and-line Questions. Feature-level gates preserve independent work and native decisions. Constitution gates include the integration node. Binary contracts remain pinned without textual Questions. Resolution by Refit is verified under SK-04. |
| SK-08 | Fixed in `354072b3` | Schema-only, malformed, dead, uncalled and vacuous operation proof fail before activation. A corrected reply passes native Plan Verify and a real greenfield Build against generated SQLite. The write check rolls back its test row. Source bytes remain identical. Installed wheel loads the updated `speckit_database` V2 prompt. |
| SK-09 | Fixed in `e60c7f58` | Before the change, all eight new cases failed on committed code. Intake now refuses scenario-only, duplicated, vacuous, constant-red, uncalled and malformed supplements, retries once with the defect and blocks only the affected story with a cited Question. A distinct FR-002 boundary check turns red against an app lacking it and green after correction, while the scenario check stays green. Refit holds a scenario-only candidate and leaves Blueprint, Manifest, criterion history, registry, pins and published output byte-identical. `speckit_accept` V2 requires one supplemental criterion per node. |
| SK-10 | Fixed in `728c876a` | Before the change, an unowned FR-099 blocked only US1, the stored row cited no Question, a story-cited FR blocked US1 instead of its citing story, and Refit accepted FR-099 with only US2 gated. Owners are now the scenario story, the citing stories or tasks, or every non-database feature node. Each ungated owner gets a distinct cited Question whose ID appears in the row, `SPECKIT.json` and the coverage report. An uncited owner stays `pending`. Refit refuses an uncovered obligation with any ungated owner and leaves Blueprint, Manifest, pins and published state unchanged. |
| SK-11 | Fixed in Plan 04, `ff725dab` | Before the change, 19 of 21 new runner tests failed and all five kits discovered as native fixtures with `{kit}` unexpanded. Spec Kit kits now copy their root to `<run>/speckit/`, dispatch `init` → `speckit` → `build`, expand `{kit}` and `{speckit_root}`, refuse invalid or grader-holding roots, keep the copy on resume and rebind it on `--original-run`. The native fixture control keeps its stage sequence. Kit `apply_change.py` accepted no run-local root and now accepts `<kit>/runs/` only. Each kit's R01 overlay reproduces its declared Refit schedule offline. |
| SK-12 | Deferred | The Plan 02 plan-only probe still identifies an unresolved interface without creating a Question. Plan 04's five cases can declare their CLI names in their authored inputs and verify them independently. General validation of interface names inferred from arbitrary criterion code has no offline proof in this slice. |
| BASE-05 | Fixed in `f4a2e8c9` | An unchanged-size, preserved-timestamp rewrite now fails acceptance in both direct and child Python checks. Failed publication preserves the previous application, per-copy passing state and existing operator caches. The correct retry publishes. Both formerly intermittent native Refit controls passed. |

SK-01 test command and result (40 passed):

```bash
.venv/bin/python -m pytest -q -n 4 tests/test_speckit.py tests/test_refit_build.py tests/test_question_gates.py tests/test_build_run.py tests/test_cli.py -k 'speckit or recovery_completes_evidenced_pass or prepared_publication or scope_reset_rolls_back_manifest or full_reset or passing_governed_gate or build_dry_run or build_reset_resets or normalize_order or question_gates'
```

Full offline run after SK-01 with `PYTHONHASHSEED=1` and six workers reported 5,187 passes,
two skips, and five failures. Every failed case appears in the regression baseline below
(BASE-01, both BASE-02 cases, BASE-03, and BASE-05).

Independent SK-03 controls passed 144 cases. The subsequent byte-preservation refinement passed
the five initial-activation and repeat-binding cases.

```bash
PYTHONHASHSEED=1 .venv/bin/python -m pytest -n 4 -q tests/test_speckit.py tests/test_config.py tests/test_question_gates.py tests/test_init_target.py
.venv/bin/python -m pytest -q tests/test_speckit.py -k 'initialized_workspace or repeat_binding'
```

The SK-02 connected fixture moved source `0d3a856e602e885cde76a7464c51029ba7225b7761ced84e9793222c043723e1`
to candidate `a65759a29d7508bd1077c113c1dc5d555d49e9ca7b4ee6d098fb91c472aff8c6`.
The expected and observed reset sets were `001-greeter-us2` and `001-greeter-us3`. Both retained
their owner IDs and advanced from revision 1 to 2. US1 stayed at revision 1. The rebuilt copy
accepted the candidate only after US3 passed. The independently built clone retained the old ID.

```bash
PYTHONHASHSEED=1 .venv/bin/python -m pytest -n 4 -q tests/test_speckit.py tests/test_refit_recovery.py tests/test_score_refit.py
.venv/bin/python -m pytest -q tests/test_speckit.py -k 'second_refit or competing_target or bound_story_refit'
```

The candidate cache regression and affected native controls passed six focused cases:

```bash
.venv/bin/python -m pytest -q -n 4 tests/test_refit_build.py tests/test_build_run.py tests/test_score_refit.py -k 'timestamp_cache or leaves_no_candidates or connected_intake_candidate_pass_fail_and_independent_copy or passing_governed_gate or score_refit'
```

SK-05 admission and native initialization proof passed 49 cases:

```bash
.venv/bin/python -m pytest -q -n 4 tests/test_speckit.py tests/test_init_target.py tests/test_init_specification.py -k 'native_specification_owner or native_database_created or sqlite_data_model_normalizes or occupied_seed or database_rejected_twice or init'
```

The SK-06 Spec Kit and native topology run passed 136 tests. The six task-focused cases passed
after adding the storyless ownership control:

```bash
.venv/bin/python -m pytest -q -n 4 tests/test_speckit.py tests/test_plan_graph.py tests/test_plan_topology.py
.venv/bin/python -m pytest -q tests/test_speckit.py -k 'task_prerequisites_project or invalid_task_dependencies or storyless_feature'
```

The SK-07 Spec Kit and native Question suite passed all 59 cases:

```bash
.venv/bin/python -m pytest -q -n 4 tests/test_speckit.py tests/test_question_gates.py tests/test_questions.py
```

SK-08 passed 296 cases across the affected database and Plan verification modules. An offline
wheel installed outside the checkout resolved Rigging, both Spec Kit prompts, the Refit adapter,
and `speckit`, `refit` and `build` help from site-packages.

```bash
.venv/bin/python -m pytest -q -n 4 tests/test_speckit.py tests/test_plan_verify.py tests/test_database_contract.py tests/test_database_changeset.py tests/test_refit_database_consumers.py tests/test_database_emit.py tests/test_database_verification.py
```

SK-04 passed 270 affected cases, including shared native Manifest, Refit and SQLite change-set controls:

```bash
.venv/bin/python -m pytest -q -n 4 tests/test_speckit.py tests/test_manifest.py tests/test_plan_graph.py tests/test_plan_topology.py tests/test_refit_build.py tests/test_refit_recovery.py tests/test_database_changeset.py tests/test_refit_database_consumers.py tests/test_score_refit.py
```

A separate temporary CLI run with fake model execution passed `init` → `speckit` → `build` →
bound-source edit → `refit` → `build` → unchanged `refit` → `score ac` → `status` →
`report manifest`. Refit reset only `001-greeter-us2`. The original application still returned
`HELLO, BOB` after intake, and the rebuilt application returned `GREETINGS, BOB`. The accepted
semantic source ID moved from `f2ae3da8940b45ec661855ba5c46dec98bd89320adb937b845f0303bdc2acf35`
to `b861940794140c9ed5f1f1271fed2d93787386e3545a1a388096175a96a993e4` only at publication.
Unchanged intake emitted zero revisions or resets and preserved the source revision ledger bytes.

## Regression baseline

Each full run collected 5,183 tests. The matching total failure counts in the historical and first review runs hide a different failed test. No difference in product or test source exists between the two revisions.

| Run | Exit | Passed / skipped / failed | Failures |
|---|---:|---|---|
| Historical merge, as recorded in the topic | 1 | 5,176 / 2 / 5 | BASE-01 through BASE-04 (02 has two cases) |
| Targeted Spec Kit and Build | 0 | 218 / 0 / 0 | 13 adapter and 205 Build tests |
| First full checkout run, six workers, inherited hash seed | 1 | 5,176 / 2 / 5 | BASE-01, both 02, 03, 05 |
| Final full checkout run, six workers, PYTHONHASHSEED=1 | 1 | 5,177 / 2 / 4 | BASE-01, both 02, 03 |
| P, offline temporary Targets | 0 | See matrix | Intentional rejected operations are observed inside the script |
| Current wheel build, offline install, installed help and prompt lookup | 0 | See replay | Cached Hatchling used only for build |

| ID and disposition | Failed pytest node / evidence | Owner, control and passing condition |
|---|---|---|
| BASE-01 P2 inherited | `tests/test_diagnose_cli.py::test_help_documents_every_form` expects “One LLM call” in diagnose help. Both trees fail. | Diagnose CLI/help contract. Reconcile the documented behavior and help assertion. |
| BASE-02 P2 inherited | `tests/test_cli.py::TestHelpAndVersion::test_uat_git_lock_does_not_change_report_status_and_is_reported[0]` and `[1]` expect no index.lock on stdout. Both trees print the stale lock cleanup path. | UAT CLI checkpoint reporting; validate both report exit codes against the agreed stale-lock contract. |
| BASE-03 environment | `tests/test_packaging.py::test_sdist_walks_only_explicit_release_inputs` cannot import Hatchling from the checkout venv on either tree. Same test passes with the cached build backend on PYTHONPATH. | Packaging environment. Supply the build dependency in the release test environment and rerun the sdist boundary check. |
| BASE-04 P2 intermittent, inherited | `tests/test_plan_repair.py::test_citation_repair_may_rewrite_a_multi_line_declaration[Cite: sources/spec.txt:1\nCite: sources/spec.txt:2\n]` rejects a legal replacement. The one-citation control passes. Reproduced independently on HEAD (seed 1) and archived merge (seed 5); full seeded run passed this case. | Plan repair/citation validation. Require identical repair, bytes and verifier verdict across seeds and temporary paths. Seed alone is insufficient to force the failure. |
| BASE-05 P1 intermittent, reproduced at merge | `tests/test_refit_build.py::test_connected_intake_candidate_pass_fail_and_independent_copy` expected failed candidate exit 1, observed 0 at line 66. Of five standalone repeats per tree, two failed on reviewed HEAD and one at the merge. Cause unverified. | Native Refit/Build candidate execution and criterion measurement. Retain this discriminator: wrong candidate returns 1, baseline files and copy state survive, correct retry publishes once and clone catches up. Isolate the intermittent cause before using the control as release proof. |
| BASE-06 P2 intermittent, reproduced at `b8aedf21` | `test_provider_runs_in_its_own_process_group` can see a broken pipe when its fake shell writes one line and exits before Drydock writes the prompt. It passed on isolated checkout rerun. Waiting for the fake provider to exit immediately after creation forced the same failure on the archived baseline. | Deferred. The provider adapter is outside Plan 03 and the process-group contract requires a fake provider that consumes stdin. |

Plan 03 pre-change verification used the unmodified `b8aedf21` checkout and a separate Git archive of
that commit. The focused Spec Kit, Build, Refit and Score suite reported 290 passes and two failures.
Both failures reproduced in the archive on one of three paired runs. The second test,
`test_build_leaves_no_candidates_after_publish_or_failure`, fails under the same condition as
BASE-05. A deterministic archive probe rewrote `product.py` from `return 1` to `return 2` with
identical length and preserved mtime. With the pretest's `.pyc` present, verification accepted
and published `return 2` against the `value() == 1` criterion. Removing that cache before
verification made the same candidate fail and preserved published `return 1`.

The full offline run after SK-02 reported 5,219 passes, three skips and four failures. Supplying
the cached Hatchling backend cleared BASE-03. Remaining failures were BASE-01, both BASE-02 cases,
and BASE-06. The branch also gained concurrent commit `40c68003` for the UAT repair loop before
SK-02. That commit contributes its own offline tests to the new collection total.

Plan 03 exit run at `dd0835a0` (SK-01–SK-10 closed), six workers, PYTHONHASHSEED=1: 5,266 passes,
three skips and six failures. Five are BASE-01, both BASE-02 cases, BASE-03 and BASE-04. The sixth,
`tests/test_plan_repair.py::test_invalid_citation_repair_preserves_a_successfully_repaired_sibling`,
failed with the BASE-04 case in one of three isolated reruns and passed in the other two. Plan
repair is untouched by plan 03, so it is recorded with BASE-04 as an intermittent inherited
failure. The bound initial build → source edit → Refit → rebuild → unchanged Refit fixtures in
`tests/test_speckit.py` passed (88 cases) after SK-09 and SK-10. Native controls: 597 affected
cases after SK-09 and 264 after SK-10 passed, and the UAT, lifecycle, CLI and QuarterDeck suites
passed except BASE-02. The plan 04 gate is satisfied, with SK-12 deferred.

After SK-11, an offline `uv build --wheel` installed into a clean virtual environment served
`speckit_accept` `20261202 V2` from site-packages, exposed `Lifecycle.speckit` and
`UATFixture.speckit`, and printed `speckit` and `uat` help.

Plan 04 exit run at `17480d8a`, six workers, PYTHONHASHSEED=1: 5,294 passes, three skips and four
failures, all inherited (BASE-01, both BASE-02 cases and BASE-03).

Inherited failures closed 2026-12-02. BASE-01 and BASE-02 were stale assertions superseded by
recorded contracts: diagnose help (`2b8f03e3`) and stale kit-lock clearing (uat memory
2026-11-22). Both tests now assert the current contract. BASE-03: `hatchling` joined the `dev`
extra. BASE-04 was a product defect: same-size, same-mtime Blueprint rewrites returned a cached
acceptance parse. The parse caches are now keyed on content, and a deterministic regression covers
this. BASE-06: the fake provider consumes stdin. Full run, six workers, PYTHONHASHSEED=1: 5,300
passes, three skips, zero failures.

## Replay

From the reviewed checkout, run the following. The probes import the repository's fake acceptance writer, supply fake builders, run real subprocess criteria and create disposable applications. Their printed observations include deliberately broken baseline behavior. Compare stdout with the matrix when judging a later fix.

```bash
cd /home/barlo/projects/drydock
git status --short --branch
git merge-base --is-ancestor 11db5345 HEAD
git diff --stat 11db5345 25bc9a3a
export PATH="$PWD/.venv/bin:$PATH" PYTHONPATH="$PWD/src"
python -c 'import drydock,sys; print(sys.version, drydock.__file__)'
python -m pytest -n 4 -q tests/test_speckit.py tests/test_build_run.py
PYTHONPATH="$PWD/src:$PWD/tests" python design/plans/speckit/review_probe.py
python -m pytest -n 6 -q
PYTHONHASHSEED=1 python -m pytest -n 6 -q
```

For merge comparison, use the same interpreter and point PYTHONPATH at the archived sources. Some cases vary across invocations. Preserve failed IDs and assertion output as well as totals.

```bash
checkout=$PWD
snapshot=$(mktemp -d)
git archive 11db5345 src tests pyproject.toml Rigging prompts model_config.jsonl | tar -x -C "$snapshot"
for tree in "$checkout" "$snapshot"; do
  (
    cd "$tree" || exit 2
    export PYTHONPATH="$PWD/src"
    PYTHONHASHSEED=5 python -m pytest -q \
      tests/test_cli.py::TestHelpAndVersion::test_uat_git_lock_does_not_change_report_status_and_is_reported \
      tests/test_diagnose_cli.py::test_help_documents_every_form \
      tests/test_packaging.py::test_sdist_walks_only_explicit_release_inputs \
      tests/test_plan_repair.py::test_citation_repair_may_rewrite_a_multi_line_declaration
    for seed in {1..10}; do
      PYTHONHASHSEED=$seed python -m pytest -q tests/test_plan_repair.py::test_citation_repair_may_rewrite_a_multi_line_declaration || break
    done
    for trial in {1..5}; do
      python -m pytest -q tests/test_refit_build.py::test_connected_intake_candidate_pass_fail_and_independent_copy
    done
  )
done
```

Template inspection requires one copy of the pinned tag. Only the fetch requires network. Templates contain placeholders and are parsed here as structural specimens. They were never submitted to a model.

```bash
upstream=$(mktemp -d)
git clone --depth 1 --branch v0.0.90 https://github.com/github/spec-kit.git "$upstream"
git -C "$upstream" rev-parse HEAD
python - "$upstream/templates" <<'PY'
import sys
from pathlib import Path
from drydock import speckit as s
templates = Path(sys.argv[1])
spec = (templates / "spec-template.md").read_text()
print([(x.number, len(x.scenarios)) for x in s.parse_stories(spec)])
print(len(s._OBLIGATION_RE.findall(spec)))
print(len(s.parse_tasks((templates / "tasks-template.md").read_text())))
print(s.parse_technical_context((templates / "plan-template.md").read_text()))
PY
```

The wheel replay uses the cached Hatchling environment found on the review machine. An environment with Hatchling and the runtime dependency wheels available offline can supply the same inputs.

```bash
wheel_dir=$(mktemp -d)
backend=/home/barlo/.cache/uv/archive-v0/iby7GtTYdk498jg5aeJnM/lib/python3.12/site-packages
PYTHONPATH="$backend" .venv/bin/python -m hatchling build -t wheel -d "$wheel_dir"
.venv/bin/python -m venv "$wheel_dir/env"
(
  cd "$wheel_dir" || exit 2
  unset PYTHONPATH
  uv pip install --offline --link-mode copy --python env/bin/python ./*.whl
  env/bin/drydock speckit --help
  env/bin/python -c 'import drydock; from drydock.paths import get_rigging_root; from drydock.prompts import load_prompt; print(drydock.__file__, get_rigging_root(), [load_prompt(k).name for k in ("speckit_accept","speckit_database")])'
)
```

**Handoff.** Each blocking row has a reproducer and a passing condition. Plan 03 can begin from these observations. Plan 04 depends on a passing bound-source revision, failed-candidate recovery, publication and unchanged replay. Ed's five live baseline and Refit runs remain the operator evidence gate. This review requires no new design decision.
