"""Every frozen regression case carries a valid index; the loader refuses an incomplete one."""

from __future__ import annotations

import json

import pytest

from tests.regression_cases import all_case_dirs, load_case, validate


@pytest.mark.parametrize("case_dir", all_case_dirs(), ids=lambda path: path.name)
def test_every_frozen_case_is_valid(case_dir):
    validate(case_dir)


def _write(root, capability="plan", case="dup", **index):
    case_dir = root / capability / case
    case_dir.mkdir(parents=True)
    body = {
        "id": f"{capability}/{case}",
        "stage": "drydock plan verify",
        "origin": {"kit": "Kit", "run": "r1", "step": 7, "commit": "abc"},
        "contract": "One Blueprint per story.",
        "expected": {"exit": 1},
        **index,
    }
    (case_dir / "case.json").write_text(json.dumps(body), encoding="utf-8")
    return case_dir


def test_load_case_returns_replies_in_order(tmp_path):
    case_dir = _write(tmp_path, replies=["b.txt", "a.txt"])
    (case_dir / "a.txt").write_text("A", encoding="utf-8")
    (case_dir / "b.txt").write_text("B", encoding="utf-8")
    assert load_case("plan", "dup", root=tmp_path).replies() == ["B", "A"]


@pytest.mark.parametrize(
    ("index", "message"),
    [
        ({"id": "plan/other"}, "must be"),
        ({"replies": ["missing.txt"]}, "not found"),
    ],
)
def test_validate_refuses_bad_index(tmp_path, index, message):
    with pytest.raises(ValueError, match=message):
        validate(_write(tmp_path, **index))


def test_validate_refuses_missing_field(tmp_path):
    case_dir = _write(tmp_path)
    body = json.loads((case_dir / "case.json").read_text(encoding="utf-8"))
    del body["contract"]
    (case_dir / "case.json").write_text(json.dumps(body), encoding="utf-8")
    with pytest.raises(ValueError, match="contract"):
        validate(case_dir)
