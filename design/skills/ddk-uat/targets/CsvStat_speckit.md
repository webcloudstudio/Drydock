# MEMORY: UAT CsvStat_speckit

| Field | Value |
|---|---|
| Version | 2026-12-03 V4 |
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
| 2a | Blueprint validation | `validate_specification.py:validate_specification` (via `status`) | Target files | Blueprint findings | `test_bound_target_validates_without_native_deliverables`, replay | fixed-unverified CSS-002 |
| 3 | speckit coverage | `speckit.py:coverage`, `ungated_owners` | companions, obligations | `DECISIONS.json` Questions | `test_scenario_criterion_realizes_the_requirements_its_scenario_cites` (recorded reply) | passed 20261203.221107 |
| 4 | ready frontier | `status --ready` | Manifest | buildable stories | — | passed 20261203.221107 |
| 5 | build | `build_run.py:build_target` | Manifest | `csvstat.py` | replay: 10 PASS, 0 PREPASSED | fixed-unverified CSS-003 |
| 6 | baseline grader | `grader/baseline.py` | app | rc | — | passed 20261203.221107 (B01–B06) |
| 7 | score | `score.py` | evidence | report | — | passed 20261203.221107 |
| 8 | Refit R01 | `refit.py`, `grader/delta.py`, `bin/scenario.py` | R01 overlay | app | — | not reached (run 221107 executed the initial stage only) |

### Run history

| Run | Drydock rev | Provider / model | Furthest gate passed | Failing gate | Finding | Outcome |
|---|---|---|---|---|---|---|
| 20261203.221107 | fdd2e46 | claude / claude-haiku-5-5 | 7 score | — (passed, not clean) | CSS-001, CSS-002, CSS-003 | CSS-001 fixed; CSS-002/003 unverified |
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
   **Fixed 2026-12-03** by run 20261203.221107 (Drydock fdd2e46, kit 4377c88): `DECISIONS.json`
   holds no `uncovered` Question, story built and closed, B01–B06 pass. Run 181212's evidence
   was replaced in the kit tree; it survives in kit commit 26062d2.
2. **CSS-002 · Drydock · unverified.** Run 20261203.221107, `11-after-initial-build-target-status`
   reports `Blueprint ✗ 3 errors`: `README.md` missing, `ARCHITECTURE.md` missing,
   `short_description` not set. Owner `validate_specification.py` (Required files, l.202–214;
   METADATA fields, l.223). It knows no Spec Kit binding: at implement phase it demands
   `blueprint/ARCHITECTURE.md`, which `speckit` intake treats as a conflicting native owner
   (design/commands/speckit.md Preconditions), and `speckit` never seeds `short_description`.
   Contradiction proved; native kits show 0 such errors after build. Exit 0, no gate stopped.
   Proposed: when `SPECKIT.json` exists, skip the `ARCHITECTURE.md` requirement; `speckit` intake
   writes `short_description` from the feature spec title. README.md stays required unless Ed
   decides Spec Kit Targets are exempt (see Questions). Regression: bound Target at implement
   phase validates with no Required-files FAIL; native Target still fails without ARCHITECTURE.md.
3. **CSS-003 · Drydock prompt · unverified.** Criteria `001-csv-profile-us1-boundary-empty-arg`
   (e6f83801) and its two-argument sibling (cd2a3261) PREPASSED: `python csvstat.py` on the
   empty tree exits 2 with empty stdout because the interpreter cannot open the script, which
   coincides with the usage exit code. Build excluded them (`PREBUILD_PASSES empty-tree`, two
   low `build-skip-…` decisions); proof coverage 6/8. Criteria are correct but non-discriminating.
   Proposed: `prompts/speckit_accept.md` requires a usage-error criterion for an interpreted
   entry point to assert the entry file exists before asserting the exit code. Regression:
   prompt-assembly test for the rule; real proof is the next run's PREPASSED count = 0.
4. **Repair 2026-12-03 (CSS-002, CSS-003), implemented, locally verified.** Decided by the existing
   phase rule (no step produces the file; Ed may override): a bound Target is exempt from both `README.md` and `ARCHITECTURE.md`. Validation
   skips them when `SPECKIT.json` exists; intake fills `short_description`; `speckit_accept` V4
   requires the entry file before an exit status. Tests fail before the fix and pass after; full suite
   5342 passed. Real Target copy from run 221107 validates with 0 FAIL. replay `/tmp/claude-1000/s/905253073326/scratchpad/tmp.LAbvhcVzY3`: `drydock init`, `drydock speckit … --llm-provider claude --model claude-haiku-5-5`, `drydock build --override --repair-attempts 6`, `grader/baseline.py`: status
   `Blueprint ✓ 0 errors`, `short_description: CSV Integer Profile`, every criterion asserts
   `os.path.isfile("csvstat.py")`, build rc 0, `score ac` PASS 10, 0 PREPASSED, baseline 6/0.
   One replay of a model step is weak evidence for CSS-003. Commit: see git log ("CSS-002, CSS-003").

## Decisions

- None.

## Questions

- `2026-12-03` · CSS-002 README question *Closed 2026-12-03*: exempt, by the phase rule (no step produces it).

## Actions

- `2026-12-03` · CSS-001 *Closed 2026-12-03* (run 20261203.221107).
- `2026-12-03` · CSS-002 unverified: binding-aware Required files / METADATA checks; closes on a run whose
  post-build status shows no Blueprint errors.
- `2026-12-03` · CSS-003 unverified: discriminating usage-error criteria; closes on a run with 0 PREPASSED.
- `2026-12-03` · Gate 8 (Refit R01) not yet reached by any run.

## Working Notes

- None.
