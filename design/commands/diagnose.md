# MEMORY: drydock diagnose

| Field | Value |
|---|---|
| Version | 2026-12-03 V3 |
| Description | Explain why the latest run stopped, separate a real defect from retry exhaustion, and hand back a repair-grade Incident Report plus applyable amendments. |
| Route | diagnose |
| Modules | `criterion_move.py`, `diagnose_command.py`, `diagnose.py`, `diagnose_evidence.py`, `diagnose_report.py`, `diagnose_apply.py`, `diagnose_repair.py`, `diagnose_ladder.py`, `diagnose_console.py`, `diagnose_html.py`, `ac_repair.py` |
| Prompts | `diagnose_report.md`, `diagnose_ac_repair.md`, `diagnose.md` (inline post-failure) |
| Tests | `tests/test_diagnose*.py`, `tests/test_ac_repair.py`, `tests/test_criterion_move.py` |
| Topics | [acceptance_criteria](../topics/acceptance_criteria.md) |
| Pending spec | 0 |
| Pending impl | 0 |

## Intent

Explain why the latest run stopped, separate a real defect from retry exhaustion, and hand back a
repair-grade Incident Report plus applyable amendments. The report must be complete enough for
another agent to repair from alone. It is the operator-invoked superset of the inline
post-failure diagnosis in `diagnose.py`.

## Guardrails

- None.

## Details

### Current contract

`2026-12-03` · On a Spec Kit-bound Target (`SPECKIT.json`) `failing_blueprints` never offers
`blueprint/DATABASE.md` as an amendable file: the binding pins it and build refuses an owner
changed outside Refit. Companions under `blueprint/speckit/` were already excluded. Proof:
`test_spec_kit_binding_keeps_its_database_owner_out_of_repairs`, native neighbor (RLS-005).

- 2026-11-20: Failure classes (`failure_class.py`). `classify_log` reads the harness's `values at failure` block and the traceback's last frame: an `assert <status> == <expected>` where the status name is code/rc/returncode/exit_code/status (or `result.returncode` from a `CompletedProcess` repr), expected resolves to 0, the status is a non-zero int, and an err/stderr value has a non-blank line is `refused` (detail = that line); any other assertion is `mismatch`; no log is `unknown`. `classify_criterion` maps a check to `evidence/repair/*/<criterion_id(drydock_blueprint_id, check_id)>.log` (newest). `criterion_move._require_refusal` refuses any move not recorded as `refused`. `diagnose_report.assemble` adds a deterministic "Failure classes" part for bundled Blueprints. Survey of all 41 recorded repair logs under `uat/`: 6 refused (all Toml block 2), 35 mismatch, none refused outside Toml. Proof: classifier and refusal-gate tests in `tests/test_criterion_move.py` (fixture logs copied from run 20261121.012912).

- 2026-11-20: Out-of-order criterion move (Toml TOML-07). `criterion_move.py`: `parse_moves` reads `Move:`/`From:`/`To:` entries in Repair Proposal; `CriterionMove` subclasses `Amendment` (always `important`, `files` = source and destination) so `resolve`, decision recording and commits are unchanged. `validate_move` (run in `diagnose_report.verify` and again in `apply_move` against current files) requires: distinct top-level Blueprints implemented by Manifest stories; every destination story's computed block strictly later than every source story's; the id present in source and absent in destination; source keeps ≥1 criterion; the criterion does not contain every argv token of a source story's governed gate (`story_guidance.governed_gates`, by id or `covers`); both files parse with no malformed criteria; only the moved id changes sets; code, Intent lines and Requires arrive identical. Insertion is at the end of the destination's `## Programmatic Acceptance`. `diagnose_apply.amendment_files` feeds `_rebuild_repaired_blueprints`, which deletes both compacts and resets both owners. `diagnose_report.assemble` adds a deterministic "Story build order" part (block · story · implements · provides · state). The model's out-of-order judgment is not proved; a wrong move delays the criterion to a later block where it is still graded. Prompts: `diagnose_report.md` V4 (Out-of-order criteria section, move shape), `diagnose.md` V3 (never advise building later stories first). Proof: `tests/test_criterion_move.py` on fixture `tests/fixtures/toml_out_of_order/` (run 20261121.012912): four moves apply verbatim, decoder-contract and receivers reset to pending, `cli_order_findings` clean, decoder-contract is the next pending story; refusals for earlier destination, governed gate, missing id, same file, non-Blueprint, duplicate id, last criterion. Live replay (scratch copy of Toml run 20261121.012912, BLOCKERS.md removed because `diagnose --apply` is gated by the UAT-owned blocker while `--no-apply` is exempt, `drydock diagnose toml --apply` claude/haiku on 27d5c3e2): the model proposed six moves, all validated and applied; tables/arrays went to the right stories, but `dc-bool-tag` and `dc-valid-exit` went to parser-keys (block 6) rather than parser-lexical-scalars (block 4), and `dc-empty-document`, which block 2 can satisfy, went to parser-strings. Legal, though not the earliest destination. Block-2 rebuild after the move was not proved: `build --step block-2` on the scratch copy reset `architecture` to pending both with and without the move (control at ddaf25c), so that reset is a replay-environment effect independent of this change.

- 2026-11-19: Run Diagnosis and Code/Blueprint Repair use the timestamped Markdown and HTML reports for evidence, verified proposals and per-invocation repair history. Recorded deterministic stops also produce reports without calling a provider. Deferred, failed and applied edits are distinguished. Reports link the previous Target diagnosis. The inspection command (--no-apply) can read a blocked Target. A failed kit receipt and frozen story gate identify the owning kit selector and fresh-run boundary. A later plain --apply still diagnoses current state.

`2026-11-03` · Refit governing-set failures are deterministic and bypass inline model
execution. Build supplies exact missing/invalid verification, execution and gate identities and
routes recovery to the owning framework/tooling. Inline prompt V2 prohibits manual evidence
edits or retrospective RED claims and dependency substitutions unsupported by stack/lock evidence.
Enforcement of the deterministic bypass is `diagnose.BLOCKED_PREFIXES` / `should_diagnose`;
its parameterized negative test covers the new prefix. Prompt constraints for other model
responses remain instructions, not a semantic output validator.

| Concern | Contract |
|---|---|
| Authority | Approved intent and current command/topic contracts; preserved evidence establishes observed facts. |
| Preconditions | Assistant performs assumptions review before conclusions or authorized edits. |
| Mutations | Default investigation plus ledger; implementation only within Ed's explicit repair authorization. |
| Invariants | Distinguish proved defects, allowed behavior and uncertainty; memory/prompt presence is not enforcement. |
| Recovery | Deterministic resource failures retain owner-specific recovery and do not spend a model call to invent another action. |
| Proof | Failure classification/recovery tests and regression evidence falsifying the proposed cause. |

Historical dated entries follow; where behavior has changed, this current contract and the
newest dated entry describe the implemented behavior. See [stabilization](../topics/stabilization.md).

`2026-10-26` · Managed-state violation, persistence verification failure and disposable-store
precheck failure have deterministic owner recovery and bypass standoff model diagnosis.
The UAT diagnostic prompt includes an assistant-owned Assumptions Review; explicit repair scope
is honored without a second permission round. Unrecognized provenance or other static uncertainty
alone is neither a proved defect nor evidence of an unclean run.

### Syntax

```text
drydock diagnose [<Target>] [--run <stamp>] [--apply | --no-apply]
```

| Mode | Behavior |
|---|---|
| default | Confirm each amendment `[y/N]` when interactive |
| `--apply` | Apply every verified amendment |
| `--no-apply` | Apply nothing; record amendments as `recommended` decisions |

`<Target>` defaults to the last active Target.

### Rules

`2026-10-19` · Acceptance repair includes the selected language compact in its specification-only context. Missing language resources raise a resource error. Breaking this rule repairs criteria against the wrong runtime.

`2026-08-30` · **Free facts first, then exactly one diagnosis call.** The milestone ladder (`INIT`,
`ANALYZE`, `PLAN`, `BUILD`, `SCORE`; `pass`, `fail`, or `[--] not run`) prints before anything is
spent. Then one model call, verification, write, confirm, apply — no retry loop, no second pass.
Cost when broken: an operator pays for a diagnosis of facts Drydock already recorded.

`2026-08-30` · **A recorded deterministic failure is not diagnosed.** When the error record
classifies a failure the inline diagnoser would skip (rate limit, context limit, timeout, provider
error), the command prints it and exits `1` without a model call. Programmatic acceptance failures
are always diagnosed. Cost when broken: paid calls to restate "usage limits".

`2026-08-30` · **Supersession is named, never positional.** `project_status.SUPERSEDES` says which
rung answers which: `PLAN REPAIRED` answers `PLAN CREATED`, `BUILT` answers `BUILDING`, a passing
`SCORE RELEASE` closes the scores beneath it. An unanswered earlier failure stays the frontier.
Cost when broken: a passing observational `SCORE BUILD` retires a failed acceptance gate.

`2026-10-12` · **Broken criteria are repaired before the run is diagnosed.** `DISPUTED` and
malformed criteria are selected deterministically and repaired first (`diagnose_ac_repair.md`);
default mode confirms each repair, `--apply` keeps all. A repaired Blueprint loses its compact and
resets every consuming block. A Target with nothing to repair spends nothing. Cost when broken:
the diagnosis blames code for a criterion that could never pass.

`2026-08-30` · **Log files are cited, never inferred.** The report's Log Files section lists each
execution's prompt, output, raw, log, and records paths from `logs/llm.jsonl` and
`logs/history.jsonl`, with a sha256 each. Cost when broken: a report another agent cannot repair
from.

`2026-08-30` · **Amendments are verified unified diffs.** Permitted targets are `COMPASS.md`,
`PLAN_COMPASS.md`, `ANALYZE_COMPASS.md`, `MANIFEST.md`, and `blueprint/` files (`2026-09-10`), whose
edits must pass acceptance-repair validation. A diff that does not apply cleanly is reported and
never offered. Applied amendments are logged in `DECISIONS.json` (`2026-09-11`) and committed in
the Target repository. Cost when broken: an authored `COMPASS.md` silently appended to.

`2026-08-30` · **Every exit names the next command.** Missing Target → `drydock init`; nothing run →
`drydock analyze`; no provider → `drydock config set llm-provider`; malformed output → rerun;
recorded but unapplied amendments → `--apply`; no Target resolvable → `drydock status`. Cost when
broken: an accurate report that leaves the operator stuck.

`2026-10-13` · **A historical success cannot hide unfinished work.** After diagnosis the exit is `1`
whenever a stop is recorded or the execution state is not `complete`. Cost when broken: the build
loop `build || diagnose --apply` ends early on a stalled Target.

### Mechanism

1. **Resolve** — Target and run (`--run` or latest) from `PROJECT_STATUS.jsonl` and
   `logs/history.jsonl`.
2. **Ladder** — collect the evidence bundle and print the banner and milestone ladder.
3. **Gate** — stop on a deterministic recorded failure or an unavailable provider.
4. **AC repair** — repair selected `DISPUTED` and malformed criteria.
5. **Diagnose** — one call; the module writes `DIAGNOSE_<stamp>.md` and `.html` in the Target directory:
   Header, Stage Ladder, Break Point, Reason, Not A Real Failure, Blockers and Decisions,
   Evidence, Log Files, Recommended Amendments.
6. **Apply** — verify each diff, confirm or apply per mode, log decisions, reset consumers of
   repaired Blueprints, commit, print the next command.

### Exit codes

| Code | Condition |
|---|---|
| `0` | No stop recorded and execution `complete`. |
| `1` | Findings, a stop, incomplete execution, malformed diagnosis, or a recorded deterministic failure. |
| `2` | Usage (`--apply` with `--no-apply`), and also: no Target, unknown Target, nothing run, no provider. |

### Spec divergence

- The specification shows `drydock diagnose <Target>` with a required Target and does not describe
  the default confirm mode, AC repair, or the Incident Report surfaces.

## Decisions

-

## Questions

-

## Actions

- `2026-11-20` · Criterion move: prove a live rebuild of the source block after `diagnose --apply` moves (Toml TOML-07). Observed over-moves to non-earliest stories; consider a deterministic "earliest later story" rule only if a capability vocabulary exists. Close on a run where the moved block closes and receivers grade the moved criteria.
- `2026-11-19` · The workspace-qualified inspection handoff, stamped reports and repair history are implemented for [Toml TOML-02](../skills/ddk-uat/targets/Toml.md). Applying a specific saved proposal remains open. A plain --apply generates amendments from current state. Close with a new-process replay that applies only the selected, reviewed changes, rejects stale inputs and makes zero new model calls.

- `2026-10-22` · A test whose stubbed command raised reached the crash diagnosis in
  `diagnose.py`, which started a real `claude/sonnet` call from pytest
  (`tests/test_cli.py` plan-override test, before its stub was fixed). Tests must never reach a
  provider: disable crash diagnosis under pytest or behind an injectable runner.

## Working Notes

-
