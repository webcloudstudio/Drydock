"""Conflict eligibility never spends provider credits or reads operator resources."""

import json
from dataclasses import replace
from types import SimpleNamespace

import pytest

from drydock.errors import SpecificationError
from drydock.refit_conflicts import (
    filter_conflicts,
    retired_criteria,
    review_conflicts,
    validate_review,
)
from drydock.refit_governing import GoverningCriterion


def inputs():
    earlier = GoverningCriterion(
        "blue", "a" * 64, "core", 1, "core", "blue", "a" * 40, "blueprint/C.md"
    )
    later = replace(earlier, criterion_id="green", blueprint_id="ticket", revision_sha256="b" * 64)
    registry = SimpleNamespace(
        revisions={},
        request_for_ticket=lambda identity: {"ordinal": 1} if identity == "ticket" else None,
    )
    events, traces = [], []
    for identity, revision, commit, outcome, run in (
        ("blue", "a" * 64, "1" * 40, "PASS", "prior"),
        ("blue", "a" * 64, "2" * 40, "FAIL", "now"),
        ("green", "b" * 64, "2" * 40, "PASS", "now"),
    ):
        event_id = identity + run
        event = dict(
            kind="execution",
            build_id="build",
            run_id=run,
            application_commit=commit,
            criterion_id=identity,
            revision_sha256=revision,
            outcome=outcome,
            event_id=event_id,
            environment_sha256="e" * 64,
            execution_environment_sha256="f" * 64,
            measurement_runs=[event_id],
        )
        events.append(event)
        traces.append({
            **event,
            "run_id": event_id,
            "execution_run_id": run,
            "observations": [
                {"elements": [{"path": "product.py", "symbol": "value"}], "interactions": []}
            ],
        })
    return registry, (earlier, later), events, traces


def pairs_for(data):
    return filter_conflicts(
        *data,
        build_id="build",
        run_id="now",
        commit="2" * 40,
        baseline_commit="1" * 40,
        changes=[
            {
                "path": "product.py",
                "elements": [
                    {
                        "path": "product.py",
                        "symbol": "value",
                        "side": "before",
                        "semantic_sha256": "old",
                    },
                    {
                        "path": "product.py",
                        "symbol": "value",
                        "side": "after",
                        "semantic_sha256": "new",
                    },
                ],
            }
        ],
    )


def answer(pairs, verdict="incompatible"):
    return json.dumps({
        "schema_version": 1,
        "decisions": [
            {
                "pair_id": pair["pair_id"],
                "verdict": verdict,
                "rationale": "Same call requires blue and green.",
                "earlier": {
                    key: pair["earlier"][key] for key in ("criterion_id", "revision_sha256")
                },
                "later": {key: pair["later"][key] for key in ("criterion_id", "revision_sha256")},
                "evidence_refs": pair["evidence_refs"],
            }
            for pair in pairs
        ],
    })


def test_prior_pass_later_pass_and_overlap():
    pairs = pairs_for(inputs())
    assert len(pairs) == 1
    assert pairs[0]["earlier"]["criterion_id"] == "blue"
    assert validate_review(answer(pairs), pairs)[0]["verdict"] == "incompatible"


@pytest.mark.parametrize(
    "case",
    [
        "no-prior",
        "later-fails",
        "changed-revision",
        "environment",
        "different-core",
        "not-later",
        "no-trace",
        "unrelated",
        "wrong-correlation",
    ],
)
def test_ineligible_pair_never_reaches_model(case):
    registry, criteria, events, traces = inputs()
    if case == "no-prior":
        events.pop(0)
    elif case == "later-fails":
        events[-1]["outcome"] = "FAIL"
    elif case == "changed-revision":
        events[0]["revision_sha256"] = "c" * 64
    elif case == "environment":
        events[0]["execution_environment_sha256"] = "0" * 64
    elif case == "different-core":
        criteria = (criteria[0], replace(criteria[1], core_id="other"))
    elif case == "not-later":
        registry.request_for_ticket = lambda identity: None
    elif case == "no-trace":
        traces.clear()
    elif case == "unrelated":
        traces[-1]["observations"][0]["elements"][0]["symbol"] = "unrelated"
    elif case == "wrong-correlation":
        traces[-1]["execution_run_id"] = "other-attempt"
    assert not pairs_for((registry, criteria, events, traces))


@pytest.mark.parametrize(
    "case", ["invented", "revision", "duplicate", "evidence", "blank", "version"]
)
def test_review_validation_rejects_untrusted_decisions(case):
    pairs = pairs_for(inputs())
    payload = json.loads(answer(pairs))
    decision = payload["decisions"][0]
    if case == "invented":
        decision["pair_id"] = "invented"
    elif case == "revision":
        decision["earlier"]["revision_sha256"] = "0" * 64
    elif case == "duplicate":
        payload["decisions"].append(decision)
    elif case == "evidence":
        decision["evidence_refs"] = ["invented"]
    elif case == "blank":
        decision["rationale"] = " "
    elif case == "version":
        payload["schema_version"] = True
    with pytest.raises(SpecificationError, match="Unresolved"):
        validate_review(json.dumps(payload), pairs)


def test_review_recovery_is_bounded_and_uses_text_only_cli(tmp_path):
    pairs = pairs_for(inputs())
    calls = []

    def fake(prompt, **kwargs):
        calls.append((prompt, kwargs))
        return SimpleNamespace(ok=True, text="bad" if len(calls) == 1 else answer(pairs))

    checks = {
        name: SimpleNamespace(code="assert value()", intent_lines=("Product color",))
        for name in ("blue", "green")
    }
    assert (
        review_conflicts(pairs, checks, target=tmp_path, runner=fake, model="configured")[0][
            "verdict"
        ]
        == "incompatible"
    )
    assert len(calls) == 2
    assert calls[0][1]["allow_tools"] is False and calls[0][1]["model"] == "configured"
    calls.clear()
    assert (
        review_conflicts(
            pairs,
            checks,
            target=tmp_path,
            runner=lambda *a, **k: SimpleNamespace(ok=True, text="bad"),
        )
        == []
    )


def test_retirement_requires_adoption_and_survives_replacement_revision():
    event = dict(
        kind="supersession",
        criterion_id="blue",
        replacement_blueprint_id="ticket",
        replacement_specification_revision=2,
    )
    assert retired_criteria([event], {"ticket": 1}) == set()
    assert retired_criteria([event], {"ticket": 2}) == {"blue"}
    assert retired_criteria([event], {"ticket": 3}) == {"blue"}


def test_unchanged_shared_symbol_is_not_a_changed_element():
    data = inputs()
    for trace in data[3]:
        trace["observations"][0]["elements"][0]["symbol"] = "stable"
    assert not pairs_for(data)


def test_deleted_unreachable_element_uses_prior_passing_trace():
    data = inputs()
    data[3][1]["observations"] = []
    assert pairs_for(data)


def test_failed_provider_does_not_retry_or_retire(tmp_path):
    pairs = pairs_for(inputs())
    calls = []

    def failed(*args, **kwargs):
        calls.append(True)
        return SimpleNamespace(ok=False, text="")

    checks = {
        name: SimpleNamespace(code="assert value()", intent_lines=()) for name in ("blue", "green")
    }
    assert review_conflicts(pairs, checks, target=tmp_path, runner=failed) == []
    assert len(calls) == 1
