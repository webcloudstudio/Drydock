"""Classify a failed criterion from its recorded log: the product refused, or it answered wrongly.

The acceptance harness records each failed criterion's output, the values bound at the failing
line (``--- drydock: values at failure ---``) and the traceback. Two failures look alike as a red
check and are different defects:

- ``refused`` — the criterion required success and the product exited non-zero with a diagnostic
  (``toml-decoder: line 2: unsupported value for key "key"``). The capability the input needs is
  not available in the product as built. When a later story provides it, the criterion is out of
  order.
- ``mismatch`` — any other assertion failure: the product ran and its answer, or the gate, was
  wrong. The capability exists; moving the criterion would only postpone a product defect.

``unknown`` covers a missing or unreadable log. Classification reads only recorded evidence.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from pathlib import Path

from drydock.acceptance_protocol import VALUES_BEGIN, VALUES_END

REFUSED = "refused"
MISMATCH = "mismatch"
UNKNOWN = "unknown"

_VALUE_RE = re.compile(r"^\s+(?P<name>[A-Za-z_]\w*)\s*=\s*(?P<value>.*)$")
#: ``assert code == EXIT_OK`` or ``assert result.returncode == 0`` — the failing line.
_ASSERT_RE = re.compile(
    r"^\s*assert\s+(?P<left>[A-Za-z_][\w.]*)\s*==\s*(?P<right>[A-Za-z_]\w*|-?\d+)\b"
)
_STATUS_NAMES = frozenset({"code", "rc", "returncode", "exit_code", "status", "exit_status"})
_ERROR_NAMES = frozenset({"err", "stderr", "error"})


@dataclass(frozen=True)
class FailureClass:
    kind: str
    #: The product's first diagnostic line when ``refused``; otherwise the failing assertion.
    detail: str = ""


def classify_log(text: str) -> FailureClass:
    """Classify one recorded failure log."""
    values = _values(text)
    line = _failing_assert(text)
    if line is None:
        return FailureClass(UNKNOWN) if not text.strip() else FailureClass(MISMATCH)
    match = _ASSERT_RE.match(line)
    if match is not None:
        left, right = match.group("left"), match.group("right")
        status = _resolve(left, values)
        expected = int(right) if re.fullmatch(r"-?\d+", right) else values.get(right)
        name = left.rsplit(".", 1)[-1]
        if name in _STATUS_NAMES and expected == 0 and isinstance(status, int) and status != 0:
            diagnostic = _diagnostic(text, values, left)
            if diagnostic:
                return FailureClass(REFUSED, diagnostic)
    return FailureClass(MISMATCH, line.strip())


def classify_criterion(target_dir: Path, blueprint: str, check_id: str) -> FailureClass:
    """Classify a criterion's newest recorded failure under ``evidence/repair/``."""
    from drydock.config import blueprint_dir_for
    from drydock.refit_records import BLUEPRINT_ID_FIELD, read_managed
    from drydock.specification_lineage import criterion_id

    path = blueprint_dir_for(target_dir) / blueprint
    try:
        blueprint_id = read_managed(path.read_bytes()).get(BLUEPRINT_ID_FIELD, "")
    except OSError:
        return FailureClass(UNKNOWN)
    names = {f"{re.sub(r'[^A-Za-z0-9_.-]', '_', check_id)}.log"}
    if blueprint_id:
        names.add(f"{criterion_id(blueprint_id, check_id)}.log")
    logs = [
        log for log in (target_dir / "evidence" / "repair").glob("*/*.log") if log.name in names
    ]
    if not logs:
        return FailureClass(UNKNOWN)
    newest = max(logs, key=lambda log: log.stat().st_mtime_ns)
    try:
        return classify_log(newest.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return FailureClass(UNKNOWN)


def _values(text: str) -> dict[str, object]:
    start = text.find(VALUES_BEGIN)
    end = text.find(VALUES_END, start + 1)
    if start < 0 or end < 0:
        return {}
    found: dict[str, object] = {}
    for line in text[start + len(VALUES_BEGIN) : end].splitlines():
        match = _VALUE_RE.match(line)
        if match is None:
            continue
        raw = match.group("value").strip()
        try:
            found[match.group("name")] = ast.literal_eval(raw)
        except (ValueError, SyntaxError):
            found[match.group("name")] = raw
    return found


def _failing_assert(text: str) -> str | None:
    """The source line the traceback's last frame points at, when it is an assertion."""
    lines = text.splitlines()
    for index in range(len(lines) - 1, -1, -1):
        if lines[index].lstrip().startswith("File ") and index + 1 < len(lines):
            candidate = lines[index + 1]
            return candidate if candidate.lstrip().startswith("assert") else None
    return None


def _resolve(expression: str, values: dict[str, object]) -> object:
    head, _, attribute = expression.partition(".")
    value = values.get(head)
    if not attribute:
        return value
    if isinstance(value, str):
        match = re.search(rf"\b{re.escape(attribute)}=(-?\d+)", value)
        return int(match.group(1)) if match else None
    return getattr(value, attribute, None)


def _diagnostic(text: str, values: dict[str, object], left: str) -> str:
    """The product's first non-blank diagnostic line, or ``""`` when it printed none."""
    head = left.partition(".")[0]
    candidates: list[str] = []
    for name, value in values.items():
        if name in _ERROR_NAMES and isinstance(value, str):
            candidates.append(value)
    holder = values.get(head)
    if isinstance(holder, str):
        match = re.search(r"\bstderr=(?P<q>['\"])(?P<body>.*?)(?<!\\)(?P=q)", holder)
        if match:
            candidates.append(
                ast.literal_eval(match.group("q") + match.group("body") + match.group("q"))
            )
    for candidate in candidates:
        for line in candidate.splitlines():
            if line.strip():
                return line.strip()
    return ""
