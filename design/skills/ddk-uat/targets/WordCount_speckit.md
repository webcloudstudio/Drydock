# MEMORY: UAT WordCount_speckit

| Field | Value |
|---|---|
| Version | 2026-12-03 V1 |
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
| 2 | speckit binding + acceptance | `speckit.py:integrate`, `speckit_accept.md` | Spec Kit tree | Manifest, companion, `SPECKIT.json` | `tests/test_speckit.py` | passed 20261203.143120 |
| 3 | build | `build_run.py:build_target` | Manifest | `wordcount.py` | — | passed 20261203.143120 (1 repair) |
| 4 | baseline grader | `grader/baseline.py` | app | rc | — | passed 20261203.143120 |
| 5 | score ac | `score.py:verify_acs` | companions | ACCEPTANCE | — | passed 20261203.143120 (1 PREPASSED) |
| 6 | score build | `score.py` | evidence | report | — | passed 20261203.143120 |
| 7 | score release exam | `sea_trials.py:load_release_trials` → `speckit.py:release_trials` | `SPECKIT.json`, pinned tree | trials | `test_speckit_release_grades_the_bound_tree_obligations_without_sea_trials`; scratch replay | fixed-unverified WCS-001 |
| 8 | score release verdict | `score.py:score_release`, `score_release.md` | trials, build | `score-release.json` | scratch replay: FAILED (FR-002) | not reached |
| 9 | Refit R01 | `refit.py`, `grader/delta.py` | edited spec | app | — | not reached |

### Run history

| Run | Drydock rev | Provider / model | Furthest gate passed | Failing gate | Finding | Outcome |
|---|---|---|---|---|---|---|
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

- `2026-12-03` · WCS-001 fix unverified; closes on a run whose `16-score-release` produces a
  verdict from the bound obligations.
- `2026-12-03` · FR-002 Unicode-whitespace gap (replay `score-release.json`): story acceptance did
  not cover the whitespace set. Diagnose at gate 8 on the next run.

## Working Notes

- None.
