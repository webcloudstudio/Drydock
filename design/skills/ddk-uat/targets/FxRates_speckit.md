# MEMORY: UAT FxRates_speckit

| Field | Value |
|---|---|
| Version | 2026-12-03 V2 |
| Description | Spec Kit dated-quote CLI baseline and R01 campaign diagnosis |
| Target | FxRates_speckit |
| Evidence root | `uat/FxRates_speckit/` |

## Intent

Build and grade the dated-quote CLI from the native Spec Kit, then grade the R01 change from a passing baseline.

## Guardrails

- None.

## Details

### Current contract

[Build](../../../commands/build.md) requires passing execution and valid pinned verification to publish a versioned block. [UAT](../../../commands/uat.md) requires a passing baseline receipt before the R01 campaign. The repair loop exits on a declared halt before recording a repair iteration.

### Gates

| # | Stage / gate | Owner | Consumes | Produces | Proof | Status |
|---|---|---|---|---|---|---|
| 1 | Offline preflight | `helpers/uat_repair_loop.sh` | Drydock checkout | Offline result | `logs/uat_loop/20261202.232026/0-gate.log` | passed |
| 2 | Init | `init_target.py` | Kit target | Workspace | Command receipt | passed 20261203.042313 |
| 3 | Spec Kit integration | [speckit](../../../commands/speckit.md) | Run-local Spec Kit tree | Four Manifest nodes and acceptance companions | Command receipt | passed 20261203.042313 |
| 4 | Initial Build readiness | `status.py` | Manifest | Ready frontier | Command receipt | passed 20261203.042313 |
| 5 | Foundation publication | `refit_build.py` | Foundation candidate | Applied foundation | `evidence/block-1.md` | passed 20261203.042313 |
| 6 | US1 prebuild verification | `acceptance_status.py` | Authored CLI criteria and foundation stub | Pinned verification | `evidence/acceptance-status.json` and scratch replay | passed 20261204.033232 (3 prepassed, diagnostic) |
| 7 | US1 execution | `build_run.py` | Candidate and criteria | 9/9 passing checks | `evidence/block-2.md` | passed 20261204.033232 |
| 8 | US1 publication | `refit_build.py:passing_defects` | Execution and pinned verification | Block verdict | `evidence/block-2.md` | passed 20261204.033232 |
| 9 | US2 publication | `refit_build.py` | US2 criteria | Presatisfied block | `evidence/block-3.md` | passed 20261204.033232 |
| 10 | Polish execution | `build_run.py` | Model-authored `README.md` (T008) | 6/6 passing checks | `evidence/block-4.md` | passed 20261204.033232 |
| 11 | README epilogue | `build_run.py` → `readme_generate.py:generate_readme` | Candidate tree | README only when absent or marker-bearing | `tests/test_refit_build.py::test_build_epilogue_keeps_governed_readme_and_publishes` | fixed-unverified FXS-002 |
| 12 | Final governing verification | `refit_build.py:RefitPublication.finish` | Epilogue-modified candidate | Published baseline | Same connected test (finish publishes) | fixed-unverified FXS-002 |
| 13 | Baseline acceptance and scoring | [UAT](../../../commands/uat.md) | Completed candidate | Passing baseline receipt | Kit receipt | not reached |
| 14 | R01 campaign | [UAT](../../../commands/uat.md) | Passing baseline receipt | R01 verdict | Campaign receipt | not reached |

### Run history

| Run | Drydock rev | Provider / model | Furthest gate passed | Failing gate | Finding | Outcome |
|---|---|---|---|---|---|---|
| 20261204.033232 | `a13fcb02` | Claude / `claude-haiku-5-5` | Polish execution 6/6 | README epilogue / final governing verification | FXS-002 | ERROR, acceptance NOT_RUN; FXS-001 publication gate passed |
| 20261203.042313 | `8644ea59` | Claude / `claude-haiku-5-5` | US1 candidate execution | US1 verification and publication | FXS-001 | ERROR, acceptance NOT_RUN |

### FXS-001 — Authored invalid-date criterion accepts a missing CLI

The authored `001-dated-quotes-us1-invalid-calendar-date` check accepts status 2, empty stdout and any nonempty stderr. Python produces exactly those observations when it cannot open `fxrates.py`. Scratch execution of all nine preserved US1 criteria in a temporary directory without the CLI reproduced the false pass for that criterion alone. The receipt records one empty-tree `PREBUILD_PASSES` criterion (`f3e7967b-6f5b-56b8-a201-1ee404281486`). The postbuild 9/9 execution left that pinned verification intact. Build exited 1 at `initial-build-1`. Diagnosis reported the verification stop, UAT wrote `BLOCKERS.md`, and `abort_on_halt` exits before the outer repair session and ledger recording.

Proposed correction in `prompts/speckit_accept.md`: require CLI error-path probes to establish that the application entry point exists before invocation, then assert source-defined output and exit behavior. An offline regression should prove that the recorded probe fails with the entry point absent and passes with a CLI that rejects the invalid date with the required diagnostic. Fresh baseline UAT is required to regenerate the governed criterion. Commit `2904961b` corrects the publication gate for the observed halt. Build now reports and excludes this status from proof. Connected offline tests exercise both classifications with and without usable evidence. Full offline suite: 5323 passed, 2 skipped. Outcome: unverified in UAT.

### FXS-002 — Build's README epilogue overwrites the governed README

Run 20261204.033232, Drydock `a13fcb02`, Claude `claude-haiku-5-5`, layer Drydock. Spec Kit task T008 makes `README.md` a governed deliverable, and polish criteria `82df4d02` (CLI form, DATE, CUR rule), `146669a3` (header, UTF-8) and `c66bab79` (exit codes 1–5) assert its content. Block 4 wrote it and passed 6/6. After the last step `build_run.py` calls `generate_readme`, which unconditionally writes a generic README (`readme_generate.py:381-382`). `RefitPublication.finish` (`refit_build.py:1566`) detects the changed tree, reruns the measured criteria, all three README checks fail, the candidate is recovered and Build exits 1. Diagnose then exits 1 as a consequence. Reproduction: `generate_readme` on a scratch copy of the run's target and build tree, then the three criterion bodies from `blueprint/speckit/001-dated-quotes-polish.md`: each fails (`CLI form not documented`, `header line not documented`, `exit code 1 ... not documented`). Prior commits `9e6f4a69`, `efebad42` introduced and refined the epilogue. No contract in [document](../../../commands/document.md) or [build](../../../commands/build.md) authorizes replacing an application-authored README.

Proposed repair: `generate_readme` writes a provenance marker line and overwrites `README.md` only when it is absent or carries that marker. Explicit `drydock document assemble readme` keeps its current overwrite. Regression: build tree holding an authored README is unchanged after the Build epilogue and `finish` publishes; neighbor: an absent or marker-bearing README is regenerated. Rerun boundary: fresh baseline (or resume at `initial-build-1`; inputs unchanged).

Fix (2026-12-04): `GENERATED_MARKER` guard in `generate_readme`; `assemble readme` passes `replace=True`. The connected regression `test_build_epilogue_keeps_governed_readme_and_publishes` uses the run's real `readme-data-format` criterion. It fails on the old code with this run's `Final candidate failed independent governing verification`, and with the fix it publishes and keeps the README. Neighbor tests: an absent README is generated and published, and a marker-bearing one is refreshed. Scratch replay was not run: the failing argv is a full `drydock build` whose earlier blocks require model calls, and the deterministic epilogue path is fully covered by the connected test. Outcome: unverified.

Why no self-repair: Build's six repair attempts never ran, because the failure comes after the last step in `finish`, and any retry would have been overwritten by the same epilogue. `diagnose --apply` amends only Target files and reported `no repair applied`. `helpers/uat_repair_loop.sh` at the run's time aborted on every declared halt. `2bd8ac28` (23:51, after this 22:29 loop) sends `uat stage` halts to a repair session.

## Decisions

- None.

## Questions

- None.

## Actions

- `2026-12-02` · FXS-001 publication fix is locally verified. *Closed 2026-12-03*: run 20261204.033232 published US1 with three prepassed checks recorded as diagnostic (`evidence/block-2.md:100-108`). Prompt-side entry-existence change remains unverified for the absent-entry case, since the foundation stub existed.
- `2026-12-04` · FXS-002 fixed locally, unverified. Close with a baseline whose final verification passes with the T008 README intact.

## Working Notes

- Every block reports `Missing context: compass: COMPASS.md`; the block-4 model listed it as a blocker yet proceeded. Spec Kit Targets carry no Compass. Not causal here; unproved whether the stacked-context warning should be suppressed for Spec Kit Targets.
- The preceding loop preflight log `logs/uat_loop/20261202.232017/0-gate.log` ended with `KeyboardInterrupt`.
