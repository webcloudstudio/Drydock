#!/usr/bin/env bash
# Diagnose a failed Drydock command for a Target with subscription-authenticated CLI agents.
#
# Read-only with respect to the Target, Blueprint, build tree, and Drydock source. It writes only
# a diagnosis transcript under $DRYDOCK_WORKSPACE/targets/<Target>/diagnosis/<stamp>/.

set -euo pipefail

usage() {
  cat <<'EOF'
Usage: helpers/diagnose.sh <Target> [--stamp STAMP] [--agents auto|both|claude|codex] [--max-rounds N]

Diagnoses the latest failed Drydock command for <Target> recorded in
$DRYDOCK_WORKSPACE/logs/history.jsonl, or the command named by --stamp.

  --stamp STAMP   diagnose this history stamp instead of the latest failure
  --agents MODE   auto (default): both when codex and claude are installed, otherwise the one found
                  both: Codex and Claude diagnose independently, then cross-review until both
                  emit VERDICT: AGREED or --max-rounds ends
  --max-rounds N  cross-review rounds when both agents run (default 2)

Environment overrides:
  CODEX_MODEL     default: gpt-5.6-sol
  CODEX_EFFORT    default: xhigh
  CLAUDE_MODEL    default: opus
  CLAUDE_EFFORT   default: max

Paths come from `drydock config env`. Exit 0 when the diagnosis completes (and, with two agents,
both agree); 1 when an agent fails or the agents do not agree; 2 on usage or setup errors.
EOF
}

die() {
  echo "diagnose: $*" >&2
  exit 2
}

[[ $# -ge 1 ]] || { usage >&2; exit 2; }
[[ $1 != "-h" && $1 != "--help" ]] || { usage; exit 0; }
[[ $1 != -* ]] || die "first argument must be the Target name"

target=$1
shift
stamp=""
agents=auto
max_rounds=2
while [[ $# -gt 0 ]]; do
  case $1 in
    --stamp)
      [[ $# -ge 2 && -n $2 ]] || die "--stamp requires a value"
      stamp=$2
      shift 2
      ;;
    --agents)
      [[ $# -ge 2 && $2 =~ ^(auto|both|claude|codex)$ ]] || die "--agents requires auto, both, claude, or codex"
      agents=$2
      shift 2
      ;;
    --max-rounds)
      [[ $# -ge 2 && $2 =~ ^[1-9][0-9]*$ ]] || die "--max-rounds requires a positive integer"
      max_rounds=$2
      shift 2
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *) die "unknown argument: $1" ;;
  esac
done

command -v drydock >/dev/null || die "drydock is not installed or not on PATH"
command -v python3 >/dev/null || die "python3 is not installed or not on PATH"
config_env=$(drydock config env) || die "drydock config env failed; set a workspace with: drydock config set drydock_workspace <path>"
config_value() { sed -n "s/^$1=//p" <<<"$config_env" | tail -1; }
workspace=$(config_value DRYDOCK_WORKSPACE)
targets_root=$(config_value DRYDOCK_TARGETS_ROOT)
build_root=$(config_value DRYDOCK_BUILD_DIRECTORY)
[[ -n $workspace && -d $workspace ]] || die "Drydock workspace not found: ${workspace:-unset}"
target_dir="${targets_root:-$workspace/targets}/$target"
build_dir="${build_root:-$workspace/build}/$target"
history_path="$workspace/logs/history.jsonl"
[[ -d $target_dir ]] || die "Target directory not found: $target_dir"
[[ -f $history_path ]] || die "command history not found: $history_path"

have_codex=false; command -v codex >/dev/null && have_codex=true
have_claude=false; command -v claude >/dev/null && have_claude=true
case $agents in
  auto)
    if $have_codex && $have_claude; then agents=both
    elif $have_claude; then agents=claude
    elif $have_codex; then agents=codex
    else die "neither the codex nor the claude CLI is on PATH"
    fi
    ;;
  both) $have_codex && $have_claude || die "--agents both requires the codex and claude CLIs on PATH" ;;
  claude) $have_claude || die "claude CLI is not installed or not on PATH" ;;
  codex) $have_codex || die "codex CLI is not installed or not on PATH" ;;
esac

# Select the record: the named stamp, else the latest failed non-UAT command for this Target.
# Records name the Target in "target"; older records only carry it in argv.
failure=$(python3 - "$history_path" "$target" "$stamp" <<'PY'
import json
import sys
from pathlib import Path

history, target, stamp = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
selected = None
for line in history.read_text(encoding="utf-8").splitlines():
    try:
        record = json.loads(line)
    except json.JSONDecodeError:
        continue
    if not isinstance(record, dict):
        continue
    argv = record.get("argv") or []
    if record.get("target", "") != target and target not in argv:
        continue
    if stamp:
        if record.get("stamp") == stamp:
            selected = record
        continue
    try:
        failed = int(record.get("return_code", 0) or 0) != 0
    except (TypeError, ValueError):
        failed = False
    if failed and not (argv and argv[0] == "uat"):
        selected = record
if selected is None:
    raise SystemExit(1)
print(json.dumps(selected, sort_keys=True))
PY
) || {
  [[ -n $stamp ]] && die "no command with stamp $stamp found for $target in $history_path"
  die "no failed command found for $target in $history_path"
}

record_field() { python3 -c 'import json, sys; print(json.loads(sys.argv[1]).get(sys.argv[2]) or "")' "$failure" "$1"; }
failure_stamp=$(record_field stamp)
failure_command=$(record_field command)
failure_code=$(record_field return_code)
failure_time=$(record_field time)
transcript=$(record_field transcript)
[[ -n $failure_stamp ]] || failure_stamp="unstamped-$(date +%Y%m%d.%H%M%S)"
if [[ -n $transcript && $transcript != /* ]]; then
  transcript="$workspace/$transcript"
fi
transcript_note="$transcript"
[[ -z $transcript ]] && transcript_note="not recorded"
[[ -n $transcript && ! -f $transcript ]] && transcript_note="$transcript (missing)"

diagnosis_dir="$target_dir/diagnosis/$failure_stamp"
mkdir -p "$diagnosis_dir"

codex_model=${CODEX_MODEL:-gpt-5.6-sol}
codex_effort=${CODEX_EFFORT:-xhigh}
claude_model=${CLAUDE_MODEL:-opus}
claude_effort=${CLAUDE_EFFORT:-max}

present() { [[ -e $1 ]] && echo "$1" || echo "$1 (absent)"; }
evidence_index="$diagnosis_dir/evidence-index.md"
cat >"$evidence_index" <<EOF
# Drydock Command Diagnosis Evidence Index

- Target: $target
- Failed command: $failure_command
- Exit code: $failure_code
- Time (UTC): $failure_time
- Stamp: $failure_stamp
- Command transcript: $transcript_note
- Workspace: $workspace

All evidence is read-only. Inspect it directly. Prefer exact file paths and line references.

Primary evidence:

- Command transcript above: console output of the failed command.
- $(present "$workspace/logs/llm.jsonl") — LLM call ledger; per-call prompt, raw, output, and
  stderr files under $workspace/logs/ are named from stamp $failure_stamp.
- $(present "$target_dir/ERRORS.md") — structured failure record.
- $(present "$target_dir/BLOCKERS.md") — declared halt, when present.
- $(present "$target_dir/MANIFEST.md") and $(present "$target_dir/BUILD_COMPASS.md") — build plan.
- $target_dir/blueprint/ — the Blueprint (specification) the command consumed.
- $(present "$build_dir") — the built application at its stopping point.
- $history_path — command ledger; earlier commands for this Target give context.
EOF

base_prompt="$diagnosis_dir/base-prompt.md"
cat >"$base_prompt" <<EOF
You are performing a read-only diagnosis of a failed Drydock command.

Read $evidence_index and inspect the named evidence. Do not edit files and do not run a build,
test, Drydock command, or network operation. Your task is diagnosis, not implementation.

Return concise Markdown using exactly these headings:

## Root Cause
Classify each cause as PRODUCT (the generated application), BLUEPRINT (the user's specification),
ENVIRONMENT (tools, credentials, provider limits, local setup), or DRYDOCK (the Drydock tool
itself). Cite exact paths and lines.

## Evidence
State the observed facts that establish or refute each proposed cause.

## Corrective Action
Give the smallest correction the user can apply: a Blueprint change, an environment fix, the
Drydock command to rerun or resume, or a Drydock defect to report with its evidence. Never
recommend hand-editing generated Target or build files as the fix.

## Rejected Actions
Name tempting but invalid actions.

## Review Verdict
Write exactly one final line: VERDICT: PROVISIONAL, VERDICT: AGREED, VERDICT: REVISE, or
VERDICT: BLOCKED. AGREED is allowed only after reviewing another agent's analysis and finding no
material contradiction.
EOF

run_codex() {
  local prompt=$1 output=$2
  codex exec --ignore-user-config --ignore-rules --ephemeral --sandbox read-only \
    --cd "$workspace" --json --output-last-message "$output" --model "$codex_model" \
    -c "model_reasoning_effort=$codex_effort" - <"$prompt" \
    >"${output%.md}.events.jsonl" 2>"${output%.md}.stderr.log" && [[ -s $output ]]
}

run_claude() {
  local prompt=$1 output=$2
  local add_dirs=()
  [[ -d $build_dir ]] && add_dirs=(--add-dir "$build_dir")
  (
    cd "$workspace"
    claude -p --safe-mode --output-format text --tools "Read,Glob,Grep" --strict-mcp-config \
      "${add_dirs[@]}" --model "$claude_model" --effort "$claude_effort" <"$prompt"
  ) >"$output" 2>"${output%.md}.stderr.log" && [[ -s $output ]]
}

run_agent() {
  local agent=$1 prompt=$2 output=$3
  "run_$agent" "$prompt" "$output" || die "$agent diagnosis failed; see ${output%.md}.stderr.log"
}

echo "diagnose: target=$target stamp=$failure_stamp exit=$failure_code"
echo "diagnose: command: $failure_command"
echo "diagnose: agents=$agents output=$diagnosis_dir"

report="$diagnosis_dir/DIAGNOSIS.md"
if [[ $agents != both ]]; then
  analysis="$diagnosis_dir/$agents.md"
  echo "diagnose: running $agents"
  run_agent "$agents" "$base_prompt" "$analysis"
  model_var="${agents}_model"; effort_var="${agents}_effort"
  {
    echo "# Drydock Command Diagnosis: $target ($failure_stamp)"
    echo
    echo "- Command: $failure_command"
    echo "- Agent: $agents/${!model_var}; effort=${!effort_var}"
    echo
    cat "$analysis"
  } >"$report"
  echo "diagnose: report written to $report"
  exit 0
fi

analyst_0="$diagnosis_dir/analyst-round-0.md"
critic_0="$diagnosis_dir/critic-round-0.md"
echo "diagnose: round 0 codex/$codex_model, claude/$claude_model"
run_agent codex "$base_prompt" "$analyst_0"
run_agent claude "$base_prompt" "$critic_0"

agreed() { grep -qx 'VERDICT: AGREED' "$1" && grep -qx 'VERDICT: AGREED' "$2"; }
review_prompt() {
  local out=$1 other=$2
  cat "$base_prompt" >"$out"
  cat >>"$out" <<EOF

## Other Agent's Analysis

$(cat "$other")

Review it adversarially. Preserve only claims supported by the evidence. Identify every material
disagreement and revise your own diagnosis if the other analysis is better supported.
EOF
}

final_analyst=$analyst_0
final_critic=$critic_0
for round in $(seq 1 "$max_rounds"); do
  echo "diagnose: review round $round/$max_rounds"
  review_prompt "$diagnosis_dir/analyst-round-$round.prompt.md" "$final_critic"
  run_agent codex "$diagnosis_dir/analyst-round-$round.prompt.md" "$diagnosis_dir/analyst-round-$round.md"
  final_analyst="$diagnosis_dir/analyst-round-$round.md"
  review_prompt "$diagnosis_dir/critic-round-$round.prompt.md" "$final_analyst"
  run_agent claude "$diagnosis_dir/critic-round-$round.prompt.md" "$diagnosis_dir/critic-round-$round.md"
  final_critic="$diagnosis_dir/critic-round-$round.md"
  agreed "$final_analyst" "$final_critic" && break
done

status=1
{
  echo "# Drydock Command Diagnosis: $target ($failure_stamp)"
  echo
  echo "- Command: $failure_command"
  echo "- Codex: $codex_model; effort=$codex_effort"
  echo "- Claude: $claude_model; effort=$claude_effort"
  echo "- Maximum review rounds: $max_rounds"
  echo
  echo "## Convergence"
  echo
  if agreed "$final_analyst" "$final_critic"; then
    echo "Both agents reported AGREED after adversarial review."
    status=0
  else
    echo "No verified consensus within the review budget. Read both final analyses; neither is promoted."
  fi
  echo
  echo "## Codex Final Analysis"
  echo
  cat "$final_analyst"
  echo
  echo "## Claude Final Analysis"
  echo
  cat "$final_critic"
} >"$report"

echo "diagnose: report written to $report"
exit "$status"
