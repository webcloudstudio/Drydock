"""A criterion runs against the one populated store, which is restored afterwards."""

from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from drydock.build_state import criterion_store_snapshot

_SUITE = """
import os, sqlite3

def _db():
    return sqlite3.connect(os.environ["DATABASE_PATH"])

def test_a_sees_population_and_commits_a_later_row():
    with _db() as db:
        assert db.execute("SELECT count(*) FROM rates").fetchone()[0] >= 1
        db.execute("INSERT INTO rates VALUES ('2099-04-01', 'RNG', '2.00')")

def test_b_asserts_an_absolute_latest_date():
    with _db() as db:
        assert db.execute("SELECT max(date) FROM rates").fetchone()[0] == '2025-01-31'
"""


def _build(tmp_path: Path) -> Path:
    build = tmp_path / "build"
    (build / "data").mkdir(parents=True)
    (build / "tests").mkdir()
    (build / "tests" / "test_suite.py").write_text(_SUITE, encoding="utf-8")
    with sqlite3.connect(build / "data" / "app.db") as db:
        db.execute("CREATE TABLE rates (date TEXT, currency TEXT, rate TEXT)")
        db.execute("INSERT INTO rates VALUES ('2025-01-31', 'USD', '1.03')")
    return build


def _rows(build: Path) -> list[tuple[str, str, str]]:
    with sqlite3.connect(build / "data" / "app.db") as db:
        return db.execute("SELECT * FROM rates ORDER BY date").fetchall()


def _run_suite(build: Path) -> subprocess.CompletedProcess[str]:
    env = {key: value for key, value in os.environ.items() if not key.startswith("PYTEST_")}
    env.pop("DATABASE_URL", None)
    env["DATABASE_PATH"] = str(build / "data" / "app.db")
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:randomly", "-p", "no:cacheprovider"],
        cwd=build,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )


def _scratch(tmp_path: Path) -> Path:
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    return scratch


def test_launched_suite_sees_population_and_its_commits_are_rolled_back(tmp_path):
    """RT-009: the suite shares one populated store, so cross-test conflicts surface."""
    build = _build(tmp_path)
    env = {"DATABASE_PATH": "data/app.db"}
    with criterion_store_snapshot(_scratch(tmp_path), build, env):
        result = _run_suite(build)
        assert len(_rows(build)) == 2
    assert result.returncode == 1
    assert "1 failed, 1 passed" in result.stdout
    assert _rows(build) == [("2025-01-31", "USD", "1.03")]


def test_store_is_restored_when_the_criterion_raises(tmp_path):
    build = _build(tmp_path)
    with pytest.raises(RuntimeError):
        with criterion_store_snapshot(_scratch(tmp_path), build, {"DATABASE_PATH": "data/app.db"}):
            with sqlite3.connect(build / "data" / "app.db") as db:
                db.execute("DELETE FROM rates")
            raise RuntimeError("criterion failed")
    assert _rows(build) == [("2025-01-31", "USD", "1.03")]


def test_unchanged_store_is_not_rewritten(tmp_path):
    build = _build(tmp_path)
    store = build / "data" / "app.db"
    before = store.stat().st_mtime_ns
    with criterion_store_snapshot(_scratch(tmp_path), build, {"DATABASE_PATH": str(store)}):
        pass
    assert store.stat().st_mtime_ns == before


def test_no_store_is_a_no_op(tmp_path):
    with criterion_store_snapshot(_scratch(tmp_path), tmp_path, {}):
        pass


@pytest.mark.parametrize("fails", [False, True])
def test_postgres_snapshots_as_template_and_restores(tmp_path, fails):
    calls: list[tuple[str, str]] = []
    env = {"DATABASE_URL": "postgresql://u:p@db:5432/fxrates"}

    def psql(dsn: str, sql: str) -> None:
        calls.append((dsn, sql))

    try:
        with criterion_store_snapshot(_scratch(tmp_path), tmp_path, env, psql=psql):
            calls.append(("criterion", ""))
            if fails:
                raise RuntimeError("criterion failed")
    except RuntimeError:
        assert fails
    assert {dsn for dsn, _ in calls} == {"postgresql://u:p@db:5432/postgres", "criterion"}
    assert [sql for _, sql in calls] == [
        'DROP DATABASE IF EXISTS "fxrates_drydock_snapshot"',
        'CREATE DATABASE "fxrates_drydock_snapshot" TEMPLATE "fxrates"',
        "",
        'DROP DATABASE "fxrates" WITH (FORCE)',
        'CREATE DATABASE "fxrates" TEMPLATE "fxrates_drydock_snapshot"',
        'DROP DATABASE "fxrates_drydock_snapshot"',
    ]


def test_postgres_rejects_unquotable_database_names(tmp_path):
    with pytest.raises(ValueError):
        with criterion_store_snapshot(
            _scratch(tmp_path), tmp_path, {"DATABASE_URL": 'postgres://h/a"b'}, psql=print
        ):
            pass
