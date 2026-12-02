"""Canonical intake, bootstrap and direct-edit versioning in temporary Git Targets."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

import pytest
from test_refit_records import GOOD_AC, git, make_target, verified

from drydock.errors import SpecificationError
from drydock.manifest import DrydockManifest
from drydock.refit import refit_target
from drydock.refit_records import PROPOSED, READY_TO_BUILD, read_managed
from drydock.refit_ticket import add_ticket, intake_ticket
from drydock.specification_lineage import Registry


@dataclass
class FakeRun:
    ok: bool = True
    text: str = ""
    execution_id: str = "fake"


def ids(target: Path) -> set[str]:
    return set(DrydockManifest.load(target / "MANIFEST.md", compatibility=True).by_id())


def ticket(text: str = "Change it") -> str:
    return f"# {text}\n\n{GOOD_AC}"


@pytest.fixture
def run_cli():
    from test_cli import run_cli as invoke

    return invoke


@pytest.fixture
def target(tmp_path, monkeypatch):
    monkeypatch.setenv("DRYDOCK_WORKSPACE", str(tmp_path))
    return make_target(tmp_path)


def test_one_request_two_cores_share_identity_without_dependency(target):
    request_id = str(uuid4())
    first = intake_ticket(target, "SCREEN-HOME", ticket(), request_id=request_id, env=verified())
    second = intake_ticket(target, "DATABASE", ticket(), request_id=request_id, env=verified())
    assert first.request_id == second.request_id == request_id
    assert first.ticket_id != second.ticket_id
    assert first.core_id != second.core_id
    records = Registry.load(target).requests
    assert records[0]["received_at"] == records[1]["received_at"]
    assert [record["ordinal"] for record in records] == [1, 1]
    nodes = DrydockManifest.load(target / "MANIFEST.md", compatibility=True).by_id()
    assert nodes[first.story_id].fields["depends"] == ("home",)
    assert nodes[second.story_id].fields["depends"] == ("store",)


def test_equal_timestamps_keep_stable_per_core_order(target):
    env = verified()
    frozen = type(env)(clock=lambda: "2026-10-31T00:00:00+00:00", verifier=env.verifier)
    results = [intake_ticket(target, "SCREEN-HOME", ticket(str(n)), env=frozen) for n in range(3)]
    requests = Registry.load(target).requests
    assert [r["ordinal"] for r in requests] == [1, 2, 3]
    assert [r["ticket_id"] for r in requests] == [item.ticket_id for item in results]


def test_second_unbuilt_ticket_shares_the_first_tickets_prerequisite_and_block(target):
    first = intake_ticket(target, "SCREEN-HOME", ticket("One"), env=verified())
    second = intake_ticket(target, "SCREEN-HOME", ticket("Two"), env=verified())
    nodes = DrydockManifest.load(target / "MANIFEST.md", compatibility=True).by_id()
    assert nodes[second.story_id].fields["depends"] == nodes[first.story_id].fields["depends"]
    assert nodes[second.story_id].block == nodes[first.story_id].block


def test_same_request_core_payload_is_idempotent(target):
    request_id = str(uuid4())
    first = intake_ticket(target, "SCREEN-HOME", ticket(), request_id=request_id, env=verified())
    head = git(target, "rev-parse", "HEAD")
    stories = ids(target)
    again = intake_ticket(target, "SCREEN-HOME", ticket(), request_id=request_id, env=verified())
    assert again.result == "unchanged"
    assert again.ticket_id == first.ticket_id
    assert git(target, "rev-parse", "HEAD") == head
    assert ids(target) == stories


def test_changed_payload_under_same_identity_is_rejected(target):
    request_id = str(uuid4())
    intake_ticket(target, "SCREEN-HOME", ticket(), request_id=request_id, env=verified())
    with pytest.raises(SpecificationError, match="new request ID"):
        intake_ticket(target, "SCREEN-HOME", ticket("Other"), request_id=request_id, env=verified())
    assert len(Registry.load(target).requests) == 1


def test_identical_text_under_new_identity_is_distinct_work(target):
    first = intake_ticket(target, "SCREEN-HOME", ticket(), env=verified())
    second = intake_ticket(target, "SCREEN-HOME", ticket(), env=verified())
    assert first.ticket_id != second.ticket_id
    assert first.story_id != second.story_id
    assert second.path.name == "SCREEN-HOME_refit_002.md"


@pytest.mark.parametrize(
    ("text", "status", "fragment"),
    [
        ("# No criteria\n\nJust prose.\n", "VALID", "no acceptance criteria"),
        ("# Bad\n\n=== AC A ===\nassert 1\n", "VALID", "malformed"),
        (
            "# Dup\n\n=== AC A ===\nIntent: i\nassert f()\n=== END AC A ===\n"
            "=== AC A ===\nIntent: i\nassert g()\n=== END AC A ===\n",
            "VALID",
            "malformed",
        ),
        (
            "# Vacuous\n\n=== AC A ===\nIntent: i\nassert True\n=== END AC A ===\n",
            "VALID",
            "cannot",
        ),
        (ticket(), "UNFIXABLE", "UNFIXABLE"),
        (ticket(), None, "ambiguous"),
    ],
)
def test_unusable_criteria_stay_proposed_without_a_story(target, text, status, fragment):
    stories = ids(target)
    result = intake_ticket(target, "SCREEN-HOME", text, env=verified(status))
    assert result.readiness == PROPOSED
    assert fragment in result.reason
    assert result.story_id is None
    assert ids(target) == stories
    assert result.path.is_file()
    assert not git(target, "status", "--short", "--", "blueprint", "refit")


def test_recorded_unfixable_status_blocks_readiness(target):
    from drydock.acceptance import parse_programmatic_acceptance_text
    from drydock.acceptance_status import STATUS_UNFIXABLE, record_status

    check = parse_programmatic_acceptance_text(GOOD_AC, source="x")[0]
    record_status(
        target / "evidence", check, STATUS_UNFIXABLE, "repair-impossible", "cannot repair"
    )
    result = intake_ticket(target, "SCREEN-HOME", ticket(), env=verified("VALID"))
    assert result.readiness == PROPOSED
    assert "UNFIXABLE" in result.reason


def test_default_verifier_uses_the_real_empty_baseline(target):
    result = intake_ticket(target, "SCREEN-HOME", ticket())
    assert result.readiness == READY_TO_BUILD


def test_proposed_ticket_promotes_only_after_a_revision_verifies(target, monkeypatch):
    result = intake_ticket(target, "SCREEN-HOME", "# Later\n\nProse.\n", env=verified())
    assert result.readiness == PROPOSED
    result.path.write_text(result.path.read_text(encoding="utf-8") + "\n" + GOOD_AC, "utf-8")
    outcome = refit_target(target, runner=lambda *a, **k: pytest.fail("no model"), env=verified())
    assert outcome.revisions == [("blueprint/SCREEN-HOME_refit_001.md", 2)]
    registry = Registry.load(target)
    assert registry.readiness[result.ticket_id]["state"] == READY_TO_BUILD
    assert registry.readiness[result.ticket_id]["revision"] == 2
    assert registry.request_for_ticket(result.ticket_id)["request_id"] == result.request_id
    assert "screen-home-refit-001" in ids(target)


def test_ticket_metadata_is_not_a_blanket_supersession(target):
    result = intake_ticket(target, "SCREEN-HOME", ticket(), env=verified())
    text = result.path.read_text(encoding="utf-8")
    assert "governs" not in text
    assert read_managed(result.path.read_bytes())["drydock_core_id"] == result.core_id
    node = DrydockManifest.load(target / "MANIFEST.md", compatibility=True).node(result.story_id)
    assert "governs" not in str(node.fields["instructions"])


def test_conformed_rows_join_a_computed_manifest(target):
    # The model emits only content, as its prompt instructs, including a stale `ac` block.
    changes = target / "blueprint/changes"
    changes.mkdir()
    (changes / "Raw.md").write_text(
        f"Amends: DATABASE.md\n\nAdd a column.\n\n{GOOD_AC}", encoding="utf-8"
    )
    name = "TICKET-001-Raw.md"
    rows = (
        f"=== changes/{name} ===\nx\n=== END changes/{name} ===\n=== MANIFEST_ROWS ===\n"
        "## story 1: Column\nid: ticket-001-column\nsummary: Add it.\n"
        f"implements: changes/{name}\ncontext: DATABASE.md\nblock: 99\nstate: pending\n\n"
        "## ac 1: Column exists (assertion: verify it)\n"
        "=== END MANIFEST_ROWS ===\n"
    )
    result = refit_target(target, runner=lambda *a, **k: FakeRun(text=rows), env=verified())
    assert result.exit_code() == 0, result
    manifest = DrydockManifest.load(target / "MANIFEST.md")
    story = manifest.by_id()["ticket-001-column"]
    store = manifest.by_id()["store"]
    assert story.story_type == store.story_type
    assert story.block > 0 and story.block != 99
    assert story.depends == ("store",)
    assert story.fields["acceptance"] == "yes"
    assert not [node for node in manifest.blocks if node.block_type == "ac"]

    # Conforming the same row again replaces it in place and keeps its schedule.
    from drydock.refit import _patch_manifest

    block = story.block
    _patch_manifest(
        target / "MANIFEST.md",
        rows.split("=== MANIFEST_ROWS ===\n")[1].split("=== END")[0],
        amends="DATABASE.md",
    )
    again = DrydockManifest.load(target / "MANIFEST.md")
    assert again.ids().count("ticket-001-column") == 1
    assert again.by_id()["ticket-001-column"].block == block


# ── Both legacy forms converge ───────────────────────────────────────────────


def test_existing_refit_and_normalized_forms_bootstrap_without_duplicate_stories(target):
    # This form covers a plan without computed blocks.
    manifest = target / "MANIFEST.md"
    manifest.write_text(
        manifest
        .read_text(encoding="utf-8")
        .replace("type: service\n", "")
        .replace("blocks: 2\n", ""),
        encoding="utf-8",
    )
    legacy = add_ticket(target, "SCREEN-HOME", ticket("Legacy"))
    git(target, "add", "-A")
    git(target, "commit", "-qm", "legacy ticket")
    original = legacy.path.read_bytes()
    stories = ids(target)
    changes = target / "blueprint/changes"
    changes.mkdir()
    (changes / "TICKET-009-Raw.md").write_text(
        f"Amends: DATABASE.md\n\nAdd a column.\n\n{GOOD_AC}", encoding="utf-8"
    )
    rows = (
        "=== changes/TICKET-001-TICKET-009-Raw.md ===\nx\n=== END changes/"
        "TICKET-001-TICKET-009-Raw.md ===\n=== MANIFEST_ROWS ===\n## story 9: Column\n"
        "id: ticket-001-column\nphase: 1\nblock: 4\n"
        "implements: changes/TICKET-001-TICKET-009-Raw.md\nstate: pending\n"
        "=== END MANIFEST_ROWS ===\n"
    )
    seen: list[str] = []

    def runner(prompt, cwd, **kwargs):
        # Inputs are committed and versioned before the model can consume them.
        seen.append(git(target, "status", "--short", "--", "blueprint"))
        assert Registry.load(target).requests
        return FakeRun(text=rows)

    result = refit_target(target, runner=runner, env=verified())
    assert result.exit_code() == 0, result
    assert seen == [""]
    assert ids(target) == stories | {"ticket-001-column"}
    registry = Registry.load(target)
    assert {r["source_kind"] for r in registry.requests} == {"refit-add", "ticket-file"}
    assert len(registry.requests) == 2
    assert read_managed(legacy.path.read_bytes())["drydock_blueprint_id"]
    from drydock.refit_records import authored_bytes

    assert authored_bytes(legacy.path.read_bytes()) == original
    # Repeating the run neither duplicates records nor calls the model again.
    again = refit_target(target, runner=lambda *a, **k: pytest.fail("no model"), env=verified())
    assert again.exit_code() == 0
    assert len(Registry.load(target).requests) == 2


def test_bootstrap_does_not_fabricate_verification_or_applied_state(target):
    result = refit_target(target, runner=lambda *a, **k: pytest.fail("no model"))
    assert result.exit_code() == 0
    registry = Registry.load(target)
    assert not registry.readiness
    assert all(h[-1]["criteria"] == [] for h in registry.revisions.values())
    assert not (target / "refit/builds").exists()


# ── Direct edits ─────────────────────────────────────────────────────────────


def _edit(target: Path, name: str = "SCREEN-HOME.md") -> Path:
    path = target / "blueprint" / name
    path.write_bytes(path.read_bytes() + b"\nEdited.\n")
    return path


def test_direct_edit_is_a_committed_revision_with_pending_work_and_no_ticket(target):
    refit_target(target, runner=lambda *a, **k: pytest.fail("no model"))
    import hashlib

    manifest = target / "MANIFEST.md"
    path = target / "blueprint/SCREEN-HOME.md"
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    manifest.write_text(
        manifest.read_text(encoding="utf-8").replace(
            "state: approved\n",
            "state: approved\napplied_specs: |\n"
            f"  SCREEN-HOME.md sha256={digest} commit=- applied_by=home applied_at=2026-10-01\n",
        ),
        encoding="utf-8",
    )
    _edit(target)
    result = refit_target(target, runner=lambda *a, **k: pytest.fail("no model"))
    assert result.exit_code() == 0
    assert result.revisions == [("blueprint/SCREEN-HOME.md", 2)]
    assert not (target / "blueprint/changes").exists() or not list(
        (target / "blueprint/changes").glob("TICKET-*")
    )
    assert not Registry.load(target).requests
    node = DrydockManifest.load(manifest, compatibility=True).node("home")
    assert node.state == "pending"
    assert not git(target, "status", "--short", "--", "blueprint", "refit", "MANIFEST.md")


def test_direct_edit_with_active_ticket_integrates_it_into_the_core(target):
    added = intake_ticket(target, "SCREEN-HOME", ticket("Fold me"), env=verified())
    path = _edit(target)
    result = refit_target(target, runner=lambda *a, **k: pytest.fail("no model"), env=verified())
    assert result.exit_code() == 0, result.drift_errors
    assert result.integrated == [("blueprint/SCREEN-HOME.md", ("SCREEN-HOME_refit_001.md",))]
    text = path.read_text(encoding="utf-8")
    assert "Edited." in text
    request = Registry.load(target).request_for_ticket(added.ticket_id)
    heading = (
        f"## Integrated ticket SCREEN-HOME_refit_001 ({added.ticket_id}, "
        f"created {request['received_at']})"
    )
    assert heading in text
    assert "Integrated into this Blueprint by a direct edit at " in text
    assert "=== AC integrated-" in text
    registry = Registry.load(target)
    assert added.ticket_id in registry.integrated
    assert registry.integrated[added.ticket_id]["reason"] == "direct Core edit"
    assert not registry.active_tickets(added.core_id)
    nodes = DrydockManifest.load(target / "MANIFEST.md", compatibility=True).by_id()
    assert nodes[added.story_id].state == "closed/implemented"
    assert not git(target, "status", "--short", "--", "blueprint", "refit", "MANIFEST.md")


def test_ticket_without_direct_edit_stays_active(target):
    added = intake_ticket(target, "SCREEN-HOME", ticket("Keep me"), env=verified())
    result = refit_target(target, runner=lambda *a, **k: pytest.fail("no model"), env=verified())
    assert result.integrated == []
    assert Registry.load(target).active_tickets(added.core_id)


def test_refit_commits_leave_unrelated_operator_work_untouched(target):
    (target / "notes.txt").write_text("unstaged\n", encoding="utf-8")
    (target / "staged.txt").write_text("staged\n", encoding="utf-8")
    git(target, "add", "staged.txt")
    result = intake_ticket(target, "SCREEN-HOME", ticket(), env=verified())
    assert result.readiness == READY_TO_BUILD
    refit_target(target, runner=lambda *a, **k: pytest.fail("no model"), env=verified())
    status = git(target, "status", "--short")
    assert "A  staged.txt" in status
    assert "?? notes.txt" in status
    assert "staged.txt" not in git(target, "log", "--name-only", "--format=")


# ── CLI ──────────────────────────────────────────────────────────────────────


def _cli_target(tmp_path: Path) -> Path:
    moved = tmp_path / "targets" / "Demo"
    moved.parent.mkdir(exist_ok=True)
    (tmp_path / "Demo").rename(moved)
    return moved


def test_cli_add_reports_identity_and_retries_by_request_id(target, tmp_path, run_cli):
    moved = _cli_target(tmp_path)
    body = tmp_path / "body.md"
    body.write_text(ticket(), encoding="utf-8")
    request_id = str(uuid4())
    args = ("refit", "add", "Demo", "SCREEN-HOME", str(body), "--request-id", request_id)
    rc, out, err = run_cli(*args)
    assert rc == 0, out + err
    assert "Ticket SCREEN-HOME_refit_001 created" in out
    assert f"request:   {request_id}" in out
    assert "readiness: READY_TO_BUILD" in out
    assert "revision:  1" in out
    rc, out, err = run_cli(*args)
    assert rc == 0, out + err
    assert "Ticket SCREEN-HOME_refit_001 unchanged" in out
    body.write_text(ticket("Other"), encoding="utf-8")
    rc, out, err = run_cli(*args)
    assert rc == 1
    assert "new request ID" in out + err
    assert not git(moved, "status", "--short", "--", "blueprint", "refit", "MANIFEST.md")


def test_cli_rejects_invalid_request_id(target, tmp_path, run_cli):
    _cli_target(tmp_path)
    body = tmp_path / "body.md"
    body.write_text(ticket(), encoding="utf-8")
    rc, out, err = run_cli(
        "refit", "add", "Demo", "SCREEN-HOME", str(body), "--request-id", "not-a-uuid"
    )
    assert rc == 2
    assert "not a UUID" in err


def test_cli_prose_ticket_exits_zero_and_clearly_proposed(target, tmp_path, run_cli):
    moved = _cli_target(tmp_path)
    body = tmp_path / "body.md"
    body.write_text("# Prose\n\nOnly prose.\n", encoding="utf-8")
    rc, out, err = run_cli("refit", "--help")
    assert "--request-id" in out
    rc, out, err = run_cli("refit", "Demo", "--add", "SCREEN-HOME", str(body))
    assert rc == 0, out + err
    assert "readiness: PROPOSED (no acceptance criteria)" in out
    assert "Manifest:  no story" in out
    assert "implements: SCREEN-HOME_refit_001.md" not in (moved / "MANIFEST.md").read_text()


def test_optimizer_fills_a_reset_lower_block_instead_of_leaving_a_gap(target):
    from drydock.manifest_edit import optimize_build_blocks

    path = target / "MANIFEST.md"
    text = path.read_text(encoding="utf-8")
    head, tail = text.split("## story 2", 1)
    path.write_text(
        head.replace("state: closed/verified", "state: pending") + "## story 2" + tail,
        encoding="utf-8",
    )
    optimize_build_blocks(path, pending_only=True)
    graph = DrydockManifest.load(path, compatibility=True)
    assert graph.node("home").block == 1
    assert graph.node("store").block == 2


@pytest.mark.parametrize("location", ["incoming/tickets", "../inbox", "absolute"])
def test_configured_ticket_directory_is_conformed_and_preserved(target, monkeypatch, location):
    from drydock.config import change_ticket_directory_for
    from drydock.ticket_paths import managed_ticket_directory, ticket_reference

    value = str(target.parent / "external") if location == "absolute" else location
    monkeypatch.setenv("DRYDOCK_CHANGE_TICKET_DIRECTORY", value)
    inbox = change_ticket_directory_for(target)
    inbox.mkdir(parents=True)
    original = f"Amends: DATABASE.md\n\nAdd a column.\n\n{GOOD_AC}"
    source = inbox / "Raw.md"
    source.write_text(original)
    seen = []

    def runner(prompt, *args, **kwargs):
        import re

        label = re.search(r"^- TICKET_PATH: (.+)$", prompt, re.M).group(1)
        seen.append(label)
        assert (target / "blueprint" / label).is_file()
        return FakeRun(
            text=(
                "=== MANIFEST_ROWS ===\n"
                "## story 1: Column\nid: ticket-column\nsummary: Add it.\n"
                f"implements: {label}\ncontext: DATABASE.md\nstate: pending\n"
                "=== END MANIFEST_ROWS ===\n"
            )
        )

    result = refit_target(target, runner=runner, env=verified())
    assert result.exit_code() == 0, result
    assert len(seen) == 1
    story = DrydockManifest.load(target / "MANIFEST.md").by_id()["ticket-column"]
    assert story.fields["implements"] == (seen[0],)
    assert source.read_text() == original
    assert seen[0].startswith(
        ticket_reference(managed_ticket_directory(target), target / "blueprint")
    )
    again = refit_target(target, runner=runner, env=verified())
    assert again.exit_code() == 0
    assert len(seen) == 1
    assert len(Registry.load(target).requests) == 1


def test_external_inbox_changes_are_new_inputs_and_snapshot_tampering_stops(target, monkeypatch):
    from drydock.ticket_paths import import_ticket_inbox, imported_ticket_path

    inbox = target.parent / "inbox"
    inbox.mkdir()
    monkeypatch.setenv("DRYDOCK_CHANGE_TICKET_DIRECTORY", str(inbox))
    source = inbox / "request.md"
    source.write_text("Amends: DATABASE.md\nFirst request\n")
    first = imported_ticket_path(target, source, source.read_bytes())
    import_ticket_inbox(target)
    import_ticket_inbox(target)
    source.write_text("Amends: DATABASE.md\nSecond request\n")
    second = imported_ticket_path(target, source, source.read_bytes())
    import_ticket_inbox(target)
    assert first != second
    assert "First" in first.read_text()
    assert "Second" in second.read_text()
    second.write_text("tampered\n")
    with pytest.raises(SpecificationError, match="changed after capture"):
        import_ticket_inbox(target)
    assert "Second" in source.read_text()


def test_simultaneous_direct_edit_and_new_ticket_are_both_planned(target):
    import hashlib

    from test_refit import _make_response

    refit_target(target, runner=lambda *a, **k: pytest.fail("no model"))
    manifest = target / "MANIFEST.md"
    core = target / "blueprint/SCREEN-HOME.md"
    digest = hashlib.sha256(core.read_bytes()).hexdigest()
    manifest.write_text(
        manifest.read_text().replace(
            "state: approved\n",
            "state: approved\napplied_specs: |\n"
            f"  SCREEN-HOME.md sha256={digest} commit=- applied_by=home applied_at=2026-10-01\n",
        )
    )
    _edit(target)
    changes = target / "blueprint/changes"
    changes.mkdir(exist_ok=True)
    (changes / "incoming.md").write_text(
        "---\nsummary: Change home\namends: SCREEN-HOME.md\n---\n\nChange home.\n\n" + GOOD_AC
    )
    rows = "## story 2: Change home\nid: ticket-001-change-home\nimplements: changes/TICKET-001-Incoming.md\nstate: pending\n"
    response = _make_response("TICKET-001-Incoming.md", ticket(), rows)
    result = refit_target(target, runner=lambda *a, **k: FakeRun(text=response), env=verified())
    assert result.exit_code() == 0, result.drift_errors
    assert result.revisions == [("blueprint/SCREEN-HOME.md", 2)]
    assert result.conformed()
    assert DrydockManifest.load(manifest, compatibility=True).node("home").state == "pending"
