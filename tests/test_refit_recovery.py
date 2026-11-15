"""Crash injection, recovery, preflight and the growing end-to-end Refit scenario."""

from __future__ import annotations

from pathlib import Path

import pytest
from test_refit_records import GOOD_AC, git, make_target, verified

from drydock import target_git
from drydock.errors import SpecificationError
from drydock.manifest import DrydockManifest
from drydock.refit import refit_target, version_preflight
from drydock.refit_records import READY_TO_BUILD, read_managed
from drydock.refit_ticket import intake_ticket
from drydock.refit_transaction import (
    RefitEnv,
    incomplete_operations,
    recover_operations,
    target_lock,
)
from drydock.specification_lineage import Registry, sync_registry

TEXT = f"# Change\n\n{GOOD_AC}"
PHASES = (
    "after_intent",
    "before_source_commit",
    "after_source_commit",
    "after_records",
    "before_evidence_commit",
    "after_evidence_commit",
)


class SimulatedCrash(BaseException):
    """A process death: not an ``Exception``, so no in-process cleanup runs."""


def crash_at(name: str, *, occurrence: int = 1) -> RefitEnv:
    seen = {"count": 0}

    def failpoint(phase: str) -> None:
        if phase == name:
            seen["count"] += 1
            if seen["count"] == occurrence:
                raise SimulatedCrash(phase)

    return RefitEnv(failpoint=failpoint, verifier=lambda check, target: "VALID")


@pytest.fixture
def target(tmp_path, monkeypatch):
    monkeypatch.setenv("DRYDOCK_WORKSPACE", str(tmp_path))
    return make_target(tmp_path)


def stories(target: Path) -> list[str]:
    graph = DrydockManifest.load(target / "MANIFEST.md", compatibility=True)
    return [node.block_id for node in graph.blocks if "refit" in node.block_id]


def assert_committed_once(target: Path) -> None:
    registry = Registry.load(target)
    assert len(registry.requests) == 1
    ticket_id = registry.requests[0]["ticket_id"]
    latest = registry.latest(ticket_id)
    assert len(registry.revisions[ticket_id]) == 1
    assert registry.readiness[ticket_id]["state"] == READY_TO_BUILD
    path = target / registry.paths[ticket_id]
    assert read_managed(path.read_bytes())["drydock_blueprint_id"] == ticket_id
    committed = target_git.committed_sha256(target, latest["source_commit"], latest["source_path"])
    assert committed == target_git.committed_sha256(target, "HEAD", latest["source_path"])
    assert stories(target) == ["screen-home-refit-001"]
    assert not incomplete_operations(target)
    assert not git(target, "status", "--short", "--", "blueprint", "refit", "MANIFEST.md")


@pytest.mark.parametrize("phase", PHASES)
@pytest.mark.parametrize("occurrence", [1, 2])
def test_crash_during_intake_resumes_once_with_stdin_retry(target, phase, occurrence):
    # Occurrence 1 is the bootstrap or intake source step; later ones reach readiness.
    with target_lock(target):
        sync_registry(target, RefitEnv())
    crashed = False
    try:
        intake_ticket(target, "SCREEN-HOME", TEXT, env=crash_at(phase, occurrence=occurrence))
    except SimulatedCrash:
        crashed = True
    if not crashed or (phase == "after_evidence_commit" and occurrence == 2):
        # The whole intake completed, so an identical invocation is a new request by contract.
        return
    # A stdin retry with no request ID must reuse the interrupted work, not duplicate it.
    retried = intake_ticket(target, "SCREEN-HOME", TEXT, env=verified())
    assert_committed_once(target)
    assert retried.readiness == READY_TO_BUILD


@pytest.mark.parametrize("phase", PHASES)
def test_crash_during_bootstrap_recovers_identity_exactly_once(target, phase):
    with pytest.raises(SimulatedCrash), target_lock(target):
        sync_registry(target, crash_at(phase))
    journaled = incomplete_operations(target)
    allocated = []
    with target_lock(target):
        if journaled and journaled[0].events:
            allocated = [
                e["record"]["blueprint_id"]
                for e in journaled[0].events
                if e["record"]["event"] == "revision"
            ]
        recover_operations(target)
        sync_registry(target, RefitEnv())
    registry = Registry.load(target)
    assert len(registry.revisions) == 2
    assert all(len(history) == 1 for history in registry.revisions.values())
    if allocated:
        assert sorted(allocated) == sorted(registry.revisions)
    assert not git(target, "status", "--short", "--", "blueprint", "refit")


def test_crash_in_direct_edit_commits_one_revision(target):
    with target_lock(target):
        sync_registry(target, RefitEnv())
    path = target / "blueprint/SCREEN-HOME.md"
    path.write_bytes(path.read_bytes() + b"\nEdit.\n")
    blueprint_id = read_managed(path.read_bytes())["drydock_blueprint_id"]
    with pytest.raises(SimulatedCrash), target_lock(target):
        sync_registry(target, crash_at("after_source_commit"))
    assert "Edit." in git(target, "show", "HEAD:blueprint/SCREEN-HOME.md")
    assert Registry.load(target).latest(blueprint_id)["revision"] == 1
    result = refit_target(target, runner=lambda *a, **k: pytest.fail("no model"))
    assert result.exit_code() == 0
    history = Registry.load(target).revisions[blueprint_id]
    assert [item["revision"] for item in history] == [1, 2]
    assert len(history[-1]["source_commit"]) == 40


def test_ordinary_failure_before_source_commit_restores_owned_writes(target, monkeypatch):
    with target_lock(target):
        sync_registry(target, RefitEnv())
    path = target / "blueprint/SCREEN-HOME.md"
    path.write_bytes(path.read_bytes() + b"\nOperator edit.\n")
    edited = path.read_bytes()
    head = git(target, "rev-parse", "HEAD")

    def refuse(*args, **kwargs):
        raise SpecificationError("commit refused")

    monkeypatch.setattr(target_git, "commit_source_paths", refuse)
    with pytest.raises(SpecificationError, match="commit refused"):
        intake_ticket(target, "SCREEN-HOME", TEXT, env=verified())
    assert path.read_bytes() == edited
    assert git(target, "rev-parse", "HEAD") == head
    assert not incomplete_operations(target)
    assert not (target / "blueprint/SCREEN-HOME_refit_001.md").exists()


def test_commit_failure_is_reported_never_hidden(target, monkeypatch):
    def refuse(*args, **kwargs):
        raise SpecificationError("cannot commit")

    monkeypatch.setattr(target_git, "commit_evidence_paths", refuse)
    with pytest.raises(SpecificationError, match="cannot commit"):
        refit_target(target, runner=lambda *a, **k: pytest.fail("no model"))


def test_competing_file_change_is_preserved_and_refused(target):
    with target_lock(target):
        sync_registry(target, RefitEnv())
    with pytest.raises(SimulatedCrash):
        intake_ticket(target, "SCREEN-HOME", TEXT, env=crash_at("before_source_commit"))
    ticket = target / "blueprint/SCREEN-HOME_refit_001.md"
    ticket.write_text("competing writer\n", encoding="utf-8")
    with pytest.raises(SpecificationError, match="changed concurrently"), target_lock(target):
        recover_operations(target)
    assert ticket.read_text(encoding="utf-8") == "competing writer\n"


def test_rewritten_history_is_refused(target):
    with target_lock(target):
        sync_registry(target, RefitEnv())
    with pytest.raises(SimulatedCrash):
        intake_ticket(target, "SCREEN-HOME", TEXT, env=crash_at("after_records"))
    journal = incomplete_operations(target)[0]
    if journal.source_commit:
        git(target, "reset", "-q", "--soft", f"{journal.source_commit}~1")
        git(target, "commit", "-qm", "rewritten")
    with pytest.raises(SpecificationError, match="no longer in this history"), target_lock(target):
        recover_operations(target)


def test_interrupted_trailing_append_is_set_aside_by_its_journal(target):
    with target_lock(target):
        sync_registry(target, RefitEnv())
    with pytest.raises(SimulatedCrash):
        intake_ticket(target, "SCREEN-HOME", TEXT, env=crash_at("after_source_commit"))
    store = target / "refit/specifications.jsonl"
    store.write_bytes(store.read_bytes() + b'{"partial')
    retried = intake_ticket(target, "SCREEN-HOME", TEXT, env=verified())
    assert retried.readiness == READY_TO_BUILD
    assert_committed_once(target)
    tails = list((target / "refit/operations").glob("*.tail"))
    assert [path.read_bytes() for path in tails] == [b'{"partial']


def test_truncated_record_without_a_journal_is_corruption(target):
    with target_lock(target):
        sync_registry(target, RefitEnv())
    store = target / "refit/specifications.jsonl"
    before = store.read_bytes()
    store.write_bytes(before + b'{"partial')
    with pytest.raises(SpecificationError, match="corrupt"):
        refit_target(target, runner=lambda *a, **k: pytest.fail("no model"))
    assert store.read_bytes() == before + b'{"partial'


# ── Preflight ────────────────────────────────────────────────────────────────


def test_preflight_registers_uncommitted_inputs(target):
    path = target / "blueprint/SCREEN-HOME.md"
    version_preflight(target)
    path.write_bytes(path.read_bytes() + b"\nUnbuilt edit.\n")
    version_preflight(target)
    assert "Unbuilt edit." in git(target, "show", "HEAD:blueprint/SCREEN-HOME.md")
    blueprint_id = read_managed(path.read_bytes())["drydock_blueprint_id"]
    assert Registry.load(target).latest(blueprint_id)["revision"] == 2


def test_preflight_refuses_core_edit_with_attached_ticket(target):
    intake_ticket(target, "SCREEN-HOME", TEXT, env=verified())
    path = target / "blueprint/SCREEN-HOME.md"
    path.write_bytes(path.read_bytes() + b"\nEdit.\n")
    with pytest.raises(SpecificationError, match="integration requires explicit selection"):
        version_preflight(target)


def test_preflight_refuses_pending_story_on_a_revised_unverified_ticket(target):
    result = intake_ticket(target, "SCREEN-HOME", TEXT, env=verified())
    result.path.write_bytes(result.path.read_bytes() + b"\nChanged requirement.\n")
    with pytest.raises(SpecificationError, match="not READY_TO_BUILD"):
        version_preflight(target)
    latest = Registry.load(target).readiness[result.ticket_id]
    assert latest["revision"] == 2
    assert latest["state"] != READY_TO_BUILD
    refit_target(target, runner=lambda *a, **k: pytest.fail("no model"), env=verified())
    assert Registry.load(target).readiness[result.ticket_id]["state"] == READY_TO_BUILD
    version_preflight(target)


def test_preflight_without_repository_or_manifest_is_a_noop(tmp_path):
    bare = tmp_path / "Bare"
    bare.mkdir()
    version_preflight(bare)
    assert not (bare / "refit").exists()


@pytest.mark.parametrize("command", ["plan", "build"])
def test_cli_runs_preflight_before_any_model(tmp_path, monkeypatch, command):
    from test_cli import run_cli

    monkeypatch.setenv("DRYDOCK_WORKSPACE", str(tmp_path))
    source = make_target(tmp_path)
    moved = tmp_path / "targets" / "Demo"
    moved.parent.mkdir()
    source.rename(moved)
    intake_ticket(moved, "SCREEN-HOME", TEXT, env=verified())
    core = moved / "blueprint/SCREEN-HOME.md"
    core.write_bytes(core.read_bytes() + b"\nEdit.\n")

    def no_model(*args, **kwargs):
        pytest.fail("model executed before versioned inputs")

    monkeypatch.setattr("drydock.llm.run_prompt", no_model)
    monkeypatch.setattr("drydock.planning_session.create_plan", no_model, raising=False)
    monkeypatch.setattr("drydock.build_run.build_target", no_model)
    rc, out, err = run_cli(command, "Demo")
    assert rc == 1
    assert "integration requires explicit selection" in out + err


# ── End-to-end scenario; later stages extend it. ─────────────────────────────


def test_stage_one_request_to_committed_revision_to_pending_work(target):
    # Bootstrap with no fabricated verification or applied state.
    refit_target(target, runner=lambda *a, **k: pytest.fail("no model"), env=verified())
    assert not Registry.load(target).readiness
    # A request becomes a committed, verified revision with exactly one pending story.
    added = intake_ticket(target, "SCREEN-HOME", TEXT, env=verified())
    assert added.readiness == READY_TO_BUILD
    node = DrydockManifest.load(target / "MANIFEST.md", compatibility=True).node(added.story_id)
    assert node.state == "pending"
    assert node.fields["depends"] == ("home",)
    # The story's file is the exact committed revision, and preflight admits the build.
    latest = Registry.load(target).latest(added.ticket_id)
    assert GOOD_AC in git(target, "show", f"{latest['source_commit']}:{latest['source_path']}")
    version_preflight(target)
    # A subsequent change is new work: another ticket file and story, not an edit of the old one.
    second = intake_ticket(target, "SCREEN-HOME", f"# Later\n\n{GOOD_AC}", env=verified())
    assert second.path != added.path
    assert second.request_id != added.request_id
    node = DrydockManifest.load(target / "MANIFEST.md", compatibility=True).node(second.story_id)
    # The first ticket is unbuilt, so the later one shares its prerequisite and Build Step.
    assert node.fields["depends"] == ("home",)
    version_preflight(target)
    assert not git(target, "status", "--short", "--", "blueprint", "refit", "MANIFEST.md")
