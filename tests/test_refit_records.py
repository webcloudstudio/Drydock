"""Refit records, metadata stamping, identity and revisions in real temporary Git Targets."""

from __future__ import annotations

import hashlib
import json
import subprocess
import threading
from pathlib import Path

import pytest

from drydock.acceptance_status import STATUS_VALID
from drydock.build_plan import build_relevant_text_sha256
from drydock.errors import SpecificationError
from drydock.refit_records import (
    READY_TO_BUILD,
    append_records,
    authored_bytes,
    authored_sha256,
    digest_matches,
    read_managed,
    read_records,
    repair_interrupted_tail,
    stamp_identity,
)
from drydock.refit_ticket import intake_ticket
from drydock.refit_transaction import RefitEnv, target_lock
from drydock.specification_lineage import Registry, criterion_id, sync_registry

MANIFEST = """# MANIFEST: Demo
state: approved
blocks: 2

## story 1: Home
id: home
summary: Home
type: service
phase: 1
block: 1
implements: SCREEN-HOME.md
state: closed/verified

## story 2: Store
id: store
summary: Store
type: service
phase: 1
block: 2
implements: DATABASE.md
state: closed/verified
"""
GOOD_AC = "=== AC T-1 ===\nIntent: x\nfrom product import f\nassert f() == 1\n=== END AC T-1 ===\n"


def git(target: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=target, check=True, capture_output=True, text=True
    ).stdout


def make_target(tmp_path: Path) -> Path:
    target = tmp_path / "Demo"
    blueprint = target / "blueprint"
    blueprint.mkdir(parents=True)
    (blueprint / "SCREEN-HOME.md").write_text("# Screen: Home\n", encoding="utf-8")
    (blueprint / "DATABASE.md").write_text("---\nowner: dba\n---\n# Database\n", encoding="utf-8")
    (target / "MANIFEST.md").write_text(MANIFEST, encoding="utf-8")
    git(target, "init", "-q")
    git(target, "config", "user.email", "t@example.com")
    git(target, "config", "user.name", "T")
    git(target, "add", "-A")
    git(target, "commit", "-qm", "init")
    return target


def verified(status: str = STATUS_VALID) -> RefitEnv:
    return RefitEnv(verifier=lambda check, target: status)


def sync(target: Path, env: RefitEnv | None = None):
    env = env or RefitEnv()
    with target_lock(target):
        return sync_registry(target, env)


# ── Metadata ─────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "original",
    [
        b"# Plain\n",
        b"---\nowner: dba\nkey: value\n---\nbody\n",
        b"---\r\nowner: dba\r\n---\r\nbody\r\n",
        b"---\n\n# A rule, not front matter\n---\nmore\n",
    ],
)
def test_stamp_round_trips_authored_bytes(original):
    stamped = stamp_identity(original, {"drydock_blueprint_id": "a", "drydock_core_id": "a"})
    assert stamped != original
    assert authored_bytes(stamped) == original
    assert read_managed(stamped)["drydock_blueprint_id"] == "a"
    assert stamp_identity(stamped, {"drydock_blueprint_id": "a"}) == stamped


def test_identity_is_assigned_once():
    stamped = stamp_identity(b"x\n", {"drydock_blueprint_id": "a"})
    with pytest.raises(SpecificationError, match="assigned once"):
        stamp_identity(stamped, {"drydock_blueprint_id": "b"})


def test_metadata_never_makes_prior_digests_stale():
    original = "# Spec\n\nbody\n"
    stamped = stamp_identity(original.encode(), {"drydock_blueprint_id": "a"})
    assert digest_matches(stamped, hashlib.sha256(original.encode()).hexdigest())
    assert digest_matches(stamped, hashlib.sha256(stamped).hexdigest())
    assert not digest_matches(stamped + b"x", hashlib.sha256(original.encode()).hexdigest())
    assert build_relevant_text_sha256(stamped.decode()) == build_relevant_text_sha256(original)


# ── Records ──────────────────────────────────────────────────────────────────


def _relocated(event_id: str = "e1") -> dict:
    return {
        "schema_version": 1,
        "event": "relocated",
        "event_id": event_id,
        "blueprint_id": "b",
        "source_path": "p",
        "source_commit": "c",
    }


def test_append_is_idempotent_by_event_id(tmp_path):
    store = tmp_path / "s.jsonl"
    assert append_records(store, [_relocated()]) == 1
    assert append_records(store, [_relocated()]) == 0
    assert len(read_records(store)) == 1


@pytest.mark.parametrize(
    ("line", "message"),
    [
        (b"{not json\n", "corrupt"),
        (b'{"schema_version": 99, "event": "relocated", "event_id": "x"}\n', "unsupported"),
        (b'{"schema_version": 1, "event": "nope", "event_id": "x"}\n', "unknown"),
        (b'{"schema_version": 1, "event": "relocated", "event_id": "x"}\n', "missing"),
    ],
)
def test_invalid_records_fail_without_erasing_history(tmp_path, line, message):
    store = tmp_path / "s.jsonl"
    append_records(store, [_relocated()])
    before = store.read_bytes()
    store.write_bytes(before + line)
    with pytest.raises(SpecificationError, match=message):
        read_records(store)
    assert store.read_bytes() == before + line


def test_interrupted_tail_is_preserved_and_removed(tmp_path):
    store = tmp_path / "s.jsonl"
    append_records(store, [_relocated()])
    good = store.read_bytes()
    store.write_bytes(good + b'{"partial')
    kept = tmp_path / "tail"
    assert repair_interrupted_tail(store, kept)
    assert store.read_bytes() == good
    assert kept.read_bytes() == b'{"partial'


# ── Identity and revisions ───────────────────────────────────────────────────


def test_bootstrap_assigns_identity_once_and_preserves_upstream_fields(tmp_path):
    target = make_target(tmp_path)
    first = sync(target)
    assert sorted(first.created) == ["blueprint/DATABASE.md", "blueprint/SCREEN-HOME.md"]
    database = (target / "blueprint/DATABASE.md").read_bytes()
    assert b"owner: dba" in database
    managed = read_managed(database)
    assert managed["drydock_blueprint_id"] == managed["drydock_core_id"]
    assert authored_bytes(database) == b"---\nowner: dba\n---\n# Database\n"
    head = git(target, "rev-parse", "HEAD")
    again = sync(target)
    assert not again.created
    assert not again.revised
    assert git(target, "rev-parse", "HEAD") == head
    assert read_managed((target / "blueprint/DATABASE.md").read_bytes()) == managed
    assert not git(target, "status", "--short")


def test_revision_records_full_source_commit_and_parent(tmp_path):
    target = make_target(tmp_path)
    sync(target)
    path = target / "blueprint/SCREEN-HOME.md"
    previous = path.read_bytes()
    previous_commit = git(target, "rev-parse", "HEAD").strip()
    blueprint_id = read_managed(previous)["drydock_blueprint_id"]
    path.write_bytes(previous + b"\nNew rule.\n")
    result = sync(target)
    assert result.revised == [("blueprint/SCREEN-HOME.md", 2)]
    registry = Registry.load(target)
    latest = registry.latest(blueprint_id)
    assert latest["revision"] == 2
    assert latest["parent_revision"] == 1
    assert len(latest["source_commit"]) == 40
    assert latest["source_sha256"] == authored_sha256(path.read_bytes())
    shown = git(target, "show", f"{latest['source_commit']}:blueprint/SCREEN-HOME.md")
    assert "New rule." in shown
    assert "New rule." not in git(target, "show", f"{previous_commit}:blueprint/SCREEN-HOME.md")
    assert sync(target).revised == []


def test_rename_preserves_identity_without_a_revision(tmp_path):
    target = make_target(tmp_path)
    (target / "blueprint/SCREEN-HOME.md").write_text("# Screen\n\n" + GOOD_AC, encoding="utf-8")
    sync(target)
    old = target / "blueprint/SCREEN-HOME.md"
    blueprint_id = read_managed(old.read_bytes())["drydock_blueprint_id"]
    criteria = Registry.load(target).latest(blueprint_id)["criteria"]
    assert criteria[0]["criterion_id"] == criterion_id(blueprint_id, "T-1")
    old.rename(target / "blueprint/SCREEN-MAIN.md")
    result = sync(target)
    assert result.relocated == ["blueprint/SCREEN-MAIN.md"]
    assert result.revised == []
    registry = Registry.load(target)
    assert registry.paths[blueprint_id] == "blueprint/SCREEN-MAIN.md"
    assert registry.latest(blueprint_id)["criteria"] == criteria
    catalog = json.loads((target / "refit/catalog.json").read_text(encoding="utf-8"))
    assert catalog["blueprints"][blueprint_id]["path"] == "blueprint/SCREEN-MAIN.md"


def test_criterion_revision_changes_with_intent_not_just_code(tmp_path):
    target = make_target(tmp_path)
    path = target / "blueprint/SCREEN-HOME.md"
    path.write_text("# S\n\n" + GOOD_AC, encoding="utf-8")
    sync(target)
    blueprint_id = read_managed(path.read_bytes())["drydock_blueprint_id"]
    before = Registry.load(target).latest(blueprint_id)["criteria"][0]
    path.write_bytes(path.read_bytes().replace(b"Intent: x", b"Intent: y"))
    sync(target)
    after = Registry.load(target).latest(blueprint_id)["criteria"][0]
    assert after["criterion_id"] == before["criterion_id"]
    assert after["revision_sha256"] != before["revision_sha256"]


def test_identical_local_ids_in_different_blueprints_stay_distinct():
    assert criterion_id("a", "AC-1") != criterion_id("b", "AC-1")


def test_duplicate_blueprint_ids_are_errors(tmp_path):
    target = make_target(tmp_path)
    sync(target)
    identity = read_managed((target / "blueprint/DATABASE.md").read_bytes())
    screen = target / "blueprint/SCREEN-HOME.md"
    screen.write_bytes(
        f"---\ndrydock_blueprint_id: {identity['drydock_blueprint_id']}\n---\n# S\n".encode()
    )
    with pytest.raises(SpecificationError, match="Duplicate Blueprint ID"):
        sync(target)


def test_replanned_file_without_metadata_keeps_its_identity(tmp_path):
    target = make_target(tmp_path)
    sync(target)
    path = target / "blueprint/SCREEN-HOME.md"
    identity = read_managed(path.read_bytes())["drydock_blueprint_id"]
    path.write_text("# Screen: Home\n\nRegenerated.\n", encoding="utf-8")
    assert sync(target).revised == [("blueprint/SCREEN-HOME.md", 2)]
    assert read_managed(path.read_bytes())["drydock_blueprint_id"] == identity


def test_concurrent_allocation_cannot_duplicate_ordinals(tmp_path):
    target = make_target(tmp_path)
    results: list = []
    errors: list = []

    def add(index: int) -> None:
        try:
            results.append(
                intake_ticket(
                    target,
                    "SCREEN-HOME",
                    f"# Change {index}\n\n{GOOD_AC}",
                    env=verified(),
                )
            )
        except Exception as exc:  # pragma: no cover - reported by the assertion
            errors.append(exc)

    threads = [threading.Thread(target=add, args=(index,)) for index in range(5)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert not errors
    registry = Registry.load(target)
    ordinals = [request["ordinal"] for request in registry.requests]
    assert sorted(ordinals) == [1, 2, 3, 4, 5]
    assert len({result.ticket_id for result in results}) == 5
    assert all(result.readiness == READY_TO_BUILD for result in results)
