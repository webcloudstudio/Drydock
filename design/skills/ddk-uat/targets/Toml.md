# MEMORY: UAT Toml

| Field | Value |
|---|---|
| Version | 2026-11-20 V4 |
| Description | TOML decoder stage selection and release conformance |
| Target | Toml (CLI Target toml) |
| Evidence root | /home/barlo/projects/drydock/uat/Toml |

## Intent

Prove the decoder against the kit's staged cases and the full upstream TOML 1.0 conformance suite.

## Guardrails

- 2026-11-19 · Kit selectors govern the stage. Replacing a staged command in a working copy cannot establish acceptance.

## Details

### Current contract

[UAT](../../../commands/uat.md) seeds the kit contract. [Plan](../../../commands/plan.md) carries it into the Blueprint and [Build](../../../commands/build.md) requires actual cases for a scoped check. Changed selectors require a fresh import and plan. [Diagnose](../../../commands/diagnose.md) owns Target amendments. The outer kit configuration belongs to the kit author.

### Gates

| # | Stage / gate | Owner | Consumes | Produces | Proof | Status |
|---|---|---|---|---|---|---|
| 1 | Initialize | uat.py:run_fixture / init | kit | Target | command 01 | passed 20261120.020307 |
| 2 | Import and seed | uat.py:seed_acceptance_contract / import | sources, stages | governed inputs | 02 and generated scalar AC | passed 20261120.020307 |
| 3 | Analyze | analyze | inputs | analyzed stories | 03 | passed 20261120.020307 |
| 4 | Plan | plan | analysis, stage contract | Manifest, Blueprints | 04 | passed 20261120.171530 |
| 4a | Plan declaration gate | planning_session.py:_repair_declaration, _declaration_implements_defect | TOPOLOGY.md | sound declaration | 04; test_planning_session.py Toml topology replay; haiku replay 47edd009 | fixed-unverified TOML-06 (failed 20261120.221453) |
| 5 | Verify plan | plan_verify.py:verify, acceptance_scripts.py | plan | verified plan | 05; test_plan_verify.py Toml replay | passed 20261120.171530 (TOML-03 fixed) |
| 6 | Readiness | status | Target | ready frontier | 06–09 | passed 20261120.020307 |
| 7 | Architecture | build_run.py:_build_target | block 1 | verified base | 10, 3/3 | passed 20261120.020307 |
| 8 | Lexical scalars | build_run.py:_build_target, stage_test.sh | block 2 and stage selector | scalar conformance evidence | 10 | passed 20261120.171530 (TOML-01 fixed) |
| 9a | Decoder contract, strings, datetimes | build_run.py:_build_target, stage gates | blocks 2–4 | verified stories | 10 | passed 20261120.171530 |
| 9b | Lexical boundaries | build_run.py:_build_target, stage_test.sh | block 5, boundaries selector | boundary evidence | 10, 46/46 invalid, 5/7 valid | fixed-unverified TOML-04 |
| 9c | Keys, tables, arrays-inline | build_run.py:_build_target | blocks 6–8 | built decoder | kit stages | not reached |
| 10 | Full conformance | sources/full_test.sh | decoder, pinned suite | suite tally | uat.json test_command | not reached |
| 11 | Release | score | completed Target, Sea Trials | release verdict | kit expected verdict | not reached |

### Run history

| Run | Drydock rev | Provider / model | Furthest gate passed | Failing gate | Finding | Outcome |
|---|---|---|---|---|---|---|
| 20261120.221453 | 6142cef0 / 0.9.0 | claude / haiku | analyze (gate 3) | 4a plan declaration gate | TOML-06 | failed, not clean. Plan exit 1 before Stage 2; 5 plan calls (1 prose-only refusal, 1 retry, 3 oscillating repairs) |
| 20261120.171530 | b3cbeb35 / 0.9.0 | claude / haiku, sonnet | datetimes (block 4) | 9b lexical boundaries | TOML-04, TOML-05 | failed, not clean. Build exit 1, 3 build calls at 6/7 |
| 20261120.023905 | 8adbbc0d / 0.9.0 | claude / haiku, sonnet | architecture (block 1) | 5/11 verify plan admitted it; surfaced at 8/11 | TOML-03; TOML-01 still open; TOML-02 predates fix | failed, not clean. Build exit 1, acceptance NOT_RUN, 3 build calls spent |
| 20261120.020307 | b1584e35 / 0.9.0 | claude / claude-haiku-5-5 | architecture | 8/11, lexical scalars | TOML-01, TOML-02 | failed, not clean. Build exit 1, acceptance NOT_RUN |

### Findings

1. **TOML-01 · kit source · fixed.** Run 20261120.171530 passed the scalar gate on kit 33c8b8e. Fixed in kit commit `33c8b8e`: all seven `uat.json` stage selectors are comma-separated. Against toml-test v2.2.0 with a rejecting stub decoder each selects cases (scalars 14 valid failed / 96 invalid; strings 77, boundaries 46, keys 61, tables 62, arrays-inline 54, datetimes 70 invalid), while the pipe form selected 0. Original finding: Kit revision 6951f3f introduced the stage configuration. Seven entries in `uat.json` give `stage_test.sh` pipe-separated patterns. The script forwards its argument unchanged. The frozen `FEATURE-LexicalScalars.md` reproduces the scalar selector. Both baseline and candidate ran zero cases, exited 0 and left the required check unverified. Build recorded the exact reason in block-2.md. Against toml-test v2.2.0, replacing pipes with commas selects 14 valid and 96 invalid cases. The raw tool result in execution 20261120.021401.746Z-3575f847 shows all 110 passed against the candidate. A scratch copy of the retained block-1 binary fails the 14 valid cases with the same correction, proving the slice discriminates. Run 20261021.013141 also recorded zero scoped scalar cases in block-3.md despite a passing full release suite (205 valid, 474 invalid). Proposed repair: correct all seven selectors at their source and test each against the pinned corpus. Check intended groups, a known-good decoder and a rejecting stub. Require an empty scope to remain unverified. Fresh UAT after kit change.
2. **TOML-02 · Drydock reporting · unverified.** Command 10 stdout ends with the precise zero-selection observation, yet stderr and the failure heading substitute the generic Refit governing-set message for this initial build. Command 11 repeats that summary. `build_run.py:_parse_build_report` consumes the decision payload after BLOCKERS. The raw reply contains two separately marked Blueprint questions about floats. They have no bearing on the case tally. Proposed repair: create one structured recovery description from the failing check, its intent, tally and provenance. Consume it in Build, the UAT wrapper and Diagnose. Bound the blockers section at structured output and keep decisions in their existing channel. Render one action appropriate to the owner and invocation. Regression: replay the recorded output and error facts through all three views, check one cause and action, and verify a genuine failed case with a positive tally retains its distinct message. Use the kit source mapping when available and direct uncertain ownership to inspection.

3. **TOML-03 · Drydock (Plan / plan verify) · fixed.** Run 20261120.171530 (b3cbeb35) passed plan verify with runnable criteria; no invented runner. Fix: `unprovided-script` defect in `acceptance_scripts.py`/`plan_verify.py` (see [Plan](../../../commands/plan.md) Current contract); routed to mechanical `plan repair` rather than replanning, because only the criterion is wrong. Regression replays both runs' Blueprints. Original finding: Run 20261120.023905, same kit and Drydock code as 020307 (8adbbc0d differs only in design/). Plan authored the three scalar criteria `scalars-{bool,integer,float}-valid` in `FEATURE-Lexical-Scalars.md:63,83,103` as `subprocess.run([sys.executable, "tests/run_suite.py", "--sections", ...])`. `FEATURE-Strings.md` and `FEATURE-Lexical-Boundaries.md` carry one more each. No staged source under `blueprint/sources/`, no Blueprint artifact and no Manifest story provides `tests/run_suite.py`. The prior run's Plan used `sh sources/stage_test.sh <pattern>` for the same story, so the runner choice is model-nondeterministic. Command 05 `plan verify` exited 0 printing "37 acceptance criteria in 10 files: every one can run", which is false for these five. Build then spent the initial call and two repairs (block-2.md:121-123) with 0/3 each; every criterion exited 2 "can't open file" before reaching the decoder. The build agent correctly declined to author the runner and reported the cause in FAILURE_DETAIL (block-2.md:167). Reproduction: grep `run_suite` across the frozen Blueprints, Manifest and sources of the run workspace. Proposed repair in `src/drydock/plan_verify.py` (detector beside the existing staged-file checks in `acceptance.py`): parse each criterion's literal subprocess argv and shell command, and flag a repository-relative file operand passed to an interpreter (`sys.executable`, `python`, `sh`, `bash`, `node`, `go run`) that is neither a staged `sources/` file nor produced by a Manifest story the criterion's story depends on or owns. Classify it as a replanning defect so `recovery_commands` routes to source-aware replanning. Do not flag dynamic or computed paths (advisory only), absolute paths or module invocations (`-m`). Regression: the five recorded criteria from this run fail verify with the file named; the 020307 `stage_test.sh` criteria and a criterion invoking a test file its own story declares still pass. Downstream: the replan result must re-pass verify and the readiness gate. Rerun boundary: fresh UAT (Plan output changes).

4. **TOML-04 · kit source · unverified.** Fixed in kit `ae1aeb8` and `f2b9909`. A wider scan found the same fault in keys (block 6): 10 valid key cases use table headers. Nine moved to parser-tables, `valid/key/start` (also an inline value) to parser-arrays-inline. Rejecting-stub counts per stage, valid/invalid: scalars 14/96, strings 23/77, boundaries 5/46, keys 18/61, tables 33/62, arrays-inline 41/54, datetimes 9/70. No early-stage valid case in bool, integer, float, string or datetime uses tables, arrays or inline tables. Original finding: Run 20261120.171530 block 5. The boundaries selector `valid/comment/**` includes `valid/comment/everywhere` and `valid/comment/tricky`, which contain table headers, arrays of tables and nested arrays owned by parser-tables (block 7) and parser-arrays-inline (block 8). Build failed 5/7 valid, 46/46 invalid, on initial and two repairs (block-5.md:300-302): no implementation of this story can pass. Proposed repair in `uat.json` and the matching `STORY_GUIDANCE` gate: boundaries selector `valid/comment/after-literal-no-ws,valid/comment/at-eof,valid/comment/at-eof2,valid/comment/noeol,valid/comment/nonascii,invalid/control/**,invalid/encoding/**` (verified: 5 valid, 46 invalid against a rejecting stub); add `valid/comment/everywhere,valid/comment/tricky` to the parser-arrays-inline selector (verified: 40 valid, 54 invalid). `everywhere` also holds a datetime; datetimes is block 4, earlier. Fresh UAT.
5. **TOML-05 · Drydock (Plan advisories) · unverified.** Fixed as proposed (see [Plan](../../../commands/plan.md) Current contract); replay of run 171530 artifacts yields zero of the 18 advisories. Original finding: 18 Plan warnings, all on Commander-declared inputs in `STORY_GUIDANCE.json` (provenance `commander`). Ten `uses undeclared executable=sh` (`acceptance_requirements.recommend_external_declarations`, called at `planning_session.py:4323`) are the kit's own `sh sources/stage_*.sh` gates. Eight `covers N analyzed stories; confirm` (`plan_topology.py:368`) are the kit-named story groupings. Both ask the Commander to confirm what the Commander already declared. Proposed repair: skip the executable advisory when the command's script operand is a staged `sources/` file, and skip the grouping advisory for a story whose guidance provenance is `commander`. Regression: run 171530 plan replay emits neither; a model-authored criterion calling bare `jq` and a model-grouped story still warn.

6. **TOML-06 · Drydock (Plan declaration repair) · unverified.** Run 20261120.221453 (kit 7382361 selectors, Drydock 6142cef0), gate 4a. Topology call 1 returned prose only, offering to inspect the workspace first; the retry emitted TOPOLOGY.md with `architecture` implementing `COMPASS.md`, `decoder-contract` implementing `ARCHITECTURE.md` and `conformance` implementing `ACCEPTANCE.json`. Declaration repair pass 1 was told every input story should name ARCHITECTURE.md "for a foundation story"; it moved `architecture` there, creating a shared specification. Pass 2 was given only the bare shared-specification defect and moved `decoder-contract` back to `COMPASS.md`. Pass 3 got the input hint again and returned it to ARCHITECTURE.md; passes exhausted, Plan stopped. Cause: two hints with no common owner assignment, and the split rule ("a file listed by several stories gets exactly one new story") has no legal move for two single-file claimants. Fix: `_blueprint_reassignments` gives both hints one exact assignment (`decoder-contract` -> `FEATURE-DecoderContract.md`, `conformance` -> `FEATURE-Conformance.md`, `architecture` keeps ARCHITECTURE.md); the split rules defer to it. Regression replays all three recorded declarations and runs the hinted one through `_declaration_defect` with the run's ANALYSIS.md (empty). Replay (scratch copy of run workspace, Target at 47c925a, `drydock plan toml --override --llm-provider claude --model haiku` on 47edd009): topology emitted `decoder-contract` -> `COMPASS.md`; one declaration repair received `set implements: FEATURE-DecoderContract.md`, applied it, Plan completed 10 stories; `plan verify` passed 50 criteria (gate 5). A Codex replay also passed but drew no defect, so it does not exercise the fix. The initial prose-only reply is an independent provider behavior recovered by the existing retry; not repaired.

Reporting fix `2b8f03e3`. A scratch copy of the failed Target, its command history and receipt reproduced the operator handoff through the CLI. Diagnose inspected the blocked Target without a model call, named the frozen scalar gate and its kit source, saved both reports, and printed the fresh-run command. Build now emits the zero-case cause and workspace-qualified diagnosis command on stderr for the UAT wrapper. Live affected-stage verification remains open.

Plan recovered a missing-artifact reply on retry and used declaration and artifact repairs. Its 17 warnings comprised ten undeclared shell executable advisories and seven grouped-story advisories. Status reported missing METADATA short_description. The malformed selector is already present in the kit, independent of those observations.

## Decisions

- None.

## Questions

- None.

## Actions

- `2026-11-20` · TOML-06, command 04. Close after a fresh run passes the Plan declaration gate with no oscillating repair.
- `2026-11-20` · TOML-04, block 5. Close after the corrected boundaries and arrays-inline selectors pass in a fresh run.
- `2026-11-20` · TOML-05, command 04. Close after a Commander-declared kit plans with no advisories on its own gates and groupings.
- `2026-11-19` · TOML-02, commands 10–11. Close after reporting regression checks and an affected-stage observation show a specific action without raw decision payloads.

## Working Notes

- No product, kit or reporting repair implemented in the 023905 diagnosis.
- 023905: TOML-01 not exercised by the scalar criteria this run, but `uat.json` stage selectors remain pipe-separated and six other Blueprints call `sources/stage_test.sh`; it recurs once those stages are reached.
- 023905 TOML-02 generic Refit message appears again, but the run predates fix 2b8f03e3; not a recurrence.
