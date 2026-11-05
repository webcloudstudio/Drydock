"""Successful UAT runs compared by Drydock work, tokens, tool calls, and LLM time.

Backs ``drydock report uat_report``. Reads each kit's ``runs/<run-id>/result.json``, the run's
preserved LLM execution records and raw transcripts, and its Manifest. Writes nothing.

Each LLM execution is counted in one category:

* **Build** — a block's first build attempt (``attempt`` 0).
* **Repair** — a build retry (``attempt`` > 0) or a diagnose pass.
* **Plan** — plan synthesis, continuation batches, conflict challenge, and lineage.
* **Plan Rep** — plan artifact, declaration, and coverage repairs, and ``plan repair``.
* **Other** — analyze, score, refit, and anything else.

Tool calls are normalized across providers: **Shell** (Claude ``Bash``, Codex
``command_execution``), **Edit** (Claude ``Edit``/``Write``/``MultiEdit``/``NotebookEdit``,
Codex ``file_change``), and **Other** (every other tool).
"""

from __future__ import annotations

import csv
import io
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from drydock.llm_usage import normalize_tokens, read_records, scan_activity
from drydock.manifest import DrydockManifest, ManifestError, StoryNode

_CATEGORIES = ("build", "repair", "plan", "plan_repair", "other")
_PLAN_REPAIR_PASSES = ("artifact_repair_pass", "declaration_repair_pass", "coverage_repair_pass")
_CLAUDE_EDIT_TOOLS = frozenset({"Edit", "Write", "MultiEdit", "NotebookEdit"})
_CODEX_TOOL_ITEMS = {
    "command_execution": "shell",
    "file_change": "edit",
    "mcp_tool_call": "other",
    "web_search": "other",
}
_MAX_TRANSCRIPT_BYTES = 64 * 1024 * 1024


@dataclass(frozen=True)
class UatRunRow:
    project: str
    run_id: str
    model: str
    stories: int | None
    calls: Mapping[str, int]
    fresh_input_tokens: int
    cache_read_tokens: int
    output_tokens: int
    shell_calls: int
    edit_calls: int
    other_tool_calls: int
    llm_elapsed_ms: int
    wall_ms: int | None = None
    acceptance_passed: int | None = None
    acceptance_failed: int | None = None
    acceptance_unverified: int | None = None
    release_verdict: str = ""
    cost_usd: float | None = None
    cache_write_tokens: int | None = None
    resumed: bool = False
    grader_passed: int | None = None
    grader_failed: int | None = None
    project_tests_passed: int | None = None
    project_tests_skipped: int | None = None

    @property
    def date(self) -> str:
        stamp = self.run_id.partition(".")[0]
        if len(stamp) == 8 and stamp.isdigit():
            return f"{stamp[:4]}-{stamp[4:6]}-{stamp[6:]}"
        return stamp

    @property
    def total_calls(self) -> int:
        return sum(self.calls.values())

    @property
    def total_tokens(self) -> int:
        return self.fresh_input_tokens + self.cache_read_tokens + self.output_tokens


def _read_json(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _int(value: Any) -> int:
    if isinstance(value, bool):
        return 0
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().isdigit():
        return int(value)
    return 0


def categorize(record: Mapping[str, Any]) -> str:
    """Return the report category of one LLM execution record."""
    job = _mapping(record.get("job"))
    command = str(job.get("command_name") or "")
    parameters = _mapping(job.get("parameters"))
    if command == "build":
        return "repair" if _int(parameters.get("attempt")) else "build"
    if command == "diagnose":
        return "repair"
    if command == "plan repair":
        return "plan_repair"
    if command == "plan":
        if any(_int(parameters.get(key)) for key in _PLAN_REPAIR_PASSES):
            return "plan_repair"
        return "plan"
    if command == "lineage_attribute":
        return "plan"
    return "other"


def _raw_transcript(record: Mapping[str, Any], run_dir: Path) -> Path | None:
    raw = _mapping(record.get("artifacts")).get("raw")
    if not isinstance(raw, str) or not raw:
        return None
    recorded = Path(raw)
    if recorded.is_file():
        return recorded
    # A kit moved after the run keeps the transcript beside the run's own workspace logs.
    relocated = run_dir / "workspace" / "logs" / recorded.name
    return relocated if relocated.is_file() else None


def tool_calls(path: Path, provider: str) -> dict[str, int]:
    """Count one raw transcript's tool calls as ``shell``, ``edit``, and ``other``."""
    counts = {"shell": 0, "edit": 0, "other": 0}
    try:
        if path.stat().st_size > _MAX_TRANSCRIPT_BYTES:
            return counts
    except OSError:
        return counts
    if provider.lower() == "gemini":
        counts["other"] = scan_activity(path, provider).tool_calls
        return counts
    try:
        with path.open("r", encoding="utf-8", errors="replace") as stream:
            for line in stream:
                try:
                    event = json.loads(line)
                except (json.JSONDecodeError, TypeError):
                    continue
                if not isinstance(event, dict):
                    continue
                if event.get("type") == "item.completed":
                    kind = _CODEX_TOOL_ITEMS.get(str(_mapping(event.get("item")).get("type")))
                    if kind:
                        counts[kind] += 1
                elif event.get("type") == "assistant":
                    content = _mapping(event.get("message")).get("content")
                    for block in content if isinstance(content, list) else ():
                        if not isinstance(block, Mapping) or block.get("type") != "tool_use":
                            continue
                        name = str(block.get("name") or "")
                        if name == "Bash":
                            counts["shell"] += 1
                        elif name in _CLAUDE_EDIT_TOOLS:
                            counts["edit"] += 1
                        else:
                            counts["other"] += 1
    except OSError:
        pass
    return counts


def _stories(run_dir: Path) -> int | None:
    for manifest in sorted((run_dir / "workspace" / "targets").glob("*/MANIFEST.md")):
        try:
            parsed = DrydockManifest.load(manifest, compatibility=True)
        except ManifestError:
            return None
        return sum(isinstance(block, StoryNode) for block in parsed.blocks)
    return None


def _records(run_dir: Path) -> list[dict[str, Any]]:
    for candidate in (
        run_dir / "evidence" / "llm.jsonl",
        run_dir / "workspace" / "logs" / "llm.jsonl",
    ):
        if candidate.is_file():
            return read_records(candidate)[0]
    return []


def _run_row(run_dir: Path, result: Mapping[str, Any]) -> UatRunRow:
    calls = dict.fromkeys(_CATEGORIES, 0)
    fresh = cache_read = output = llm_ms = 0
    tools = {"shell": 0, "edit": 0, "other": 0}
    records = _records(run_dir)
    costs = []
    cache_writes = []
    for record in records:
        calls[categorize(record)] += 1
        job = _mapping(record.get("job"))
        stats = _mapping(_mapping(record.get("result")).get("stats"))
        provider = str(job.get("llm") or "")
        costs.append(stats.get("cost_usd"))
        cache_writes.append(stats.get("cache_creation_input_tokens"))
        total_input, cached, out = normalize_tokens(provider, stats)
        fresh += max(total_input - cached, 0)
        cache_read += cached
        output += out
        llm_ms += _int(stats.get("elapsed_ms"))
        raw = _raw_transcript(record, run_dir)
        if raw is not None:
            for kind, count in tool_calls(raw, provider).items():
                tools[kind] += count
    logs = run_dir / "evidence" / "commands"

    def log_text(pattern: str) -> str:
        return "\n".join(
            p.read_text(encoding="utf-8", errors="replace") for p in logs.glob(pattern)
        )

    grader = re.search(r"(\d+) passed, (\d+) failed \(of \d+\)", log_text("*-test.stdout.log"))
    tests = re.search(
        r"st-002[^\n]*?(\d+) passed(?:, (\d+) skipped)?", log_text("*-score-release.stdout.log")
    )
    return UatRunRow(
        project=run_dir.parent.parent.name,
        run_id=str(result.get("run_id") or run_dir.name),
        model=str(_mapping(result.get("environment")).get("model") or "unknown"),
        stories=_stories(run_dir),
        calls=calls,
        fresh_input_tokens=fresh,
        cache_read_tokens=cache_read,
        output_tokens=output,
        shell_calls=tools["shell"],
        edit_calls=tools["edit"],
        other_tool_calls=tools["other"],
        llm_elapsed_ms=llm_ms,
        wall_ms=result.get("elapsed_ms") if isinstance(result.get("elapsed_ms"), int) else None,
        acceptance_passed=_mapping(result.get("assertions")).get("passed"),
        acceptance_failed=_mapping(result.get("assertions")).get("failed"),
        acceptance_unverified=_mapping(result.get("assertions")).get("unverified"),
        release_verdict=str(result.get("release_verdict") or ""),
        cost_usd=sum(costs) if costs and all(isinstance(c, (int, float)) for c in costs) else None,
        cache_write_tokens=sum(cache_writes)
        if cache_writes and all(isinstance(c, int) for c in cache_writes)
        else None,
        resumed=bool(result.get("resumed_from")),
        grader_passed=int(grader.group(1)) if grader else None,
        grader_failed=int(grader.group(2)) if grader else None,
        project_tests_passed=int(tests.group(1)) if tests else None,
        project_tests_skipped=int(tests.group(2) or 0) if tests else None,
    )


def successful_runs(uat_root: Path) -> list[UatRunRow]:
    """Return every passed run under ``uat_root``, newest first."""
    rows: list[UatRunRow] = []
    for result_path in uat_root.glob("*/runs/*/result.json"):
        if any(
            p.is_symlink()
            for p in (
                result_path,
                result_path.parent,
                result_path.parent.parent,
                result_path.parent.parent.parent,
            )
        ):
            continue
        result = _read_json(result_path)
        if result.get("status") == "passed":
            rows.append(_run_row(result_path.parent, result))
    rows.sort(key=lambda row: (row.project.casefold(), row.date, row.run_id))
    return rows


def render_uat_summary(uat_root: Path, *, now: datetime | None = None) -> list[str]:
    """List kits with a Claude/Codex pass in the preceding 30 days; read results only.

    Completion time governs the window, falling back to the UTC run id for older receipts.
    A later failure does not erase a qualifying pass. Unknown providers and dates are skipped.
    """
    end = now or datetime.now(UTC)
    start = end - timedelta(days=30)
    kits = sorted(path for path in uat_root.iterdir() if path.is_dir())
    width = max(20, *(len(kit.name) for kit in kits)) if kits else 20
    lines = ["# 30 Day UAT Summary Report", f"# {'':<{width}}  Claude  Codex"]
    for kit in kits:
        passed: set[str] = set()
        for result_path in (kit / "runs").glob("*/result.json"):
            result = _read_json(result_path)
            if result.get("status") != "passed":
                continue
            environment = _mapping(result.get("environment"))
            provider = str(environment.get("provider") or "").lower()
            if provider not in {"claude", "codex"}:
                continue
            try:
                finished = environment.get("finished_at")
                stamp = (
                    datetime.fromisoformat(str(finished).replace("Z", "+00:00"))
                    if finished
                    else datetime.strptime(
                        str(result.get("run_id") or result_path.parent.name), "%Y%m%d.%H%M%S"
                    ).replace(tzinfo=UTC)
                )
                if stamp.tzinfo is None:
                    stamp = stamp.replace(tzinfo=UTC)
            except ValueError:
                continue
            if start <= stamp <= end:
                passed.add(provider)
        claude = "Y" if "claude" in passed else ""
        codex = "Y" if "codex" in passed else ""
        lines.append(f"# {kit.name:<{width}}  {claude:<6}  {codex}".rstrip())
    return lines


def _tokens(value: int) -> str:
    if value >= 1_000_000:
        return f"{value / 1_000_000:.1f}M"
    if value >= 1_000:
        return f"{value / 1_000:.0f}K"
    return str(value)


def _minutes(milliseconds: int) -> str:
    return f"{milliseconds / 60_000:.0f}"


def _table(title: str, headers: tuple[str, ...], values: list[tuple[str, ...]]) -> list[str]:
    widths = [
        max(len(headers[i]), *(len(value[i]) for value in values)) for i in range(len(headers))
    ]

    def render(row: tuple[str, ...]) -> str:
        return "  ".join(
            value.ljust(widths[i]) if i < 3 else value.rjust(widths[i])
            for i, value in enumerate(row)
        ).rstrip()

    return ["", title, render(headers), *(render(value) for value in values)]


def render_uat_report(rows: list[UatRunRow]) -> list[str]:
    """Render one CSV record per passed run; unknown evidence is an empty field."""
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow((
        "Project",
        "Date",
        "Run ID",
        "Model",
        "Stories",
        "Build calls",
        "Repair calls",
        "Plan calls",
        "Plan repair calls",
        "Other calls",
        "Total calls",
        "Fresh input tokens*",
        "Cache read tokens*",
        "Cache write tokens*",
        "Output tokens*",
        "Total tokens*",
        "Shell calls*",
        "Edit calls*",
        "Other tool calls*",
        "LLM minutes",
        "Run minutes*",
        "Resumed",
        "Acceptance passed",
        "Acceptance failed",
        "Acceptance unverified",
        "Release verdict",
        "Grader passed",
        "Grader failed",
        "Project tests passed*",
        "Project tests skipped*",
        "Recorded cost USD*",
    ))
    for row in sorted(rows, key=lambda r: (r.project.casefold(), r.date, r.run_id)):
        writer.writerow((
            row.project,
            row.date,
            row.run_id,
            row.model,
            row.stories,
            *(row.calls[c] for c in _CATEGORIES),
            row.total_calls,
            row.fresh_input_tokens,
            row.cache_read_tokens,
            row.cache_write_tokens,
            row.output_tokens,
            row.total_tokens,
            row.shell_calls,
            row.edit_calls,
            row.other_tool_calls,
            f"{row.llm_elapsed_ms / 60000:.2f}",
            f"{row.wall_ms / 60000:.2f}" if row.wall_ms is not None else None,
            "yes" if row.resumed else "no",
            row.acceptance_passed,
            row.acceptance_failed,
            row.acceptance_unverified,
            row.release_verdict,
            row.grader_passed,
            row.grader_failed,
            row.project_tests_passed,
            row.project_tests_skipped,
            f"{row.cost_usd:.6f}" if row.cost_usd is not None else None,
        ))
    return output.getvalue().splitlines()
