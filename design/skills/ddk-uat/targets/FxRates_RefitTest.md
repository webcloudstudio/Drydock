# MEMORY: UAT FxRates_RefitTest

| Field | Value |
|---|---|
| Version | 2026-11-02 V1 |
| Description | Refit release kit diagnosis: F00 baseline, F01 History delta and F02 Load intake. |
| Target | FxRates (kit FxRates_RefitTest; the copied Target keeps its name) |
| Evidence root | /mnt/c/Users/barlo/projects/drydock/uat/FxRates_RefitTest |

## Intent

Preserve evidence-backed diagnosis of the first Refit release runs for Ed's review and rerun.

## Guardrails

- `2026-11-02` · UAT and published evidence are owned by Ed; diagnosis never executes or mutates them.

## Details

### Current contract

The kit is governed by its `README.md` and `uat.json`, and Refit behavior by
[refit](../../../commands/refit.md) and [uat](../../../commands/uat.md). F00 must establish a
passing baseline before any change. Generated Target names say FxRates, the kit name is distinct.

### Run 20261026.202600 — first Refit run, 2026-11-02

Receipt: failed / execution ERROR / acceptance NOT_RUN; refit-F00-3-drydock (`build --override`)
exit 1; Drydock 0.8.0 at 98b8d81; codex gpt-5.6-luna. F00 oracle passed. F01 and F02 not reached.

**RT-001 — Refit tracer made a FastAPI import exceed the 120s check budget; Drydock; unverified.**
Criterion 926e352e (FEATURE-AppServer.md) only imports FastAPI and constructs its client. It timed
out at exactly 120s three times (traces 19:57:31, 20:04:09, 20:06:10) with zero observations, while
the seven checks that do not import FastAPI passed under the same tracer. The agent's uninstrumented
run of the same declarations passed and its suite finished in 8.69s, so the product is not hung.
Cause: `Rigging/languages/python/acceptance/measurement.py` called `Path.resolve()` on every Python
call. The venv lies inside the measurement root, so the early prefix exit missed it and each call
statted every path component over /mnt/c. Reproduction on /mnt/c with the repository venv:
`import fastapi, pydantic` took 3.8s plain and still ran at 280s traced (killed; user+sys 25s).
Fix: per-file decision cache and lexical exclusion of the environment before resolving; the same
import takes 2.3s traced. Regression: `tests/test_refit_measurement.py::
test_tracer_does_not_touch_the_disk_for_each_call_inside_the_root`, red on the old tracer. Fix
commit: 33d193b. Outcome: unverified until F00 passes in a rerun.

## Decisions

- None.

## Questions

- None.

## Actions

- `2026-11-02` · RT-001: `drydock uat resume FxRates_RefitTest` must pass block-2 and F00. A
  block-2 `existing_behavior` FAIL and `baseline-red` for 926e352e were recorded under the defect
  (`refit/traces`, `evidence/acceptance-status.json`). If the resume misreads them, closure needs a
  fresh run from the original.
- `2026-11-02` · RT-002, not repaired: a timeout is labelled `reason=kit-fault` and stops after one
  call while its text blames a loop in built code and the failure says `resource exhaustion`
  (`acceptance.py:125`, `build_run.py:4191`). This run shows a third cause, the harness. Closes when
  the timeout report names what was actually established.
- `2026-11-02` · RT-003, not repaired: the failure names the wrong story (`FAILED story=database`,
  failing story app_server) and prints `Code: (assertion not captured)` and `Error: (exception not
  captured)` although the evidence holds the timeout (`evidence/block-2.md`). Closes when the
  summary renders a timeout verdict and the failing story.

## Working Notes

- `refit` reported nothing to do, then `build --override` rebuilt from block-1 as the kit README
  intends. During replay, block-2 regenerated persistence without the later-story `rates.delete`, so
  the agent's full suite was red (29 passed, 1 failed, 11 errors). Consequence of story-order replay
  and not a stop cause. Recheck after block-2 passes.
- The candidate venv holds no `.pyc` files (0 of 930 modules), so each check recompiles. Cost not
  measured and not implicated once RT-001 is removed.
