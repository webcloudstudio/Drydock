"""Fresh foundation verification uses actual pre-build observations, never fabricated RED."""

from types import SimpleNamespace

import pytest
from test_refit_build import AC, runner, setup

from drydock.acceptance import AcceptanceObservation, AcceptanceRequirement, ProgrammaticAcceptance
from drydock.acceptance_status import STATUS_VALID, classify_baseline
from drydock.build_baseline import observe_build_baselines
from drydock.build_run import build_target
from drydock.refit_build import passing_states
from drydock.refit_records import read_records


def test_fresh_foundation_records_verification_before_publication(tmp_path, monkeypatch):
    import drydock.build_run as br

    target, app = setup(tmp_path)
    path = target / "blueprint/SERVICE.md"
    path.write_text(
        "# Product\n"
        + AC.replace(
            "Intent: Product value\n",
            "Intent: Product value\nRequires: python-package=pytest; scope=test\n",
        )
    )
    # The agent supplies the authorized dependency. No package installation or network.
    ready = False

    def available(requirement, build_dir):
        return ready

    def build(prompt, working_directory, **kwargs):
        nonlocal ready
        ready = True
        return runner()(prompt, working_directory, **kwargs)

    monkeypatch.setattr(br, "requirement_available", available)
    result = build_target("Demo", target, build_dir=app, runner=build, repair_attempts=0)
    assert result.exit_code() == 0
    rows = read_records(target / "refit/criteria.jsonl")
    assert any(r["kind"] == "verification" and r["status"] == "VALID" for r in rows)
    assert any(r["kind"] == "execution" and r["outcome"] == "PASS" for r in rows)
    assert passing_states(target)[0]["last_passing_commit"]


def test_three_foundation_checks_publish_after_real_red_baselines(tmp_path, monkeypatch):
    import sysconfig
    import venv

    import drydock.build_run as br
    from drydock.target_environment import TargetEnvironment

    target, app = setup(tmp_path)
    (target / "blueprint/SERVICE.md").write_text("""# Foundation
=== AC manifest ===
Intent: Lock file exists.
import os
assert os.path.isfile("uv.lock")
=== END AC manifest ===
=== AC imports ===
Intent: Declared package imports in the project environment.
Requires: python-package=pytest; scope=test
import pytest
assert callable(pytest.main)
=== END AC imports ===
=== AC environment ===
Intent: Project environment exists.
import os
assert os.path.isdir(".venv")
=== END AC environment ===
""")

    def provision(build_dir):
        env_dir = build_dir / ".venv"
        if not env_dir.exists():
            venv.EnvBuilder(with_pip=False).create(env_dir)
            # A local fixture distribution: exercise interpreter selection without network.
            site = env_dir / f"lib/python{sysconfig.get_python_version()}/site-packages"
            package = site / "pytest"
            package.mkdir(parents=True)
            (package / "__init__.py").write_text("def main(): return 0\n")
        return TargetEnvironment(env_dir / "bin/python", "Target .venv selected", "fixture sync")

    def build(prompt, working_directory, **kwargs):
        (working_directory / "pyproject.toml").write_text(
            '[project]\nname="demo"\nversion="0.1.0"\ndependencies=[]\n'
        )
        (working_directory / "uv.lock").write_text("# fixture lock\n")
        provision(working_directory)
        return runner()(prompt, working_directory, **kwargs)

    monkeypatch.setattr("drydock.target_environment.provision_uv_environment", provision)
    monkeypatch.setattr(br, "requirement_available", lambda req, path: (path / ".venv").is_dir())
    result = build_target("Demo", target, build_dir=app, runner=build, repair_attempts=0)
    assert result.exit_code() == 0, result.steps[0].error
    rows = read_records(target / "refit/criteria.jsonl")
    verified = [r for r in rows if r["kind"] == "verification"]
    assert len(verified) == 3
    assert all(r["status"] == "VALID" for r in verified)
    assert (app / ".venv/bin/python").is_file()
    assert len(passing_states(target)[0]["last_step"]["governing"]) == 3


def test_missing_verification_names_ids_and_keeps_publication_closed(tmp_path):
    from drydock.build_plan import parse_build_plan
    from drydock.refit_build import BuildPublication

    target, app = setup(tmp_path)
    publication = BuildPublication(target, app)
    publication.begin(parse_build_plan(target / "MANIFEST.md").blocks)
    reasons = publication.passing_defects((), {})
    assert any(
        publication.criteria[0].criterion_id in s and "verification missing" in s for s in reasons
    )
    assert any("execution missing" in s for s in reasons)
    assert not publication.passes((), {})
    publication.abandon()


def test_all_pass_with_missing_verification_has_deterministic_recovery(tmp_path, monkeypatch):
    from drydock.diagnose import should_diagnose
    from drydock.errors import read_error_record
    from drydock.refit_build import BuildPublication

    target, app = setup(tmp_path)
    monkeypatch.setattr(BuildPublication, "verification", lambda self, statuses: statuses)
    result = build_target("Demo", target, build_dir=app, runner=runner(), repair_attempts=0)
    assert result.exit_code() == 1
    record = read_error_record(target)
    assert record.phase == "governing verification"
    assert "verification missing" in record.detail
    rows = read_records(target / "refit/criteria.jsonl")
    executed = [r for r in rows if r["kind"] == "execution"]
    assert executed and all(r["outcome"] == "PASS" for r in executed)
    assert all(r["criterion_id"] in record.detail for r in executed)
    assert "correct the framework/tooling" in record.recovery
    assert not should_diagnose(record=record)


def test_bootstrap_baseline_executes_imports_manifest_and_environment_checks(tmp_path):
    checks = (
        ProgrammaticAcceptance(
            "manifest",
            "ARCHITECTURE.md",
            "lock exists",
            'import os\nassert os.path.isfile("uv.lock")',
        ),
        ProgrammaticAcceptance(
            "imports",
            "ARCHITECTURE.md",
            "pytest imports",
            "import pytest\nassert callable(pytest.main)",
            requirements=(AcceptanceRequirement("python-package", "pytest", "test"),),
        ),
        ProgrammaticAcceptance(
            "environment",
            "ARCHITECTURE.md",
            "venv exists",
            'import os\nassert os.path.isdir(".venv")',
        ),
    )
    missing = ((checks[1], checks[1].requirements[0], None),)
    current, empty = observe_build_baselines(
        checks, missing=missing, build_dir=tmp_path, target_dir=tmp_path, blueprint_dir=tmp_path
    )
    assert len(current) == 3
    for check, observation in zip(checks, current, strict=True):
        assert observation.return_code is not None  # An actual subprocess ran.
        assert not observation.passed
        assert (
            classify_baseline(observation, check, empty=empty[check.check_id]).status
            == STATUS_VALID
        )
    assert not (tmp_path / ".venv").exists()
    assert "No module named 'pytest'" in current[1].stderr


def test_unavailable_executable_does_not_suppress_usable_baseline(tmp_path):
    missing_tool = AcceptanceRequirement("executable", "absent-tool", "test")
    checks = (
        ProgrammaticAcceptance(
            "unavailable", "SPEC.md", "tool runs", "assert run() == 1", requirements=(missing_tool,)
        ),
        ProgrammaticAcceptance(
            "usable", "SPEC.md", "output exists", 'import os\nassert os.path.isfile("result.txt")'
        ),
    )
    current, empty = observe_build_baselines(
        checks,
        missing=((checks[0], missing_tool, None),),
        build_dir=tmp_path,
        target_dir=tmp_path,
        blueprint_dir=tmp_path,
    )
    assert current[0].skipped
    assert classify_baseline(current[0], checks[0]) is None
    assert current[1].return_code is not None
    assert classify_baseline(current[1], checks[1], empty=empty["usable"]).status == STATUS_VALID
    assert "unavailable" not in empty


def test_missing_interpreter_cannot_produce_valid_verification(tmp_path, monkeypatch):
    from drydock.target_environment import TargetEnvironment

    monkeypatch.setattr(
        "drydock.build_baseline.resolve_target_environment",
        lambda path: TargetEnvironment(None, "no interpreter"),
    )
    check = ProgrammaticAcceptance(
        "runner", "SPEC.md", "product works", "from product import value\nassert value() == 1"
    )
    current, empty = observe_build_baselines(
        (check,), missing=(), build_dir=tmp_path, target_dir=tmp_path, blueprint_dir=tmp_path
    )
    assert current[0].skipped
    assert current[0].return_code is None
    assert classify_baseline(current[0], check, empty=empty[check.check_id]).status == "ERROR"


def test_bootstrap_does_not_validate_vacuous_proof(tmp_path):
    requirement = AcceptanceRequirement("python-package", "pytest", "test")
    check = ProgrammaticAcceptance(
        "vacuous", "SPEC.md", "invalid proof", "assert True", requirements=(requirement,)
    )
    current, empty = observe_build_baselines(
        (check,),
        missing=((check, requirement, None),),
        build_dir=tmp_path,
        target_dir=tmp_path,
        blueprint_dir=tmp_path,
    )
    assert (
        classify_baseline(current[0], check, empty=empty[check.check_id]).status == "ALWAYS_PASSES"
    )


@pytest.mark.parametrize("status", ["VALID", "ERROR", "UNFIXABLE", "PREBUILD_PASSES"])
def test_publication_requires_valid_proof_and_passing_gate(tmp_path, status):
    from drydock.build_plan import parse_build_plan
    from drydock.refit_build import BuildPublication

    target, app = setup(tmp_path)
    publication = BuildPublication(target, app)
    publication.begin(parse_build_plan(target / "MANIFEST.md").blocks)
    check = publication.checks[0]
    baseline = AcceptanceObservation(
        check.check_id,
        check.source,
        check.intent,
        False,
        1,
        "",
        "ModuleNotFoundError: No module named 'product'",
    )
    proof = classify_baseline(baseline, check)
    from dataclasses import replace

    publication.verification({check.check_id: replace(proof, status=status)})
    result = AcceptanceObservation(check.check_id, check.source, check.intent, True, 0, "", "")
    defects = publication.passing_defects((result,), {})
    assert bool(defects) == (status != "VALID")
    assert not publication.passes((result,), {"exam": SimpleNamespace(passed=False)})
    assert "exam: governed gate not passing" in publication.passing_defects(
        (result,), {"exam": SimpleNamespace(passed=False)}
    )
    publication.abandon()
