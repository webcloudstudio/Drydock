"""Operator-facing headings and the compact failure handoff shared by Build and Diagnose."""

from __future__ import annotations

import shlex
from collections.abc import Sequence
from pathlib import Path

RUN_FAILED = "Run Failed - Next Steps"
RUN_DIAGNOSIS = "Run Diagnosis"
REPAIR = "Code/Blueprint Repair"
EMPTY_SELECTION = "Required acceptance check selected zero cases"


def diagnosis_command(target: str, workspace: Path) -> str:
    return (
        f"DRYDOCK_WORKSPACE={shlex.quote(str(workspace.resolve()))} "
        f"{shlex.join(['drydock', 'diagnose', target, '--no-apply'])}"
    )


def failure_handoff(
    target: str, failures: Sequence[str], command: str, *, details: Sequence[str] = ()
) -> str:
    return "\n".join([
        RUN_FAILED,
        f"  Target   {target}",
        *(f"  Failed   {failure}" for failure in failures),
        *details,
        f"  Next     {command}",
    ])
