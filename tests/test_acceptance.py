"""Unit tests for Programmatic Acceptance parsing and its execution budget."""

from __future__ import annotations

import inspect
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from drydock import acceptance
from drydock.acceptance import (
    MEMORY_FAILURE_PREFIX,
    SUITE_TIMEOUT_SECONDS,
    TIMEOUT_FAILURE_PREFIX,
    TIMEOUT_SECONDS,
    AcceptanceRequirement,
    ProgrammaticAcceptance,
    parse_programmatic_acceptance,
    run_programmatic_acceptance,
)
from drydock.config import DEFAULT_SANDBOX_MEM_LIMIT_MB, get_sandbox_mem_limit_mb
from drydock.errors import ConfigurationError

_SPEC = """# FEATURE: Verification

## Programmatic Acceptance

### assets-present
Sea Trials: st-003
The supplied verification assets are staged.

```python
from pathlib import Path
assert Path("sources/spec.txt").is_file()
```

### conformance-full
Suite: full
Sea Trials: st-004
Every normative example converts correctly.

```python
import subprocess, sys
subprocess.run([sys.executable, "sources/spec_tests.py"], check=True)
```

### suite-full
Suite: full
Every normative example converts correctly.

```python
import subprocess, sys
subprocess.run([sys.executable, "sources/spec_tests.py"], check=True)
```

### suite-scoped
Suite: scoped
The owned sections convert correctly.

```python
import subprocess, sys
subprocess.run([sys.executable, "sources/spec_tests.py", "--pattern", "Hard line breaks"], check=True)
```
"""


def _checks(tmp_path: Path):
    path = tmp_path / "FEATURE-Verification.md"
    path.write_text(_SPEC, encoding="utf-8")
    return {check.check_id: check for check in parse_programmatic_acceptance(path)}


def test_suite_markers_are_parsed(tmp_path):
    checks = _checks(tmp_path)

    # Suite: full/scoped both mark a whole-test-suite check.
    assert checks["suite-full"].full_suite is True
    assert checks["suite-scoped"].full_suite is True
    assert checks["conformance-full"].full_suite is True
    assert checks["assets-present"].full_suite is False


def test_suite_check_gets_the_long_execution_budget(tmp_path):
    """A story timeout would kill a real conformance run partway and report a false failure."""
    checks = _checks(tmp_path)

    assert checks["suite-full"].timeout_seconds == SUITE_TIMEOUT_SECONDS
    assert checks["suite-scoped"].timeout_seconds == SUITE_TIMEOUT_SECONDS
    assert checks["conformance-full"].timeout_seconds == SUITE_TIMEOUT_SECONDS
    assert checks["assets-present"].timeout_seconds == TIMEOUT_SECONDS
    assert SUITE_TIMEOUT_SECONDS > TIMEOUT_SECONDS


def test_an_undeclared_staged_runner_still_gets_the_suite_budget():
    """The exact criterion that sank jq run 20260815.004309.

    ``delivery-assets`` shelled out to a 550-case conformance suite without declaring ``Suite:``,
    drew the story budget, was killed at the limit, and was reported as a non-terminating loop in
    the product. The budget follows the invocation, not only the marker.
    """
    check = _criterion(
        "import os, subprocess\n"
        "result = subprocess.run(['sh', 'sources/full_test.sh'], capture_output=True,"
        " text=True, env={**os.environ, 'JQ': './jq'})\n"
        "assert result.returncode in (0, 1)\n"
    )

    assert check.full_suite is False
    assert check.suite_bound
    assert check.timeout_seconds == SUITE_TIMEOUT_SECONDS


def test_merely_naming_a_staged_path_keeps_the_story_budget():
    """Reading a staged file is bounded work; only executing one hands off the runtime."""
    check = _criterion('from pathlib import Path\nassert Path("sources/spec.txt").is_file()\n')

    assert not check.suite_bound
    assert check.timeout_seconds == TIMEOUT_SECONDS


def test_a_blank_line_between_declarations_does_not_end_the_metadata_run():
    """The exact criterion that misreported in jq run 20260816.160223.

    ``full-conformance`` spaced ``Intent:`` away from ``Suite:`` and ``Requires:``. The blank line
    ended the metadata run, so both declarations fell into the proof body: the criterion drew the
    story budget instead of the suite budget, declared no tooling, and — because ``Suite: full``
    parses as a Python annotation — was reported as reading undefined globals named after its own
    directives.
    """
    text = (
        "=== AC full-conformance ===\n"
        "Intent: The executable passes the supplied suite.\n"
        "\n"
        "Suite: full\n"
        "Requires: executable=sh; scope=test\n"
        "Requires: executable=python3; scope=test\n"
        "\n"
        "import subprocess\n"
        'result = subprocess.run(["sh", "sources/full_test.sh"], capture_output=True, text=True)\n'
        "assert result.returncode == 0\n"
        "=== END AC full-conformance ===\n"
    )

    check = acceptance.parse_programmatic_acceptance_text(text, source="FEATURE-Full.md")[0]

    assert check.full_suite is True
    assert [(req.kind, req.name, req.scope) for req in check.requirements] == [
        ("executable", "sh", "test"),
        ("executable", "python3", "test"),
    ]
    assert check.intent == "The executable passes the supplied suite."
    assert check.code.startswith("import subprocess")
    assert "Suite:" not in check.code
    assert "Requires:" not in check.code
    assert acceptance.unresolved_globals(check.code) == ()


def test_gate_declaration_is_metadata_not_executable_python():
    """A planned AC gate labels its owner; it does not run as an annotation expression."""
    text = (
        "=== AC module-grammar ===\n"
        "Intent: The module grammar works.\n"
        "Suite: scoped\n"
        "Gate: modules\n"
        "\n"
        "assert True\n"
        "=== END AC module-grammar ===\n"
    )

    check = acceptance.parse_programmatic_acceptance_text(text, source="FEATURE-Modules.md")[0]

    assert check.gate == "modules"
    assert check.code == "assert True"
    assert "Gate:" not in check.code
    assert acceptance.unresolved_globals(check.code) == ()


def test_a_blank_line_before_the_first_statement_stays_in_the_proof_body():
    """The run ends at the first non-declaration line, and the code begins exactly there.

    Consuming the blanks themselves would silently reflow a proof body whose author opened with
    deliberate spacing, so only blanks that a declaration follows are absorbed.
    """
    text = "=== AC spaced ===\nIntent: Example.\n\n\nassert 1 == 1\n=== END AC spaced ===\n"

    check = acceptance.parse_programmatic_acceptance_text(text, source="FEATURE-Example.md")[0]

    assert check.intent == "Example."
    assert check.code == "assert 1 == 1"


def test_a_declaration_shaped_first_statement_still_begins_the_proof_body():
    """The recognized-key set is what separates a declaration from annotated Python."""
    text = (
        "=== AC annotated ===\n"
        "Intent: Example.\n"
        "\n"
        "result: int = 5\n"
        "assert result == 5\n"
        "=== END AC annotated ===\n"
    )

    check = acceptance.parse_programmatic_acceptance_text(text, source="FEATURE-Example.md")[0]

    assert check.code == "result: int = 5\nassert result == 5"


def test_marker_lines_do_not_leak_into_the_stated_intent(tmp_path):
    checks = _checks(tmp_path)

    assert checks["conformance-full"].intent == "Every normative example converts correctly."
    assert "Suite:" not in checks["conformance-full"].intent
    assert "Sea Trials:" not in checks["conformance-full"].intent
    assert checks["suite-full"].intent == "Every normative example converts correctly."
    assert "Suite:" not in checks["suite-full"].intent
    assert "Suite:" not in checks["suite-scoped"].intent


def test_repeated_requirements_are_typed_and_excluded_from_intent(tmp_path):
    path = tmp_path / "FEATURE-Health.md"
    path.write_text(
        """# FEATURE: Health

## Programmatic Acceptance

### health-route
Requires: python-package=httpx; scope=test
Requires: executable=curl; scope=test

The health route responds successfully.

```python
assert True
```
""",
        encoding="utf-8",
    )

    check = parse_programmatic_acceptance(path)[0]

    assert check.requirements == (
        AcceptanceRequirement("python-package", "httpx", "test"),
        AcceptanceRequirement("executable", "curl", "test"),
    )
    assert check.intent == "The health route responds successfully."


@pytest.mark.parametrize(
    "declaration",
    [
        "Requires: package=httpx; scope=test",
        "Requires: python-package=httpx; scope=build",
        "Requires: python-package=httpx",
    ],
)
def test_malformed_requirements_are_rejected(tmp_path, declaration):
    path = tmp_path / "FEATURE-Health.md"
    path.write_text(
        "# FEATURE: Health\n\n## Programmatic Acceptance\n\n### health\n"
        + declaration
        + "\n\n```python\nassert True\n```\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="Requires"):
        parse_programmatic_acceptance(path)


def test_new_python_target_uses_drydock_active_python_for_acceptance(tmp_path):
    (tmp_path / "pyproject.toml").write_text("[project]\nname='target'\nversion='0'\n")
    (tmp_path / "target_module.py").write_text(
        "import pytest\nVALUE = pytest.__name__\n", encoding="utf-8"
    )
    check = ProgrammaticAcceptance(
        "strict",
        "FEATURE-X.md",
        "Strict.",
        "import target_module\nassert target_module.VALUE == 'pytest'",
    )

    result = run_programmatic_acceptance(
        (check,),
        build_dir=tmp_path,
        target_dir=tmp_path,
        blueprint_dir=tmp_path,
        strict_target=True,
    )[0]

    assert result.passed
    assert result.interpreter == sys.executable


def test_target_venv_cannot_import_a_package_available_only_on_drydock_pythonpath(
    tmp_path, monkeypatch
):
    leak = tmp_path / "drydock-only"
    leak.mkdir()
    (leak / "drydock_only_package.py").write_text("VALUE = 1\n", encoding="utf-8")
    monkeypatch.setenv("PYTHONPATH", str(leak))
    subprocess.run(["python3", "-m", "venv", str(tmp_path / ".venv")], check=True)
    check = ProgrammaticAcceptance(
        "isolated",
        "FEATURE-X.md",
        "Target isolation.",
        "import drydock_only_package\nassert drydock_only_package.VALUE == 1",
    )

    result = run_programmatic_acceptance(
        (check,),
        build_dir=tmp_path,
        target_dir=tmp_path,
        blueprint_dir=tmp_path,
        strict_target=True,
    )[0]

    assert not result.passed
    assert "No module named 'drydock_only_package'" in result.stderr
    assert ".venv" in result.interpreter


def test_sea_trial_references_still_parse_alongside_the_suite_marker(tmp_path):
    checks = _checks(tmp_path)

    assert checks["conformance-full"].sea_trials == ("st-004",)
    assert checks["assets-present"].sea_trials == ("st-003",)


@pytest.mark.parametrize("scope", ["full", "scoped"])
def test_suite_accepts_authoritative_exact_passed_count(tmp_path, scope):
    path = tmp_path / "FEATURE-Verification.md"
    path.write_text(
        f"""# FEATURE: Verification

## Programmatic Acceptance

### conformance-full
Suite: {scope}
Sea Trials: st-004

```python
assert result.returncode == 0
assert "652 passed" in result.stdout
```
""",
        encoding="utf-8",
    )

    checks = parse_programmatic_acceptance(path)

    assert len(checks) == 1
    assert checks[0].full_suite is True
    assert '"652 passed"' in checks[0].code


# --- Failure diagnostics ----------------------------------------------------
#
# A failing assertion must name itself. Executed via ``python -c`` the traceback reads
# ``File "<string>", line 3`` with no source, so a mis-authored expectation is
# indistinguishable from a genuine implementation defect without manual reproduction.


def _run_one(code: str, tmp_path: Path):
    check = ProgrammaticAcceptance(
        check_id="diagnostic-check",
        source="FEATURE-Diagnostics.md",
        intent="Diagnostics are legible.",
        code=code,
    )
    return run_programmatic_acceptance(
        (check,),
        build_dir=tmp_path,
        target_dir=tmp_path,
        blueprint_dir=tmp_path,
    )[0]


def test_a_criterion_against_an_unbuilt_foundation_fails_cleanly_without_running(tmp_path):
    """No ``app_server/`` means no application: FAIL in one line, no traceback, no pytest."""
    from drydock.acceptance import UNBUILT_FOUNDATION_FAILURE_PREFIX, is_terminal_check_failure

    marker = tmp_path / "ran"
    result = _run_one(
        "import pathlib\n"
        f"pathlib.Path({str(marker)!r}).write_text('ran')\n"
        "from app_server.testing import web_client\n"
        "assert web_client().get('/health').status_code == 200\n",
        tmp_path,
    )

    assert not result.passed
    assert result.outcome == "FAIL"
    assert result.error.startswith(UNBUILT_FOUNDATION_FAILURE_PREFIX)
    assert "`app_server`" in result.error and "web-server foundation" in result.error
    assert result.stderr == ""
    assert not marker.exists()
    # Building the package is the build's job, so the failure stays repairable.
    assert not is_terminal_check_failure(result.error)


def test_a_criterion_against_a_built_foundation_runs(tmp_path):
    package = tmp_path / "app_server"
    package.mkdir()
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "testing.py").write_text("def web_client():\n    return 'client'\n")

    result = _run_one(
        "from app_server.testing import web_client\nassert web_client() == 'client'\n", tmp_path
    )

    assert result.passed, result.stderr


def test_failing_assertion_reports_its_source_line(tmp_path):
    result = _run_one('value = 1\nassert value == 2, "value drifted"', tmp_path)
    assert not result.passed
    assert "assert value == 2" in result.stderr
    assert "value drifted" in result.stderr


def test_a_failed_criterion_reports_the_values_it_observed(tmp_path):
    """The operands are the diagnosis. ``assert result.returncode != 0`` names the expectation;
    only the value says the return code was 0 and the command printed a payload anyway."""
    result = _run_one(
        "import subprocess\n"
        "result = subprocess.run(['/bin/sh', '-c', 'printf ok'], capture_output=True, text=True)\n"
        "assert result.returncode != 0\n",
        tmp_path,
    )
    assert not result.passed
    values, remaining = acceptance.split_captured_values(result.stderr)
    assert any("returncode=0" in line for line in values)
    assert any("stdout='ok'" in line for line in values)
    assert acceptance.VALUES_BEGIN not in remaining


def test_case_tally_excludes_cases_a_scoped_suite_skipped():
    """A section filter reports unselected cases as ``skip`` against the whole corpus.

    CommonMark 20261025.023211 printed the block slice as ``248/655``; it selects 286 cases.
    """
    stderr = "cases: pass=248 fail=38 error=0 skip=369 total=655 from=result.stdout\n"
    assert acceptance.case_tally("", stderr) == (248, 286)
    assert acceptance.case_tally("", "cases: pass=248 fail=38 skip=369\n") == (248, 286)
    # A filter that selected nothing proved nothing: zero selected cases, not 655.
    assert acceptance.case_tally("", "cases: pass=0 fail=0 skip=655 total=655\n") == (0, 0)


def test_a_suite_tally_is_lifted_out_of_a_parsed_report(tmp_path):
    """The jq shape: the criterion asks for JSON, prints nothing, and asserts on the counts."""
    result = _run_one(
        "report = {'summary': {'pass': 123, 'fail': 159, 'error': 0, 'skip': 0}}\n"
        "assert report['summary']['fail'] == 0\n",
        tmp_path,
    )
    tally, remaining = acceptance.split_captured_progress(result.stderr)
    assert tally == ["cases: pass=123 fail=159 error=0 skip=0 total=282 from=report.summary"]
    assert acceptance.PROGRESS_BEGIN not in remaining


def test_a_suite_tally_is_lifted_out_of_captured_output(tmp_path):
    result = _run_one(
        "import subprocess, sys\n"
        "result = subprocess.run([sys.executable, '-c', "
        "\"print('22 passed, 260 failed')\"], capture_output=True, text=True)\n"
        "assert 'failed' not in result.stdout\n",
        tmp_path,
    )
    tally, _ = acceptance.split_captured_progress(result.stderr)
    assert tally == ["cases: pass=22 fail=260 total=282 from=result.stdout"]


def test_a_criterion_with_no_tally_emits_no_progress_block(tmp_path):
    """One number beside a word is a log line, not a measurement, and must not be invented into one."""
    result = _run_one("value = {'ok': 1}\nassert value['ok'] == 2\n", tmp_path)
    assert acceptance.PROGRESS_BEGIN not in result.stderr
    assert acceptance.split_captured_progress(result.stderr)[0] == []


def test_the_tally_is_reported_beside_the_failed_assertion(tmp_path):
    result = _run_one(
        "report = {'summary': {'pass': 4, 'fail': 1}}\nassert report['summary']['fail'] == 0\n",
        tmp_path,
    )
    detail = acceptance.failure_detail(
        stderr=result.stderr, stdout=result.stdout, return_code=result.return_code
    )
    assert any(line.startswith("cases: pass=4 fail=1") for line in detail)


def test_a_proxy_in_the_failing_frame_never_masks_the_criterion_exception(tmp_path):
    """ReadingList: Flask's ``current_app`` resolves on attribute access and raised "Working
    outside of application context" from the tally search, replacing the real ImportError."""
    result = _run_one(
        "class Proxy:\n"
        "    def __getattribute__(self, name):\n"
        "        raise RuntimeError('Working outside of application context.')\n"
        "current_app = Proxy()\n"
        "holder = {'app': current_app}\n"
        "import no_such_persistence_module\n",
        tmp_path,
    )
    assert result.return_code == 1
    assert "ModuleNotFoundError: No module named 'no_such_persistence_module'" in result.stderr
    assert "Working outside of application context" not in result.stderr
    assert "_drydock_acceptance_runner" not in result.stderr


def test_the_value_harness_leaves_the_traceback_and_location_untouched(tmp_path):
    result = _run_one("value = 1\nassert value == 2\n", tmp_path)
    assert acceptance.assertion_location(result.stderr) == "diagnostic-check.py:2"
    assert acceptance.assertion_summary(result.stderr) == "assert value == 2 → AssertionError"
    # The harness runs the criterion through runpy; none of that may reach the report.
    assert "runpy" not in result.stderr
    assert "_drydock_acceptance_runner" not in result.stderr


def test_the_value_harness_preserves_an_explicit_exit_code(tmp_path):
    result = _run_one("import sys\nsys.exit(3)\n", tmp_path)
    assert result.return_code == 3
    assert not result.passed


def test_the_value_harness_keeps_a_passing_criterion_green(tmp_path):
    result = _run_one("assert 1 + 1 == 2\n", tmp_path)
    assert result.passed
    assert result.return_code == 0


def test_the_failure_detail_reports_captured_values_as_their_own_section():
    stderr = (
        f"{acceptance.VALUES_BEGIN}\n"
        "  result = CompletedProcess(returncode=0, stdout='{}')\n"
        f"{acceptance.VALUES_END}\n"
        "Traceback (most recent call last):\n"
        '  File "c.py", line 2, in <module>\n'
        "    assert result.returncode != 0\nAssertionError\n"
    )
    lines = acceptance.failure_detail(stderr=stderr, stdout="", return_code=1)
    block = "\n".join(lines)
    assert "values at failure:" in block
    assert "returncode=0" in block
    # The fences are an internal transport, never report text.
    assert acceptance.VALUES_BEGIN not in block
    assert "raised at: c.py:2" in block


def test_captured_values_never_masquerade_as_the_assertion():
    """A value whose repr contains ``assert`` must not be mistaken for the failing line."""
    stderr = (
        f"{acceptance.VALUES_BEGIN}\n"
        "  text = 'assert this is not the assertion'\n"
        f"{acceptance.VALUES_END}\n"
        '  File "c.py", line 9, in <module>\n'
        "    assert ok\nAssertionError\n"
    )
    assert acceptance.assertion_summary(stderr) == "assert ok → AssertionError"


def test_traceback_names_the_check_not_a_temporary_path(tmp_path):
    result = _run_one("assert False", tmp_path)
    assert "diagnostic-check.py" in result.stderr
    assert "drydock-acceptance-" not in result.stderr


def test_build_directory_stays_importable(tmp_path):
    (tmp_path / "built_module.py").write_text("VALUE = 7\n", encoding="utf-8")
    result = _run_one("from built_module import VALUE\nassert VALUE == 7", tmp_path)
    assert result.passed, result.stderr


def test_the_snippet_is_not_left_in_the_build_directory(tmp_path):
    _run_one("assert True", tmp_path)
    assert list(tmp_path.iterdir()) == []


# A build agent's code runs unsupervised. An unbounded allocation in it drove a 16 GB host
# into swap for the whole timeout window; the bound must stop that in seconds, and the
# verdict must say the code exhausted a resource rather than missed an expectation.


def test_memory_limit_defaults_and_reads_the_configuration(monkeypatch):
    monkeypatch.delenv("DRYDOCK_SANDBOX_MEM_LIMIT", raising=False)
    assert get_sandbox_mem_limit_mb() == DEFAULT_SANDBOX_MEM_LIMIT_MB
    monkeypatch.setenv("DRYDOCK_SANDBOX_MEM_LIMIT", "512")
    assert get_sandbox_mem_limit_mb() == 512
    monkeypatch.setenv("DRYDOCK_SANDBOX_MEM_LIMIT", "0")
    assert get_sandbox_mem_limit_mb() == 0
    monkeypatch.setenv("DRYDOCK_SANDBOX_MEM_LIMIT", "not-a-number")
    with pytest.raises(ConfigurationError):
        get_sandbox_mem_limit_mb()


@pytest.mark.skipif(os.name != "posix", reason="RLIMIT_AS is POSIX-only")
def test_runaway_allocation_is_bounded_and_named_as_resource_exhaustion(tmp_path, monkeypatch):
    monkeypatch.setenv("DRYDOCK_SANDBOX_MEM_LIMIT", "256")
    result = _run_one("blob = bytearray(1024 * 1024 * 1024)\nassert blob", tmp_path)
    assert not result.passed
    assert result.error is not None
    assert result.error.startswith(MEMORY_FAILURE_PREFIX)
    assert "256 MB" in result.error


@pytest.mark.skipif(os.name != "posix", reason="RLIMIT_AS is POSIX-only")
def test_the_bound_reaches_a_grandchild_process(tmp_path, monkeypatch):
    """The runaway is the built code the check invokes, not the check itself."""
    monkeypatch.setenv("DRYDOCK_SANDBOX_MEM_LIMIT", "256")
    (tmp_path / "runaway.py").write_text("bytearray(1024 * 1024 * 1024)\n", encoding="utf-8")
    result = _run_one(
        "import subprocess, sys\n"
        "done = subprocess.run([sys.executable, 'runaway.py'], capture_output=True, text=True)\n"
        "assert done.returncode == 0, done.stderr",
        tmp_path,
    )
    assert not result.passed
    assert "MemoryError" in result.stderr


def test_an_ordinary_assertion_failure_carries_no_resource_verdict(tmp_path):
    result = _run_one("assert 1 == 2", tmp_path)
    assert not result.passed
    assert result.error is None


def test_a_hung_check_is_reported_as_a_non_terminating_failure(tmp_path, monkeypatch):
    monkeypatch.setattr(acceptance, "TIMEOUT_SECONDS", 2)
    result = _run_one("while True:\n    pass", tmp_path)
    assert not result.passed
    assert result.error is not None and result.error.startswith(TIMEOUT_FAILURE_PREFIX)
    assert "did not terminate" in result.error
    assert "non-terminating loop" in result.error


def test_a_story_timeout_names_the_loop_as_the_first_thing_to_look_for():
    """Bounded work that overran its own budget is good evidence of a loop that never exits."""
    check = _criterion("while True:\n    pass\n")
    error = acceptance._timeout_failure_text(check)

    assert error.startswith(TIMEOUT_FAILURE_PREFIX)
    assert "Look first for a non-terminating loop" in error
    assert "not a missed expectation" in error


def test_a_suite_timeout_does_not_invent_a_cause():
    """The claim that sank jq run 20260815.004309.

    ``delivery-assets`` was killed running a staged corpus that in fact completes in 50s, and the
    harness reported a non-terminating loop in the product. A kill at the budget cannot tell a
    hung case from a slow suite from a loaded host, so it must not name one.
    """
    check = _criterion(
        "import subprocess\nsubprocess.run(['sh', 'sources/full_test.sh'], check=False)\n"
    )
    error = acceptance._timeout_failure_text(check)

    assert error.startswith(TIMEOUT_FAILURE_PREFIX)
    assert "cause is not established" in error
    assert "non-terminating loop" not in error
    assert str(acceptance.SUITE_TIMEOUT_SECONDS) in error


@pytest.mark.skipif(os.name != "posix", reason="process groups are POSIX-only")
def test_the_timeout_reaps_a_grandchild_instead_of_orphaning_it(tmp_path, monkeypatch):
    """Killing only the direct child leaves the runaway that the timeout was meant to stop."""
    # The child records the grandchild's pid from Popen, so the timeout never has to outlast a
    # second interpreter start-up, which a loaded parallel suite can stretch past it.
    monkeypatch.setattr(acceptance, "TIMEOUT_SECONDS", 5)
    marker = tmp_path / "grandchild.pid"
    (tmp_path / "sleeper.py").write_text("import time\ntime.sleep(120)\n", encoding="utf-8")
    result = _run_one(
        "import pathlib, subprocess, sys, time\n"
        "child = subprocess.Popen([sys.executable, 'sleeper.py'])\n"
        f"pathlib.Path({str(marker)!r}).write_text(str(child.pid))\n"
        "time.sleep(120)\n",
        tmp_path,
    )
    assert not result.passed
    grandchild = int(marker.read_text())
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline and _alive(grandchild):
        time.sleep(0.1)
    assert not _alive(grandchild), f"pid {grandchild} survived the timeout"


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


# --- Malformed checks -------------------------------------------------------
#
# A check that dies inside its own snippet is not a red baseline. No implementation turns it
# green, so a repair pass on it is spend with no possible return. Attribution is by traceback
# frame: the same exception raised inside the code under test is a genuine red.


def test_a_name_from_a_sibling_check_is_named_as_a_malformed_check(tmp_path):
    result = _run_one("assert result.returncode == 0", tmp_path)
    assert not result.passed
    assert result.error is not None
    assert result.error.startswith(acceptance.MALFORMED_FAILURE_PREFIX)
    assert "NameError" in result.error
    assert "its own process" in result.error


def test_a_type_error_in_the_checks_own_frame_never_fails_the_build(tmp_path):
    """A criterion that cannot execute is not a verdict on the implementation.

    The observed case: a criterion passed a ``str`` to a binary-mode ``subprocess`` call, which
    raises before the program under test starts. Graded as a FAIL it closed its block failed and
    no implementation could ever have reopened it. A build searches for pass/fail verdicts, so an
    exception in the harness is charged to the harness — reported, and not to the build.
    """
    result = _run_one("import subprocess\nmemoryview('text')", tmp_path)
    assert not result.passed
    assert result.skipped, "a criterion that cannot execute must not be charged to the build"
    assert result.outcome == acceptance.OUTCOME_UNVERIFIED
    assert result.error is not None
    assert result.error.startswith(acceptance.MALFORMED_FAILURE_PREFIX)
    assert "TypeError" in result.error


def test_a_type_error_inside_the_code_under_test_stays_a_genuine_red(tmp_path):
    """Attribution is still by frame: the build owns what the build raised."""
    (tmp_path / "built_module.py").write_text(
        "def render(text):\n    return len(None)\n", encoding="utf-8"
    )
    result = _run_one("from built_module import render\nassert render('x') == 1", tmp_path)
    assert not result.passed
    assert not result.skipped
    assert "TypeError" in result.stderr
    assert result.error is None


def test_a_name_error_inside_the_code_under_test_stays_a_genuine_red(tmp_path):
    (tmp_path / "built_module.py").write_text(
        "def render():\n    return missing_helper()\n", encoding="utf-8"
    )
    result = _run_one("from built_module import render\nassert render() == 'x'", tmp_path)
    assert not result.passed
    assert "NameError" in result.stderr
    # The failure surfaced in the built code's frame, which is exactly what the build fixes.
    assert result.error is None


def test_a_missing_project_module_stays_the_expected_red_baseline(tmp_path):
    result = _run_one("from app import create_app\nassert create_app()", tmp_path)
    assert not result.passed
    assert result.error is None


def test_a_typo_in_an_import_is_left_to_the_build(tmp_path):
    """An import failure is indistinguishable from the expected pre-build red baseline.

    ``import subprocesss`` is a defect, but the traceback is identical in shape to
    ``from app import create_app`` before ``app`` exists. Classifying it would block builds
    that should proceed, so the runtime gate stays silent and static analysis owns what it can
    prove.
    """
    result = _run_one("import subprocesss\nassert subprocesss.run(['true'])", tmp_path)
    assert not result.passed
    assert result.error is None


def test_an_ordinary_assertion_failure_carries_no_malformed_verdict(tmp_path):
    result = _run_one("value = 1\nassert value == 2", tmp_path)
    assert not result.passed
    assert result.error is None


def test_a_passing_check_carries_no_verdict(tmp_path):
    result = _run_one("assert 1 == 1", tmp_path)
    assert result.passed
    assert result.error is None


# --- Three-valued outcome ----------------------------------------------------
#
# An assertion that fails because it could not read a file never reached the code under test.
# It is not a failure, it is a non-result. Only FAIL is evidence about the product; UNVERIFIED
# is evidence about the kit and is never charged against the build.


def test_a_missing_path_in_the_check_is_unverified_not_a_failure(tmp_path):
    result = _run_one("open('/nonexistent/dir/config.json').read()", tmp_path)
    assert result.outcome == acceptance.OUTCOME_UNVERIFIED
    assert result.unverified
    assert result.error is not None
    assert result.error.startswith(acceptance.UNVERIFIED_FAILURE_PREFIX)
    assert "FileNotFoundError" in result.error


def test_a_missing_path_inside_the_code_under_test_stays_a_failure(tmp_path):
    (tmp_path / "built_module.py").write_text(
        "def load():\n    return open('/nonexistent/dir/config.json').read()\n", encoding="utf-8"
    )
    result = _run_one("from built_module import load\nassert load()", tmp_path)
    # The refusal came from the built code's own frame. That is a product defect.
    assert result.outcome == acceptance.OUTCOME_FAIL
    assert result.error is None


def test_a_declared_package_absent_at_run_time_is_unverified(tmp_path):
    check = acceptance.ProgrammaticAcceptance(
        check_id="declared-tool",
        source="SPEC.md",
        intent="uses a declared dependency",
        code="import definitely_not_installed_pkg\nassert definitely_not_installed_pkg",
        requirements=(
            acceptance.AcceptanceRequirement(
                "python-package", "definitely-not-installed-pkg", "test"
            ),
        ),
    )
    result = acceptance.run_programmatic_acceptance(
        (check,), build_dir=tmp_path, target_dir=tmp_path, blueprint_dir=tmp_path
    )[0]
    assert result.outcome == acceptance.OUTCOME_UNVERIFIED
    assert "declared python-package" in (result.error or "")


def test_an_undeclared_missing_module_stays_the_expected_red_baseline(tmp_path):
    result = _run_one("import definitely_not_installed_pkg", tmp_path)
    assert result.outcome == acceptance.OUTCOME_FAIL
    assert result.error is None


def test_a_malformed_check_is_unverified_rather_than_charged_to_the_build(tmp_path):
    result = _run_one("assert result.returncode == 0", tmp_path)
    assert result.outcome == acceptance.OUTCOME_UNVERIFIED


def test_an_ordinary_assertion_failure_is_a_failed_check(tmp_path):
    result = _run_one("value = 1\nassert value == 2", tmp_path)
    assert result.outcome == acceptance.OUTCOME_FAIL


def test_a_passing_check_is_a_pass(tmp_path):
    assert _run_one("assert 1 == 1", tmp_path).outcome == acceptance.OUTCOME_PASS


def test_the_tally_does_not_infer_defect_ownership_from_outcomes(tmp_path):
    results = (
        _run_one("assert 1 == 1", tmp_path),
        _run_one("value = 1\nassert value == 2", tmp_path),
        _run_one("open('/nonexistent/dir/config.json').read()", tmp_path),
    )
    tally = acceptance.tally_outcomes(results)
    assert (tally.passed, tally.failed, tally.unverified) == (1, 1, 1)
    assert tally.defect_ownership_undetermined == 2
    assert tally.to_dict()["defect_ownership_undetermined"] == 2
    assert "product_defects" not in tally.to_dict()
    assert "harness_defects" not in tally.to_dict()
    assert tally.to_dict()["total"] == 3


# --- Flagging doubtful criteria ----------------------------------------------
#
# Static analysis of an assertion is authoring guidance, never a gate. The analyzers are an
# unbounded blacklist grown one observed failure at a time, each with its own false-positive
# rate against legitimate snippets, and two were retracted after they began failing fixtures
# that had passed for weeks. Nothing is removed and nothing is excluded from grading: a
# criterion that truly cannot exercise the code reports UNVERIFIED at run time instead.

_TWO_CRITERIA_SPEC = """# FEATURE: Scoped Verification

## Programmatic Acceptance

### scoped-pattern
The verification command supports section selection.

```python
import subprocess

result = subprocess.run(["bash", "full_test.sh"], capture_output=True, text=True)
print(result.stdout)
assert result.returncode == 0
```

### scoped-number
The supplied harness supports example selection.

```python
import subprocess

result = subprocess.run(
    ["PYTHONPATH=sources", "python3", "spec_tests.py", "--number", "1"],
    shell=True,
    capture_output=True,
    text=True,
)
print(result.stdout)
assert "1 passed" in result.stdout
```

## User Acceptance

- None.
"""


# --- The staged-harness environment contract ---------------------------------
#
# Every criterion below is the shape a real plan emitted against the TOML conformance
# harness. Each cost a full build pass — and in three cases a whole UAT run — before it was
# caught here.

_STAGED_HARNESS = """#!/bin/sh
set -u

if [ -z "${DECODER:-}" ]; then
    echo "error: DECODER is not set; give the command that runs your decoder." >&2
    exit 2
fi

exec toml-test -decoder "${DECODER}" "$@"
"""

_STAGED_CALL_SPEC = """# FEATURE: Keys

## Programmatic Acceptance

### key-conformance
The implementation passes the key conformance slice.

```python
import subprocess

result = subprocess.run(
    ["sh", "sources/run_conformance.sh", "-run", "valid/key*"],
    capture_output=True,
    text=True,
)
print(result.stdout)
assert result.returncode == 0
```

## User Acceptance

- None.
"""


def _staged_sources(tmp_path):
    sources = tmp_path / "sources"
    sources.mkdir()
    (sources / "run_conformance.sh").write_text(_STAGED_HARNESS, encoding="utf-8")
    return sources


# --- Flagging at grading time ------------------------------------------------


# --- Delimited acceptance blocks -------------------------------------------------------
#
# The delimited container exists because every boundary in the Markdown form was inferred, and an
# inferred boundary collides with ordinary proof content. A markup-processing target embeds
# fences, ``##`` lines, and ``Requires:``-shaped strings in its proofs as a matter of course.

_FENCE_BEARING_AC = '''\
# Feature

## Programmatic Acceptance

=== AC fenced-code-roundtrip ===
Intent: The parser renders a fenced code block.
Suite: scoped
Requires: executable=python3; scope=test
Sea Trials: st-001

import subprocess

sample = """
```
print("hi")
```
"""
## not a heading
### also not a heading
result = subprocess.run(["./parser"], input=sample, capture_output=True, text=True)
assert result.returncode == 0
=== END AC fenced-code-roundtrip ===

=== AC second-check ===
Intent: A second criterion that must survive the first.

result: int = 5
assert result == 5
=== END AC second-check ===
'''


def test_a_proof_body_containing_a_markdown_fence_parses_whole():
    """The defect this format replaces: a nested fence truncated the proof and ate its successor."""
    checks = acceptance.parse_programmatic_acceptance_text(_FENCE_BEARING_AC, source="FEATURE-X.md")

    assert [check.check_id for check in checks] == ["fenced-code-roundtrip", "second-check"]
    first = checks[0]
    assert "```" in first.code
    assert first.code.splitlines()[-1] == "assert result.returncode == 0"
    # Both bodies are real Python, which the truncated form never was.
    for check in checks:
        compile(check.code, "<ac>", "exec")


def test_markdown_structure_inside_a_proof_body_is_inert():
    checks = acceptance.parse_programmatic_acceptance_text(_FENCE_BEARING_AC, source="FEATURE-X.md")

    assert "## not a heading" in checks[0].code
    assert "### also not a heading" in checks[0].code


def test_block_declarations_are_read_and_do_not_leak_into_the_proof():
    checks = acceptance.parse_programmatic_acceptance_text(_FENCE_BEARING_AC, source="FEATURE-X.md")
    first, second = checks

    assert first.intent == "The parser renders a fenced code block."
    assert first.full_suite is True
    assert first.sea_trials == ("st-001",)
    assert first.requirements == (AcceptanceRequirement("executable", "python3", "test"),)
    assert not first.code.startswith("Intent:")
    # An annotated assignment on the first code line is code, not a declaration.
    assert second.code.startswith("result: int = 5")
    assert second.requirements == ()


@pytest.mark.parametrize(
    ("label", "text"),
    [
        ("unterminated", "=== AC a ===\nassert 1\n"),
        ("mismatched end id", "=== AC a ===\nassert 1\n=== END AC b ===\n"),
        (
            "duplicate id",
            "=== AC a ===\nassert 1\n=== END AC a ===\n=== AC a ===\nassert 2\n=== END AC a ===\n",
        ),
        ("stray end", "=== END AC a ===\n"),
        ("nested open", "=== AC a ===\nassert 1\n=== AC b ===\nassert 2\n=== END AC b ===\n"),
    ],
)
def test_a_malformed_block_is_a_hard_error_never_a_silent_truncation(label, text):
    with pytest.raises(ValueError):
        acceptance.parse_programmatic_acceptance_text(text, source="FEATURE-X.md")


def test_legacy_markdown_blueprints_still_parse():
    """Blueprints authored before the delimited format keep working."""
    checks = acceptance.parse_programmatic_acceptance_text(
        _TWO_CRITERIA_SPEC, source="FEATURE-X.md"
    )

    assert [check.check_id for check in checks] == ["scoped-pattern", "scoped-number"]


# --- The compile gate ------------------------------------------------------------------


def test_a_criterion_that_does_not_compile_is_reported_as_malformed():
    """Left ungated this is absorbed: SyntaxError in the snippet's own frame settles UNVERIFIED
    and costs the story nothing, so the criterion stops gating and the story closes green."""
    checks = acceptance.parse_programmatic_acceptance_text(
        "## Programmatic Acceptance\n\n"
        "=== AC truncated ===\n"
        "Intent: Truncated.\n\n"
        'sample = """\n'
        "=== END AC truncated ===\n",
        source="FEATURE-X.md",
    )
    flagged = acceptance.malformed_criteria(checks)

    assert [entry.check_id for entry in flagged] == ["truncated"]
    assert "not valid Python" in flagged[0].reason


def test_a_criterion_that_compiles_is_not_flagged():
    """The gate asks only whether the text is Python — never whether the assertion can pass."""
    checks = acceptance.parse_programmatic_acceptance_text(
        "## Programmatic Acceptance\n\n"
        "=== AC ok ===\n"
        "Intent: Fine.\n\n"
        "assert 1 == 2\n"
        "=== END AC ok ===\n",
        source="FEATURE-X.md",
    )

    assert acceptance.malformed_criteria(checks) == ()
    assert acceptance.syntax_defect("assert 1 == 2") is None


def test_a_bare_backslash_escape_is_reported_but_never_gated(capsys):
    """CPython preserves the bytes, so the criterion runs and proves what it claims. It is still
    not the escape the author wrote, and the warning must reach the operator by name rather than
    as an unattributable `<acceptance>:1: SyntaxWarning` on stderr."""
    code = "program = '\"value=\\(.)\"'"

    defects = acceptance.escape_defects(code)

    assert len(defects) == 1
    assert "invalid escape sequence" in defects[0]
    assert defects[0].startswith("line 1:")
    assert acceptance.syntax_defect(code) is None
    assert capsys.readouterr().err == ""


def test_compiling_a_criterion_never_prints_a_warning(capsys):
    code = "import re\n\npattern = '\\d+'\nassert re.match(pattern, '7')"

    acceptance.syntax_defect(code)
    acceptance.unresolved_globals(code)
    acceptance.retyped_expectations(code)

    assert capsys.readouterr().err == ""


def test_a_correctly_escaped_criterion_has_no_escape_defect():
    assert acceptance.escape_defects("program = r'\"value=\\(.)\"'") == ()
    assert acceptance.escape_defects("program = '\"value=\\\\(.)\"'") == ()


def test_escape_defects_are_silent_about_code_that_does_not_compile():
    """Not compiling is a separate, already-reported fact."""
    assert acceptance.escape_defects('sample = """') == ()


def test_regex_defects_catches_an_uncompilable_pattern_bound_to_a_name():
    """The real case: a raw string escapes the backslash, not the bracket after it."""
    code = "import re\nSELECT = r'^(\\\\.|\\\\[|\\\\{|def)'\nre.compile(SELECT)\n"

    defects = acceptance.regex_defects(code)

    assert len(defects) == 1
    assert "does not compile" in defects[0]
    assert defects[0].startswith("line 3:")


def test_regex_defects_catches_a_pattern_literal_passed_directly():
    code = "import re\nre.match('[unterminated', 'x')\n"

    defects = acceptance.regex_defects(code)

    assert len(defects) == 1
    assert "line 2:" in defects[0]


def test_regex_defects_is_silent_about_a_valid_pattern():
    code = "import re\nSELECT = r'^(\\.|\\[|\\{|def)'\nre.compile(SELECT)\n"

    assert acceptance.regex_defects(code) == ()


def test_regex_defects_ignores_a_pattern_it_cannot_resolve_statically():
    """A runtime-assembled pattern is left to fail at build time, on its own evidence."""
    code = "import re\ndef f(p):\n    return re.compile(p)\n"

    assert acceptance.regex_defects(code) == ()


def test_regex_defects_is_silent_about_code_that_does_not_compile():
    assert acceptance.regex_defects("sample = (") == ()


# --- Selection probes: a staged-runner selector must prove it selects something -------------


def _write_probe_runner(tmp_path: Path) -> None:
    (tmp_path / "run_probe.py").write_text(
        "import argparse\n\n"
        "CASES = ['alpha', 'beta', 'gamma']\n\n"
        "parser = argparse.ArgumentParser()\n"
        "parser.add_argument('--select')\n"
        "parser.add_argument('--list', action='store_true')\n"
        "args = parser.parse_args()\n"
        "selected = [c for c in CASES if args.select in c] if args.select else CASES\n"
        "if args.list:\n"
        "    for case in selected:\n"
        "        print(case)\n",
        encoding="utf-8",
    )


def _selector_code(select: str) -> str:
    return (
        "import subprocess\nimport sys\n\n"
        "result = subprocess.run(\n"
        f'    [sys.executable, "run_probe.py", "--select", "{select}"],\n'
        "    capture_output=True, text=True,\n"
        ")\n"
        "assert result.returncode == 0\n"
    )


def test_selector_recognition_finds_the_literal_option_and_value(tmp_path):
    _write_probe_runner(tmp_path)

    recognized = acceptance.selector_recognition(_selector_code("alpha"), tmp_path)

    assert recognized is not None
    runner, option, value, _lineno = recognized
    assert runner == "run_probe.py"
    assert option == "--select"
    assert value == "alpha"


def test_selection_probe_reason_is_none_without_a_recognized_selector(tmp_path):
    check = ProgrammaticAcceptance(check_id="x", source="F.md", intent="i", code="assert True")

    assert acceptance.selection_probe_reason(check, blueprint_dir=tmp_path) is None


def test_selection_probe_reason_flags_a_missing_probe(tmp_path):
    _write_probe_runner(tmp_path)
    check = ProgrammaticAcceptance(
        check_id="x", source="F.md", intent="i", code=_selector_code("alpha")
    )

    kind, _reason = acceptance.selection_probe_reason(check, blueprint_dir=tmp_path)

    assert kind == "missing-selection-probe"


def test_selection_probe_reason_rejects_a_probe_with_shell_metacharacters(tmp_path, monkeypatch):
    """Rejected statically, before a probe is ever executed."""
    _write_probe_runner(tmp_path)
    monkeypatch.setattr(
        subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not run"))
    )
    check = ProgrammaticAcceptance(
        check_id="x",
        source="F.md",
        intent="i",
        code=_selector_code("alpha"),
        probe="--list; rm -rf /",
        probe_count="lines",
    )

    kind, _reason = acceptance.selection_probe_reason(check, blueprint_dir=tmp_path)

    assert kind == "invalid-selection-probe"


def test_selection_probe_reason_rejects_an_unknown_count_mode(tmp_path, monkeypatch):
    _write_probe_runner(tmp_path)
    monkeypatch.setattr(
        subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not run"))
    )
    check = ProgrammaticAcceptance(
        check_id="x",
        source="F.md",
        intent="i",
        code=_selector_code("alpha"),
        probe="--list",
        probe_count="tally",
    )

    kind, _reason = acceptance.selection_probe_reason(check, blueprint_dir=tmp_path)

    assert kind == "invalid-selection-probe"


def test_selection_probe_reason_reports_a_nonzero_probe_exit_as_probe_failed(tmp_path):
    """A probe that cannot run is never read as proof of zero selected cases."""
    _write_probe_runner(tmp_path)
    check = ProgrammaticAcceptance(
        check_id="x",
        source="F.md",
        intent="i",
        code=_selector_code("alpha"),
        probe="--not-a-real-flag",
        probe_count="lines",
    )

    kind, _reason = acceptance.selection_probe_reason(check, blueprint_dir=tmp_path)

    assert kind == "probe-failed"


def test_selection_probe_reason_reports_a_zero_count_as_empty_selection(tmp_path):
    _write_probe_runner(tmp_path)
    check = ProgrammaticAcceptance(
        check_id="x",
        source="F.md",
        intent="i",
        code=_selector_code("zzz"),
        probe="--list",
        probe_count="lines",
    )

    kind, _reason = acceptance.selection_probe_reason(check, blueprint_dir=tmp_path)

    assert kind == "empty-selection"


def test_selection_probe_reason_is_none_for_a_nonzero_count(tmp_path):
    _write_probe_runner(tmp_path)
    check = ProgrammaticAcceptance(
        check_id="x",
        source="F.md",
        intent="i",
        code=_selector_code("alpha"),
        probe="--list",
        probe_count="lines",
    )

    assert acceptance.selection_probe_reason(check, blueprint_dir=tmp_path) is None


def test_dynamic_selector_advisory_is_none_for_a_literal_selector(tmp_path):
    _write_probe_runner(tmp_path)
    check = ProgrammaticAcceptance(
        check_id="x", source="F.md", intent="i", code=_selector_code("alpha")
    )

    assert acceptance.dynamic_selector_advisory(check, blueprint_dir=tmp_path) is None


def test_dynamic_selector_advisory_flags_a_runtime_built_selector(tmp_path):
    """Drydock cannot statically resolve this selector, so it cannot construct a probe for it."""
    _write_probe_runner(tmp_path)
    code = (
        "import os\nimport subprocess\nimport sys\n\n"
        "pattern = os.environ.get('SELECT', 'alpha')\n"
        "result = subprocess.run(\n"
        '    [sys.executable, "run_probe.py", "--select", pattern],\n'
        "    capture_output=True, text=True,\n"
        ")\n"
        "assert result.returncode == 0\n"
    )
    check = ProgrammaticAcceptance(check_id="x", source="F.md", intent="i", code=code)

    reason = acceptance.dynamic_selector_advisory(check, blueprint_dir=tmp_path)

    assert reason is not None
    assert "cannot statically resolve" in reason


def test_a_selection_probe_never_executes_through_a_shell():
    assert "shell=True" not in inspect.getsource(acceptance)


# --- Authoring defects: rejected where they are written ---------------------------------
#
# A criterion that no implementation can execute is a defect in the criterion. Caught at plan
# time it costs one validation pass; left to the build it costs a whole repair budget before the
# loop concludes what was knowable before any code existed.


def _criterion(code: str, *, encoding: str = "") -> acceptance.ProgrammaticAcceptance:
    declaration = f"Encoding: {encoding}\n" if encoding else ""
    text = f"=== AC example ===\nIntent: Example.\n{declaration}\n{code}\n=== END AC example ===\n"
    return acceptance.parse_programmatic_acceptance_text(text, source="FEATURE-Example.md")[0]


# ── R1: the oracle whitelist ──────────────────────────────────────────────────
# A criterion binds only when its expected value is one the author could not have got wrong.
# The failure this rule exists for is a real one: a criterion supplied a TOML literal string
# with doubled backslashes, re-typed the expectation with single ones, and failed a correct
# decoder six figures of tokens into a build.


def test_a_retyped_expectation_does_not_bind():
    """The exact criterion that sank Toml run 20260813.084830."""
    check = _criterion(
        "import json, subprocess\n"
        "source = 'raw = \\'C:\\\\\\\\Users\\\\\\\\nodejs\\'\\n'\n"
        "result = subprocess.run(['./toml-decoder'], input=source,"
        " capture_output=True, text=True)\n"
        "decoded = json.loads(result.stdout)\n"
        'assert decoded["raw"]["value"] == r"C:\\Users\\nodejs"\n'
    )

    assert check.retyped_expectations == ("C:\\Users\\nodejs",)
    assert not check.binding


def test_binding_the_value_to_a_name_makes_the_same_claim_bind():
    """Round trip: one escaping decision instead of two, so it cannot disagree with itself."""
    check = _criterion(
        "import json, subprocess\n"
        'raw = "C:\\\\Users\\\\nodejs"\n'
        "source = f\"raw = '{raw}'\\n\"\n"
        "result = subprocess.run(['./toml-decoder'], input=source,"
        " capture_output=True, text=True)\n"
        "decoded = json.loads(result.stdout)\n"
        'assert decoded["raw"]["value"] == raw\n'
    )

    assert check.retyped_expectations == ()
    assert check.binding


def test_a_status_oracle_binds():
    check = _criterion(
        "import subprocess\n"
        "result = subprocess.run(['./program'], capture_output=True, text=True)\n"
        "assert result.returncode == 0\n"
    )

    assert check.binding


def test_a_contract_token_binds():
    """`"string"` is read off a declared interface; there is nothing in it to mis-escape."""
    check = _criterion(
        "import json, subprocess\n"
        "result = subprocess.run(['./toml-decoder'], input='a = 1\\n',"
        " capture_output=True, text=True)\n"
        "decoded = json.loads(result.stdout)\n"
        'assert decoded["a"]["type"] == "integer"\n'
    )

    assert check.binding


def test_structural_claims_bind():
    """Membership, identity, and absence carry no re-typed bytes."""
    check = _criterion(
        "import json, subprocess\n"
        "result = subprocess.run(['./program'], capture_output=True, text=True)\n"
        "decoded = json.loads(result.stdout)\n"
        'assert "title" in decoded\n'
        'assert decoded.get("deleted") is None\n'
    )

    assert check.binding


def test_a_reconstructed_path_does_not_bind():
    """The exact criterion that stalled jq run 20260822.044627's block-4 repair loop."""
    check = _criterion(
        "from pathlib import Path\nimport sys\n\n"
        'sources = Path("sources")\n'
        "sys.path.insert(0, str(sources))\n"
        "import run_conformance\n"
        'assert run_conformance.CORPUS == sources / "jq.test"\n'
    )

    assert check.retyped_expectations == ("sources / 'jq.test'",)
    assert not check.binding


def test_resolving_both_sides_before_comparing_binds():
    """Normalizing instead of reconstructing removes the ambiguity, so the claim binds."""
    check = _criterion(
        "from pathlib import Path\nimport sys\n\n"
        'sources = Path("sources")\n'
        "sys.path.insert(0, str(sources))\n"
        "import run_conformance\n"
        'assert run_conformance.CORPUS == (sources / "jq.test").resolve()\n'
    )

    assert check.retyped_expectations == ()
    assert check.binding


def test_a_suite_bound_criterion_is_recognised():
    check = _criterion(
        "import os, subprocess\n"
        "result = subprocess.run(['sh', 'sources/run_conformance.sh', '-run', 'valid/*'],"
        " env={**os.environ, 'DECODER': './toml-decoder'}, capture_output=True, text=True)\n"
        "assert result.returncode == 0\n"
    )

    assert check.suite_bound
    assert check.binding


def test_an_echoed_input_literal_binds():
    """Asserting the bytes that went in came back out is the round trip, spelled once."""
    check = _criterion(
        "import subprocess\n"
        "result = subprocess.run(['./program'], input='line one\\n',"
        " capture_output=True, text=True)\n"
        "assert result.stdout == 'line one\\n'\n"
    )

    assert check.binding


def test_a_plain_transform_expectation_binds():
    """A renderer's deterministic known answer is the point of the criterion (2026-10-21)."""
    check = _criterion(
        "import subprocess\n"
        "result = subprocess.run(['./cmark'], input='# Hello\\n',"
        " capture_output=True, text=True)\n"
        "assert result.stdout == '<h1>Hello</h1>\\n'\n"
    )

    assert check.binding


def test_a_backslash_transform_expectation_does_not_bind():
    """A backslash depends on how many layers escaped it, so it is reported, not charged."""
    check = _criterion(
        "import subprocess\n"
        "result = subprocess.run(['./cmark'], input='C:\\\\x\\n',"
        " capture_output=True, text=True)\n"
        "assert result.stdout == '<p>C:\\\\\\\\x</p>\\n'\n"
    )

    assert not check.binding
    assert check.retyped_expectations == ("<p>C:\\\\x</p>\n",)


def test_an_unparseable_criterion_reports_no_oracle_finding():
    """The compile gate owns unparseable code; two reports of one fault help nobody."""
    assert _criterion("assert render( ==").retyped_expectations == ()


# --- Deep-frame attribution -------------------------------------------------
#
# The deepest traceback frame is not always the frame that is wrong. A criterion that hands
# ``subprocess.run`` an ``int`` in its argv dies several stdlib frames below itself, without
# the built code running at all. Observed in the CommonMark UAT of 2026-08-15, where such a
# criterion consumed the whole repair budget and closed its block failed.


def test_a_check_that_dies_in_the_stdlib_without_touching_the_build_is_malformed(tmp_path):
    result = _run_one(
        "import subprocess, sys\n"
        "subprocess.run([sys.executable, '-c', 'pass', '--number', 999999])\n",
        tmp_path,
    )
    assert not result.passed
    assert result.skipped, "a criterion that never reached the build must not be charged to it"
    assert result.error is not None
    assert result.error.startswith(acceptance.MALFORMED_FAILURE_PREFIX)
    assert "TypeError" in result.error


def test_a_stdlib_failure_raised_through_built_code_stays_a_genuine_red(tmp_path):
    """One frame inside the built tree is enough: the product ran, so the build owns it."""
    (tmp_path / "built_module.py").write_text(
        "import subprocess, sys\n\n\ndef run():\n"
        "    return subprocess.run([sys.executable, '-c', 'pass', 7])\n",
        encoding="utf-8",
    )
    result = _run_one("from built_module import run\nassert run().returncode == 0", tmp_path)
    assert not result.passed
    assert not result.skipped
    assert "TypeError" in result.stderr
    assert result.error is None


def test_a_missing_deliverable_read_deep_in_the_stdlib_stays_the_red_baseline(tmp_path):
    """The expected pre-build red: the check reads a file the build has not written yet.

    ``Path.read_text`` raises ``FileNotFoundError`` inside ``pathlib``, so the traceback has the
    same shape as a malformed check. It is the opposite verdict, and classifying it would erase
    every red baseline the build drives green.
    """
    result = _run_one(
        "from pathlib import Path\nassert 'built' in Path('deliverable.txt').read_text()",
        tmp_path,
    )
    assert not result.passed
    assert not result.skipped
    assert result.error is None


# --- Failure detail ---------------------------------------------------------
#
# A bare exception name is not a diagnosis. ``assert result.returncode == 0`` ends its traceback
# with the word ``AssertionError``, which names no defect and reads as an internal Drydock fault.


def test_the_failure_summary_recovers_the_assertion_that_failed():
    stderr = (
        'Traceback (most recent call last):\n  File "c.py", line 9, in <module>\n'
        "    assert result.returncode == 0\nAssertionError\n"
    )
    assert acceptance.assertion_summary(stderr) == "assert result.returncode == 0 → AssertionError"


def test_a_bare_exception_is_never_reported_as_the_whole_diagnosis():
    summary = acceptance.assertion_summary("AssertionError\n")
    assert summary != "AssertionError"
    assert "AssertionError" in summary
    assert "not met" in summary


def test_the_failure_detail_carries_what_the_check_itself_observed():
    lines = acceptance.failure_detail(
        stderr='  File "c.py", line 9, in <module>\n    assert ok\nAssertionError\n',
        stdout="10 passed, 1 failed, 0 errored\nExample 7 (lines 427-436) Tabs\n",
        return_code=1,
    )
    block = "\n".join(lines)
    assert "assertion: assert ok → AssertionError" in block
    assert "process exit code: 1" in block
    assert "10 passed, 1 failed" in block


def test_the_failure_detail_quotes_the_stderr_of_a_check_that_printed_nothing():
    # A boundary check asserts without printing first, so ``observed output`` is empty and the
    # traceback on stderr is the only account of how the verdict was reached.
    lines = acceptance.failure_detail(
        stderr=(
            "Traceback (most recent call last):\n"
            '  File "decoder-no-arguments.py", line 12, in <module>\n'
            "    assert result.returncode != 0\nAssertionError\n"
        ),
        stdout="",
        return_code=1,
    )
    block = "\n".join(lines)
    assert "raised at: decoder-no-arguments.py:12" in block
    assert "check stderr:" in block
    assert "Traceback (most recent call last):" in block
    assert "assert result.returncode != 0" in block


def test_the_failure_detail_bounds_the_stderr_it_quotes():
    lines = acceptance.failure_detail(
        stderr="\n".join(f"frame {index}" for index in range(200)),
        stdout="",
        return_code=1,
    )
    quoted = [line for line in lines if line.strip().startswith("frame ")]
    assert len(quoted) == acceptance.DIAGNOSTIC_OUTPUT_LINES
    assert quoted[-1].strip() == "frame 199"


def test_the_failure_detail_full_flag_quotes_every_stderr_line():
    lines = acceptance.failure_detail(
        stderr="\n".join(f"frame {index}" for index in range(200)),
        stdout="",
        return_code=1,
        full=True,
    )
    quoted = [line for line in lines if line.strip().startswith("frame ")]
    assert len(quoted) == 200
    assert not any("omitted" in line for line in lines)


def test_the_assertion_location_is_the_deepest_traceback_frame():
    stderr = (
        "Traceback (most recent call last):\n"
        '  File "/tmp/ac/check.py", line 4, in <module>\n    helper()\n'
        '  File "/tmp/ac/check.py", line 2, in helper\n    assert False\nAssertionError\n'
    )
    assert acceptance.assertion_location(stderr) == "check.py:2"
    assert acceptance.assertion_location("no traceback here") == ""


def test_the_failure_detail_quotes_the_criterion_code_and_marks_the_failing_line():
    code = "import subprocess\nresult = subprocess.run(['toml'])\n\nassert result.returncode != 0\n"
    lines = acceptance.failure_detail(
        stderr=(
            "Traceback (most recent call last):\n"
            '  File "decoder-no-arguments.py", line 4, in <module>\n'
            "    assert result.returncode != 0\nAssertionError\n"
        ),
        stdout="",
        return_code=1,
        code=code,
    )
    block = "\n".join(lines)
    assert "criterion code:" in block
    assert "1 | import subprocess" in block
    assert "> 4 | assert result.returncode != 0" in block


def test_the_code_excerpt_windows_a_long_criterion_around_the_failing_line():
    code = "\n".join(f"step_{index}()" for index in range(200))
    excerpt = acceptance.code_excerpt(code, focus_line=100)
    quoted = [line for line in excerpt if "|" in line]
    assert len(quoted) == 2 * acceptance.CODE_CONTEXT_LINES + 1
    assert any(line.startswith(">") and "step_99()" in line for line in quoted)
    assert excerpt[0].strip().startswith("...")
    assert excerpt[-1].strip().startswith("...")


def test_the_code_excerpt_is_empty_when_there_is_no_code():
    assert acceptance.code_excerpt("") == []
    assert acceptance.code_excerpt("\n\n") == []


def test_the_failure_detail_bounds_the_output_it_quotes():
    lines = acceptance.failure_detail(
        stderr="AssertionError: nope\n",
        stdout="\n".join(f"line {index}" for index in range(200)),
        return_code=1,
    )
    quoted = [line for line in lines if line.strip().startswith("line ")]
    assert len(quoted) == acceptance.OBSERVED_OUTPUT_LINES
    assert quoted[-1].strip() == "line 199"
    assert any("omitted" in line and "--full" in line for line in lines)


_UNREADABLE_SPEC = (
    "# FEATURE: Example\n\n## Programmatic Acceptance\n\n"
    "=== AC example-first ===\nIntent: First.\n\nassert 1 == 1\n"
)


def test_an_unreadable_container_yields_no_criteria_and_one_reported_defect():
    """Dropping the criteria is the cheap outcome; dropping them silently is not.

    An unreported gap is indistinguishable from a specification that never carried acceptance,
    which is how a broken container survives to a release.
    """
    defects: list[str] = []

    checks = acceptance.acceptance_checks_from_text(
        _UNREADABLE_SPEC, source="FEATURE-Example.md", defects=defects
    )

    assert checks == ()
    assert len(defects) == 1
    assert defects[0].startswith("FEATURE-Example.md: acceptance criteria could not be read")
    assert "acceptance block is never closed" in defects[0]
    assert "Repair the Blueprint specification." in defects[0]


def test_a_readable_container_reports_nothing_and_reads_as_before():
    text = (
        "# FEATURE: Example\n\n## Programmatic Acceptance\n\n"
        "=== AC example-first ===\nIntent: First.\n\nassert 1 == 1\n=== END AC example-first ===\n"
    )
    defects: list[str] = []

    checks = acceptance.acceptance_checks_from_text(
        text, source="FEATURE-Example.md", defects=defects
    )

    assert [check.check_id for check in checks] == ["example-first"]
    assert defects == []


def test_the_file_reader_names_the_file_it_could_not_read(tmp_path):
    path = tmp_path / "FEATURE-Example.md"
    path.write_text(_UNREADABLE_SPEC, encoding="utf-8")
    defects: list[str] = []

    assert acceptance.acceptance_checks_from_file(path, defects=defects) == ()
    assert defects[0].startswith("FEATURE-Example.md: acceptance criteria could not be read")


def test_a_step_keeps_the_criteria_of_its_readable_specs(tmp_path):
    """One unreadable file costs its own criteria and nothing else's."""
    from drydock.build_plan import parse_build_plan

    blueprint = tmp_path / "blueprint"
    blueprint.mkdir()
    (blueprint / "FEATURE-Broken.md").write_text(_UNREADABLE_SPEC, encoding="utf-8")
    (blueprint / "FEATURE-Good.md").write_text(
        "# FEATURE: Good\n\n## Programmatic Acceptance\n\n"
        "=== AC good-first ===\nIntent: First.\n\nassert 1 == 1\n=== END AC good-first ===\n",
        encoding="utf-8",
    )
    manifest = tmp_path / "MANIFEST.md"
    manifest.write_text(
        "# MANIFEST: Demo\nstate: draft\n\n"
        "## story 1: Both\nid: both\nimplements: FEATURE-Broken.md, FEATURE-Good.md\n"
        "state: pending\n",
        encoding="utf-8",
    )
    block = parse_build_plan(manifest).by_id()["both"]
    defects: list[str] = []

    checks = acceptance.programmatic_acceptance_for_step(block, blueprint, defects=defects)

    assert [check.check_id for check in checks] == ["good-first"]
    assert len(defects) == 1
    assert defects[0].startswith("FEATURE-Broken.md")


def test_a_fused_boundary_under_a_possessive_intent_is_split():
    """Marina_Luna SCREEN-SETUP-WORKSPACE.md. The cut check tokenized the ``Intent:`` prose, and
    the apostrophe in ``screen's`` read as an unterminated string, so the repair was refused."""
    from drydock.acceptance import (
        parse_programmatic_acceptance_text,
        split_fused_acceptance_boundary,
    )

    text = (
        "=== AC route ===\nIntent: Reachable.\nassert True\n=== END AC route ===\n\n"
        "=== AC api ===\nIntent: The screen's inventory is reachable.\nassert 1\n"
        "=== END AC empty ===\nIntent: Empty state.\nassert 2\n=== END AC empty ===\n"
    )

    repaired, messages = split_fused_acceptance_boundary(text)

    assert len(messages) == 1
    ids = [check.check_id for check in parse_programmatic_acceptance_text(repaired, source="S")]
    assert ids == ["route", "api", "empty"]


def test_a_fused_chain_closed_by_an_idless_end_marker_is_split():
    """Five Marina_Luna Screens: a chain of wrong closers, the last criterion closed by a bare
    ``=== END AC``. The bare marker closes whatever is open; without that the whole chain's
    repair was discarded because the final block never closed."""
    from drydock.acceptance import (
        parse_programmatic_acceptance_text,
        split_fused_acceptance_boundary,
    )

    text = (
        "=== AC page ===\nIntent: Reachable.\nassert True\n"
        "=== END AC list ===\nIntent: Lists.\nassert 1\n"
        "=== END AC write ===\nIntent: Writes.\nassert 2\n"
        "=== END AC\n\n## User Acceptance\n\n- A user's view.\n"
    )

    repaired, messages = split_fused_acceptance_boundary(text)

    assert len(messages) == 3
    ids = [check.check_id for check in parse_programmatic_acceptance_text(repaired, source="S")]
    assert ids == ["page", "list", "write"]
    assert repaired.endswith("=== END AC write ===\n\n## User Acceptance\n\n- A user's view.\n")


def test_blueprint_read_defects_finds_every_path_taking_call(tmp_path):
    """``open``, ``pathlib.Path`` and ``os.path.exists`` all name a path in the same position."""
    from drydock.acceptance import blueprint_read_defects

    blueprint = tmp_path / "blueprint"
    blueprint.mkdir()
    (blueprint / "ARCHITECTURE.md").write_text("FastAPI\n", encoding="utf-8")

    for code in (
        'open("ARCHITECTURE.md").read()',
        'import pathlib\npathlib.Path("ARCHITECTURE.md").read_text()',
        'import os\nassert os.path.exists("ARCHITECTURE.md")',
        'import pathlib\npathlib.Path("./ARCHITECTURE.md").read_text()',
        'import pathlib\npathlib.Path("blueprint/ARCHITECTURE.md").read_text()',
        'import pathlib\nSPEC = "ARCHITECTURE.md"\npathlib.Path(SPEC).read_text()',
    ):
        assert blueprint_read_defects(code, blueprint), code


def test_blueprint_read_defects_ignores_paths_the_build_directory_holds(tmp_path):
    from drydock.acceptance import blueprint_read_defects

    blueprint = tmp_path / "blueprint"
    (blueprint / "sources").mkdir(parents=True)
    (blueprint / "ARCHITECTURE.md").write_text("FastAPI\n", encoding="utf-8")
    (blueprint / "sources" / "kit.py").write_text("print('ok')\n", encoding="utf-8")

    for code in (
        'open("marina_app/storage.py").read()',
        'import pathlib\npathlib.Path("sources/kit.py").read_text()',
        'import pathlib\npathlib.Path("/etc/ARCHITECTURE.md").read_text()',
        'assert "ARCHITECTURE.md" in ["ARCHITECTURE.md"]',
        "import pathlib\npathlib.Path(name).read_text()",
    ):
        assert blueprint_read_defects(code, blueprint) == (), code


def test_blueprint_read_defects_tolerates_unparseable_code(tmp_path):
    """Syntax is reported by its own check; this one stays silent rather than naming it twice."""
    from drydock.acceptance import blueprint_read_defects

    blueprint = tmp_path / "blueprint"
    blueprint.mkdir()
    assert blueprint_read_defects("def (:", blueprint) == ()


_JSON_CORPUS_RUNNER = """import argparse
import json
import re

parser = argparse.ArgumentParser()
parser.add_argument('--program')
parser.add_argument('--spec', default='wrong-path.json')
parser.add_argument('-P', '--pattern')
parser.add_argument('--dump-tests', action='store_true')
args = parser.parse_args()
pattern = re.compile(args.pattern)
with open(args.spec) as stream:
    selected = [case for case in json.load(stream) if pattern.search(case['section'])]
if not args.dump_tests:
    raise RuntimeError('probe must not launch the product')
print(json.dumps(selected, indent=2))
"""


def _json_probe(tmp_path, *, pattern="ATX headings", mode="json", reordered=False):
    import json

    (tmp_path / "runner.py").write_text(_JSON_CORPUS_RUNNER)
    (tmp_path / "corpus.json").write_text(
        json.dumps([
            {"section": "ATX headings"},
            {"section": "Lists"},
        ])
    )
    args = ["--program", "./missing-product", "--spec", "corpus.json", "-P", pattern]
    if reordered:
        args = ["--spec=corpus.json", "-P", pattern, "--program", "./missing-product"]
    code = 'import subprocess\nimport sys\nr = subprocess.run([sys.executable, "runner.py", '
    code += ", ".join(repr(arg) for arg in args) + "])\nassert r.returncode == 0\n"
    return ProgrammaticAcceptance(
        check_id="scoped",
        source="FEATURE-Test.md",
        intent="Scoped corpus.",
        code=code,
        probe="--dump-tests",
        probe_count=mode,
    )


def test_probe_preserves_corpus_and_selects_real_filter_in_either_order(tmp_path):
    for reordered in (False, True):
        check = _json_probe(tmp_path, reordered=reordered)
        recognized = acceptance.selector_recognition(check.code, tmp_path)
        assert recognized[1:3] == ("-P", "ATX headings")
        assert acceptance.selection_probe_reason(check, blueprint_dir=tmp_path) is None


def test_json_probe_rejects_empty_section_even_when_other_sections_exist(tmp_path):
    check = _json_probe(tmp_path, pattern="absent")
    kind, reason = acceptance.selection_probe_reason(check, blueprint_dir=tmp_path)
    assert kind == "empty-selection"
    assert "0 cases" in reason


def test_selector_probe_does_not_write_bytecode_in_staged_sources(tmp_path):
    check = _json_probe(tmp_path)
    (tmp_path / "helper.py").write_text("value = 1\n")
    (tmp_path / "runner.py").write_text("import helper\n" + _JSON_CORPUS_RUNNER)

    assert acceptance.selection_probe_reason(check, blueprint_dir=tmp_path) is None
    assert not (tmp_path / "__pycache__").exists()


def test_json_cannot_masquerade_as_lines_or_summary(tmp_path):
    for mode in ("lines", "summary"):
        for pattern in ("ATX headings", "absent"):
            check = _json_probe(tmp_path, pattern=pattern, mode=mode)
            kind, _ = acceptance.selection_probe_reason(check, blueprint_dir=tmp_path)
            assert kind == "probe-failed"


def test_program_and_corpus_paths_are_not_selectors(tmp_path):
    (tmp_path / "runner.py").write_text(_JSON_CORPUS_RUNNER)
    code = 'import subprocess\nsubprocess.run(["python", "runner.py", "--program", "x", "--spec", "y"])'
    assert acceptance.selector_recognition(code, tmp_path) is None


def test_probe_does_not_silently_drop_dynamic_corpus_arguments(tmp_path):
    check = _json_probe(tmp_path)
    from dataclasses import replace

    check = replace(check, code=check.code.replace("'corpus.json'", "runtime_corpus()"))
    kind, reason = acceptance.selection_probe_reason(check, blueprint_dir=tmp_path)
    assert kind == "unresolved-probe-arguments"
    assert "runner argument 4" in reason


def test_dynamic_selector_is_reported_beside_literal_program_and_corpus(tmp_path):
    from dataclasses import replace

    check = _json_probe(tmp_path)
    check = replace(check, code=check.code.replace("'ATX headings'", "runtime_pattern()"))
    assert acceptance.dynamic_selector_advisory(check, blueprint_dir=tmp_path) is not None


@pytest.mark.parametrize("output", ["{}", "null", "42", "invalid JSON"])
def test_json_probe_rejects_malformed_or_non_array_output(tmp_path, monkeypatch, output):
    check = _json_probe(tmp_path)
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *a, **kw: subprocess.CompletedProcess(a[0], 0, stdout=output, stderr=""),
    )
    kind, _ = acceptance.selection_probe_reason(check, blueprint_dir=tmp_path)
    assert kind == "probe-failed"


@pytest.mark.parametrize("vector_binding", [False, True])
@pytest.mark.parametrize(
    "pattern, expected", [("ATX headings", None), ("absent", "empty-selection")]
)
def test_probe_resolves_literal_abspath_without_launching_candidate(
    tmp_path, vector_binding, pattern, expected
):
    from dataclasses import replace

    check = _json_probe(tmp_path, pattern=pattern)
    # The candidate is deliberately executable and would leave evidence if invoked.
    candidate = tmp_path / "missing-product"
    candidate.write_text("#!/bin/sh\ntouch candidate-ran\nexit 99\n")
    candidate.chmod(0o755)
    code = "import os\n" + check.code.replace(
        "'./missing-product'", 'os.path.abspath("missing-product")'
    )
    if vector_binding:
        code = code.replace("r = subprocess.run([", "argv = [").replace(
            "])\nassert", "]\nr = subprocess.run(argv)\nassert"
        )
    result = acceptance.selection_probe_reason(replace(check, code=code), blueprint_dir=tmp_path)
    assert (result[0] if result else None) == expected
    assert not (tmp_path / "candidate-ran").exists()


@pytest.mark.parametrize(
    "expression, prefix",
    [
        ("os.path.abspath(runtime_path())", "import os\n"),
        ('os.path.abspath("missing-product")', ""),
        ('os.path.abspath("missing-product")', "import os\nos = other\n"),
        ('os.path.abspath("missing-product")', "import os\nos.path.abspath = other\n"),
    ],
)
def test_probe_does_not_evaluate_unknown_or_shadowed_path_expressions(
    tmp_path, monkeypatch, expression, prefix
):
    from dataclasses import replace

    check = _json_probe(tmp_path)
    code = prefix + check.code.replace("'./missing-product'", expression)

    def forbidden(*args, **kwargs):
        pytest.fail("unresolved probe must not execute")

    monkeypatch.setattr(subprocess, "run", forbidden)
    kind, _ = acceptance.selection_probe_reason(replace(check, code=code), blueprint_dir=tmp_path)
    assert kind == "unresolved-probe-arguments"


def test_probe_abspath_preserves_exact_corpus_filter_and_product_path(tmp_path, monkeypatch):
    from dataclasses import replace

    check = _json_probe(tmp_path, pattern="ATX headings|Lists")
    check = replace(
        check,
        code="import os\n"
        + check.code.replace("'./missing-product'", 'os.path.abspath("missing-product")'),
    )
    seen = []

    def listing(argv, **kwargs):
        seen.append((argv, kwargs))
        return subprocess.CompletedProcess(argv, 0, stdout='[{"section":"Lists"}]', stderr="")

    monkeypatch.setattr(subprocess, "run", listing)
    assert acceptance.selection_probe_reason(check, blueprint_dir=tmp_path) is None
    argv, kwargs = seen[0]
    assert argv[2:] == [
        "--program",
        str(tmp_path / "missing-product"),
        "--spec",
        "corpus.json",
        "-P",
        "ATX headings|Lists",
        "--dump-tests",
    ]
    assert kwargs["cwd"] == tmp_path
    assert kwargs["shell"] is False


def test_only_time_and_memory_kills_count_as_resource_limits():
    """A kill does not establish whose fault it is. A malformed snippet is still the kit's."""
    assert acceptance.is_resource_limit_failure(f"{TIMEOUT_FAILURE_PREFIX} after 120s: stopped")
    assert acceptance.is_resource_limit_failure(f"{acceptance.MEMORY_FAILURE_PREFIX}: killed")
    assert not acceptance.is_resource_limit_failure(f"{acceptance.MALFORMED_FAILURE_PREFIX}: bad")
    assert not acceptance.is_resource_limit_failure(None)
    error = acceptance._timeout_failure_text(_criterion("pass\n"))
    assert "the cause is not established" in error


def test_numbered_case_must_match_the_cited_source_example(tmp_path):
    from dataclasses import replace

    sources = tmp_path / "sources"
    sources.mkdir()
    (sources / "runner.py").write_text(
        "import json\n"
        "print(json.dumps([dict(example=32, section='Entities', start_line=3, end_line=8)]))\n"
    )
    check = ProgrammaticAcceptance(
        check_id="six-headings",
        source="FEATURE-Headings.md",
        intent="Render all six heading levels.",
        code="import subprocess\nsubprocess.run(['python', 'sources/runner.py', "
        "'--spec', 'sources/spec.txt', '--number', '32'])",
        probe="--dump-tests",
        probe_count="json",
    )
    for citation in ("", "sources/spec.txt:1112-1126"):
        defect = acceptance.selection_probe_reason(
            replace(check, cite=citation), blueprint_dir=tmp_path
        )
        assert defect and defect[0] == "example-identity" and "Entities" in defect[1]
    assert (
        acceptance.selection_probe_reason(
            replace(check, cite="sources/spec.txt:3-8"), blueprint_dir=tmp_path
        )
        is None
    )


def test_same_size_rewrite_with_preserved_mtime_is_parsed_again(tmp_path):
    """A rewrite inside one mtime tick must not return the previous parse."""
    from drydock.acceptance import parse_programmatic_acceptance

    path = tmp_path / "FEATURE_Tick.md"
    body = "# FEATURE: Tick\n\n## Programmatic Acceptance\n\n### tick\nThe value is {}.\n\n```python\nassert {} == {}\n```\n"
    path.write_text(body.format(1, 1, 1), encoding="utf-8")
    before = path.stat()
    assert "assert 1 == 1" in parse_programmatic_acceptance(path)[0].code

    path.write_text(body.format(2, 2, 2), encoding="utf-8")
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
    assert path.stat().st_size == before.st_size

    assert "assert 2 == 2" in parse_programmatic_acceptance(path)[0].code


def test_same_size_manifest_rewrite_with_preserved_mtime_is_read_again(tmp_path):
    from drydock.acceptance_requirements import _manifest_packages

    path = tmp_path / "pyproject.toml"
    path.write_text('[project]\ndependencies = ["aaaa"]\n', encoding="utf-8")
    before = path.stat()
    assert _manifest_packages(tmp_path) == frozenset({"aaaa"})

    path.write_text('[project]\ndependencies = ["bbbb"]\n', encoding="utf-8")
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))

    assert _manifest_packages(tmp_path) == frozenset({"bbbb"})


def test_repair_acceptance_markers_closes_an_omitted_final_terminator():
    from drydock.acceptance import repair_acceptance_markers

    text = (
        "=== AC one ===\nIntent: a.\nassert 1\n=== END AC one ===\n"
        "=== AC two ===\nIntent: b.\nassert 2\n"
    )
    repaired, messages = repair_acceptance_markers(text)
    assert repaired.rstrip().endswith("=== END AC two ===")
    assert messages == (
        "[two]: missing '=== END AC two ===' inserted; the model omitted the terminator",
    )
    assert repair_acceptance_markers(repaired) == (repaired, ())


def test_repair_acceptance_markers_splits_a_fused_boundary():
    from drydock.acceptance import repair_acceptance_markers

    text = (
        "=== AC one ===\nIntent: a.\nassert 1\n=== END AC two ===\n"
        "Intent: b.\nassert 2\n=== END AC two ===\n"
    )
    repaired, messages = repair_acceptance_markers(text)
    assert "=== END AC one ===" in repaired and "=== AC two ===" in repaired
    assert messages
