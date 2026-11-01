"""Criterion evidence separates semantic validity from observed application behavior."""

from uuid import uuid4

import pytest

from drydock.criterion_history import reduce_criteria
from drydock.errors import SpecificationError
from drydock.refit_records import append_records, read_records


def event(kind="verification", **fields):
    return {
        "schema_version": 1,
        "event_id": str(uuid4()),
        "event": "criterion",
        "kind": kind,
        "criterion_id": "criterion",
        "blueprint_id": "blueprint",
        "specification_revision": 1,
        "revision_sha256": "a" * 64,
        "environment_sha256": "b" * 64,
        "recorded_at": "2026-10-31T00:00:00+00:00",
        "status": "VALID",
        **fields,
    }


def test_existing_behavior_is_independent_and_execution_preserves_prior_results(tmp_path):
    path = tmp_path / "criteria.jsonl"
    verified = event()
    observed = event(
        "existing_behavior",
        build_id="build",
        run_id="run",
        application_commit="c" * 40,
        outcome="PASS",
        is_existing_behavior=True,
    )
    failed = event(
        "execution",
        build_id="build",
        run_id="candidate",
        application_commit="d" * 40,
        outcome="FAIL",
    )
    assert append_records(path, [verified, observed, failed]) == 3
    before = path.read_bytes()
    assert append_records(path, [verified, observed, failed]) == 0
    assert path.read_bytes() == before
    state = reduce_criteria(read_records(path))
    assert next(iter(state.verification.values()))["status"] == "VALID"
    assert state.observations == [observed]
    assert state.executions == [failed]


def test_unfixable_revision_never_reactivates_but_semantic_revision_can_verify():
    terminal = event(status="UNFIXABLE")
    with pytest.raises(SpecificationError, match="cannot reactivate"):
        reduce_criteria([terminal, event(environment_sha256="c" * 64)])
    state = reduce_criteria([terminal, event(revision_sha256="d" * 64)])
    assert {row["status"] for row in state.verification.values()} == {"VALID", "UNFIXABLE"}


@pytest.mark.parametrize(
    "fields",
    [
        {"schema_version": 2},
        {"revision_sha256": "bad"},
        {"status": "probably"},
        {"kind": "retire"},
        {"specification_revision": True},
    ],
)
def test_invalid_history_is_refused(fields):
    with pytest.raises(SpecificationError):
        reduce_criteria([event(**fields)])


def test_retry_event_id_cannot_change_evidence():
    row = event()
    with pytest.raises(SpecificationError, match="Conflicting criterion event ID"):
        reduce_criteria([row, {**row, "status": "ERROR"}])
