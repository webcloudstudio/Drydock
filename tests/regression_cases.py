"""Loader for frozen regression cases under tests/fixtures/regressions/ (see its README.md)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent / "fixtures" / "regressions"
REQUIRED = ("id", "stage", "origin", "contract", "expected")


@dataclass(frozen=True)
class RegressionCase:
    dir: Path
    index: dict

    def replies(self) -> list[str]:
        """Return the recorded model replies in call order, for a fake runner."""
        return [
            (self.dir / name).read_text(encoding="utf-8") for name in self.index.get("replies", [])
        ]


def validate(case_dir: Path) -> dict:
    """Load a case index and refuse one missing a required field or a named reply file."""
    index = json.loads((case_dir / "case.json").read_text(encoding="utf-8"))
    missing = [field for field in REQUIRED if field not in index]
    if missing:
        raise ValueError(f"{case_dir}: case.json missing {', '.join(missing)}")
    expected_id = f"{case_dir.parent.name}/{case_dir.name}"
    if index["id"] != expected_id:
        raise ValueError(f"{case_dir}: id {index['id']!r} must be {expected_id!r}")
    absent = [name for name in index.get("replies", []) if not (case_dir / name).is_file()]
    if absent:
        raise ValueError(f"{case_dir}: reply files not found: {', '.join(absent)}")
    return index


def load_case(capability: str, case: str, root: Path = ROOT) -> RegressionCase:
    case_dir = root / capability / case
    return RegressionCase(case_dir, validate(case_dir))


def all_case_dirs(root: Path = ROOT) -> list[Path]:
    return sorted(path.parent for path in root.glob("*/*/case.json"))
