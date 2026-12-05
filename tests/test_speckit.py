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

1. **Given** the name Bob, **When** the user runs greet (`python app.py Bob`), **Then** it prints `Hello, Bob`.

### User Story 2 - Greet loudly (Priority: P2)

A user greets someone loudly.

**Acceptance Scenarios**:

1. **Given** the name Bob and --loud, **When** the user runs greet (`python app.py Bob --loud`), **Then** it prints `HELLO, BOB`.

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

1. **Given** the name Ann, **When** the user runs farewell (`python app.py bye Ann`), **Then** it prints `Bye, Ann`.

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
        return _Result(_DATABASE_TEXT + _DATABASE_PROOF)
    scenario_ids = sorted(set(re.findall(rf"`({re.escape(node)}-s\d+)`", prompt)))
    parts = ["## Programmatic Acceptance\n"]
    for check_id in scenario_ids:
        parts.append(_criterion(check_id, "Scenario (FR-001).", _expected(node, check_id)))
    parts.append(
        f"### {node}-exists\nThe application entry point exists (FR-001).\n\n```python\n"
        "from pathlib import Path\nassert Path('app.py').is_file()\n```\n"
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


def _remove_owner_lineage(index_path):
    """Retain a v1-binding fixture for the in-place Build recovery controls."""
    index = json.loads(index_path.read_text())
    index.pop("revision_binding")
    index_path.write_text(json.dumps(index))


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
    target, binding = _integrate(tmp_path, source)
    _remove_owner_lineage(binding.index)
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
    target, binding = _integrate(tmp_path, source)
    _remove_owner_lineage(binding.index)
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


_DATABASE_PROOF = """
## Programmatic Acceptance

=== AC database-create ===
Intent: The repository records a named greeting.
from persistence.testing import db_session

name = "Alice"
with db_session() as db:
    row = db.greetings.create(name=name)
    assert row.name == name
    assert row.id > 0
=== END AC database-create ===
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


def _sqlite_source(tmp_path):
    root = _tree(tmp_path / "sk", farewell=False)
    feature = root / "specs/001-greeter"
    (feature / "plan.md").write_text(
        _GREETER_PLAN.replace("**Storage**: N/A", "**Storage**: SQLite")
    )
    (feature / "data-model.md").write_text("# Data Model\n\n## Greeting\n- id\n- name\n")
    return root


@pytest.mark.parametrize(
    ("code", "reason"),
    [
        ("", "declares no Programmatic Acceptance"),
        ("assert (", "criterion is not valid Python"),
        (
            "from persistence.testing import db_session\n"
            "with db_session() as db:\n"
            "    # db.greetings.create(name='A')\n"
            "    assert db is not None",
            "repository operation `greetings.create`",
        ),
        (
            "from persistence.testing import db_session\n"
            "with db_session() as db:\n"
            "    if False:\n"
            "        db.greetings.create(name='A')\n"
            "    assert db is not None",
            "repository operation `greetings.create`",
        ),
        (
            "from persistence.testing import db_session\n"
            "with db_session() as db:\n"
            "    def unused():\n"
            "        db.greetings.create(name='A')\n"
            "    assert db is not None",
            "repository operation `greetings.create`",
        ),
        (
            "from persistence.testing import db_session\n"
            "with db_session() as db:\n"
            "    db.greetings.create(name='A')\n"
            "    assert True",
            "repository operation `greetings.create`",
        ),
    ],
    ids=["schema-only", "syntax", "comment", "dead-branch", "uncalled-helper", "vacuous"],
)
def test_sqlite_normalization_refuses_unusable_or_unexercised_proof(tmp_path, code, reason):
    proof = (
        f"\n## Programmatic Acceptance\n\n=== AC candidate ===\n"
        f"Intent: Exercise the store.\n{code}\n=== END AC candidate ===\n"
        if code
        else ""
    )
    source = _sqlite_source(tmp_path)
    target = _target(tmp_path)
    source_before = _tree_hash(source)
    target_before = _tree_hash(target)
    prompts = []

    def invalid(prompt, working_directory, **kwargs):
        assert kwargs["parameters"]["node"] == "database"
        assert not working_directory.is_relative_to(target)
        prompts.append(prompt)
        return _Result(_DATABASE_TEXT + proof)

    with pytest.raises(SpecificationError, match=reason):
        speckit.integrate("Demo", target, source, runner=invalid)
    assert len(prompts) == 2
    assert "Previous attempt rejected" in prompts[1]
    assert reason in prompts[1]
    # The retry edits the rejected candidate rather than regenerating from scratch.
    assert '<rejected path="DATABASE.md">' in prompts[1]
    assert _DATABASE_TEXT.strip().splitlines()[0] in prompts[1].split("<rejected")[1]
    assert _tree_hash(source) == source_before
    assert _tree_hash(target) == target_before
    assert not (target / "blueprint/DATABASE.md").exists()


def test_sqlite_normalization_retries_before_greenfield_build(tmp_path, monkeypatch):
    import sqlite3

    from drydock.plan_verify import verify

    _git_env(monkeypatch)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("DATABASE_PATH", raising=False)
    source = _sqlite_source(tmp_path)
    source_before = _tree_hash(source)
    target = _target(tmp_path)
    database_prompts = []

    def correct_second_reply(prompt, working_directory, **kwargs):
        if kwargs["parameters"]["node"] != "database":
            return acceptance_runner(prompt, working_directory, **kwargs)
        assert not (target / "blueprint/DATABASE.md").exists()
        database_prompts.append(prompt)
        return _Result(_DATABASE_TEXT + (_DATABASE_PROOF if len(database_prompts) == 2 else ""))

    result = speckit.integrate("Demo", target, source, runner=correct_second_reply)
    assert len(database_prompts) == 2
    assert "declares no Programmatic Acceptance" in database_prompts[1]
    assert verify("Demo", target).ok
    assert (
        (target / "blueprint/DATABASE.md")
        .read_text()
        .endswith(_DATABASE_TEXT.rstrip() + "\n" + _DATABASE_PROOF)
    )

    built = build_target(
        "Demo",
        target,
        build_dir=tmp_path / "app",
        runner=_versioned_builder(_APP),
        repair_attempts=0,
    )
    assert built.exit_code() == 0
    database_step = next(step for step in built.steps if step.block_id == "database")
    assert database_step.execution_id is None
    assert [(check.source, check.passed) for check in database_step.owned_acceptance] == [
        ("DATABASE.md", True)
    ]
    assert parse_build_plan(result.manifest).by_id()["database"].state == "closed/verified"
    assert (built.build_dir / "persistence/testing.py").is_file()
    path = built.build_dir / "data/app.db"
    with sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True) as store:
        assert [column[1] for column in store.execute("PRAGMA table_info(greetings)")] == [
            "id",
            "name",
        ]
        assert store.execute("SELECT count(*) FROM greetings").fetchone() == (0,)
    assert _tree_hash(source) == source_before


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


# ── Versioned Refit ────────────────────────────────────────────────────────────────


def _bound_edit_setup(tmp_path, monkeypatch):
    _git_env(monkeypatch)
    source = _tree(tmp_path / "sk", farewell=False)
    feature = source / "specs/001-greeter"
    spec = feature / "spec.md"
    spec.write_text(
        _GREETER_SPEC.replace(
            "## Requirements",
            "### User Story 3 - Confirm default output (Priority: P3)\n\n"
            "1. **Given** Bob, **When** the user uses the default option, "
            "**Then** it prints `Hello, Bob`.\n\n## Requirements",
        )
    )
    (feature / "tasks.md").write_text(
        "# Tasks\n\n"
        "- [ ] T001 [US1] Provide default greeting\n"
        "- [ ] T002 [US2] Provide loud greeting\n"
        "- [ ] T003 [US3] Confirm default output\n\n"
        "US3 depends on US2.\n"
    )
    target, _ = _integrate(tmp_path, source)
    app = tmp_path / "app"
    initial_result = build_target("Demo", target, build_dir=app, runner=_versioned_builder(_APP))
    assert initial_result.exit_code() == 0
    for step in initial_result.steps:
        assert {check.source for check in step.owned_acceptance} == {f"speckit/{step.block_id}.md"}
    return source, spec, target, app


def _versioned_builder(data):
    def build(prompt, working_directory, **kwargs):
        (working_directory / "app.py").write_text(data)
        return _Result("RESULT: SUCCESS\nCHANGED_FILES: app.py\n")

    return build


def _edited_acceptance(prompt, working_directory, **kwargs):
    result = acceptance_runner(prompt, working_directory, **kwargs)
    if kwargs["parameters"]["node"] == "001-greeter-us2":
        assert "GREETINGS, BOB" in prompt
        return _Result(result.text.replace("HELLO, BOB", "GREETINGS, BOB"))
    return result


def _edit_loud_story(spec):
    spec.write_text(spec.read_text().replace("HELLO, BOB", "GREETINGS, BOB"))


def _owner_map(pins):
    return {owner.node: owner for owner in pins.revision.owners}


def _published_for(target, app):
    from drydock.refit_build import passing_states

    return next(state for state in passing_states(target) if state["workspace"] == str(app))


def test_bound_story_refit_revisions_and_publication_recovery(tmp_path, monkeypatch):
    from drydock.refit import refit_target
    from drydock.refit_build import BuildPublication
    from drydock.refit_records import read_records
    from drydock.specification_lineage import Registry

    _, spec, target, app = _bound_edit_setup(tmp_path, monkeypatch)
    old_pins = speckit.build_pins(target)
    old = _owner_map(old_pins)
    before = _published_for(target, app)
    assert before["speckit_accepted_source"] == old_pins.revision.source_id
    assert before["applied"] == {owner.identity: 1 for owner in old.values()}

    clone = tmp_path / "clone"
    build_git.git(tmp_path, "clone", "-q", str(app), str(clone))
    assert (
        build_target("Demo", target, build_dir=clone, runner=_versioned_builder(_APP)).exit_code()
        == 0
    )
    clone_before = _published_for(target, clone)

    source_path = target / "refit/specifications.jsonl"
    proof_path = target / "refit/criteria.jsonl"
    old_proof = read_records(proof_path)
    old_companion = (target / old["001-greeter-us1"].path).read_bytes()
    initial_state = parse_build_plan(target / "MANIFEST.md").by_id()["001-greeter-us1"].state
    _edit_loud_story(spec)
    edited = spec.read_bytes()
    calls = []

    def author(prompt, working_directory, **kwargs):
        calls.append(kwargs["parameters"]["node"])
        return _edited_acceptance(prompt, working_directory, **kwargs)

    refitted = refit_target(target, runner=author)
    assert refitted.exit_code() == 0
    assert calls == ["001-greeter-us2"]
    candidate_pins = speckit.build_pins(target)
    candidate = _owner_map(candidate_pins)
    assert candidate_pins.revision.source_id != old_pins.revision.source_id
    assert {node: owner.identity for node, owner in candidate.items()} == {
        node: owner.identity for node, owner in old.items()
    }
    assert refitted.revisions == [
        (candidate[node].path, 2) for node in ("001-greeter-us2", "001-greeter-us3")
    ]
    plan = parse_build_plan(target / "MANIFEST.md")
    expected_reset = ("001-greeter-us2", "001-greeter-us3")
    assert refitted.resets[0].reset_ids == expected_reset
    assert all(plan.by_id()[node].state == "pending" for node in expected_reset)
    assert plan.by_id()["001-greeter-us1"].state == initial_state
    assert old["001-greeter-us1"] == candidate["001-greeter-us1"]
    assert (target / old["001-greeter-us1"].path).read_bytes() == old_companion
    assert _published_for(target, app) == before
    assert read_records(proof_path) == old_proof
    registry = Registry.load(target)
    assert [
        row["revision"] for row in registry.revisions[candidate["001-greeter-us2"].identity]
    ] == [1, 2]

    def unexpected(*args, **kwargs):
        pytest.fail("Unchanged bound Refit invoked the author")

    proposal_receipt = source_path.read_bytes()
    assert not refit_target(target, runner=unexpected).revisions
    assert source_path.read_bytes() == proposal_receipt
    failed = build_target(
        "Demo",
        target,
        build_dir=app,
        story_id="001-greeter-us2",
        runner=_versioned_builder("print('wrong candidate output')\n"),
        repair_attempts=0,
    )
    assert failed.exit_code() == 1
    assert (app / "app.py").read_text() == _APP
    assert _published_for(target, app) == before
    assert _published_for(target, clone) == clone_before
    assert read_records(proof_path)[: len(old_proof)] == old_proof

    class Interrupted(RuntimeError):
        pass

    original_init = BuildPublication.__init__

    def interrupt(phase):
        if phase == "prepared":
            raise Interrupted("stop before application publication")

    def inject(self, *args, **kwargs):
        return original_init(self, *args, failpoint=interrupt, **kwargs)

    monkeypatch.setattr(BuildPublication, "__init__", inject)
    updated_app = _APP.replace(
        "print(f'Hello, {args[0]}'.upper())", "print(f'GREETINGS, {args[0].upper()}')"
    )
    with pytest.raises(Interrupted, match="stop before application publication"):
        build_target(
            "Demo",
            target,
            build_dir=app,
            story_id="001-greeter-us2",
            runner=_versioned_builder(updated_app),
            repair_attempts=0,
        )
    assert (app / "app.py").read_text() == _APP
    assert _published_for(target, app) == before
    monkeypatch.setattr(BuildPublication, "__init__", original_init)

    recovered = BuildPublication(target, app, source_pins=candidate_pins)
    recovered.abandon()
    assert (app / "app.py").read_text() == updated_app
    partial = _published_for(target, app)
    assert partial["applied"][candidate["001-greeter-us2"].identity] == 2
    assert partial["applied"][candidate["001-greeter-us3"].identity] == 1
    assert partial["speckit_accepted_source"] == old_pins.revision.source_id
    assert not recovered.journal_path.exists()

    final = build_target(
        "Demo",
        target,
        build_dir=app,
        runner=_versioned_builder(updated_app),
        repair_attempts=0,
    )
    assert final.exit_code() == 0
    passing = _published_for(target, app)
    assert passing["applied"] == {owner.identity: owner.revision for owner in candidate.values()}
    assert passing["speckit_accepted_source"] == candidate_pins.revision.source_id
    assert _published_for(target, clone) == clone_before
    assert not refit_target(target, runner=unexpected).revisions
    assert source_path.read_bytes() == proposal_receipt
    assert spec.read_bytes() == edited


def test_bound_refit_recovers_committed_intake_without_reauthoring(tmp_path, monkeypatch):
    from drydock.refit import refit_target
    from drydock.refit_records import read_records
    from drydock.refit_transaction import RefitEnv, incomplete_operations

    _, spec, target, app = _bound_edit_setup(tmp_path, monkeypatch)
    old_pins = speckit.build_pins(target)
    before = _published_for(target, app)
    source_records = target / "refit/specifications.jsonl"
    old_rows = read_records(source_records)
    _edit_loud_story(spec)

    def interrupt(phase):
        if phase == "after_source_commit":
            raise RuntimeError("injected after source commit")

    with pytest.raises(RuntimeError, match="injected after source commit"):
        refit_target(target, runner=_edited_acceptance, env=RefitEnv(failpoint=interrupt))
    assert len(incomplete_operations(target)) == 1
    assert read_records(source_records) == old_rows
    assert _published_for(target, app) == before

    def unexpected(*args, **kwargs):
        pytest.fail("Refit reauthored a journaled proposal")

    assert not refit_target(target, runner=unexpected).revisions
    assert not incomplete_operations(target)
    assert len(read_records(source_records)) == len(old_rows) + 2
    assert speckit.build_pins(target).revision.source_id != old_pins.revision.source_id
    assert _published_for(target, app) == before


def test_bound_refit_rejects_journal_boundary_drift_then_applies_local_question(
    tmp_path, monkeypatch
):
    from drydock.refit import refit_target
    from drydock.refit_transaction import RefitEnv, incomplete_operations

    _, spec, target, app = _bound_edit_setup(tmp_path, monkeypatch)
    pins = speckit.build_pins(target)
    manifest = (target / "MANIFEST.md").read_bytes()
    before = _published_for(target, app)
    _edit_loud_story(spec)

    def edit_at_commit(phase):
        if phase == "before_source_commit":
            spec.write_text(
                spec.read_text().replace(
                    "A user greets someone loudly.",
                    "A user greets loudly. [NEEDS CLARIFICATION: punctuation?]",
                )
            )

    with pytest.raises(speckit.SpecKitDrift, match="during Refit"):
        refit_target(target, runner=_edited_acceptance, env=RefitEnv(failpoint=edit_at_commit))
    assert not incomplete_operations(target)
    assert speckit.build_pins(target) == pins
    assert (target / "MANIFEST.md").read_bytes() == manifest
    assert _published_for(target, app) == before
    refitted = refit_target(target, runner=_edited_acceptance)
    assert refitted.resets[0].reset_ids == ("001-greeter-us2", "001-greeter-us3")
    nodes = parse_build_plan(target / "MANIFEST.md").by_id()
    assert nodes["001-greeter-us2"].state == "blocked/questions"
    assert nodes["001-greeter-us1"].state == "closed/verified"


def test_v1_bound_refit_refuses_without_writing(tmp_path, monkeypatch):
    from test_cli import run_cli

    _git_env(monkeypatch)
    monkeypatch.setenv("DRYDOCK_WORKSPACE", str(tmp_path))
    source = _tree(tmp_path / "sk", farewell=False)
    target, result = _integrate(tmp_path, source)
    _remove_owner_lineage(result.index)
    build_git.prepare(target)
    build_git.checkpoint(target, "Legacy binding fixture")
    before = _tree_hash(target)
    rc, out, err = run_cli("refit", "Demo")
    assert rc == 1 and "no immutable story-owner lineage" in err, out + err
    assert _tree_hash(target) == before


def test_versioned_build_pins_owner_map_even_when_input_digests_match(tmp_path, monkeypatch):
    _, _, target, app = _bound_edit_setup(tmp_path, monkeypatch)
    before = _published_for(target, app)
    manifest = (target / "MANIFEST.md").read_bytes()
    index_path = target / speckit.INDEX_FILENAME
    captured = json.loads(index_path.read_text())
    calls = []

    def change_map(prompt, working_directory, **kwargs):
        calls.append(working_directory)
        replaced = json.loads(index_path.read_text())
        replaced["revision_binding"]["owners"][0]["revision"] += 1
        assert replaced["digests"] == captured["digests"]
        index_path.write_text(json.dumps(replaced))
        return _versioned_builder("print('new candidate')\n")(prompt, working_directory, **kwargs)

    with pytest.raises(speckit.SpecKitDrift, match=speckit.INDEX_FILENAME):
        build_target("Demo", target, build_dir=app, runner=change_map, reset=True)
    assert len(calls) == 1 and calls[0] != app
    assert (app / "app.py").read_text() == _APP
    assert _published_for(target, app) == before
    assert (target / "MANIFEST.md").read_bytes() == manifest


def test_bound_refit_preserves_a_competing_target_edit_during_authoring(tmp_path, monkeypatch):
    from drydock.refit import refit_target

    _, spec, target, app = _bound_edit_setup(tmp_path, monkeypatch)
    _edit_loud_story(spec)
    pins = speckit.build_pins(target)
    old_state = _published_for(target, app)
    manifest = target / "MANIFEST.md"
    competing_bytes = manifest.read_bytes() + b"\n<!-- Concurrent operator note -->\n"

    def mutate_target(prompt, working_directory, **kwargs):
        manifest.write_bytes(competing_bytes)
        return _edited_acceptance(prompt, working_directory, **kwargs)

    with pytest.raises(SpecificationError, match="Target changed during Refit authoring"):
        refit_target(target, runner=mutate_target)
    assert manifest.read_bytes() == competing_bytes
    assert speckit.build_pins(target) == pins
    assert _published_for(target, app) == old_state


@pytest.mark.parametrize("new_intake", ["story", "checkbox", "feature"])
def test_second_refit_can_supersede_untouched_prepared_candidate(tmp_path, monkeypatch, new_intake):
    from drydock.refit import refit_target
    from drydock.refit_build import BuildPublication

    source, spec, target, app = _bound_edit_setup(tmp_path, monkeypatch)
    old = _published_for(target, app)
    _edit_loud_story(spec)
    refit_target(target, runner=_edited_acceptance)
    first_pins = speckit.build_pins(target)
    original_init = BuildPublication.__init__

    def stop_prepared(phase):
        if phase == "prepared":
            raise RuntimeError("interrupted candidate")

    def inject(self, *args, **kwargs):
        return original_init(self, *args, failpoint=stop_prepared, **kwargs)

    monkeypatch.setattr(BuildPublication, "__init__", inject)
    first_app = _APP.replace(
        "print(f'Hello, {args[0]}'.upper())", "print(f'GREETINGS, {args[0].upper()}')"
    )
    with pytest.raises(RuntimeError, match="interrupted candidate"):
        build_target(
            "Demo",
            target,
            build_dir=app,
            story_id="001-greeter-us2",
            runner=_versioned_builder(first_app),
            repair_attempts=0,
        )
    assert _published_for(target, app) == old
    assert (app / "app.py").read_text() == _APP
    monkeypatch.setattr(BuildPublication, "__init__", original_init)

    author = acceptance_runner
    updated = first_app
    if new_intake == "story":
        spec.write_text(spec.read_text().replace("GREETINGS, BOB", "WELCOME, BOB"))
        updated = first_app.replace("GREETINGS", "WELCOME")

        def author(prompt, working_directory, **kwargs):
            result = acceptance_runner(prompt, working_directory, **kwargs)
            assert "WELCOME, BOB" in prompt
            return _Result(result.text.replace("HELLO, BOB", "WELCOME, BOB"))

    elif new_intake == "checkbox":
        tasks = source / "specs/001-greeter/tasks.md"
        tasks.write_text(tasks.read_text().replace("[ ] T002", "[x] T002"))
        author = _forbidden_refit_author
    else:
        future = source / "specs/002-farewell-new/spec.md"
        future.parent.mkdir()
        future.write_text(_FAREWELL_SPEC)

    refitted = refit_target(target, runner=author)
    latest = speckit.build_pins(target)
    assert latest.digests != first_pins.digests
    if new_intake == "checkbox":
        assert not refitted.revisions and not refitted.resets
        assert latest.revision.source_id == first_pins.revision.source_id
    else:
        assert {revision for _, revision in refitted.revisions} == (
            {3} if new_intake == "story" else {1}
        )
        assert latest.revision.source_id != first_pins.revision.source_id
    assert _published_for(target, app) == old
    assert (
        build_target("Demo", target, build_dir=app, runner=_versioned_builder(updated)).exit_code()
        == 0
    )
    assert (app / "app.py").read_text() == updated
    assert _published_for(target, app)["speckit_accepted_source"] == latest.revision.source_id


def test_bound_refit_git_refusal_restores_its_worktree_and_index(tmp_path, monkeypatch):
    from drydock import target_git
    from drydock.refit import refit_target
    from drydock.refit_transaction import incomplete_operations

    _, spec, target, app = _bound_edit_setup(tmp_path, monkeypatch)
    _edit_loud_story(spec)
    (target / "operator.txt").write_text("Prepared operator change")
    build_git.git(target, "add", "--", "operator.txt")
    staged = build_git.git(target, "diff", "--cached")
    state = _published_for(target, app)
    before = speckit.build_pins(target)
    manifest = (target / "MANIFEST.md").read_bytes()
    original = target_git.commit_source_paths

    def refuse_commit(root, paths, message):
        if message == "Record bound Spec Kit source revision":
            build_git.git(root, "add", "--", *paths)
            raise SpecificationError("injected Git source commit refusal")
        return original(root, paths, message)

    monkeypatch.setattr(target_git, "commit_source_paths", refuse_commit)
    with pytest.raises(SpecificationError, match="injected Git"):
        refit_target(target, runner=_edited_acceptance)
    assert build_git.git(target, "diff", "--cached") == staged
    assert (target / "MANIFEST.md").read_bytes() == manifest
    assert speckit.build_pins(target) == before
    assert _published_for(target, app) == state
    assert not incomplete_operations(target)


@pytest.mark.parametrize("owner", ["database", "manifest", "damaged-manifest"])
def test_cli_refuses_native_specification_owner_before_mutating(tmp_path, monkeypatch, owner):
    from test_cli import run_cli

    from drydock.init_target import init_target

    monkeypatch.setenv("DRYDOCK_WORKSPACE", str(tmp_path))
    _git_env(monkeypatch)
    target = init_target("Demo", tmp_path / "targets").target_dir
    source = _tree(tmp_path / "sk", farewell=False)
    if owner == "database":
        path = target / "blueprint/DATABASE.md"
        path.write_text(_DATABASE_TEXT)
    else:
        path = target / "MANIFEST.md"
        path.write_text(
            "# MANIFEST: Demo\nstate: approved\n\n"
            "## story 1: Native\nid: native\nimplements: NATIVE.md\nstate: pending\n"
            if owner == "manifest"
            else "# MANIFEST: Demo\n\n## damaged block\n"
        )
    inputs_before = _tree_hash(source)
    target_before = _tree_hash(target)

    def unexpected_runner(*args, **kwargs):
        pytest.fail("Spec Kit invoked intake authoring for a native Target")

    monkeypatch.setattr("drydock.llm.run_prompt", unexpected_runner)
    rc, out, err = run_cli("speckit", "Demo", str(source))
    assert rc == 1 and path.relative_to(target).as_posix() in err, out + err
    assert "drydock init" in err
    assert _tree_hash(target) == target_before
    assert _tree_hash(source) == inputs_before


def test_intake_preserves_native_database_created_during_authoring(tmp_path):
    target = _target(tmp_path)
    source = _tree(tmp_path / "sk", farewell=False)
    database = target / "blueprint/DATABASE.md"

    def competing_writer(prompt, working_directory, **kwargs):
        database.write_text(_DATABASE_TEXT)
        return acceptance_runner(prompt, working_directory, **kwargs)

    with pytest.raises(SpecificationError, match="blueprint/DATABASE.md"):
        speckit.integrate("Demo", target, source, runner=competing_writer)
    assert database.read_text() == _DATABASE_TEXT
    assert not (target / "MANIFEST.md").exists()
    assert not (target / speckit.INDEX_FILENAME).exists()
    assert not (target / "blueprint/speckit").exists()


def test_task_prerequisites_project_only_cross_owner_edges(tmp_path):
    source = _tree(tmp_path / "sk", farewell=False)
    feature = source / "specs/001-greeter"
    spec = feature / "spec.md"
    spec.write_text(
        _GREETER_SPEC.replace(
            "## Requirements",
            "### User Story 3 - Confirm default output (Priority: P3)\n\n"
            "1. **Given** Bob, **When** the user uses the default option, "
            "**Then** it prints `Hello, Bob`.\n\n## Requirements",
        )
    )
    (feature / "tasks.md").write_text(
        "# Tasks\n\n"
        "- [x] T001 [US1] Provide greeting\n"
        "- [ ] T002 [US2] Provide loud output\n"
        "- [ ] T003 [US3] Combine outputs (depends on T001, T002)\n"
        "- [ ] T004 [US3] Document the combined CLI (depends on T003)\n\n"
        "## Dependencies\n\n"
        "- `T004` requires `T001` and `T002`\n"
    )
    before = _tree_hash(source)

    _, result = _integrate(tmp_path, source)
    plan = parse_build_plan(result.manifest).by_id()
    first, second, third = [plan[f"001-greeter-us{number}"] for number in (1, 2, 3)]
    assert first.state == "pending" and not first.depends
    assert not second.depends
    assert third.depends == (first.block_id, second.block_id)
    index = json.loads(result.index.read_text())
    tasks = {task["local_id"]: task for task in index["features"][0]["tasks"]}
    assert tasks["T001"]["upstream_checked"] is True
    assert tasks["T003"]["node"] == tasks["T004"]["node"] == third.block_id
    assert tasks["T004"]["depends"] == ["001-greeter/T003", "001-greeter/T001", "001-greeter/T002"]
    assert _tree_hash(source) == before


@pytest.mark.parametrize(
    ("tasks", "message"),
    [
        ("- [ ] T001 [US1] Gather inputs (depends on T999)\n", "T001 depends on unknown task T999"),
        (
            "- [ ] T001 [US1] Gather inputs\n- T999 depends on T001\n",
            "dependencies declared for unknown task T999",
        ),
        (
            "- [ ] T001 [US1] Gather inputs\n- [ ] T001 [US2] Provide output\n",
            "duplicate task ID T001",
        ),
        (
            "- [ ] T001 [US1] Gather inputs (depends on T002)\n"
            "- [ ] T002 [US1] Gather defaults (depends on T001)\n",
            "task dependency cycle",
        ),
    ],
)
def test_invalid_task_dependencies_refuse_before_intake_outputs(tmp_path, tasks, message):
    source = _tree(tmp_path / "sk", farewell=False)
    (source / "specs/001-greeter/tasks.md").write_text(tasks)
    target = _target(tmp_path)
    before = _tree_hash(target)

    def unexpected(*args, **kwargs):
        pytest.fail("An invalid Spec Kit task graph invoked the author")

    with pytest.raises(SpecificationError, match=f"specs/001-greeter/tasks.md: {message}"):
        speckit.integrate("Demo", target, source, runner=unexpected)
    assert _tree_hash(target) == before
    assert not (target / "MANIFEST.md").exists()
    assert not (target / speckit.INDEX_FILENAME).exists()


def test_storyless_feature_assigns_tagged_tasks_to_one_synthetic_owner(tmp_path):
    source = _tree(tmp_path / "sk", farewell=False)
    feature = source / "specs/001-greeter"
    (feature / "spec.md").write_text(
        "# Feature Specification: Greeter\n\n## Requirements\n\n- **FR-001**: Print a greeting.\n"
    )
    (feature / "tasks.md").write_text(
        "## Phase 1: Setup\n\n"
        "- [ ] T001 Prepare the CLI setup\n\n"
        "## Phase 2: Implementation\n\n"
        "- [ ] T002 [US9] Print a greeting (depends on T001)\n"
        "- [ ] T003 [US9] Demonstrate the greeting (depends on T002)\n"
    )

    nodes = speckit.derive_nodes(speckit.admit(source), database=False)
    assert [(node.node_id, node.source_tasks, node.depends) for node in nodes] == [
        ("001-greeter-foundation", ("T001",), []),
        ("001-greeter", ("T002", "T003"), ["001-greeter-foundation"]),
    ]
    manifest = tmp_path / "MANIFEST.md"
    manifest.write_text(speckit.compute_manifest("Demo", nodes))
    assert parse_build_plan(manifest).by_id()["001-greeter"].depends == ("001-greeter-foundation",)


def test_supporting_sources_gate_only_their_feature_with_exact_citations(tmp_path):
    source = _tree(tmp_path / "sk")
    greeter = source / "specs/001-greeter"
    names = {
        "research.md": ("Compare limits", 2),
        "quickstart.md": ("Choose example behavior", 4),
        "contracts/http/nested/spec.md": ("Approve route access", 3),
    }
    for relative, (question, line) in names.items():
        path = greeter / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        prefix = ["### User Story 2 - Supporting example", *[""] * (line - 2)]
        text = [*prefix, f"[NEEDS CLARIFICATION: {question}]"]
        path.write_bytes(("\r\n".join(text) + "\r\n").encode())
    (greeter / "contracts/asset.bin").write_bytes(
        b"\0\xff\n[NEEDS CLARIFICATION: Binary marker is not a Question]\n"
    )
    before = _tree_hash(source)

    target = _target(tmp_path)
    commander = {
        "id": "native-plan-decision",
        "type": "text",
        "severity": "blocking",
        "origin": "plan",
        "story": "002-farewell-us1",
        "status": "open",
        "title": "Commander directive",
        "commander_direction": "Keep the exit status.",
    }
    (target / "DECISIONS.json").write_text(json.dumps([commander]))
    _, result = _integrate(tmp_path, source, target_dir=target)

    decisions = json.loads((target / "DECISIONS.json").read_text())
    assert commander in decisions
    questions = [row for row in decisions if row["origin"] == "speckit"]
    assert len(questions) == 2 * len(names)
    for name, (title, line) in names.items():
        relative = f"specs/001-greeter/{name}"
        rows = [row for row in questions if row["blueprint"] == relative]
        assert {row["story"] for row in rows} == {"001-greeter-us1", "001-greeter-us2"}
        assert all(
            row["title"] == title and f"{relative}:{line}:" in row["description"] for row in rows
        )
        assert all(row["severity"] == "blocking" and row["status"] == "open" for row in rows)
    plan = parse_build_plan(result.manifest)
    assert {block.block_id for block in plan.blocks if block.state == "blocked/questions"} == {
        "001-greeter-us1",
        "001-greeter-us2",
    }
    assert plan.by_id()["002-farewell-us1"].state == "pending"
    assert plan.by_id()["integration"].state == "pending"
    assert "specs/001-greeter/contracts/asset.bin" in dict(speckit.build_pins(target).digests)
    assert _tree_hash(source) == before


def test_constitution_clarification_gates_all_work_including_integration(tmp_path):
    source = _tree(tmp_path / "sk")
    (source / speckit.CONSTITUTION).write_text(
        "# Constitution\n\nSmall Python CLIs only.\n[NEEDS CLARIFICATION: Choose exit policy]\n"
    )

    target, result = _integrate(tmp_path, source)
    decisions = json.loads((target / "DECISIONS.json").read_text())
    plan = parse_build_plan(result.manifest)
    questions = [row for row in decisions if row["blueprint"] == speckit.CONSTITUTION]
    assert {row["story"] for row in questions} == {block.block_id for block in plan.blocks}
    assert all(f"{speckit.CONSTITUTION}:4:" in row["description"] for row in questions)
    assert all(block.state == "blocked/questions" for block in plan.blocks)


def _forbidden_refit_author(*args, **kwargs):
    pytest.fail("This Refit must not invoke acceptance authoring")


@pytest.mark.parametrize("edit", ["task-description", "dependency", "checkbox", "task-guidance"])
def test_bound_refit_classifies_task_changes(tmp_path, monkeypatch, edit):
    from drydock.refit import refit_target
    from drydock.refit_transaction import RefitEnv

    source, _, target, app = _bound_edit_setup(tmp_path, monkeypatch)
    tasks = source / "specs/001-greeter/tasks.md"
    before = speckit.build_pins(target)
    published = _published_for(target, app)
    plan_path = target / "MANIFEST.md"
    manifest = plan_path.read_bytes()
    old_plan = parse_build_plan(plan_path)
    ledger = target / "refit/specifications.jsonl"
    proof = (target / "refit/criteria.jsonl").read_bytes()
    before_rows = ledger.read_bytes()
    callers = []

    def author(prompt, working_directory, **kwargs):
        callers.append(kwargs["parameters"]["node"])
        return acceptance_runner(prompt, working_directory, **kwargs)

    if edit == "task-description":
        tasks.write_text(
            tasks.read_text().replace("Provide loud greeting", "Provide joint loud greeting")
        )
        expected = {"001-greeter-us2", "001-greeter-us3"}
        expected_calls = ["001-greeter-us2"]
    elif edit == "dependency":
        tasks.write_text(
            tasks.read_text().replace(
                "Provide default greeting", "Provide default greeting (depends on T003)"
            )
        )
        expected = {"001-greeter-us1"}
        expected_calls = ["001-greeter-us1"]
    elif edit == "checkbox":
        tasks.write_text(tasks.read_text().replace("[ ] T002", "[x] T002"))
        expected = set()
        expected_calls = []
    else:
        tasks.write_text(tasks.read_text() + "Prefer deterministic output.\n")
        expected = {"001-greeter-us1", "001-greeter-us2", "001-greeter-us3"}
        expected_calls = ["001-greeter-us1", "001-greeter-us2", "001-greeter-us3"]

    pinned_at = "2026-12-03T13:00:00+00:00"
    result = refit_target(target, runner=author, env=RefitEnv(clock=lambda: pinned_at))
    assert result.exit_code() == 0
    assert {identity for row in result.resets for identity in row.reset_ids} == expected
    assert callers == expected_calls
    pins = speckit.build_pins(target)
    assert pins.digests != before.digests
    assert speckit.load_index(target)["pinned_at"] == pinned_at
    assert _published_for(target, app) == published
    assert (target / "refit/criteria.jsonl").read_bytes() == proof
    plan = parse_build_plan(plan_path)
    assert {node.block_id for node in plan.blocks if node.state == "pending"} == expected
    assert {n.block_id: n.block for n in plan.blocks} == {
        n.block_id: n.block for n in old_plan.blocks
    }
    if edit == "dependency":
        assert plan.by_id()["001-greeter-us1"].depends == ("001-greeter-us3",)
        assert [block.block_id for block in plan.blocks] == [
            "001-greeter-us2",
            "001-greeter-us3",
            "001-greeter-us1",
        ]
        native = tmp_path / "native.md"
        native.write_text(
            "\n".join(
                line
                for line in plan_path.read_text().splitlines()
                if not line.startswith("source:")
            )
        )
        with pytest.raises(SpecificationError, match="computed block numbers are not contiguous"):
            parse_build_plan(native)
    if edit == "checkbox":
        assert (
            pins.revision.source_id
            == before.revision.source_id
            == published["speckit_accepted_source"]
        )
        assert pins.revision.owners == before.revision.owners
        assert result.revisions == []
        assert plan_path.read_bytes() == manifest
        assert ledger.read_bytes() == before_rows
        index = speckit.load_index(target)
        assert next(task for task in index["features"][0]["tasks"] if task["local_id"] == "T002")[
            "upstream_checked"
        ]
    else:
        assert {Path(path).stem for path, _ in result.revisions} == expected
    after = _tree_hash(target)
    replay = refit_target(target, runner=_forbidden_refit_author)
    assert replay.revisions == [] and replay.resets == []
    assert _tree_hash(target) == after


@pytest.mark.parametrize("edit", ["contract", "constitution", "feature"])
def test_bound_refit_keeps_independent_blocks_and_reprojects_shared_sources(
    tmp_path, monkeypatch, edit
):
    from drydock.refit import refit_target

    _git_env(monkeypatch)
    source = _tree(tmp_path / "sk")
    independent = source / "specs/002-farewell/spec.md"
    independent.write_text(_FAREWELL_SPEC.replace("Depends on 001-greeter for name handling.", ""))
    contract = source / "specs/001-greeter/contracts/greet.md"
    contract.parent.mkdir()
    contract.write_text("GET /greet\n")
    target, _ = _integrate(tmp_path, source)
    app = tmp_path / "app"
    assert (
        build_target("Demo", target, build_dir=app, runner=_versioned_builder(_APP)).exit_code()
        == 0
    )
    published = _published_for(target, app)
    before = _owner_map(speckit.build_pins(target))
    manifest = target / "MANIFEST.md"
    initial_plan = parse_build_plan(manifest)
    if edit == "contract":
        contract.write_text("GET /greet\nReturn the named greeting.\n")
        expected = {"001-greeter-us1", "001-greeter-us2", "integration"}
    elif edit == "constitution":
        path = source / speckit.CONSTITUTION
        path.write_text(path.read_text() + "\nKeep exit codes stable.\n")
        expected = set(before)
    else:
        path = source / "specs/003-farewell-extra/spec.md"
        path.parent.mkdir()
        path.write_text(independent.read_text())
        expected = {"003-farewell-extra-us1", "integration"}
    before_source = _tree_hash(source)
    delta = refit_target(target, runner=acceptance_runner)
    assert {identity for reset in delta.resets for identity in reset.reset_ids} == expected
    changed = _owner_map(speckit.build_pins(target))
    plan = parse_build_plan(manifest)
    assert {node.block_id: node.block for node in plan.blocks if node.block_id in before} == {
        node.block_id: node.block for node in initial_plan.blocks
    }
    for name in before.keys() - expected:
        assert changed[name] == before[name]
        assert plan.by_id()[name].state == initial_plan.by_id()[name].state
    assert _published_for(target, app) == published
    assert _tree_hash(source) == before_source
    if edit == "feature":
        assert plan.by_id()["003-farewell-extra-us1"].block > plan.by_id()["integration"].block
        assert "003-farewell-extra-us1" in plan.by_id()["integration"].depends
        final = build_target("Demo", target, build_dir=app, runner=_versioned_builder(_APP))
        assert final.exit_code() == 0
        assert (
            _published_for(target, app)["speckit_accepted_source"]
            == speckit.build_pins(target).revision.source_id
        )


def test_bound_refit_resolves_only_the_cited_story_gate(tmp_path, monkeypatch):
    from drydock.refit import refit_target

    _git_env(monkeypatch)
    source = _tree(tmp_path / "sk", clarify=True, farewell=False)
    target, result = _integrate(tmp_path, source)
    app = tmp_path / "app"
    initial = build_target("Demo", target, build_dir=app, runner=_versioned_builder(_APP))
    assert initial.stalled_blocks == ("001-greeter-us2",)
    before = parse_build_plan(result.manifest).by_id()
    spec = source / "specs/001-greeter/spec.md"
    spec.write_text(_GREETER_SPEC)
    refitted = refit_target(target, runner=acceptance_runner)
    assert refitted.resets[0].reset_ids == ("001-greeter-us2",)
    after = parse_build_plan(result.manifest).by_id()
    assert after["001-greeter-us1"].state == before["001-greeter-us1"].state == "closed/verified"
    assert before["001-greeter-us2"].state == "blocked/questions"
    assert after["001-greeter-us2"].state == "pending"
    assert not speckit.load_index(target)["questions"]
    assert not refit_target(target, runner=_forbidden_refit_author).revisions


@pytest.mark.parametrize("edit", ["task", "source", "renumber"])
def test_bound_refit_holds_withdrawal_without_erasing_work(tmp_path, monkeypatch, edit):
    from drydock.refit import refit_target

    source, _, target, app = _bound_edit_setup(tmp_path, monkeypatch)
    tasks = source / "specs/001-greeter/tasks.md"
    original = tasks.read_text()
    if edit == "task":
        tasks.write_text(
            "".join(line for line in original.splitlines(keepends=True) if "T002" not in line)
        )
    elif edit == "source":
        tasks.unlink()
    else:
        tasks.write_text(original.replace("T002", "T999"))
    preserved = _tree_hash(target)
    product = _tree_hash(app)
    with pytest.raises(SpecificationError, match="withdrawal"):
        refit_target(target, runner=_forbidden_refit_author)
    assert _tree_hash(target) == preserved
    assert _tree_hash(app) == product


def test_bound_sqlite_refit_preserves_populated_scored_store_on_failure_and_retry(
    tmp_path, monkeypatch
):
    import sqlite3
    from contextlib import closing

    from drydock.refit import refit_target
    from drydock.refit_build import BuildPublication
    from drydock.score import verify_acs

    _git_env(monkeypatch)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("DATABASE_PATH", raising=False)
    monkeypatch.setenv("DRYDOCK_BUILD_DIRECTORY", str(tmp_path / "build"))
    source = _sqlite_source(tmp_path)
    target, result = _integrate(tmp_path, source)
    app = tmp_path / "build/Demo"
    store = app / "data/app.db"
    initial = build_target("Demo", target, build_dir=app, runner=_versioned_builder(_APP))
    assert initial.exit_code() == 0
    assert (
        _published_for(target, app)["speckit_accepted_source"]
        == speckit.build_pins(target).revision.source_id
    )
    original_db = _owner_map(speckit.build_pins(target))["database"]
    assert original_db.path == "blueprint/DATABASE.md"

    with closing(sqlite3.connect(store)) as connection:
        connection.executescript("INSERT INTO greetings(id, name) VALUES (7, 'Lin'), (42, 'Ed');")
    expected_rows = [(7, "Lin"), (42, "Ed")]

    def rows(path):
        with closing(sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)) as connection:
            return connection.execute("SELECT id, name FROM greetings ORDER BY id").fetchall()

    assert rows(store) == expected_rows
    score = verify_acs("Demo", target)
    assert score.exit_code() == 0 and score.passing_commit == build_git.head(app)
    baseline = _published_for(target, app)
    assert rows(store) == expected_rows

    spec = source / "specs/001-greeter/spec.md"
    _edit_loud_story(spec)
    edited = _tree_hash(source)
    delta = refit_target(target, runner=_edited_acceptance)
    assert delta.resets[0].reset_ids == ("001-greeter-us2",)
    assert _owner_map(speckit.build_pins(target))["database"] == original_db
    assert (target / "blueprint/DATABASE.md").is_file()
    assert parse_build_plan(result.manifest).by_id()["database"].state == "closed/verified"

    recovered = []
    restore = BuildPublication.restore_attempt

    def record_restore(publication):
        restore(publication)
        assert rows(publication.candidate / "data/app.db") == expected_rows
        recovered.append(publication.candidate)

    monkeypatch.setattr(BuildPublication, "restore_attempt", record_restore)

    def broken(prompt, working_directory, **kwargs):
        assert working_directory != app
        assert rows(Path(kwargs["environment"]["DATABASE_PATH"])) == expected_rows
        with closing(sqlite3.connect(working_directory / "data/app.db")) as connection:
            connection.executescript(
                "UPDATE greetings SET name = 'Lost'; DELETE FROM greetings WHERE id = 42;"
            )
        return _versioned_builder("print('wrong product')\n")(prompt, working_directory, **kwargs)

    failed = build_target("Demo", target, build_dir=app, runner=broken, repair_attempts=0)
    assert failed.exit_code() == 1
    assert recovered and all(not path.exists() for path in recovered)
    snapshots = list((target / "evidence/managed-state").glob("sqlite-*/app.db"))
    assert snapshots and rows(snapshots[-1]) == expected_rows
    assert rows(store) == expected_rows
    assert _published_for(target, app) == baseline
    assert (app / "app.py").read_text() == _APP
    updated = _APP.replace(
        "print(f'Hello, {args[0]}'.upper())", "print(f'GREETINGS, {args[0].upper()}')"
    )
    pending_sidecars = []
    original_init = BuildPublication.__init__

    def pause_with_private_wal(publication, *args, **kwargs):
        def inject(phase):
            if phase == "prepared":
                private_wal = publication.candidate / "data/app.db-wal"
                private_wal.write_bytes(b"uncheckpointed candidate WAL data")
                pending_sidecars.append(private_wal)

        return original_init(publication, *args, failpoint=inject, **kwargs)

    monkeypatch.setattr(BuildPublication, "__init__", pause_with_private_wal)
    with pytest.raises(SpecificationError, match="closed, checkpointed application store"):
        build_target("Demo", target, build_dir=app, runner=_versioned_builder(updated))
    assert len(pending_sidecars) == 1 and pending_sidecars[0].is_file()
    assert _published_for(target, app) == baseline
    assert rows(store) == expected_rows and (app / "app.py").read_text() == _APP
    monkeypatch.setattr(BuildPublication, "__init__", original_init)
    pending_sidecars[0].unlink()
    passed = build_target("Demo", target, build_dir=app, runner=_forbidden_refit_author)
    assert passed.exit_code() == 0
    assert rows(store) == expected_rows
    assert (
        _published_for(target, app)["speckit_accepted_source"]
        == speckit.build_pins(target).revision.source_id
    )
    assert not refit_target(target, runner=_forbidden_refit_author).revisions
    assert _tree_hash(source) == edited

    model = source / "specs/001-greeter/data-model.md"
    model.write_text(model.read_text() + "\n- locale\n")
    before_hold = _tree_hash(target)
    with pytest.raises(SpecificationError, match="existing-store migration requires review"):
        refit_target(target, runner=_forbidden_refit_author)
    assert _tree_hash(target) == before_hold and rows(store) == expected_rows


def test_bound_sqlite_build_holds_active_wal_before_candidate_copy(tmp_path, monkeypatch):
    import sqlite3
    from contextlib import closing

    _git_env(monkeypatch)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("DATABASE_PATH", raising=False)
    source = _sqlite_source(tmp_path)
    target, _ = _integrate(tmp_path, source)
    app = tmp_path / "app"
    assert (
        build_target("Demo", target, build_dir=app, runner=_versioned_builder(_APP)).exit_code()
        == 0
    )
    state = _published_for(target, app)
    with closing(sqlite3.connect(app / "data/app.db")) as store:
        assert store.execute("PRAGMA journal_mode=WAL").fetchone() == ("wal",)
        store.execute("INSERT INTO greetings(id, name) VALUES (13, 'Ed')")
        store.commit()
        assert (app / "data/app.db-wal").is_file()
        with pytest.raises(SpecificationError, match="closed, checkpointed application store"):
            build_target("Demo", target, build_dir=app, runner=_forbidden_refit_author)
        assert store.execute("SELECT id, name FROM greetings").fetchall() == [(13, "Ed")]
        assert _published_for(target, app) == state


def test_bound_refit_refuses_artifact_alias_to_source(tmp_path, monkeypatch):
    from drydock.refit import refit_target

    source, spec, target, app = _bound_edit_setup(tmp_path, monkeypatch)
    _edit_loud_story(spec)
    contract = source / "specs/001-greeter/contracts/aliased.md"
    contract.parent.mkdir()
    coverage = target / speckit.COVERAGE_FILENAME
    contract.write_bytes(coverage.read_bytes())
    coverage.unlink()
    coverage.symlink_to(contract)
    before = contract.read_bytes()
    with pytest.raises(SpecificationError, match="output overlaps another owner"):
        refit_target(target, runner=_forbidden_refit_author)
    assert coverage.is_symlink() and contract.read_bytes() == before
    assert (app / "app.py").read_text() == _APP


def test_new_task_dependency_splits_old_build_block_without_reusing_its_unaffected_evidence_id(
    tmp_path, monkeypatch
):
    from drydock.refit import refit_target

    source, _, target, _ = _bound_edit_setup(tmp_path, monkeypatch)
    manifest = target / "MANIFEST.md"
    old = parse_build_plan(manifest)
    old.set_fields("001-greeter-us2", block="1")
    old.set_fields("001-greeter-us3", block="2")
    old.set_metadata(blocks="2")
    old.save()
    tasks = source / "specs/001-greeter/tasks.md"
    tasks.write_text(tasks.read_text() + "US2 depends on US1.\n")
    result = refit_target(target, runner=acceptance_runner)

    assert result.resets[0].reset_ids == ("001-greeter-us2", "001-greeter-us3")
    updated = parse_build_plan(manifest).by_id()
    assert {node_id: node.block for node_id, node in updated.items()} == {
        "001-greeter-us1": 1,
        "001-greeter-us2": 3,
        "001-greeter-us3": 2,
    }
    assert updated["001-greeter-us2"].depends == ("001-greeter-us1",)
    assert updated["001-greeter-us1"].state == "closed/verified"


@pytest.mark.parametrize(
    "supplement", ["missing", "duplicate", "vacuous", "constant-red", "uncalled", "malformed"]
)
def test_scenario_alone_does_not_make_spec_kit_story_ready(tmp_path, supplement):
    source = _tree(tmp_path / "sk", farewell=False)
    before = _tree_hash(source)
    prompts = []

    def author(prompt, working_directory, **kwargs):
        node = kwargs["parameters"]["node"]
        if node != "001-greeter-us1":
            return acceptance_runner(prompt, working_directory, **kwargs)
        prompts.append(prompt)
        scenario = _expected(node, f"{node}-s1")
        candidate = "## Programmatic Acceptance\n\n" + _criterion(
            f"{node}-s1",
            "Scenario (FR-001).",
            scenario,
        )
        body = {
            "missing": None,
            "duplicate": scenario + "  # same criterion\nassert True",
            "vacuous": "assert True",
            "constant-red": "assert False",
            "uncalled": "def invalid_proof():\n    assert run('Bob') == 'hello'",
            "malformed": "assert (",
        }[supplement]
        if body is not None:
            candidate += "\n" + _criterion(f"{node}-other", "Supplement (FR-001).", body)
        return _Result(candidate)

    target = _target(tmp_path)
    result = speckit.integrate("Demo", target, source, runner=author)
    manifest = parse_build_plan(result.manifest)
    assert len(prompts) == 2
    assert "missing distinct supplemental Drydock proof" in prompts[1]
    assert manifest.by_id()["001-greeter-us1"].state == "blocked/questions"
    assert manifest.by_id()["001-greeter-us2"].state == "pending"
    decisions = json.loads((target / "DECISIONS.json").read_text())
    question = next(row for row in decisions if row["id"] == "speckit-001-greeter-us1-acceptance")
    assert question["status"] == "open" and question["severity"] == "blocking"
    assert "missing distinct supplemental Drydock proof" in question["description"]
    if supplement == "duplicate":
        assert "duplicates a source scenario" in prompts[1]
    assert _tree_hash(source) == before


def test_source_scenario_and_supplemental_boundary_measure_different_behavior(
    tmp_path, monkeypatch
):
    _git_env(monkeypatch)
    source = _tree(tmp_path / "sk", farewell=False)
    spec = source / "specs/001-greeter/spec.md"
    spec.write_text(
        spec.read_text()
        + "- **FR-002**: Reject an empty name with exit status 2 and report `empty name`.\n"
    )
    before = _tree_hash(source)
    scope = "001-greeter-us1"
    prompts = []

    def author(prompt, working_directory, **kwargs):
        node = kwargs["parameters"]["node"]
        if node != scope:
            return acceptance_runner(prompt, working_directory, **kwargs)
        prompts.append(prompt)
        realization = "## Programmatic Acceptance\n\n" + _criterion(
            f"{node}-s1", "Source scenario (FR-001).", _expected(node, f"{node}-s1")
        )
        if len(prompts) == 1:
            return _Result(realization)
        return _Result(
            realization
            + "\n"
            + f"### {node}-empty-name\nReject an empty name (FR-002).\n\n```python\n"
            "import subprocess, sys\n"
            "result = subprocess.run([sys.executable, 'app.py', ''], capture_output=True)\n"
            "assert result.returncode == 2\n"
            "assert result.stderr.strip() == b'empty name'\n```\n"
        )

    target = _target(tmp_path)
    admitted = speckit.integrate("Demo", target, source, runner=author)
    companion = (target / "blueprint/speckit/001-greeter-us1.md").read_text()
    scenario = speckit.admit(source).features[0].stories[0].scenarios[0].text
    assert f"`{scope}-s1` — {scenario}" in companion
    assert not admitted.questions
    assert len(prompts) == 2 and "missing distinct supplemental Drydock proof" in prompts[1]
    app = tmp_path / "app"

    wrong = build_target(
        "Demo",
        target,
        build_dir=app,
        story_id=scope,
        runner=_versioned_builder(_APP),
        repair_attempts=0,
    )
    assert wrong.exit_code() == 1
    outcomes = {check.intent: check.passed for check in wrong.steps[0].owned_acceptance}
    assert outcomes == {"Source scenario (FR-001).": True, "Reject an empty name (FR-002).": False}
    assert not (app / "app.py").exists()

    corrected = _APP.replace(
        "args = sys.argv[1:]",
        "args = sys.argv[1:]\nif not args[0]:\n    print('empty name', file=sys.stderr)\n    raise SystemExit(2)",
    )
    valid = build_target(
        "Demo",
        target,
        build_dir=app,
        story_id=scope,
        runner=_versioned_builder(corrected),
        repair_attempts=0,
    )
    assert valid.exit_code() == 0
    assert len(valid.steps[0].owned_acceptance) == 2
    assert all(check.passed for check in valid.steps[0].owned_acceptance)
    assert (app / "app.py").read_text() == corrected
    assert _tree_hash(source) == before


def test_refit_refuses_incomplete_additive_proof_without_replacing_accepted_artifacts(
    tmp_path, monkeypatch
):
    from drydock.refit import refit_target

    _, spec, target, app = _bound_edit_setup(tmp_path, monkeypatch)
    original = _tree_hash(target / "blueprint")
    manifest = (target / "MANIFEST.md").read_bytes()
    prior = _published_for(target, app)
    pins = speckit.build_pins(target)
    proof = (target / "refit/criteria.jsonl").read_bytes()
    registry = (target / "refit/specifications.jsonl").read_bytes()
    _edit_loud_story(spec)
    revised_spec = spec.read_bytes()
    calls = []

    def scenario_only(prompt, working_directory, **kwargs):
        node = kwargs["parameters"]["node"]
        assert node == "001-greeter-us2"
        calls.append(node)
        return _Result(
            "## Programmatic Acceptance\n\n"
            + _criterion(
                f"{node}-s1",
                "Loud greeting (FR-001).",
                "assert run('Bob', '--loud') == 'GREETINGS, BOB'",
            )
        )

    with pytest.raises(SpecificationError, match="missing distinct supplemental Drydock proof"):
        refit_target(target, runner=scenario_only)
    assert len(calls) == 2
    assert _tree_hash(target / "blueprint") == original
    assert (target / "MANIFEST.md").read_bytes() == manifest
    assert (target / "refit/criteria.jsonl").read_bytes() == proof
    assert (target / "refit/specifications.jsonl").read_bytes() == registry
    assert _published_for(target, app) == prior
    assert speckit.build_pins(target) == pins
    assert spec.read_bytes() == revised_spec


def _uncovered(tmp_path, requirement: str, *, clarify: bool = False, story_text: str = ""):
    source = _tree(tmp_path / "sk", farewell=False, clarify=clarify)
    spec = source / "specs/001-greeter/spec.md"
    text = spec.read_text() + requirement
    if story_text:
        text = text.replace("A user greets someone loudly.", story_text)
    spec.write_text(text)
    before = _tree_hash(source)
    target = _target(tmp_path)
    speckit.integrate("Demo", target, source, runner=acceptance_runner)
    assert _tree_hash(source) == before
    manifest = parse_build_plan(target / "MANIFEST.md").by_id()
    decisions = {row["id"]: row for row in json.loads((target / "DECISIONS.json").read_text())}
    index = json.loads((target / "SPECKIT.json").read_text())
    row = next(r for r in index["obligations"] if r["obligation"] == "001-greeter/FR-099")
    return manifest, decisions, index, row, (target / "SPECKIT_COVERAGE.md").read_text()


def test_unowned_uncovered_requirement_blocks_every_story_with_linked_questions(tmp_path):
    manifest, decisions, index, row, report = _uncovered(
        tmp_path, "- **FR-099**: Reject empty names.\n"
    )
    stories = ["001-greeter-us1", "001-greeter-us2"]
    expected = [f"speckit-{node}-uncovered-fr-099" for node in stories]
    assert row["disposition"] == "unresolved"
    assert row["nodes"] == stories
    assert row["questions"] == expected
    for node, qid in zip(stories, expected, strict=True):
        assert manifest[node].state == "blocked/questions"
        assert decisions[qid]["story"] == node and decisions[qid]["status"] == "open"
        assert f"`{qid}`" in report
    assert set(expected) <= set(index["questions"])
    assert row["obligation"] in decisions[expected[0]]["title"]


def test_story_cited_uncovered_requirement_blocks_only_its_owner(tmp_path):
    manifest, decisions, index, row, _ = _uncovered(
        tmp_path,
        "- **FR-099**: Reject empty names.\n",
        story_text="A user greets someone loudly and FR-099 applies.",
    )
    qid = "speckit-001-greeter-us2-uncovered-fr-099"
    assert row["nodes"] == ["001-greeter-us2"]
    assert row["questions"] == [qid]
    assert manifest["001-greeter-us2"].state == "blocked/questions"
    assert manifest["001-greeter-us1"].state == "pending"
    assert "speckit-001-greeter-us1-uncovered-fr-099" not in decisions
    assert decisions[qid]["story"] == "001-greeter-us2"


def test_existing_owner_question_is_linked_and_other_owner_still_gated(tmp_path):
    manifest, decisions, index, row, _ = _uncovered(
        tmp_path, "- **FR-099**: Reject empty names.\n", clarify=True
    )
    clarification = [
        qid for qid, d in decisions.items() if d["story"] == "001-greeter-us2" and "-q" in qid
    ]
    assert clarification
    assert row["nodes"] == ["001-greeter-us1", "001-greeter-us2"]
    assert row["questions"] == clarification + ["speckit-001-greeter-us1-uncovered-fr-099"]
    assert "speckit-001-greeter-us2-uncovered-fr-099" not in decisions
    assert manifest["001-greeter-us1"].state == "blocked/questions"
    assert manifest["001-greeter-us2"].state == "blocked/questions"


def test_covered_requirement_creates_no_uncovered_question(tmp_path):
    source = _tree(tmp_path / "sk", farewell=False)
    target = _target(tmp_path)
    speckit.integrate("Demo", target, source, runner=acceptance_runner)
    index = json.loads((target / "SPECKIT.json").read_text())
    assert all(row["disposition"] == "automated" for row in index["obligations"])
    assert all(row["questions"] == [] for row in index["obligations"])
    assert not any("uncovered" in qid for qid in index["questions"])


def test_refit_refuses_uncovered_requirement_when_one_owner_is_ungated(tmp_path, monkeypatch):
    from drydock.refit import refit_target

    _, spec, target, app = _bound_edit_setup(tmp_path, monkeypatch)
    blueprint = _tree_hash(target / "blueprint")
    manifest = (target / "MANIFEST.md").read_bytes()
    pins = speckit.build_pins(target)
    prior = _published_for(target, app)
    # US2 gains a clarification gate. US1 and US3 own FR-099 with no gate of their own.
    spec.write_text(
        spec.read_text().replace(
            "A user greets someone loudly.",
            "A user greets someone loudly. [NEEDS CLARIFICATION: uppercase or exclamation?]",
        )
        + "- **FR-099**: Reject empty names.\n"
    )
    with pytest.raises(SpecificationError, match="required coverage: 001-greeter/FR-099"):
        refit_target(target, runner=acceptance_runner)
    assert _tree_hash(target / "blueprint") == blueprint
    assert (target / "MANIFEST.md").read_bytes() == manifest
    assert speckit.build_pins(target) == pins
    assert _published_for(target, app) == prior


def test_import_of_a_spec_kit_tree_reaches_spec_kit_intake(tmp_path, monkeypatch):
    """`drydock import` on a tree with .specify/ and specs/ runs the real Spec Kit intake."""
    from test_cli import run_cli

    from drydock.init_target import init_target

    monkeypatch.setenv("DRYDOCK_WORKSPACE", str(tmp_path))
    _git_env(monkeypatch)
    target = init_target("Demo", tmp_path / "targets").target_dir
    source = _tree(tmp_path / "sk", farewell=False)
    (target / "MANIFEST.md").write_text(
        "# MANIFEST: Demo\nstate: approved\n\n"
        "## story 1: Native\nid: native\nimplements: NATIVE.md\nstate: pending\n"
    )
    from drydock.project_status import STATUS_FILENAME

    status = target / STATUS_FILENAME
    status.unlink(missing_ok=True)
    before = _tree_hash(target)
    monkeypatch.setattr(
        "drydock.llm.run_prompt", lambda *a, **k: pytest.fail("intake refused before authoring")
    )
    rc, out, err = run_cli("import", "Demo", str(source))
    assert rc == 1 and "MANIFEST.md" in err and "drydock init" in err, out + err
    # Only the failed IMPORTED status row is recorded.
    status.unlink(missing_ok=True)
    assert _tree_hash(target) == before


def test_import_routes_a_spec_kit_tree_with_its_code_seed(tmp_path, monkeypatch):
    from test_cli import run_cli

    import drydock.cli as cli

    monkeypatch.setenv("DRYDOCK_WORKSPACE", str(tmp_path))
    source = _tree(tmp_path / "sk", farewell=False)
    calls = []

    def integrate(args, root):
        calls.append((args.Target, root, args.code))
        return 0

    monkeypatch.setattr(cli, "_integrate_speckit", integrate)
    rc, out, err = run_cli("import", "Demo", str(source), "--code", "app")
    assert rc == 0, out + err
    assert calls == [("Demo", source, "app")]


@pytest.mark.parametrize("present", [".specify", "specs"])
def test_import_refuses_a_tree_with_only_one_spec_kit_directory(tmp_path, monkeypatch, present):
    from test_cli import run_cli

    monkeypatch.setenv("DRYDOCK_WORKSPACE", str(tmp_path))
    source = tmp_path / "half"
    (source / present).mkdir(parents=True)
    (source / present / "notes.md").write_text("# Notes\n")
    rc, out, err = run_cli("import", "Demo", str(source), "--format", "markdown")
    assert rc == 2 and "Incomplete Spec Kit tree" in err, out + err
    assert not (tmp_path / "targets/Demo/blueprint/sources").exists()


@pytest.mark.parametrize(
    ("extra", "message"),
    [(["--format", "markdown"], "omit --format"), (["--format", "source"], "omit --format")],
)
def test_import_refuses_an_explicit_format_for_a_spec_kit_tree(
    tmp_path, monkeypatch, extra, message
):
    from test_cli import run_cli

    monkeypatch.setenv("DRYDOCK_WORKSPACE", str(tmp_path))
    source = _tree(tmp_path / "sk", farewell=False)
    rc, out, err = run_cli("import", "Demo", str(source), *extra)
    assert rc == 2 and message in err, out + err


def test_import_refuses_code_seed_for_a_plain_tree(tmp_path, monkeypatch):
    from test_cli import run_cli

    monkeypatch.setenv("DRYDOCK_WORKSPACE", str(tmp_path))
    source = tmp_path / "plain"
    source.mkdir()
    (source / "spec.md").write_text("# Spec\n")
    rc, out, err = run_cli("import", "Demo", str(source), "--format", "markdown", "--code", "x")
    assert rc == 2 and "--code applies only to a Spec Kit tree" in err, out + err


# ── Frozen regression: speckit/database-operation-grammar ──────────────────────────


def _attribute_rows(reply: str, *, create_id: bool = False) -> str:
    """These replies predate the row-shape rule (RLS-004): they read rows as ``row["id"]``,
    or as an ``int`` id, which intake now rejects. Their cases measure other gates, so read
    rows by attribute and, where a reply uses the bare result as an id, take ``create``'s ``.id``."""
    from drydock.acceptance import acceptance_checks_from_text, close_unterminated_acceptance_blocks
    from drydock.plan_verify import row_shape_misuse

    closed, _ = close_unterminated_acceptance_blocks(reply)
    checks = acceptance_checks_from_text(closed, source="DATABASE.md", defects=None)
    assert any(row_shape_misuse(closed, check.code) for check in checks)
    keyed = re.sub(r"(= db\.entries\.create\([^)]*\))", r"\1.id", reply) if create_id else reply
    return re.sub(r'(\w+)\["(\w+)"\]', r"\1.\2", keyed)


def _reading_list_database(tmp_path, replies):
    import shutil

    from regression_cases import load_case

    case = load_case("speckit", "database-operation-grammar")
    root = tmp_path / "sk"
    shutil.copytree(case.dir / "inputs", root)
    blueprint = _target(tmp_path) / "blueprint"
    prompts = []
    queue = list(replies if replies is not None else case.replies())

    def recorded(prompt, working_directory, **kwargs):
        assert kwargs["parameters"]["node"] == "database"
        prompts.append(prompt)
        return _Result(queue.pop(0))

    def normalize():
        return speckit.normalize_database(
            "Demo",
            speckit.admit(root),
            blueprint,
            runner=recorded,
            llm_provider=None,
            model=None,
            log_dir=None,
            on_text=None,
        )

    return case, prompts, normalize


def test_database_prompt_states_the_operation_grammar_the_owner_enforces(tmp_path):
    case, prompts, normalize = _reading_list_database(tmp_path, None)

    with pytest.raises(SpecificationError, match="sets nothing"):
        normalize()

    assert len(prompts) == 2
    first = prompts[0]
    # A non-verb name such as `entries.mark_read` declares its Kind.
    assert "| Kind |" in first
    for kind in ("get", "list", "create", "update", "upsert", "delete"):
        assert f"`{kind}`" in first
    # An update's Input carries the Match plus the columns it sets.
    assert "| Match |" in first
    assert "at least one column it sets" in first
    # "list all entries ordered by id ascending" is an Order row.
    assert "| Order |" in first


def test_database_mark_read_as_update_with_status_input_passes_owner(tmp_path):
    from regression_cases import load_case

    reply = _attribute_rows(load_case("speckit", "database-operation-grammar").replies()[1])
    corrected = reply.replace(
        "Input: EntryId\n\n| Field | Type | Required |\n|---|---|---|\n| id | INTEGER | yes |\n",
        "Input: EntryStatus\n\n| Field | Type | Required |\n|---|---|---|\n"
        "| id | INTEGER | yes |\n| status | TEXT | yes |\n",
    ).replace("db.entries.update(id=created.id)", 'db.entries.update(id=created.id, status="read")')
    assert corrected != reply
    _, prompts, normalize = _reading_list_database(tmp_path, [corrected])

    path = normalize()

    assert len(prompts) == 1
    assert speckit.database_defects(path.read_text()) == ()


# ── Frozen regression: speckit/database-final-ac-unterminated ──────────────────────


def test_database_final_ac_missing_terminator_is_repaired_not_retried(tmp_path):
    from regression_cases import load_case

    from drydock.acceptance import parse_programmatic_acceptance

    reply = _attribute_rows(
        load_case("speckit", "database-final-ac-unterminated").replies()[0], create_id=True
    )
    assert reply.rstrip().endswith('["Dune", "Beloved"]')
    assert "=== END AC READING-003 ===" not in reply
    _, prompts, normalize = _reading_list_database(tmp_path, [reply])

    path = normalize()

    assert len(prompts) == 1
    text = path.read_text()
    assert text.rstrip().endswith("=== END AC READING-003 ===")
    assert speckit.database_defects(text) == ()
    checks = parse_programmatic_acceptance(path)
    assert [c.check_id for c in checks] == ["READING-001", "READING-002", "READING-003"]
    assert "db.entries.list()" in checks[2].code


def test_acceptance_retry_carries_the_rejected_candidate(tmp_path):
    root = _tree(tmp_path / "sk", farewell=False)
    prompts: dict[str, list[str]] = {}

    def first_reply_drops_scenarios(prompt, working_directory, **kwargs):
        node = kwargs["parameters"]["node"]
        prompts.setdefault(node, []).append(prompt)
        if node == "001-greeter-us1" and len(prompts[node]) == 1:
            return _Result(
                "## Programmatic Acceptance\n\n"
                + _criterion(f"{node}-exists", "Entry point (FR-001).", "assert True")
            )
        return acceptance_runner(prompt, working_directory, **kwargs)

    speckit.integrate("Demo", _target(tmp_path), root, runner=first_reply_drops_scenarios)
    retry = prompts["001-greeter-us1"]
    assert len(retry) == 2
    assert '<rejected path="speckit/001-greeter-us1.md">' in retry[1]
    assert "### 001-greeter-us1-exists" in retry[1].split("<rejected")[1]


# ── Frozen regression: speckit/closed-definition-excluded-side ─────────────────────


def test_acceptance_prompt_requires_the_excluded_side_of_a_closed_definition(tmp_path):
    """FR-002 defines whitespace as exactly six ASCII characters. The recorded reply tested only
    listed members, so a str.split() build passed every criterion and the release exam failed it
    on U+00A0 (WordCount_speckit 20261203.143120 step 16). The prompt must ask for the non-member."""
    import shutil

    from regression_cases import load_case

    case = load_case("speckit", "closed-definition-excluded-side")
    (reply,) = case.replies()
    assert "\\xa0" not in reply and "\\u00a0" not in reply
    root = tmp_path / "speckit"
    shutil.copytree(case.dir / "inputs" / "speckit", root)
    prompts: list[str] = []

    def runner(prompt, *args, **kwargs):
        prompts.append(prompt)
        return _Result(reply)

    speckit.integrate("WordCount_speckit", _target(tmp_path), root, runner=runner)

    (prompt,) = prompts
    assert "Whitespace is space, tab, line feed" in prompt
    assert "closed set" in prompt
    assert "outside the set" in prompt


# ── Frozen regression: speckit/universal-guarantee-error-path ──────────────────────


def test_acceptance_prompt_measures_a_universal_guarantee_on_its_error_path(tmp_path):
    """FR-007 guarantees exit 0 whenever all arguments are directories and sends diagnostics to
    standard error. The recorded reply measured it only on a clean tree, so a build exiting 1 on an
    unreadable file passed 16/16 criteria and the release exam failed it (DupFind_speckit
    20261204.225414 step 16). The prompt must ask for the diagnostic case."""
    import shutil

    from regression_cases import load_case

    case = load_case("speckit", "universal-guarantee-error-path")
    (reply,) = case.replies()
    assert "chmod" not in reply and "unreadable" not in reply
    root = tmp_path / "speckit"
    shutil.copytree(case.dir / "inputs" / "speckit", root)
    prompts: list[str] = []

    def runner(prompt, *args, **kwargs):
        prompts.append(prompt)
        return _Result(reply)

    target = _target(tmp_path)
    speckit.integrate("DupFind_speckit", target, root, runner=runner)

    (prompt,) = prompts
    assert "The exit code is 0 whenever all arguments are directories" in prompt
    assert "every case of a condition" in prompt
    assert "triggers an error, warning or diagnostic" in prompt
    index = json.loads((target / "SPECKIT.json").read_text())
    rows = {r["obligation"]: r for r in index["obligations"]}
    assert rows["001-duplicate-groups/FR-007"]["disposition"] == "automated"


# ── Frozen regression: speckit/excluded-kind-hides-its-target ──────────────────────

_SPEC_CORRECT_DUPFIND = """\
import os, sys
def main(argv):
    if not argv:
        return 2
    if not all(os.path.isdir(a) for a in argv):
        return 1
    seen = {}
    for arg in argv:
        for current, dirs, files in os.walk(arg):
            dirs[:] = sorted(d for d in dirs if not os.path.islink(os.path.join(current, d)))
            for name in files:
                full = os.path.join(current, name)
                if os.path.islink(full) or not os.path.isfile(full):
                    continue
                rel = os.path.relpath(full, arg).replace(os.sep, "/")
                with open(full, "rb") as f:
                    seen.setdefault(f.read(), []).append(arg + "/" + rel)
    groups = [sorted(p, key=lambda s: s.encode()) for p in seen.values() if len(p) > 1]
    groups.sort(key=lambda g: (os.path.getsize(g[0]), g[0].encode()))
    sys.stdout.write("\\n".join("".join(p + "\\n" for p in g) for g in groups))
    return 0
sys.exit(main(sys.argv[1:]))
"""


def test_acceptance_prompt_keeps_the_target_of_an_excluded_link(tmp_path):
    """FR-002: every regular file is a candidate; symbolic links are neither followed nor reported.
    The recorded criterion omitted `a/link-target`, a regular file identical to the expected group,
    because a link pointed at it. The build skipped every symlink target, passed 12/12 criteria and
    failed the release exam on FR-002 (DupFind_speckit 20261205.015717 step 16). The prompt must
    say an exclusion removes only the excluded item."""
    import shutil

    from regression_cases import load_case

    case = load_case("speckit", "excluded-kind-hides-its-target")
    (reply,) = case.replies()
    root = tmp_path / "speckit"
    shutil.copytree(case.dir / "inputs" / "speckit", root)
    prompts: list[str] = []

    def runner(prompt, *args, **kwargs):
        prompts.append(prompt)
        return _Result(reply)

    target = _target(tmp_path)
    speckit.integrate("DupFind_speckit", target, root, runner=runner)

    # The recorded criterion is contaminated: it fails a program that obeys FR-002.
    app = tmp_path / "app"
    app.mkdir()
    (app / "dupfind.py").write_text(_SPEC_CORRECT_DUPFIND)
    criterion = re.search(
        r"### 001-duplicate-groups-us1-fr002\n.*?```python\n(.*?)```", reply, re.S
    ).group(1)
    recorded = subprocess.run([sys.executable, "-c", criterion], cwd=app, capture_output=True)
    assert recorded.returncode != 0
    fixed = criterion.replace('b"a/nested/x\\nb/y\\n"', 'b"a/link-target\\na/nested/x\\nb/y\\n"')
    assert fixed != criterion
    corrected = subprocess.run([sys.executable, "-c", fixed], cwd=app, capture_output=True)
    assert corrected.returncode == 0, corrected.stderr

    (prompt,) = prompts
    assert "Symbolic links are neither followed nor reported" in prompt
    assert "removes only that item" in prompt
    assert "including the regular file a link" in prompt


# ── Frozen regression: speckit/scenario-cited-requirement ──────────────────────────


def _scenario_cited_case(tmp_path, *, cited: bool):
    import shutil

    from regression_cases import load_case

    case = load_case("speckit", "scenario-cited-requirement")
    (reply,) = case.replies()
    root = tmp_path / "speckit"
    shutil.copytree(case.dir / "inputs" / "speckit", root)
    spec = root / "specs/001-csv-profile/spec.md"
    if not cited:
        spec.write_text(spec.read_text().replace(", as FR-003 and FR-004 require:", ":"))
    target = tmp_path / "targets" / "CsvStat_speckit"
    (target / "blueprint").mkdir(parents=True)
    speckit.integrate("CsvStat_speckit", target, root, runner=lambda *a, **k: _Result(reply))
    index = json.loads((target / "SPECKIT.json").read_text())
    rows = {r["obligation"]: r for r in index["obligations"]}
    manifest = parse_build_plan(target / "MANIFEST.md").by_id()
    return rows, index, manifest


def test_scenario_criterion_realizes_the_requirements_its_scenario_cites(tmp_path):
    """CsvStat_speckit 20261203.181212: the recorded s1 criterion checks the FR-003 header byte
    for byte but its Intent cites no FR, so coverage blocked the only story on an uncovered-FR-003
    Question. The corpus scenario cites FR-003, and that citation must bind the criterion."""
    rows, index, manifest = _scenario_cited_case(tmp_path, cited=True)
    s1 = "001-csv-profile-us1#001-csv-profile-us1-s1"
    assert rows["001-csv-profile/FR-003"]["disposition"] == "automated"
    assert rows["001-csv-profile/FR-003"]["criteria"] == [s1]
    assert s1 in rows["001-csv-profile/FR-004"]["criteria"]
    assert all(r["disposition"] == "automated" for r in rows.values())
    assert not any("uncovered" in qid for qid in index["questions"])
    assert manifest["001-csv-profile-us1"].state == "pending"


def test_uncited_scenario_does_not_realize_the_requirement(tmp_path):
    rows, index, manifest = _scenario_cited_case(tmp_path, cited=False)
    assert rows["001-csv-profile/FR-003"]["disposition"] == "unresolved"
    assert "speckit-001-csv-profile-us1-uncovered-fr-003" in index["questions"]
    assert manifest["001-csv-profile-us1"].state == "blocked/questions"


# ── Blueprint validation of a bound Target (CSS-002) ───────────────────────────────


_METADATA = "name: Demo\ndisplay_name: Demo\nshort_description: {d}\nversion: 0.01\nupdated: \n"


def _required_and_metadata_failures(target_dir: Path) -> list[str]:
    from drydock.validate_specification import Severity, validate_specification

    result = validate_specification("Demo", target_dir)
    return [
        f.message
        for f in result.findings
        if f.severity is Severity.FAIL and f.section in {"Required files", "METADATA fields"}
    ]


def test_bound_target_validates_without_native_deliverables(tmp_path):
    target_dir = _target(tmp_path)
    (target_dir / "METADATA.md").write_text(_METADATA.format(d=""), encoding="utf-8")

    _integrate(tmp_path, _tree(tmp_path / "sk"), target_dir=target_dir)

    metadata = (target_dir / "METADATA.md").read_text()
    assert "short_description: Greeter; Farewell\n" in metadata
    assert (target_dir / "MANIFEST.md").is_file()  # Implement phase
    assert _required_and_metadata_failures(target_dir) == []


def test_bound_intake_keeps_an_existing_description(tmp_path):
    target_dir = _target(tmp_path)
    (target_dir / "METADATA.md").write_text(_METADATA.format(d="Mine"), encoding="utf-8")

    _integrate(tmp_path, _tree(tmp_path / "sk"), target_dir=target_dir)

    assert "short_description: Mine\n" in (target_dir / "METADATA.md").read_text()


def test_native_target_at_implement_phase_still_requires_its_deliverables(tmp_path):
    target_dir = _target(tmp_path)
    (target_dir / "METADATA.md").write_text(_METADATA.format(d="Native"), encoding="utf-8")
    (target_dir / "blueprint" / "FEATURE-X.md").write_text("# X\n", encoding="utf-8")
    (target_dir / "MANIFEST.md").write_text("# Manifest\n", encoding="utf-8")

    failures = _required_and_metadata_failures(target_dir)

    assert "README.md is missing" in failures and "ARCHITECTURE.md is missing" in failures


def test_acceptance_prompt_requires_the_entry_file_before_an_exit_status(tmp_path):
    """CSS-003: Python exits 2 for a missing script, which matches a usage-error exit 2."""
    tree = speckit.admit(_tree(tmp_path / "sk"))
    nodes = speckit.derive_nodes(tree, database=False)
    node = next(n for n in nodes if n.node_id == "001-greeter-us1")

    from drydock.prompts import load_prompt

    body = load_prompt("speckit_accept").body
    prompt = speckit.assemble_acceptance_prompt(
        body, tree, node, ledger={}, database_text=None, feedback=None
    )

    assert "Python exits 2 with empty standard output when it cannot" in prompt
    assert 'assert os.path.isfile("<entry file>")' in prompt


# ── Frozen regression: speckit/relative-entry-with-cwd (DFS-001) ──────────────


_DUPFIND_STUB = """import os, sys
print("a/x")
print("b/y")
"""


def _run_criterion(app: Path, code: str):
    import subprocess

    return subprocess.run(
        [sys.executable, "-c", code], cwd=app, capture_output=True, text=True, check=False
    )


def test_acceptance_prompt_requires_an_absolute_entry_before_changing_directory(tmp_path):
    """DupFind_speckit 20261204.032004: `python dupfind.py` with `cwd=tmp` cannot open the file."""
    from regression_cases import load_case

    from drydock.prompts import load_prompt

    case = load_case("speckit", "relative-entry-with-cwd")
    tree = speckit.admit(_tree(tmp_path / "sk"))
    node = next(
        n for n in speckit.derive_nodes(tree, database=False) if n.node_id == "001-greeter-us1"
    )
    prompt = speckit.assemble_acceptance_prompt(
        load_prompt("speckit_accept").body, tree, node, ledger={}, database_text=None, feedback=None
    )
    assert 'entry = os.path.abspath("<entry file>")' in prompt
    assert "cwd=" in prompt

    # The rule is the discriminating one: the recorded criterion fails a correct program,
    # the same criterion with the absolute entry passes it.
    app = tmp_path / "app"
    app.mkdir()
    (app / "dupfind.py").write_text(_DUPFIND_STUB, encoding="utf-8")
    recorded = (case.dir / "inputs" / "criterion_s1.py").read_text(encoding="utf-8")
    failed = _run_criterion(app, recorded)
    assert failed.returncode != 0 and "AssertionError" in failed.stderr
    fixed = recorded.replace('entry = "dupfind.py"', 'entry = os.path.abspath("dupfind.py")')
    assert _run_criterion(app, fixed).returncode == 0


_DUPFIND_DIR_STUB = """import os, sys
args = sys.argv[1:]
if not args or not all(os.path.isdir(a) for a in args):
    print("error: not a directory", file=sys.stderr)
    sys.exit(1)
print("a/x")
print("b/y")
"""


def test_acceptance_prompt_starts_relative_arguments_in_the_directory_holding_them(tmp_path):
    """DupFind_speckit 20261204.143747: fixtures under `root`, `cwd=dirname(root)` → not a directory."""
    from regression_cases import load_case

    from drydock.prompts import load_prompt

    case = load_case("speckit", "relative-args-outside-cwd")
    tree = speckit.admit(_tree(tmp_path / "sk"))
    node = next(
        n for n in speckit.derive_nodes(tree, database=False) if n.node_id == "001-greeter-us1"
    )
    prompt = speckit.assemble_acceptance_prompt(
        load_prompt("speckit_accept").body, tree, node, ledger={}, database_text=None, feedback=None
    )
    assert "Relative path arguments resolve against the process's working directory" in prompt
    assert "os.path.dirname(root)" in prompt

    # Discriminating: the recorded criterion fails a correct program; with `cwd=root` it passes.
    app = tmp_path / "app"
    app.mkdir()
    (app / "dupfind.py").write_text(_DUPFIND_DIR_STUB, encoding="utf-8")
    recorded = (case.dir / "inputs" / "criterion_s1.py").read_text(encoding="utf-8")
    assert "cwd=parent," in recorded
    failed = _run_criterion(app, recorded)
    assert failed.returncode != 0 and "AssertionError" in failed.stderr
    fixed = recorded.replace("cwd=parent,", "cwd=root,")
    assert _run_criterion(app, fixed).returncode == 0


def test_plan_verify_judges_speckit_companions_and_flags_arguments_outside_cwd(tmp_path):
    """DFS-004: verify read only ``blueprint/*.md``; the recorded companion's six cwd faults."""
    from regression_cases import load_case

    from drydock.plan_verify import RELATIVE_ARGUMENT_CWD, verify

    case = load_case("speckit", "relative-args-outside-cwd")
    target = tmp_path / "Demo"
    (target / "blueprint" / "speckit").mkdir(parents=True)
    companion = (case.dir / "inputs" / "companion.md").read_text(encoding="utf-8")
    path = target / "blueprint" / "speckit" / "001-duplicate-groups-us1.md"
    path.write_text(companion, encoding="utf-8")
    result = verify("Demo", target)
    flagged = {d.check_id for d in result.defects if d.kind == RELATIVE_ARGUMENT_CWD}
    assert result.checked_criteria == 11
    assert all(d.filename == "speckit/001-duplicate-groups-us1.md" for d in result.defects)
    assert flagged == {
        "001-duplicate-groups-us1-s1",
        "001-duplicate-groups-us1-s2",
        "001-duplicate-groups-us1-s3",
        "001-duplicate-groups-us1-s4",
        "001-duplicate-groups-us1-fr002-nested-and-symlinks",
        "001-duplicate-groups-us1-fr005-fr006-order-and-format",
    }
    # Neighbor: the same companion started where its fixtures live passes the rule; the
    # header's scenario text declares `dupfind.py`, so no unprovided-script fault appears.
    path.write_text(companion.replace("cwd=parent,", "cwd=root,"), encoding="utf-8")
    assert verify("Demo", target).ok


def test_relative_argument_rule_ignores_absolute_and_unrelated_arguments():
    from drydock.acceptance_scripts import relative_argument_cwd_reasons

    absolute = (
        "import os, subprocess, sys, tempfile\n"
        "with tempfile.TemporaryDirectory() as root:\n"
        "    os.mkdir(os.path.join(root, 'a'))\n"
        "    subprocess.run([sys.executable, 'x.py', os.path.join(root, 'a')], cwd=root)\n"
    )
    assert relative_argument_cwd_reasons(absolute) == []
    nested = absolute.replace(
        "os.path.join(root, 'a')], cwd=root", "'a', '--min-size', '4'], cwd=str(tmp)"
    ).replace("as root:", "as tmp:\n    root = os.path.join(tmp, 'w')")
    assert relative_argument_cwd_reasons(nested) == [
        "passes relative `a` to a process started in `cwd=tmp`, but creates them under "
        "`root`; start the process in `root` so the paths exist"
    ]


_OUTSIDE_CWD = (
    "### {node}-directory\nA named directory is read (FR-001).\n\n```python\n"
    "import os, subprocess, sys, tempfile\n"
    "entry = os.path.abspath('app.py')\n"
    "with tempfile.TemporaryDirectory() as root:\n"
    "    parent = os.path.dirname(root)\n"
    "    os.mkdir(os.path.join(root, 'a'))\n"
    "    result = subprocess.run([sys.executable, entry, 'a'], cwd={cwd}, capture_output=True)\n"
    "    assert result.returncode == 0\n```\n"
)


def _cwd_author(fixed_on_retry: bool, prompts: list[str]):
    def author(prompt, working_directory, **kwargs):
        reply = acceptance_runner(prompt, working_directory, **kwargs)
        node = kwargs["parameters"]["node"]
        if node != "001-greeter-us1":
            return reply
        prompts.append(prompt)
        cwd = "root" if fixed_on_retry and len(prompts) > 1 else "parent"
        return _Result(reply.text + "\n" + _OUTSIDE_CWD.format(node=node, cwd=cwd))

    return author


def test_speckit_corrects_a_companion_plan_verify_rejects(tmp_path, monkeypatch):
    _git_env(monkeypatch)
    prompts: list[str] = []
    target = _target(tmp_path)
    result = speckit.integrate(
        "Demo", target, _tree(tmp_path / "sk", farewell=False), runner=_cwd_author(True, prompts)
    )
    companion = (target / "blueprint/speckit/001-greeter-us1.md").read_text()
    assert len(prompts) == 2
    assert "`drydock plan verify` rejected these criteria" in prompts[1]
    assert "cwd=parent" in prompts[1] and "start the process in `root`" in prompts[1]
    assert "cwd=root" in companion and "cwd=parent" not in companion
    assert result.questions == 0


def test_speckit_blocks_a_companion_plan_verify_still_rejects(tmp_path, monkeypatch):
    _git_env(monkeypatch)
    prompts: list[str] = []
    target = _target(tmp_path)
    result = speckit.integrate(
        "Demo", target, _tree(tmp_path / "sk", farewell=False), runner=_cwd_author(False, prompts)
    )
    questions = json.loads((target / "DECISIONS.json").read_text())
    blocking = [q for q in questions if isinstance(q, dict)]
    assert len(prompts) == 2
    assert result.questions >= 1
    assert any(
        q.get("id") == "speckit-001-greeter-us1-acceptance"
        and "relative `a`" in q.get("description", "")
        for q in blocking
    )


def test_speckit_rejects_an_uncalled_helper_like_plan_verify(tmp_path):
    tree = speckit.admit(_tree(tmp_path / "sk", farewell=False))
    node = next(
        n for n in speckit.derive_nodes(tree, database=False) if n.node_id == "001-greeter-us1"
    )
    companion = "## Programmatic Acceptance\n\n" + _criterion(
        "001-greeter-us1-exists", "Entry exists (FR-001).", "assert True"
    )
    defects = speckit.acceptance_defects(tree, node, companion, tmp_path / "c.md")
    assert any("never calls" in d for d in defects)


# ── Frozen regression: speckit/unterminated-final-criterion (CSS-004) ──────────────


_FR001_CRITERION = """
### 001-csv-profile-us1-extra-argument
Intent: Measures `FR-001` and `FR-005`: two positional arguments exit 2 with empty standard output.

```python
import os
import subprocess
import sys

assert os.path.isfile("csvstat.py")
result = subprocess.run([sys.executable, "csvstat.py", "a.csv", "b.csv"], capture_output=True)
assert result.returncode == 2
assert result.stdout == b""
```
"""


def _unterminated_case(tmp_path, *, adds_fr001: bool):
    import shutil

    from regression_cases import load_case

    case = load_case("speckit", "unterminated-final-criterion")
    (reply,) = case.replies()
    root = tmp_path / "speckit"
    shutil.copytree(case.dir / "inputs" / "speckit", root)
    prompts: list[str] = []

    def runner(prompt, *_a, **_k):
        prompts.append(prompt)
        if len(prompts) == 1:
            return _Result(reply)
        rejected = prompt.split('<rejected path="speckit/001-csv-profile-us1.md">\n', 1)[1]
        rejected = rejected.split("\n</rejected>", 1)[0]
        return _Result(rejected + ("\n" + _FR001_CRITERION if adds_fr001 else ""))

    target = tmp_path / "targets" / "CsvStat_speckit"
    (target / "blueprint").mkdir(parents=True)
    speckit.integrate("CsvStat_speckit", target, root, runner=runner)
    index = json.loads((target / "SPECKIT.json").read_text())
    rows = {r["obligation"]: r for r in index["obligations"]}
    manifest = parse_build_plan(target / "MANIFEST.md").by_id()
    companion = (target / "blueprint/speckit/001-csv-profile-us1.md").read_text()
    return rows, index, manifest, companion, prompts


def test_unterminated_final_criterion_is_kept_and_uncited_obligation_is_asked_once(tmp_path):
    """CsvStat_speckit 20261204.004317: the recorded reply's last criterion had no closing fence,
    so its FR-005 citation vanished, and no criterion cited FR-001. Both blocked the only story."""
    rows, index, manifest, companion, prompts = _unterminated_case(tmp_path, adds_fr001=True)
    invalid = "001-csv-profile-us1#001-csv-profile-us1-invalid-value"
    assert invalid in rows["001-csv-profile/FR-005"]["criteria"]
    assert len(prompts) == 2
    correction = prompts[1].split("Previous attempt was rejected", 1)[1].split("<rejected", 1)[0]
    assert "`FR-001`" in correction and "`FR-005`" not in correction
    assert all(r["disposition"] == "automated" for r in rows.values())
    assert not any("uncovered" in qid for qid in index["questions"])
    assert manifest["001-csv-profile-us1"].state == "pending"
    assert companion.count("```python") == companion.count("\n```\n")


def test_correction_without_the_criterion_keeps_the_companion_and_the_question(tmp_path):
    rows, index, manifest, companion, prompts = _unterminated_case(tmp_path, adds_fr001=False)
    assert len(prompts) == 2
    assert rows["001-csv-profile/FR-001"]["disposition"] == "unresolved"
    assert rows["001-csv-profile/FR-005"]["disposition"] == "automated"
    assert [q for q in index["questions"] if "uncovered" in q] == [
        "speckit-001-csv-profile-us1-uncovered-fr-001"
    ]
    assert manifest["001-csv-profile-us1"].state == "blocked/questions"
    assert "### 001-csv-profile-us1-invalid-value" in companion


# ── Frozen regression: speckit/database-row-shape (RLS-004) ────────────────────────


def _row_shape_case():
    from regression_cases import load_case

    case = load_case("speckit", "database-row-shape")
    database, us1, us2 = case.replies()
    amended = (case.dir / "inputs" / "DATABASE_amended.md").read_text(encoding="utf-8")
    heading = "## Programmatic Acceptance"
    # The correction also drops the schema's CHECK notes, which the store cannot enforce.
    schema = re.sub(r"CHECK: [^|]*", "", database.split(heading, 1)[0])
    corrected = schema + heading + amended.split(heading, 1)[1]
    return case, database, corrected, {"001-reading-list-us1": us1, "001-reading-list-us2": us2}


def test_recorded_database_acceptance_misreads_its_output_rows():
    """ReadingList_speckit 20261204.004437: the criteria treated `EntryId`/`Entry` rows as an
    int and as dicts, so block-1 failed against the generated package."""
    from drydock.acceptance import acceptance_checks_from_text
    from drydock.plan_verify import row_shape_misuse

    _case, database, corrected, _ = _row_shape_case()
    reasons = {
        check.check_id: row_shape_misuse(database, check.code)
        for check in acceptance_checks_from_text(database, source="DATABASE.md", defects=None)
    }
    assert any("isinstance(first, int)" in r for r in reasons["FEATURE-ENTRY-001"])
    assert any("result['id']" in r for r in reasons["FEATURE-ENTRY-002"])
    assert any("passes the row `entry_id` as `id=`" in r for r in reasons["FEATURE-ENTRY-002"])
    assert any("row['title']" in r and "read `.title`" in r for r in reasons["FEATURE-ENTRY-003"])
    assert all(
        not row_shape_misuse(corrected, check.code)
        for check in acceptance_checks_from_text(corrected, source="DATABASE.md", defects=None)
    )


def test_database_row_shape_is_retried_and_the_correction_passes_the_generated_store(
    tmp_path, monkeypatch
):
    import shutil

    _git_env(monkeypatch)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("DATABASE_PATH", raising=False)
    case, database, corrected, companions = _row_shape_case()
    root = tmp_path / "speckit"
    shutil.copytree(case.dir / "inputs" / "speckit", root)
    database_prompts: list[str] = []

    def runner(prompt, *_a, **kwargs):
        node = kwargs["parameters"]["node"]
        if node == "database":
            database_prompts.append(prompt)
            return _Result(database if len(database_prompts) == 1 else corrected)
        if node in companions:
            return _Result(companions[node])
        raise AssertionError(f"unexpected model call for {node}")

    target = tmp_path / "targets" / "ReadingList_speckit"
    (target / "blueprint").mkdir(parents=True)
    speckit.integrate("ReadingList_speckit", target, root, runner=runner)
    assert len(database_prompts) == 2
    assert "frozen dataclass read by attribute" in database_prompts[1]
    assert "declares no CHECK constraints" in database_prompts[1]
    accepted = (target / "blueprint/DATABASE.md").read_text()
    assert "first.id" in accepted and 'row["id"]' not in accepted and "CHECK" not in accepted

    def no_story_builds(*_a, **_k):
        return _Result("", ok=False)  # stories stop; the database block needs no model

    built = build_target(
        "ReadingList_speckit",
        target,
        build_dir=tmp_path / "app",
        runner=no_story_builds,
        repair_attempts=0,
    )
    database_step = next(step for step in built.steps if step.block_id == "database")
    assert database_step.owned_acceptance
    failed = [
        (c.check_id, getattr(c, "output", ""), getattr(c, "stderr", ""))
        for c in database_step.owned_acceptance
        if not c.passed
    ]
    assert not failed, failed


# ── Frozen regression: speckit/database-check-notes (RLS-004) ──────────────────────


def test_database_notes_may_not_claim_check_constraints():
    from regression_cases import load_case

    (reply,) = load_case("speckit", "database-check-notes").replies()
    defects = speckit.database_defects(reply)
    assert any("CHECK" in d and "`title`" in d and "`status`" in d for d in defects), defects

    stripped = re.sub(r"\s*Required and nonempty: `CHECK[^|]*", " Required.", reply)
    stripped = re.sub(r"`CHECK \(status[^`]*`\.", "", stripped)
    stripped = re.sub(
        r"\n=== AC 00[4-7] ===.*?=== END AC 00[4-7] ===\n", "\n", stripped, flags=re.S
    )
    assert "CHECK" not in stripped.split("## Access Patterns", 1)[0]
    assert speckit.database_defects(stripped) == ()


# ── Frozen regression: speckit/prose-database-interface (DFS-003) ──────────────────


def _prose_interface_case(tmp_path, reply_transform=lambda r: r):
    import shutil

    from regression_cases import load_case

    from drydock.database_contract import parse_database_interface

    case = load_case("speckit", "prose-database-interface")
    (reply,) = case.replies()
    root = tmp_path / "speckit"
    shutil.copytree(case.dir / "inputs" / "speckit", root)
    prompts: list[str] = []

    def runner(prompt, *_a, **_k):
        prompts.append(prompt)
        if len(prompts) == 1:
            return _Result(reply_transform(reply))
        rejected = prompt.split('<rejected path="speckit/001-duplicate-groups-us1.md">\n', 1)[1]
        rejected = rejected.split("\n</rejected>", 1)[0]
        # The recorded reply also starts its directory criteria in the temporary root's parent
        # (DFS-004); a correction fixes only what its prompt names.
        if "`drydock plan verify` rejected these criteria" in prompt:
            return _Result(rejected.replace("cwd=parent,", "cwd=root,"))
        return _Result(
            rejected.replace(
                "No database operations are required; the plan specifies `Storage: N/A`.",
                "- None — the plan specifies `Storage: N/A`.",
            )
        )

    target = tmp_path / "targets" / "DupFind_speckit"
    (target / "blueprint").mkdir(parents=True)
    speckit.integrate("DupFind_speckit", target, root, runner=runner)
    companion = (target / "blueprint/speckit/001-duplicate-groups-us1.md").read_text()
    # The build's consumption snapshot reads the committed companion with this parser.
    uses = parse_database_interface(companion, source="001-duplicate-groups-us1.md")
    return prompts, companion, uses


def test_prose_database_interface_is_corrected_before_build(tmp_path):
    """DupFind_speckit 20261204.143747: the reply described its storage in prose under
    ``## Database Interface``; speckit kept it and ``drydock build`` rejected the Blueprint."""
    prompts, companion, uses = _prose_interface_case(tmp_path)
    # Author, Database Interface correction, then the plan verify correction for DFS-004.
    assert len(prompts) == 3
    assert "`drydock plan verify` rejected these criteria" in prompts[2]
    assert "cwd=parent" not in companion
    correction = prompts[1].split("Previous attempt was rejected", 1)[1].split("<rejected", 1)[0]
    assert "## Database Interface" in correction and "- None — <why>." in correction
    assert uses == ()
    assert "- None — the plan specifies `Storage: N/A`." in companion


def test_companion_without_database_interface_needs_no_correction(tmp_path):
    # The recorded reply ends with the section, so the text before it is the whole remainder.
    prompts, companion, uses = _prose_interface_case(
        tmp_path, lambda r: r.split("## Database Interface", 1)[0]
    )
    # No Database Interface correction; only the plan verify correction for DFS-004.
    assert len(prompts) == 2
    assert "`drydock plan verify` rejected these criteria" in prompts[1]
    assert "## Database Interface" not in companion and uses == ()


# ── Frozen regression: speckit/database-check-negation (RLS-006) ───────────────────


def test_database_notes_denying_a_check_are_not_a_check_claim():
    from regression_cases import load_case

    first, second = load_case("speckit", "database-check-negation").replies()
    assert "declares no CHECK constraint" in second
    assert speckit.database_defects(second) == ()
    defects = speckit.database_defects(first)
    assert defects and all("Conflicting Python row class Entry" in d for d in defects), defects


def test_database_check_negation_retry_is_accepted_and_passes_the_generated_store(
    tmp_path, monkeypatch
):
    """ReadingList_speckit 20261204.214215: the retry fixed the Output-name conflict but kept the
    kit's 'declares no CHECK constraint' sentence, which the CHECK guard rejected."""
    import shutil

    from regression_cases import load_case

    _git_env(monkeypatch)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("DATABASE_PATH", raising=False)
    case = load_case("speckit", "database-check-negation")
    replies = case.replies()
    _row_case, _db, _corrected, recorded = _row_shape_case()
    # The stories are unchanged since 20261204.004437; only this run's operation ids differ.
    companions = {
        node: text.replace("FEATURE-ENTRY-", "FEATURE-READING-").replace(
            "entries.mark_read", "entries.update"
        )
        for node, text in recorded.items()
    }
    root = tmp_path / "speckit"
    shutil.copytree(case.dir / "inputs" / "speckit", root)
    database_prompts: list[str] = []

    def runner(prompt, *_a, **kwargs):
        node = kwargs["parameters"]["node"]
        if node == "database":
            database_prompts.append(prompt)
            return _Result(replies[len(database_prompts) - 1])
        if node in companions:
            return _Result(companions[node])
        raise AssertionError(f"unexpected model call for {node}")

    target = tmp_path / "targets" / "ReadingList_speckit"
    (target / "blueprint").mkdir(parents=True)
    speckit.integrate("ReadingList_speckit", target, root, runner=runner)
    assert len(database_prompts) == 2
    assert "declares no CHECK constraints, but" not in database_prompts[1]
    accepted = (target / "blueprint/DATABASE.md").read_text()
    assert "EntriesUpdateOutput" in accepted and "declares no CHECK constraint" in accepted

    def no_story_builds(*_a, **_k):
        return _Result("", ok=False)

    built = build_target(
        "ReadingList_speckit",
        target,
        build_dir=tmp_path / "app",
        runner=no_story_builds,
        repair_attempts=0,
    )
    database_step = next(step for step in built.steps if step.block_id == "database")
    assert database_step.owned_acceptance
    failed = [
        (c.check_id, getattr(c, "output", ""), getattr(c, "stderr", ""))
        for c in database_step.owned_acceptance
        if not c.passed
    ]
    assert not failed, failed
