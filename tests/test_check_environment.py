"""Environment diagnostics use the executing interpreter and declared requirements."""

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_python_example_reports_missing_module_and_accepts_standard_library():
    path = ROOT / "Rigging/languages/python/check_environment.py"
    spec = importlib.util.spec_from_file_location("environment_example", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.check_environment(("json",)) == []
    problems = module.check_environment(("drydock_nonexistent_dependency_123",))
    assert len(problems) == 1
    assert sys.executable in problems[0]
    assert "drydock_nonexistent_dependency_123" in problems[0]


def test_drydock_entrypoint_stops_before_dispatch_on_missing_dependency():
    script = """
import drydock.entrypoint as entry
entry.require_environment = lambda modules: False
entry.main()
"""
    env = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
    result = subprocess.run([sys.executable, "-c", script], env=env, capture_output=True, text=True)
    assert result.returncode == 1
    assert "Repair the Drydock installation" in result.stderr
