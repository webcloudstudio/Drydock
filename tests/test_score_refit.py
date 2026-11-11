"""Scoring uses the published requirements of each application copy, with real checks."""

from test_refit_build import color_runner, color_setup, green_ticket
from test_refit_records import git, verified

from drydock.build_run import build_target
from drydock.refit_build import passing_states
from drydock.refit_integration import integrate_tickets
from drydock.refit_ticket import intake_ticket
from drydock.score import preview_checks, verify_acs


def test_score_adopted_supersession_pinned_sources_scope_and_lagging_copy(tmp_path, monkeypatch):
    target, app = color_setup(tmp_path)
    monkeypatch.setattr("drydock.score.get_build_dir", lambda *a: app)
    before = verify_acs("Demo", target)
    assert before.exit_code() == 0 and len(before.verdicts) == 1
    old_id = before.verdicts[0].criterion_id

    # Keep a separately published blue copy before the replacement is adopted.
    clone = tmp_path / "lagging"
    git(tmp_path, "clone", "-q", str(app), str(clone))
    assert (
        build_target(
            "Demo", target, build_dir=clone, runner=color_runner("blue"), repair_attempts=0
        ).exit_code()
        == 0
    )
    ticket = green_ticket(target)
    assert (
        build_target(
            "Demo", target, build_dir=app, runner=color_runner("green"), repair_attempts=0
        ).exit_code()
        == 0
    )
    after = verify_acs("Demo", target)
    assert after.exit_code() == 0 and len(after.verdicts) == 1
    assert after.verdicts[0].criterion_id != old_id
    preview, _ = preview_checks(target)
    assert [c.check_id for c in preview] == [v.criterion_id for v in after.verdicts]
    scoped = verify_acs("Demo", target, step_id=after.verdicts[0].story)
    assert scoped.verdicts == after.verdicts
    assert not scoped.wrote_soundings

    # Both checks have the same local label; the lagging copy still owes its own blue check.
    monkeypatch.setattr("drydock.score.get_build_dir", lambda *a: clone)
    lagging = verify_acs("Demo", target)
    assert lagging.exit_code() == 0
    assert [v.criterion_id for v in lagging.verdicts] == [old_id]
    monkeypatch.setattr("drydock.score.get_build_dir", lambda *a: app)

    # An unbuilt ticket and an unregistered source edit cannot rewrite the published exam.
    intake_ticket(
        target,
        "SERVICE",
        "Future\n=== AC future ===\nIntent: Future\nassert False\n=== END AC future ===\n",
        env=verified(),
    )
    path = target / "blueprint/SERVICE.md"
    saved = path.read_text()
    path.write_text(saved.replace('== "blue"', '== "wrong"'))
    assert verify_acs("Demo", target).verdicts == after.verdicts
    path.write_text(saved)
    integrate_tickets(target, "SERVICE", [ticket.ticket_id])
    assert verify_acs("Demo", target).verdicts == after.verdicts
    assert len(passing_states(target)) == 2


def test_score_refuses_unpublished_or_ambiguous_copy_state(tmp_path, monkeypatch):
    import pytest
    from test_score import _REAL_PROOF, _target

    from drydock.errors import SpecificationError

    target, app = _target(tmp_path, proof=_REAL_PROOF)
    state = {"workspace": str(app), "last_passing_commit": None}
    monkeypatch.setattr("drydock.refit_build.passing_states", lambda _: [state])
    with pytest.raises(SpecificationError, match="no published passing baseline"):
        verify_acs("Demo", target)
    with pytest.raises(SpecificationError, match="no published passing baseline"):
        preview_checks(target)
    monkeypatch.setattr("drydock.refit_build.passing_states", lambda _: [state, state])
    with pytest.raises(SpecificationError, match="Ambiguous passing state"):
        verify_acs("Demo", target)
