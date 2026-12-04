"""Connected intake/build/publication scenarios; only private repositories and fake agents."""

import pytest
from test_build_run import FakeResult, _setup
from test_refit_records import git, sync, verified

from drydock.build_plan import parse_build_plan
from drydock.build_run import build_target
from drydock.errors import SpecificationError
from drydock.refit_build import BuildPublication, files, passing_states
from drydock.refit_records import read_records
from drydock.refit_ticket import intake_ticket

AC = "=== AC value ===\nIntent: Product value\nfrom product import value\nassert value() == 1\n=== END AC value ===\n"
MANIFEST = """# MANIFEST: Demo
state: approved
blocks: 1

## story 1: Product
id: product
summary: Product
type: service
phase: 1
block: 1
implements: SERVICE.md
state: pending
"""


def setup(tmp_path, *, acceptance=AC):
    target, app = _setup(tmp_path, manifest=MANIFEST)
    (target / "blueprint/SERVICE.md").write_text("# Product\n" + acceptance)
    git(target, "init", "-q")
    git(target, "config", "user.email", "t@example.com")
    git(target, "config", "user.name", "T")
    git(target, "add", "-A")
    git(target, "commit", "-qm", "init")
    sync(target, verified())
    return target, app


def runner(value=1):
    def run(prompt, working_directory, **kwargs):
        (working_directory / "product.py").write_text(f"def value():\n    return {value}\n")
        return FakeResult(text="RESULT: SUCCESS\nSUMMARY: Product implemented")

    return run


def test_connected_intake_candidate_pass_fail_and_independent_copy(tmp_path):
    target, app = setup(tmp_path)
    result = build_target("Demo", target, build_dir=app, runner=runner(), repair_attempts=0)
    assert result.exit_code() == 0
    state = passing_states(target)[0]
    assert state["last_passing_commit"] == git(app, "rev-parse", "HEAD").strip()
    assert len(state["applied"]) == 1
    baseline = files(app)

    def unexpected_replay(*args, **kwargs):
        pytest.fail("current passing copy replayed completed work")

    assert build_target("Demo", target, build_dir=app, runner=unexpected_replay).exit_code() == 0
    assert passing_states(target)[0] == state
    ticket = intake_ticket(target, "SERVICE", "Keep value\n" + AC, env=verified())
    failed = build_target("Demo", target, build_dir=app, runner=runner(2), repair_attempts=0)
    assert failed.exit_code() == 1
    assert files(app) == baseline
    assert passing_states(target)[0] == state
    assert ticket.ticket_id not in state["applied"]
    assert read_records(target / "refit/criteria.jsonl")[-1]["kind"] == "execution"
    assert any(
        row["outcome"] == "FAIL"
        for row in read_records(target / "refit/criteria.jsonl")
        if row["kind"] == "execution"
    )
    passed = build_target("Demo", target, build_dir=app, runner=runner(), repair_attempts=0)
    assert passed.exit_code() == 0
    updated = passing_states(target)[0]
    assert ticket.ticket_id in updated["applied"]
    assert any(
        row["kind"] == "existing_behavior" and row["is_existing_behavior"]
        for row in read_records(target / "refit/criteria.jsonl")
    )
    clone = tmp_path / "clone"
    git(tmp_path, "clone", "-q", str(app), str(clone))
    second = BuildPublication(target, clone)
    assert second.build_id != state["build_id"]
    assert second.state["last_passing_commit"] is None
    assert second.state["applied"] == {}
    caught_up = build_target("Demo", target, build_dir=clone, runner=runner(), repair_attempts=0)
    assert caught_up.exit_code() == 0
    states = {row["build_id"]: row for row in passing_states(target)}
    assert states[state["build_id"]] == updated
    assert states[second.build_id]["applied"] == updated["applied"]
    assert states[second.build_id]["last_passing_commit"] is not None


def test_candidate_acceptance_ignores_timestamp_cache_in_checks_and_children(tmp_path):
    import os
    import py_compile
    from pathlib import Path

    target, app = setup(tmp_path)
    assert (
        build_target("Demo", target, build_dir=app, runner=runner(), repair_attempts=0).exit_code()
        == 0
    )
    baseline = passing_states(target)[0]
    original = (app / "product.py").read_bytes()
    operator_cache = Path(py_compile.compile(str(app / "product.py"), doraise=True))
    operator_bytes = operator_cache.read_bytes()
    child_ac = """
=== AC child_value ===
Intent: Child Python observes the actual product value
import subprocess
import sys
result = subprocess.run(
    [sys.executable, "-c", "from product import value; print(value())"],
    capture_output=True, text=True, check=True,
)
assert result.stdout.strip() == "1"
=== END AC child_value ===
"""
    intake_ticket(target, "SERVICE", "Keep value\n" + AC + child_ac, env=verified())

    def replace_preserving_cache(prompt, working_directory, **kwargs):
        product = working_directory / "product.py"
        cache = Path(
            py_compile.compile(
                str(product),
                doraise=True,
                invalidation_mode=py_compile.PycInvalidationMode.TIMESTAMP,
            )
        )
        timestamp = product.stat()
        changed = product.read_bytes().replace(b"return 1", b"return 2")
        assert changed != original and len(changed) == timestamp.st_size
        product.write_bytes(changed)
        os.utime(product, ns=(timestamp.st_atime_ns, timestamp.st_mtime_ns))
        assert product.stat().st_mtime_ns == timestamp.st_mtime_ns and cache.is_file()
        return FakeResult(text="RESULT: SUCCESS\nSUMMARY: Candidate written")

    failed = build_target(
        "Demo",
        target,
        build_dir=app,
        runner=replace_preserving_cache,
        repair_attempts=0,
    )
    assert failed.exit_code() == 1
    assert (app / "product.py").read_bytes() == original
    assert passing_states(target)[0] == baseline
    results = {result.intent: result for step in failed.steps for result in step.acceptance}
    assert not results["Product value"].passed
    assert not results["Child Python observes the actual product value"].passed
    assert operator_cache.read_bytes() == operator_bytes
    assert not _candidates(app)

    passed = build_target("Demo", target, build_dir=app, runner=runner(), repair_attempts=0)
    assert passed.exit_code() == 0
    assert (app / "product.py").read_bytes() == original
    assert len(passing_states(target)[0]["applied"]) == len(baseline["applied"]) + 1
    assert operator_cache.read_bytes() == operator_bytes


class Crash(BaseException):
    pass


@pytest.mark.parametrize("phase", ["prepared", "files", "application", "complete"])
def test_publication_recovery_completes_evidenced_pass_once(tmp_path, phase):
    target, app = setup(tmp_path)
    publication = BuildPublication(target, app)
    (publication.candidate / "product.py").write_text("def value(): return 1\n")
    from drydock import build_git

    build_git.checkpoint(publication.candidate, "passing candidate")
    publication.begin(parse_build_plan(target / "MANIFEST.md").blocks)
    from drydock.acceptance import run_programmatic_acceptance
    from drydock.acceptance_status import classify_baseline, observe_empty_baseline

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
    recovered = BuildPublication(target, app)
    assert recovered.state["last_passing_commit"] == git(app, "rev-parse", "HEAD").strip()
    assert len(recovered.state["applied"]) == 1
    assert not recovered.journal_path.exists()


def _bind_spec_kit_sources(tmp_path, target):
    import json

    from test_speckit import _tree

    from drydock.speckit import INDEX_FILENAME, admit

    tree = admit(_tree(tmp_path / "spec-kit", farewell=False))
    (target / INDEX_FILENAME).write_text(
        json.dumps({"root": str(tree.root), "digests": tree.digests})
    )
    return tree.root / "specs/001-greeter/spec.md"


def test_prepared_publication_discards_stale_external_pins_on_recovery(tmp_path):
    from drydock.speckit import SpecKitDrift, build_pins

    target, app = setup(tmp_path)
    spec = _bind_spec_kit_sources(tmp_path, target)
    publication = BuildPublication(target, app, source_pins=build_pins(target))
    (publication.candidate / "product.py").write_text("def value(): return 1\n")
    from drydock import build_git

    build_git.checkpoint(publication.candidate, "passing candidate")
    publication.begin(parse_build_plan(target / "MANIFEST.md").blocks)
    from drydock.acceptance import run_programmatic_acceptance
    from drydock.acceptance_status import classify_baseline, observe_empty_baseline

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
    before_app = files(app)
    before_manifest = (target / "MANIFEST.md").read_bytes()
    before_ledger = (target / "refit/criteria.jsonl").read_bytes()

    def interrupt_prepared(phase):
        if phase == "prepared":
            raise Crash()

    publication.failpoint = interrupt_prepared
    with pytest.raises(Crash):
        publication.publish()
    spec.write_text(spec.read_text() + "\nEdited while awaiting publication.\n")
    with pytest.raises(SpecKitDrift, match="spec.md"):
        BuildPublication(target, app)

    assert files(app) == before_app
    assert (target / "MANIFEST.md").read_bytes() == before_manifest
    assert (target / "refit/criteria.jsonl").read_bytes() == before_ledger
    assert not publication.journal_path.exists()
    assert not publication.active_path.exists()


def test_versioned_scope_reset_rolls_back_manifest_after_source_drift(tmp_path):
    from drydock.speckit import SpecKitDrift

    target, app = setup(tmp_path)
    spec = _bind_spec_kit_sources(tmp_path, target)
    result = build_target("Demo", target, build_dir=app, runner=runner(), repair_attempts=0)
    assert result.exit_code() == 0
    manifest = target / "MANIFEST.md"
    accepted_manifest = manifest.read_bytes()
    accepted_product = files(app)
    accepted_states = passing_states(target)
    accepted_ledger = (target / "refit/criteria.jsonl").read_bytes()
    callbacks = []

    def edit_after_reset(message):
        if message.startswith("run: "):
            callbacks.append(message)
            assert parse_build_plan(manifest).by_id()["product"].state == "pending"
            spec.write_text(spec.read_text() + "\nEdit after reset.\n")

    def unexpected_runner(*args, **kwargs):
        pytest.fail("A drifted reset invoked the runner")

    with pytest.raises(SpecKitDrift, match="spec.md"):
        build_target(
            "Demo",
            target,
            build_dir=app,
            story_id="product",
            reset=True,
            runner=unexpected_runner,
            on_text=edit_after_reset,
        )

    assert callbacks
    assert manifest.read_bytes() == accepted_manifest
    assert files(app) == accepted_product
    assert passing_states(target) == accepted_states
    assert (target / "refit/criteria.jsonl").read_bytes() == accepted_ledger


def test_concurrent_application_write_preserved_and_refused(tmp_path):
    target, app = setup(tmp_path)
    publication = BuildPublication(target, app)
    publication.begin(parse_build_plan(target / "MANIFEST.md").blocks)
    (app / "operator.txt").write_text("preserve")
    publication.measured_files = files(publication.candidate)
    with pytest.raises(SpecificationError, match="changed concurrently"):
        publication.publish()
    assert (app / "operator.txt").read_text() == "preserve"
    assert publication.state["last_passing_commit"] is None


def test_private_failure_restores_ignored_outputs_and_retains_failed_commit(tmp_path):
    target, app = setup(tmp_path)
    app.mkdir()
    (app / ".env").write_text("original")
    publication = BuildPublication(target, app)
    publication.begin(parse_build_plan(target / "MANIFEST.md").blocks)
    (publication.candidate / ".env").write_text("changed")
    (publication.candidate / "new.log").write_text("failed output")
    publication.restore_attempt()
    assert (publication.candidate / ".env").read_text() == "original"
    assert not (publication.candidate / "new.log").exists()
    assert (app / ".env").read_text() == "original"


def test_interrupted_candidate_restores_manifest_without_applying_work(tmp_path):
    target, app = setup(tmp_path)
    publication = BuildPublication(target, app)
    previous = (target / "MANIFEST.md").read_bytes()
    publication.begin(parse_build_plan(target / "MANIFEST.md").blocks)
    from drydock.manifest_edit import batch_set_block_fields

    publication.manifest_update(
        lambda path: batch_set_block_fields(path, {"product": {"state": "closed/verified"}})
    )
    assert (target / "MANIFEST.md").read_bytes() != previous
    resumed = BuildPublication(target, app)
    assert (target / "MANIFEST.md").read_bytes() == previous
    assert resumed.state["last_passing_commit"] is None
    assert not (app / "product.py").exists()


def test_new_attempt_refuses_to_erase_concurrent_operator_manifest(tmp_path):
    target, app = setup(tmp_path)
    publication = BuildPublication(target, app)
    publication.begin(parse_build_plan(target / "MANIFEST.md").blocks)
    manifest = target / "MANIFEST.md"
    manifest.write_text(manifest.read_text() + "\nOperator content\n")
    with pytest.raises(SpecificationError, match="Manifest changed concurrently"):
        BuildPublication(target, app)
    assert "Operator content" in manifest.read_text()


def test_step_store_change_publishes(tmp_path):
    """A step may change the database (new table, data); publication carries it forward."""
    import sqlite3

    target, app = setup(tmp_path)
    app.mkdir()
    store = app / "app.db"
    with sqlite3.connect(store) as connection:
        connection.execute("CREATE TABLE original(value TEXT)")

    def mutate(prompt, working_directory, **kwargs):
        with sqlite3.connect(working_directory / "app.db") as connection:
            connection.execute("CREATE TABLE feature(value TEXT)")
        return runner()(prompt, working_directory, **kwargs)

    build_target("Demo", target, build_dir=app, runner=mutate, repair_attempts=0)
    with sqlite3.connect(store) as connection:
        tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master")}
    assert "feature" in tables


@pytest.mark.parametrize(
    ("body", "status"),
    [
        ("assert 1 == 1", "ALWAYS_PASSES"),
        (
            "import subprocess, sys\n"
            "p = subprocess.run([sys.executable, 'fxrates.py'], capture_output=True)\n"
            "assert p.returncode == 2\n"
            "assert p.stdout == b''\n"
            "assert p.stderr",
            "PREBUILD_PASSES",
        ),
    ],
)
@pytest.mark.parametrize("has_proof", [True, False])
def test_nonprobative_criterion_is_reported_and_cannot_supply_publication_proof(
    tmp_path, body, status, has_proof
):
    check = f"=== AC weak ===\nIntent: Weak check\n{body}\n=== END AC weak ===\n"
    target, app = setup(tmp_path, acceptance=(AC if has_proof else "") + check)
    output = []

    def implement(prompt, working_directory, **kwargs):
        # The false prepass also goes red after Build. It still cannot decide publication.
        (working_directory / "fxrates.py").write_text("print('product ran')\n")
        return runner()(prompt, working_directory, **kwargs)

    result = build_target(
        "Demo", target, build_dir=app, runner=implement, repair_attempts=0, on_text=output.append
    )
    assert any(
        "weak (" in message and f"{status}; excluded from publication proof" in message
        for message in output
    )
    assert result.exit_code() == (0 if has_proof else 1)
    assert (app / "product.py").exists() == has_proof
    if not has_proof:
        assert "No usable publication proof" in "\n".join(output)


def test_required_zero_case_result_cannot_publish_a_baseline(tmp_path, monkeypatch):
    import drydock.build_run as build_run

    target, app = setup(tmp_path)
    monkeypatch.setattr(build_run, "run_programmatic_acceptance", lambda checks, **kwargs: ())
    result = build_target("Demo", target, build_dir=app, runner=runner(), repair_attempts=0)
    assert result.exit_code() == 1
    assert passing_states(target)[0]["last_passing_commit"] is None
    assert not (app / "product.py").exists()


def test_resource_environment_maps_owned_paths_and_restores_parent(tmp_path, monkeypatch):
    import os

    target, app = setup(tmp_path)
    publication = BuildPublication(target, app)
    monkeypatch.setenv("DATABASE_PATH", str(app / "data/app.db"))
    before = os.environ["DATABASE_PATH"]
    with publication.resource_environment():
        assert os.environ["DATABASE_PATH"] == str(publication.candidate / "data/app.db")
    assert os.environ["DATABASE_PATH"] == before
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "external.db"))
    with pytest.raises(SpecificationError, match="external SQLite store"):
        with publication.resource_environment():
            pytest.fail("external resource was admitted")


def test_legacy_unfixable_remains_terminal_before_any_model(tmp_path):
    from drydock.acceptance import parse_programmatic_acceptance_text
    from drydock.acceptance_status import (
        STATUS_UNFIXABLE,
        CriterionStatus,
        code_digest,
        record_baseline_status,
    )
    from drydock.build_lineage import now

    target, app = setup(tmp_path)
    (check,) = parse_programmatic_acceptance_text(AC, source="SERVICE.md")
    record_baseline_status(
        target / "evidence",
        {"value": CriterionStatus(STATUS_UNFIXABLE, "unfixable", code_digest(check.code), now())},
    )

    def forbidden(*args, **kwargs):
        pytest.fail("terminal criterion re-entered model repair")

    with pytest.raises(SpecificationError, match="terminal UNFIXABLE"):
        build_target("Demo", target, build_dir=app, runner=forbidden)
    assert passing_states(target)[0]["last_passing_commit"] is None
    assert read_records(target / "refit/criteria.jsonl")[-1]["status"] == STATUS_UNFIXABLE
    # Intent changes are semantic revisions even with identical executable proof.
    source = target / "blueprint/SERVICE.md"
    source.write_text(
        source.read_text().replace("Intent: Product value", "Intent: Revised product value")
    )
    sync(target, verified())
    result = build_target("Demo", target, build_dir=app, runner=runner(), repair_attempts=0)
    assert result.exit_code() == 0
    events = read_records(target / "refit/criteria.jsonl")
    assert any(row.get("status") == STATUS_UNFIXABLE for row in events)
    assert passing_states(target)[0]["last_passing_commit"] is not None


def test_interrupted_criterion_append_recovers_once_from_its_journal(tmp_path):
    from drydock.acceptance_status import classify_baseline, observe_empty_baseline
    from drydock.refit_transaction import recover_operations, target_lock

    target, app = setup(tmp_path)
    publication = BuildPublication(target, app)
    publication.begin(parse_build_plan(target / "MANIFEST.md").blocks)
    empty = observe_empty_baseline(
        publication.checks, target_dir=target, blueprint_dir=target / "blueprint"
    )
    statuses = {
        check.check_id: classify_baseline(obs, check, empty=obs)
        for check, obs in zip(publication.checks, empty, strict=True)
    }
    publication.failpoint = lambda phase: (
        (_ for _ in ()).throw(Crash()) if phase == "after_intent" else None
    )
    with pytest.raises(Crash):
        publication.verification(statuses)
    ledger = target / "refit/criteria.jsonl"
    ledger.write_bytes(b'{"schema_version":1,"event":')
    with target_lock(target):
        recover_operations(target)
        recover_operations(target)
    rows = read_records(ledger)
    assert len(rows) == 1 and rows[0]["status"] == "VALID"
    assert list((target / "refit/operations").glob("*.criteria.jsonl.tail"))


def test_publication_preserves_operator_staging_even_without_worktree_changes(tmp_path):
    target, app = setup(tmp_path)
    publication = BuildPublication(target, app)
    publication.begin(parse_build_plan(target / "MANIFEST.md").blocks)
    (app / "operator.txt").write_text("preserve staging")
    git(app, "add", "operator.txt")
    (app / "operator.txt").unlink()
    with pytest.raises(SpecificationError, match="staged work preserved"):
        publication.publish()
    assert git(app, "diff", "--cached", "--name-only").strip() == "operator.txt"
    assert git(app, "show", ":operator.txt") == "preserve staging"


def color_runner(color, *, verdict="incompatible", reviews=None, unrelated=False):
    import json

    from test_refit_conflicts import answer

    def run(prompt, working_directory, **kwargs):
        if kwargs.get("command_name") == "refit conflict review":
            pairs = json.loads(prompt.split("REVIEW_INPUT_JSON\n", 1)[1].split("\n\nCorrect", 1)[0])
            if reviews is not None:
                reviews.append(pairs)
            return FakeResult(text=answer(pairs, verdict))
        (working_directory / "product.py").write_text(
            f'def value():\n    return "{color}"\n\ndef stable():\n    return {0 if unrelated else 1}\n'
        )
        return FakeResult(text="RESULT: SUCCESS\nSUMMARY: Product color implemented")

    return run


def color_setup(tmp_path, *, unrelated=False):
    target, app = setup(tmp_path)
    path = target / "blueprint/SERVICE.md"
    path.write_text(path.read_text().replace("== 1", '== "blue"'))
    if unrelated:
        path.write_text(
            path.read_text()
            + "\n=== AC stable ===\nIntent: Stable behavior\nfrom product import stable\nassert stable() == 1\n=== END AC stable ===\n"
        )
    sync(target, verified())
    result = build_target(
        "Demo", target, build_dir=app, runner=color_runner("blue"), repair_attempts=0
    )
    assert result.exit_code() == 0
    return target, app


def green_ticket(target):
    return intake_ticket(
        target,
        "SERVICE",
        "Change product color to green\n" + AC.replace("== 1", '== "green"'),
        env=verified(),
    )


def test_connected_blue_green_review_publication_and_lagging_build(tmp_path):
    from drydock.refit_conflicts import published_supersessions
    from drydock.refit_governing import select_governing
    from drydock.specification_lineage import Registry

    target, app = color_setup(tmp_path)
    original = passing_states(target)[0]
    clone = tmp_path / "lagging"
    git(tmp_path, "clone", "-q", str(app), str(clone))
    lagging = BuildPublication(target, clone)
    ticket = green_ticket(target)
    reviews = []
    result = build_target(
        "Demo",
        target,
        build_dir=app,
        runner=color_runner("green", reviews=reviews),
        repair_attempts=0,
    )
    assert result.exit_code() == 0
    assert reviews and all(pair["later"]["blueprint_id"] == ticket.ticket_id for pair in reviews[0])
    state = next(row for row in passing_states(target) if row["build_id"] == original["build_id"])
    effective = published_supersessions(target)
    assert len(effective) == 1
    retired = effective[0]["criterion_id"]
    assert state["retired_criteria"] == [retired]
    registry = Registry.load(target)
    assert retired in {
        item.criterion_id
        for item in select_governing(
            registry, applied=original["applied"], selected={}, supersessions=effective
        )
    }
    assert retired not in {
        item.criterion_id
        for item in select_governing(
            registry, applied=state["applied"], selected={}, supersessions=effective
        )
    }

    def no_replay(*args, **kwargs):
        pytest.fail("published work replayed")

    assert build_target("Demo", target, build_dir=app, runner=no_replay).exit_code() == 0
    assert lagging.state["applied"] == {} and lagging.state["last_passing_commit"] is None
    catchup_calls = []

    def catchup(prompt, working_directory, **kwargs):
        if kwargs.get("command_name") != "refit conflict review":
            catchup_calls.append(True)
        return color_runner("blue" if len(catchup_calls) == 1 else "green")(
            prompt, working_directory, **kwargs
        )

    caught_up = build_target("Demo", target, build_dir=clone, runner=catchup, repair_attempts=0)
    assert caught_up.exit_code() == 0
    assert len(published_supersessions(target)) == 1


@pytest.mark.parametrize("verdict", ["unresolved", "malformed"])
def test_conflict_unresolved_preserves_passing_state(tmp_path, verdict):
    from drydock.refit_conflicts import published_supersessions

    target, app = color_setup(tmp_path)
    before = passing_states(target)[0]
    green_ticket(target)
    run = color_runner("green", verdict=verdict)

    def unresolved(prompt, working_directory, **kwargs):
        if verdict == "malformed" and kwargs.get("command_name") == "refit conflict review":
            return FakeResult(text="malformed")
        return run(prompt, working_directory, **kwargs)

    result = build_target("Demo", target, build_dir=app, runner=unresolved, repair_attempts=0)
    assert result.exit_code() == 1
    assert passing_states(target)[0] == before
    assert published_supersessions(target) == []
    assert 'return "blue"' in (app / "product.py").read_text()


def test_valid_review_cannot_hide_unrelated_regression(tmp_path):
    from drydock.refit_conflicts import published_supersessions

    target, app = color_setup(tmp_path, unrelated=True)
    before = passing_states(target)[0]
    green_ticket(target)
    reviews = []
    result = build_target(
        "Demo",
        target,
        build_dir=app,
        runner=color_runner("green", unrelated=True, reviews=reviews),
        repair_attempts=0,
    )
    assert result.exit_code() == 1
    assert reviews  # one eligible color conflict, plus a distinct failing requirement
    assert passing_states(target)[0] == before
    assert not published_supersessions(target)


@pytest.mark.parametrize("phase", ["prepared", "files", "application", "complete"])
def test_supersession_publication_recovery_is_effective_once(tmp_path, monkeypatch, phase):
    from drydock.refit_conflicts import published_supersessions

    target, app = color_setup(tmp_path)
    green_ticket(target)
    publish = BuildPublication.publish

    def crash(publication):
        publication.failpoint = lambda point: (
            (_ for _ in ()).throw(Crash()) if point == phase else None
        )
        publish(publication)

    monkeypatch.setattr(BuildPublication, "publish", crash)
    with pytest.raises(Crash):
        build_target("Demo", target, build_dir=app, runner=color_runner("green"), repair_attempts=0)
    if phase != "complete":
        assert not published_supersessions(target)
    restored = BuildPublication(target, app)
    effective = published_supersessions(target)
    assert len(effective) == 1
    assert restored.state["retired_criteria"] == [effective[0]["criterion_id"]]
    assert restored.state["last_step"]["supersessions"] == [effective[0]["event_id"]]
    assert 'return "green"' in (app / "product.py").read_text()
    BuildPublication(target, app)
    assert published_supersessions(target) == effective


def test_same_step_ticket_order_and_permanent_retirement(tmp_path):
    from drydock.refit_conflicts import published_supersessions

    target, app = color_setup(tmp_path)
    first = intake_ticket(
        target, "SERVICE", "Retain blue\n" + AC.replace("== 1", '== "blue"'), env=verified()
    )
    second = green_ticket(target)
    manifest = target / "MANIFEST.md"
    text = manifest.read_text().replace("blocks: 3", "blocks: 2").replace("block: 3", "block: 2")
    manifest.write_text(text)
    reviews = []
    result = build_target(
        "Demo",
        target,
        build_dir=app,
        runner=color_runner("green", reviews=reviews),
        repair_attempts=0,
    )
    assert result.exit_code() == 0
    assert any(
        pair["earlier"]["blueprint_id"] == first.ticket_id
        and pair["later"]["blueprint_id"] == second.ticket_id
        for batch in reviews
        for pair in batch
    )
    retired = {event["criterion_id"] for event in published_supersessions(target)}
    assert len(retired) == 2  # Core blue and earlier ticket blue
    third = intake_ticket(
        target,
        "SERVICE",
        "Change product color to red\n" + AC.replace("== 1", '== "red"'),
        env=verified(),
    )
    before = len(read_records(target / "refit/criteria.jsonl"))
    result = build_target(
        "Demo", target, build_dir=app, runner=color_runner("red"), repair_attempts=0
    )
    assert result.exit_code() == 0
    events = read_records(target / "refit/criteria.jsonl")
    assert not any(
        event["criterion_id"] in retired
        for event in events[before:]
        if event["kind"] == "execution"
    )
    assert len(published_supersessions(target)) == 3
    assert third.ticket_id in passing_states(target)[0]["applied"]


def test_final_unresolved_review_abandons_provisional_retirement(tmp_path, monkeypatch):
    """A final candidate that changed after verification is re-reviewed; unresolved blocks it."""
    from drydock.refit_conflicts import published_supersessions

    finish = BuildPublication.finish
    writes = []

    def changed_tree(publication):
        if publication.pending_pass:
            writes.append(True)
            (publication.candidate / "NOTES.md").write_text(f"epilogue write {len(writes)}\n")
        return finish(publication)

    target, app = color_setup(tmp_path)
    monkeypatch.setattr(BuildPublication, "finish", changed_tree)
    before = passing_states(target)[0]
    green_ticket(target)
    reviews = []

    def changing_review(prompt, working_directory, **kwargs):
        verdict = "incompatible" if not reviews else "unresolved"
        return color_runner("green", verdict=verdict, reviews=reviews)(
            prompt, working_directory, **kwargs
        )

    with pytest.raises(SpecificationError, match="Final candidate failed"):
        build_target("Demo", target, build_dir=app, runner=changing_review, repair_attempts=0)
    assert len(reviews) == 2
    assert passing_states(target)[0] == before
    assert not published_supersessions(target)


def test_publication_refuses_concurrent_criterion_history(tmp_path, monkeypatch):
    from drydock.refit_conflicts import published_supersessions

    target, app = color_setup(tmp_path)
    before = passing_states(target)[0]
    green_ticket(target)
    publish = BuildPublication.publish

    def crash(publication):
        publication.failpoint = lambda phase: (
            (_ for _ in ()).throw(Crash()) if phase == "prepared" else None
        )
        publish(publication)

    monkeypatch.setattr(BuildPublication, "publish", crash)
    with pytest.raises(Crash):
        build_target("Demo", target, build_dir=app, runner=color_runner("green"), repair_attempts=0)
    ledger = target / "refit/criteria.jsonl"
    ledger.write_bytes(ledger.read_bytes() + b"\n")
    with pytest.raises(SpecificationError, match="ledger changed concurrently"):
        BuildPublication(target, app)
    assert passing_states(target)[0] == before
    assert not published_supersessions(target)


def test_failed_publication_commit_cannot_expose_retirement(tmp_path, monkeypatch):
    from drydock import target_git
    from drydock.refit_conflicts import published_supersessions

    target, app = color_setup(tmp_path)
    before = passing_states(target)[0]
    green_ticket(target)
    commit = target_git.commit_evidence_paths

    def fail_commit(root, paths, message):
        if message.startswith("Publish verified Refit build baseline"):
            raise SpecificationError("injected publication commit failure")
        return commit(root, paths, message)

    with monkeypatch.context() as patch:
        patch.setattr(target_git, "commit_evidence_paths", fail_commit)
        with pytest.raises(SpecificationError, match="injected publication commit failure"):
            build_target(
                "Demo", target, build_dir=app, runner=color_runner("green"), repair_attempts=0
            )
    assert passing_states(target)[0] == before
    assert not published_supersessions(target)
    resumed = BuildPublication(target, app)
    assert len(published_supersessions(target)) == 1
    assert resumed.state["retired_criteria"]


def _candidates(app):
    import json

    identity = app / ".git" / "drydock-build-identity.json"
    if not identity.exists():
        return []
    root = app.parent / ".drydock-candidates" / json.loads(identity.read_text())["build_id"]
    return sorted(root.iterdir()) if root.is_dir() else []


def test_candidate_is_outside_published_worktree_and_is_its_own_git_root(tmp_path):
    target, app = setup(tmp_path)
    publication = BuildPublication(target, app)
    assert not publication.candidate.is_relative_to(app)
    assert git(publication.candidate, "rev-parse", "--show-toplevel").strip() == str(
        publication.candidate
    )
    (publication.candidate / "product.py").write_text("candidate\n")
    assert not (app / "product.py").exists()
    publication.abandon()


def test_build_leaves_no_candidates_after_publish_or_failure(tmp_path):
    target, app = setup(tmp_path)
    assert (
        build_target("Demo", target, build_dir=app, runner=runner(), repair_attempts=0).exit_code()
        == 0
    )
    assert _candidates(app) == []
    intake_ticket(target, "SERVICE", "Keep value\n" + AC, env=verified())
    assert (
        build_target("Demo", target, build_dir=app, runner=runner(2), repair_attempts=0).exit_code()
        == 1
    )
    assert _candidates(app) == []


def test_cleanup_keeps_candidate_named_by_publication_journal(tmp_path, capsys):
    import json

    target, app = setup(tmp_path)
    publication = BuildPublication(target, app)
    orphan = publication.directory.parent / "orphan"
    orphan.mkdir()
    publication.journal_path.write_text(json.dumps({"candidate": str(publication.candidate)}))
    assert publication.cleanup() == 1
    assert "cleanup: removed 1 temporary build working copy" in capsys.readouterr().out
    assert _candidates(app) == [publication.directory]
    publication.journal_path.unlink()
    assert publication.cleanup() == 1
    assert _candidates(app) == []


TWO_STEPS = """# MANIFEST: Demo
state: approved
blocks: 2

## story 1: First
id: first
summary: First
type: service
phase: 1
block: 1
implements: SERVICE.md
state: pending

## story 2: Second
id: second
summary: Second
type: service
phase: 1
block: 2
implements: OTHER.md
state: pending
"""
OTHER_AC = (
    "=== AC other ===\nIntent: Other value\nfrom other import other\nassert other() == 2\n"
    "=== END AC other ===\n"
)


def test_each_step_runs_only_its_own_criteria(tmp_path, monkeypatch):
    import drydock.acceptance as acceptance

    target, app = _setup(tmp_path, manifest=TWO_STEPS)
    (target / "blueprint/SERVICE.md").write_text("# Product\n" + AC)
    (target / "blueprint/OTHER.md").write_text("# Other\n" + OTHER_AC)
    git(target, "init", "-q")
    git(target, "config", "user.email", "t@example.com")
    git(target, "config", "user.name", "T")
    git(target, "add", "-A")
    git(target, "commit", "-qm", "init")
    sync(target, verified())
    runs = []
    real = acceptance._run_programmatic_acceptance

    def record(checks, **kwargs):
        runs.append({check.source for check in checks})
        return real(checks, **kwargs)

    monkeypatch.setattr(acceptance, "_run_programmatic_acceptance", record)

    def run(prompt, working_directory, **kwargs):
        (working_directory / "product.py").write_text("def value():\n    return 1\n")
        (working_directory / "other.py").write_text("def other():\n    return 2\n")
        return FakeResult(text="RESULT: SUCCESS\nSUMMARY: built")

    result = build_target("Demo", target, build_dir=app, runner=run, repair_attempts=0)
    assert result.exit_code() == 0
    mixed = [sources for sources in runs if len({s.split("#")[0] for s in sources}) > 1]
    assert runs and not mixed


def test_published_application_write_names_paths_and_candidate(tmp_path):
    target, app = setup(tmp_path)
    publication = BuildPublication(target, app)
    publication.begin(parse_build_plan(target / "MANIFEST.md").blocks)
    (app / "tests").mkdir(exist_ok=True)
    (app / "tests/test_serve.py").write_text("misplaced agent write")
    publication.measured_files = files(publication.candidate)
    with pytest.raises(SpecificationError, match=r"added tests/test_serve\.py.*candidate"):
        publication.publish()
    assert (app / "tests/test_serve.py").exists()


def test_baseline_refusal_names_differing_paths(tmp_path):
    target, app = setup(tmp_path)
    publication = BuildPublication(target, app)
    publication.state["files"] = files(app)
    from drydock.refit_build import write_json_atomic

    write_json_atomic(publication.state_path, publication.state)
    publication.abandon()
    (app / "stray.py").write_text("x")
    with pytest.raises(
        SpecificationError, match=r"added stray\.py; commit the changes and run `drydock score ac`"
    ):
        BuildPublication(target, app)


def test_verification_replaces_a_stale_always_passes_record(tmp_path):
    # FxRates FX-019: a recorded vacuity verdict must not override a fresh classification the
    # corrected proof analysis now reaches.
    from dataclasses import replace

    from drydock.acceptance_status import classify_baseline, observe_empty_baseline

    target, app = setup(tmp_path)
    publication = BuildPublication(target, app)
    publication.begin(parse_build_plan(target / "MANIFEST.md").blocks)
    empty = observe_empty_baseline(
        publication.checks, target_dir=target, blueprint_dir=target / "blueprint"
    )
    fresh = {
        check.check_id: classify_baseline(obs, check, empty=obs)
        for check, obs in zip(publication.checks, empty, strict=True)
    }
    stale = {key: replace(value, status="ALWAYS_PASSES") for key, value in fresh.items()}
    publication.verification(dict(stale))
    merged = publication.verification(dict(fresh))
    assert {status.status for status in merged.values()} == {"VALID"}
    assert read_records(target / "refit/criteria.jsonl")[-1]["status"] == "VALID"


def test_unchanged_criteria_reuse_their_recorded_result_and_new_ones_run(tmp_path):
    from drydock import run_stats

    target, app = setup(tmp_path)
    assert (
        build_target("Demo", target, build_dir=app, runner=runner(), repair_attempts=0).exit_code()
        == 0
    )
    other = AC.replace("AC value", "AC other").replace("Product value", "Other value")
    intake_ticket(target, "SERVICE", "Other value\n" + other, env=verified())
    run_stats.reset()
    assert (
        build_target("Demo", target, build_dir=app, runner=runner(), repair_attempts=0).exit_code()
        == 0
    )
    observed = [
        row
        for row in read_records(target / "refit/criteria.jsonl")
        if row["kind"] == "existing_behavior"
    ]
    reused = [row for row in observed if "reused_from" in row]
    measured = [row for row in observed if "reused_from" not in row]
    assert reused and all(row["outcome"] == "PASS" for row in reused)
    assert measured, "the new criterion still runs before the build"
    assert {r["criterion_id"] for r in reused}.isdisjoint(r["criterion_id"] for r in measured[-1:])
    assert run_stats.snapshot()["checks_reused"] == len(reused)
    # One run of the new criterion before the step and one after; publish reuses the latter.
    assert run_stats.snapshot()["check_runs"] == 2


def test_run_stats_summary_splits_agent_checks_and_other():
    from drydock import run_stats

    run_stats.reset()
    run_stats.add(llm_ms=90_000, llm_calls=2, check_ms=30_000, check_runs=1, checks_run=4)
    run_stats.add(checks_reused=3)
    assert run_stats.summary(150) == (
        "time: agent 1m30s (2 calls) · checks 30s (1 runs, 4 checks, 3 reused) · other 30s"
    )


def test_unchanged_final_candidate_keeps_its_conflict_decision(tmp_path):
    """A story-scoped build publishes through finish(); an unchanged tree reuses its review."""
    from drydock.refit_conflicts import published_supersessions

    target, app = color_setup(tmp_path)
    green_ticket(target)
    story = next(
        block.block_id
        for block in parse_build_plan(target / "MANIFEST.md").blocks
        if block.state == "pending"
    )
    reviews = []
    result = build_target(
        "Demo",
        target,
        build_dir=app,
        runner=color_runner("green", reviews=reviews),
        repair_attempts=0,
        story_id=story,
    )
    assert result.exit_code() == 0
    assert len(reviews) == 1, "the unchanged final candidate is not reviewed again"
    assert len(published_supersessions(target)) == 1


# FXS-002 (FxRates_speckit run 20261204.033232): the criterion body is the run's governed
# `001-dated-quotes-polish-readme-data-format` check for the T008 README.
README_AC = (
    "=== AC readme ===\nIntent: README documents the data file\nimport os\n"
    'assert os.path.isfile("README.md"), "README.md is missing"\n'
    'text = open("README.md", encoding="utf-8").read()\n'
    'assert "date,currency,rate" in text, "header line not documented"\n'
    'assert "UTF-8" in text, "UTF-8 encoding not documented"\n'
    "=== END AC readme ===\n"
)
GOVERNED_README = "# FxRates\n\nThe data file is UTF-8 with header `date,currency,rate`.\n"


def readme_runner(readme):
    def run(prompt, working_directory, **kwargs):
        (working_directory / "product.py").write_text("def value():\n    return 1\n")
        if readme is not None:
            (working_directory / "README.md").write_text(readme, encoding="utf-8")
        return FakeResult(text="RESULT: SUCCESS\nSUMMARY: Product implemented")

    return run


def readme_setup(tmp_path, acceptance=AC):
    """``setup`` plus the METADATA.md that lets the Build epilogue generate a README."""
    target, app = setup(tmp_path, acceptance=acceptance)
    (target / "METADATA.md").write_text("name: Demo\ndisplay_name: Demo\nstack: python.md\n")
    git(target, "add", "-A")
    git(target, "commit", "-qm", "metadata")
    return target, app


def test_build_epilogue_keeps_governed_readme_and_publishes(tmp_path):
    target, app = readme_setup(tmp_path, acceptance=AC + README_AC)
    result = build_target(
        "Demo", target, build_dir=app, runner=readme_runner(GOVERNED_README), repair_attempts=0
    )
    assert result.exit_code() == 0
    assert result.readme_path is None
    assert (app / "README.md").read_text(encoding="utf-8") == GOVERNED_README
    assert _candidates(app) == []


def test_build_epilogue_generates_readme_when_application_has_none(tmp_path):
    from drydock.readme_generate import GENERATED_MARKER

    target, app = readme_setup(tmp_path)
    result = build_target(
        "Demo", target, build_dir=app, runner=readme_runner(None), repair_attempts=0
    )
    assert result.exit_code() == 0
    assert (app / "README.md").read_text(encoding="utf-8").startswith(GENERATED_MARKER)
