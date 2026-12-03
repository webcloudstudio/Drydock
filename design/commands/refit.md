# MEMORY: drydock refit

| Field | Value |
|---|---|
| Version | 2026-11-17 V13 |
| Description | Turn a change to a built Target into ordered work the build implements. |
| Route | refit |
| Modules | `refit.py`, `refit_speckit.py`, `refit_build.py`, `refit_measurement.py`, `refit_ticket.py`, `refit_records.py`, `refit_transaction.py`, `specification_lineage.py`, `normalized_ticket.py`, `change_ticket.py`, `manifest_edit.py`, `lineage.py`, `refit_governing.py`, `criterion_history.py`, `refit_conflicts.py`, `refit_integration.py`, `refit_routing.py`, `service_contracts.py` |
| Prompts | `refit_conflict_review.md`, `refit.md`, `refit_change_set.md`, `refit_sources.md`, `refit_sources_route.md` |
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

- `2026-11-12` · Refit is Copy App (UAT only) → Pretest App → Patch App → Score App. Pretest uses
  the recorded last passing acceptance run: if the code changed since that run, Refit stops and
  asks for `drydock score ac`; it never patches an app whose AC are not known to pass. Refit never
  rebuilds working code to obtain a passing record. Cost when broken: days of full LLM rebuilds
  of code that already worked, each a new failure surface unrelated to the patch.

## Details

### Current contract

`2026-12-03` · Change-set replies pass through `acceptance.repair_acceptance_markers` before `_change_set_reply` parses them, so an omitted `=== END AC <id> ===` is closed instead of spending the retry. See [acceptance criteria](../topics/acceptance_criteria.md).

`2026-12-03` · The private candidate publication gate excludes vacuous and prepassed criteria from governing proof and records their verification classifications. Passing publication still requires usable pinned evidence. See [Build](build.md#current-contract).

`2026-12-02` · `drydock refit <Target>` captures the bound Spec Kit tree for versioned Python
Targets. Story edits, new features, task intent and edges, feature contracts and governing or
clarification changes yield scoped Core revisions and Manifest resets. Refit preserves known
block numbers and non-Spec Kit decisions, and journals the candidate artifacts together. The
binding stores the semantic source ID and raw inventory identity. Checkbox-only intake refreshes
raw pins and task provenance with no new executable revision. Withdrawal, ambiguous renumbering,
stack changes and existing SQLite model, plan or contract changes require review. Build owns the
per-copy `speckit_accepted_source` in `refit/builds/<id>.json` and advances it with passing
publication. Proof is recorded under SK-02 and SK-04 in the
[Spec Kit gap register](../plans/speckit/review-results.md).

### Lessons from FxRates_RefitSuite (2026-11-14 → 2026-11-17)

Run `20261105.034406` passed R01–R12 (115 steps, execution and acceptance PASS) on `2a7157b`,
codex `gpt-5.6-luna`, finished 2026-11-17T14:03Z. Cleanliness is not yet diagnosed. Findings
RS-01..RS-17 are in [the Target memory](../skills/ddk-uat/targets/FxRates_RefitSuite.md).

1. **Inventory every consumer before the first fix to a new artifact shape.** The AC-less
   DATABASE split ticket (RS-09) broke three plan invariants: a criterion per story, one owning
   story per Blueprint, one Blueprint per story. RS-10 → RS-13 found them one UAT run at a time,
   each fix failing at the next gate.
2. **A refit test runs the gates build runs next.** Tests asserted refit exit 0, never
   `version_preflight`, `graph.save` or the block scheduler on refit's output (RS-12, RS-13, RS-15).
3. **Fixtures are real.** Untyped Manifests skip the block scheduler (RS-12, RS-13). Canned model
   replies written against the validator always agree with it (RS-16). Use typed Manifests and
   recorded replies.
4. **Nothing writes a ticket after readiness is decided.** RS-10 → RS-15 each added a write after
   the verdict. Order is Write -> Verify -> Plan, and Plan emits Manifest rows only.
5. **Drydock derives what it can validate.** The model never authors a closed grammar such as
   `Compatibility`. It writes SQL and a store AC; Drydock derives `## Contract Changes` (RS-16).
6. **A prompt requests only what the module consumes and names only what it injects.** RS-17
   refused over `BLUEPRINTS_CONTRACT.md`, never supplied, for a ticket rewrite that was discarded.
   Refusals are nondeterministic: one passing run is weak proof.
7. **A schema change is never folded into a behavior story.** Build generates persistence only
   from a step implementing `DATABASE.md`, so the fold (RS-11 → RS-13) was wrong in principle
   (RS-14). Change sets replaced it.
8. **Process.** Diagnosis ran at low effort and patched the failing gate. `/ddk-uat` prompt V14
   now keeps a gate chain, repairs gates in order, simulates downstream consumers, replays the
   failing step and escalates a fix-on-fix chain to Ed ([ddk-uat](../skills/ddk-uat.md)).

### Current contract

`2026-11-19` · Refit verification commits and fingerprints the same staged fixture inventory as Build. Both exclude generated Python cache paths, including caches tracked in an older Target commit. See [Acceptance criteria](../topics/acceptance_criteria.md) for evidence reuse.

`2026-11-17` · **No migration ledger.** The per-operation `blueprint/migrations/MIGRATION-*.md`
records are removed: no writer (Refit tickets, direct `DATABASE.md` edits, source refit) and no reader
(`staged_operation_ids` in the reset closure, `mark_migrations_built` in build). A schema change is a
change set on a `DATABASE.md` ticket. Ticket records were never marked built, because change-set
stories implement the ticket rather than `DATABASE.md`, so a later direct edit would have read them as
staged and widened its resets. A direct edit's resets come from the operation fingerprint delta alone.
`DATABASE.md` template and `BLUEPRINTS_CONTRACT.md` (V46) no longer describe the ledger. Proof:
`test_change_set_is_written_before_verify_and_plan_never_edits_it` asserts no `migrations/` (red before).

`2026-11-15` · **A stored-schema change also routes to `DATABASE.md`.** An inbox request whose prose adds, drops, renames or alters a column, table or index (`refit._SCHEMA_CHANGE_RE`) gets a `DATABASE.md` ticket beside the behavior owner's ticket when `DATABASE.md` is in the ownership catalog. Acceptance blocks stay with the owner they name; the DATABASE ticket may carry none. No other block can change generated schema or the managed store. Proof: `tests/test_refit_routing.py::test_inbox_schema_change_also_routes_to_database_owner` and the behavior-only neighbor. Live UAT (FxRates_RefitSuite R09, RS-07) unverified.

*Superseded 2026-11-17 by RS-17: Plan never rewrites a ticket.* `2026-11-15` · **The model writes `## Amended Sections`.** For an `amending` ticket the refit prompt (`prompts/refit.md` 20261115 V1) has the model list existing parent headings the change alters. An input ticket without the section is never a `REFIT_ERROR`. Code checks listed headings exist when the ticket is rendered (`change_ticket.validate_amended_sections`). Inbox tickets carry no such section. Proof: `tests/test_prompts.py::TestRefitAmendedSectionsContract`. Live UAT (FxRates_RefitSuite R03, RS-06) unverified.

`2026-11-17` · **Plan emits Manifest rows only (RS-17).** The ticket is final when Plan runs (Write -> Verify -> Plan). `prompts/refit.md` (20261117 V2) asks only for `=== MANIFEST_ROWS ===` from the job block, the ticket and the parent spec. It names no input the assembly does not inject: no `BLUEPRINTS_CONTRACT.md` scope sentence, no `MANIFEST_CONTRACT`, no ticket header or `## Amended Sections` rewrite. A missing contract file, Manifest, story id or heading is never a refusal. `REFIT_ERROR` is reserved for a ticket that contradicts its parent or itself (`conflict`, `insufficient-specification`). `_parse_refit_output(text) -> (rows, error)` ignores any other block; the unreachable ticket write is removed (Plan only ever receives normalized tickets, so the rewrite was always discarded). Proof: `tests/test_prompts.py::TestRefitAmendedSectionsContract::test_plan_prompt_asks_only_for_rows_from_supplied_inputs` (fails on the V1 prompt), `tests/test_refit.py::TestParseRefitOutput`, `::test_plan_reply_with_rows_only_conforms_and_leaves_the_ticket_as_verified`.

`2026-11-17` · **Refit is Write -> Verify -> Plan; a DATABASE contract is derived, never authored (RS-16).** Patent order (`patent_refit.md` §2.5-2.7): a ticket is complete before readiness is decided, and Plan never edits a ticket. **Write** (`_author_change_sets`, before `refresh_readiness`): each pending, registered, unintegrated ticket amending a `DATABASE.md` that declares tables gets its change set. The model (`prompts/refit_change_set.md`) writes only `## Change Set` SQL and at least one store `=== AC` block. Drydock dry-runs the SQL on an in-memory store built from baseline plus built and earlier unbuilt change sets, and writes `## Contract Changes` from the store delta (`database_changeset.derive_contract_changes`): changed table sections (added/renamed/dropped/altered columns, composite `UNIQUE`/`INDEX` bullets) and each Access Pattern on a changed table whose Input or Output changes, with `Compatibility | rebuild`. An Output naming every non-key column returns the whole row and gains an added column (bare caller type). Write Inputs never gain one. Refused with the accepted form: CREATE/DROP TABLE, dropping a column an Input/Match/Order uses, a one-column non-unique index, SQL SQLite rejects. One retry restates the exact refusal. A ticket already carrying SQL and AC is re-derived with no model call, and is rewritten only when the derivation differs. The rewrite is versioned (`sync_registry`) before Verify. **Verify** (`refit_ticket.verify_ticket`): a change-set ticket without SQL is PROPOSED `change set not written`; without its own AC it is PROPOSED and never borrows a split sibling's verdict (the RS-10 borrow remains for a prose-only `DATABASE.md`). **Plan** (`_conform_tickets`): Manifest rows only; the conform prompt states the change set is final. A split ticket is held `proposed` while a pending sibling is not READY_TO_BUILD (`_hold_unready_split_siblings`). RS-15's post-Plan settle stays as a guard. Proof: `tests/test_refit.py::test_change_set_is_written_before_verify_and_plan_never_edits_it` (a model `Compatibility | output adds source` is ignored), `::test_change_set_without_store_ac_is_retried_with_the_refusal`, `::test_broken_change_set_sql_fails_after_one_retry_and_nothing_is_planned`, `::test_a_written_change_set_is_rederived_without_a_model_call`, `::test_change_set_without_its_own_ac_cannot_borrow_a_siblings_verdict`, `::test_a_split_ticket_waits_for_an_unready_sibling`, `tests/test_database_changeset.py` derivation cases, `tests/test_build_run.py::test_a_derived_change_set_serves_its_store_ac_through_generated_persistence` (the store AC passes through generated persistence; with the RS-14 model-authored table-only contract it fails `'RatesGetOutput' object has no attribute 'source'`). All six refit tests fail on the pre-change code.

`2026-11-17` · **Conform rewrites are settled inside Refit (RS-15).** After a clean conform and checkpoint, `refit_target` calls `_settle_conformed_revisions`: `sync_registry` versions any ticket Conform rewrote, `refresh_readiness` re-verifies it, and a pending story on a non-READY ticket raises `SpecificationError` naming the ticket and reason. Invariant: no ticket leaves Refit READY_TO_BUILD on a revision older than its file. Proof: `tests/test_refit.py::test_conformed_database_change_set_stays_ready_to_build` (runs `version_preflight`, the build gate; red before the fix with the R09 error).

`2026-11-16` · **A `DATABASE.md` ticket is a change set (RS-14).** *Superseded 2026-11-17 by RS-16: the model writes SQL and AC in the Write step, Drydock derives `## Contract Changes`, and Conform no longer handles change sets.* When `DATABASE.md` declares tables, Conform requires the reply's ticket to carry `## Change Set` (fenced `sql`, standard SQL preferred), `## Contract Changes` (fenced `markdown` replacement `DATABASE.md` sections by exact heading; new `## `table`` or `### <Access Pattern>` headings are added) and at least one `=== AC` block (`_change_set_sections`). The SQL is dry-run on an in-memory store built from baseline plus built change sets and must leave every table's columns equal to the effective contract (`database_changeset.validate_change_set`). A refusal reruns the call once with the defect stated; a second refusal fails the ticket. The sections are written into the normalized ticket (`_write_change_set`, replacing `## Contract Delta`); `DATABASE.md` is never edited. A prose-only `DATABASE.md` (no tables) keeps the ordinary path. Conform calls run with `show_text=False`: stdout carries `[retry]` and per-ticket results, never tool activity (2026-11-17), never the raw reply (kept in `logs/`). Proof: `tests/test_llm.py::test_show_text_false_withholds_activity_and_reply`, `tests/test_refit_routing.py::test_database_change_set_with_its_own_ac_still_rides_with_its_feature`.

`2026-11-14` · **A free-form request with several owners is split.** When a raw inbox request (no `Amends`, not a normalized ticket or Blueprint edit) names routes, Cores or interfaces of several distinct committed owners, Refit writes one normalized ticket per owner (`_normalize_source_tickets`). Each ticket keeps the full request prose, adds a `## Split Scope` instruction naming its owner and sibling tickets, and carries only the AC blocks attributed to that owner by named route, Core, interface or URL literal. No AC is duplicated, so build order cannot make one owner's AC race another's implementation. An AC block naming no owner or several stops the request before registration. Exception (2026-11-15, RS-09): a block naming `DATABASE.md` and exactly one other owner goes to the other owner, since store seeding is a dependency and the AC proves behavior; the DATABASE ticket may carry no AC (`::test_inbox_schema_ac_seeding_the_store_goes_to_behavior_owner`). That split ticket takes its sibling's readiness verdict at Verify (its store AC is written at Conform) (`refit_ticket._split_sibling_with_criteria`), and its pending story is folded into the behavior sibling's story, which then implements both tickets and closes on both tickets' AC (`refit._fold_database_split_stories`, RS-11/RS-14), after which computed story blocks are renumbered contiguously from 1 (`refit._compact_story_blocks`, RS-12, `::test_folded_database_split_leaves_contiguous_computed_blocks`); the folded two-ticket story is the one exception `plan_graph.verify_graph` admits to one specification per story (`plan_graph.folded_database_split`: same-slug `changes/TICKET-*` names, exactly one non-`-DATABASE` ticket, RS-13, `::test_folded_database_split_story_passes_the_block_scheduler`); `plan verify` requires a criterion per story and one owner per Blueprint, so a separate AC-less DATABASE story is refused (`::test_acless_database_split_story_folds_into_behavior_story`). Provenance: `drydock_source_ref: <file>#<sha12>@<owner>`, shared prefix across siblings. A single owner keeps the 1:1 path; unknown or ambiguous routes still stop. Proof: `tests/test_refit_routing.py::test_inbox_splits_free_form_request_one_ticket_per_owner`, `::test_inbox_split_stops_when_an_ac_names_no_single_owner`. Live UAT (FxRates_RefitSuite R04) unverified.

`2026-11-14` · Inbox ownership uses the committed Core catalog: named Cores and declared interfaces identify owners; unknown or ambiguous matches stop before ticket registration. Blueprint word overlap never grants ownership. Explicit `Amends` remains an operator selection. First Refit bootstraps Manifest-owned Cores before inbox routing. Verification: `tests/test_refit_routing.py` inbox regressions; live UAT remains unverified.

`2026-11-14` · A direct Core revision and a ticket first registered in the same Refit are
processed together. An already-active ticket still holds the direct edit. If conformance fails,
Refit reports its restored Manifest and ticket changes as rolled back; committed input revisions
remain reported. Proof: `tests/test_refit_intake.py::test_simultaneous_direct_edit_and_new_ticket_are_both_planned`
and `tests/test_refit.py::test_failed_conformance_reports_restored_manifest`. Live UAT remains unverified.

`2026-11-14` · **A reopened story keeps its block.** A story with build evidence (`evidence:`) that
Refit sets back to pending stays in its block number. Only never-built pending stories are
regrouped (`plan_graph.group_blocks` with `preserve_existing`, `PlannedStory.built`). Before this a
wholly reopened block was renumbered after the ticket blocks and left a gap, and the Manifest no
longer parsed (FxRates_RefitTest F12 2026-11-14: blocks 5 and 6 moved to 12 and 13). Proof:
`tests/test_plan_graph.py::test_reopened_blocks_keep_their_numbers`.

`2026-11-14` · **Refit never leaves a Manifest that does not parse.** After its writes
`refit_target` parses `MANIFEST.md` (`refit.manifest_problem`). On failure it restores the
Refit-owned files and reruns once. A second failure restores again, writes an `invalid manifest`
environmental blocker owned by `refit <Target>` and exits 1. Proof: `tests/test_refit.py`
(`test_invalid_manifest_is_restored_and_refit_reruns_once`,
`test_manifest_invalid_twice_restores_it_and_blocks`). Unproved: the rerun re-derives a DATABASE
contract reset (only a direct Blueprint edit is tested; see Actions).

`2026-11-13` · **A DATABASE contract change resets every declared caller.** When a `rebuild`
operation's caller contract changes, `refit._database_reset_ids` resets the stories whose single
Blueprint cites it in `## Database Interface` *or* names its repository operation (`rates.upsert`)
in the header `Consumes` row, plus their dependency closure and the DATABASE owner. Callers of
unchanged operations keep their state. Before this only `## Database Interface` counted, and
planned FxRates Blueprints declare their calls only in `Consumes`, so F12 reset the DATABASE owner
alone (FxRates_RefitTest 20261105.034406, 2026-11-13). Proof:
`tests/test_refit_database_consumers.py`. Open: planning does not require a
`## Database Interface` section on a Blueprint whose `Consumes` names a repository operation
(see Actions).

`2026-11-13` · **`refit integrate` resolves Refit's own blocker.** The stop gate admits
`drydock refit integrate <Target> <Core> --ticket <ID>` as owner of a `BLOCKERS.md` owned by
`refit <Target>` with only decision blockers; success settles the file. Plain `refit`, other
owners and environmental blockers keep the gate. Before this the prescribed command was refused by
the blocker that prescribed it (FxRates_RefitTest F10 2026-11-13). Proof:
`tests/test_process_stop.py::test_refit_integrate_runs_past_the_refit_decision_it_resolves`.

`2026-11-12` · **Refit shows owed work, not only Build.** `drydock refit` reopens every closed
story whose Blueprint has a later recorded revision than a passing build satisfies
(`refit._reopen_owed_revisions`, printed as `[reset:drift]`). It uses the rule Build already
applied at start (`refit_build.owed_block_updates`, shared by `BuildPublication.reconcile_manifest`).
Pure integration stays satisfied, so it reopens nothing. Refused (held) edits stay closed.
The Manifest is shared by all copies, so Refit reopens only what every passing copy owes. A copy
that only lags another is still caught up by its own build. Reason:
integration drops the Core's `applied_specs` record, so the file-hash drift check cannot see a
later direct edit of that Core. Before this, `refit` reported `1 revised, 0 reset`, `status --ready`
said nothing was buildable and the edit was never built or measured (FxRates_RefitTest F09
2026-11-12, `FAIL: not existing behavior`; F10 has the same shape). Proof:
`test_refit_reopens_story_for_direct_edit_after_integration` and
`test_refit_reopens_story_after_integration_with_pending_direct_edit`.

`2026-11-12` · **Only a contract change reaches dependents (Ed directive; supersedes the 2026-09-22
cascade for non-DATABASE Blueprints).** A Blueprint with `## Service Contracts` resets its owner
plus consumers whose pinned contract changed (`service_reset_ids`). A Blueprint without one resets
only its owner: implementing blocks, their children and reopened parent features
(`refit.owner_reset_ids`). Dependents keep their state: their recorded results stand while nothing
they depend on changed, and Build does not re-run them (Ed, 2026-11-17; see [build](build.md)).
`DATABASE.md` keeps its per-operation policy.

`2026-11-12` · **Run each check once per code change (Ed directive).** Before a step, a criterion
with a recorded `execution` or `existing_behavior` result for the same build, criterion revision,
verification environment and `last_passing_commit` is not run again (`BuildPublication.known_baselines`,
`build_baseline.observe_build_baselines(known=...)`). Its `existing_behavior` row is still written,
with `reused_from` (source event id), `measured_run_id` and the source `measurement_runs`, so
supersession conflict analysis keeps its traces (`refit_conflicts` matches traces by
`measured_run_id`). New or revised criteria run before and after every step. At publish,
`finish()` reuses the passing verification's results and gates when the candidate's files equal
`measured_files`, and reruns only when the epilogue changed files. A reused final candidate keeps the step's conflict decisions (no second review); its `execution` rows carry `reused_from`, `measured_run_id` and `measured_commit`, and conflict radius matches traces by `measured_commit`. Proof: `test_unchanged_final_candidate_keeps_its_conflict_decision` (FxRates_RefitTest F02 2026-11-12 failed `Final candidate failed independent governing verification` because the re-review on reused results found no traces and dropped the 100→200 retirement). `drydock build` prints
`time: agent … · checks … (runs, checks, reused) · other …` (`run_stats.py`).


### Current contract

`2026-11-12` · **Pretest from the record.** `BuildPublication` refuses when application HEAD or
files differ from `last_passing_commit`; the message names that commit and directs the operator
to commit and run `drydock score ac`. A whole-Target `score ac` with every AC PASS/PREPASSED and
no unreadable acceptance calls `refit_build.record_verified_pass`, which records HEAD, files,
directories and environment digests only for a clean committed tree. Score App excludes
superseded AC through the existing governing-set selection.

`2026-11-11` · Measurement files remain execution-owned:
`refit/traces/<measurement-run-id>/measurement.json`. Passing criterion execution events cite
those IDs in `measurement_runs`; criterion IDs are not directory names. The FxRates F03 checker
now follows the latest matching passing execution's references, verifying criterion revision,
build ID, execution attempt, application commit, execution phase, KNOWN confidence and observations.
No acceptance condition is removed. Private fixtures reject absent/unlinked, mismatched and empty
records. The published FxRates run contains four limit-criterion measurement records; its F03
failure came from the checker's incorrect path, not missing producer output. Published evidence
is unchanged. Kit repair commit: `32e9de6`; all 21 private kit tests pass.
Live verification remains Ed's action.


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

**Decision (Ed, 2026-11-07): Refit is tested in FxRates_RefitTest only.** The other nine kits get
no Refit phases. One Refit input per phase, so every intake path and each supersession is
observed separately. Go has no Refit test bed yet (G1–G2). Branch-only and fault-injection cases
stay private. `KIT Fnn` = authored in that phase, not yet run.

| ID | Item | Phase | Old | Status |
|---|---|---|---|---|
| **Intake — the four entry paths** |||||
| I1 | Modified Blueprint: one Core revision, no ticket | F01 | F01 | LIVE (run 20261105.034406) |
| I2 | Freeform inbox request routed to its root Core | F02 | F02, P01 | LIVE (same run) |
| I3 | Conformed ticket, `refit add` file, fixed `--request-id` | F03 | intake | KIT F03 |
| I4 | Unconformed ticket via stdin: PROPOSED, no story | F04 | C10 | KIT F04 |
| I5 | Same ticket revised with acceptance: READY, built | F05 | C10, C11 | KIT F05 |
| I6 | `refit route` exact match / vague query, read-only | F03 | P01, P02, M07 | KIT F03 |
| I7 | Direct edit while a ticket is active: tickets rolled in (LOGICAL_DELETE), Core rebuilt | F10 | E03 | KIT F10, RefitSuite R10 |
| I8 | One request across two Cores, retry idempotent | Priv | P08, E01 | PRIV (verify) |
| **Supersession** |||||
| S1 | 100 retired by 200 (freeform ticket) | F02 | F04 | LIVE (same run) |
| S2 | 200 retired by 50 | F06 | F05 | KIT F06 |
| S3 | 50 retired by 25; exactly three retired; 100 never re-runs | F07 | F05 | KIT F07 |
| S4 | Compatible overlap (limit parameter) retires nothing | F03 | C07 | KIT F03 |
| S5 | Later failing / unrelated regression cannot retire | Priv | C04, C05 | PRIV (verify) |
| S6 | Ineligible pair never reviewed | Priv | C06 | PRIV (verify) |
| S7 | Malformed review reply | Priv | C08 | PRIV (verify) |
| S8 | File-write overlap branch | Priv | C13 | TODO |
| S9 | Same-step later order (claim 5) | Priv | C02a, C03 | TODO |
| S10 | Existing-behavior flag true | F09 | C14 | KIT F09 |
| **Integration and copies** |||||
| N1 | Integrate four tickets: LOGICAL_DELETE, identities kept, no replay | F08 | F06 | KIT F08 |
| N2 | Lagging copy B and clone C catch up; retirements match | F00, F13 | F07 | KIT F13 |
| N3 | Invalid selections refused | Priv | E04 | PRIV (verify) |
| **DATABASE** |||||
| D1 | Storage-only edit resets no caller | F11 | D05 | KIT F11 |
| D2 | Contract edit owes its consumer only | F12 | D06, P04 | KIT F12 |
| D3 | Incompatible schema edit refused; state and store kept | F14 | D04 | KIT F14 |
| D4 | Malformed contract / unknown pin | Priv | P05, P07 | PRIV (verify) |
| **Measurement** |||||
| M1 | Single-Core step KNOWN with observations | F03 | M01 | KIT F03 |
| M2 | Deleted elements, multi-Core POSSIBLE, rollup | Priv | M02–M06 | TODO (claim 3 labels unimplemented) |
| **Go** |||||
| G1 | Go Refit sequence | none | C-G01..03 | TODO — no Go test bed |
| G2 | Go native measurement limitation | none | §10 | TODO — no Go test bed |
| **Recovery** |||||
| R1 | Rename, duplicate IDs, operator files, interrupted ops, finite stops | Priv | E02, E08–E13 | PRIV (verify) |
| R2 | Deleted Core; concurrent intake lock | Priv | E06, E07 | TODO (caveats open) |
| **Release** |||||
| X1 | Repeat fresh; installed wheel | — | §13.7 | TODO |
| X2 | PostgreSQL isolation or explicit restriction | — | §8 | TODO |

Uncertain frozen expectations, which a live run decides: F12 assumes Refit maps the
`rates.upsert` contract change to the Loader story through the Feature's Database Interface;
F13 assumes `build --build-dir` leaves copy A's default directory unchanged; F14 accepts refusal at
either refit or build.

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
- **Direct edit with active tickets** (Ed, 2026-11-15). `drydock refit` rolls every active
  ticket on the edited Core into it before anything else reads the Core
  (`refit._absorb_direct_edits` → `refit_integration.integrate_tickets_locked`, reason
  `direct Core edit`). Each ticket is appended under
  `## Integrated ticket <stem> (<id>, created <received_at>)` with a builder note, its lifecycle
  becomes LOGICAL_DELETE, and its Manifest story becomes `closed/implemented`
  (`manifest_edit.close_ticket_stories`), built or not. The Core story reopens through the owed
  revision rule and builds the appended text. Result line `[integrated]`. Derived
  `blueprint-diff` and `blueprint-comment` tickets do not count as attached work. The former
  refusal (`attached_refusal`) remains only as a guard for a ticket and an edit recorded in the
  same sync. Proof: `test_refit_intake.py::test_direct_edit_with_active_ticket_integrates_it_into_the_core`,
  `test_refit_integration.py::test_refit_integrates_built_ticket_into_direct_edit_and_reopens_story`.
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

`2026-11-15` · **Queued tickets on one Core build in one Build Step (Ed directive; `/home/barlo/projects/patents/patent_refit.md` §4,
§6; supersedes the 2026-10-26 successive-ticket rule).** `refit_ticket._append_story` gives a new
ticket the block and prerequisites of the unbuilt earlier tickets on its Core, and depends only on
the nearest ticket whose block has started. `plan_graph.group_blocks` always merges unbuilt
`<Core>_refit_<NNN>.md` stories of one Core, regardless of `block_min_savings` or the target size;
exceeding the absolute limit raises. Ordinals keep their order. Conflicting AC inside one step
never passed on existing software, so Stage 4 cannot supersede either; the step repairs and fails.
*Broken:* FxRates_RefitSuite R07 2026-11-15 built blue and orange in blocks 12 and 13, so orange
superseded blue and the build exited 0. Proof: `test_queued_tickets_share_one_build_step_and_preserve_built_work`,
`test_ticket_after_a_built_ticket_gets_a_later_build_step`.

`2026-10-26` · **Refit preserves dependency gates when optimizing pending work.** Shared files
count once and compact context is preferred. A ticket after a built ticket depends on it and
occupies a new block. A legacy block with any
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
6. **Reconcile** — `applied_specs` drift resets consumer blocks; a changed `DATABASE.md` operation
   resets its declared callers by its fingerprint delta, except for refused edits.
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

### DATABASE change sets, not DATABASE.md edits
`2026-11-16` · Ed. Implemented 2026-11-16 (RS-14, see Details); live UAT unverified. The change set file stays the split
ticket `changes/TICKET-NNN-<slug>-DATABASE.md`; the per-operation `migrations/MIGRATION-*.md` ledger was removed 2026-11-17. After build, `DATABASE.md` is the frozen baseline; editing it means rebuild.
A Refit database change is a change ticket to DATABASE, `DATABASE_refit_NNN.md`, like a Core's `_refit_NNN` ticket
(Liquibase model: one change set per feature, applied on top of the original database in one operation).
- Each Refit Build Step that touches the database carries the change set of its feature(s); no separate DATABASE story.
- Body: standard SQL (DDL/DML) preferred; dialect-specific raw SQL allowed when needed. Operation changes use the
  `DATABASE.md` Access Pattern grammar. Carries its own store-level Programmatic Acceptance.
- Step order: Drydock applies the change set to the built store, regenerates `persistence/` from baseline plus built
  change sets in ordinal order, then the agent implements behavior; it never edits generated files. All AC run; any
  failure rolls the whole step back; success marks the change set built.
- Effective schema = `DATABASE.md` + built change sets in order. Folding them into `DATABASE.md` is optional, never required.
- Two features refitted together may change one table: change sets apply in ticket-ordinal order under normal Refit
  rules. Conflicts get no special handling ("all bets are off").
- Supersedes the AC-less split ticket, `_fold_database_split_stories`, `_compact_story_blocks`,
  `plan_graph.folded_database_split`, `_split_sibling_with_criteria`, and per-operation `migrations/MIGRATION-*.md`.
- Separately (Ed, 2026-11-16): `drydock refit` stdout shows progress only, never the raw model reply.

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

- `2026-11-14` · The block-number fix and the invalid-Manifest rerun are unverified live. Closes
  when a FxRates_RefitTest run passes a DATABASE contract change. Also prove with a test that the
  rerun re-derives a DATABASE contract reset.
- `2026-11-13` · Planning accepts a Blueprint that consumes a repository operation (`Consumes: rates.upsert`) with no `## Database Interface` section (`parse_database_interface` returns `()` for an absent section). Refit now reads both. Decide whether plan validation should require the section. Evidence: FxRates_RefitTest 20261105.034406 `FEATURE-ECB-Loader.md:13`.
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

- `2026-11-07` · FxRates_RefitTest F03–F14 authored (15 kit unit tests pass); Ed runs it. Closes
  when every `KIT` row in the Release test inventory is LIVE or FAIL with a diagnosis.
- `2026-11-07` · Go has no Refit test bed (G1–G2). Closes when Ed names one.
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
