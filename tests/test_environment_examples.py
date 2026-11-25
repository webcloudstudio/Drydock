"""Exercise the shipped Go example as copied into an application."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.mark.skipif(shutil.which("go") is None, reason="Go toolchain unavailable")
def test_go_example_checks_declared_runtime_resources(tmp_path):
    source = Path(__file__).resolve().parents[1] / "Rigging/languages/go/check_environment.go"
    shutil.copy(source, tmp_path / "check_environment.go")
    (tmp_path / "go.mod").write_text("module example.test/environment\n\ngo 1.20\n")
    (tmp_path / "check_environment_test.go").write_text("""package environment
import ("bytes"; "os"; "testing")
func TestCheck(t *testing.T) {
  f, err := os.CreateTemp(t.TempDir(), "required")
  if err != nil { t.Fatal(err) }; f.Close()
  if len(Check(nil, []string{f.Name()})) != 0 { t.Fatal("existing file rejected") }
  var out bytes.Buffer
  if Report(&out, []string{"drydock_missing_program_123"}, []string{f.Name()+"-missing"}) { t.Fatal("missing requirements accepted") }
  if out.Len() == 0 { t.Fatal("missing diagnostic") }
}
""")
    result = subprocess.run(
        ["go", "test", "./..."],
        cwd=tmp_path,
        env={**os.environ, "GOCACHE": str(tmp_path / "cache")},
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stdout + result.stderr
