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
- `2026-11-02` · RT-002, fixed locally, unverified: a time or memory kill now stops as
  `reason=resource-limit` and states the cause is not established. Other terminal failures stay
  `kit-fault`. The stop itself is unchanged, so a killed check still gets no repair pass.
- `2026-11-02` · RT-003, fixed locally, unverified: a failed multi-story block prints `block=<id>`
  and a harness-killed check prints its classified error, with no `not captured` placeholders.
- `2026-11-02` · RT-004, open: `DATABASE.md` declares five operations and no Blueprint or
  `MANIFEST.md` declares a delete, but the published build's `persistence/schema.py` has
  `FEATURE-RATE-006` `rates.delete`, used by `services/rates.py:53,57` for `init`. The F00 rebuild
  regenerates persistence from `DATABASE.md` and removes it (`failed-*.diff`), which broke
  `tests/test_api.py`. The origin of 006 is undetermined. Closes when a rerun shows how FEATURE-Init
  passes `init-clears-store`, or the Blueprint declares the operation.

## Working Notes

- `refit` reported nothing to do, then `build --override` rebuilt from block-1 as the kit README
  intends. See RT-004 for the red suite during that rebuild.
- The candidate venv holds no `.pyc` files (0 of 930 modules), so each check recompiles. Cost not
  measured and not implicated once RT-001 is removed.
