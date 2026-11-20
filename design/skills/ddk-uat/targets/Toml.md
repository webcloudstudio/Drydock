# MEMORY: UAT Toml

| Field | Value |
|---|---|
| Version | 2026-11-19 V1 |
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
| 4 | Plan | plan | analysis, stage contract | Manifest, Blueprints | 04 | passed 20261120.020307 |
| 5 | Verify plan | plan verify | plan | verified plan | 05 | passed 20261120.020307 |
| 6 | Readiness | status | Target | ready frontier | 06–09 | passed 20261120.020307 |
| 7 | Architecture | build_run.py:_build_target | block 1 | verified base | 10, 3/3 | passed 20261120.020307 |
| 8 | Lexical scalars | build_run.py:_build_target, stage_test.sh | block 2 and stage selector | scalar conformance evidence | 10, 8/9 | failing TOML-01 |
| 9 | Remaining stories and stages | build_run.py:_build_target | verified prerequisites | built decoder | Manifest and kit stages | not reached |
| 10 | Full conformance | sources/full_test.sh | decoder, pinned suite | suite tally | uat.json test_command | not reached |
| 11 | Release | score | completed Target, Sea Trials | release verdict | kit expected verdict | not reached |

### Run history

| Run | Drydock rev | Provider / model | Furthest gate passed | Failing gate | Finding | Outcome |
|---|---|---|---|---|---|---|
| 20261120.020307 | b1584e35 / 0.9.0 | claude / claude-haiku-5-5 | architecture | 8/11, lexical scalars | TOML-01, TOML-02 | failed, not clean. Build exit 1, acceptance NOT_RUN |

### Findings

1. **TOML-01 · kit source · open.** Kit revision 6951f3f introduced the stage configuration. Seven entries in `uat.json` give `stage_test.sh` pipe-separated patterns. The script forwards its argument unchanged. The frozen `FEATURE-LexicalScalars.md` reproduces the scalar selector. Both baseline and candidate ran zero cases, exited 0 and left the required check unverified. Build recorded the exact reason in block-2.md. Against toml-test v2.2.0, replacing pipes with commas selects 14 valid and 96 invalid cases. The raw tool result in execution 20261120.021401.746Z-3575f847 shows all 110 passed against the candidate. A scratch copy of the retained block-1 binary fails the 14 valid cases with the same correction, proving the slice discriminates. Run 20261021.013141 also recorded zero scoped scalar cases in block-3.md despite a passing full release suite (205 valid, 474 invalid). Proposed repair: correct all seven selectors at their source and test each against the pinned corpus. Check intended groups, a known-good decoder and a rejecting stub. Require an empty scope to remain unverified. Fresh UAT after kit change.
2. **TOML-02 · Drydock reporting · unverified.** Command 10 stdout ends with the precise zero-selection observation, yet stderr and the failure heading substitute the generic Refit governing-set message for this initial build. Command 11 repeats that summary. `build_run.py:_parse_build_report` consumes the decision payload after BLOCKERS. The raw reply contains two separately marked Blueprint questions about floats. They have no bearing on the case tally. Proposed repair: create one structured recovery description from the failing check, its intent, tally and provenance. Consume it in Build, the UAT wrapper and Diagnose. Bound the blockers section at structured output and keep decisions in their existing channel. Render one action appropriate to the owner and invocation. Regression: replay the recorded output and error facts through all three views, check one cause and action, and verify a genuine failed case with a positive tally retains its distinct message. Use the kit source mapping when available and direct uncertain ownership to inspection.

Reporting fix `2b8f03e3`. A scratch copy of the failed Target, its command history and receipt reproduced the operator handoff through the CLI. Diagnose inspected the blocked Target without a model call, named the frozen scalar gate and its kit source, saved both reports, and printed the fresh-run command. Build now emits the zero-case cause and workspace-qualified diagnosis command on stderr for the UAT wrapper. Live affected-stage verification remains open.

Plan recovered a missing-artifact reply on retry and used declaration and artifact repairs. Its 17 warnings comprised ten undeclared shell executable advisories and seven grouped-story advisories. Status reported missing METADATA short_description. The malformed selector is already present in the kit, independent of those observations.

## Decisions

- None.

## Questions

- None.

## Actions

- `2026-11-19` · TOML-01, command 10. Close after all corrected slices exercise their intended cases and a fresh run passes the scalar gate.
- `2026-11-19` · TOML-02, commands 10–11. Close after reporting regression checks and an affected-stage observation show a specific action without raw decision payloads.

## Working Notes

- No product, kit or reporting repair implemented in this diagnosis.
