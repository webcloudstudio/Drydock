# MEMORY: UAT CsvStat_speckit

| Field | Value |
|---|---|
| Version | 2026-12-03 V2 |
| Description | Diagnosis memory for the CsvStat_speckit kit: Spec Kit intake (spec + plan), build, baseline grader, then Refit R01 (`--range`). |
| Target | CsvStat_speckit |
| Evidence root | `uat/CsvStat_speckit/` |

## Intent

Prove that a Spec Kit tree with `spec.md` and `plan.md` binds, builds a Python stdlib `csvstat.py`
that passes the independent baseline grader, and survives the R01 `--range` story addition.

## Guardrails

- `2026-12-03` · A UAT run never stops on a Commander question. Every FR/SC obligation in the kit
  corpus is tied to a runnable criterion by the corpus itself. Breaking it stalls the run at
  `initial: diagnosis did not restore progress`.

## Details

### Current contract

Governed by [speckit](../../../topics/speckit.md) (binding, `speckit.py:coverage`). An `FR-`/`SC-`
obligation is `automated` when a criterion's Intent cites its id (`\bFR-003\b`), or when a scenario
criterion (`<node>-sN`) comes from a scenario whose text cites it.
An unresolved obligation becomes a blocking `speckit-<node>-uncovered-<fr>` Question.

### Gates

| # | Stage / gate | Owner (`file:function`, prompt) | Consumes | Produces | Proof | Status |
|---|---|---|---|---|---|---|
| 1 | init | `init_target.py` | Target name | Target dir | — | passed 20261203.181212 |
| 2 | speckit acceptance authoring | `speckit.py:author_acceptance`, `speckit_accept.md` | Spec Kit tree | companion criteria | — | passed 20261203.181212 |
| 3 | speckit coverage | `speckit.py:coverage`, `ungated_owners` | companions, obligations | `DECISIONS.json` Questions | `test_scenario_criterion_realizes_the_requirements_its_scenario_cites` (recorded reply) | fixed-unverified CSS-001 |
| 4 | ready frontier | `status --ready` | Manifest | buildable stories | — | failing CSS-001 (consequence) |
| 5 | build | `build_run.py:build_target` | Manifest | `csvstat.py` | — | not reached |
| 6 | baseline grader | `grader/baseline.py` | app | rc | — | not reached |
| 7 | score | `score.py` | evidence | report | — | not reached |
| 8 | Refit R01 | `refit.py`, `grader/delta.py`, `bin/scenario.py` | R01 overlay | app | — | not reached |

### Run history

| Run | Drydock rev | Provider / model | Furthest gate passed | Failing gate | Finding | Outcome |
|---|---|---|---|---|---|---|
| 20261203.181212 | 1756d99 | claude / claude-haiku-5-5 | 2 speckit authoring | 3 coverage → 4 ready | CSS-001 | unverified |

### Findings

1. **CSS-001 · kit source · unverified.** Run 20261203.181212, kit revision 9055643, Drydock
   1756d99, claude-haiku-5-5. `speckit` exited 0 but wrote blocking Question
   `speckit-001-csv-profile-us1-uncovered-fr-003`; `status --ready` found no frontier, diagnose
   could only ask the Commander, and the run stopped (`initial: diagnosis did not restore
   progress`). Cause: FR-003 (header and field order) is exercised only by scenario US1-S1. The
   model wrote criterion `001-csv-profile-us1-s1` with the exact bytes but an Intent that cites no
   FR (`evidence/prompt_outputs/…_speckit_claude.output.txt`), while every other FR got a named
   criterion citing it. `coverage` matches scenario criteria by id only, so FR-003 stayed
   unresolved. Fix (kit commit 4377c88): the corpus scenarios now name the FRs they prove —
   US1-S1 "as FR-003 and FR-004 require" in `speckit/` and `changes/R01/`; R01 US2-S1..S3 "as
   FR-006 requires". Verification: `parse_stories` shows the citations in each scenario's text
   (which the acceptance job block lists verbatim); `grader/selftest.py` 0 failed, S12 admits both
   trees. Deterministic closure: `speckit.py:coverage` credits a scenario criterion with the FRs its
   scenario text cites (Drydock commit recorded in git log, "scenario-cited requirements").
   The recorded reply plus the cited corpus yields FR-003 automated, no Question, story `pending`.
   The uncited corpus still blocks. Fresh UAT required (governed input changed).

## Decisions

- None.

## Questions

- None.

## Actions

- `2026-12-03` · CSS-001 unverified: closes on a passing fresh CsvStat_speckit run.

## Working Notes

- None.
