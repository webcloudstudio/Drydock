# MEMORY: UAT FxRates_speckit

| Field | Value |
|---|---|
| Version | 2026-12-02 V1 |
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
| 6 | US1 prebuild verification | `acceptance_status.py` | Authored CLI criteria and empty tree | Pinned verification | `evidence/acceptance-status.json` and scratch replay | failing FXS-001 |
| 7 | US1 execution | `build_run.py` | Candidate and criteria | 9/9 passing checks | `evidence/block-2.md` | passed 20261203.042313 |
| 8 | US1 publication | `refit_build.py:passing_defects` | Execution and pinned verification | Block verdict | `evidence/block-2.md` | failing FXS-001 |
| 9 | Remaining baseline Build, acceptance and scoring | [UAT](../../../commands/uat.md) | Completed candidate | Passing baseline receipt | Kit receipt | not reached |
| 10 | R01 campaign | [UAT](../../../commands/uat.md) | Passing baseline receipt | R01 verdict | Campaign receipt | not reached |

### Run history

| Run | Drydock rev | Provider / model | Furthest gate passed | Failing gate | Finding | Outcome |
|---|---|---|---|---|---|---|
| 20261203.042313 | `8644ea59` | Claude / `claude-haiku-5-5` | US1 candidate execution | US1 verification and publication | FXS-001 | ERROR, acceptance NOT_RUN |

### FXS-001 — Authored invalid-date criterion accepts a missing CLI

The authored `001-dated-quotes-us1-invalid-calendar-date` check accepts status 2, empty stdout and any nonempty stderr. Python produces exactly those observations when it cannot open `fxrates.py`. Scratch execution of all nine preserved US1 criteria in a temporary directory without the CLI reproduced the false pass for that criterion alone. The receipt records one empty-tree `PREBUILD_PASSES` criterion (`f3e7967b-6f5b-56b8-a201-1ee404281486`). The postbuild 9/9 execution left that pinned verification intact. Build exited 1 at `initial-build-1`. Diagnosis reported the verification stop, UAT wrote `BLOCKERS.md`, and `abort_on_halt` exits before the outer repair session and ledger recording.

Proposed correction in `prompts/speckit_accept.md`: require CLI error-path probes to establish that the application entry point exists before invocation, then assert source-defined output and exit behavior. An offline regression should prove that the recorded probe fails with the entry point absent and passes with a CLI that rejects the invalid date with the required diagnostic. Fresh baseline UAT is required to regenerate the governed criterion. Commit `2904961b` corrects the publication gate for the observed halt. Build now reports and excludes this status from proof. Connected offline tests exercise both classifications with and without usable evidence. Full offline suite: 5323 passed, 2 skipped. Outcome: unverified in UAT.

## Decisions

- None.

## Questions

- None.

## Actions

- `2026-12-02` · FXS-001 publication fix is locally verified. Close with a fresh baseline showing US1 publishes with usable proof and the prepassed check receives zero credit.

## Working Notes

- The preceding loop preflight log `logs/uat_loop/20261202.232017/0-gate.log` ended with `KeyboardInterrupt`.
