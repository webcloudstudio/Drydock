# MEMORY: UAT ReadingList_speckit

| Field | Value |
|---|---|
| Version | 2026-12-04 V5 |
| Description | Diagnosis memory for the ReadingList_speckit kit: Spec Kit intake with SQLite, build, then Refit R01. |
| Target | ReadingList_speckit |
| Evidence root | `uat/ReadingList_speckit/` |

## Intent

Prove that a native Spec Kit tree with a SQLite data model integrates in place (`drydock speckit`),
builds to a passing baseline, and survives a Spec Kit story edit (R01) with stored data intact.

## Guardrails

- None.

## Details

### Current contract

Governed by [speckit](../../../commands/speckit.md) (database normalization) and the database
operation grammar in `prompts/BLUEPRINTS_CONTRACT.md` enforced by `database_contract.py`.

### Gates

| # | Stage / gate | Owner (`file:function`, prompt) | Consumes | Produces | Proof | Status |
|---|---|---|---|---|---|---|
| 1 | init | `init_target.py` | Target name | Target dir | — | passed 20261203.040659 |
| 2 | speckit admission | `speckit.py:admit` | Spec Kit tree | `SpecKitTree` | `tests/test_speckit.py` | passed 20261203.040659 |
| 3 | database normalization | `speckit.py:normalize_database`, `speckit_database.md`, `acceptance.py:close_unterminated_acceptance_blocks` | data-model.md | candidate DATABASE.md | `test_database_prompt_states_the_operation_grammar_the_owner_enforces`, `test_database_final_ac_missing_terminator_is_repaired_not_retried` | fixed-unverified RLS-004 |
| 4 | database owner contract | `speckit.py:database_defects` → `database_contract.py` | candidate | accepted DATABASE.md | `test_database_mark_read_as_update_with_status_input_passes_owner`, `test_database_check_negation_retry_is_accepted_and_passes_the_generated_store` | fixed-unverified RLS-006 |
| 5 | database acceptance readiness | `speckit.py:_database_acceptance_defects`, `plan_verify.verify` | DATABASE.md | — | `test_database_row_shape_is_retried_and_the_correction_passes_the_generated_store`, `test_database_notes_may_not_claim_check_constraints` | fixed-unverified RLS-004 |
| 6 | acceptance authoring | `speckit.py:author_acceptance`, `speckit_accept.md` | stories | `blueprint/speckit/*.md` | replay below | passed 20261204.004437 |
| 7 | build block-1 (database) acceptance | `build_run.py`, generated `persistence` | DATABASE.md ACs | block evidence | replay `/tmp/claude-1000/s/905253073326/scratchpad/tmp.3IowhDl1r5` | fixed-unverified RLS-004 |
| 8 | diagnose `--apply` Blueprint amendment | `diagnose_report.py:amendable` | diagnosis | amended Blueprint | `test_spec_kit_binding_keeps_its_database_owner_out_of_repairs` | fixed-unverified RLS-005 |
| 9 | build owner pin check | `speckit_revisions.py:verify_owner_artifacts` | Spec Kit owners | — | — | refused (consequence of RLS-005) |
| 10 | baseline grader | `grader/baseline.py` | app | rc | replay B01–B10 | not reached in UAT |
| 11 | R01 | `refit.py`, `grader/delta.py` | overlay | app | — | not reached |

### Run history

| Run | Drydock rev | Provider / model | Furthest gate passed | Failing gate | Finding | Outcome |
|---|---|---|---|---|---|---|
| 20261204.214215 | d98700c7 | codex / gpt-6-luna | 3 database normalization | 4 database owner (CHECK guard) | RLS-006 | unverified |
| 20261204.004437 | aea7b884 | claude / claude-haiku-5-5 | 6 acceptance authoring | 7 database ACs → 9 owner pin | RLS-004, RLS-005 | unverified |
| 20261203.040659 (step check) | 8644ea59 | codex / gpt-6-luna | 6 (`02-speckit` rc=0: DATABASE.md accepted on call 1, 3 nodes, 2 companions) | none in product; loop read it as DEFECT | RLS-003 | loop defect fixed `1aa46e68` |
| 20261203.040659 (resume) | 215fdb20 | codex / gpt-6-luna | 2 | 3 (database normalization) | RLS-002 | unverified |
| 20261203.040659 | d351a99f | codex / gpt-6-luna | 2 | 4 (database owner) | RLS-001 | unverified |

### RLS-006 — the CHECK-in-Notes guard rejects a sentence denying a CHECK

- Run 20261204.214215, `02-speckit`, exit 1 after the retry: `DATABASE.md declares no CHECK
  constraints, but a Notes cell states one for \`status\`, \`title\``.
- Cause (proved): the RLS-004 kit edit made `data-model.md` say "the store ... declares no CHECK
  constraint". Both codex replies copied it into Notes. `speckit.database_defects` matched
  `\bCHECK\b`, so the denial counted as a stated constraint. Call 1's real defect (Entry Output
  reused for three projections) was corrected on call 2 (`EntriesUpdateOutput`,
  `EntriesListOutput`); call 2's only defect was the false positive. Not model noise.
- Fix: the guard matches only `CHECK (` or `CHECK:` in a schema row (both earlier recorded forms
  still rejected). Frozen case `tests/fixtures/regressions/speckit/database-check-negation/`;
  the recorded replies pass intake on the retry and the generated store passes block-1 ACs.
  No live replay (deterministic guard). Commit: see `git log --grep RLS-006`.
- Outcome: unverified.

### RLS-003 — a passing bounded step check read as a campaign shortfall

- Loop `logs/uat_loop/20261202.230331`, iteration 1 attempt 2: `--from-step 2 --to-step 2` passed
  `02-speckit`, but `uat.py` appended `campaign requires completed scores and fresh release
  evidence` (kit is `refit_from_baseline`). A bounded run also always carries `execution PASS,
  acceptance NOT_RUN`, so `helpers/uat_ledger.py step-check` could never pass short of the final stage.
- Fix `1aa46e68`: `result.json` records `stopped_at_step`; the campaign check skips bounded runs;
  the step check judges step n by its exit code.
- RLS-001 and RLS-002 are live-confirmed for `02-speckit` by this step check. Build not reached.
- Outcome: unverified until a loop run passes a step check and proceeds.

### RLS-002 — final AC terminator omission spends the single database retry

- Run 20261203.040659 resumed at 215fdb20, step `02-speckit`, exit 1: `DATABASE.md [READING-001]:
  calls \`entries.get(...)\`, which DATABASE.md does not declare`.
- Cause (proved): attempt 1 (`*041946*`) satisfied RLS-001's grammar; its only defect was the
  missing final `=== END AC READING-003 ===` at EOF. `normalize_database` lacked the deterministic
  terminator repair plan output gets, so it spent the one retry. Attempt 2 (`*042002*`), a fresh
  reply, added an undeclared `entries.get` call. The `entries.get` rejection is a consequence.
- Fix: shared `acceptance.close_unterminated_acceptance_blocks` (extracted from
  `planning_session._normalize_unterminated_acceptance_blocks`), applied to the speckit candidate
  before validation. Frozen as `tests/fixtures/regressions/speckit/database-final-ac-unterminated/`;
  replay through owner and acceptance readiness accepts the recorded reply on call 1.
  Commit: see `git log --grep RLS-002`. No live replay run (deterministic repair).
- Outcome: unverified.

### RLS-001 — speckit_database prompt omits the enforced operation grammar

- Run 20261203.040659, step `02-speckit`, exit 1: `FEATURE-READING-002 \`entries.update\` sets
  nothing: every Input field is a Match field`.
- Cause (proved): `prompts/speckit_database.md` V2 showed only `| Repository operation |
  \`<table>.<verb>\` |`. The owner enforces Kind for non-verb names and requires an `update` Input
  to carry a set column. Attempt 1 used `entries.insert` / `entries.mark_read` without Kind.
  Attempt 2 renamed to `entries.update` with Input `id` only (mark-read writes a constant). The
  single retry ran out. Also missing `| Order |` for "ordered by id ascending" (latent).
- Evidence: `evidence/prompt_outputs/*040659*`, `*040725*`; frozen as
  `tests/fixtures/regressions/speckit/database-operation-grammar/`.
- Fix: `speckit_database.md` V3 adds the Kind rule, per-Kind Match/Input table, fixed-value
  update example and Order row. Commit: see `git log --grep RLS-001`.
- Replay: scratch copy of the run workspace, `drydock speckit ReadingList_speckit <kit>/speckit
  --llm-provider codex --model gpt-6-luna` → DATABASE.md accepted on attempt 1 (`entries.update`
  Input `id`, `status`; `entries.list` Order `id` asc), integration rc=0. One replay: weak
  evidence for a model-dependent fix.
- Outcome: unverified.

### RLS-004 — DATABASE.md acceptance contradicts its own declared Outputs

- Run 20261204.004437, `07-initial-build-1`, block-1 story `database`. Intake DATABASE.md (Target
  commit f387d9c) declares `entries.create` Output `EntryId {id}` and `mark_read`/`list` Output
  `Entry {id,title,status}`. The persistence contract (`Rigging/stack/persistence.md:98-105,194`)
  returns the declared Output row as a frozen dataclass; `list` returns a list of them. The ACs
  assert `isinstance(first, int)` (FEATURE-ENTRY-001) and subscript rows `result["id"]`,
  `row["id"]` (002, 003). Observed `first = EntryId(id=1)`. Proved contract violation in the
  model-authored DATABASE.md (claude-haiku-5-5), not a product defect. The declarations are valid.
- Why it passed intake: `speckit_database.md:69-74` says only "asserting its declared Output";
  it never states the return is the Output row with attribute access. `_database_acceptance_defects`
  checks syntax, readiness and that every operation is called, not how results are used.
- Proposed: (1) `prompts/speckit_database.md` states the call results: a row operation returns the
  Output as a frozen dataclass read by attribute (`entry.id`), `create` returns that row, `list` a
  list of rows, a many-row write an `int` count; never subscript a row or treat it as a scalar.
  (2) `speckit.py:_database_acceptance_defects` rejects, for a name bound to a row-returning call,
  a string subscript or an `isinstance(<row>, int|str|dict)` check, naming the operation and its
  Output, so the existing single retry carries it. Regression: the recorded DATABASE.md is
  rejected naming FEATURE-ENTRY-001/003; the diagnose-amended text (attribute access) is accepted.
  Fresh UAT required.

### RLS-005 — diagnose amends a Spec Kit work owner, which build then refuses

- `08-initial-diagnose-1` applied an amendment to `blueprint/DATABASE.md` (Target commit dc96396)
  and reset block-1. `10-initial-build-2` then exited 1: `Spec Kit work owner changed outside
  Refit: blueprint/DATABASE.md` (`speckit_revisions.py:254`). `diagnose_report.py:amendable`
  admits any top-level `blueprint/*.md`; it does not know that a Spec Kit binding pins DATABASE.md.
  Companions under `blueprint/speckit/` are already excluded by the `/` rule.
- `11-initial-diagnose-2` (the "executed check does not match DATABASE.md" report) compared the
  amended DATABASE.md with the pinned checks that build 1 ran: a consequence, not a third cause.
- Concurrent CsvStat_speckit session: ruled out. Each run has its own workspace and Target git;
  the amendment is ReadingList's own diagnose commit.
- Proposed: `amendable` refuses every path in the Target's Spec Kit owner registry (`SPECKIT.json`
  owners and `blueprint/DATABASE.md`) when the Target is bound, so the diagnosis routes the
  correction to the Spec Kit source/reconciliation instead of making the Target unbuildable.
  Regression: bound Target, amendment to DATABASE.md is unapplicable; native Target unchanged.

### Repair 2026-12-03 (RLS-004, RLS-005) — implemented, locally verified

- Ed authorized and directed: over-specify kit sources freely, keep kit variants in sync.
- `plan_verify.row_shape_misuse` → `operation-row-shape` (string subscript, scalar `isinstance`,
  row passed as an argument). Shared by native `plan verify` and Spec Kit intake.
- The first replay (`/tmp/claude-1000/s/905253073326/scratchpad/tmp.cl2mQPjm3S`) passed row shapes but failed four criteria asserting CHECK
  rejection: DATABASE.md has no CHECK grammar (`database_contract._parse_column`), so Notes
  `CHECK (...)` text never reaches the store. Same finding (RLS-004 class: a criterion asserting
  behaviour the generated store cannot have). Added `speckit.database_defects` CHECK-in-Notes guard.
- Prompts: `speckit_database.md` V4 (return shapes, values stored as given, no CHECK, value rules
  in the calling story); `BLUEPRINTS_CONTRACT.md` V47 (return shapes, values as given).
- RLS-005: `diagnose_evidence.failing_blueprints` excludes `DATABASE.md` when `SPECKIT.json` exists.
- Kit (ReadingList_speckit repo, "RLS-004"): `data-model.md` states the application strips and
  validates titles and writes status; the store saves values as given with no CHECK. R01 overlays
  only `spec.md`, so no overlay change. selftest 0 failed. Native `ReadingList` is a different
  product (web app, title and author), nothing to mirror.
- Older frozen replies (`database-operation-grammar`, `database-final-ac-unterminated`, runs
  2026-12-02/03) show the same row misreads: the class recurred before; those tests now convert
  the replies to attribute access and assert the raw replies are rejected.
- Proof: frozen cases `database-row-shape` (recorded replies → retry → generated store passes),
  `database-check-notes`; RLS-005 regression + native neighbor; all fail before the fix. Full suite
  5352 passed. Replay `/tmp/claude-1000/s/905253073326/scratchpad/tmp.3IowhDl1r5` (claude-haiku-5-5, updated kit): DATABASE.md accepted on call 1,
  no CHECK; build rc 0, all 3 blocks closed/verified; baseline B01–B10 pass. One replay: weak
  evidence for the model-dependent part. Commit: see git log "RLS-004".

## Decisions

- None.

## Questions

- `2026-12-03` · RLS-004/RLS-005 authorization *Closed 2026-12-03*: authorized and implemented.

## Actions

- `2026-12-02` · RLS-001, RLS-002: *Closed 2026-12-03*. Step check at `8644ea59` passed `02-speckit`.
- `2026-12-03` · RLS-003 unverified. Closes when a loop step check passes and the loop moves on to a fresh run.
- `2026-12-03` · RLS-004 unverified: DATABASE.md ACs must use the declared Output row shape; closes on a run passing block-1.
- `2026-12-04` · RLS-006 unverified: closes when `02-speckit` accepts DATABASE.md with the kit's no-CHECK wording.
- `2026-12-03` · RLS-005 unverified: diagnose must not amend Spec Kit owners; closes with RLS-004's run or a bound diagnose regression.
- `2026-12-02` · A retry regenerates DATABASE.md from scratch without the rejected candidate, so it can regress correct parts (RLS-002 attempt 2). Not repaired; revisit if a non-terminator defect recurs.
- `2026-12-02` · Replay reported 2 open Spec Kit questions and 1 unresolved obligation at
  intake; gate 6+ not reached in UAT, not investigated.

## Working Notes

- None.
