#!/usr/bin/env python3
"""Attempt ledger for helpers/uat_repair_loop.sh.

Reads a UAT run's ``result.json`` and records what failed, where, and whether the loop is
making progress, so the shell driver decides from structured evidence instead of console text.

  record     LEDGER KIT ITERATION [SINCE]      observe the newest run (written after SINCE), print shell assignments
  step-check LEDGER KIT RUN STEP ITERATION     judge a ``--from-step``/``--to-step`` resume
  repair     LEDGER ITERATION ATTEMPT VERDICT COMMITS   record one repair session
  note       LEDGER ITERATION KEY VALUE        attach a fact to the iteration's last entry
  render     LEDGER                            print the ledger as Markdown for a repair prompt
"""

from __future__ import annotations

import json
import re
import shlex
import sys
from pathlib import Path

from drydock.uat import STAGES, stage_for_label

#: Rank of a run that completed every stage but did not pass; above any errored stage.
VERDICT_RANK = len(STAGES)


def normalize(text: str) -> str:
    """Reduce an error to a signature stable across runs: no paths, numbers or run ids."""
    text = re.sub(r"\S*/\S+", "<path>", text)
    text = re.sub(r"\d+(\.\d+)?", "N", text)
    return re.sub(r"\s+", " ", text).strip()[:160]


def newest_run(kit: Path, since: Path | None = None) -> Path | None:
    """The run whose result.json changed last; with ``since``, only one written after it."""
    floor = since.stat().st_mtime if since is not None else float("-inf")
    runs = [
        path
        for path in (kit / "runs").glob("*/result.json")
        if path.is_file() and path.stat().st_mtime > floor
    ]
    return max(runs, key=lambda path: path.stat().st_mtime).parent if runs else None


def observe(case_root: Path) -> dict:
    """Summarize one run: verdict, failing step and stage, signature, and progress rank."""
    result = json.loads((case_root / "result.json").read_text(encoding="utf-8"))
    commands = result.get("commands") or []
    error = (result.get("error") or "").strip()
    entry = {
        "run_id": case_root.name,
        "passed": result.get("status") == "passed",
        "step": 0,
        "label": "",
        "stage": "",
        "error": error[:400],
    }
    if error and commands:
        label = commands[-1].get("label") or f"step-{len(commands):02d}"
        # An unattributable label (a kit's own step) belongs to the stage that ran before it.
        stages = [stage_for_label(command.get("label") or "", default="") for command in commands]
        stage = next((name for name in reversed(stages) if name), "init")
        in_stage = stages.count(stage)
        entry.update(step=len(commands), label=label, stage=stage)
        entry["signature"] = f"{stage}:{normalize(label)} | {normalize(error)}"
        entry["rank"] = [STAGES.index(stage), in_stage]
    else:
        assertions = result.get("assertions") or {}
        entry["stage"] = "verdict"
        entry["signature"] = (
            f"verdict:{result.get('observed_verdict', '')} failed={assertions.get('failed', 0)}"
        )
        entry["rank"] = [VERDICT_RANK, int(assertions.get("passed", 0))]
    return entry


def load(ledger: Path) -> list[dict]:
    return json.loads(ledger.read_text(encoding="utf-8")) if ledger.is_file() else []


def save(ledger: Path, entries: list[dict]) -> None:
    ledger.write_text(json.dumps(entries, indent=2) + "\n", encoding="utf-8")
    ledger.with_suffix(".md").write_text(render(entries), encoding="utf-8")


def classify(prior: list[dict], entry: dict) -> tuple[str, int]:
    """Compare a fresh run with earlier fresh runs: outcome and runs since the best improved."""
    runs = [item for item in prior if item["kind"] == "run"]
    if not runs:
        return "first", 0
    best_index = max(range(len(runs)), key=lambda index: (runs[index]["rank"], -index))
    best = runs[best_index]
    stall = len(runs) - best_index
    if entry["signature"] == runs[-1]["signature"]:
        return "same", stall
    if entry["rank"][0] < best["rank"][0]:
        return "regressed", stall
    if entry["rank"] > best["rank"]:
        return "improved", 0
    return "stalled", stall


def emit(**values: object) -> None:
    for key, value in values.items():
        print(f"{key}={shlex.quote(str(value))}")


def cmd_record(ledger: Path, kit: Path, iteration: int, since: Path | None = None) -> int:
    case_root = newest_run(kit, since)
    if case_root is None:
        emit(observed=0)
        return 0
    entries = load(ledger)
    entry = {"iteration": iteration, "kind": "run", **observe(case_root)}
    outcome, stall = classify(entries, entry)
    entry["outcome"] = outcome
    entries.append(entry)
    save(ledger, entries)
    emit(
        observed=1,
        passed=int(entry["passed"]),
        run_id=entry["run_id"],
        step=entry["step"],
        stage=entry["stage"],
        outcome=outcome,
        stall=stall,
        signature=entry["signature"],
    )
    return 0


def cmd_step_check(ledger: Path, kit: Path, run_id: str, step: int, iteration: int) -> int:
    case_root = kit / "runs" / run_id
    entries = load(ledger)
    entry = {"iteration": iteration, "kind": "step", "run_id": run_id, "checked_step": step}
    if not (case_root / "result.json").is_file():
        entry.update(step_ok=False, signature="no result.json after resume", rank=[0, 0])
    else:
        observed = observe(case_root)
        result = json.loads((case_root / "result.json").read_text(encoding="utf-8"))
        commands = result.get("commands") or []
        if result.get("stopped_at_step") == step and len(commands) >= step:
            # A bounded replay never reaches the verdict, so its ``error`` names the stages it
            # skipped. The replayed step's own exit status is the check.
            step_ok = commands[step - 1].get("returncode") == 0
        else:
            step_ok = len(commands) >= step and not observed["error"]
        entry.update(observed, step_ok=step_ok)
        if entry["step_ok"]:
            label = commands[step - 1].get("label") or ""
            entry.update(stage=stage_for_label(label, default=""), signature="")
    entries.append(entry)
    save(ledger, entries)
    emit(step_ok=int(entry["step_ok"]), signature=entry["signature"])
    return 0


def cmd_repair(ledger: Path, iteration: int, attempt: int, verdict: str, commits: str) -> int:
    entries = load(ledger)
    entries.append({
        "iteration": iteration,
        "kind": "repair",
        "attempt": attempt,
        "verdict": verdict.strip() or "none",
        "commits": " ".join(commits.split()),
    })
    save(ledger, entries)
    return 0


def cmd_note(ledger: Path, iteration: int, key: str, value: str) -> int:
    entries = load(ledger)
    for entry in reversed(entries):
        if entry["iteration"] == iteration:
            entry[key] = value.strip()
            break
    else:
        entries.append({"iteration": iteration, "kind": "note", key: value})
    save(ledger, entries)
    return 0


def render(entries: list[dict]) -> str:
    lines = [
        "| Iter | Kind | Run | Step | Stage | Outcome | Commits | Verdict | Signature |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for entry in entries:
        kind = entry["kind"]
        outcome = entry.get("outcome", "")
        if kind == "step":
            outcome = "step passed" if entry.get("step_ok") else "step failed"
        if kind == "repair":
            outcome = f"attempt {entry['attempt']}"
        cells = [
            entry["iteration"],
            kind,
            entry.get("run_id", ""),
            entry.get("checked_step") or entry.get("step") or "",
            entry.get("stage", ""),
            outcome,
            entry.get("commits", ""),
            entry.get("verdict", ""),
            str(entry.get("signature", "")).replace("|", "/"),
        ]
        lines.append("| " + " | ".join(str(cell) for cell in cells) + " |")
    return "\n".join(lines) + "\n"


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__, file=sys.stderr)
        return 2
    verb, ledger, rest = argv[0], Path(argv[1]), argv[2:]
    if verb == "record" and len(rest) in (2, 3):
        since = Path(rest[2]) if len(rest) == 3 else None
        return cmd_record(ledger, Path(rest[0]), int(rest[1]), since)
    if verb == "step-check" and len(rest) == 4:
        return cmd_step_check(ledger, Path(rest[0]), rest[1], int(rest[2]), int(rest[3]))
    if verb == "repair" and len(rest) == 4:
        return cmd_repair(ledger, int(rest[0]), int(rest[1]), rest[2], rest[3])
    if verb == "note" and len(rest) == 3:
        return cmd_note(ledger, int(rest[0]), rest[1], rest[2])
    if verb == "render" and not rest:
        sys.stdout.write(render(load(ledger)))
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
