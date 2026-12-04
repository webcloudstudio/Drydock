#!/usr/bin/env bash
# Alternate a UAT run with a headless Claude repair session until the kit passes.
#
# Usage: helpers/uat_repair_loop.sh [--max-iterations N] [--max-turns N] [--step-tries N]
#                                   <drydock uat arguments...>
#   e.g. helpers/uat_repair_loop.sh FxRates_RefitSuite --uat-root "$PWD/uat" \
#            --original-run "$PWD/uat/FxRates/runs/20261105.034406"
#   --max-iterations  fresh UAT runs (default 5)
#   --max-turns       turn cap for each Claude session (default 80)
#   --step-tries      repair attempts checked against the failing step before giving up (default 2)
#   Arguments after the options pass to drydock uat verbatim on every fresh run.
#
# Each iteration:
#   1. Fresh run. PASSED ends the loop. A declared halt (BLOCKERS.md) ends it without repair.
#   2. helpers/uat_ledger.py records the failing step, stage and signature in ledger.json/.md.
#      The loop stops when a fix left the signature unchanged, when a run fails at an earlier stage
#      than the best so far (the previous iteration's commits are reverted), or after two runs
#      without beating the best.
#   3. Repair session: one root cause, a frozen regression case first, then the fix. The ledger is
#      in the prompt. Commits carry the trailer "Uat-Loop: <loop>/<iteration>".
#   4. Gate: ruff and the full offline suite. One fix round; still red reverts the iteration.
#   5. Step check: drydock uat --run <run> --from-step <n> --to-step <n> replays the failing step.
#      A resumed run is a check, never the verdict: only a fresh run ends the loop PASSED.
# A provider rate limit pauses the loop until Enter or the reset time the message states, then
# resumes the recorded run at its failed stage (a step check repeats itself); no ledger entry.
# A failure the session classes as model noise gets one fresh rerun without a commit per loop.
# Console output and the ledger are kept under logs/uat_loop/<stamp>/.
set -uo pipefail

max_iterations=5
max_turns=80
step_tries=2
while [ "$#" -gt 0 ]; do
    case "${1:-}" in
        --max-iterations|--max-turns|--step-tries)
            if [ "$#" -lt 2 ] || [[ ! "$2" =~ ^[1-9][0-9]*$ ]]; then
                echo "error: $1 requires a positive integer" >&2
                exit 2
            fi
            case "$1" in
                --max-iterations) max_iterations="$2" ;;
                --max-turns) max_turns="$2" ;;
                --step-tries) step_tries="$2" ;;
            esac
            shift 2 ;;
        *) break ;;
    esac
done
uat_args=("$@")
target="${uat_args[0]:-}"
for arg in "${uat_args[@]}"; do
    case "$arg" in
        resume|status|report|--run|--run=*|--from-step|--from-step=*|--to-step|--to-step=*)
            echo "error: the repair loop requires fresh runs; $arg is unsupported" >&2
            exit 2 ;;
    esac
done
if [ -z "$target" ] || [[ "$target" = -* ]] || [[ ! "$target" =~ ^[a-zA-Z0-9_][a-zA-Z0-9_.-]*$ ]] || [ "$target" = ".." ]; then
    echo "usage: helpers/uat_repair_loop.sh [--max-iterations N] [--max-turns N] [--step-tries N] <drydock uat arguments...>" >&2
    exit 2
fi

repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
py="$repo/.venv/bin/python"
if [ ! -x "$py" ]; then
    echo "error: $py not found; run uv pip install -e \".[dev]\"" >&2
    exit 2
fi
uat_root="$repo/uat"
# The step check resumes a recorded run, which refuses --original-run; the run already holds it.
step_args=()
for ((i=1; i<${#uat_args[@]}; i++)); do
    case "${uat_args[i]}" in
        --uat-root)
            ((i++))
            if (( i >= ${#uat_args[@]} )); then
                echo "error: --uat-root requires a path" >&2
                exit 2
            fi
            uat_root="${uat_args[i]}"
            step_args+=(--uat-root "$uat_root") ;;
        --uat-root=*) uat_root="${uat_args[i]#*=}"; step_args+=("${uat_args[i]}") ;;
        --original-run) ((i++)) ;;
        --original-run=*) ;;
        *) step_args+=("${uat_args[i]}") ;;
    esac
done
kit="$uat_root/$target"
if [ ! -d "$kit" ] || [ -L "$kit" ] || [ -L "$kit/runs" ]; then
    echo "error: kit must exist and its kit and runs directories must not be symlinks: $kit" >&2
    exit 2
fi
# Refit source evidence must not be inside the directory about to be cleared.
for ((i=1; i<${#uat_args[@]}; i++)); do
    original=""
    case "${uat_args[i]}" in
        --original-run)
            ((i++))
            if (( i >= ${#uat_args[@]} )); then
                echo "error: --original-run requires a path" >&2
                exit 2
            fi
            original="${uat_args[i]}" ;;
        --original-run=*) original="${uat_args[i]#*=}" ;;
    esac
    if [ -n "$original" ]; then
        original_path="$(realpath -m -- "$original")"
        runs_path="$(realpath -m -- "$kit/runs")"
        case "$original_path/" in
            "$runs_path/"*) echo "error: --original-run is inside the cleanup directory" >&2; exit 2 ;;
        esac
    fi
done
stamp="$(date +%Y%m%d.%H%M%S)"
log_dir="$repo/logs/uat_loop/$stamp"
ledger="$log_dir/ledger.json"
mkdir -p "$log_dir"
loop_head="$(git -C "$repo" rev-parse HEAD)"

ledger_cmd() { "$py" "$repo/helpers/uat_ledger.py" "$@"; }

# Commits a repair session made in one iteration, newest first, found by their trailer.
iteration_commits() {
    git -C "$repo" log --format=%H --grep="^Uat-Loop: $stamp/$1\$" "$loop_head..HEAD"
}

revert_iteration() {
    local commits
    commits="$(iteration_commits "$1")"
    [ -z "$commits" ] && return 0
    echo "=== reverting iteration $1 commits ==="
    # shellcheck disable=SC2086
    if ! git -C "$repo" revert --no-edit $commits; then
        git -C "$repo" revert --abort
        echo "STOPPED: reverting iteration $1 conflicted and was aborted; revert by hand:"
        echo "  git revert $(echo $commits)"
        exit 1
    fi
}

gate() {
    (cd "$repo" && ruff check src/ tests/ && "$py" -m pytest -n auto -p no:randomly -q) \
        > "$1" 2>&1
}

# A run that declared a halt ends the loop: its BLOCKERS.md names a cause a repair session is
# not asked to judge, such as a provider failure. A halt whose only environmental class is
# `uat stage` is UAT's own record of a stage that failed (a build that spent its repair budget);
# that is a defect to diagnose, so it goes on to the ledger and a repair session.
# The file sits in the run's sealed workspace and never gates a new run.
abort_on_halt() {
    local log="$1" iteration="$2" build_target="" stop_file classes
    grep -q ": stopped at " "$log" || return 0
    # The console names the file as "Blocker details: <path>"; a Markdown report as "Build target".
    stop_file="$(sed -n 's/^.*Blocker details: \(.*BLOCKERS\.md\) *$/\1/p' "$log" | tail -1)"
    if [ -z "$stop_file" ]; then
        build_target="$(sed -n 's/^- Build target: `\(.*\)`$/\1/p' "$log" | tail -1)"
        [ -n "$build_target" ] && stop_file="$build_target/BLOCKERS.md"
    fi
    if [ -n "$stop_file" ] && [ -f "$stop_file" ]; then
        classes="$(sed -n 's/^- class: //p' "$stop_file")"
        if [ -n "$classes" ] && ! grep -qvx 'uat stage' <<<"$classes"; then
            echo "=== iteration $iteration: uat stage halt; going to repair ==="
            return 0
        fi
    fi
    echo
    echo "========================================================================"
    echo "LOOP ABORTED: drydock uat $target declared a halt on iteration $iteration"
    echo "========================================================================"
    grep -m1 "^- Failure: " "$log"
    if [ -n "$stop_file" ] && [ -f "$stop_file" ]; then
        echo
        echo "Contents of $stop_file:"
        echo
        sed 's/^/  /' "$stop_file"
    fi
    echo
    echo "No repair session was started. The halt is part of that run's sealed evidence;"
    echo "do not delete it. Fix the cause, then start a new loop, which begins a fresh run:"
    echo "  helpers/uat_repair_loop.sh --max-iterations $max_iterations ${uat_args[*]}"
    grep -m1 "^- Failure: " "$log"
    echo "Ledger: $log_dir/ledger.md"
    exit 1
}

# Seconds until the reset time a provider rate-limit message states ("try again at 9:56 PM",
# "resets 10pm"), plus a minute; prints nothing when the message states no time.
rate_limit_wait_seconds() {
    local when reset now
    when="$(grep -oiE '(try again at|resets?( at)?) [0-9]{1,2}(:[0-9]{2})? ?[ap]\.?m' "$1" \
        | tail -1 | grep -oiE '[0-9]{1,2}(:[0-9]{2})? ?[ap]' )" || return 0
    reset="$(date -d "${when}m" +%s 2>/dev/null)" || return 0
    now="$(date +%s)"
    # A time more than an hour past is tomorrow's; one just past means resume now.
    (( reset <= now - 3600 )) && reset=$((reset + 86400))
    (( reset < now )) && reset="$now"
    echo $((reset - now + 60))
}

# Pauses after a provider rate limit until Enter or the stated reset time. Fails when the attempt
# was not a rate limit, or when no terminal is attached and no reset time is known.
wait_for_rate_limit() {
    local log="$1" seconds
    grep -q "provider rate limit" "$log" || return 1
    seconds="$(rate_limit_wait_seconds "$log")"
    echo
    echo "========================================================================"
    echo "PAUSED: provider rate limit at $(date +%H:%M)"
    grep -m1 -o "provider rate limit: .*" "$log" | cut -c1-200
    if [ -n "$seconds" ]; then
        echo "Resumes automatically at $(date -d "@$(( $(date +%s) + seconds ))" +%H:%M)."
    fi
    if { : </dev/tty; } 2>/dev/null; then
        echo "Press Enter to resume now."
        echo "========================================================================"
        if [ -n "$seconds" ]; then
            read -r -t "$seconds" _ </dev/tty || true
        else
            read -r _ </dev/tty
        fi
    elif [ -n "$seconds" ]; then
        echo "========================================================================"
        sleep "$seconds"
    else
        echo "No terminal and no reset time; stopping."
        return 1
    fi
    echo "=== resuming after provider rate limit ==="
}

# Runs drydock uat into $1, then reruns after each provider rate limit. A fresh run resumes its
# recorded run at the failed stage; a step check repeats itself. $1 holds only the last attempt;
# rate-limited attempts are kept beside it. Sets uat_exit.
run_uat() {
    local log="$1" mode="$2" pauses=0
    shift 2
    drydock uat "$@" 2>&1 | tee "$log"
    uat_exit="${PIPESTATUS[0]}"
    while [ "$uat_exit" -ne 0 ] && [ "$uat_exit" -ne 2 ] && wait_for_rate_limit "$log"; do
        pauses=$((pauses + 1))
        mv "$log" "${log%.log}.ratelimit$pauses.log"
        if [ "$mode" = fresh ]; then
            drydock uat resume "$target" "${step_args[@]}" 2>&1 | tee "$log"
        else
            drydock uat "$@" 2>&1 | tee "$log"
        fi
        uat_exit="${PIPESTATUS[0]}"
    done
}

repair_prompt() {
    local iteration="$1" verdict_file="$2"
    cat <<EOF
Run /ddk-uat $target to diagnose the latest UAT run. Fix only the earliest root-cause failure:
the first stage that went wrong, not failures it caused downstream. Before changing code, freeze
the failure as a regression case under tests/fixtures/regressions/<capability>/<case>/ following
tests/fixtures/regressions/README.md, holding the recorded model reply and the minimal inputs from
the run's evidence, and write a test that replays it through the fake runner and fails on the
current code. Then fix src/drydock/ or prompts/ until it passes. Never patch generated Target data.
Verify with ruff check src/ tests/ and python -m pytest -p no:randomly -q on the test modules you
changed or that import the modules you changed; the loop runs the full suite after you. Commit
your files by pathspec with no attribution lines, and end every commit message with the trailer
line "Uat-Loop: $stamp/$iteration". Do not run drydock uat and do not write under uat/.
Finally write one verdict word: DEFECT if you committed a fix, NOISE if the failure is model
output that no correct harness could have validated or retried and no Drydock change is
warranted, NONE if the diagnosis names no Drydock defect. Write it to this file:
$verdict_file

Ledger of this loop so far. A signature that recurred after a commit means that commit did not fix
it: find a different cause. A signature classed NOISE that recurred is a robustness defect: make
the harness validate and retry that output.

$(ledger_cmd render "$ledger")
EOF
}

# Runs one repair session; prints its verdict word.
repair() {
    local iteration="$1" attempt="$2" verdict_file="$log_dir/$1.$2-verdict.txt"
    echo "=== iteration $iteration: Claude repair session (attempt $attempt) ===" >&2
    (cd "$repo" && claude -p --permission-mode auto --max-turns "$max_turns" \
        "$(repair_prompt "$iteration" "$verdict_file")") \
        2>&1 | tee "$log_dir/$iteration.$attempt-repair.log" >&2
    tr -dc '[:upper:]' 2>/dev/null < "$verdict_file" || true
}

fix_gate() {
    local iteration="$1" gate_log="$2"
    echo "=== iteration $iteration: Claude gate fix session ==="
    (cd "$repo" && claude -p --permission-mode auto --max-turns "$max_turns" "The full offline \
suite or ruff fails after this loop's commits for iteration $iteration (git log --grep \
'Uat-Loop: $stamp/$iteration'). Fix only failures those commits caused, with python -m pytest \
-p no:randomly -q on the failing modules; if a failure is unrelated to them, change nothing and \
say so. Commit by pathspec with no attribution lines and the trailer line \
\"Uat-Loop: $stamp/$iteration\". Do not run drydock uat and do not write under uat/.

Failure output (tail):
$(tail -60 "$gate_log")") 2>&1 | tee "$log_dir/$iteration-gatefix.log"
}

echo "=== baseline gate: ruff and full offline suite ==="
if ! gate "$log_dir/0-gate.log"; then
    tail -20 "$log_dir/0-gate.log"
    echo "STOPPED: the offline suite is red before the loop starts; see $log_dir/0-gate.log"
    exit 1
fi

noise_used=0
last_committed=0
for iteration in $(seq 1 "$max_iterations"); do
    if [ -d "$kit/runs" ]; then
        echo "=== removing stored runs from $kit/runs ==="
        find "$kit/runs" -mindepth 1 -maxdepth 1 -exec rm -rf -- {} + || exit 1
    fi
    echo "=== iteration $iteration/$max_iterations: drydock uat ${uat_args[*]} ==="
    run_uat "$log_dir/$iteration-uat.log" fresh "${uat_args[@]}"
    echo "=== iteration $iteration: drydock uat exited $uat_exit ==="
    if [ "$uat_exit" -eq 0 ]; then
        echo "PASSED: $target on iteration $iteration"
        echo "Ledger: $log_dir/ledger.md"
        exit 0
    fi
    if [ "$uat_exit" -eq 2 ]; then
        echo "STOPPED: drydock uat usage error"
        exit 2
    fi
    abort_on_halt "$log_dir/$iteration-uat.log" "$iteration"

    observed=0 run_id="" step=0 outcome="" stall=0 signature=""
    eval "$(ledger_cmd record "$ledger" "$kit" "$iteration")"
    if [ "$observed" != 1 ]; then
        echo "STOPPED: the run left no result.json to diagnose"
        exit 1
    fi
    echo "=== iteration $iteration: $outcome, step $step, signature: $signature ==="
    if [ "$outcome" = "same" ] && [ "$last_committed" = 1 ]; then
        echo "STOPPED: iteration $((iteration - 1))'s fix left the failure unchanged"
        echo "Ledger: $log_dir/ledger.md"
        exit 1
    fi
    if [ "$outcome" = "regressed" ]; then
        revert_iteration "$((iteration - 1))"
        echo "STOPPED: the run failed at an earlier stage than the best run; last fix reverted"
        echo "Ledger: $log_dir/ledger.md"
        exit 1
    fi
    if [ "$stall" -ge 2 ]; then
        echo "STOPPED: $stall runs without beating the best run"
        echo "Ledger: $log_dir/ledger.md"
        exit 1
    fi

    attempt=1
    rerun=0
    while :; do
        attempt_head="$(git -C "$repo" rev-parse HEAD)"
        verdict="$(repair "$iteration" "$attempt")"
        commits="$(git -C "$repo" log --format=%h --grep="^Uat-Loop: $stamp/$iteration\$" \
            "$attempt_head..HEAD" | tr '\n' ' ')"
        ledger_cmd repair "$ledger" "$iteration" "$attempt" "$verdict" "$commits"
        if [ -z "$commits" ]; then
            if [ "$verdict" = "NOISE" ] && [ "$noise_used" = 0 ] && [ "$attempt" = 1 ]; then
                noise_used=1
                rerun=1
                echo "=== iteration $iteration: classed as model noise; one fresh rerun ==="
                break
            fi
            echo "STOPPED: repair session on iteration $iteration committed nothing (${verdict:-no verdict})"
            echo "Ledger: $log_dir/ledger.md"
            exit 1
        fi
        git -C "$repo" log --oneline --grep="^Uat-Loop: $stamp/$iteration\$" "$attempt_head..HEAD"

        echo "=== iteration $iteration: gate ==="
        if ! gate "$log_dir/$iteration.$attempt-gate.log"; then
            fix_gate "$iteration" "$log_dir/$iteration.$attempt-gate.log"
            if ! gate "$log_dir/$iteration.$attempt-gate2.log"; then
                tail -20 "$log_dir/$iteration.$attempt-gate2.log"
                revert_iteration "$iteration"
                ledger_cmd note "$ledger" "$iteration" gate "red; reverted"
                echo "STOPPED: offline suite still red after the gate fix; iteration $iteration reverted"
                echo "Ledger: $log_dir/ledger.md"
                exit 1
            fi
        fi

        [ "$step" -gt 0 ] || break
        echo "=== iteration $iteration: step check, drydock uat $target --run $run_id --from-step $step --to-step $step ==="
        step_log="$log_dir/$iteration.$attempt-step.log"
        run_uat "$step_log" step "$target" "${step_args[@]}" --run "$run_id" \
            --from-step "$step" --to-step "$step"
        step_exit="$uat_exit"
        if [ "$step_exit" -eq 2 ]; then
            echo "=== step check unavailable for step $step; going to a fresh run ==="
            break
        fi
        abort_on_halt "$step_log" "$iteration"
        step_ok=0
        eval "$(ledger_cmd step-check "$ledger" "$kit" "$run_id" "$step" "$iteration")"
        if [ "$step_ok" = 1 ]; then
            echo "=== iteration $iteration: step $step passes; fresh run next ==="
            break
        fi
        if [ "$attempt" -ge "$step_tries" ]; then
            echo "STOPPED: step $step still fails after $attempt repair attempts: $signature"
            echo "Ledger: $log_dir/ledger.md"
            exit 1
        fi
        attempt=$((attempt + 1))
    done
    if [ "$rerun" = 1 ]; then last_committed=0; else last_committed=1; fi
done

echo "STOPPED: $target still failing after $max_iterations iterations"
echo "Ledger: $log_dir/ledger.md"
exit 1
