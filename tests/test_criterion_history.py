"""Criterion evidence separates semantic validity from observed application behavior."""

from uuid import uuid4

import pytest

from drydock import target_git
from drydock.criterion_history import (
    freeze_verification_environment,
    reduce_criteria,
    verification_environment,
)
from drydock.errors import SpecificationError
from drydock.refit_records import append_records, read_records


def test_verification_inputs_skip_legacy_tracked_bytecode(tmp_path):
    sources = tmp_path / "blueprint" / "sources"
    cache_dir = sources / "__pycache__"
    cache_dir.mkdir(parents=True)
    bytecode = cache_dir / "helper.cpython-312.pyc"
    helper = sources / "helper.py"
    hidden_fixture = sources / ".fixture"
    helper.write_text("original\n")
    hidden_fixture.write_text("fixture\n")
    clean_digest = verification_environment(tmp_path)
    bytecode.write_bytes(b"old cache")
    target_git.setup_target(tmp_path)
    target_git.commit_target(tmp_path, "Capture legacy target")
    (tmp_path / ".git" / "info" / "exclude").write_text("__pycache__/\n")
    bytecode.write_bytes(b"regenerated cache")

    assert freeze_verification_environment(tmp_path)
    assert verification_environment(tmp_path) == clean_digest

    helper.write_text("changed\n")
    assert verification_environment(tmp_path) != clean_digest
    commit = freeze_verification_environment(tmp_path)
    assert (
        target_git.committed_bytes(tmp_path, commit, "blueprint/sources/helper.py") == b"changed\n"
    )
    assert (
        target_git.committed_bytes(
            tmp_path, commit, "blueprint/sources/__pycache__/helper.cpython-312.pyc"
        )
        == b"old cache"
    )
    assert bytecode.read_bytes() == b"regenerated cache"
    digest = verification_environment(tmp_path)
    hidden_fixture.write_text("changed fixture\n")
    assert verification_environment(tmp_path) != digest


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


@pytest.mark.parametrize("defect", [None, "missing", "contradiction", "replacement", "environment"])
def test_supersession_preserves_results_and_validates_references(defect):
    common = dict(build_id="copy", run_id="run", execution_environment_sha256="e" * 64)
    prior = event("execution", **common, application_commit="1" * 40, outcome="PASS")
    failure = event("execution", **common, application_commit="2" * 40, outcome="FAIL")
    replacement = event(
        "execution",
        **common,
        application_commit="2" * 40,
        outcome="PASS",
        criterion_id="replacement",
        blueprint_id="ticket",
        revision_sha256="c" * 64,
    )
    retirement = event(
        "supersession",
        build_id="copy",
        publication_operation="publication",
        replacement_criterion_id="replacement",
        replacement_blueprint_id="ticket",
        replacement_revision_sha256="c" * 64,
        replacement_specification_revision=1,
        pair_id="pair",
        rationale="Mutually exclusive same-condition behavior",
        state="SUPERSEDED",
        evidence_refs=[row["event_id"] for row in (prior, failure, replacement)],
    )
    if defect == "missing":
        retirement["evidence_refs"][0] = "missing"
    elif defect == "contradiction":
        failure["outcome"] = "PASS"
    elif defect == "replacement":
        retirement["replacement_specification_revision"] = 2
    elif defect == "environment":
        prior["execution_environment_sha256"] = "f" * 64
    rows = [prior, failure, replacement, retirement]
    if defect:
        with pytest.raises(SpecificationError, match="Supersession"):
            reduce_criteria(rows)
    else:
        history = reduce_criteria(rows)
        assert history.executions == rows[:3]
        assert history.supersessions == [retirement]
        assert reduce_criteria([*rows, retirement]).supersessions == [retirement]
