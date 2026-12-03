# Spec Kit UAT operator handoff

Live execution is pending. Ed runs each kit twice. The first invocation builds and grades the baseline. The second copies that passing baseline and runs R01 on the same Target in a new run directory. Keep both receipts. A successful live run supplies evidence for that kit. Release approval remains a separate decision.

## Verified revisions

Product: Drydock `d82a2197` on `speckit`. Kits, each in its own repository under `uat/`:

| Kit | Commit |
|---|---|
| CsvStat_speckit | `78642ef` |
| DupFind_speckit | `4908c27` |
| FxRates_speckit | `f3ac075` |
| ReadingList_speckit | `bb2949c` |
| WordCount_speckit | `6a1b138` |

A baseline receipt pins `environment.kit_revision`. Any later kit edit refuses R01 from that
baseline. Start a new baseline after any kit change.

## Prerequisites

Use Bash on the `speckit` checkout with the verified product and kit revisions below. This checkout's editable environment resolves Drydock to `src/drydock`; the offline preflight found Python 3.12.13, SQLite 3.50.4, Git, and a Codex CLI reporting “Logged in using ChatGPT”. Live provider capacity and model execution require Ed's run. Each kit needs a writable Git working tree and room for the baseline workspace, its published application and the R01 copy.

Run this setup once in the operator shell. It selects the subscription-authenticated Codex provider. The helper prints both run IDs and stops before R01 if baseline execution fails. Run one campaign at a time per kit so its current-run pointer identifies the invocation just completed.

```bash
cd /home/barlo/projects/drydock
source .venv/bin/activate
export DRYDOCK_WORKSPACE="$PWD"
export LLM_PROVIDER=codex
export UAT_ROOT="$PWD/uat"

run_pair() (
    set -eu
    kit=$1
    root="$UAT_ROOT/$kit"
    drydock uat "$kit" --uat-root "$UAT_ROOT" --llm-provider codex
    baseline_id=$(cat "$root/LATEST_RUN")
    baseline="$root/runs/$baseline_id"
    printf 'Baseline %s %s\n' "$kit" "$baseline_id"
    drydock uat "$kit" --uat-root "$UAT_ROOT" --llm-provider codex --original-run "$baseline"
    printf 'R01 %s %s\n' "$kit" "$(cat "$root/LATEST_RUN")"
)
```

Each row is one complete campaign after setup.

| Target | Copy/paste | R01 change |
|---|---|---|
| CsvStat_speckit | `run_pair CsvStat_speckit` | Opt-in numeric range |
| ReadingList_speckit | `run_pair ReadingList_speckit` | Read-status filter over persistent SQLite rows |
| DupFind_speckit | `run_pair DupFind_speckit` | Inclusive minimum size |
| FxRates_speckit | `run_pair FxRates_speckit` | Dated rate history with existing quotes preserved |
| WordCount_speckit | `run_pair WordCount_speckit` | Lines mode with existing word counts preserved |

## Verdict and evidence

Expect `execution_status=PASS`, `acceptance_status=PASS` and `observed_verdict=PASSED` in both receipts. Baseline acceptance runs the kit's full baseline grader. At R01 entry, `delta.py --against-baseline` must exit 0 by demonstrating the expected baseline response to the new feature. After rebuild both ordinary graders must exit 0. The final unchanged Refit must leave no work owed. ReadingList must also retain seeded row IDs, titles and statuses and satisfy both filtered queries. FxRates must schedule the new history story and integration while preserving dated quotes.

For each ID, read `$UAT_ROOT/<kit>/runs/<id>/result.json` for command argv, statuses and exits, and `evidence/commands/` in that directory for stdout/stderr by command label. The run's `README.md` and `index.html` summarize completed evidence. The R01 run's `original_run.json` identifies its source receipt. Inspect the run-local `speckit/`, `build/<kit>/`, and `workspace/targets/<kit>/` for the bound source, published application, Manifest, Refit records and `evidence/score-release.json`. ReadingList also writes `evidence/readinglist-persist.json` in the R01 run.

## Failed or interrupted run

Read the earliest failed step, its logs and the recorded cause. Substitute the exact kit and failed run ID below. Status and steps read that receipt. After resolving the cause, resume with the same provider.

```bash
kit=CsvStat_speckit
run_id=$(cat "$UAT_ROOT/$kit/LATEST_RUN")
drydock uat status "$kit" --uat-root "$UAT_ROOT" --run "$run_id"
drydock uat "$kit" --uat-root "$UAT_ROOT" --steps --run "$run_id"
drydock uat resume "$kit" --uat-root "$UAT_ROOT" --llm-provider codex --run "$run_id"
```

The runner infers the stage from the recorded failure. A step-number restart re-enters the enclosing stage. For a completed R01 campaign interrupted during final scoring, resume at score. If the original receipt is absent or fails acceptance, first obtain a passing baseline. After fixing a kit definition or grader, start a new baseline for the revised kit. To retry R01 from its original passing state, supply the saved absolute baseline path to the second command in `run_pair`. Preserve the failed receipt and its command logs.

## Live results

| Kit | Baseline run ID | Baseline verdict | R01 run ID | R01 verdict |
|---|---|---|---|---|
| CsvStat_speckit | | | | |
| ReadingList_speckit | | | | |
| DupFind_speckit | | | | |
| FxRates_speckit | | | | |
| WordCount_speckit | | | | |

## Offline verification (2026-12-02)

| Check | Command | Result |
|---|---|---|
| Kit self-tests (controls S01–S13) | `python3 uat/<kit>/grader/selftest.py` from `/tmp` | 5 × 0 failed |
| Discovery, isolation, R01 overlay idempotence | `pytest design/plans/speckit/test_portfolio.py` | 1 passed |
| Real kit dispatch, oracles and two-run traces | `pytest design/plans/speckit/test_campaign_traces.py` | 5 passed |
| Runner, receipts, recovery, native control | `pytest tests/test_uat_speckit.py` | 33 passed |
| Full offline suite | `python -m pytest -p no:randomly -n auto` | 5,307 passed, 3 skipped, 0 failed (baseline 5,300 / 0) |
| Lint | `ruff check src/ tests/` | clean |
| Isolated wheel | build, install into a fresh venv, discover all five kits from another directory | passed |

Adversarial probes against every grader: empty, reject-all, crashing and argv-echo applications,
stderr noise on success, a baseline that silently ignores the R01 option, a baseline that exits
with the wrong code or is killed on the R01 option, the revised control presented as baseline, and
ReadingList stores that lost rows or flipped a status. No mutant passed. Each kit's
`scenario.py` story set equals the node set Drydock derives from its R01 tree. Recovery
assertions cover a missing, failed, foreign or revised baseline, interruption inside R01, resume at
test after a grading failure, refused score resume, missing release evidence, and a kit edit during
execution. A live model run is still required to show that Refit schedules the declared stories
and that the rebuilt application passes. Offline tests use a fake runner for those steps.
