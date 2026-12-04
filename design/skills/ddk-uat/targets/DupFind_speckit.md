# MEMORY: UAT DupFind_speckit

| Field | Value |
|---|---|
| Version | 2026-12-03 V3 |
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
| 2 | speckit acceptance authoring | `speckit.py`, `speckit_accept.md` V5 | Spec Kit tree | `blueprint/speckit/001-duplicate-groups-us1.md` | `test_acceptance_prompt_requires_an_absolute_entry_before_changing_directory` | fixed-unverified DFS-001 |
| 3 | speckit coverage | `speckit.py:coverage` | companions, obligations | `DECISIONS.json` | — | passed 20261204.032004 |
| 4 | ready frontier | `status --ready` | Manifest | buildable stories | — | passed 20261204.032004 |
| 5 | build + acceptance | `build_run.py:build_target` | Manifest, criteria | `dupfind.py` | — | failing DFS-001 (0/12) |
| 6 | baseline grader | `grader/baseline.py` | app | rc | — | not reached |
| 7 | score | `score.py` | evidence | report | — | not reached |
| L | outer repair loop halt check | `helpers/uat_repair_loop.sh:abort_on_halt` | console log, `BLOCKERS.md` | abort or repair | `test_a_uat_stage_halt_goes_to_repair_instead_of_aborting_the_loop` | fixed-unverified DFS-002 |
| 8 | Refit R01 | `refit.py`, `grader/baseline.py` | R01 overlay | app | — | not reached |

### Run history

| Run | Drydock rev | Provider / model | Furthest gate passed | Failing gate | Finding | Outcome |
|---|---|---|---|---|---|---|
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

## Decisions

- None.

## Questions

- None.

## Actions

- `2026-12-03` · DFS-002 unverified: closes when a live loop starts a repair session after a `uat stage` halt.
- `2026-12-03` · DFS-001 unverified: closes on a fresh run whose criteria use an absolute entry with
  `cwd=` and whose build acceptance reaches `dupfind.py`.

## Working Notes

- None.
