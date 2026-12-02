"""Process-wide time accounting for one command: agent calls versus acceptance check runs."""

from __future__ import annotations

import time
from contextlib import contextmanager

_STATS = {
    "llm_ms": 0,
    "llm_calls": 0,
    "check_ms": 0,
    "check_runs": 0,
    "checks_run": 0,
    "checks_reused": 0,
}


def reset() -> None:
    for key in _STATS:
        _STATS[key] = 0


def add(**values: int) -> None:
    for key, value in values.items():
        _STATS[key] += value


def snapshot() -> dict[str, int]:
    return dict(_STATS)


@contextmanager
def timed_checks(count: int):
    """Account one acceptance run of ``count`` criteria."""
    started = time.monotonic()
    try:
        yield
    finally:
        add(
            check_ms=int((time.monotonic() - started) * 1000),
            check_runs=1,
            checks_run=count,
        )


def _clock(ms: int) -> str:
    seconds = round(ms / 1000)
    return f"{seconds // 60}m{seconds % 60:02d}s" if seconds >= 60 else f"{seconds}s"


def summary(total_seconds: float) -> str:
    """One line splitting wall time into agent work, check runs and everything else."""
    stats = _STATS
    other = max(0, int(total_seconds * 1000) - stats["llm_ms"] - stats["check_ms"])
    reused = f", {stats['checks_reused']} reused" if stats["checks_reused"] else ""
    return (
        f"time: agent {_clock(stats['llm_ms'])} ({stats['llm_calls']} calls) · "
        f"checks {_clock(stats['check_ms'])} ({stats['check_runs']} runs, "
        f"{stats['checks_run']} checks{reused}) · other {_clock(other)}"
    )
