# MEMORY: drydock uat

| Field | Value |
|---|---|
| Version | 2026-11-02 V3 |
| Description | Make a release decision trustworthy: build known fixtures unattended, end every run in a verdict about the product, and separate a defect in the product from a defect in Drydock's own checkers. |
| Route | uat |
| Modules | `uat.py`, `uat_original.py`, `uat_phases.py`, `uat_git.py`, `uat_report.py`, `uat_console.py`, `uat_transcript.py`, `blockers.py`, `sea_trials.py` |
| Prompts | `uat_diagnostic.md` (via `/ddk-uat`) |
| Tests | `tests/test_uat*.py` |
| Topics | [acceptance_criteria](../topics/acceptance_criteria.md) |
| Pending spec | 1 |
| Pending impl | 2 |

## Intent

Make a release decision trustworthy: build known fixtures unattended, end every run in a verdict
about the product, and separate a defect in the product from a defect in Drydock's own checkers.
Three properties define done (UAT gate model, 2026-08-14):

1. **A run finishes** and reports every defect it can observe, not only the first.
2. **The verdict is the user's.** Release comes from Sea Trials traced to user intent; story
   criteria guide the build and never reach the release verdict (see [score](score.md)).
3. **Drydock fails a project only by exhibiting a failure.** Absence of evidence is never failure;
   Drydock's bookkeeping never fails anything.

## Guardrails

- None.

## Details

`2026-11-20` · Ed (2026-11-20): the `build || diagnose --apply` loop runs in UAT. `run_fixture` passes `diagnose_attempts=DEFAULT_DIAGNOSE_ATTEMPTS` (3) in its `Policy`; a failed build runs `<stage>-diagnose-<n>` and rebuilds, halting only when diagnosis fails or the budget is spent. Supersedes the 2026-10-25 `diagnose_attempts=0` entry below. Tests: `test_a_failed_build_is_diagnosed_and_rebuilt_before_the_run_stops`; stop-path tests now fail their fake diagnosis too. A `diagnose --apply` child is still subject to the BLOCKERS.md gate (`cli._stop_target_dir`); UAT writes its own blocker only after the lifecycle halts.

### Current contract

`2026-12-03` · **Repair loop repairs `uat stage` halts.** Ed (2026-12-03): `declare_stop` records every build that spent its repair budget as an environmental `uat stage` blocker, so `abort_on_halt` aborted the loop on the most common failure without a repair session (DupFind_speckit 20261204.032004, FxRates_speckit 20261204.033232). `abort_on_halt` now reads `BLOCKERS.md` from the console's `Blocker details: <path>` line (falling back to a `- Build target:` line, which only reports print), and returns to the ledger and repair when every `- class:` is `uat stage`. A provider class, a mixed file or a missing file still aborts and prints the blockers; the old lookup never found the file on a console log. Supersedes the 2026-10-24 rule in `design/process_stops_done.md` for `uat stage` only. Proof: `tests/test_uat_ledger.py::test_a_uat_stage_halt_goes_to_repair_instead_of_aborting_the_loop`, `test_a_provider_or_unclassified_halt_still_aborts_and_prints_the_blockers`; real logs `logs/uat_loop/20261203.221715`, `20261203.222939` reach repair. Unverified: first live loop repair after a `uat stage` halt.

`2026-12-03` · **Console log evidence.** Ed (2026-12-03): the coloured interactive console is the run's primary log and is shown prominently on the run page. `cmd_uat` wraps `run_uat` in `uat_transcript.install()`, which tees `sys.stdout`/`sys.stderr` into a `Recorder`. Both streams report `force_color`, which `console.color_enabled` honours, so the StepConsole and boxes always paint; `TeeStream` strips ANSI for a terminal that is not colour-capable (pipe, `NO_COLOR`, dumb). `run_fixture` opens `<run>/evidence/console.log` after creating its directories (append with a `== resumed <time> ==` marker when `start > 0`, otherwise truncate), appends `render_result(result)` after `result.json`, and closes it before `build_case_kit`, so the log is inventoried in Evidence and hashed. Output printed after closing (sealing notice, sweep totals, the terminal's own final box) is not in the log. Children still stream plain through the pipe, exactly as on the terminal. `uat_report._console_block` renders it with `report_render.ansi_to_html` (SGR colour/bold/dim only; a carriage return keeps the terminal's surviving segment) as `pre.console.tail` beneath the project summary, scrolled to the end; the generated viewer renders any ANSI-bearing text file as `pre.console.full`. Runs without the log omit the section. Proof: `tests/test_uat_transcript.py`, `tests/test_uat.py::test_the_coloured_console_is_recorded_into_evidence_and_shown_on_the_run_page`. Unverified: first live run's page.

`2026-12-03` · The checkout launchers for FxRates Refit runs live at `helpers/uat_refit_run.sh`, `helpers/uat_refit_suite.sh`, and `helpers/uat_test.sh`. The two Refit launchers clear their respective run directories before starting a fresh run.

`2026-12-03` · Checkout operator scripts use flat `helpers/uat_*` paths. The repair loop calls its sibling ledger. The listing and cleanup helpers use the same failed-receipt selection, covered by temporary-fixture tests.

`2026-12-03` · **Bounded runs.** A `--to-step` run records `stopped_at_step` in `result.json` and skips the `refit_from_baseline` campaign-evidence check, which a replay cannot satisfy. The repair loop's step check judges step n by its exit code. Cause: ReadingList_speckit step check at `8644ea59` passed `02-speckit` but read as DEFECT. Proof: `tests/test_uat_speckit.py::test_a_bounded_step_replay_of_a_campaign_kit_is_not_a_campaign_shortfall`, `tests/test_uat_ledger.py::test_step_check_judges_a_bounded_replay_by_the_replayed_steps_exit`.

`2026-12-02` · A Spec Kit fixture declaring `refit_from_baseline: true` grades the baseline on
a fresh run. R01 starts from a passed receipt for that kit and input revision, in a distinct
run directory. The original baseline remains available for retries. After an interrupted R01,
repeat the campaign from the original baseline. After completed phases, resume the failed
test or score stage. A kit edit during execution degrades the verdict. Proof:
`tests/test_uat_speckit.py` (two-run traces, receipt rejection, recovery, mid-run edit) and
`design/plans/speckit/test_campaign_traces.py` (real kit oracles). See the
[operator packet](../plans/speckit/uat-handoff.md).

`2026-12-02` · **Spec Kit kits (SK-11).** `uat.json` `speckit` names a kit-relative root (`UATFixture.speckit`). Discovery requires a directory strictly inside the kit with `specs/`, no `uat.json`, and no file named by a `{kit}/…` or absolute kit path in `acceptance.full`, `test_command` or phase argv. `sources` becomes optional, defaults to every file in the root, must lie inside it, and skips the flattening check. `{kit}` expands at discovery in `acceptance.full` and `test_command` for every kit. `{speckit_root}` is a phase value only for Spec Kit kits and is refused at discovery otherwise. `run_fixture` copies the root to `<run>/speckit/` when `start <= import` (replacing any earlier copy) and refuses a later resume without it. Dispatch is `init` → `Lifecycle.speckit` (label `speckit`) → `after-speckit` snapshots → stopped check → `initial` build. Analyze, plan and verify are skipped. `speckit` and `after-speckit-*` resume at `import`. Resume at analyze/plan/verify is refused for Spec Kit kits, and a missing `MANIFEST.md` names `import` as producer. `--original-run` text relocation rewrites `SPECKIT.json` `root` to the copied run. Kit `bin/apply_change.py` accepts roots under `<kit>/runs/` and refuses the rest of the kit. Proof: `tests/test_uat_speckit.py` (fake runner: dispatch, copy isolation, validation, resume, labels, original-run rebind, native control, per-kit R01 schedule). Live receipts remain Ed's. Kits: [speckit topic](../topics/speckit.md#spec-kit-uat-kits-2026-12-02-plan-04-authoring).

`2026-11-24` · Final fixture testing and scoring use the existing Target `.venv` interpreter directory first on PATH. A present but incomplete environment stops with a repair message; no environment is installed automatically. Build and other Drydock children keep their original environment. Targets without `.venv` retain the inherited PATH. Proof: `tests/test_uat.py` final test/scoring environment and missing/Windows layout checks. FxRates RS-18 scratch grader passed 35/35; UAT proof remains pending.

`2026-11-17` · Status gate probes (labels ending `-ready`, `-unstarted-check`, `-complete`) are
colored by the verdict the child prints, not by exit code. `READY TO BUILD`, `BUILD COMPLETE`,
`NOT READY`, `COMPLETE` and `INCOMPLETE` on exit 0/1 with no stderr close with a green rule
`<heading> ── <VERDICT>   <elapsed>`. `BLOCKED` draws a yellow `BLOCKED:` box. No verdict, stderr
output, or another exit code draws the red `STEP ERROR` box. Supersedes the 2026-10-25 yellow
`NOT READY` box. Proof: `tests/test_uat_console.py::test_status_gate_*`.

`2026-11-14` · **FxRates_RefitSuite kit.** A second Refit kit, one phase per path: R01 Blueprint
edit, R02 ticket, R03/R04 plain text with one and two owners, R05 no owner (isolated, refit exits
1), R06 supersede (A then B, published SUPERSEDED), R07 unresolvable conflict (isolated, build
exits 1), R08/R09 database storage-only and caller-visible, R10 three minor changes in one build,
R11 integrate, R12 no change. After each refit `scenario.py scheduled` asserts the exact set of
reset Core Blueprints (tickets resolve through `_refit_NNN` or `drydock_amends`). Response changes
are opt-in query parameters so the exact 35-check grader holds. Kit commit `2ebddff`. Unverified:
see Actions.

`2026-11-14` · **Isolated Refit phases.** A phase with `"isolated": true` runs inside
`uat_phases.isolated_state`: the Target (`<workspace>/targets/<T>`) and the application
(`<build_root>/<T>`) are copied to `<case>/isolated/<phase>` and restored when the phase ends,
whatever its outcome. `build: true` is refused in an isolated phase because a stopped lifecycle
build ends the run; use `{"drydock": ["build", ...], "expect_exit": N}`. Proof:
`tests/test_uat_phases.py::test_an_isolated_phase_leaves_nothing_for_the_next_phase`.

`2026-11-14` · **Oracles use the driver's Python.** Refit-phase oracle steps get
`dirname(sys.executable)` first on `PATH`, so `python3` resolves to the driver's interpreter.

`2026-11-14` · **A moved original run still copies.** `copy_original_run` reads the run
directory the build identity records. When it ends in the same `<kit>/runs/<run>` as the current
source, both paths are relocated and the passing record is rebound. Any other recorded path is
still refused (`uat_original._recorded_source`).

`2026-11-14` · **FxRates_RefitTest is one pass (Ed directive).** Copy, write every change, one
`drydock refit`, one build with repair, one test call, then integrate and final scoring. Phase F01
writes four changes on four Blueprints: a direct History edit (default limit 100), a `refit add`
ticket on Load (read-only validator), a plain-text request in the change inbox (currencies prefix
filter) and a storage-only `DATABASE.md` index. Phase F02 integrates the validator ticket and
checks nothing is owed. The kit trusts exit codes: record checks, per-phase probes, the
100/200/50/25 supersession chain, the PROPOSED phases, the DATABASE contract change and the refused
schema change are gone. Pass means verdict PASSED, one build, under 10 minutes. Earlier entries
that name F00–F14 describe the retired 14-phase kit. Kit commit `c23ecac`. Unverified: see Actions.

`2026-11-14` · **A blocker stops the driver, and the blocker is the error message.** After a
halted Refit build step the driver runs no further command, status snapshots included
(`uat.run_refit_phase`). Every blocker prints as `A BLOCKER WAS FOUND` with `Command:`, `Time:`,
`Description:` and `Repair:` (`blockers.render_banner`). `BLOCKERS.md` keeps its parsed layout. A
build stage that finds nothing to build reports what `drydock status --check` printed instead of
naming DECISIONS.json (`lifecycle.py`). Before this an unreadable Manifest was reported as
unanswered decisions (FxRates_RefitTest F12 2026-11-14). Proof:
`tests/test_uat.py::test_a_blocker_in_a_refit_build_stops_the_driver`, `tests/test_process_stop.py`.

`2026-11-13` · **A failed campaign check ends the run.** When a Refit phase oracle exits non-zero,
the run records the failure and stops. It skips the remaining phases, final `test` and all three
`score` commands, and leaves `release_verdict` empty, so a release record from an earlier run
cannot read as this run's verdict. Before this the run went on to `score release PASSED 10/10`
and printed that beside the failure (FxRates_RefitTest F12, 2026-11-13). Proof:
`tests/test_uat_phases.py::test_failed_oracle_ends_the_run_without_final_test_or_scoring`.

`2026-11-22` · **A kit checkpoint never fails on a Git lock or hook.** Ed (2026-11-22): "pass all
git commits - force them". Only Drydock writes a kit repository, so `uat_git._run` treats any lock
git names in `Unable to create '<path>.lock'` as stale: it deletes it, prints `UAT kit - cleared
stale git lock <path>` and retries, up to three times. The checkpoint commit runs `--no-verify`.
Supersedes the 2026-11-13 rule that a pre-existing lock belongs to someone else. Cause: an empty
`index.lock` from 2026-10-30 left ReadingList run 20261122.231053 uncommitted; it was cleared by
hand and committed as kit `7e81b92`. A checkpoint that still fails prints the WARNING. Proof:
`tests/test_uat_git.py::test_checkpoint_clears_a_stale_lock_and_commits`,
`test_checkpoint_commit_skips_hooks`.

`2026-11-13` · **The kit checkpoint survives a large run and never fails silently.** `git add` and
`git commit` in `uat_git.checkpoint_kit_repository` have a 30-minute limit. The 60-second limit
killed `git add` on a 9-minute `/mnt/c` commit and left `index.lock`. A timed-out git removes the
lock only if it created it. A failed checkpoint prints `WARNING: UAT kit not committed: <cause>` to
stderr. It used to be swallowed, which left a run's evidence uncommitted with no message. Proof:
`tests/test_uat_git.py::test_failed_checkpoint_is_reported_not_silent`,
`test_timed_out_stage_removes_only_its_own_lock`.

`2026-11-12` · Refit steps say what they do. `refit_phases` accepts an optional phase `title` and
step `purpose` (strings, validated in `uat_phases.py`). Each `CommandResult` carries `purpose`, kept
in `result.json`, shown beneath the stage in the `index.html` command table and README table, and
reloaded on resume. Steps that the lifecycle runs (`--ready`, `build`, `--check`, status
snapshots) get a fixed purpose derived from their label (`uat.step_purpose`). A plain
`drydock refit` with no declared purpose defaults to a reconcile sentence. The streaming console
prints `== <phase> — <title> ==` and `-- <phase>.<n> — <purpose>` breadcrumbs. The FxRates Refit
kit declares a title for every phase and a purpose for every step. Presentation only: no verdict,
exit code or evidence content changes.

`2026-11-12` · `--original-run` copies the selected run as a plain directory copy and re-points
the original application's Refit passing record at the copy (`uat_original._rebind_passing_record`):
build identity and record keep their build ID, `workspace` becomes the copied path, `.venv`
digests are recomputed after path relocation. The record is carried only when the source HEAD,
tracked files and environment still match it. `2026-11-13` · A present record that fails any check
refuses the copy with the failing check named and removes the partial copy (RT-REBIND-01); only an
original with no build identity or `refit/builds/` carries none (`passing_record` null).
Environment digests are versioned (`stat1:<hex>`); a recorded digest of another version is not
comparable and is recomputed rather than compared. Refit then patches without a rebuild.
`2026-11-13` · The failure box names the stopping step's phase title and step purpose from
`uat.json` and states that the release Sea Trials verdict does not override the failed step.

`2026-11-12` · FxRates Refit F08 verifies pure integration against the previously published Core and
selected ticket revisions, and requires the applied build state to remain unchanged. Identity,
retirement and no-replay checks remain. Kit commit `a480dd7`; 28 private checks pass; live UAT
verification remains pending.

`2026-11-11` · The final failure box retains the command and bounded stderr named by the
recorded campaign error when a later scoring command also fails. It separately shows that last
failed command and the release Sea Trials verdict. Relative evidence paths resolve under the run
output directory. This changes presentation only; run verdicts, evidence and exit codes remain
unchanged. `tests/test_uat_console.py` reproduces an F03 stop followed by acceptance failure and
release success using temporary logs.

`2026-11-10` · FxRates Refit kit clones transfer the managed SQLite store using the generated
`persistence.builder` snapshot and restore operations after cloning source; each clone owns an
independent store. Missing or external source stores fail rather than creating an empty store.
Kit commit `ef6d458`; private tests cover WAL contents, independence, missing source and a
non-persistence clone. Live UAT remains unverified.

`helpers/uat_repair_loop.sh` accepts a kit name, including Refit kits, and forwards UAT
arguments such as `--original-run`. `2026-12-04` (Ed): every run is separate; the loop never
deletes prior runs, and cleaning old runs is a separate operator step. Each iteration touches
`<log_dir>/<n>-started`; `uat_ledger.py record ... <started>` observes only a `result.json` written
after it, so a kept older run is never recorded for a fresh attempt. Operator-supplied resume,
`--run`, `--from-step` and `--to-step` are refused. Proof:
`test_record_since_ignores_runs_kept_from_before_the_iteration`, `test_loop_keeps_prior_runs`.

`2026-12-02` · **Repair loop contract (Ed directive).** Authority: Ed starts the loop; the script
runs `drydock uat` and Claude repair sessions never do. Per iteration: fresh run → PASSED exits 0,
usage error exits 2, a console `: stopped at ` halt aborts without repair unless every environmental
class in the run's `BLOCKERS.md` is `uat stage` (amended 2026-12-03, below).
`2026-12-02` · **Provider rate limit pauses the loop.** `run_uat` wraps the fresh run and the step check. A nonzero, non-2 exit whose console shows `provider rate limit` is not a halt: the loop prints `PAUSED`, parses the stated reset (`try again at 9:56 PM`, `resets 10pm`; a time over an hour past is tomorrow, one just past resumes after 60 s) and waits for Enter on `/dev/tty` or the reset plus 60 s. Without a terminal it sleeps to the reset, or stops when no time is stated. A fresh run then resumes with `drydock uat resume <kit> <args minus --original-run>`; a step check repeats its own command. The iteration log holds only the last attempt, so `abort_on_halt` never sees the rate-limit stop; earlier attempts are kept as `<n>-uat.ratelimit<k>.log`. No ledger entry. Claude repair sessions are not covered. Proof: fake-`drydock` harness (fresh resume, step repeat, non-rate-limit passthrough, past-reset). Unverified: live `uat resume` after a `speckit`-stage rate limit.
`helpers/uat_ledger.py record` reads the newest `runs/*/result.json`: failing step = the last
recorded command when `error` is set; stage = `stage_for_label`, or the nearest attributable stage
before an unattributable kit step; signature = stage, label and error with paths and numbers
normalized; rank = `[stage index, steps in that stage]`, or `[len(STAGES), assertions passed]` for
a completed failing run. Stops: signature equal to the previous fresh run after a committed fix;
stage index below the best run (the previous iteration's trailer commits are reverted with
`git revert`, and a conflicting revert is aborted and printed); two runs without beating the best;
no `result.json`. Repair prompt: one earliest root cause, a frozen case under
`tests/fixtures/regressions/` and a failing replay test before the fix, the trailer
`Uat-Loop: <stamp>/<iteration>`, a verdict word (`DEFECT`/`NOISE`/`NONE`) written to
`<iteration>.<attempt>-verdict.txt`, and the rendered ledger. No commit stops the loop, except the
first `NOISE` of a loop, which reruns fresh. Gate: `ruff check src/ tests/` and
`pytest -n auto -p no:randomly` in the repo `.venv`, green before the loop starts, after every
repair, with one fix session before the iteration's trailer commits are reverted. Step check:
`drydock uat <kit> --run <run> --from-step <n> --to-step <n>` with the forwarded arguments minus
`--original-run`. It passes when the resumed `result.json` records `stopped_at_step` = n and step n exited 0 (2026-12-03: a bounded replay always carries an `error` naming the unreached stages, so the earlier no-`error` rule could never pass mid-run), and is
limited by `--step-tries` (default 2). Exit 2 skips to the fresh run. A resumed run is never the
verdict. Claude sessions get `--max-turns` (default 80, hidden CLI flag, accepted).
Evidence: `logs/uat_loop/<stamp>/` (`ledger.json`, `ledger.md`, per-step logs). Proof:
`tests/test_uat_ledger.py`; sandbox runs with stub `drydock`/`claude` covered pass, unchanged
signature, step check exhausted, noise rerun, gate revert and stage regression. Live loop
unverified: see Actions.

- The FxRates Refit kit exercises the selected run's Manifest-owned History Core: a direct edit
  adds a 100-point default, then an unassigned ticket changes it to 200. It requires evidence that
  the original criterion passed, the replacement passed and the copied build adopted the precise
  supersession, plus independent HTTP probes and the original exam. It does not bind to an older
  run or its hashes. Live UAT and unassigned-ticket routing remain unverified.

- Sealing (2026-11-03): `build_case_kit` (inventory, `SHA256SUMS`, README, receipt) runs only when
  `execution_status != "ERROR"`, announced as `Sealing evidence: …`. A stopped run prints
  `Run stopped before completion: evidence not sealed` and keeps only `result.json` and raw streams.
  The inventory never descends `.git`, `.venv`, `venv` or `node_modules` (`report_render.UNSEALED_DIRECTORIES`).

`2026-11-02` · Ed owns live execution. Explicit UAT-tooling work permits authorized tooling
and kit edits, never writes to original published runs. `drydock uat <Kit> --original-run <dir>`
(`--original_run` alias) copies a run with passing execution/acceptance and a matching Target to
the selected kit's `runs/<original-name>/`. It refuses an existing destination, multi-kit selection,
resume/report/status/step combinations, external Git worktrees, unfinished Git checkpoints/Refit
recovery journals, and links back into the source kit.
The copied Target name is retained. Original receipt/evidence and model usage are archived;
new command numbering, usage and actual start/finish times belong to the campaign. Provenance
is written to `original_run.json` and the receipt environment. Active text paths/internal links
are relocated; binary stores, Git objects and immutable Refit records retain their bytes. Build
allocates a new identity for the copied application; copied applied state is never stamped as
that copy's passing state. Execution enters the kit's Refit phases without init/import/plan.
Kits with `requires_original_run: true` refuse explicit fresh invocation without that option;
unselected fresh-build sweeps skip them. Resume
uses the existing copied run and retains normal whole-stage replay semantics.

`uat/FxRates_RefitTest/` contains the initial F00–F02 kit, with staged inputs under `inputs/`
and independent checks under `tests/`, reusing FxRates' original frozen grader. F00 checks prepared
Core bindings and the original 35 cases, explicitly invokes Build to reproject the copied closed
Manifest, and verifies a genuine new-copy publication before F01 edits History
and F02 intakes a validator ticket with a fixed request UUID. Product process/HTTP probes and
state checks fail independently. This replaces the proposed `refit_tests/` laboratory for this kit.
Live execution remains Ed's action. The independent kit repository is committed as `e315a2f`.
Private proof: 76 bootstrap/CLI-parser/Memory File/verifier checks pass; the original grader
passes 35/35 on a temporary app copy with loopback access, and both new feature probes reject
that unchanged app. The initial sandbox attempt passed CLI checks but could not bind a socket;
its result was environmental, not a product verdict. No UAT invocation or model call occurred.
Full regression: `python -m pytest -n auto --tb=short` passes 4,893 tests with two existing
PostgreSQL prerequisite skips (1,137.99 seconds). Additional focused checks cover final Git
recovery-journal/parked-store refusal and explicit bootstrap Build counting. Repository Ruff,
changed-file formatting, kit lint, acceptance-snippet compilation and diff checks pass.

Specification difference: `--original-run` and `requires_original_run` are implemented and
documented here/README; no master specification block was authorized for editing.

`2026-11-02` · Ed authorized this tooling change. `refit_phases` in `uat.json` replaces `updates`;
a nonempty `updates` is refused, and no run calls `import --update`. Steps are `copy`, `drydock`
(with `expect_exit`), `build` and `oracle`, validated at discovery (`uat_phases.py`). Copy retains
identity fields and logs hashes to `evidence/refit_copies.jsonl`. A failed oracle fails acceptance,
ends later phases and still scores. An unexpected exit fails the run. The kit checkpoint no longer
deletes run repositories: it renames each to `.git-run-parked` while staging, then restores it,
so kit commits hold run files and run history survives. An interrupted checkpoint is restored
next time. Proof: `tests/test_uat_phases.py`, `tests/test_uat_git.py`, fake runners only.

`2026-10-25` · New receipts retain assertion `passed`, `failed`, and `unverified` counts
and replace inferred `product_defects`/`harness_defects` with
`defect_ownership_undetermined = failed + unverified`. Executing an assertion and obtaining FAIL
does not adjudicate whether the product, criterion, governed source, or environment is defective.
Published receipts remain unchanged. The four-key tally is verified with synthetic block evidence,
including a contradictory-oracle-shaped failure; no published UAT run is executed by these tests.

Specification clarification proposed (not applied): Assertion outcomes record PASS, FAIL, or
UNVERIFIED. Failed and unverified outcomes do not assign defect ownership; diagnosis establishes
whether the product, acceptance criterion, source contract, or execution environment is defective.


`2026-10-25` · The init-through-build steps run through the shared `Lifecycle`
([lifecycle](../topics/lifecycle.md)) with an unattended policy and `diagnose_attempts=0`.
`STAGES` is the lifecycle's stages plus `refit, test, score`. Child argv, labels, numbering,
halts, degraded lines, and evidence are unchanged. Seven fake-runner scenarios matched HEAD
byte for byte. `build_failure_detail` moved to `lifecycle.py`.

`2026-10-25` · The verdict, `STEP ERROR`, and `NOT READY` boxes use `console.box` (rounded,
heading in the top edge): verdict green when passed and red otherwise, `STEP ERROR` red, `NOT READY`
yellow. A child's framed banner arrives plain through the pipe. `StepConsole` paints stderr lines
that begin with a frame edge red and omits the `!` gutter on them. Evidence logs stay plain.

`2026-10-24` · Compact build-status snapshots mark verified and built rows with green checks,
question-blocked rows with a yellow warning, and failed or blocked rows with red failure marks.
The UAT console paints only its terminal presentation; child command evidence remains plain.
When acceptance case totals improve between repair calls, the build repair loop treats that as
forward progress and continues within the configured repair budget. It stops on two consecutive
flat passes by default (`repair_stall_limit`), not on an unchanged aggregate criterion count when
individual conformance totals are improving.

`2026-10-24` · Live step headers use uppercase command/positional argv instead of internal
step labels. The full invocation, preserving argument case and options, remains on the next
line. Counts use the option-free command within each kit: the first occurrence has no suffix;
subsequent occurrences show `[2]`, `[3]`, etc. A streaming first occurrence cannot anticipate
whether a later repeat will occur. Hidden status snapshots do not consume visible counts.
Child stdout `Next:` lines are suppressed, including fragmented lines. Headers and compacted
plan progress are blue, successful completion rules green, and failure boxes red. Final UAT
verdict boxes use the actual destination stream's color capability: green for a passed run,
red otherwise. `NO_COLOR`, redirected streams, and limited terminals retain plain output.
Quiet breadcrumbs, recorded labels, resume step numbers, child evidence, and execution are
unchanged. This supersedes the earlier display of the snapshot's next action.

`2026-10-24` · A failed build's stage blocker preserves the child's stderr (stdout when stderr
is empty or unavailable), up to 12,000 characters, with explicit truncation and both full evidence
paths. Missing diagnostics are stated explicitly. The error names the command and exit code;
`Why blocked` separately explains that the unfinished application prevents acceptance and scoring.
The same diagnostic survives into the run's recorded error. Existing provider blockers still win.
This fixes the hidden persistence-generation error in FxRates `20261025.014047`; it does not
repair the inconsistent generated `Rate` DTO or change published evidence.

`2026-10-24` · Terminal presentation is compacted in `uat_console.py`; child evidence and
execution order are unchanged. Plan progress frames become one line per batch. Copyright,
Git housekeeping, and Claude session ids are omitted. The three status commands still execute
and record full evidence; only build-status totals, frontier, next action, and failed rows are
shown on stdout. Snapshot stderr retains the blocker explanation but omits the duplicate raw
`BLOCKERS.md` dump. Nonzero children receive a `#`-bordered `STEP ERROR` box, except readiness
probes (`NOT READY`). Ordinary partial lines and carriage-return progress continue streaming.
After checkpointing, every result, including `--quiet`, ends with a boxed recorded verdict,
execution and acceptance states, blocker summary, last failed non-status/non-readiness command,
its first three stderr lines (bounded read), run error, and manual attestations. A step failure
can recover; only the final box states the recorded UAT result. Console summaries no longer dump
Markdown artifact inventories. No execution, evidence, report, or exit-code contract changes.

`2026-10-24` · Receipt assertion counts use `build_report.total_checks` as the graded
PASS/FAIL denominator; it already excludes UNVERIFIED results. Failed assertions are
`max(total_checks - passed_checks, 0)` and unverified results are counted separately. Temporary
block-evidence regressions cover mixed failures/exclusions, all-unverified, and no-exclusion
cases. This corrects CsvStat `20261025.011759` reporting zero failed assertions despite one FAIL;
it changes no published receipt or evidence and does not establish the failing criterion's validity.

`2026-10-24` · Read-only companion `helpers/uat_list_failed_runs.sh` uses the cleanup helper's
exact `status: "failed"` selection and symlink exclusions. It prints sorted absolute paths,
one per line, to stdout; counts and unreadable-receipt warnings go to stderr. `--uat-root`
overrides the repository-relative default. Requires Python 3; exit codes are 0 success,
1 filesystem failure, 2 usage error. No deletion flag or writes. Tests use temporary kit trees.

`2026-10-24` · Operator helper `helpers/uat_delete_failed_runs.sh` previews cleanup of
`uat/*/runs/*` using only `result.json` with exact `status: "failed"`; `--delete` removes
those directories. `--uat-root <path>` overrides the repository-relative default. Passed,
degraded, missing, malformed, and unknown receipts are retained; symlinked kit, runs, run,
and receipt paths are skipped. Python 3 is required. Exit codes: 0 success, 1 filesystem
failure, 2 usage error. Run only while UAT is stopped. The helper does not update kit indexes,
checksums, latest-run pointers, or Git histories; the operator reconciles published evidence.
Development verification uses temporary fixtures and never executes against published `uat/`.

`2026-10-24` · Run reports show `BLOCKED: <summary>` when the recorded Target holds blockers,
or `<state> — FAILED` for a failed workflow-state attempt; successful release remains
`PROJECT COMPLETE`. Failure and blocker stamps use the failure style. Markdown and HTML
conformance receipts distinguish a configured suite that was not executed, an explicitly absent
configuration, and missing configuration evidence. Recorded run `ACCEPTANCE.json` is preferred
to the kit's `uat.json`; recorded `-test` executions remain authoritative. Rendering changes no
run verdict or execution result. Published evidence is not rebuilt by development sessions.

`2026-10-24` · Every failed child is checked for an environmental `BLOCKERS.md`, including
optional readiness, verification, and repair calls. A provider halt stops before another child
or another kit starts. The runner still records the failed run; the CLI checkpoints and prints
summaries, counts, attestations, and report links before ending with the blocker banner and
`Error: <recorded run failure>`, including in quiet mode. Ordinary nonzero control-flow results
without an environmental blocker keep their existing handling. Regression evidence:
`tests/test_uat.py::test_a_provider_block_ends_optional_steps_and_the_kit_sweep` and
`tests/test_process_stop.py::test_uat_prints_the_halt_after_reports_and_checkpointing`.

### FxRates Refit final-verdict diagnosis — 2026-11-11

Read-only evidence: `uat/FxRates_RefitTest/runs/20261105.034406/result.json` and
`evidence/commands/` (campaign executed 2026-11-10/11 from the matching original FxRates run).
The recorded FAILED verdict is supported by step 46 (`refit-F03-5-oracle`):
`FAIL: limit criterion has no measurement envelope`. F03's checker reached this assertion after
checking the criterion passed and exactly one retirement remained. Later phases did not execute;
final scoring continued under the existing failed-oracle contract. Release passed the ten original
Sea Trials; that does not establish completion of the Refit campaign. Execution PASS describes
runner execution, not all planned phases succeeding.

Step 48 independently failed `uat-history-default-100` (1 of 35 criteria), although steps 33/34
had verified replacement execution, supersession and an independent 200-point HTTP response.
The final acceptance stdout explicitly records the returned `body["count"]` as 200,
passes `uat-history-default-200` and `uat-history-limit-param`, and totals PASS 34 / FAIL 1.
Earlier F01 steps 21/22 passed the 100-point requirement and independent HTTP check; F02
steps 33/34 passed replacement/supersession and independent 200-point HTTP verification.
These intermediate checks are not full `score ac` totals. Excluding only the retired 100-point
check from the final observed set yields 34/34 passing active checks, not a newly executed score.
The frozen source still contains the old 100-point assertion. This establishes inconsistent
criterion selection between Refit and final acceptance scoring; the corrective code path remains
to be investigated. `uat_console.render_result` selects the last failed command, so its step-48
diagnostic displaces the earlier oracle's stderr while the recorded Error still names step 46.
No UAT command, grader, probe or published-evidence mutation was performed during diagnosis.

### Syntax

```text
drydock uat [<Project>] [--uat-root <path>] [--max-build-passes <n>] [--repair-attempts <n>]
            [--repair-stall-limit <n>] [--capture-output-limit <mb>]
            [--plan-override-model <model>] [--quiet]
drydock uat status <Project> [--run <dir>]
drydock uat resume <Project> [--from <stage>]
drydock uat report [<Project>]
drydock uat <Project> --from-step <n> [--to-step <n>] [--run <dir>]
drydock uat <Project> --steps [--run <dir>]
```

Stages: `import`, `analyze`, `plan`, `verify`, `build`, `refit`, `test`, `score`. Only Ed runs
this command (AGENTS.md §UAT Evidence).

### Rules

`2026-10-24` · **UAT diagnosis requires clean execution as well as operational success.**
`ddk-uat` investigates warnings, rejected artifacts, repairs, defective-output retries, and
source-contract substitutions in running and completed runs, including successful runs. It
starts downstream-failure analysis at the earliest warning, traces the affected artifacts through
later stages, and distinguishes established, ruled-out, and undetermined causal links. Recovered
defects remain actionable and recorded in `design/skills/ddk-uat.md`; later success alone cannot
close them. Reports state the recorded verdict and diagnostic cleanliness (`clean`, `not clean`,
or `undetermined`) separately. Expected contractual observations require source and execution
evidence. The diagnostic classification does not change the runner's recorded verdict or exit
codes. Cost when broken: an upstream warning is dismissed after recovery and its downstream
failure is repaired several steps later while the generating defect remains.

`2026-10-22` · **A child's provider stop is the run's cause.** A required step that fails while the run workspace's `BLOCKERS.md` holds an environmental blocker raises `stopped at <stage>: <reason>` from that file, and `declare_stop` announces the recorded halt rather than its own reason, because the first declaration wins ([process_stops](../process_stops_done.md)). Cost when broken: `result.json` blames the failing block for a provider limit.

`2026-10-14` · **Resume selects the recorded run and its failed stage together.** `drydock uat resume <Project>` selects the recorded run and its failed lifecycle stage as one recovery point. Losing the stage would send the selected run to `init`, which the runner rejects before recovery.

`2026-10-14` · **The CLI resolves run and entry stage before the runner starts.** The CLI resolves the selected run and entry stage before invoking the UAT runner. An explicit `--from <stage>` or `--from-step <n>` supplies the entry stage; otherwise `resume` infers it from the recorded failed command.

`2026-10-22` · **`--plan-override-model` runs the plan stage on its own model.** Every
`drydock plan` child command (create, verify, repair) is invoked with `--plan-override-model
<model>`, so its argv records the model; every other command uses `--model`. `result.json` records it as `environment.plan_model`, and the
executed-model list names both. Cost when broken: a model too weak to plan cannot be measured on
build at all.

`2026-10-14` · **Receipts name the executed model, not the requested one.** Run receipts and kit indexes name models from LLM execution records, preferring the provider-reported model. `requested_model` remains provenance; using it as the run model misattributes routed and mixed-model runs. Report rebuilds derive the model from preserved evidence without rerunning UAT.

`2026-08-10` · **A run distinguishes executed failures from unverified checks.** A check that cannot
reach the code under test settles `UNVERIFIED`, not `FAIL`; a build that stopped part way is a
named shortfall (`degraded`), and the scoring command is not run against it. Cost when broken: the
four-day loop of 2026-08 — runs failing on Drydock's own checkers while reporting product failures.

`2026-08-10` · **A fixture's frozen `SEA_TRIALS.md` is the exam.** A kit may seed
`TECHNOLOGY_STACK.md`, `SEA_TRIALS.md`, `COMPASS.md`, and story guidance after `init`; Analyze never
overwrites an existing `SEA_TRIALS.md`. Cost when broken: the model writes the exam it is graded
on, every run draws a fresh exam, and a regression is undetectable.

`2026-08-22` · **No Commander is present.** Child commands run with `DRYDOCK_UAT=1` and decide
within the fixture's governed inputs, recording each choice instead of asking. Cost when broken: a
run parked on a question no one will answer.

`2026-09-19` · **An unrunnable plan gets one repair, then the run halts.** After `plan`, the run
executes `plan verify`; on failure, one `plan repair`, then verify again and stop if still
unrunnable. A stop declared by an earlier attempt is cleared on re-entry. Cost when broken: the
build spends its repair budget on criteria that cannot execute and stops on a score that never
moved.

`2026-08-10` · **A kit and its run history are one publishable tree.** Each run lives in
`<kit>/runs/<run-id>/` inside the kit's own git repository; `drydock uat report` rebuilds proof
kits from completed runs without rerunning them. Cost when broken: published evidence no longer
attests to the build it describes.

### Mechanism

1. **Resolve** — kits under `--uat-root` (default `<workspace>/uat`); the run directory and
   entry stage are resolved by the CLI.
2. **Seed** — `init` the Target in the run's isolated workspace, then seed the kit's frozen inputs.
3. **Lifecycle** — run each stage as a child `drydock` command with `DRYDOCK_UAT=1`, streaming
   output; `plan` is followed by verify / one repair.
4. **Build loop** — build passes until the frontier is empty or `--max-build-passes` is reached;
   each refit update runs its own build stage.
5. **Score** — the kit's test command runs from the application root, then the score commands.
6. **Record** — `result.json`, the run receipt, and the kit index, with executed models from LLM
   records.

### Exit codes

| Code | Condition |
|---|---|
| `0` | Every selected kit passed. |
| `1` | Any kit failed, or an operational failure. |
| `2` | Usage error (`--from-step` without `<Project>`, invalid step bounds, invalid stage). |

### Spec divergence

- The specification does not document `drydock uat`.

## Decisions

### Executable deterministic Sea Trials blocks
`2026-08-10` · `spec:approved` · `impl:unimplemented`

A Sea Trial settles one of three ways:

1. **Own check** — carries its own Programmatic Acceptance, self-contained, run against the
   finished build.
2. **Bound** — a `Sea Trials: st-NNN` reference reaches a story assertion (the CommonMark case).
3. **Judged or attested** — not deterministically verifiable, by declaration.

Only (3) needs the attestation machinery. (1) removes the binding as a *requirement*: the criterion
that failed a clean 27-of-27 ReadingList run (`78f9233`) had no way to be proved except by a story
declaring `Sea Trials: st-003`.

Own checks obey both cross-cutting rules below: state as oracle, and three-valued outcome.

### proof_integrity analyzers demoted to authoring-time
`2026-08-10` · `spec:approved` · `impl:unimplemented`

The seven analyzers (`analyze_proof`, `analyze_literals`, `analyze_structure`, `analyze_invocation`,
`analyze_shell_escapes`, `analyze_swallowed_output`, tally-vocabulary) are the real prize of the
last four days: each is a documented, tested description of a way an LLM writes a broken assertion.

As **gates** they fight the model after the fact and accumulate false positives.
As **prompt content and authoring-time warnings** they are exactly the corpus that teaches the model
not to write those assertions. Keep the knowledge, drop the enforcement.

Action: convert each analyzer from a blocking defect into (a) prompt guidance in the acceptance
authoring contract, and (b) a warning that may cost marks, never a hard gate.

## Questions

- `2026-10-25` · Proposed specification clarification in Details requires Ed's block-specific approval; implementation is complete independently of that editorial decision.

1. **Two decisions of 2026-08-10 have unverified status.** Executable deterministic Sea Trials
   blocks, and demoting `proof_integrity` analyzers to authoring time (`validate` no longer runs
   them; `acceptance.py`, `acceptance_status.py`, and `ac_repair.py` still import it). Implemented,
   superseded, or open?

## Actions

- `2026-12-04` · Repair-loop step check replays only the failing step, so a fix to an earlier stage whose artifacts that step consumes frozen (Spec Kit companion criteria, step 2 → `score release`, step 16) can never pass it and the loop stops after `--step-tries`. Evidence: loop `logs/uat_loop/20261204.205337/1.1-step.log`, DupFind_speckit DFS-006. Proposed: the repair session names the cause step; the loop replays from it or goes to a fresh run. Closes when a loop with an intake fix reaches a fresh run.
- `2026-12-03` · Console log evidence live proof pending (`uat_transcript.py`, `uat_report._console_block`). Closes when the next live run's `index.html` shows the coloured console panel ending in the verdict box and `sha256sum -c SHA256SUMS` passes with `evidence/console.log` listed.
- `2026-12-02` · Repair loop live proof pending: `helpers/uat_ledger.py`, `helpers/uat_repair_loop.sh`. Closes when one live loop shows a ledger row for each fresh run, repair attempt and step check, and a repair commit with the `Uat-Loop:` trailer adds a frozen case under `tests/fixtures/regressions/`. Unverified: whether a `--from-step`/`--to-step` resume over a Refit kit reproduces its step numbering when build passes vary.
- `2026-11-17` · Future, not scheduled: checkpointed FxRates_RefitSuite phases. Snapshot the whole
  Target workspace (git history, Blueprints, Manifest, LINEAGE, refit state, managed SQLite store,
  built application) after each passing phase so a run can start at R(n). Ed doubts it is
  effective: phases are cumulative, so a checkpoint is valid only for the Drydock revision that
  produced it, and fixes that change ticket or Manifest format (RS-14) invalidate every later
  checkpoint and force a fresh run. `/ddk-uat` scratch replay of the failing step (prompt V14)
  covers the per-phase proof instead. Revisit only if replay proves insufficient.
- `2026-11-14` · FxRates_RefitSuite has never run (kit `2ebddff`). Closes on a run that passes R01–R12, or on diagnosis of the first failing phase. Expected-to-vary assumptions: R08/R09 reset sets, R05 refit exit 1, R07 build exit 1.
- `2026-11-14` · The one-pass FxRates_RefitTest kit (`c23ecac`) is unverified. The currencies
  prefix criterion is new and has never been built. Closes when Ed's run reports PASSED with one
  build under 10 minutes. If over, find the build's "other" time (2m20s of a 2m29s build with no
  agent call, log `20261114.124513.942Z_uat_codex.log` F11.4) in `build_run.py`.
- `2026-11-11` · FxRates_RefitTest `20261105.034406`: local repairs select adopted criteria
  during scoring, follow execution-linked F03 measurement paths and preserve the stopping
  diagnostic in the final box. The run actually contains the limit measurements; the checker
  looked under the criterion ID instead of a measurement-run ID. Live verification is unverified;
  close on Ed's subsequent campaign passing F03 and reaching later phases. Published runs remain
  unchanged. Kit repair: `32e9de6` (21 private tests passed). Private regression results are
  recorded in the associated score/Refit contracts. Full regression 2026-11-11: 4,990
  passed, two skipped, seven failed; two console compatibility failures were fixed and all 25
  console/process-stop checks then passed. Five build regression-sweep tests remain to be
  investigated independently. Repository-wide Ruff reports five existing context-manager
  annotation errors in unchanged files; changed-file Ruff passes.

- `2026-11-02` · Serial `tests/test_uat.py::test_build_blocker_retains_child_error_and_explains_the_stop`
  fails its exact unwrapped-substring assertion in the terminal banner. Reproduced by loading
  unchanged HEAD `uat.py` before pytest; the 382-test parallel command regression passes.
  Close on a separate terminal-width-independent test/formatting correction. No test was weakened
  during kit authoring.
- `2026-11-02` · Ed runs FxRates_RefitTest from FxRates/runs/20261026.202600. Close on recorded
  F00–F02 product/state outcomes. The timestamp identifies the original, not the campaign time.
  F00 requires untouched prepared Core bytes, so replay after F01 stops safely rather than
  overwriting an evolved baseline; phase-level recovery remains unsupported.

- `2026-11-02` · `refit_phases` and retained run repositories have no live run. Closes on Ed's first
  published Refit kit run.
- `2026-10-24` · FxRates `20261025.014047` stops before a build-agent call because
  `blueprint/DATABASE.md:118` declares `Rate` without `rate`, unlike the earlier three-field
  `Rate` outputs. Shared output-row validation now rejects this at admission and verification;
  a fake-runner regression repairs it before freezing, and a temporary SQLite round trip uses
  distinct `Rate` and `RatesDeleteOutput` classes. This is separate from the fixed blocker
  presentation. The local fix is complete; close live verification on Ed's later clean UAT.

- `2026-10-24` · CsvStat `20261025.011759`: local fixes address the five diagnosis ledger
  findings; Ed must verify a fresh run with valid CSV fixtures, post-build native checks,
  complete actionable repair feedback, visible planning warnings, and accurate receipt counts.
  Published evidence is unchanged; close on later clean stage evidence.

- `2026-10-24` · `5e9962e` corrects the CsvStat `20261024.221659` report defects; both ledger
  rows are `unverified` pending later report evidence. Local proof: all 71 report tests pass,
  including failed/blocked plan states and configured/unexecuted conformance. Closes when Ed's
  later generated report preserves these distinctions; published runs remain untouched.

- `2026-10-24` · DupFind `20261024.140514` passed and is not yet diagnosed. It has no ledger rows.

## Working Notes

- `2026-10-24` · Ed strongly prefers the pink and green highlighting and explicitly requests
  more of it. The affected surface (terminal, web reports/QuarterDeck, or chat change display)
  is pending clarification; preserve this preference in subsequent presentation work.

- **Deferred: per-branch stall (P-3a, 2026-08-14).** A failed block would stop only its dependents
  while independent branches keep building, so one run reports every independent defect. Deferred
  as an efficiency gain, not a convergence fix; `build_run` still stops at the first failed block.
- **Deferred: residue observation (§35).** See
  [acceptance_criteria](../topics/acceptance_criteria.md).
- The UAT gate model's history — 31-gate inventory, defect catalog D-001…D-027, 18-run evidence,
  and Parts I–VI — stays in the private `notes/notes_uat_gates.md`. Its current model (Part VII) is
  folded into [score](score.md) and [acceptance_criteria](../topics/acceptance_criteria.md).
