"""Builder-owned store snapshots: taken after a step lands, restored before a retry."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from drydock import build_run
from drydock.build_snapshots import latest_snapshot, restore_last_good, take_snapshot
from drydock.database_apply import apply_schema, record_provenance
from drydock.database_emit import write_persistence_package


@pytest.fixture
def build(tmp_path, monkeypatch):
    import tests.test_database_emit as emit

    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("DATABASE_PATH", raising=False)
    blueprint = tmp_path / "blueprint"
    build_dir = tmp_path / "build"
    blueprint.mkdir()
    (blueprint / "DATABASE.md").write_text(emit._DATABASE, encoding="utf-8")
    record_provenance(build_dir, write_persistence_package(blueprint, build_dir))
    assert apply_schema(build_dir).applied
    return build_dir


def _rows(build_dir: Path) -> list[str]:
    with sqlite3.connect(build_dir / "data" / "app.db") as connection:
        return [row[0] for row in connection.execute("SELECT title FROM tickets ORDER BY id")]


def _insert(build_dir: Path, title: str) -> None:
    with sqlite3.connect(build_dir / "data" / "app.db") as connection:
        connection.execute("INSERT INTO tickets (status, title) VALUES ('open', ?)", (title,))


def test_snapshot_then_restore_returns_the_store_to_the_landed_step(build, tmp_path):
    target = tmp_path / "target"
    _insert(build, "landed")
    taken = take_snapshot(build, target, "FEATURE-A/1")
    assert taken.ok and taken.path == target / "snapshots" / "FEATURE-A_1.db"
    assert (target / "snapshots" / ".gitignore").read_text() == "*\n"
    _insert(build, "leaked by failed pass")
    restored = restore_last_good(build, target)
    assert restored.ok and restored.path == taken.path
    assert _rows(build) == ["landed"]


def test_snapshots_keep_only_the_newest(build, tmp_path):
    target = tmp_path / "target"
    for index in range(4):
        assert take_snapshot(build, target, f"step-{index}", keep=2).ok
    assert sorted(path.name for path in (target / "snapshots").glob("*.db")) == [
        "step-2.db",
        "step-3.db",
    ]
    assert latest_snapshot(target).name == "step-3.db"


def test_no_persistence_or_no_snapshot_is_not_applicable(tmp_path, build):
    assert not take_snapshot(tmp_path / "empty", tmp_path / "t", "s").applicable
    assert not restore_last_good(build, tmp_path / "never").applicable


def test_a_failed_builder_call_is_reported(build, tmp_path):
    (build / "data" / "app.db").unlink()
    taken = take_snapshot(build, tmp_path / "target", "s")
    assert not taken.ok and "store snapshot failed" in taken.detail


def test_postgres_store_takes_no_snapshot(build, tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://localhost/app")
    assert not take_snapshot(build, tmp_path / "target", "s").applicable


def test_build_retry_starts_from_the_restored_store(tmp_path, monkeypatch):
    from tests.test_build_run import _marker_spec, _setup, make_attempt_runner

    events: list[str] = []
    monkeypatch.setattr(
        build_run, "take_snapshot", lambda b, t, step, **_: _ok(events, f"snapshot:{step}")
    )
    monkeypatch.setattr(build_run, "restore_last_good", lambda b, t: _ok(events, "restore"))
    original = build_run.run_programmatic_acceptance

    def acceptance(*args, **kwargs):
        events.append("acceptance")
        return original(*args, **kwargs)

    monkeypatch.setattr(build_run, "run_programmatic_acceptance", acceptance)
    target_dir, build_dir = _setup(tmp_path)
    (target_dir / "blueprint" / "DATABASE.md").write_text(_marker_spec("ok\n"), encoding="utf-8")
    base_runner = make_attempt_runner(fix_at=1)

    def runner(*args, **kwargs):
        events.append(f"call:{kwargs['parameters']['attempt']}")
        return base_runner(*args, **kwargs)

    result = build_run.build_target(
        "Demo",
        target_dir,
        build_dir=build_dir,
        runner=runner,
        step_id="foundation",
        repair_attempts=1,
        llm_provider="claude",
    )
    assert result.steps[0].status == "built"
    first = events.index("call:0")
    second = events.index("call:1")
    assert events[first + 1 : first + 3] == ["snapshot:foundation", "acceptance"]
    assert events[second - 1] == "restore"
    assert "restore" not in events[:first]


def test_a_failed_restore_stops_the_retry(tmp_path, monkeypatch):
    from drydock.build_snapshots import SnapshotResult
    from tests.test_build_run import _marker_spec, _setup, make_attempt_runner

    monkeypatch.setattr(
        build_run,
        "restore_last_good",
        lambda b, t: SnapshotResult(False, None, "store restore failed: disk"),
    )
    target_dir, build_dir = _setup(tmp_path)
    (target_dir / "blueprint" / "DATABASE.md").write_text(_marker_spec("ok\n"), encoding="utf-8")
    runner = make_attempt_runner(fix_at=1)
    with pytest.raises(RuntimeError, match="store restore failed: disk"):
        build_run.build_target(
            "Demo",
            target_dir,
            build_dir=build_dir,
            runner=runner,
            step_id="foundation",
            repair_attempts=1,
            llm_provider="claude",
        )
    assert [call["attempt"] for call in runner.calls] == [0]
    record = (target_dir / "ERRORS.md").read_text(encoding="utf-8")
    assert "store restore failed: disk" in record


def _ok(events: list[str], label: str):
    from drydock.build_snapshots import SnapshotResult

    events.append(label)
    return SnapshotResult(True, Path(label + ".db"))
