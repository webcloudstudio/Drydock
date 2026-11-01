"""Pinned governing requirements in real temporary Target Git histories."""

from dataclasses import replace

import pytest
from test_refit_records import GOOD_AC, git, make_target, sync, verified

from drydock.errors import SpecificationError
from drydock.refit_governing import governing_versions, load_governing, select_governing
from drydock.refit_ticket import intake_ticket
from drydock.specification_lineage import Registry


def test_future_ticket_excluded_prior_ticket_retained_and_local_ids_do_not_collide(tmp_path):
    target = make_target(tmp_path)
    core = target / "blueprint/SCREEN-HOME.md"
    core.write_text("# Home\n" + GOOD_AC)
    sync(target)
    first = intake_ticket(target, "SCREEN-HOME", "First\n" + GOOD_AC, env=verified())
    second = intake_ticket(target, "SCREEN-HOME", "Second\n" + GOOD_AC, env=verified())
    future = intake_ticket(target, "SCREEN-HOME", "Future\n" + GOOD_AC, env=verified())
    registry = Registry.load(target)
    applied = {first.core_id: 1, first.ticket_id: 1}
    selected = {second.ticket_id: 1}
    governing = select_governing(registry, applied=applied, selected=selected)
    assert {item.blueprint_id for item in governing} == {*applied, second.ticket_id}
    assert future.ticket_id not in governing_versions(registry, applied=applied, selected=selected)
    assert len({item.criterion_id for item in governing}) == 3
    assert {item.local_id for item in governing} == {"T-1"}
    assert len(load_governing(target, registry, governing)) == 3


def test_pinned_core_uses_historical_committed_proof_after_revision_and_deletion(tmp_path):
    target = make_target(tmp_path)
    core = target / "blueprint/SCREEN-HOME.md"
    core.write_text("# Home\n" + GOOD_AC)
    sync(target)
    registry = Registry.load(target)
    identity = registry.id_at_path("blueprint/SCREEN-HOME.md")
    core.write_text(core.read_text().replace("f() == 1", "f() == 2"))
    sync(target)
    registry = Registry.load(target)
    assert registry.latest(identity)["revision"] == 2
    historical = select_governing(registry, applied={identity: 1}, selected={})
    current = select_governing(registry, applied={identity: 1}, selected={identity: 2})
    assert historical[0].criterion_id == current[0].criterion_id
    assert historical[0].revision_sha256 != current[0].revision_sha256
    core.unlink()
    git(target, "add", "-A")
    git(target, "commit", "-qm", "Remove active source")
    assert "f() == 1" in next(iter(load_governing(target, registry, historical).values())).code
    assert "f() == 2" in next(iter(load_governing(target, registry, current).values())).code


def test_proposed_or_wrong_revision_ticket_cannot_enter_selection(tmp_path):
    target = make_target(tmp_path)
    proposed = intake_ticket(target, "SCREEN-HOME", "No acceptance", env=verified())
    registry = Registry.load(target)
    with pytest.raises(SpecificationError, match="not READY_TO_BUILD"):
        select_governing(registry, applied={}, selected={proposed.ticket_id: 1})
    with pytest.raises(SpecificationError, match="Expected one committed revision"):
        select_governing(registry, applied={}, selected={proposed.core_id: 999})


def test_recorded_criterion_digest_is_validated_against_committed_blob(tmp_path):
    target = make_target(tmp_path)
    ticket = intake_ticket(target, "SCREEN-HOME", GOOD_AC, env=verified())
    registry = Registry.load(target)
    criteria = select_governing(registry, applied={}, selected={ticket.ticket_id: 1})
    corrupted = (replace(criteria[0], revision_sha256="0" * 64),)
    with pytest.raises(SpecificationError, match="criterion digest mismatch"):
        load_governing(target, registry, corrupted)


def test_readiness_reuses_revision_verification_and_reverifies_changed_intent(tmp_path):
    from drydock.refit_records import CRITERIA_FILE, read_records
    from drydock.refit_ticket import refresh_readiness
    from drydock.refit_transaction import RefitEnv, target_lock

    target = make_target(tmp_path)
    calls = []
    env = RefitEnv(verifier=lambda check, root: calls.append(check.intent) or "VALID")
    ticket = intake_ticket(target, "SCREEN-HOME", GOOD_AC, env=env)
    assert len(calls) == 1
    with target_lock(target):
        refresh_readiness(target, env)
    assert len(calls) == 1
    ticket.path.write_text(ticket.path.read_text().replace("Intent: x", "Intent: Revised intent"))
    sync(target)
    with target_lock(target):
        refresh_readiness(target, env)
    assert len(calls) == 2
    history = read_records(target / "refit" / CRITERIA_FILE)
    assert len(history) == 2
    assert history[0]["criterion_id"] == history[1]["criterion_id"]
    assert history[0]["revision_sha256"] != history[1]["revision_sha256"]


def test_verification_reuse_is_invalidated_by_fixture_content(tmp_path):
    from drydock.refit_ticket import refresh_readiness
    from drydock.refit_transaction import RefitEnv, target_lock

    target = make_target(tmp_path)
    calls = []
    env = RefitEnv(verifier=lambda check, root: calls.append(check.intent) or "VALID")
    intake_ticket(target, "SCREEN-HOME", GOOD_AC, env=env)
    fixture = target / "blueprint/sources/example.txt"
    fixture.parent.mkdir()
    fixture.write_text("new fixture content")
    with target_lock(target):
        refresh_readiness(target, env)
    assert len(calls) == 2
