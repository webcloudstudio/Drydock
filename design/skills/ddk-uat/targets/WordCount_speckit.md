# MEMORY: UAT WordCount_speckit

| Field | Value |
|---|---|
| Version | 2026-12-03 V2 |
| Description | Diagnosis memory for the WordCount_speckit kit: spec-only Spec Kit intake, build, score, then Refit R01 (`--lines`). |
| Target | WordCount_speckit |
| Evidence root | `uat/WordCount_speckit/` |

## Intent

Prove that a spec-only Spec Kit tree (constitution plus one `spec.md`, no plan or tasks) binds in
place, builds to a passing baseline that scores PASSED, and survives the R01 story edit.

## Guardrails

- None.

## Details

### Current contract

Governed by [speckit](../../../topics/speckit.md) (binding) and [score](../../../commands/score.md)
(release exam of a Spec Kit Target: bound `FR-`/`SC-` obligations).

### Gates

| # | Stage / gate | Owner (`file:function`, prompt) | Consumes | Produces | Proof | Status |
|---|---|---|---|---|---|---|
| 1 | init | `init_target.py` | Target name | Target dir | — | passed 20261203.143120 |
| 2 | speckit binding + acceptance | `speckit.py:integrate`, `speckit_accept.md` | Spec Kit tree | Manifest, companion, `SPECKIT.json` | `test_acceptance_prompt_requires_the_excluded_side_of_a_closed_definition` | fixed-unverified WCS-002 |
| 3 | build | `build_run.py:build_target` | Manifest | `wordcount.py` | — | passed 20261203.143120 (1 repair) |
| 4 | baseline grader | `grader/baseline.py` | app | rc | — | passed 20261203.143120 |
| 5 | score ac | `score.py:verify_acs` | companions | ACCEPTANCE | — | passed 20261203.143120 (1 PREPASSED) |
| 6 | score build | `score.py` | evidence | report | — | passed 20261203.143120 |
| 7 | score release exam | `sea_trials.py:load_release_trials` → `speckit.py:release_trials` | `SPECKIT.json`, pinned tree | trials | `test_speckit_release_grades_the_bound_tree_obligations_without_sea_trials`; loop step replay 1.1 | passed (step replay 1.1) |
| 8 | score release verdict | `score.py:score_release`, `score_release.md` | trials, build | `score-release.json` | loop step replay 1.1: FAILED (FR-002) | failing WCS-002 (consequence) |
| 9 | Refit R01 | `refit.py`, `grader/delta.py` | edited spec | app | — | not reached |

### Run history

| Run | Drydock rev | Provider / model | Furthest gate passed | Failing gate | Finding | Outcome |
|---|---|---|---|---|---|---|
| 20261203.143120 (step replay 1.1) | 98155ad5 | codex / gpt-6-luna | 7 | 8 (release verdict) | WCS-002 | unverified |
| 20261203.143120 | 62950366 | codex / gpt-6-luna | 6 | 7 (release exam) | WCS-001 | unverified |

### WCS-001 — score release refused a Spec Kit Target with no SEA_TRIALS.md

- Run 20261203.143120, step `16-score-release`, exit 1: `SEA_TRIALS.md not found`. `uat.py` then
  recorded `campaign requires completed scores and fresh release evidence` (consequence).
- Cause (proved): the Spec Kit path skips `analyze`, the only Sea Trials author, and
  `score_release` loaded `SEA_TRIALS.md` unconditionally. No Spec Kit Target could get a verdict.
- Fix: `speckit.release_trials` derives one required, blocking trial per bound `FR-`/`SC-` item;
  `sea_trials.load_release_trials` falls back to it for score release and the Scorecard. Frozen as
  `tests/fixtures/regressions/score/speckit-release-without-sea-trials/` (kit spec, recorded
  `speckit_accept` reply). Commit: `git log --grep WCS-001`.
- Replay: scratch copy of the run workspace and build, `SPECKIT.json` root repointed to the copy,
  `drydock score release WordCount_speckit` with codex/gpt-6-luna: grader ran, 4 of 5 MET, verdict
  FAILED on FR-002.
- Outcome: fixed (loop step replay 1.1 at `98155ad5` graded 5 bound obligations).

### WCS-002 — Spec Kit acceptance tested only the included side of FR-002

- Step replay 1.1 of run 20261203.143120 (`98155ad5`), `16-score-release` exit 1: FAILED 4 of 5,
  FR-002 NOT MET (`a\u00a0b` counts 2). Loop signature `execution PASS, acceptance NOT_RUN`.
- Cause (proved, earliest gate 2 of 9): FR-002 defines whitespace as a closed set of six ASCII
  characters. The recorded `speckit_accept` reply measured listed members only (`-s2`,
  `-whitespace-boundary`), no non-member. `str.split()` passed all 8 criteria; build and
  `score ac` passed; the release grader probed U+00A0 and correctly failed it. The release verdict
  is a consequence. `speckit_accept.md` V2 had no rule for the excluded side of a closed set.
- Fix: `speckit_accept.md` V3 rule: measure both sides of a closed definition. Frozen as
  `tests/fixtures/regressions/speckit/closed-definition-excluded-side/` (recorded reply, kit
  spec). Commit: `git log --grep WCS-002`. Prompt-only: no deterministic gate can decide coverage
  of the excluded side; the fix is model-behavior and may need a retry rule if it recurs.
- Replay: none (fix changes gate 2; the scratch replay of step 16 reuses the frozen companion).
- Outcome: unverified.

### Observations for the next gates

- FR-002 NOT MET (replay): `wordcount.py` uses `str.split()`, so `a b` counts 2. FR-002
  restricts whitespace to six ASCII characters. The authored story acceptance has no
  non-ASCII-whitespace criterion, so build and `score ac` passed. Next run's gate 8 will report it.
- `e1bacb85` (FR-004, unexpected argument exits 2) was PREPASSED: `python wordcount.py extra` on
  the empty tree exits 2 because the file is missing. Weak criterion, recovered, not causal.

## Decisions

- None.

## Questions

- None.

## Actions

- `2026-12-03` · WCS-001 fix verified by loop step replay 1.1. *Closed 2026-12-03*.
- `2026-12-03` · WCS-002 fix unverified; closes on a fresh run (new intake) whose companion has a
  non-member whitespace criterion and whose `16-score-release` reports FR-002 MET.

## Working Notes

- None.
