"""Offline plan 02 observations. Run with the checkout src and tests on PYTHONPATH."""

import json
import os
import shutil
import subprocess
import sys
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import test_speckit as fixture

from drydock import cli, speckit
from drydock.build_plan import parse_build_plan
from drydock.build_run import build_target
from drydock.errors import SpecificationError
from drydock.refit import refit_target


def invoke(*args):
    stream = StringIO()
    with redirect_stderr(stream), redirect_stdout(stream):
        try:
            cli.main(list(args))
        except SystemExit as exc:
            code = exc.code
        else:
            code = 0
    print(*args[:2], code, stream.getvalue().strip().splitlines()[-1:])
    return code


def states(target):
    return [(b.block_id, b.state) for b in parse_build_plan(target / "MANIFEST.md").blocks]


def admission(work):
    for case in (
        "spec",
        "plan",
        "two",
        "language",
        "missing",
        "rust",
        "mixed",
        "code",
        "sqlite-code",
        "uncovered",
        "db-owner",
    ):
        root = fixture._tree(work / case, farewell=case == "two")
        feature = root / "specs/001-greeter"
        plan = feature / "plan.md"
        assert invoke("init", case) == 0
        target = work / "targets" / case
        args = []
        if case in ("spec", "language"):
            plan.unlink()
        if case == "language":
            (root / speckit.CONSTITUTION).unlink()
        if case == "missing":
            (feature / "spec.md").unlink()
        if case == "two":
            (feature / "tasks.md").write_text("- [ ] T001 [US1] Implement greeting\n")
        if case == "mixed":
            (target / "blueprint/FEATURE-Native.md").write_text("# Native")
        if case == "db-owner":
            (target / "blueprint/DATABASE.md").write_text("# Native database")
        if case == "rust":
            plan.write_text(fixture._GREETER_PLAN.replace("Python", "Rust"))
        if case in ("code", "sqlite-code"):
            code = root / "existing"
            code.mkdir()
            (code / "app.py").write_text(fixture._APP)
            args = ["--code", str(code)]
        if case == "sqlite-code":
            plan.write_text(fixture._GREETER_PLAN.replace("N/A", "SQLite"))
        if case == "uncovered":
            with (feature / "spec.md").open("a") as stream:
                stream.write("\n- **FR-099**: Reject empty names.\n")
        before = fixture._tree_hash(root)
        before_blueprint = fixture._tree_hash(target / "blueprint")
        rc = invoke("speckit", case, str(root), *args)
        if rc:
            print(
                "refusal",
                case,
                "same blueprint",
                before_blueprint == fixture._tree_hash(target / "blueprint"),
                "manifest",
                (target / "MANIFEST.md").exists(),
            )
        if case == "code":
            assert (work / "build/code/app.py").read_text() == fixture._APP
        assert before == fixture._tree_hash(root)
        if (target / "SPECKIT.json").exists():
            index = json.loads((target / "SPECKIT.json").read_text())
            print(case, states(target), index["questions"])


def evolution(work):
    root = fixture._tree(work / "sources", farewell=False)
    feature = root / "specs/001-greeter"
    (feature / "contracts").mkdir()
    contract = feature / "contracts/api.md"
    contract.write_text("GET /greet\n")
    tasks = feature / "tasks.md"
    task_text = "- [ ] T001 [US2] Validate loud names\n"
    tasks.write_text(task_text)
    spec = feature / "spec.md"
    assert invoke("init", "Demo") == 0
    assert invoke("speckit", "Demo", str(root)) == 0
    target = work / "targets/Demo"
    app = work / "build/Demo"
    calls = []

    def builder(prompt, working_directory, **kwargs):
        calls.append(kwargs["parameters"])
        # Change a bound contract after Build's initial check.
        contract.write_text("GET /salute\n")
        Path(working_directory, "app.py").write_text(fixture._APP)
        return fixture._Result("RESULT: SUCCESS\nCHANGED_FILES: app.py\n")

    build_target("Demo", target, build_dir=app, runner=builder)
    print("mid-build drift", states(target), "builder calls", len(calls))
    print("product", subprocess.check_output([sys.executable, app / "app.py", "Bob"], text=True))
    print("lineage", [p.name for p in target.rglob("*LINEAGE*")])
    contract.write_text("GET /greet\n")
    # One change at a time. Restore the authored bytes between intakes.
    for path, replacement in (
        (spec, spec.read_text().replace("HELLO, BOB", "HELLO, BOB!")),
        (tasks, task_text.replace("loud", "uppercase")),
        (tasks, task_text + "US2 depends on US1\n"),
        (tasks, task_text.replace("[ ]", "[x]")),
        (contract, "GET /salute"),
        (root / speckit.CONSTITUTION, "Python CLIs must reject empty names."),
        (feature / "data-model.md", "Greeting requires a name"),
        (contract, None),
    ):
        original = path.read_bytes() if path.exists() else None
        if replacement is None:
            path.unlink()
        else:
            path.write_text(replacement)
        delta = refit_target(target, runner=fixture.acceptance_runner)
        print(
            "single edit",
            path.name,
            replacement and replacement[-28:],
            delta.revisions,
            delta.resets,
        )
        if original is None:
            path.unlink()
        else:
            path.write_bytes(original)
    spec.write_text(spec.read_text().replace("HELLO, BOB", "HELLO, BOB!"))
    pins = (target / "SPECKIT.json").read_bytes()
    for attempt in range(2):
        result = refit_target(target, runner=fixture.acceptance_runner)
        print(
            "refit",
            attempt,
            result,
            states(target),
            "same index",
            pins == (target / "SPECKIT.json").read_bytes(),
        )
    for path in [spec, contract]:
        if path == contract:
            path.unlink()
        try:
            build_target("Demo", target, build_dir=app, runner=builder)
        except SpecificationError as exc:
            print("drift refusal", str(exc).splitlines())
    # Probe reset on a separate copy of the closed state.
    reset_target = work / "reset/targets/Demo"
    reset_app = work / "reset/build/Demo"
    shutil.copytree(target, reset_target)
    shutil.copytree(app, reset_app)
    try:
        build_target("Demo", reset_target, build_dir=reset_app, runner=builder, reset=True)
    except SpecificationError as exc:
        print(
            "reset on drift",
            str(exc).splitlines()[0],
            states(reset_target),
            (reset_app / "app.py").exists(),
        )
    print("pre-repeat", states(target))
    for _ in range(2):
        n = len(fixture.acceptance_runner.calls)
        invoke("speckit", "Demo", str(root))
        print("re-intake", states(target), "calls", len(fixture.acceptance_runner.calls) - n)
    # Occupied build directory rejects --code after companion cleanup.
    invoke("speckit", "Demo", str(root), "--code", str(feature))
    print(
        "after refused seed",
        (target / "MANIFEST.md").exists(),
        sorted((target / "blueprint/speckit").glob("*.md")),
    )


def clarification_and_database(work):
    for name in ("answer", "sqlite"):
        root = fixture._tree(work / (name + "-root"), clarify=name == "answer", farewell=False)
        feature = root / "specs/001-greeter"
        model = feature / "data-model.md"
        if name == "sqlite":
            model.write_text("# Greeting: id, name")
            (feature / "plan.md").write_text(fixture._GREETER_PLAN.replace("N/A", "SQLite"))
        assert invoke("init", name) == 0
        assert invoke("speckit", name, str(root)) == 0
        target = work / "targets" / name
        print("before change", name, states(target))
        if name == "sqlite":
            from drydock.plan_verify import verify

            print("SQLite buildability", verify(name, target))
            model.write_text("# Greeting: id, name, locale")
        else:
            (feature / "spec.md").write_text(fixture._GREETER_SPEC)
        delta = refit_target(target, runner=fixture.acceptance_runner)
        print("after change", name, states(target), delta.revisions, delta.resets)


def sqlite_build(work):
    name = "sqlbuild"
    root = fixture._tree(work / "sqlbuild-root", farewell=False)
    feature = root / "specs/001-greeter"
    (feature / "data-model.md").write_text("# Greeting: id, name")
    (feature / "plan.md").write_text(fixture._GREETER_PLAN.replace("N/A", "SQLite"))

    def with_store_proof(prompt, directory, **kwargs):
        if kwargs["parameters"]["node"] != "database":
            return fixture.acceptance_runner(prompt, directory, **kwargs)
        return fixture._Result(
            fixture._DATABASE_TEXT
            + """
## Programmatic Acceptance

### database-create
The repository records a named greeting.

```python
from persistence.testing import db_session
with db_session() as db:
    row = db.greetings.create(name="Alice")
    assert row.name == "Alice"
```
"""
        )

    def builder(prompt, directory, **kwargs):
        Path(directory, "app.py").write_text(fixture._APP)
        return fixture._Result("RESULT: SUCCESS\nCHANGED_FILES: app.py\n")

    with patch("drydock.llm.run_prompt", with_store_proof):
        assert invoke("init", name) == 0
        assert invoke("speckit", name, str(root)) == 0
    target = work / "targets" / name
    app = work / "build" / name
    try:
        result = build_target(name, target, build_dir=app, runner=builder, repair_attempts=0)
        print(
            "sqlite with proof",
            result.exit_code(),
            states(target),
            [p.relative_to(app).as_posix() for p in app.rglob("*.db")],
        )
    except SpecificationError as exc:
        print("sqlite with proof", str(exc))


def graph_and_acceptance(work):
    root = fixture._tree(work / "graph-root", farewell=False)
    feature = root / "specs/001-greeter"
    (feature / "tasks.md").write_text(
        "- [ ] T001 [US1] Provide greeting\n- [ ] T002 [US2] Consume (depends on T001)\n"
    )
    (feature / "contracts").mkdir()
    (feature / "contracts/api.md").write_text("GET /greet [NEEDS CLARIFICATION: permission?]")

    def scenario_only(prompt, directory, **kwargs):
        node = kwargs["parameters"]["node"]
        return fixture._Result(
            "## Programmatic Acceptance\n"
            + fixture._criterion(
                node + "-s1", "Greeting FR-001.", fixture._expected(node, node + "-s1")
            )
        )

    target = fixture._target(work / "graph")
    result = speckit.integrate("Demo", target, root, runner=scenario_only)
    index = json.loads(result.index.read_text())
    print(
        "task edge",
        index["nodes"][1]["depends"],
        "questions",
        index["questions"],
        "scenario only",
        [r["disposition"] for r in index["obligations"]],
    )


def main():
    with TemporaryDirectory() as scratch:
        work = Path(scratch)
        env = {
            "PATH": os.environ["PATH"],
            "HOME": str(work),
            "PYTHONPATH": os.environ["PYTHONPATH"],
            "DRYDOCK_WORKSPACE": scratch,
            "DRYDOCK_BUILD_DIRECTORY": str(work / "build"),
            "XDG_CONFIG_HOME": str(work / "config"),
            "DRYDOCK_MODEL": "sonnet",
            "GIT_AUTHOR_NAME": "Review",
            "GIT_COMMITTER_NAME": "Review",
            "GIT_AUTHOR_EMAIL": "review@example.invalid",
            "GIT_COMMITTER_EMAIL": "review@example.invalid",
        }
        with (
            patch.dict(os.environ, env, clear=True),
            patch("drydock.llm.run_prompt", fixture.acceptance_runner),
            patch("drydock.rigging_compact.run_prompt", return_value=fixture._Result("# Compact")),
        ):
            admission(work)
            graph_and_acceptance(work)
            evolution(work)
            clarification_and_database(work)
            sqlite_build(work)


if __name__ == "__main__":
    main()
