"""Offline portfolio gate. Run explicitly in a checkout containing the five kit histories."""

import hashlib
import shutil
import subprocess
import sys
from pathlib import Path

from drydock.uat import discover_fixtures


def hashes(root):
    return {
        path.relative_to(root): hashlib.sha256(path.read_bytes()).digest()
        for path in root.rglob("*")
        if path.is_file()
    }


def test_portfolio_isolation(monkeypatch, tmp_path):
    root = Path(__file__).resolve().parents[3] / "uat"
    monkeypatch.chdir(tmp_path)
    expected = {
        f"{name}_speckit" for name in ("CsvStat", "ReadingList", "DupFind", "FxRates", "WordCount")
    }
    fixtures = [kit for kit in discover_fixtures(root) if kit.name.casefold().endswith("_speckit")]
    assert sorted(kit.name for kit in fixtures) == sorted(expected)
    for kit in fixtures:
        assert kit.target == kit.name
        assert kit.speckit == kit.root / "speckit"
        before = hashes(kit.speckit)
        assert set(before) == {path.relative_to(kit.speckit) for path in kit.sources}
        assert all(path.resolve().is_relative_to(kit.speckit) for path in kit.sources)
        assert all(path.parts[0] in {"specs", ".specify"} for path in before)
        for phase in kit.refit_phases:
            for step in phase.steps:
                for arg in step.argv:
                    if arg.startswith("{kit}/"):
                        asset = (kit.root / arg.removeprefix("{kit}/")).resolve(strict=True)
                        assert asset.is_relative_to(kit.root) and not asset.is_relative_to(
                            kit.speckit
                        )
        assert Path(kit.acceptance.full[1]).resolve(strict=True) == kit.root / "grader/baseline.py"
        copy = tmp_path / kit.name / "speckit"
        shutil.copytree(kit.speckit, copy)
        command = [sys.executable, kit.root / "bin/apply_change.py", "R01", copy]
        subprocess.run(command, check=True)
        revised = hashes(copy)
        assert revised != before
        subprocess.run(command, check=True)
        assert hashes(copy) == revised
        assert hashes(kit.speckit) == before
