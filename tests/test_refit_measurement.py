"""Real application/child measurement and a non-Python protocol producer fixture."""

import json
import os
import shutil
import subprocess
import sys

import pytest
from test_refit_build import runner, setup

from drydock import build_git
from drydock.acceptance import ProgrammaticAcceptance, run_programmatic_acceptance
from drydock.build_run import build_target
from drydock.errors import SpecificationError
from drydock.paths import get_language_dir
from drydock.refit_measurement import (
    MEASUREMENT_CONTEXT,
    element_deltas,
    measure,
    radii,
    read_measurements,
    validate_observation,
)


def test_application_is_measured_per_criterion_including_python_child_and_failure(tmp_path):
    app = tmp_path / "app"
    app.mkdir()
    target = tmp_path / "target"
    target.mkdir()
    (app / "product.py").write_text(
        "from pathlib import Path\ndef helper(): return 1\n"
        'def value():\n    Path("observed.txt").write_text("credentialvalue")\n    return helper()\n'
    )
    build_git.prepare(app)
    build_git.checkpoint(app, "application")
    checks = (
        ProgrammaticAcceptance(
            check_id="one",
            source="CORE.md",
            intent="value",
            code="from product import value\nassert value() == 1",
        ),
        ProgrammaticAcceptance(
            check_id="two",
            source="CORE.md",
            intent="child",
            code='import subprocess, sys\np = subprocess.run([sys.executable, "-c", "from product import value; assert value() == 2"])\nassert p.returncode == 0',
        ),
    )
    token = MEASUREMENT_CONTEXT.set({
        "build_id": "build",
        "workspace": str(app.resolve()),
        "scope_blueprints": ["core"],
        "criteria": {
            check.check_id: {"revision_sha256": "a" * 64, "core_id": "core"} for check in checks
        },
    })
    try:
        results = run_programmatic_acceptance(
            checks, build_dir=app, target_dir=target, blueprint_dir=target / "blueprint"
        )
    finally:
        MEASUREMENT_CONTEXT.reset(token)
    assert [result.passed for result in results] == [True, False]
    rows = read_measurements(target)
    assert len(rows) == 2
    assert {row["criterion_id"] for row in rows} == {"one", "two"}
    for row in rows:
        assert row["confidence"] == "KNOWN"
        assert row["application_commit"] == build_git.head(app)
        assert any(
            item["path"] == "product.py" and item["symbol"] == "value"
            for obs in row["observations"]
            for item in obs["elements"]
        )
        assert all(
            item["path"] != "<string>" for obs in row["observations"] for item in obs["elements"]
        )
        assert row["coverage"] == "lower-bound"
    interactions = [
        interaction
        for row in rows
        for obs in row["observations"]
        for interaction in obs["interactions"]
    ]
    assert any(
        item["kind"] == "call" and item["source"][1] == "value" and item["target"][1] == "helper"
        for item in interactions
    )
    assert any(
        item["kind"] == "file-write" and item["target"][0] == "observed.txt"
        for item in interactions
    )
    assert "credentialvalue" not in json.dumps(rows)
    child = next(row for row in rows if row["criterion_id"] == "two")
    assert len(child["observations"]) >= 2
    criteria, cores = radii(target)
    assert len(criteria) == 2 and cores["core"]


def test_connected_build_measurement_is_independent_of_builder_claim(tmp_path):
    target, app = setup(tmp_path)
    result = build_target("Demo", target, build_dir=app, runner=runner(2), repair_attempts=0)
    assert result.exit_code() == 1
    rows = read_measurements(target)
    assert rows
    assert any(
        item["path"] == "product.py"
        for row in rows
        for obs in row["observations"]
        for item in obs["elements"]
    )
    assert not (app / "product.py").exists()
    assert all(row["confidence"] == "KNOWN" for row in rows)


def test_non_python_protocol_extensions_and_unknown_coverage(tmp_path):
    app = tmp_path / "app"
    app.mkdir()
    target = tmp_path / "target"
    target.mkdir()
    build_git.prepare(app)
    check = ProgrammaticAcceptance(
        check_id="native", source="CORE", intent="native", code="assert True"
    )
    context = {
        "build_id": "build",
        "workspace": str(app.resolve()),
        "scope_blueprints": ["core", "ticket"],
        "criteria": {"native": {"revision_sha256": "b" * 64, "core_id": "core"}},
    }
    token = MEASUREMENT_CONTEXT.set(context)
    try:
        with measure(check, build_dir=app, target_dir=target, environment=os.environ.copy()) as env:
            # POSIX shell emits the same protocol, without Python instrumentation.
            record = {
                "schema_version": 1,
                "producer": "fixture.shell",
                "producer_version": "1",
                "process_id": "shell",
                "service_correlation": env["DRYDOCK_MEASUREMENT_CORRELATION"],
                "elements": [{"path": "native.c", "symbol": "parse", "line": 1}],
                "interactions": [],
                "coverage": {"native": "partial"},
                "errors": [],
                "fixture.shell": {"dimension": "preserved"},
            }
            subprocess.run(
                [
                    "sh",
                    "-c",
                    'printf "%s\\n" "$1" > "$DRYDOCK_MEASUREMENT_DIRECTORY/native.jsonl"',
                    "fixture",
                    json.dumps(record),
                ],
                env=env,
                check=True,
            )
        row = read_measurements(target)[0]
        assert row["confidence"] == "POSSIBLE"
        assert row["observations"][0]["fixture.shell"] == {"dimension": "preserved"}
        with measure(check, build_dir=app, target_dir=target, environment=os.environ.copy()):
            pass
        assert any(row["coverage"] == "unknown" for row in read_measurements(target))
    finally:
        MEASUREMENT_CONTEXT.reset(token)


def test_deleted_elements_and_evidenced_rename_survive_history(tmp_path):
    build_git.prepare(tmp_path)
    (tmp_path / "old.py").write_text("def removed():\n    return 1\n")
    before = build_git.checkpoint(tmp_path, "before")
    (tmp_path / "old.py").rename(tmp_path / "new.py")
    renamed = build_git.checkpoint(tmp_path, "rename")
    changes = element_deltas(tmp_path, before, renamed)
    assert changes[0]["old_path"] == "old.py"
    assert changes[0]["status"].startswith("R")
    (tmp_path / "new.py").write_text("pass\n")
    after = build_git.checkpoint(tmp_path, "delete symbol")
    changes = element_deltas(tmp_path, renamed, after)
    assert any(
        item["symbol"] == "removed" and item["side"] == "before" for item in changes[0]["elements"]
    )


@pytest.mark.parametrize(
    "record", [{}, {"schema_version": 2}, {"schema_version": True}, {"schema_version": 1.0}]
)
def test_invalid_protocol_is_never_empty_success(record):
    with pytest.raises(SpecificationError):
        validate_observation(record)


def test_protocol_extensions_preserve_structure_and_redact_credentials():
    record = {
        "schema_version": 1,
        "producer": "fixture",
        "producer_version": "1",
        "process_id": "process",
        "service_correlation": "run",
        "elements": [],
        "interactions": [],
        "coverage": {},
        "errors": [],
        "fixture": {
            "dimension": 12,
            "password": "never retain",
            "location": "postgresql://user:credential@host/database",
        },
    }
    observed = validate_observation(record)
    assert observed["fixture"]["dimension"] == 12
    assert observed["fixture"]["password"] == "[REDACTED]"
    assert "credential@" not in observed["fixture"]["location"]
    assert record["fixture"]["password"] == "never retain"


def test_core_rollup_selects_active_revisions_without_erasing_history(tmp_path):
    from types import SimpleNamespace

    from drydock.refit_measurement import core_rollups

    for index, revision in enumerate(("a", "b")):
        directory = tmp_path / "refit/traces" / str(index)
        directory.mkdir(parents=True)
        (directory / "measurement.json").write_text(
            json.dumps({
                "schema_version": 1,
                "criterion_id": "criterion",
                "revision_sha256": revision,
                "core_id": "core",
                "observations": [
                    {
                        "elements": [{"path": revision + ".py", "symbol": "function"}],
                        "interactions": [],
                    }
                ],
            })
        )
    active = [SimpleNamespace(criterion_id="criterion", revision_sha256="b", core_id="core")]
    assert core_rollups(tmp_path, active)["core"] == {("b.py", "function", 0)}
    history, _ = radii(tmp_path)
    assert history[("criterion", "a")] == {("a.py", "function", 0)}


def test_shared_build_counts_cores_and_retains_possible_attribution(tmp_path):
    from test_refit_build import AC
    from test_refit_records import sync, verified

    target, app = setup(tmp_path)
    (target / "blueprint/OTHER.md").write_text("# Other Core\n" + AC)
    manifest = target / "MANIFEST.md"
    manifest.write_text(
        manifest.read_text()
        + """\n## story 2: Other
id: other
summary: Other
type: service
phase: 1
block: 1
implements: OTHER.md
state: pending
"""
    )
    sync(target, verified())
    result = build_target("Demo", target, build_dir=app, runner=runner(), repair_attempts=0)
    assert result.exit_code() == 0
    traces = read_measurements(target)
    assert traces and all(row["confidence"] == "POSSIBLE" for row in traces)
    assert all(len(row["scope_blueprints"]) == 2 for row in traces)
    assert len({row["criterion_id"] for row in traces}) == 2


def test_tracer_does_not_touch_the_disk_for_each_call_inside_the_root(tmp_path):
    """FxRates_RefitTest: per-call resolution of the Target's .venv took import past its budget."""
    root = tmp_path / "application"
    (root / ".venv").mkdir(parents=True)
    (root / ".venv/dependency.py").write_text("def work():\n    return 1\n")
    (root / "product.py").write_text("def feature():\n    return 2\n")
    bootstrap = tmp_path / "bootstrap"
    bootstrap.mkdir()
    shutil.copyfile(
        get_language_dir("python") / "acceptance/measurement.py",
        bootstrap / "_drydock_measurement.py",
    )
    raw = tmp_path / "raw"
    script = tmp_path / "script.py"
    script.write_text(
        "import pathlib, sys\n"
        "real = pathlib.Path.resolve\n"
        "calls = []\n"
        "def counted(self, *a, **k):\n"
        "    calls.append(str(self))\n"
        "    return real(self, *a, **k)\n"
        "pathlib.Path.resolve = counted\n"
        "from _drydock_measurement import start\n"
        "start()\n"
        f"sys.path[:0] = [{str(root)!r}, {str(root / '.venv')!r}]\n"
        "import dependency, product\n"
        "for _ in range(5000):\n"
        "    dependency.work()\n"
        "    product.feature()\n"
        "print(len(calls))\n"
    )
    result = subprocess.run(
        [sys.executable, str(script)],
        capture_output=True,
        text=True,
        check=True,
        env={
            **os.environ,
            "PYTHONPATH": str(bootstrap),
            "PYTHONDONTWRITEBYTECODE": "1",
            "DRYDOCK_MEASUREMENT_DIRECTORY": str(raw),
            "DRYDOCK_MEASUREMENT_ROOT": str(root),
        },
    )
    assert int(result.stdout.strip()) < 10
    row = json.loads(next(raw.glob("*.jsonl")).read_text().splitlines()[0])
    paths = {item["path"] for item in row["elements"]}
    assert "product.py" in paths
    assert not any(".venv" in path for path in paths)
