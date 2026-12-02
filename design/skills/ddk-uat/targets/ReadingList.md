# MEMORY: UAT ReadingList

| Field | Value |
|---|---|
| Version | 2026-11-23 V5 |
| Description | Reading-list service built against one full-suite acceptance command |
| Target | ReadingList |
| Evidence root | /home/barlo/projects/drydock/uat/ReadingList |

## Intent

Prove a small service Target end to end against the kit's `sources/full_test.sh`.

## Guardrails

- None.

## Details

### Current contract

The kit seeds `ACCEPTANCE.json` with one `full` command (`sh sources/full_test.sh`) and no per-story
governed commands. [UAT](../../../commands/uat.md) owns the kit checkpoint. The build-agent store
guard is owned by [build](../../../commands/build.md) (`2026-10-27`: logically identical SQLite
state, including harmless WAL checkpointing, proceeds; changed or unreadable state stops).

### Gates

| # | Stage / gate | Owner | Consumes | Produces | Proof | Status |
|---|---|---|---|---|---|---|
| 1 | init | `init_target.py` | kit name | Target workspace | — | passed 20261123.013953 |
| 2 | import | `import_*.py` | `sources/` | Blueprint sources | — | passed 20261123.013953 |
| 3 | analyze | `analyze.py` | sources | `ANALYSIS.md`, Sea Trials | — | passed 20261123.013953 |
| 4 | plan / plan verify | `planning_session.py`, `plan_verify.py` | analysis | Blueprints, `MANIFEST.md` | — | passed 20261123.013953 |
| 5 | status --ready | `status.py` | Manifest | frontier | — | passed 20261123.013953 |
| 6 | build block scheduler, blocks 1–2 | `build_run.py` | Manifest | foundation, database stories | — | passed 20261123.013953 |
| 7 | AgentStore enter (pre-call snapshot) | `build_state.py:AgentStore.__enter__` | `data/app.db` | snapshot, disposable store | — | passed 20261123.013953 |
| 8 | AgentStore exit (managed-state guard) | `build_state.py:AgentStore.__exit__` | snapshot, `data/app.db` | violation or pass | `tests/test_build_state.py` WAL read/write; `tests/test_build_run.py` `[wal-read]`; scratch replay 2026-11-23 | fixed-unverified RL-001 |
| 9 | post-call governed checks / step close | `build_run.py` | candidate tree | story states | — | passed 20261123.045737 |
| 10 | build-stage completion: `status --check` → diagnose or INCOMPLETE | `lifecycle.py:Lifecycle.build`, `status.py` | Manifest | `complete` / `incomplete` / `halted` | `tests/test_lifecycle.py` full_oracle/repairable; `tests/test_uat.py` full_only_kit (real Manifest) | fixed-unverified RL-002 |
| 11 | test, score / `full_test.sh` | `uat.py`, `score.py:run_gate("full")`, kit oracle | build | verdict | — | not reached |

### Run history

| Run | Drydock rev | Provider / model | Furthest gate passed | Failing gate | Finding | Outcome |
|---|---|---|---|---|---|---|
| 20261123.045737 | 5feb5bca | claude / haiku | 9 | 10 | RL-002 | unverified |
| 20261123.013953 | cb61aeca | claude / haiku | 7 | 8 | RL-001 | unverified |
| 20261122.231053 | — | — | build 9/9 | 10 | RL-002 (first occurrence) | open |

### RL-001 · Managed-state guard false positive on a read of a WAL-mode store

- Run 20261123.013953, `initial-build-1` rc=1, block-3 (books-add, books-remove, test-runner,
  books-list) `closed/failed: managed-state violation`; diagnose (cmd 11) rc=1, no LLM call.
  Kit commit `b59c901`. Owner layer: Drydock.
- Agent action: `sqlite3.connect('data/app.db')` row count before and after its tests (0 → 0;
  39 passed). `evidence/provider_raw/20261123.014648.588Z_readinglist_build_claude.raw.jsonl`,
  last Bash call. No write occurred.
- Retained snapshot and published `build/ReadingList/data/app.db` are logically identical
  (`_logical_state`: same schema `books(id,title,author)`, 0 rows, same pragmas). Both are WAL-mode
  (header bytes 18/19 = 2).
- Mechanism (proved by replay): `__enter__` opens the canonical store `?mode=ro`, which creates an
  empty `app.db-wal`/`-shm` that a read-only connection cannot remove; `_before` records
  `(main, sha256(b""))`. The agent's read-write connection closes cleanly and SQLite deletes the
  sidecars, so `_fingerprint` becomes `(main, None)` → `changed`. In `__exit__`, `before_check` is
  taken (`wal=None`), then `_logical_state(canonical)` opens `?mode=ro` and recreates the empty
  WAL, so `stable` is false and the guard reports "changed or could not be verified" although
  `same` is true. The guard's own read destabilizes its stability check.
- Reproduction: `scratchpad/rl/repro.py final.db touch` (session 477569e7) — copy of the real
  store, AgentStore enter, subprocess `sqlite3.connect(...).execute('select count(*) ...')`,
  exit → exact violation text. Without the subprocess read → no violation.
- Existing tests (`tests/test_build_state.py`) use rollback-journal stores only, so this path is
  untested.
- Fix `55211e46`: `_fingerprint` treats a zero-length `-wal` as absent. A real write now reports `has different schema
  or data` instead of "could not be verified". Outcome: unverified.
- Verification 2026-11-23: new WAL read/write guard tests and the `build_run` `[wal-read]` case are
  red before the fix and green after; `repro.py final.db touch` on the real store → no violation;
  full suite 5160 passed, 4 pre-existing failures plus one flaky `test_refit_build` case, all
  unrelated to this change.
- Replay: scratch copy of the run workspace at Target `9a325f5` / app `c8f164e` (post-block-2;
  the pre-build checkpoint lacks the ignored-at-the-time `uv.lock`, so it cannot be rebuilt
  exactly), same argv `drydock build ReadingList --override --repair-attempts 6`, claude/haiku →
  10 built, 0 failed, exit 0. Weak evidence for RL-001: this replay's block-3 agent did not open
  `data/app.db`, so the trigger was not exercised. Deterministic proof is the tests above.

### RL-002 · UAT halts a finished, ungoverned build in diagnose instead of scoring it

- Run 20261123.045737 (Drydock `5feb5bca`, claude/haiku): build 9/9 built (cmd 10 rc=0);
  `status --ready` 1; `status --check` 1 `INCOMPLETE: ReadingList (9 closed/implemented)`;
  `diagnose --apply` rc=1 (model: "specification defect … ACCEPTANCE.json is not among the
  amendable files", Commander feedback requested); run halted `diagnosis did not restore progress`.
  Same stop as 20261122.231053. Owner layer: Drydock.
- Why every story is `closed/implemented`: `build_run.py:4645-4653` demotes a passing story to
  `closed/implemented` + `UNGOVERNED_FINDING` whenever `ACCEPTANCE.json` is declared and no story
  gate covers it. The kit declares only `full`, which runs only in `score.py:982`. `status --check`
  needs every block `closed/verified` (`status.py:632`), so this kit can never be COMPLETE before
  score. All 9 MANIFEST blocks carry only `UNGOVERNED_FINDING`.
- Why diagnose cannot fix it: nothing is defective. The missing piece is an oracle, and oracles
  (`ACCEPTANCE.json`, `STORY_GUIDANCE.json` story gates) are Commander-owned `RESERVED_ARTIFACTS`
  that no LLM command may write (`acceptance_contract.py` module contract). Diagnose declined
  correctly.
- Cause: `lifecycle.py:Lifecycle.build` calls `_diagnose` on any failed `status --check` before it
  consults `_finished_unverified`. Latent while UAT ran `diagnose_attempts=0`; `662bad68`
  (2026-11-20) enabled the budget, so finished-unverified work now halts instead of returning
  `incomplete` (RT-008). Precedent: CommonMark 20261119.215715 (`full`-only kit) had
  `status --check` rc=1, returned INCOMPLETE and scored PASSED. The same `full`-only shape affects
  CommonMark, FxRates, jq, CsvStat; only Toml declares `stages`.
- Recommended repair (proposed): in `Lifecycle.build`, after a failed `status --check`, return
  `INCOMPLETE` without diagnose when every executable block is `closed/verified` or
  `closed/implemented` whose finding is exactly `UNGOVERNED_FINDING`, with no disputed criteria.
  Blocks with `UNEXAMINED_FINDING`/`NON_BINDING_FINDING` (broken criteria diagnose can repair) or
  failed states still go to diagnose. Tests in `tests/test_lifecycle.py`: all-ungoverned Manifest
  with budget → INCOMPLETE, no `-diagnose-` call; neighbor with one `UNEXAMINED` block → diagnose
  runs. Downstream: `run_fixture` fake-runner sequence reaches `test` and `score` (CommonMark
  sequence). Rerun: resume from build or a fresh run.
- Fix `5c9968b2`: `lifecycle._awaiting_oracle` checked before `_diagnose` in `Lifecycle.build`.
  Outcome: unverified.
- Verification 2026-11-23: three new tests red before the fix (downstream UAT test confirmed red with
  the fix stashed), green after; lifecycle + UAT suites 128 passed; full suite 5166 passed with the
  4 known pre-existing failures. `test_build_blocker_retains_child_error_and_explains_the_stop`
  fails serially with or without the fix and passes under xdist (environmental, pre-existing).
- Replay: the failing step is UAT's lifecycle loop, which may not be run. Equivalent proof:
  `_awaiting_oracle` is true on a scratch copy of this run's Target and on the RL-001 replay
  Target; the downstream test drives `run_uat` with this run's real `MANIFEST.md` to score.

## Decisions

- None.

## Questions

- `2026-11-22` · `full`-only kit vs `status --complete`. *Closed 2026-11-23*: superseded by RL-002. The
  existing contract already scores INCOMPLETE finished-unverified work (RT-008, CommonMark 20261119.215715).

## Actions

- `2026-11-23` · RL-001 fix unverified live: run 20261123.045737 used `5feb5bca` (pre-fix) and its
  agents did not read the store. Closes on a run at or after `55211e46` passing gate 8.
- `2026-11-23` · RL-002 fix unverified live. Closes on a ReadingList run reaching score.
- `2026-11-22` · Kit lock fix: run 20261123.013953 committed as kit `b59c901`; the UAT console
  is not preserved, so absence of the WARNING is unverified. Closes on an observed clean commit.

## Working Notes

- 20261123.013953 plan warnings: three `FEATURE-TestRunner.md` criteria use undeclared
  `executable=sh`. Informational; no causal link to RL-001.
