"""A project pytest launched by an acceptance criterion gets per-test store copies."""

from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
from pathlib import Path

from drydock.build_state import criterion_store_isolation

_SUITE = """
import os, sqlite3

def _db():
    return sqlite3.connect(os.environ["DATABASE_PATH"])

def test_a_commits_a_row():
    with _db() as db:
        db.execute("INSERT INTO rates VALUES ('2099-01-02', 'ZZZ', '0.943')")

def test_b_expects_no_residue():
    with _db() as db:
        assert db.execute("SELECT count(*) FROM rates").fetchone()[0] == 0
"""


def _build(tmp_path: Path) -> Path:
    build = tmp_path / "build"
    (build / "data").mkdir(parents=True)
    (build / "tests").mkdir()
    (build / "tests" / "test_suite.py").write_text(_SUITE, encoding="utf-8")
    with sqlite3.connect(build / "data" / "app.db") as db:
        db.execute("CREATE TABLE rates (date TEXT, currency TEXT, rate TEXT)")
    return build


def _run_suite(build: Path, extra: dict[str, str]) -> subprocess.CompletedProcess[str]:
    env = {key: value for key, value in os.environ.items() if not key.startswith("PYTEST_")}
    env.pop("DATABASE_URL", None)
    env["DATABASE_PATH"] = str(build / "data" / "app.db")
    env.update(extra)
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "-p",
            "no:randomly",
            "-p",
            "no:cacheprovider",
            "tests",
        ],
        cwd=build,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )


def _rows(build: Path) -> int:
    with sqlite3.connect(build / "data" / "app.db") as db:
        return db.execute("SELECT count(*) FROM rates").fetchone()[0]


def test_launched_suite_commits_do_not_reach_later_tests_or_the_store(tmp_path):
    build = _build(tmp_path)
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    isolation = criterion_store_isolation(scratch, build, {"PYTHONPATH": str(build)})
    assert "-p drydock_store_isolation" in isolation["PYTEST_ADDOPTS"]
    assert isolation["PYTHONPATH"].endswith(str(build))

    result = _run_suite(build, isolation)

    assert result.returncode == 0, result.stdout + result.stderr
    assert _rows(build) == 0


def test_without_isolation_the_shared_store_leaks_residue(tmp_path):
    build = _build(tmp_path)
    result = _run_suite(build, {})
    assert result.returncode == 1
    assert _rows(build) == 1


def test_no_store_means_no_isolation(tmp_path):
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    assert criterion_store_isolation(scratch, tmp_path, {}) == {}
    assert criterion_store_isolation(scratch, tmp_path, {"DATABASE_URL": "postgres://x/y"}) == {}
