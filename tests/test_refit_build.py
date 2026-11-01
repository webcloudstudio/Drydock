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


def setup(tmp_path):
    target, app = _setup(tmp_path, manifest=MANIFEST)
    (target / "blueprint/SERVICE.md").write_text("# Product\n" + AC)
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


def test_candidate_store_mutation_never_reaches_existing_application_data(tmp_path):
    import sqlite3

    target, app = setup(tmp_path)
    app.mkdir()
    store = app / "app.db"
    with sqlite3.connect(store) as connection:
        connection.execute("CREATE TABLE original(value TEXT)")
        connection.execute("INSERT INTO original VALUES ('preserve')")
    baseline = store.read_bytes()

    def mutate(prompt, working_directory, **kwargs):
        with sqlite3.connect(working_directory / "app.db") as connection:
            connection.execute("DELETE FROM original")
        return runner()(prompt, working_directory, **kwargs)

    with pytest.raises(SpecificationError, match="Managed store requires its resource owner"):
        build_target("Demo", target, build_dir=app, runner=mutate, repair_attempts=0)
    assert store.read_bytes() == baseline
    assert passing_states(target)[0]["last_passing_commit"] is None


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


def test_standard_python_environment_relocation_keeps_source_private(tmp_path):
    from drydock.refit_build import relocate_environment

    root = tmp_path / "environment"
    (root / "bin").mkdir(parents=True)
    (root / "lib").mkdir()
    (root / "bin/tool").write_text('#!/original/.venv/bin/python\nprint("ok")\n')
    (root / "lib/project.pth").write_text("/original/src\n")
    relocate_environment(root, "/original", "/candidate")
    assert (root / "lib/project.pth").read_text() == "/candidate/src\n"
    assert (root / "bin/tool").read_text().startswith("#!/candidate/.venv/bin/python")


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
