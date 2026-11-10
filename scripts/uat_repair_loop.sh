#!/usr/bin/env bash
# Alternate a UAT run with a headless Claude repair session until the kit passes.
#
# Usage: scripts/uat_repair_loop.sh [--max-iterations N] <drydock uat arguments...>
#   e.g. scripts/uat_repair_loop.sh FxRates_RefitTest --original-run /path/to/original/run
#   Arguments after --max-iterations (default 5) pass to drydock uat verbatim on every iteration.
#
# Stops when the UAT exits 0, when the run declared a BLOCKERS.md halt, when an iteration's repair
# session commits nothing, or after <max-iterations> runs. Each iteration's console output is kept
# under logs/uat_loop/<stamp>/.
set -uo pipefail

max_iterations=5
if [ "${1:-}" = "--max-iterations" ]; then
    if [ "$#" -lt 2 ] || [[ ! "$2" =~ ^[1-9][0-9]*$ ]]; then
        echo "error: --max-iterations requires a positive integer" >&2
        exit 2
    fi
    max_iterations="$2"
    shift 2
fi
uat_args=("$@")
target="${uat_args[0]:-}"
for arg in "${uat_args[@]}"; do
    case "$arg" in
        resume|status|report|--run|--run=*|--from-step|--from-step=*)
            echo "error: the repair loop requires fresh runs; $arg is unsupported" >&2
            exit 2 ;;
    esac
done
if [ -z "$target" ] || [[ "$target" = -* ]] || [[ ! "$target" =~ ^[a-zA-Z0-9_][a-zA-Z0-9_.-]*$ ]] || [ "$target" = ".." ]; then
    echo "usage: scripts/uat_repair_loop.sh [--max-iterations N] <drydock uat arguments...>" >&2
    exit 2
fi

repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
uat_root="$repo/uat"
for ((i=1; i<${#uat_args[@]}; i++)); do
    case "${uat_args[i]}" in
        --uat-root)
            ((i++))
            if (( i >= ${#uat_args[@]} )); then
                echo "error: --uat-root requires a path" >&2
                exit 2
            fi
            uat_root="${uat_args[i]}" ;;
        --uat-root=*) uat_root="${uat_args[i]#*=}" ;;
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
log_dir="$repo/logs/uat_loop/$(date +%Y%m%d.%H%M%S)"
mkdir -p "$log_dir"

repair_prompt="Run /ddk-uat $target to diagnose the latest UAT run, then implement every \
Recommended Action it marks to fix now. Fix defects in src/drydock/ and prompts/ with a \
regression test; never patch generated Target data. Verify with ruff check src/ tests/ and \
python -m pytest -p no:randomly -q on only the test modules you changed or that import the \
modules you changed; do not run the full suite. Commit your files by pathspec with no \
attribution lines. Do not run drydock uat and do not write under uat/. If the diagnosis names \
no Drydock defect to fix, commit nothing and say so."

for iteration in $(seq 1 "$max_iterations"); do
    if [ -d "$kit/runs" ]; then
        echo "=== removing stored runs from $kit/runs ==="
        find "$kit/runs" -mindepth 1 -maxdepth 1 -exec rm -rf -- {} + || exit 1
    fi
    echo "=== iteration $iteration/$max_iterations: drydock uat ${uat_args[*]} ==="
    drydock uat "${uat_args[@]}" 2>&1 | tee "$log_dir/$iteration-uat.log"
    uat_exit="${PIPESTATUS[0]}"
    echo "=== iteration $iteration: drydock uat exited $uat_exit ==="
    if [ "$uat_exit" -eq 0 ]; then
        echo "PASSED: $target on iteration $iteration"
        exit 0
    fi
    if [ "$uat_exit" -eq 2 ]; then
        echo "STOPPED: drydock uat usage error"
        exit 2
    fi
    # A run that declared a halt ends the loop: its BLOCKERS.md names a cause a repair session is
    # not asked to judge. The file sits in the run's sealed workspace and never gates a new run.
    if grep -q ": stopped at " "$log_dir/$iteration-uat.log"; then
        build_target="$(sed -n 's/^- Build target: `\(.*\)`$/\1/p' "$log_dir/$iteration-uat.log" | tail -1)"
        stop_file="$build_target/BLOCKERS.md"
        echo
        echo "========================================================================"
        echo "LOOP ABORTED: drydock uat $target declared a halt on iteration $iteration"
        echo "========================================================================"
        grep -m1 "^- Failure: " "$log_dir/$iteration-uat.log"
        if [ -n "$build_target" ] && [ -f "$stop_file" ]; then
            echo
            echo "Contents of $stop_file:"
            echo
            sed 's/^/  /' "$stop_file"
        fi
        echo
        echo "No repair session was started. The halt is part of that run's sealed evidence;"
        echo "do not delete it. Fix the cause, then start a new loop, which begins a fresh run:"
        echo "  scripts/uat_repair_loop.sh --max-iterations $max_iterations ${uat_args[*]}"
        grep -m1 "^- Failure: " "$log_dir/$iteration-uat.log"
        exit 1
    fi

    head_before="$(git -C "$repo" rev-parse HEAD)"
    echo "=== iteration $iteration: Claude repair session ==="
    (cd "$repo" && claude -p --permission-mode auto "$repair_prompt") \
        2>&1 | tee "$log_dir/$iteration-repair.log"
    if [ "$(git -C "$repo" rev-parse HEAD)" = "$head_before" ]; then
        echo "STOPPED: repair session on iteration $iteration committed nothing"
        exit 1
    fi
    git -C "$repo" log --oneline "$head_before..HEAD"
done

echo "STOPPED: $target still failing after $max_iterations iterations"
exit 1
