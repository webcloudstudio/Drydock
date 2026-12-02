"""``drydock speckit``: admission, pinning, Questions, graph, acceptance, database and build."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from drydock import build_git, speckit
from drydock.build_plan import parse_build_plan
from drydock.build_run import build_target
from drydock.errors import SpecificationError

_GREETER_SPEC = """# Feature Specification: Greeter

## User Scenarios & Testing

### User Story 1 - Greet a person (Priority: P1)

A user greets someone by name.

**Acceptance Scenarios**:

1. **Given** the name Bob, **When** the user runs greet, **Then** it prints `Hello, Bob`.

### User Story 2 - Greet loudly (Priority: P2)

A user greets someone loudly.

**Acceptance Scenarios**:

1. **Given** the name Bob and --loud, **When** the user runs greet, **Then** it prints `HELLO, BOB`.

## Requirements

- **FR-001**: The CLI MUST print a greeting for the given name.
"""

_GREETER_PLAN = """# Implementation Plan: Greeter

## Technical Context

**Language/Version**: Python 3.11
**Storage**: N/A
**Project Type**: single
"""

_FAREWELL_SPEC = """# Feature Specification: Farewell

### User Story 1 - Say goodbye (Priority: P1)

**Acceptance Scenarios**:

1. **Given** the name Ann, **When** the user runs farewell, **Then** it prints `Bye, Ann`.

## Requirements

- **FR-001**: The CLI MUST print a farewell. Depends on 001-greeter for name handling.
"""

_FAREWELL_TASKS = """# Tasks: Farewell

## Phase 1: Setup

- [ ] T001 Create farewell module skeleton

## Phase 3: User Story 1 - Say goodbye (Priority: P1)

- [x] T002 [US1] Implement farewell output in farewell.py

## Phase 4: Polish

- [ ] T003 Document the farewell command
"""


def _tree(root: Path, *, clarify: bool = False, farewell: bool = True) -> Path:
    (root / ".specify" / "memory").mkdir(parents=True)
    (root / ".specify" / "memory" / "constitution.md").write_text(
        "# Constitution\n\nSmall Python CLIs only.\n", encoding="utf-8"
    )
    greeter = root / "specs" / "001-greeter"
    greeter.mkdir(parents=True)
    spec = _GREETER_SPEC
    if clarify:
        spec = spec.replace(
            "A user greets someone loudly.",
            "A user greets someone loudly. [NEEDS CLARIFICATION: uppercase or exclamation?]",
        )
    (greeter / "spec.md").write_text(spec, encoding="utf-8")
    (greeter / "plan.md").write_text(_GREETER_PLAN, encoding="utf-8")
    if farewell:
        fare = root / "specs" / "002-farewell"
        fare.mkdir(parents=True)
        (fare / "spec.md").write_text(_FAREWELL_SPEC, encoding="utf-8")
        (fare / "tasks.md").write_text(_FAREWELL_TASKS, encoding="utf-8")
    return root


def _tree_hash(root: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        if path.is_file():
            digest.update(path.relative_to(root).as_posix().encode())
            digest.update(path.read_bytes())
    return digest.hexdigest()


class _Result:
    def __init__(self, text: str, ok: bool = True) -> None:
        self.text = text
        self.ok = ok
        self.execution_id = "fake"


_CHECKS = {
    "s1": "assert run('Bob') == 'Hello, Bob'",
}


def _criterion(check_id: str, intent: str, body: str) -> str:
    return (
        f"### {check_id}\n{intent}\n\n```python\n"
        "import subprocess, sys\n"
        "def run(*args):\n"
        "    out = subprocess.run([sys.executable, 'app.py', *args], capture_output=True, "
        "text=True)\n"
        "    return out.stdout.strip()\n"
        f"{body}\n```\n"
    )


def _expected(node: str, check_id: str) -> str:
    if "farewell" in node:
        return "assert run('bye', 'Ann') == 'Bye, Ann'"
    if node.endswith("us2"):
        return "assert run('Bob', '--loud') == 'HELLO, BOB'"
    return "assert run('Bob') == 'Hello, Bob'"


def acceptance_runner(prompt: str, working_directory, **kwargs):
    acceptance_runner.calls.append(kwargs.get("parameters", {}))
    node = kwargs["parameters"]["node"]
    if node == "database":
        return _Result(_DATABASE_TEXT)
    scenario_ids = sorted(set(re.findall(rf"`({re.escape(node)}-s\d+)`", prompt)))
    parts = ["## Programmatic Acceptance\n"]
    for check_id in scenario_ids:
        parts.append(_criterion(check_id, "Scenario (FR-001).", _expected(node, check_id)))
    parts.append(
        _criterion(
            f"{node}-exists",
            "The application entry point exists (FR-001).",
            "from pathlib import Path\nassert Path('app.py').is_file()",
        )
    )
    return _Result("\n".join(parts))


acceptance_runner.calls = []  # type: ignore[attr-defined]


@pytest.fixture(autouse=True)
def _reset():
    acceptance_runner.calls.clear()  # type: ignore[attr-defined]


def _target(tmp_path: Path) -> Path:
    target_dir = tmp_path / "targets" / "Demo"
    (target_dir / "blueprint").mkdir(parents=True)
    return target_dir


def _integrate(tmp_path: Path, root: Path, **kwargs):
    target_dir = kwargs.pop("target_dir", None) or _target(tmp_path)
    return target_dir, speckit.integrate(
        "Demo", target_dir, root, runner=acceptance_runner, **kwargs
    )


# ── Parsing ────────────────────────────────────────────────────────────────────────


def test_admission_namespaces_local_ids_and_reads_tasks(tmp_path):
    tree = speckit.admit(_tree(tmp_path / "sk"))

    ids = {o.id for f in tree.features for o in f.obligations}
    assert {"001-greeter/FR-001", "002-farewell/FR-001"} <= ids
    assert "001-greeter/US2-S1" in ids
    farewell = tree.features[1]
    assert [t.local_id for t in farewell.tasks] == ["T001", "T002", "T003"]
    assert farewell.tasks[1].story == 1 and farewell.tasks[1].checked
    assert farewell.prerequisites == ("001-greeter",)
    assert speckit.CONSTITUTION in tree.digests


def test_admission_rejects_a_tree_without_specs(tmp_path):
    (tmp_path / "empty").mkdir()
    with pytest.raises(SpecificationError, match="not a Spec Kit tree"):
        speckit.admit(tmp_path / "empty")


# ── Integration ────────────────────────────────────────────────────────────────────


def test_integrate_derives_graph_acceptance_and_never_writes_the_tree(tmp_path):
    root = _tree(tmp_path / "sk")
    before = _tree_hash(root)

    target_dir, result = _integrate(tmp_path, root)

    assert _tree_hash(root) == before
    plan = parse_build_plan(result.manifest)
    ids = [b.block_id for b in plan.blocks]
    assert ids.index("002-farewell-foundation") > ids.index("001-greeter-us1")
    nodes = plan.by_id()
    assert set(nodes["002-farewell-us1"].fields["depends"]) == {"002-farewell-foundation"}
    assert "002-farewell-us1" in nodes["002-farewell-polish"].fields["depends"]
    assert "integration" in nodes
    # Two execution nodes share the greeter feature; each owns its own companion.
    assert nodes["001-greeter-us1"].fields["implements"] == ("speckit/001-greeter-us1.md",)
    assert nodes["001-greeter-us2"].fields["implements"] == ("speckit/001-greeter-us2.md",)
    context = nodes["001-greeter-us1"].fields["context"]
    assert "specs/001-greeter/spec.md" in context and speckit.CONSTITUTION in context
    companion = (target_dir / "blueprint" / "speckit" / "001-greeter-us1.md").read_text()
    assert "### 001-greeter-us1-s1" in companion
    assert "**Given** the name Bob" in companion  # source scenario preserved verbatim
    index = json.loads(result.index.read_text())
    assert (
        index["digests"]["specs/001-greeter/spec.md"]
        == hashlib.sha256((root / "specs/001-greeter/spec.md").read_bytes()).hexdigest()
    )
    task = next(t for t in index["features"][1]["tasks"] if t["local_id"] == "T002")
    assert task["node"] == "002-farewell-us1" and task["upstream_checked"] is True
    assert {r["disposition"] for r in index["obligations"]} == {"automated"}
    assert result.unresolved == ()
    assert not list((target_dir / "blueprint").glob("FEATURE-*.md"))


def test_clarification_blocks_only_its_story(tmp_path):
    root = _tree(tmp_path / "sk", clarify=True)

    target_dir, result = _integrate(tmp_path, root)

    plan = parse_build_plan(result.manifest)
    assert plan.by_id()["001-greeter-us2"].state == "blocked/questions"
    assert plan.by_id()["001-greeter-us1"].state == "pending"
    decisions = json.loads((target_dir / "DECISIONS.json").read_text())
    question = next(d for d in decisions if d["story"] == "001-greeter-us2")
    assert "specs/001-greeter/spec.md:" in question["description"]


def test_missing_language_is_a_question_not_a_guess(tmp_path):
    root = _tree(tmp_path / "sk", farewell=False)
    (root / "specs" / "001-greeter" / "plan.md").unlink()
    (root / ".specify" / "memory" / "constitution.md").write_text("# Constitution\n")

    target_dir, result = _integrate(tmp_path, root)

    decisions = json.loads((target_dir / "DECISIONS.json").read_text())
    assert any(d["id"].endswith("-language") for d in decisions)
    assert all(b.state == "blocked/questions" for b in parse_build_plan(result.manifest).blocks)


def test_unsupported_language_and_mixed_ownership_fail_before_writing(tmp_path):
    root = _tree(tmp_path / "sk", farewell=False)
    plan = root / "specs" / "001-greeter" / "plan.md"
    plan.write_text(_GREETER_PLAN.replace("Python 3.11", "Rust 1.80"))
    with pytest.raises(SpecificationError, match="unsupported: language 'rust'"):
        _integrate(tmp_path, root)

    plan.write_text(_GREETER_PLAN)
    target_dir = _target(tmp_path / "other")
    (target_dir / "blueprint" / "FEATURE-Native.md").write_text("# FEATURE\n")
    with pytest.raises(SpecificationError, match="either Spec Kit or native"):
        _integrate(tmp_path, root, target_dir=target_dir)
    assert not (target_dir / "MANIFEST.md").exists()


def test_build_refuses_drifted_sources(tmp_path):
    root = _tree(tmp_path / "sk", farewell=False)
    target_dir, _ = _integrate(tmp_path, root)
    speckit.check_pins(target_dir)

    (root / "specs" / "001-greeter" / "spec.md").write_text(_GREETER_SPEC + "\nedited\n")

    with pytest.raises(SpecificationError, match="changed since they were pinned"):
        speckit.check_pins(target_dir)


# ── Build ──────────────────────────────────────────────────────────────────────────

_APP = """import sys
args = sys.argv[1:]
if args and args[0] == 'bye':
    print(f'Bye, {args[1]}')
elif '--loud' in args:
    print(f'Hello, {args[0]}'.upper())
else:
    print(f'Hello, {args[0]}')
"""


def _git_env(monkeypatch):
    for role in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{role}_NAME", "Build test")
        monkeypatch.setenv(f"GIT_{role}_EMAIL", "build@example.invalid")
    monkeypatch.setattr(
        "drydock.rigging_compact.run_prompt",
        lambda prompt, working_directory, **kwargs: _Result("# Compact\n\nBody\n"),
    )


def test_speckit_then_build_runs_real_acceptance_from_original_sources(tmp_path, monkeypatch):
    _git_env(monkeypatch)
    root = _tree(tmp_path / "sk", farewell=False)
    target_dir, _ = _integrate(tmp_path, root)
    build_dir = tmp_path / "build"
    prompts: list[str] = []
    failing = {"on": True}

    def builder(prompt, working_directory, **kwargs):
        prompts.append(prompt)
        if failing["on"]:
            return _Result("RESULT: FAILED\nFAILURE_SUMMARY: interrupted\n", ok=False)
        Path(working_directory, "app.py").write_text(_APP, encoding="utf-8")
        return _Result("RESULT: SUCCESS\nCHANGED_FILES: app.py\n")

    first = build_target("Demo", target_dir, build_dir=build_dir, runner=builder, repair_attempts=0)
    assert first.steps[0].state == "closed/failed"
    failing["on"] = False
    first_calls = len(prompts)
    # The original Spec Kit bytes reach the builder in place.
    assert "the user runs greet" in prompts[0]
    assert "Small Python CLIs only." in prompts[0]

    messages: list[str] = []
    build_target("Demo", target_dir, build_dir=build_dir, runner=builder, on_text=messages.append)

    plan = parse_build_plan(target_dir / "MANIFEST.md")
    assert all(b.state in {"closed/implemented", "closed/verified"} for b in plan.blocks)
    # US1's code already greets loudly, so US2 closes pre-satisfied with no agent call.
    assert any(m.startswith("presatisfied:") for m in messages)
    assert len(prompts) == first_calls + 1


@pytest.mark.parametrize("change", ["changed", "added", "missing"])
def test_full_reset_refuses_source_drift_before_mutation(tmp_path, monkeypatch, change):
    _git_env(monkeypatch)
    source = _tree(tmp_path / "sk", farewell=False)
    target, _ = _integrate(tmp_path, source)
    application = tmp_path / "application"

    def builder(prompt, working_directory, **kwargs):
        Path(working_directory, "app.py").write_text(_APP)
        return _Result("RESULT: SUCCESS\nCHANGED_FILES: app.py\n")

    build_target("Demo", target, build_dir=application, runner=builder)
    paths = source / "specs/001-greeter"
    if change == "changed":
        affected = paths / "spec.md"
        affected.write_text(affected.read_text() + "\nEdited.\n")
    elif change == "added":
        affected = paths / "research.md"
        affected.write_text("New research.\n")
    else:
        affected = paths / "plan.md"
        affected.unlink()
    accepted = _tree_hash(target)
    product = _tree_hash(application)

    def unexpected_builder(*args, **kwargs):
        pytest.fail("Build invoked the runner with stale Spec Kit pins")

    with pytest.raises(speckit.SpecKitDrift, match=affected.name):
        build_target("Demo", target, build_dir=application, reset=True, runner=unexpected_builder)
    assert _tree_hash(application) == product
    assert _tree_hash(target) == accepted


@pytest.mark.parametrize("change_binding", ["unchanged", "rebound", "malformed"])
def test_inflight_drift_restores_product_manifest_and_evidence(
    tmp_path, monkeypatch, change_binding
):
    _git_env(monkeypatch)
    source = _tree(tmp_path / "sk", farewell=False)
    target, _ = _integrate(tmp_path, source)
    application = tmp_path / "application"

    def builder(prompt, working_directory, **kwargs):
        assert working_directory == application
        Path(working_directory, "app.py").write_text(_APP)
        return _Result("RESULT: SUCCESS\nCHANGED_FILES: app.py\n")

    build_target("Demo", target, build_dir=application, runner=builder)
    accepted_manifest = (target / "MANIFEST.md").read_bytes()
    accepted_head = build_git.head(target)
    accepted_evidence = _tree_hash(target / "evidence")
    product = _tree_hash(application)
    changed = source / "specs/001-greeter/contracts/routes.md"
    changed.parent.mkdir()
    calls = 0

    def drifting_builder(prompt, working_directory, **kwargs):
        nonlocal calls
        calls += 1
        result = builder(prompt, working_directory, **kwargs)
        Path(working_directory, "unaccepted.txt").write_text("stale build output")
        changed.write_text("New external contract")
        if change_binding == "rebound":
            path = target / speckit.INDEX_FILENAME
            index = json.loads(path.read_bytes())
            index["digests"] = speckit.admit(source).digests
            path.write_text(json.dumps(index))
        elif change_binding == "malformed":
            (target / speckit.INDEX_FILENAME).write_text("[]")
        return result

    with pytest.raises(speckit.SpecKitDrift, match="routes.md"):
        build_target("Demo", target, build_dir=application, reset=True, runner=drifting_builder)
    assert calls == 1
    assert _tree_hash(application) == product
    assert (target / "MANIFEST.md").read_bytes() == accepted_manifest
    assert _tree_hash(target / "evidence") == accepted_evidence
    assert changed.read_text() == "New external contract"
    assert build_git.head(target) == accepted_head
    if change_binding == "rebound":
        speckit.check_pins(target)


def test_drift_after_checkpoint_restores_accepted_heads(tmp_path, monkeypatch):
    _git_env(monkeypatch)
    source = _tree(tmp_path / "sk", farewell=True)
    target, _ = _integrate(tmp_path, source)
    application = tmp_path / "application"

    def builder(prompt, working_directory, **kwargs):
        Path(working_directory, "app.py").write_text(_APP)
        return _Result("RESULT: SUCCESS\nCHANGED_FILES: app.py\n")

    build_target("Demo", target, build_dir=application, runner=builder)
    target_head = build_git.head(target)
    operator_notes = target / "operator-notes.txt"
    operator_notes.write_text("Prepared before Build")
    build_git.git(target, "add", "--", operator_notes.name)
    original_index = (target / ".git/index").read_bytes()
    app_head = build_git.head(application)
    manifest = (target / "MANIFEST.md").read_bytes()
    evidence = _tree_hash(target / "evidence")
    calls = 0

    def edit_after_checkpoint(step):
        nonlocal calls
        calls += 1
        assert build_git.head(target) != target_head
        (source / "specs/001-greeter/spec.md").write_text(_GREETER_SPEC + "\nLate edit.\n")

    with pytest.raises(speckit.SpecKitDrift, match="spec.md"):
        build_target(
            "Demo",
            target,
            build_dir=application,
            reset=True,
            runner=builder,
            on_step=edit_after_checkpoint,
        )
    assert calls >= 1
    assert build_git.head(target) == target_head
    assert (target / ".git/index").read_bytes() == original_index
    assert operator_notes.read_text() == "Prepared before Build"
    assert build_git.head(application) == app_head
    assert (target / "MANIFEST.md").read_bytes() == manifest
    assert _tree_hash(target / "evidence") == evidence


def test_bound_build_cli_preview_and_stale_reset_do_not_mutate(tmp_path, monkeypatch):
    from test_cli import run_cli

    monkeypatch.setenv("DRYDOCK_WORKSPACE", str(tmp_path))
    source = _tree(tmp_path / "sk", farewell=False)
    target, _ = _integrate(tmp_path, source)
    decision = {
        "id": "old-tooling",
        "type": "text",
        "severity": "blocking",
        "origin": "plan",
        "status": "open",
        "story": "001-greeter-us1",
        "description": "Authorize Python-package=example for test scope.",
    }
    (target / "DECISIONS.json").write_text(json.dumps([decision]))
    application = tmp_path / "application"
    application.mkdir()
    (application / "app.py").write_text(_APP)
    (target / "ERRORS.md").write_text("Prior error evidence")
    accepted = _tree_hash(target)
    product = _tree_hash(application)

    rc, out, err = run_cli(
        "build",
        "Demo",
        "--normalize-order",
        "--build-dir",
        str(application),
        "--dry-run",
    )
    assert rc == 0, out + err
    assert _tree_hash(target) == accepted
    assert _tree_hash(application) == product

    spec = source / "specs/001-greeter/spec.md"
    spec.write_text(spec.read_text() + "\nEdited.\n")
    rc, out, err = run_cli(
        "build",
        "Demo",
        "--normalize-order",
        "--build-dir",
        str(application),
        "--reset",
    )
    assert rc == 1 and "spec.md" in err, out + err
    assert _tree_hash(target) == accepted
    assert _tree_hash(application) == product


def test_versioned_build_rejects_drift_before_reconciliation(tmp_path, monkeypatch):
    source = _tree(tmp_path / "sk", farewell=False)
    target, _ = _integrate(tmp_path, source)
    ledger = target / "refit/specifications.jsonl"
    ledger.parent.mkdir()
    ledger.touch()
    (source / "specs/001-greeter/spec.md").write_text(_GREETER_SPEC + "\nChanged.\n")

    def unexpected_preflight(*args, **kwargs):
        pytest.fail("Version reconciliation ran with stale Spec Kit pins")

    monkeypatch.setattr("drydock.refit.version_preflight", unexpected_preflight)
    before = _tree_hash(target)
    with pytest.raises(speckit.SpecKitDrift, match="spec.md"):
        build_target("Demo", target, build_dir=tmp_path / "app")
    assert _tree_hash(target) == before


# ── Database ───────────────────────────────────────────────────────────────────────

_DATABASE_TEXT = """# DATABASE: Greeter

## `greetings`

| Field | Type | Notes |
|---|---|---|
| id | INTEGER PK | |
| name | TEXT | |

## Access Patterns

### FEATURE-GREETING-001 — Record greeting

| Field | Value |
|---|---|
| Owner | DATABASE.md |
| Access | write |
| Repository operation | `greetings.create` |
| Compatibility | rebuild |

Input: CreateGreeting

| Field | Type | Required |
|---|---|---|
| name | TEXT | yes |

Output: Greeting

| Field | Type |
|---|---|
| id | INTEGER |
| name | TEXT |
"""


def test_sqlite_without_data_model_is_a_question(tmp_path):
    root = _tree(tmp_path / "sk", farewell=False)
    plan = root / "specs" / "001-greeter" / "plan.md"
    plan.write_text(_GREETER_PLAN.replace("**Storage**: N/A", "**Storage**: SQLite"))

    target_dir, result = _integrate(tmp_path, root)

    decisions = json.loads((target_dir / "DECISIONS.json").read_text())
    assert any(d["id"].endswith("-data-model") for d in decisions)
    assert not (target_dir / "blueprint" / "DATABASE.md").exists()


def test_sqlite_data_model_normalizes_into_database_owner(tmp_path):
    root = _tree(tmp_path / "sk", farewell=False)
    feature = root / "specs" / "001-greeter"
    (feature / "plan.md").write_text(
        _GREETER_PLAN.replace("**Storage**: N/A", "**Storage**: SQLite")
    )
    (feature / "data-model.md").write_text("# Data Model\n\n## Greeting\n- id\n- name\n")

    target_dir, result = _integrate(tmp_path, root)

    database = (target_dir / "blueprint" / "DATABASE.md").read_text()
    assert speckit.database_defects(database) == ()
    nodes = parse_build_plan(result.manifest).by_id()
    assert nodes["database"].fields["implements"] == ("DATABASE.md",)
    assert "database" in nodes["001-greeter-us1"].fields["depends"]


def test_database_rejected_twice_fails_with_owner_defects(tmp_path):
    root = _tree(tmp_path / "sk", farewell=False)
    feature = root / "specs" / "001-greeter"
    (feature / "plan.md").write_text(
        _GREETER_PLAN.replace("**Storage**: N/A", "**Storage**: SQLite")
    )
    (feature / "data-model.md").write_text("# Data Model\n")
    target_dir = _target(tmp_path)
    (target_dir / "MANIFEST.md").write_text("Prior manifest")
    (target_dir / "TECHNOLOGY_STACK.md").write_text("Prior stack")
    (target_dir / "DECISIONS.json").write_text('[{"id":"existing"}]')
    previous = _tree_hash(target_dir)
    calls = []

    def bad(prompt, working_directory, **kwargs):
        calls.append(working_directory)
        assert not working_directory.is_relative_to(target_dir)
        return _Result("## Access Patterns\n\n| Operation | Owner |\n")

    with pytest.raises(SpecificationError, match="could not be normalized"):
        speckit.integrate("Demo", target_dir, root, runner=bad)
    assert len(calls) == 2
    assert _tree_hash(target_dir) == previous


@pytest.mark.parametrize("attempt", ["unchanged", "edited", "other-root", "corrupt-binding"])
def test_repeat_binding_refuses_before_cli_or_agent_writes(tmp_path, monkeypatch, attempt):
    from test_cli import run_cli

    _git_env(monkeypatch)
    monkeypatch.setenv("DRYDOCK_WORKSPACE", str(tmp_path))
    build_root = tmp_path / "unused-build-root"
    monkeypatch.setenv("DRYDOCK_BUILD_DIRECTORY", str(build_root))
    source = _tree(tmp_path / "sk", farewell=False)
    target, _ = _integrate(tmp_path, source)
    application = tmp_path / "application"

    def builder(prompt, working_directory, **kwargs):
        Path(working_directory, "app.py").write_text(_APP)
        return _Result("RESULT: SUCCESS\nCHANGED_FILES: app.py\n")

    build_target("Demo", target, build_dir=application, runner=builder)
    if attempt == "edited":
        path = source / "specs/001-greeter/spec.md"
        path.write_text(path.read_text() + "\nLater edit.\n")
    elif attempt == "other-root":
        source = _tree(tmp_path / "elsewhere", farewell=False)
    elif attempt == "corrupt-binding":
        (target / speckit.INDEX_FILENAME).write_text("invalid")
    accepted = _tree_hash(target)
    product = _tree_hash(application)
    source_hash = _tree_hash(source)

    def unexpected_runner(*args, **kwargs):
        pytest.fail("Initial integration invoked the agent for an existing binding")

    monkeypatch.setattr("drydock.llm.run_prompt", unexpected_runner)
    rc, out, err = run_cli("speckit", "Demo", str(source), "--code", str(application))
    assert rc == 1 and "already has a Spec Kit binding" in err, out + err
    assert _tree_hash(target) == accepted
    assert _tree_hash(application) == product
    assert _tree_hash(source) == source_hash
    assert not build_root.exists()


def test_occupied_seed_refuses_before_preparation(tmp_path, monkeypatch):
    from test_cli import run_cli

    monkeypatch.setenv("DRYDOCK_WORKSPACE", str(tmp_path))
    monkeypatch.setenv("DRYDOCK_BUILD_DIRECTORY", str(tmp_path / "build"))
    source = _tree(tmp_path / "sk", farewell=False)
    target = _target(tmp_path)
    (target / "MANIFEST.md").write_text("Prior manifest")
    (target / "TECHNOLOGY_STACK.md").write_text("Prior stack")
    companions = target / "blueprint/speckit"
    companions.mkdir()
    (companions / "001-greeter-us1.md").write_text("Prior companion")
    code = tmp_path / "existing"
    code.mkdir()
    (code / "app.py").write_text(_APP)
    build = tmp_path / "build/Demo"
    build.mkdir(parents=True)
    (build / "keep.py").write_text("Existing application")
    accepted = _tree_hash(target)
    product = _tree_hash(build)

    def unexpected_runner(*args, **kwargs):
        pytest.fail("Initial integration invoked the agent for an occupied seed destination")

    monkeypatch.setattr("drydock.llm.run_prompt", unexpected_runner)
    rc, out, err = run_cli("speckit", "Demo", str(source), "--code", str(code))
    assert rc == 1 and "already holds an application" in err, out + err
    assert _tree_hash(target) == accepted
    assert _tree_hash(build) == product
    assert not (target / ".git").exists()


def test_seed_destination_cannot_alias_source_tree(tmp_path):
    source = _tree(tmp_path / "sk", farewell=False)
    target = _target(tmp_path)
    code = tmp_path / "existing"
    code.mkdir()
    (code / "app.py").write_text(_APP)
    alias = tmp_path / "alias"
    alias.symlink_to(source, target_is_directory=True)
    before = _tree_hash(source)

    def unexpected_runner(*args, **kwargs):
        pytest.fail("Initial integration invoked the agent with an aliased seed")

    with pytest.raises(SpecificationError, match="overlaps the Spec Kit tree"):
        speckit.integrate(
            "Demo",
            target,
            source,
            code_dir=code,
            build_dir=alias / "Demo",
            runner=unexpected_runner,
        )
    assert not (target / speckit.INDEX_FILENAME).exists()
    assert _tree_hash(source) == before


def test_manifest_activation_rechecks_sources_after_installing_dependencies(tmp_path, monkeypatch):
    source = _tree(tmp_path / "sk", farewell=False)
    target = _target(tmp_path)
    previous = _tree_hash(target)
    original = speckit._write_image
    spec = source / "specs/001-greeter/spec.md"

    def edit_during_publication(path, image):
        original(path, image)
        if path == target / speckit.INDEX_FILENAME:
            assert not (target / "MANIFEST.md").exists()
            spec.write_text(spec.read_text() + "\nLate edit.\n")

    monkeypatch.setattr(speckit, "_write_image", edit_during_publication)
    with pytest.raises(speckit.SpecKitDrift, match="spec.md"):
        _integrate(tmp_path, source, target_dir=target)
    assert _tree_hash(target) == previous
    assert spec.read_text().endswith("Late edit.\n")


def test_intake_uses_captured_sources_and_refuses_mid_operation_edits(tmp_path):
    source = _tree(tmp_path / "sk", farewell=False)
    feature = source / "specs/001-greeter"
    contracts = feature / "contracts"
    contracts.mkdir()
    contract = contracts / "workflow.md"
    contract.write_text("Original contract.\n")
    target = _target(tmp_path)
    prior = _tree_hash(target)
    code = tmp_path / "existing"
    code.mkdir()
    (code / "app.py").write_text(_APP)
    build = tmp_path / "new-root/Demo"
    prompts = []

    def edit_contract(prompt, working_directory, **kwargs):
        assert not working_directory.is_relative_to(target)
        prompts.append(prompt)
        contract.write_text("Modified contract.\n")
        return acceptance_runner(prompt, working_directory, **kwargs)

    with pytest.raises(speckit.SpecKitDrift, match="workflow.md"):
        speckit.integrate(
            "Demo", target, source, code_dir=code, build_dir=build, runner=edit_contract
        )
    assert len(prompts) == 2
    assert all("Original contract." in prompt for prompt in prompts)
    assert all("Modified contract." not in prompt for prompt in prompts)
    assert contract.read_text() == "Modified contract.\n"
    assert _tree_hash(target) == prior
    assert not build.parent.exists()


def test_initialized_workspace_and_seed_survive_publication_failure_then_retry(
    tmp_path, monkeypatch
):
    from drydock.init_target import init_target

    _git_env(monkeypatch)
    target = init_target("Demo", tmp_path / "targets").target_dir
    decisions = [{"id": "commander", "origin": "plan", "override_text": "Keep this directive."}]
    decisions_bytes = json.dumps(decisions).encode()
    (target / "DECISIONS.json").write_bytes(decisions_bytes)
    (target / "QuarterDeck/console.yaml").write_text("Commander config")
    initial = _tree_hash(target)
    source = _tree(tmp_path / "sk", farewell=False)
    code = tmp_path / "existing"
    code.mkdir()
    (code / "app.py").write_bytes(_APP.encode())
    (code / ".git").mkdir()
    (code / ".git/ignored").write_text("local Git state")
    seed = tmp_path / "build/Demo"
    seed.mkdir(parents=True)
    seed.chmod(0o750)
    write_image = speckit._write_image

    def fail_manifest(path, image):
        if path == target / "MANIFEST.md":
            assert (seed / "app.py").is_file()
            assert (target / speckit.INDEX_FILENAME).is_file()
            assert not path.exists()
            raise OSError("injected promotion failure")
        return write_image(path, image)

    monkeypatch.setattr(speckit, "_write_image", fail_manifest)
    with pytest.raises(SpecificationError, match="injected promotion failure"):
        speckit.integrate(
            "Demo", target, source, code_dir=code, build_dir=seed, runner=acceptance_runner
        )
    assert _tree_hash(target) == initial
    assert not tuple(seed.iterdir())
    assert seed.stat().st_mode & 0o777 == 0o750

    monkeypatch.setattr(speckit, "_write_image", write_image)
    published = speckit.integrate(
        "Demo",
        target,
        source,
        code_dir=code,
        build_dir=seed,
        runner=acceptance_runner,
    )
    assert published.index.is_file()
    assert all(path.is_file() for path in published.companions)
    assert (seed / "app.py").read_bytes() == (code / "app.py").read_bytes()
    assert not (seed / ".git").exists()
    assert (target / "DECISIONS.json").read_bytes() == decisions_bytes
    assert (target / "QuarterDeck/console.yaml").read_text() == "Commander config"
    assert (target / "blueprint/sources/.gitkeep").is_file()
    assert (target / "blueprint/changes/.gitkeep").is_file()


# ── CLI ────────────────────────────────────────────────────────────────────────────


def test_cli_help_and_usage_exit_codes():
    ok = subprocess.run(
        [sys.executable, "-m", "drydock", "speckit", "--help"], capture_output=True, text=True
    )
    assert ok.returncode == 0 and "<speckit-root>" in ok.stdout
    usage = subprocess.run(
        [sys.executable, "-m", "drydock", "speckit"], capture_output=True, text=True
    )
    assert usage.returncode == 2


def test_story_prerequisite_cycle_fails_before_the_manifest_is_written(tmp_path):
    root = _tree(tmp_path / "sk", farewell=False)
    (root / "specs" / "001-greeter" / "tasks.md").write_text(
        "# Tasks\n\n## Dependencies\n\n"
        "- User Story 1 depends on User Story 2\n"
        "- User Story 2 depends on User Story 1\n",
        encoding="utf-8",
    )
    target_dir = _target(tmp_path)

    with pytest.raises(SpecificationError, match="cycle"):
        speckit.integrate("Demo", target_dir, root, runner=acceptance_runner)
    assert not (target_dir / "MANIFEST.md").exists()
    assert acceptance_runner.calls == []  # type: ignore[attr-defined]
