# MEMORY: UAT ReadingList_speckit

| Field | Value |
|---|---|
| Version | 2026-12-02 V2 |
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
| 3 | database normalization | `speckit.py:normalize_database`, `speckit_database.md`, `acceptance.py:close_unterminated_acceptance_blocks` | data-model.md | candidate DATABASE.md | `test_database_prompt_states_the_operation_grammar_the_owner_enforces`, `test_database_final_ac_missing_terminator_is_repaired_not_retried` | fixed-unverified RLS-002 |
| 4 | database owner contract | `speckit.py:database_defects` → `database_contract.py` | candidate | accepted DATABASE.md | `test_database_mark_read_as_update_with_status_input_passes_owner` | fixed-unverified RLS-001 |
| 5 | database acceptance readiness | `speckit.py:_database_acceptance_defects`, `plan_verify.verify` | DATABASE.md | — | same neighbor test | fixed-unverified RLS-001 |
| 6 | acceptance authoring | `speckit.py:author_acceptance`, `speckit_accept.md` | stories | `blueprint/speckit/*.md` | replay below | not reached |
| 7 | build, baseline grader, R01 | `build_run.py`, `grader/` | Manifest | app | — | not reached |

### Run history

| Run | Drydock rev | Provider / model | Furthest gate passed | Failing gate | Finding | Outcome |
|---|---|---|---|---|---|---|
| 20261203.040659 (step check) | 8644ea59 | codex / gpt-6-luna | 6 (`02-speckit` rc=0: DATABASE.md accepted on call 1, 3 nodes, 2 companions) | none in product; loop read it as DEFECT | RLS-003 | loop defect fixed `1aa46e68` |
| 20261203.040659 (resume) | 215fdb20 | codex / gpt-6-luna | 2 | 3 (database normalization) | RLS-002 | unverified |
| 20261203.040659 | d351a99f | codex / gpt-6-luna | 2 | 4 (database owner) | RLS-001 | unverified |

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

## Decisions

- None.

## Questions

- None.

## Actions

- `2026-12-02` · RLS-001, RLS-002: *Closed 2026-12-03*. Step check at `8644ea59` passed `02-speckit`.
- `2026-12-03` · RLS-003 unverified. Closes when a loop step check passes and the loop moves on to a fresh run.
- `2026-12-02` · A retry regenerates DATABASE.md from scratch without the rejected candidate, so it can regress correct parts (RLS-002 attempt 2). Not repaired; revisit if a non-terminator defect recurs.
- `2026-12-02` · Replay reported 2 open Spec Kit questions and 1 unresolved obligation at
  intake; gate 6+ not reached in UAT, not investigated.

## Working Notes

- None.
