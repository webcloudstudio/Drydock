"""Stage 5 source integration and exact equivalence in private temporary Targets."""

import pytest
from test_refit_records import GOOD_AC, git, make_target, sync, verified
from test_refit_recovery import PHASES, SimulatedCrash, crash_at

from drydock.errors import SpecificationError
from drydock.refit import refit_target, version_preflight
from drydock.refit_governing import equivalent_versions, load_governing, select_governing
from drydock.refit_integration import integrate_tickets
from drydock.refit_records import authored_sha256, read_records
from drydock.refit_ticket import intake_ticket
from drydock.refit_transaction import recover_operations, target_lock
from drydock.specification_lineage import Registry


def prepared(tmp_path):
    target = make_target(tmp_path)
    (target / "blueprint/SCREEN-HOME.md").write_text("# Home\n" + GOOD_AC)
    sync(target)
    first = intake_ticket(target, "SCREEN-HOME", "First\n" + GOOD_AC, env=verified())
    second = intake_ticket(target, "SCREEN-HOME", "Second\n" + GOOD_AC, env=verified())
    return target, first, second


def test_explicit_chronology_identity_history_dependencies_and_retry(tmp_path):
    target, first, second = prepared(tmp_path)
    manifest = (target / "MANIFEST.md").read_bytes()
    history = (target / "refit/criteria.jsonl").read_bytes()
    before = Registry.load(target)
    result = integrate_tickets(target, "SCREEN-HOME", [second.ticket_id, first.ticket_id])
    assert result.tickets == (first.ticket_id, second.ticket_id)
    registry = Registry.load(target)
    core = registry.latest(first.core_id)
    assert result.revision == 2
    assert registry.active_tickets(first.core_id) == []
    assert len(registry.integrated) == 2
    assert all(
        row["reason"] == "explicit ticket integration" for row in registry.integrated.values()
    )
    assert (target / "MANIFEST.md").read_bytes() == manifest
    assert (target / "refit/criteria.jsonl").read_bytes() == history
    text = (target / core["source_path"]).read_text()
    assert text.index("First") < text.index("Second")
    old_ids = {
        r["criterion_id"]
        for rows in before.revisions.values()
        for row in rows
        for r in row["criteria"]
    }
    assert {r["criterion_id"] for r in core["criteria"]} == old_ids
    governing = select_governing(registry, applied={}, selected={first.core_id: 2})
    assert len(load_governing(target, registry, governing)) == 3
    assert (
        equivalent_versions(registry, {first.core_id: 1, first.ticket_id: 1, second.ticket_id: 1})[
            first.core_id
        ]
        == 2
    )
    assert equivalent_versions(registry, {first.core_id: 1, first.ticket_id: 1})[first.core_id] == 1
    head = git(target, "rev-parse", "HEAD")
    assert (
        integrate_tickets(target, "SCREEN-HOME", [first.ticket_id, second.ticket_id]).result
        == "unchanged"
    )
    assert git(target, "rev-parse", "HEAD") == head
    assert refit_target(target, runner=lambda *a, **k: pytest.fail("model")).exit_code() == 0
    version_preflight(target)
    assert Registry.load(target).latest(first.core_id)["revision"] == 2


def test_selection_is_explicit_same_core_without_dependency_closure(tmp_path):
    target, first, second = prepared(tmp_path)
    other = intake_ticket(target, "DATABASE", GOOD_AC, env=verified())
    for tickets in ([], [first.ticket_id, first.ticket_id], [other.ticket_id], ["missing"]):
        with pytest.raises(SpecificationError):
            integrate_tickets(target, "SCREEN-HOME", tickets)
    # Second retains the reference to First; selecting First is not a precondition.
    integrate_tickets(target, "SCREEN-HOME", [second.ticket_id])
    registry = Registry.load(target)
    assert first.ticket_id not in registry.integrated
    assert second.ticket_id in registry.integrated
    assert registry.active_tickets(first.core_id)[0]["ticket_id"] == first.ticket_id


def test_direct_edit_is_recorded_and_never_equated_to_old_build(tmp_path):
    target, first, second = prepared(tmp_path)
    path = target / "blueprint/SCREEN-HOME.md"
    path.write_text(path.read_text() + "\nAdditional direct behavior.\n")
    direct_digest = authored_sha256(path.read_bytes())
    result = integrate_tickets(target, "SCREEN-HOME", [first.ticket_id, second.ticket_id])
    assert result.direct_edit and result.revision == 3
    registry = Registry.load(target)
    assert registry.revisions[first.core_id][1]["source_sha256"] == direct_digest
    assert (
        equivalent_versions(registry, {first.core_id: 1, first.ticket_id: 1, second.ticket_id: 1})[
            first.core_id
        ]
        == 1
    )
    assert (
        equivalent_versions(registry, {first.core_id: 2, first.ticket_id: 1, second.ticket_id: 1})[
            first.core_id
        ]
        == 3
    )
    path.write_text(path.read_text().replace("Intent: x", "Intent: revised", 1))
    sync(target)
    row = Registry.load(target).latest(first.core_id)
    assert row["revision"] == 4 and not row["pure_integration"]
    assert (
        row["criteria"][1]["criterion_id"]
        == registry.latest(first.core_id)["criteria"][1]["criterion_id"]
    )


@pytest.mark.parametrize("phase", PHASES)
def test_integration_crash_recovers_once(tmp_path, phase):
    target, first, second = prepared(tmp_path)
    before = (target / "refit/criteria.jsonl").read_bytes()
    with pytest.raises(SimulatedCrash):
        integrate_tickets(target, "SCREEN-HOME", [first.ticket_id], env=crash_at(phase))
    with target_lock(target):
        recover_operations(target)
        recover_operations(target)
    registry = Registry.load(target)
    assert len(registry.integrated) == 1
    assert len(registry.revisions[first.core_id]) == 2
    assert (target / "refit/criteria.jsonl").read_bytes() == before
    assert first.path.is_file()
    assert not git(target, "status", "--short")


def test_unbuilt_selected_ticket_remains_owed_and_history_is_executable(tmp_path):
    target, first, second = prepared(tmp_path)
    integrate_tickets(target, "SCREEN-HOME", [first.ticket_id])
    registry = Registry.load(target)
    old = select_governing(registry, applied={first.core_id: 1}, selected={first.ticket_id: 1})
    assert len(load_governing(target, registry, old)) == 2
    assert equivalent_versions(registry, {first.core_id: 1}) == {first.core_id: 1}
    assert not list((target / "refit/builds").glob("*.json"))
    assert len(read_records(target / "refit/requests.jsonl")) == 2


def test_connected_measurement_conflict_integration_no_replay_and_lagging_catchup(tmp_path):
    from test_refit_build import color_runner, color_setup, green_ticket

    from drydock.build_run import build_target
    from drydock.refit_build import BuildPublication, passing_states
    from drydock.refit_conflicts import published_supersessions
    from drydock.refit_measurement import core_rollups

    target, app = color_setup(tmp_path)
    clone = tmp_path / "lagging"
    git(tmp_path, "clone", "-q", str(app), str(clone))
    lagging = BuildPublication(target, clone)
    ticket = green_ticket(target)
    assert (
        build_target(
            "Demo", target, build_dir=app, runner=color_runner("green"), repair_attempts=0
        ).exit_code()
        == 0
    )
    state = next(row for row in passing_states(target) if row["build_id"] != lagging.build_id)
    retired = published_supersessions(target)
    registry = Registry.load(target)
    active = select_governing(
        registry, applied=state["applied"], selected={}, supersessions=retired
    )
    radii = core_rollups(target, active)
    history = (target / "refit/criteria.jsonl").read_bytes()
    rollin = integrate_tickets(target, "SERVICE", [ticket.ticket_id])
    assert (target / "refit/criteria.jsonl").read_bytes() == history
    registry = Registry.load(target)
    integrated = select_governing(
        registry, applied={}, selected={ticket.core_id: rollin.revision}, supersessions=retired
    )
    assert {row.criterion_id for row in integrated} == {row.criterion_id for row in active}
    assert core_rollups(target, integrated) == radii
    assert refit_target(target, runner=lambda *a, **k: pytest.fail("refit replay")).exit_code() == 0
    assert (
        build_target(
            "Demo", target, build_dir=app, runner=lambda *a, **k: pytest.fail("build replay")
        ).exit_code()
        == 0
    )
    assert (
        next(row for row in passing_states(target) if row["build_id"] == state["build_id"]) == state
    )
    assert (
        build_target(
            "Demo", target, build_dir=clone, runner=color_runner("green"), repair_attempts=0
        ).exit_code()
        == 0
    )
    caught = next(row for row in passing_states(target) if row["build_id"] == lagging.build_id)
    assert caught["applied"][ticket.core_id] == rollin.revision
    assert caught["applied"][ticket.ticket_id] == 1
    assert caught["retired_criteria"] == state["retired_criteria"]
    assert len(published_supersessions(target)) == 1

    # A new request replaces green; neither roll-in nor retirement revives blue.
    from test_refit_build import AC

    red = intake_ticket(
        target, "SERVICE", "Change to red\n" + AC.replace("== 1", '== "red"'), env=verified()
    )
    assert red.ticket_id != ticket.ticket_id and red.story_id
    assert (
        build_target(
            "Demo", target, build_dir=app, runner=color_runner("red"), repair_attempts=0
        ).exit_code()
        == 0
    )
    red_state = next(row for row in passing_states(target) if row["build_id"] == state["build_id"])
    assert len(red_state["retired_criteria"]) == 2
    final = integrate_tickets(target, "SERVICE", [red.ticket_id])
    current = select_governing(
        Registry.load(target), applied={}, selected={ticket.core_id: final.revision}
    )
    assert len(current) == 1
    assert current[0].criterion_id not in red_state["retired_criteria"]
    assert (
        build_target(
            "Demo", target, build_dir=app, runner=lambda *a, **k: pytest.fail("red replay")
        ).exit_code()
        == 0
    )

    from test_refit_routing import exercise_connected_propagation

    exercise_connected_propagation(target, app, tmp_path)


@pytest.mark.parametrize("direct", [False, True])
def test_unbuilt_rollin_builds_and_direct_edit_remains_pending(tmp_path, direct):
    from test_refit_build import AC, runner, setup

    from drydock.build_run import build_target
    from drydock.refit_build import passing_states

    target, app = setup(tmp_path)
    assert (
        build_target("Demo", target, build_dir=app, runner=runner(), repair_attempts=0).exit_code()
        == 0
    )
    ticket = intake_ticket(target, "SERVICE", "Unbuilt\n" + AC, env=verified())
    if direct:
        path = target / "blueprint/SERVICE.md"
        path.write_text(path.read_text() + "\nDirect edit.\n")
    before = passing_states(target)
    result = integrate_tickets(target, "SERVICE", [ticket.ticket_id])
    assert passing_states(target) == before
    calls = []

    def run(*args, **kwargs):
        calls.append(True)
        return runner()(*args, **kwargs)

    assert (
        build_target("Demo", target, build_dir=app, runner=run, repair_attempts=0).exit_code() == 0
    )
    assert calls
    assert passing_states(target)[0]["applied"][ticket.core_id] == result.revision


def test_transferred_revision_can_change_without_old_ticket_proof_conflict(tmp_path):
    target, first, second = prepared(tmp_path)
    integrate_tickets(target, "SCREEN-HOME", [first.ticket_id])
    path = target / "blueprint/SCREEN-HOME.md"
    path.write_text(path.read_text().replace("assert f() == 1", "assert f() == 2"))
    # Unselected active sibling requires explicit integration with the direct edit.
    result = integrate_tickets(target, "SCREEN-HOME", [second.ticket_id])
    registry = Registry.load(target)
    current = select_governing(
        registry,
        applied={first.core_id: 1, first.ticket_id: 1},
        selected={first.core_id: result.revision},
    )
    loaded = load_governing(target, registry, current)
    assert len(loaded) == 3
    assert sum("f() == 2" in check.code for check in loaded.values()) == 2


def test_concurrent_source_change_during_recovery_is_preserved(tmp_path):
    target, first, second = prepared(tmp_path)
    with pytest.raises(SimulatedCrash):
        integrate_tickets(
            target, "SCREEN-HOME", [first.ticket_id], env=crash_at("after_source_commit")
        )
    path = target / "blueprint/SCREEN-HOME.md"
    path.write_text(path.read_text() + "\nConcurrent edit.\n")
    with pytest.raises(SpecificationError, match="concurrently"), target_lock(target):
        recover_operations(target)
    assert "Concurrent edit." in path.read_text()
    assert not Registry.load(target).integrated


@pytest.mark.parametrize(
    "args",
    [
        ("refit", "integrate"),
        ("refit", "integrate", "Demo"),
        ("refit", "integrate", "Demo", "SCREEN-HOME"),
        ("refit", "Demo", "--ticket", "missing"),
        ("refit", "integrate", "Demo", "SCREEN-HOME", "--ticket"),
    ],
)
def test_cli_malformed_integration_is_usage_error(args):
    from test_cli import run_cli

    assert run_cli(*args)[0] == 2


def test_cli_help_output_operational_error_and_no_model(tmp_path, monkeypatch):
    from test_cli import run_cli

    from drydock.refit_transaction import RefitEnv

    target, first, second = prepared(tmp_path)
    monkeypatch.setattr("drydock.config.require_target_dir", lambda name: target)
    monkeypatch.setattr("drydock.llm.run_prompt", lambda *a, **k: pytest.fail("model"))
    rc, out, err = run_cli("refit", "integrate", "--help")
    assert rc == 0 and "--ticket" in out and "Exit 0" in out
    assert run_cli("refit", "integrate", "Demo", "SCREEN-HOME", "--ticket", "missing")[0] == 1
    rc, out, err = run_cli("refit", "integrate", "Demo", "SCREEN-HOME", "--ticket", first.ticket_id)
    assert rc == 0, out + err
    assert "LOGICAL_DELETE" in out and "applied state: unchanged" in out
    assert first.ticket_id in out
    # A subsequent request receives a new identity/story; tombstones do not block it.
    third = intake_ticket(
        target, "SCREEN-HOME", "Third\n" + GOOD_AC, env=RefitEnv(verifier=lambda *a: "VALID")
    )
    assert third.ticket_id not in {first.ticket_id, second.ticket_id}
    assert third.story_id and third.path.name.endswith("003.md")


def test_failed_source_commit_preserves_operator_edits_and_applied_state(tmp_path, monkeypatch):
    from drydock import target_git

    target, first, second = prepared(tmp_path)
    core = target / "blueprint/SCREEN-HOME.md"
    before = core.read_bytes()
    manifest = (target / "MANIFEST.md").read_bytes()

    def refuse(*args, **kwargs):
        raise SpecificationError("commit refused")

    monkeypatch.setattr(target_git, "commit_source_paths", refuse)
    with pytest.raises(SpecificationError, match="commit refused"):
        integrate_tickets(target, "SCREEN-HOME", [first.ticket_id])
    assert core.read_bytes() == before
    assert (target / "MANIFEST.md").read_bytes() == manifest
    assert not Registry.load(target).integrated


def test_integration_records_refuse_invalid_parent_without_erasing_history(tmp_path):
    import json

    target, first, second = prepared(tmp_path)
    integrate_tickets(target, "SCREEN-HOME", [first.ticket_id])
    path = target / "refit/specifications.jsonl"
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    row = next(r for r in rows if r.get("pure_integration"))
    row["integration_parents"][first.ticket_id] = 999
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))
    before = path.read_bytes()
    with pytest.raises(SpecificationError, match="integration reference"):
        Registry.load(target)
    assert path.read_bytes() == before


def test_partial_source_staging_is_preserved_and_refused(tmp_path):
    target, first, second = prepared(tmp_path)
    path = target / "blueprint/SCREEN-HOME.md"
    path.write_text(path.read_text() + "\nStaged direct edit.\n")
    git(target, "add", "blueprint/SCREEN-HOME.md")
    staged = git(target, "show", ":blueprint/SCREEN-HOME.md")
    path.write_text(path.read_text() + "\nUnstaged direct edit.\n")
    before = path.read_bytes()
    with pytest.raises(SpecificationError, match="partially staged"):
        integrate_tickets(target, "SCREEN-HOME", [first.ticket_id])
    assert path.read_bytes() == before
    assert git(target, "show", ":blueprint/SCREEN-HOME.md") == staged
    assert not Registry.load(target).integrated


@pytest.mark.parametrize("phase", ["after_intent", "after_records"])
def test_unrelated_staged_work_survives_integration_and_recovery(tmp_path, phase):
    target, first, second = prepared(tmp_path)
    path = target / "operator.txt"
    path.write_text("staged")
    git(target, "add", "operator.txt")
    path.write_text("unstaged")
    with pytest.raises(SimulatedCrash):
        integrate_tickets(target, "SCREEN-HOME", [first.ticket_id], env=crash_at(phase))
    with target_lock(target):
        recover_operations(target)
    assert path.read_text() == "unstaged"
    assert git(target, "show", ":operator.txt") == "staged"
    assert first.ticket_id in Registry.load(target).integrated


def test_proposed_ticket_cannot_launder_unusable_acceptance_through_core(tmp_path):
    target = make_target(tmp_path)
    sync(target)
    ticket = intake_ticket(target, "SCREEN-HOME", "Unverified new behavior", env=verified())
    head = git(target, "rev-parse", "HEAD")
    with pytest.raises(SpecificationError, match="not READY_TO_BUILD"):
        integrate_tickets(target, "SCREEN-HOME", [ticket.ticket_id])
    assert git(target, "rev-parse", "HEAD") == head
    assert not Registry.load(target).integrated


@pytest.mark.parametrize("phase", ["before_source_commit", "after_source_commit", "after_records"])
def test_integration_interruption_preserves_real_passing_build_state(tmp_path, phase):
    from test_refit_build import AC, runner, setup

    from drydock.build_run import build_target
    from drydock.refit_build import files, passing_states

    target, app = setup(tmp_path)
    assert (
        build_target("Demo", target, build_dir=app, runner=runner(), repair_attempts=0).exit_code()
        == 0
    )
    ticket = intake_ticket(target, "SERVICE", "Unbuilt request\n" + AC, env=verified())
    before = passing_states(target)
    software = files(app)
    with pytest.raises(SimulatedCrash):
        integrate_tickets(target, "SERVICE", [ticket.ticket_id], env=crash_at(phase))
    assert passing_states(target) == before
    assert files(app) == software
    with target_lock(target):
        recover_operations(target)
    assert passing_states(target) == before
    assert files(app) == software
    assert ticket.ticket_id not in before[0]["applied"]


@pytest.mark.parametrize("phase", ["after_intent", "before_source_commit"])
def test_ordinary_precommit_failure_preserves_competing_source_edit(tmp_path, phase):
    from drydock.refit_transaction import RefitEnv

    target, first, second = prepared(tmp_path)
    path = target / "blueprint/SCREEN-HOME.md"
    concurrent = path.read_bytes() + b"\nCompeting writer.\n"

    def interfere(point):
        if point == phase:
            path.write_bytes(concurrent)
            if phase == "before_source_commit":
                raise SpecificationError("injected commit failure")

    with pytest.raises(SpecificationError):
        integrate_tickets(
            target, "SCREEN-HOME", [first.ticket_id], env=RefitEnv(failpoint=interfere)
        )
    assert path.read_bytes() == concurrent
    assert not Registry.load(target).integrated


def test_cli_integration_does_not_checkpoint_unselected_inbox_files(tmp_path, monkeypatch):
    from test_cli import run_cli

    target_root = tmp_path / "targets"
    target = make_target(target_root)
    monkeypatch.setenv("DRYDOCK_WORKSPACE", str(tmp_path))
    sync(target)
    ticket = intake_ticket(target, "SCREEN-HOME", GOOD_AC, env=verified())
    changes = target / "blueprint/changes"
    changes.mkdir(exist_ok=True)
    unselected = changes / "operator.md"
    unselected.write_text("Unselected operator request.\n")
    rc, out, err = run_cli(
        "refit", "integrate", "Demo", "SCREEN-HOME", "--ticket", ticket.ticket_id
    )
    assert rc == 0, out + err
    assert unselected.read_text() == "Unselected operator request.\n"
    assert not git(target, "ls-files", "--", "blueprint/changes/operator.md")
    assert "?? blueprint/changes/" in git(target, "status", "--short")


def story_state(target):
    from drydock.build_plan import parse_build_plan

    return parse_build_plan(target / "MANIFEST.md").by_id()["product"].state


def test_refit_reopens_story_for_direct_edit_after_integration(tmp_path):
    """FxRates_RefitTest F09: a direct edit of an integrated Core must be visible before build."""
    from test_refit_build import AC, runner, setup

    from drydock.build_run import build_target
    from drydock.refit_build import passing_states

    target, app = setup(tmp_path)
    ticket = intake_ticket(target, "SERVICE", "Keep value\n" + AC, env=verified())
    assert (
        build_target("Demo", target, build_dir=app, runner=runner(), repair_attempts=0).exit_code()
        == 0
    )
    integrate_tickets(target, "SERVICE", [ticket.ticket_id])
    no_model = lambda *a, **k: pytest.fail("refit used a model")  # noqa: E731

    # Neighbor: pure integration is already built, so nothing reopens.
    assert refit_target(target, runner=no_model).resets == []
    assert story_state(target).startswith("closed/")

    path = target / "blueprint/SERVICE.md"
    path.write_text(
        path.read_text()
        + AC.replace("AC value", "AC same").replace("Product value", "Already true")
    )
    result = refit_target(target, runner=no_model)
    assert result.exit_code() == 0
    assert [(reset.path, reset.reset_ids) for reset in result.resets] == [
        ("SERVICE.md", ("product",))
    ]
    assert story_state(target) == "pending"

    calls = []

    def run(*args, **kwargs):
        calls.append(True)
        return runner()(*args, **kwargs)

    assert (
        build_target("Demo", target, build_dir=app, runner=run, repair_attempts=0).exit_code() == 0
    )
    registry = Registry.load(target)
    core = registry.latest(ticket.core_id)
    added = next(row for row in core["criteria"] if row["local_id"] == "same")
    state = passing_states(target)[0]
    assert state["applied"][ticket.core_id] == core["revision"]
    rows = read_records(target / "refit/criteria.jsonl")
    assert any(
        row["kind"] == "existing_behavior"
        and row["criterion_id"] == added["criterion_id"]
        and row["is_existing_behavior"] is True
        for row in rows
    )
    assert any(
        row["kind"] == "execution"
        and row["outcome"] == "PASS"
        and row["criterion_id"] == added["criterion_id"]
        and row["build_id"] == state["build_id"]
        for row in rows
    )
    assert refit_target(target, runner=no_model).resets == []


def test_refit_reopens_story_after_integration_with_pending_direct_edit(tmp_path):
    """FxRates_RefitTest F10: a refused edit rolled in by integration is owed, and Refit says so."""
    from test_refit_build import AC, runner, setup

    from drydock.build_run import build_target

    target, app = setup(tmp_path)
    ticket = intake_ticket(target, "SERVICE", "Keep value\n" + AC, env=verified())
    assert (
        build_target("Demo", target, build_dir=app, runner=runner(), repair_attempts=0).exit_code()
        == 0
    )
    path = target / "blueprint/SERVICE.md"
    path.write_text(
        path.read_text()
        + AC.replace("AC value", "AC same").replace("Product value", "Already true")
    )
    no_model = lambda *a, **k: pytest.fail("refit used a model")  # noqa: E731
    # The edit is refused while the ticket is active; the story stays closed.
    assert refit_target(target, runner=no_model).exit_code() == 1
    assert story_state(target).startswith("closed/")
    integrate_tickets(target, "SERVICE", [ticket.ticket_id])
    result = refit_target(target, runner=no_model)
    assert result.exit_code() == 0
    assert [reset.reset_ids for reset in result.resets] == [("product",)]
    assert story_state(target) == "pending"
