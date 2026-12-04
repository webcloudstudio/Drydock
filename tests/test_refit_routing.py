"""Stage 6 committed ownership, related intake and explicit contract propagation."""

import json
from uuid import uuid4

import pytest
from test_refit_records import GOOD_AC, git, make_target, sync, verified

from drydock.build_plan import parse_build_plan
from drydock.errors import SpecificationError
from drydock.refit_routing import route_request
from drydock.refit_ticket import intake_ticket
from drydock.service_contracts import (
    changed_service_contracts,
    consumer_owed,
    consumption_snapshot,
    parse_service_contracts,
)
from drydock.specification_lineage import Registry


def service(provides=None, consumes=None):
    return (
        "\n## Service Contracts\n```json\n"
        + json.dumps({"schema_version": 1, "provides": provides or {}, "consumes": consumes or []})
        + "\n```\n\n## Programmatic Acceptance\n"
    )


SIGNATURE = {"input": {"name": "str"}, "output": {"value": "str"}}


def prepared(tmp_path):
    target = make_target(tmp_path)
    path = target / "blueprint/SCREEN-HOME.md"
    path.write_text(
        "# Home\n\n| Provides | GET /home/{id}, app home |\n| Description | Display home dashboard |\n"
        + GOOD_AC
    )
    sync(target)
    return target


def test_committed_catalog_route_method_url_rename_and_unresolved(tmp_path):
    target = prepared(tmp_path)
    for query in [
        "https://example.test:12/home/7?name=x",
        "GET /home/4",
        "app home",
        "SCREEN-HOME",
    ]:
        result = route_request(target, query)
        assert result["status"] == "matched", result
        assert result["candidates"][0]["path"] == "blueprint/SCREEN-HOME.md"
    assert route_request(target, "POST /home/4")["status"] == "new_core"
    assert route_request(target, "unrepresented capability")["status"] == "new_core"
    assert "plan a new Core" in route_request(target, "unrepresented capability")["next"]
    assert route_request(target, "home dashboard")["status"] == "ambiguous"
    # Uncommitted content and a tampered derived catalog cannot invent ownership.
    (target / "refit/catalog.json").write_text("{}")
    path = target / "blueprint/SCREEN-HOME.md"
    path.write_text(path.read_text().replace("/home/", "/other/"))
    assert route_request(target, "/other/4")["status"] == "new_core"
    assert route_request(target, "/home/4")["status"] == "matched"
    path.write_text(path.read_text().replace("/other/", "/home/"))
    path.rename(target / "blueprint/RENAMED.md")
    manifest = target / "MANIFEST.md"
    manifest.write_text(manifest.read_text().replace("SCREEN-HOME.md", "RENAMED.md"))
    sync(target)
    assert route_request(target, "/home/4")["candidates"][0]["path"] == "blueprint/RENAMED.md"
    assert len(Registry.load(target).revisions) == 2


def test_ambiguous_provider_and_measured_impact_are_not_arbitrary_ownership(tmp_path):
    target = prepared(tmp_path)
    database = target / "blueprint/DATABASE.md"
    database.write_text("# Other\n\n| Provides | GET /home/{id} |\n" + GOOD_AC)
    sync(target)
    result = route_request(target, "/home/4")
    assert result["status"] == "ambiguous" and len(result["candidates"]) == 2
    registry = Registry.load(target)
    core = registry.id_at_path("blueprint/SCREEN-HOME.md")
    criterion = registry.latest(core)["criteria"][0]
    directory = target / "refit/traces/example"
    directory.mkdir(parents=True)
    (directory / "measurement.json").write_text(
        json.dumps({
            "schema_version": 1,
            "core_id": core,
            **criterion,
            "observations": [{"elements": [{"path": "app.py", "symbol": "home"}]}],
        })
    )
    result = route_request(target, "app.py:home")
    assert result["status"] == "ambiguous"
    assert result["candidates"][0]["confidence"] == "POSSIBLE"
    assert route_request(target, "missing.py")["status"] == "new_core"


def test_related_request_produces_one_ticket_per_core_and_retry(tmp_path):
    target = prepared(tmp_path)
    request = str(uuid4())
    owners = [route_request(target, name)["candidates"][0] for name in ["SCREEN-HOME", "DATABASE"]]
    tickets = [
        intake_ticket(
            target,
            row["path"].removeprefix("blueprint/"),
            GOOD_AC,
            request_id=request,
            env=verified(),
        )
        for row in owners
    ]
    assert len({row.ticket_id for row in tickets}) == 2
    assert {row.request_id for row in tickets} == {request}
    for owner, ticket in zip(owners, tickets, strict=True):
        retried = intake_ticket(
            target,
            owner["path"].removeprefix("blueprint/"),
            GOOD_AC,
            request_id=request,
            env=verified(),
        )
        assert retried.ticket_id == ticket.ticket_id
    plan = parse_build_plan(target / "MANIFEST.md")
    assert plan.by_id()[tickets[0].story_id].depends == ("home",)
    assert plan.by_id()[tickets[1].story_id].depends == ("store",)


def service_target(tmp_path):
    target = make_target(tmp_path)
    provider = target / "blueprint/SERVICE.md"
    (target / "blueprint/DATABASE.md").rename(provider)
    manifest = target / "MANIFEST.md"
    manifest.write_text(manifest.read_text().replace("DATABASE.md", "SERVICE.md"))
    provider.write_text("# Service\n" + service({"lookup": SIGNATURE}) + GOOD_AC)
    sync(target)
    registry = Registry.load(target)
    provider_id = registry.id_at_path("blueprint/SERVICE.md")
    use = {"provider": provider_id, "revision": 1, "interface": "lookup"}
    consumer = target / "blueprint/SCREEN-HOME.md"
    consumer.write_text("# Consumer\n" + service(consumes=[use]) + GOOD_AC)
    manifest = target / "MANIFEST.md"
    manifest.write_text(
        manifest.read_text().replace(
            "implements: SCREEN-HOME.md",
            "implements: SCREEN-HOME.md\ndepends: store\ncontext: SERVICE.md",
        )
    )
    sync(target)
    return target, provider, consumer, use


def test_canonical_signature_and_strict_pins(tmp_path):
    assert not changed_service_contracts(
        {"lookup": SIGNATURE}, {"lookup": {"output": {"value": "str"}, "input": {"name": "str"}}}
    )
    assert changed_service_contracts({"lookup": SIGNATURE}, {}) == {"lookup"}
    for text in [
        service().replace('"schema_version": 1', '"schema_version": true'),
        service().replace('"provides": {}', '"provides": [], "provides": {}'),
        service(consumes=[{"provider": "x"}]),
    ]:
        with pytest.raises(SpecificationError):
            parse_service_contracts(text)
    target, provider, consumer, use = service_target(tmp_path)
    consumer.write_text(consumer.read_text().replace('"revision": 1', '"revision": 999'))
    sync(target)
    provider.write_text(provider.read_text() + "\nPrivate edit\n")
    sync(target)
    with pytest.raises(SpecificationError, match="committed revision"):
        from drydock.service_contracts import service_reset_ids

        service_reset_ids(
            parse_build_plan(target / "MANIFEST.md"), target / "blueprint", "SERVICE.md"
        )


def test_service_interface_propagation_private_changes_and_per_copy_consumption(tmp_path):
    from drydock.service_contracts import service_reset_ids

    target, provider, consumer, use = service_target(tmp_path)
    registry = Registry.load(target)
    consumer_id = registry.id_at_path("blueprint/SCREEN-HOME.md")
    versions = {identity: rows[-1]["revision"] for identity, rows in registry.revisions.items()}
    snapshot = {consumer_id: consumption_snapshot(target, registry, consumer_id, versions)}
    provider.write_text(provider.read_text() + "\nPrivate implementation edit\n")
    sync(target)
    plan = parse_build_plan(target / "MANIFEST.md")
    # DATABASE's special scoped adapter is separate; test represented services independent of names.
    assert service_reset_ids(plan, target / "blueprint", "SERVICE.md") == ("store",)
    registry = Registry.load(target)
    assert not consumer_owed(target, registry, consumer_id, versions, snapshot)
    provider.write_text(provider.read_text().replace('"value": "str"', '"value": "int"'))
    sync(target)
    assert service_reset_ids(plan, target / "blueprint", "SERVICE.md") == ("home", "store")
    registry = Registry.load(target)
    assert consumer_owed(target, registry, consumer_id, versions, snapshot)
    current = {identity: rows[-1]["revision"] for identity, rows in registry.revisions.items()}
    adopted = {consumer_id: consumption_snapshot(target, registry, consumer_id, current)}
    assert not consumer_owed(target, registry, consumer_id, current, adopted)
    assert consumer_owed(target, registry, consumer_id, current, snapshot)


def test_cli_route_is_json_read_only_and_no_provider(tmp_path, monkeypatch):
    from test_cli import run_cli

    root = tmp_path / "targets"
    target = prepared(root)
    monkeypatch.setenv("DRYDOCK_WORKSPACE", str(tmp_path))
    monkeypatch.setattr("drydock.llm.run_prompt", lambda *a, **kw: pytest.fail("model"))
    unselected = target / "blueprint/unselected.md"
    unselected.write_text("Operator change")
    before = git(target, "status", "--porcelain")
    head = git(target, "rev-parse", "HEAD")
    rc, out, err = run_cli("refit", "route", "Demo", "/home/3")
    assert rc == 0, out + err
    assert json.loads(out)["status"] == "matched"
    assert git(target, "status", "--porcelain") == before
    assert git(target, "rev-parse", "HEAD") == head
    assert run_cli("refit", "route", "Demo", "new")[0] == 0
    assert run_cli("refit", "route", "Demo", "home dashboard")[0] == 1
    assert run_cli("refit", "route", "Demo")[0] == 2
    assert run_cli("refit", "route", "Demo", "/home/3", "--ticket", "x")[0] == 2


def test_explicit_reference_preserves_real_prerequisite_and_invalid_reference_is_atomic(tmp_path):
    target = prepared(tmp_path)
    request = str(uuid4())
    first = intake_ticket(target, "DATABASE", GOOD_AC, request_id=request, env=verified())
    text = f"# Consumer change\n\n| Depends On | {first.ticket_id} |\n\n" + GOOD_AC
    second = intake_ticket(target, "SCREEN-HOME", text, request_id=request, env=verified())
    plan = parse_build_plan(target / "MANIFEST.md")
    assert set(plan.by_id()[second.story_id].depends) == {"home", first.story_id}
    history = (target / "refit/requests.jsonl").read_bytes()
    head = git(target, "rev-parse", "HEAD")
    with pytest.raises(SpecificationError, match="no executable"):
        intake_ticket(
            target,
            "SCREEN-HOME",
            "# Missing\n| Depends On | missing.md |\n" + GOOD_AC,
            env=verified(),
        )
    assert (target / "refit/requests.jsonl").read_bytes() == history
    assert git(target, "rev-parse", "HEAD") == head


def test_refit_schedules_only_changed_service_consumers(tmp_path):
    from drydock.refit import refit_target

    target, provider, consumer, use = service_target(tmp_path)
    # Refit's ordinary applied-source drift path must call the represented service adapter.
    from drydock.build_plan import AppliedSpecRecord, set_applied_specs
    from drydock.refit_records import authored_sha256

    def record():
        set_applied_specs(
            target / "MANIFEST.md",
            {
                "SERVICE.md": AppliedSpecRecord(
                    path="SERVICE.md",
                    sha256=authored_sha256(provider.read_bytes()),
                    commit=git(target, "rev-parse", "HEAD").strip(),
                    applied_by="store",
                    applied_at="2026-11-02",
                )
            },
        )

    record()
    provider.write_text(provider.read_text() + "\nPrivate implementation change\n")
    result = refit_target(target, runner=lambda *a, **kw: pytest.fail("model"))
    assert result.exit_code() == 0
    plan = parse_build_plan(target / "MANIFEST.md")
    assert plan.by_id()["store"].state == "pending"
    assert plan.by_id()["home"].state == "closed/verified"
    record()
    provider.write_text(provider.read_text().replace('"value": "str"', '"value": "int"'))
    assert refit_target(target, runner=lambda *a, **kw: pytest.fail("model")).exit_code() == 0
    assert parse_build_plan(target / "MANIFEST.md").by_id()["home"].state == "pending"


def exercise_connected_propagation(target, app, tmp_path):
    """Extend the permanent color/conflict/integration scenario through service propagation."""
    from test_refit_build import AC, color_runner

    from drydock.build_run import build_target
    from drydock.refit import refit_target
    from drydock.refit_build import BuildPublication, passing_states

    provider = target / "blueprint/SERVICE.md"
    provider.write_text(
        provider.read_text().replace(
            "# Product\n",
            "# Product\n\n| Provides | product value |\n" + service({"product value": SIGNATURE}),
            1,
        )
    )
    sync(target)
    registry = Registry.load(target)
    provider_id = registry.id_at_path("blueprint/SERVICE.md")
    use = {
        "provider": provider_id,
        "revision": registry.latest(provider_id)["revision"],
        "interface": "product value",
    }
    for name in ["CONSUMER", "UNRELATED"]:
        body = service(consumes=[use]) if name == "CONSUMER" else ""
        (target / f"blueprint/{name}.md").write_text(
            "# "
            + name
            + "\n"
            + body
            + AC.replace("from product import value", "from product import stable as value")
        )
    manifest = target / "MANIFEST.md"
    manifest.write_text(
        manifest.read_text().replace("blocks: 3", "blocks: 5")
        + """
## story 20: Consumer
id: consumer
summary: Consumer
type: service
phase: 2
block: 4
implements: CONSUMER.md
depends: product
state: pending

## story 21: Unrelated
id: unrelated
summary: Unrelated
type: service
phase: 2
block: 5
implements: UNRELATED.md
state: pending
"""
    )
    sync(target)
    assert route_request(target, "product value")["status"] == "matched"
    assert (
        build_target(
            "Demo", target, build_dir=app, runner=color_runner("red"), repair_attempts=0
        ).exit_code()
        == 0
    )
    registry = Registry.load(target)
    consumer_id = registry.id_at_path("blueprint/CONSUMER.md")
    # Keep a second continuing copy at this exact passing state to demonstrate per-copy
    # consumed signatures after the first copy has published a newer provider.
    lagging = tmp_path / "contract-lagging"
    git(tmp_path, "clone", "-q", str(app), str(lagging))
    assert (
        build_target(
            "Demo", target, build_dir=lagging, runner=color_runner("red"), repair_attempts=0
        ).exit_code()
        == 0
    )
    old = next(row for row in passing_states(target) if row["workspace"] == str(lagging))
    assert old["consumed_contracts"][consumer_id][0]["signature"] == SIGNATURE
    provider.write_text(provider.read_text().replace('"value": "str"', '"value": "int"'))
    assert refit_target(target, runner=lambda *a, **kw: pytest.fail("refit model")).exit_code() == 0
    plan = parse_build_plan(manifest)
    assert plan.by_id()["consumer"].state == "pending"
    assert plan.by_id()["unrelated"].state == "closed/verified"
    # Failed independent acceptance must retain old per-copy consumption and application.
    before = next(row for row in passing_states(target) if row["workspace"] == str(app))
    assert (
        build_target(
            "Demo", target, build_dir=app, runner=color_runner("wrong"), repair_attempts=0
        ).exit_code()
        == 1
    )
    assert next(row for row in passing_states(target) if row["workspace"] == str(app)) == before
    assert (
        build_target(
            "Demo", target, build_dir=app, runner=color_runner("red"), repair_attempts=0
        ).exit_code()
        == 0
    )
    current = next(row for row in passing_states(target) if row["workspace"] == str(app))
    assert current["consumed_contracts"][consumer_id][0]["signature"]["output"]["value"] == "int"
    assert next(row for row in passing_states(target) if row["workspace"] == str(lagging)) == old
    publication = BuildPublication(target, lagging)
    publication.reconcile_manifest()
    assert parse_build_plan(manifest).by_id()["consumer"].state == "pending"
    assert parse_build_plan(manifest).by_id()["unrelated"].state == "closed/verified"
    # No candidate was begun by the read/project operation; close its private environment.
    publication.close()
    assert (
        build_target(
            "Demo", target, build_dir=lagging, runner=color_runner("red"), repair_attempts=0
        ).exit_code()
        == 0
    )
    assert next(row for row in passing_states(target) if row["workspace"] == str(app)) == current
    assert (
        build_target(
            "Demo", target, build_dir=app, runner=lambda *a, **kw: pytest.fail("replay")
        ).exit_code()
        == 0
    )


def test_service_removed_interface_propagates_and_opaque_edges_remain_conservative(tmp_path):
    from drydock.service_contracts import service_reset_ids

    target, provider, consumer, use = service_target(tmp_path)
    provider.write_text(provider.read_text().replace(json.dumps({"lookup": SIGNATURE}), "{}"))
    sync(target)
    plan = parse_build_plan(target / "MANIFEST.md")
    assert service_reset_ids(plan, target / "blueprint", "SERVICE.md") == ("home", "store")
    # An unrepresented dependent cannot use absence of a signature as non-impact evidence.
    consumer.write_text("# Opaque consumer\n" + GOOD_AC)
    sync(target)
    assert service_reset_ids(plan, target / "blueprint", "SERVICE.md") == ("home", "store")


def test_blocked_route_never_admits_a_refit_owner_or_changes_blockers(tmp_path, monkeypatch):
    from test_cli import run_cli

    target = prepared(tmp_path / "targets")
    monkeypatch.setenv("DRYDOCK_WORKSPACE", str(tmp_path))
    blocker = target / "BLOCKERS.md"
    blocker.write_text("# Operator blocker, preserve exact bytes\n")
    before = blocker.read_bytes()
    monkeypatch.setattr("drydock.cli._admit_owner", lambda *a: pytest.fail("owner admission"))
    monkeypatch.setattr("drydock.cli._stop_target_dir", lambda *a: pytest.fail("stop gate"))
    rc, out, err = run_cli("refit", "route", "Demo", "/home/4")
    assert rc == 0, out + err
    assert json.loads(out)["status"] == "matched"
    assert blocker.read_bytes() == before
    assert not git(target, "ls-files", "--", "BLOCKERS.md")


def test_database_consumption_uses_existing_fingerprints_per_copy(tmp_path):
    from test_database_operations import _declaration

    target = make_target(tmp_path)
    database = target / "blueprint/DATABASE.md"
    original = _declaration().replace(
        "| Compatibility | unchanged |", "| Compatibility | rebuild |"
    )
    database.write_text(original)
    consumer = target / "blueprint/SCREEN-HOME.md"
    consumer.write_text(
        "# Caller\n## Database Interface\n- `FEATURE-RATE-002` — read: get - supplies: `date`, `currency` - returns: `id`\n\n## Programmatic Acceptance\n"
        + GOOD_AC
    )
    sync(target)
    registry = Registry.load(target)
    consumer_id = registry.id_at_path("blueprint/SCREEN-HOME.md")
    versions = {identity: rows[-1]["revision"] for identity, rows in registry.revisions.items()}
    snapshots = {consumer_id: consumption_snapshot(target, registry, consumer_id, versions)}
    assert snapshots[consumer_id][0]["revision"] == 1
    database.write_text(
        original.replace("| rate | TEXT NOT NULL | |", "| rate | VARCHAR(40) DEFAULT '0' | |")
    )
    sync(target)
    registry = Registry.load(target)
    assert not consumer_owed(target, registry, consumer_id, versions, snapshots)
    database.write_text(original.replace("| rate | TEXT |", "| rate | INTEGER |"))
    sync(target)
    registry = Registry.load(target)
    assert consumer_owed(target, registry, consumer_id, versions, snapshots)
    current = {identity: rows[-1]["revision"] for identity, rows in registry.revisions.items()}
    adopted = {consumer_id: consumption_snapshot(target, registry, consumer_id, current)}
    assert not consumer_owed(target, registry, consumer_id, current, adopted)
    assert consumer_owed(target, registry, consumer_id, current, snapshots)


@pytest.mark.parametrize("phase", ["prepared", "files", "application", "complete"])
def test_consumed_signature_publication_recovers_once(tmp_path, phase):
    from test_refit_build import Crash

    from drydock import build_git
    from drydock.acceptance import run_programmatic_acceptance
    from drydock.acceptance_status import classify_baseline, observe_empty_baseline
    from drydock.refit_build import BuildPublication

    target, provider, consumer, use = service_target(tmp_path)
    app = tmp_path / "app"
    publication = BuildPublication(target, app)
    (publication.candidate / "product.py").write_text("def f():\n    return 1\n")
    build_git.checkpoint(publication.candidate, "passing candidate")
    publication.begin(parse_build_plan(target / "MANIFEST.md").blocks)
    empty = observe_empty_baseline(
        publication.checks, target_dir=target, blueprint_dir=target / "blueprint"
    )
    publication.verification({
        check.check_id: classify_baseline(obs, check, empty=obs)
        for check, obs in zip(publication.checks, empty, strict=True)
    })
    results = run_programmatic_acceptance(
        publication.checks,
        build_dir=publication.candidate,
        target_dir=target,
        blueprint_dir=target / "blueprint",
    )
    assert publication.passes(results, {})
    publication.failpoint = lambda point: (_ for _ in ()).throw(Crash()) if point == phase else None
    with pytest.raises(Crash):
        publication.publish()
    publication.close()
    recovered = BuildPublication(target, app)
    registry = Registry.load(target)
    consumer_id = registry.id_at_path("blueprint/SCREEN-HOME.md")
    assert recovered.state["consumed_contracts"][consumer_id][0]["signature"] == SIGNATURE
    assert (
        recovered.state["consumed_contracts"] == recovered.state["last_step"]["consumed_contracts"]
    )
    assert not recovered.journal_path.exists()
    state = recovered.state
    recovered.close()
    second = BuildPublication(target, app)
    assert second.state == state
    second.close()


def test_inbox_routes_request_by_committed_provider_not_word_overlap(tmp_path):
    from drydock.refit import _match_source_ticket

    target = prepared(tmp_path)
    home = target / "blueprint/SCREEN-HOME.md"
    other = target / "blueprint/DATABASE.md"
    other.write_text(other.read_text() + "\nfilter home dashboard prefix ascending\n" * 5)
    sync(target)
    request = target / "blueprint/changes/request.md"
    text = "Change GET /home/7: add prefix filter.\n\n=== AC x ===\nclient.get('/other')\n=== END AC x ===\n"
    assert _match_source_ticket(request, text, home.parent) == "SCREEN-HOME.md"


def test_inbox_does_not_choose_ambiguous_or_unlisted_owners(tmp_path):
    from drydock.refit import _match_source_ticket

    target = prepared(tmp_path)
    database = target / "blueprint/DATABASE.md"
    database.write_text("# Other\n\n| Provides | GET /home/{id} |\n" + GOOD_AC)
    sync(target)
    request = target / "blueprint/changes/request.md"
    assert _match_source_ticket(request, "Change GET /home/7", database.parent) is None
    assert _match_source_ticket(request, "Change home dashboard", database.parent) is None
    assert (
        _match_source_ticket(request, "Amends: DATABASE.md\n\nChange data", database.parent)
        == "DATABASE.md"
    )


def test_inbox_routes_and_registers_new_request_to_provider(tmp_path):
    from test_refit import FakeRun, _make_response

    from drydock.normalized_ticket import parse_normalized_ticket
    from drydock.refit import refit_target

    target = prepared(tmp_path)
    changes = target / "blueprint/changes"
    changes.mkdir(exist_ok=True)
    (changes / "incoming.md").write_text("Change GET /home/7: add a filter.\n\n" + GOOD_AC)
    filename = "TICKET-001-Incoming.md"
    rows = f"## story 3: Filter\nid: ticket-001-filter\nimplements: changes/{filename}\nstate: pending\n"

    def runner(*args, **kwargs):
        return FakeRun(text=_make_response(filename, (changes / filename).read_text(), rows))

    result = refit_target(target, runner=runner, env=verified())
    assert result.exit_code() == 0, result
    ticket = changes / filename
    assert parse_normalized_ticket(ticket).amends == "SCREEN-HOME.md"
    registry = Registry.load(target)
    assert registry.requests[-1]["core_id"] == registry.id_at_path("blueprint/SCREEN-HOME.md")


def test_inbox_ambiguous_provider_stops_before_ticket_registration(tmp_path):
    from drydock.refit import refit_target

    target = prepared(tmp_path)
    database = target / "blueprint/DATABASE.md"
    database.write_text("# Other\n\n| Provides | GET /home/{id} |\n" + GOOD_AC)
    sync(target)
    changes = target / "blueprint/changes"
    changes.mkdir(exist_ok=True)
    (changes / "incoming.md").write_text("Change GET /home/7.\n\n" + GOOD_AC)
    result = refit_target(
        target, runner=lambda *a, **k: pytest.fail("unexpected model"), env=verified()
    )
    assert result.exit_code() == 1
    assert "ownership catalog" in result.drift_errors[0]
    assert not list(changes.glob("TICKET-*.md"))
    assert not Registry.load(target).requests


def test_first_refit_bootstraps_catalog_before_routing_inbox(tmp_path):
    from test_refit import FakeRun, _make_response

    from drydock.normalized_ticket import parse_normalized_ticket
    from drydock.refit import refit_target

    target = make_target(tmp_path)
    home = target / "blueprint/SCREEN-HOME.md"
    home.write_text("# Home\n\n| Provides | GET /home/{id} |\n" + GOOD_AC)
    changes = target / "blueprint/changes"
    changes.mkdir(exist_ok=True)
    (changes / "incoming.md").write_text("Change GET /home/7.\n\n" + GOOD_AC)
    filename = "TICKET-001-Incoming.md"
    rows = f"## story 3: Filter\nid: ticket-001-filter\nimplements: changes/{filename}\nstate: pending\n"

    def runner(*args, **kwargs):
        return FakeRun(text=_make_response(filename, (changes / filename).read_text(), rows))

    result = refit_target(target, runner=runner, env=verified())
    assert result.exit_code() == 0, result
    assert parse_normalized_ticket(changes / filename).amends == "SCREEN-HOME.md"


SPLIT_REQUEST = (
    "# Strict filter\n\nBoth GET /home/7 and GET /other/3 accept `strict=true`.\n\n"
    "=== AC home ===\nIntent: home\nclient.get('/home/7?strict=true')\n=== END AC home ===\n\n"
    "=== AC other ===\nIntent: other\nurl = '/other/3?x=1'\n=== END AC other ===\n"
)


def _two_owner_target(tmp_path):
    target = prepared(tmp_path)
    database = target / "blueprint/DATABASE.md"
    database.write_text("# Other\n\n| Provides | GET /other/{id} |\n" + GOOD_AC)
    sync(target)
    changes = target / "blueprint/changes"
    changes.mkdir(exist_ok=True)
    return target, changes


def test_inbox_splits_free_form_request_one_ticket_per_owner(tmp_path):
    from drydock.normalized_ticket import parse_normalized_ticket
    from drydock.refit import _normalize_source_tickets

    target, changes = _two_owner_target(tmp_path)
    (changes / "strict.md").write_text(SPLIT_REQUEST)
    items, errors = _normalize_source_tickets(changes, target / "blueprint")
    assert not errors
    tickets = {parse_normalized_ticket(i.ticket).amends: i.ticket for i in items}
    assert set(tickets) == {"DATABASE.md", "SCREEN-HOME.md"}
    home = tickets["SCREEN-HOME.md"].read_text()
    other = tickets["DATABASE.md"].read_text()
    assert "=== AC home ===" in home and "=== AC other ===" not in home
    assert "=== AC other ===" in other and "=== AC home ===" not in other
    assert "GET /other/3" in home and "## Split Scope" in home
    home_id = parse_normalized_ticket(tickets["SCREEN-HOME.md"]).ticket_id
    assert home_id in other
    refs = {
        parse_normalized_ticket(t).drydock_fields["drydock_source_ref"] for t in tickets.values()
    }
    assert {ref.split("@")[1] for ref in refs} == {"DATABASE.md", "SCREEN-HOME.md"}
    assert len({ref.split("@")[0] for ref in refs}) == 1
    again, _ = _normalize_source_tickets(changes, target / "blueprint")
    assert not again


def test_inbox_split_stops_when_an_ac_names_no_single_owner(tmp_path):
    from drydock.refit import _normalize_source_tickets

    target, changes = _two_owner_target(tmp_path)
    text = SPLIT_REQUEST.replace("url = '/other/3?x=1'", "assert True")
    (changes / "strict.md").write_text(text)
    items, errors = _normalize_source_tickets(changes, target / "blueprint")
    assert "exactly one owning Blueprint" in errors[0]
    assert not list(changes.glob("TICKET-*.md"))


SCHEMA_REQUEST = (
    "# Source\n\nAdd a `source` column to the rates table. GET /home/7 accepts `include=source`.\n\n"
    "=== AC home ===\nIntent: home\nclient.get('/home/7?include=source')\n=== END AC home ===\n"
)


def test_inbox_schema_change_also_routes_to_database_owner(tmp_path):
    from drydock.normalized_ticket import parse_normalized_ticket
    from drydock.refit import _normalize_source_tickets

    target, changes = _two_owner_target(tmp_path)
    (changes / "source.md").write_text(SCHEMA_REQUEST)
    items, errors = _normalize_source_tickets(changes, target / "blueprint")
    assert not errors
    tickets = {parse_normalized_ticket(i.ticket).amends: i.ticket for i in items}
    assert set(tickets) == {"DATABASE.md", "SCREEN-HOME.md"}
    assert "=== AC home ===" in tickets["SCREEN-HOME.md"].read_text()
    assert "=== AC home ===" not in tickets["DATABASE.md"].read_text()


def test_inbox_behavior_only_request_does_not_route_to_database(tmp_path):
    from drydock.normalized_ticket import parse_normalized_ticket
    from drydock.refit import _normalize_source_tickets

    target, changes = _two_owner_target(tmp_path)
    text = SCHEMA_REQUEST.replace("Add a `source` column to the rates table. ", "")
    (changes / "source.md").write_text(text)
    items, errors = _normalize_source_tickets(changes, target / "blueprint")
    assert not errors
    assert [parse_normalized_ticket(i.ticket).amends for i in items] == ["SCREEN-HOME.md"]


def test_inbox_schema_ac_seeding_the_store_goes_to_behavior_owner(tmp_path):
    """RS-09: an AC that names DATABASE.md (store seed) and one behavior owner proves behavior."""
    from drydock.normalized_ticket import parse_normalized_ticket
    from drydock.refit import _normalize_source_tickets

    target, changes = _two_owner_target(tmp_path)
    text = SCHEMA_REQUEST.replace(
        "client.get('/home/7?include=source')",
        "seed = '/other/3'\nclient.get('/home/7?include=source')",
    )
    (changes / "source.md").write_text(text)
    items, errors = _normalize_source_tickets(changes, target / "blueprint")
    assert not errors
    tickets = {parse_normalized_ticket(i.ticket).amends: i.ticket for i in items}
    assert set(tickets) == {"DATABASE.md", "SCREEN-HOME.md"}
    assert "=== AC home ===" in tickets["SCREEN-HOME.md"].read_text()
    assert "=== AC home ===" not in tickets["DATABASE.md"].read_text()


def test_split_database_ticket_without_ac_shares_sibling_readiness(tmp_path):
    """RS-10: the AC-less DATABASE split ticket is gated by its sibling's criteria, not parked."""
    from drydock.normalized_ticket import parse_normalized_ticket
    from drydock.refit import _normalize_source_tickets
    from drydock.refit_ticket import verify_ticket

    target, changes = _two_owner_target(tmp_path)
    (changes / "source.md").write_text(SCHEMA_REQUEST)
    items, _ = _normalize_source_tickets(changes, target / "blueprint")
    tickets = {parse_normalized_ticket(i.ticket).amends: i.ticket for i in items}
    env = verified()
    db_state, db_reason = verify_ticket(tickets["DATABASE.md"], target, env)
    home_state, _ = verify_ticket(tickets["SCREEN-HOME.md"], target, env)
    assert db_state == home_state
    assert "split sibling" in db_reason and "no acceptance criteria" not in db_reason


def test_unsplit_ticket_without_ac_stays_proposed(tmp_path):
    from drydock.refit import _normalize_source_tickets
    from drydock.refit_ticket import PROPOSED, verify_ticket

    target, changes = _two_owner_target(tmp_path)
    (changes / "plain.md").write_text("# Plain\n\nChange GET /home/7 wording.\n")
    items, _ = _normalize_source_tickets(changes, target / "blueprint")
    assert verify_ticket(items[0].ticket, target, verified()) == (
        PROPOSED,
        "no acceptance criteria",
    )


def _split_manifest(target, db_ticket, home_ticket, *, blocks=False):
    from drydock.manifest import DrydockManifest

    def row(n, block_id, ticket, depends=""):
        block = f"block: {n}\n" if blocks else ""
        return (
            f"## story {n}: {block_id}\nid: {block_id}\nsummary: {block_id}\n{block}"
            f"implements: changes/{ticket.name}\ncontext: ARCHITECTURE.md\n"
            f"depends: {depends}\ninstructions: |\n  do {block_id}\nstate: pending\n"
        )

    text = (
        "# MANIFEST: Demo\n\n" + row(1, "db", db_ticket) + "\n" + row(2, "home", home_ticket, "db")
    )
    path = target / "MANIFEST.md"
    path.write_text(text)
    return DrydockManifest.parse(text, source=path, compatibility=True), path


def test_acless_database_split_story_folds_into_behavior_story(tmp_path):
    """RS-11: the AC-less DATABASE split story merges into the sibling story carrying the AC."""
    from drydock.normalized_ticket import parse_normalized_ticket
    from drydock.plan_verify import stories_without_criteria
    from drydock.refit import _fold_database_split_stories, _normalize_source_tickets

    target, changes = _two_owner_target(tmp_path)
    (changes / "source.md").write_text(SCHEMA_REQUEST)
    items, _ = _normalize_source_tickets(changes, target / "blueprint")
    tickets = {parse_normalized_ticket(i.ticket).amends: i.ticket for i in items}
    graph, path = _split_manifest(target, tickets["DATABASE.md"], tickets["SCREEN-HOME.md"])
    _fold_database_split_stories(graph, path)
    stories = [n for n in graph.blocks if n.block_type == "story"]
    assert [n.block_id for n in stories] == ["home"]
    home = stories[0]
    implements = home.fields["implements"]
    assert set(implements) == {
        f"changes/{tickets['DATABASE.md'].name}",
        f"changes/{tickets['SCREEN-HOME.md'].name}",
    }
    assert home.depends == ()
    assert "do db" in home.fields["instructions"] and "do home" in home.fields["instructions"]
    criteria = {name: (1 if "HOME" in name else 0) for name in implements}
    assert not stories_without_criteria([("home", tuple(implements))], criteria)


def test_folded_database_split_leaves_contiguous_computed_blocks(tmp_path):
    """RS-12: folding away the DATABASE story's block renumbers later blocks from 1."""
    from drydock.normalized_ticket import parse_normalized_ticket
    from drydock.refit import _fold_database_split_stories, _normalize_source_tickets

    target, changes = _two_owner_target(tmp_path)
    (changes / "source.md").write_text(SCHEMA_REQUEST)
    items, _ = _normalize_source_tickets(changes, target / "blueprint")
    tickets = {parse_normalized_ticket(i.ticket).amends: i.ticket for i in items}
    graph, path = _split_manifest(
        target, tickets["DATABASE.md"], tickets["SCREEN-HOME.md"], blocks=True
    )
    _fold_database_split_stories(graph, path)
    assert [(n.block_id, n.block) for n in graph.blocks if n.block_type == "story"] == [("home", 1)]


def test_database_change_set_with_its_own_ac_still_rides_with_its_feature(tmp_path):
    """RS-14: the change set carries its own store AC and still builds in the feature's step."""
    from drydock.normalized_ticket import parse_normalized_ticket
    from drydock.refit import _fold_database_split_stories, _normalize_source_tickets

    target, changes = _two_owner_target(tmp_path)
    (changes / "source.md").write_text(SCHEMA_REQUEST)
    items, _ = _normalize_source_tickets(changes, target / "blueprint")
    tickets = {parse_normalized_ticket(i.ticket).amends: i.ticket for i in items}
    db = tickets["DATABASE.md"]
    db.write_text(db.read_text() + "\n" + GOOD_AC)
    graph, path = _split_manifest(target, db, tickets["SCREEN-HOME.md"])
    _fold_database_split_stories(graph, path)
    assert [n.block_id for n in graph.blocks if n.block_type == "story"] == ["home"]


def test_folded_database_split_story_passes_the_block_scheduler(tmp_path):
    """RS-13: the folded two-ticket story survives ``optimize_build_blocks`` (plan_graph)."""
    from drydock.manifest import DrydockManifest
    from drydock.manifest_edit import optimize_build_blocks
    from drydock.normalized_ticket import parse_normalized_ticket
    from drydock.refit import _fold_database_split_stories, _normalize_source_tickets

    target, changes = _two_owner_target(tmp_path)
    (changes / "source.md").write_text(SCHEMA_REQUEST)
    items, _ = _normalize_source_tickets(changes, target / "blueprint")
    tickets = {parse_normalized_ticket(i.ticket).amends: i.ticket for i in items}
    _, path = _split_manifest(
        target, tickets["DATABASE.md"], tickets["SCREEN-HOME.md"], blocks=True
    )
    text = path.read_text().replace("block: ", "type: service\nkind: capability\nphase: 1\nblock: ")
    path.write_text(text)
    graph = DrydockManifest.parse(text, source=path, compatibility=True)
    _fold_database_split_stories(graph, path)
    graph.set_metadata(blocks="1")
    graph.save()
    optimize_build_blocks(path, pending_only=True)
    assert "TICKET-001-Source-DATABASE.md, changes/TICKET-002" in path.read_text()


def test_unrelated_multi_specification_story_is_still_refused():
    from drydock.plan_graph import folded_database_split

    assert folded_database_split([
        "changes/TICKET-004-Uat-Rates-Source-DATABASE.md",
        "changes/TICKET-005-Uat-Rates-Source-FEATURE-API-Rates.md",
    ])
    assert not folded_database_split([
        "changes/TICKET-004-Other-DATABASE.md",
        "changes/TICKET-005-Uat-FEATURE-API-Rates.md",
    ])
    assert not folded_database_split(["FEATURE-A.md", "FEATURE-B.md"])
    assert not folded_database_split([
        "changes/TICKET-001-X-DATABASE.md",
        "changes/TICKET-002-X-A.md",
        "changes/TICKET-003-X-B.md",
    ])


# ── Frozen regression: build/prose-database-interface-no-repository (DFS-003) ──────


def _companion_target(tmp_path, *, database: bool, transform=lambda text: text):
    from regression_cases import load_case

    case = load_case("build", "prose-database-interface-no-repository")
    target = make_target(tmp_path)
    if not database:
        (target / "blueprint/DATABASE.md").unlink()
    # The registry admits Manifest-implemented Blueprints; the parse is path-independent.
    companion = target / "blueprint/SCREEN-HOME.md"
    companion.write_text(transform((case.dir / "inputs/001-duplicate-groups-us1.md").read_text()))
    sync(target)
    registry = Registry.load(target)
    identity = registry.id_at_path("blueprint/SCREEN-HOME.md")
    versions = {key: rows[-1]["revision"] for key, rows in registry.revisions.items()}
    return target, registry, identity, versions


def test_prose_database_interface_pins_nothing_without_a_repository(tmp_path):
    """DupFind_speckit 20261204.143747: the committed companion says in prose that no database is
    used; the Target declares no DATABASE.md, and build halted before its first agent call."""
    target, registry, identity, versions = _companion_target(tmp_path, database=False)
    snapshot = consumption_snapshot(target, registry, identity, versions)
    assert snapshot == []
    # The next consumer of the pin, the revision selector, accepts it.
    assert not consumer_owed(target, registry, identity, versions, {identity: snapshot})


def test_prose_database_interface_still_rejected_with_a_repository(tmp_path):
    target, registry, identity, versions = _companion_target(tmp_path, database=True)
    with pytest.raises(SpecificationError, match="states no entry"):
        consumption_snapshot(target, registry, identity, versions)


def test_malformed_database_interface_entry_rejected_without_a_repository(tmp_path):
    target, registry, identity, versions = _companion_target(
        tmp_path,
        database=False,
        transform=lambda text: text.replace(
            "No database operations are required;", "- reads files only;"
        ),
    )
    with pytest.raises(SpecificationError, match="malformed"):
        consumption_snapshot(target, registry, identity, versions)
