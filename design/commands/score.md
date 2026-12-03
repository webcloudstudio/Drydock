# MEMORY: drydock score

| Field | Value |
|---|---|
| Version | 2026-10-15 V1 |
| Description | Close out a project: audit the imported specification, verify story acceptance, report build evidence, judge release readiness against Sea Trials, and publish a sealed receipt. |
| Route | score |
| Modules | `score.py`, `score_spec.py`, `score_report.py`, `score_drydock.py`, `scorecard.py`, `sea_trials.py`, `acceptance.py`, `llm_usage.py` |
| Prompts | `score_spec.md`, `score_release.md`, `score_drydock.md` |
| Tests | `tests/test_score*.py`, `tests/test_sea_trials*.py`, `tests/test_gate_policy*.py` |
| Topics | [acceptance_criteria](../topics/acceptance_criteria.md) |
| Pending spec | 0 |
| Pending impl | 0 |

## Intent

Close out a project: audit the imported specification, verify story acceptance, report build
evidence, judge release readiness against Sea Trials, and publish a sealed receipt. Each command
stamps its verdict onto one regenerated `SCORECARD.md`, which is the project's retrospective.

## Guardrails

- None.

## Details

### Current contract

`2026-12-03` · **A Spec Kit Target's release exam is its bound obligations.** `score release` loads `SEA_TRIALS.md` through `sea_trials.load_release_trials`; when the file is absent and `SPECKIT.json` binds a tree, `speckit.release_trials` re-reads the pinned tree (refusing drift via `check_pins`) and grades one required, `blocks` trial per `FR-`/`SC-` item, id `<feature-slug>/<FR|SC>-nnn`. A binding with no such item, or a Target with neither, is refused. The record's `identities.sea_trials` hashes `SPECKIT.json` in that case. `SCORECARD.md` renders the same trials. Proof: `test_speckit_release_grades_the_bound_tree_obligations_without_sea_trials` (case `tests/fixtures/regressions/score/speckit-release-without-sea-trials/`).

`2026-11-17` · `score ac` prints no live per-check progress line; each criterion appears once, on
the final board, followed by the non-pass detail. `preview_checks` is no longer called by the CLI
(still used by Refit scoring tests). Proof: `test_score_ac_lists_every_verdict_with_owner`.

`2026-11-12` · A whole-Target `score ac` run with every verdict PASS or PREPASSED and no acceptance
defects records the application's clean committed HEAD as its Refit `last_passing_commit` and
prints `Recorded passing commit <sha> for Refit`. Scoped, failing, defective or uncommitted runs
record nothing. See [refit](refit.md) Pretest.

`2026-11-11` · `score ac` and its progress preview select the application copy's published
Refit governing set by applied revisions and adopted retirements, reading exact committed
criteria through the shared selector. Pending tickets and later source edits do not change that
exam. Scoped runs intersect that set with the selected Manifest story/feature; whole-target runs
rewrite SOUNDINGS. Versioned criteria use persistent IDs, matching Build history and distinguishing
identical local labels. Targets without a recorded copy state retain Blueprint-based scoring;
a recorded copy without a passing baseline, ambiguous copy state or invalid committed evidence
fails rather than silently falling back. Scoring executes current application code; it does not
reuse earlier passing results or mutate Refit history. Release Sea Trials are unchanged.
Proof: `tests/test_score_refit.py` exercises real checks before/after supersession, lagging copies,
pending tickets, mutable source edits, scoped selection and integration with fake build agents.
Master specification unchanged; this documents the Refit-aware scoring behavior here and in README.


`2026-10-25` · Scoring console progress accepts only explicit heartbeat, auto-compaction,
workspace, and output-cleanup telemetry prefixes. Raw grader JSON deltas, including chunks
starting with hyphens, equals signs, or indentation, are suppressed. The final parsed verdict
listing and provider call headers remain visible; raw provider output remains in LLM artifacts.

### Syntax

```text
drydock score spec <Target>                      SPECIFICATION_SCORECARD.md (LLM, advisory)
drydock score ac <Target> [--step <id>] [--full] SOUNDINGS.md (deterministic)
drydock score build <Target>                     build evidence report (deterministic)
drydock score llm [<Target>] [--all|--include-incomplete]
drydock score release <Target>                   acceptance gate + LLM Sea Trials judgment
drydock score report <Target>                    drydock_receipt/index.html, sealed
drydock score drydock                            self-assessment → docs/drydock_planning/
drydock score <Target>                           read-only summary of the last runs
```

`--step` is accepted only with `score ac`.

### Rules

`2026-10-22` · Acceptance scoring and governed gates verify the existing persistence schema
without provisioning it; missing or incompatible stores produce a persistence failure diagnostic.
Database criteria use the rollback/committed lifecycle in [acceptance_criteria](../topics/acceptance_criteria.md).
Cost when broken: scoring silently repairs or substitutes the store being evaluated.


`2026-10-22` · **Structured model calls declare their output format to `llm.run_prompt`.**
The adapter strips only bounded plain narration around intact artifact envelopes or one complete
JSON object/array; it also removes a surrounding JSON code fence. It preserves artifact bodies,
JSON values, and original execution output. The execution record reports removed spans, cleanup
defects, and the normalized payload hash. Ambiguous output remains unchanged for the command's
validators and existing bounded recovery; the adapter does not add model calls. JSON consumers
reject duplicate keys, non-JSON numeric constants, and content-shaped surrounding text. Format
cleanup does not replace the command's schema or semantic checks. *Broken:* wrapper narration
pollutes an artifact, or broad substring extraction silently hides malformed output.

`2026-10-23` · **A JSON reply is the final turn when the stream fails cleanup.** For a Claude run,
JSON cleanup that finds a defect in the streamed text retries on the `result` event's final-turn
text and records `earlier-turn text` as removed. Artifact output never narrows to the final turn.
*Broken:* a tool-using grader's valid JSON is rejected behind its turn narration (ReadingList
`20261023.022430`).

`2026-10-23` · **Unreadable grader output is `ERROR`, recorded.** Invalid JSON, an unknown,
duplicate, or missing trial, or an invalid trial verdict becomes a kit fault, and `score release`
writes `ERROR` to `evidence/score-release.json` and exits `1`. A failed or empty provider execution
still raises. *Broken:* no verdict is written and UAT charges the product an acceptance FAIL from
the exit code.

`2026-10-19` · **`score ac` and `score release` require `postgres_dsn` for a `postgres.md`
stack** and export it as `DATABASE_URL`, as build does. Cost when broken: scoring observes a
SQLite store the stack did not select.

`2026-08-13` · **Release observes the finished tree; build history is not evidence.** `score
release` runs the governed gate and every command a trial names, reads the files trials cite, and
lets the grader write an ephemeral probe for a behavior with no command. AC results, block states,
and the Manifest are never read. *Broken:* a release verdict inherited from block 3 that block 7
broke.

`2026-08-13` · **Three trial verdicts, three run verdicts.** Trials are `MET`, `NOT MET` (must cite
what the grader saw), or `MANUAL` (no machine can settle it; attested, never blocking). The run is
`PASSED`, `FAILED`, or `ERROR` (Drydock could not grade). Inference may raise a trial to `MET`,
never to `NOT MET`. *Broken:* a finished, correct project reported `INCOMPLETE` five times
(ReadingList `20260814.001652`).

`2026-08-13` · **Probes are the only model-authored tests that grade.** A probe is written after the
code exists, against source the grader read, and discarded after one verdict. No repair budget at
score. *Broken:* predicted expectations decide release.

`2026-08-13` · **Sea Trials are referenced by nothing.** Trials flow into `plan` as context; no AC,
proof tag, or `Verification:` value points back or selects a mechanism. *Broken:* a missing tag
reads as a missing capability (D-026).

`2026-08-10` · **Sea Trials keep testability and consequence as separate columns.** `Testability`
(`deterministic`, `judgeable`, `neither`) and `Consequence` (`blocks`, `scores`, `attests`) are
parsed independently. *Broken:* "unprovable" and "harmless" collapse into one statement.

`2026-08-10` · **Story acceptance is reported, never consumed by release.** `score ac` runs every
Programmatic Acceptance assertion with no LLM and writes `SOUNDINGS.md`; `FAIL` exits `1`,
`UNVERIFIED` is shown only. *Broken:* two definitions of done collapse into one brittle gate.

`2026-08-21` · **`SCORECARD.md` is rebuilt whole by every score command.** It is rendered from
`PROJECT_STATUS.jsonl` plus each command's evidence; each command adds a quoted stamp (verb,
command, UTC time). `ac`/`build` regenerate only on whole-Target runs. *Broken:* one command
clobbers another's section.

`2026-08-21` · **`score build` is deterministic and still gates.** Logs only; exits `1` on missing
evidence or unverified blocks, by decision. *Broken:* a build with no evidence reads clean.

`2026-08-21` · **`score report` publishes; it never re-scores.** It seals `drydock_receipt/`,
reading `SCORECARD.md` as one input. `score <Target>` only reads. *Broken:* receipt and scorecard
disagree.

`2026-10-15` · **`score release` exits `1` unless `PASSED`.** This reverses the UAT gate model's
X-2 rule (`PASSED` and `FAILED` exit `0`, only `ERROR` exits `1`). Exit codes follow shell
convention; a command documents its own meaning in its exit table, as `status --check` does.

### Mechanism

1. Run the sub-command against recorded state or the built tree.
2. Record its rung in `PROJECT_STATUS.jsonl`.
3. Regenerate `SCORECARD.md` (whole-Target `spec`, `ac`, `build`, `release`).
4. `report` assembles the receipt fresh from every source on each run.

### Exit codes

| Code | Condition |
|---|---|
| `0` | `ac` has no `FAIL`; `release` verdict `PASSED`; summaries and reports written. |
| `1` | `ac` has a `FAIL`; `release` `FAILED` or `ERROR`; `build` missing evidence or unverified blocks; operational failure. |
| `2` | Usage error, including `--step` outside `score ac`. |

### Spec divergence

- The specification omits `score llm` and `score drydock`.
- The specification does not state that every score command regenerates `SCORECARD.md`, or that
  `score build` exits `1` on missing evidence.

## Decisions

-

## Questions

1. **Two release verdict channels.** `score report` carries a `LABEL_LADDER` workflow stamp and a
   separate `_receipt_checks()` exit-code table. Unify them?
2. **Does `accepts:` retire with proof tags?** The direction rule says no build-layer reference
   points back to a trial; `accepts:` is the only human-readable record of which trial motivated a
   block, and gates nothing. Recorded as *retire*, never settled explicitly.
3. **Is the ephemeral probe stored as evidence?** It must be, to serve as a `NOT MET` citation:
   per-run under `evidence/`, or inlined in the verdict?

## Actions

-

## Working Notes

-
