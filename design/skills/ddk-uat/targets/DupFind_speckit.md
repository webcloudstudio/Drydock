# MEMORY: UAT DupFind_speckit

| Field | Value |
|---|---|
| Version | 2026-12-04 V8 |
| Description | Diagnosis memory for the DupFind_speckit kit: Spec Kit intake (constitution, spec, plan), build of `dupfind.py`, baseline grader, then Refit R01 (inclusive `--min-size`). |
| Target | DupFind_speckit |
| Evidence root | `uat/DupFind_speckit/` |

## Intent

Prove that a Spec Kit tree binds, builds a Python stdlib `dupfind.py` that passes the independent
baseline grader, and survives the R01 Spec Kit story edit (inclusive `--min-size`).

## Guardrails

- None.

## Details

### Current contract

Governed by [speckit](../../../topics/speckit.md). Companion criteria are authored by
`speckit.py` with `prompts/speckit_accept.md` and are not amendable by build or diagnose
(`MANIFEST.md`/Compass files only). Each criterion runs from the application root
(`speckit_accept.md` rule). The kit scenarios run `python dupfind.py a b` "from their parent
directory", so criteria must change directory to a temporary tree.

### Gates

| # | Stage / gate | Owner (`file:function`, prompt) | Consumes | Produces | Proof | Status |
|---|---|---|---|---|---|---|
| 1 | init | `init_target.py` | Target name | Target dir | — | passed 20261204.032004 |
| 2 | speckit acceptance authoring | `speckit.py:acceptance_defects`, `speckit_accept.md` V8 | Spec Kit tree | `blueprint/speckit/001-duplicate-groups-us1.md` | `test_acceptance_prompt_requires_an_absolute_entry_before_changing_directory`, `test_prose_database_interface_is_corrected_before_build`, `test_acceptance_prompt_starts_relative_arguments_in_the_directory_holding_them`, `test_acceptance_prompt_measures_a_universal_guarantee_on_its_error_path`, `test_acceptance_prompt_keeps_the_target_of_an_excluded_link` | passed 20261205.015717 (12/12 ran); fixed-unverified DFS-005, DFS-006; DFS-001 fixed 20261204.143747; DFS-003 intake unverified |
| 3 | speckit coverage | `speckit.py:coverage` | companions, obligations | `DECISIONS.json` | — | passed 20261204.032004 |
| 4 | ready frontier | `status --ready` | Manifest | buildable stories | — | passed 20261204.032004 |
| 5 | build + acceptance | `build_run.py:build_target`; `service_contracts.py:consumption_snapshot` parses `## Database Interface` | Manifest, criteria | `dupfind.py` | `test_prose_database_interface_pins_nothing_without_a_repository`; replay of the pin on the run Target at `f0ba878` → `[]` | consumption pin passed loop step check 20261204.143747 (DFS-003 build side); acceptance failing DFS-004 (cause at 2) |
| 6 | baseline grader | `grader/baseline.py` | app | rc | — | passed 20261204.225414 |
| 7 | score release | `score.py`, release judge | evidence, spec | `score-release.json` | — | failing DFS-006 20261205.015717 (cause at 2); DFS-005 FR-007 MET 20261205.015717 |
| L | outer repair loop halt check | `helpers/uat_repair_loop.sh:abort_on_halt` | console log, `BLOCKERS.md` | abort or repair | `test_a_uat_stage_halt_goes_to_repair_instead_of_aborting_the_loop` | fixed-unverified DFS-002 |
| 8 | Refit R01 | `refit.py`, `grader/baseline.py` | R01 overlay | app | — | not reached |

### Run history

| Run | Drydock rev | Provider / model | Furthest gate passed | Failing gate | Finding | Outcome |
|---|---|---|---|---|---|---|
| 20261205.015717 (loop 20261204.205337 iter 1 step check, step 16) | 84f85e4d | codex / gpt-6-luna | 6 baseline grader (frozen build) | 7 score release FR-002 NOT MET (cause at 2, frozen) | DFS-006 | unverifiable by step check; verdict NONE |
| 20261205.015717 (loop 20261204.205337 iter 1) | 70206964 | codex / gpt-6-luna | 6 baseline grader (build 12/12) | 7 score release FR-002 NOT MET (cause at 2) | DFS-006 | unverified |
| 20261204.225414 (loop 20261204.175034 iter 1) | 4be84009 | claude / haiku-5-5 | 6 baseline grader (build 16/16) | 7 score release FR-007 NOT MET (cause at 2) | DFS-005 | unverified |
| 20261204.143747 (loop 20261204.093444 step check 2) | 476f667c | codex / gpt-6-luna | 5 consumption pin | 5 build acceptance 0/6 (cause at 2) | DFS-004 | open; loop stopped at --step-tries 2 |
| 20261204.143747 (loop resume, step 9) | 214a93e8 | — (no agent call) | 4 ready | 5 build consumption pin | DFS-003 | recurred → build-side fix, unverified |
| 20261204.143747 | 5e862fa3 | codex / gpt-6-luna | 4 ready | 5 build (Blueprint parse, cause at 2) | DFS-003 | unverified |
| 20261204.032004 | cc117a9f | codex / gpt-6-luna | 4 ready | 5 build acceptance (cause at 2) | DFS-001, DFS-002 | unverified |

### Findings

1. **DFS-001 · Drydock prompt · unverified.** Run 20261204.032004, kit revision 2775e7ff, Drydock
   cc117a9f, codex/gpt-6-luna. Both builds failed 12/12 criteria; diagnose ×2 could not repair
   (criteria file not amendable). Every criterion in
   `workspace/targets/DupFind_speckit/blueprint/speckit/001-duplicate-groups-us1.md` sets
   `entry = "dupfind.py"`, asserts `os.path.isfile(entry)` from the app root (CSS-003 rule), then
   runs `subprocess.run(["python", entry, ...], cwd=tmp)`. The relative path resolves inside `tmp`:
   `evidence/repair/block-1/91816a13-….log` shows rc 2,
   `python: can't open file '/tmp/tmpl3h6n67v/dupfind.py'`. 12/12 criteria use `cwd=`, 0 use
   `abspath`. The build agent reported the exact blocker; `MANIFEST.md:20` note could not help.
   Cause: `speckit_accept.md` V4 says criteria run from the app root and must assert the entry
   file exists, but says nothing about changing directory; the CSS-003 rule made the relative
   name look correct at the check. Product code is not implicated (no criterion reached it).
   The "pytest unavailable / unsupported inherited option" note in build 2 is incidental noise.
   **Proposed repair:** `prompts/speckit_accept.md` V5 rule: resolve the entry file to an absolute
   path at the app root before any directory change
   (`entry = os.path.abspath("<entry file>")`, assert it exists, pass `entry` with `cwd=`); never
   pass a relative application path to a process started in another directory. Regression:
   prompt-assembly test asserting the rule text; deterministic neighbour: run the recorded
   s1 criterion with `abspath` against a stub `dupfind.py` → reaches the program. Rerun boundary:
   fresh UAT run (criteria are frozen at speckit intake).
   Missing enforcement (note, not repair): no deterministic check rejects a relative entry with
   `cwd=`; prompt rule only.

2. **DFS-002 · Drydock helper · unverified.** Run 20261204.032004 ran under
   `helpers/uat_repair_loop.sh` (loop `logs/uat_loop/20261203.221715/`, no ledger written). The loop
   exited at `abort_on_halt` with no repair session. Cause: `uat.py` `halt()`→`declare_stop`
   records every exhausted build as an *environmental* `uat stage` blocker, so the error reads
   `stopped at initial-build-2`. `abort_on_halt` greps `": stopped at "` and treats it as a declared
   halt that a repair session must not judge. That rule was meant for provider halts. Result: the
   loop never repairs a build that exhausted its repair budget, the most common failure.
   Proposed: `abort_on_halt` aborts only when `BLOCKERS.md` holds an environmental blocker whose
   class is not `uat stage` (provider/auth/rate limit); a `uat stage`-only halt goes to the ledger
   and repair. Regression: a shell test feeding the loop a log and BLOCKERS.md of each class.

3. **Repair 2026-12-03 (DFS-001, DFS-002), implemented, locally verified.** Commit: see
   `git log --grep DFS-001`. `speckit_accept` V5 absolute-entry rule; frozen case
   `tests/fixtures/regressions/speckit/relative-entry-with-cwd/` (recorded s1 criterion fails a
   correct stub, the `abspath` variant passes). `abort_on_halt` reads `BLOCKERS.md` from the
   console's `Blocker details:` line and repairs a `uat stage`-only halt; the old `- Build target:`
   lookup never matched a console log. Replay of `abort_on_halt` on loop logs `20261203.221715`
   (DupFind) and `20261203.222939` (FxRates) → `going to repair`. No speckit intake replay was run
   (a real-model call would re-author criteria; proof is the next fresh run).

4. **DFS-003 · Drydock · unverified.** Run 20261204.143747, kit 2775e7ff, Drydock 5e862fa3,
   codex/gpt-6-luna, loop 20261204.093444 iteration 1. `07-initial-build-1` exited 1 before any
   agent call: `Blueprint: ## Database Interface states no entry`. The single speckit reply
   (`evidence/prompt_outputs/…_speckit_codex.output.txt:310`) appended, unasked (no `DATABASE.md`,
   plan `Storage: N/A`), a `## Database Interface` whose body was prose: "No database operations
   are required; …". `speckit.py:_extract_acceptance` keeps that section, but
   `acceptance_defects` never parsed it, so speckit exited 0 and the build's
   `consumption_snapshot` → `parse_database_interface` rejected the companion. Diagnose (08)
   found nothing to repair (no live failure recorded). Cause: missing validation at the producing
   gate. **Repair, implemented, locally verified:** `acceptance_defects` runs
   `parse_database_interface` on the companion, so a malformed section spends the existing one
   correction call naming the grammar; `speckit_accept` V6 says omit the section, or write
   exactly ``- None — <why>.``. Frozen case
   `tests/fixtures/regressions/speckit/prose-database-interface/` (recorded reply + kit Spec Kit
   inputs); replay fails on 5e862fa3 with the build's exact error, passes after the fix; neighbor:
   the reply without the section needs one call. Commit: `git log --grep DFS-003`. No real-model
   replay (fresh run is the proof; criteria are frozen at speckit intake). Rerun: fresh run.

5. **DFS-003 recurrence · Drydock · unverified.** Loop 20261204.093444 iteration 1 resumed step 9
   after 214a93e8 and failed with the same signature. 214a93e8 fixes intake only. The resumed
   build reads the companion speckit committed before that fix, so no intake change can reach
   it. Second cause, at the consumer: `consumption_snapshot` demanded an entry in a Target with
   no `DATABASE.md`, where nothing can be cited (any citation would fail
   `Consumed DATABASE has no applied/selected revision`). **Repair, implemented, locally
   verified:** `parse_database_interface(require_entry=...)`; the pin passes
   `require_entry=database_id is not None`. Malformed bullets still raise, and a Target with
   `DATABASE.md` still requires an entry. Frozen case
   `tests/fixtures/regressions/build/prose-database-interface-no-repository/` (committed companion,
   identity stamp stripped); replay fails on 214a93e8 with the build's exact error, passes after;
   neighbors: with-repository rejection, malformed bullet rejection; downstream `consumer_owed`
   accepts the pin. No other build-path reader of the section (grep of `build*`, `refit_build`,
   `acceptance*`). Deterministic replay: `/tmp/dfs003-replay.qvGt` (run Target checked out at
   `f0ba878`, pre-build) → pin `[]`. No real-model build replay. Commit: `git log --grep 'DFS-003 recurrence'`.
   `.gitignore`'s `build/` hid `tests/fixtures/regressions/build/`; now excepted.

6. **DFS-004 · Drydock prompt (contributing: kit wording) · unverified.** Loop 20261204.093444 step
   check 2, run 20261204.143747, kit 2775e7ff, Drydock 476f667c, codex/gpt-6-luna. The pin now
   passes; build reached `dupfind.py` and failed 6/6 programmatic criteria twice (no progress →
   stop), diagnose could not amend `speckit/001-duplicate-groups-us1.md`; loop exited at
   `--step-tries 2`. Every directory-scenario criterion in
   `workspace/targets/DupFind_speckit/blueprint/speckit/001-duplicate-groups-us1.md:47-59` creates
   `a`,`b` under `root = TemporaryDirectory()` but runs `[entry, "a", "b"]` with
   `cwd=os.path.dirname(root)` → program correctly prints `error: not a directory`, rc 1
   (`evidence/block-1.md:168-169`). Kit spec.md:15 says "from their parent directory" (parent of
   `a` and `b` = `root`); the model read it as the parent of the temp root. The build agent's
   `AC_BROKEN` claim (`logs/20261204.150211.673Z_…output.txt`) is correct. DFS-001 is fixed by
   this run: entry is `os.path.abspath`, acceptance reached the program. Product not implicated.
   **Proposed repair:** (1) kit: spec.md scenario 1 in `speckit/` and `changes/R01/` → "from the
   directory that contains `a` and `b`". (2) `prompts/speckit_accept.md` V7: relative path
   arguments must name paths created directly under the process `cwd`; create fixtures in the
   directory passed as `cwd`. Regression: prompt text test; replay the recorded s1 criterion with
   `cwd=root` against a stub `dupfind.py` → rc 0. Rerun boundary: fresh run (criteria frozen at
   intake). Escalation (decision): second consecutive companion-criterion defect in this kit
   (DFS-001, DFS-004) where the build agent diagnosed it exactly and nothing could act —
   `build.md` deferred Action `2026-10-20` (`AC_BROKEN` on a binding criterion has no repair
   route). Enforcement: `plan verify` `relative-argument-cwd` (repair 2 below).
   **Repair 2026-12-04, implemented, locally verified:** kit spec.md (both copies) states the
   working directory for every scenario; DupFind `sources/INSTRUCTIONS.md` rule 4 states how a
   relative `<directory>` resolves (matches `bin/run.sh`). `speckit_accept` V7 cwd rule. Frozen case
   `speckit/relative-args-outside-cwd`: recorded s1 fails a directory-checking stub, `cwd=root`
   passes. Commit: `git log --grep DFS-004`. No real-model speckit replay.
   **Repair 2026-12-04 (2), implemented, locally verified:** speckit runs `plan verify` on
   companions with one correction call; new verify rule `relative-argument-cwd` flags the 6 failing
   criteria of the recorded companion and passes them with `cwd=root`. The recorded reply now takes
   3 intake calls (author, Database Interface correction, verify correction). Commit:
   `git log --grep 'relative-argument-cwd'`. No real-model speckit replay.

7. **DFS-005 · Drydock prompt · unverified.** Run 20261204.225414, kit 4f3479c2, Drydock
   4be84009, claude/haiku-5-5. DFS-004 is cleared by this run: build passed 16/16 criteria and
   the baseline grader passed. `score release` failed 7 of 8: FR-007 NOT MET. The judge made
   `t4/q` unreadable (chmod 000), and `dupfind.py` exited 1 (`evidence/commands/16-score-release.stderr.log`).
   FR-007 says the exit code is 0 whenever all arguments are directories, and that diagnostics go to stderr.
   Chain: (a) the first speckit reply cited no FR-007 and was rejected. The retry added
   `…-all-directories-exit-0`, a clean tree with no error (`blueprint/speckit/001-duplicate-groups-us1.md:370`).
   Recovery cleared the coverage check but left the guarantee unmeasured on its error path.
   (b) The build agent had spec.md in context but declared "the spec does not define" unreadable files
   and chose exit 1 (`evidence/block-1.md:325,335`, a Low Blueprint decision that nothing reviews).
   (c) The release judge is correct on the literal text. Earliest correctable gate: 2.
   **Repair, implemented, locally verified:** `speckit_accept` V8 universal-guarantee rule. Frozen
   case `speckit/universal-guarantee-error-path` (accepted reply + kit Spec Kit inputs). The replay
   fails on 4be84009 and passes after the fix. Commit: `git log --grep DFS-005`. No real-model speckit replay was run.
   The proof is a fresh run (criteria are frozen at intake). Missing enforcement (note): prompt-only.
   Build-agent Blueprint decisions that contradict a source requirement are not checked.

8. **DFS-006 · Drydock prompt · unverified.** Run 20261205.015717, kit 4f3479c2, Drydock 70206964,
   codex/gpt-6-luna. Gate 7 of 8. Build passed 12/12 criteria, baseline grader passed, FR-007 MET
   (DFS-005 rule held). `score release` failed 7 of 8: FR-002 NOT MET. The judge made `a/link` point
   to `a/z`, and `dupfind.py` omitted both `a/z` and its identical `a/sub/a`. Cause: the authored
   criterion `001-duplicate-groups-us1-fr002` (`blueprint/speckit/001-duplicate-groups-us1.md:180-206`)
   creates the regular file `a/link-target` with the same bytes as `a/nested/x` and `b/y`, links
   `a/link` to it, and expects only `a/nested/x\nb/y\n`. FR-002 makes every regular file a
   candidate, so the correct output includes `a/link-target`. The criterion is specification
   contamination: the build agent implemented `symlink_targets` to satisfy it (`dupfind.py:21-41`).
   Not recovered: the speckit retry (FR-003/FR-004 uncited) kept the criterion unchanged.
   `status --check` rc 1 at step 9 is the expected awaiting-oracle state (`lifecycle.py` `_awaiting_oracle`).
   **Repair, implemented, locally verified:** `speckit_accept` V9 exclusion rule. Frozen case
   `speckit/excluded-kind-hides-its-target` (accepted reply + kit Spec Kit inputs). The replay fails
   on 70206964 and passes after. The test also runs the recorded criterion against a spec-correct stub
   (fails) and with `a/link-target` added (passes). Commit: `git log --grep DFS-006`. No real-model
   speckit replay. Proof is a fresh run (criteria frozen at intake). Missing enforcement (note):
   prompt-only. Second companion-criterion defect in this kit caught only by
   the release exam (DFS-005, DFS-006). Nothing checks authored expected values against the sources.
   **Step check 2026-12-04 (loop 20261204.205337 iter 1, Drydock 84f85e4d):** step 16 re-scored the
   same `dupfind.py` and failed FR-002 identically (judge probe: symlink-targeted regular file
   omitted). Not a recurrence of the cause: the companion criteria were authored at step 2 and the
   step check replays only step 16, so the V9 intake rule cannot reach it. No new Drydock defect in
   `src/drydock/` or `prompts/`; verdict NONE. Loop defect recorded under Actions.

## Decisions

- None.

## Questions

- None.

## Actions

- `2026-12-04` · Repair-loop step check cannot observe an upstream-stage fix: `helpers/uat_repair_loop.sh` step check replays only the failing step (16) on frozen artifacts from the cause stage (2), so an intake fix (84f85e4d) always reads as "step failed" and the loop stops after `--step-tries`. Evidence: `logs/uat_loop/20261204.205337/1.1-step.log`. Not fixed in-loop (the running bash script must not be edited, and the session scope was `src/drydock/`/`prompts/`). Proposed: the repair session names the cause step; the loop step-checks from that step or goes to a fresh run. Closes when a loop with an intake fix reaches a fresh run.
- `2026-12-04` · DFS-006 unverified (`speckit_accept` V9). Closes when a fresh run's FR-002 criterion expects a link's regular-file target and `score release` marks FR-002 MET.
- `2026-12-04` · DFS-005 *Closed 2026-12-04*: run 20261205.015717 `score release` marked FR-007 MET.
- `2026-12-04` · DFS-004 unverified (kit wording + `speckit_accept` V7 implemented); closes when a fresh run's directory criteria run with `cwd` equal to the fixture root and build acceptance passes s1-s4. `2026-12-04` Ed: no `AC_BROKEN` routing change; prevent at authoring. Speckit shares diagnose's `ac_repair`, which selects only `malformed` or non-binding `DISPUTED` criteria; these were binding (expected values cited from spec.md) and VALID baseline-red, so nothing was selected.
- `2026-12-04` · DFS-003 unverified: closes when a fresh run's speckit companion passes `drydock build`'s Blueprint parse (prose `## Database Interface` corrected or absent), and when the loop's resumed step 9 on 20261204.143747 passes the consumption pin (build-side fix).
- `2026-12-03` · DFS-002 unverified: closes when a live loop starts a repair session after a `uat stage` halt.
- `2026-12-03` · DFS-001 *Closed 2026-12-04*: run 20261204.143747 criteria use `os.path.abspath` entry; acceptance reached `dupfind.py`.

## Working Notes

- None.
