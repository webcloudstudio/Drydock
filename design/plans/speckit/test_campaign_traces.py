"""Real kit dispatch and oracles against temporary published controls, with fake Drydock children."""

import hashlib
import importlib.util
import json
import shutil
from datetime import UTC, datetime
from pathlib import Path

import pytest

from drydock.uat import CommandResult, run_uat, subprocess_runner

REPO = Path(__file__).resolve().parents[3]
SCHEDULE = {
    "CsvStat_speckit": ["001-csv-profile-us2", "001-csv-profile-us1?"],
    "DupFind_speckit": ["001-duplicate-groups-us2", "001-duplicate-groups-us1?"],
    "ReadingList_speckit": [
        "001-reading-list-us3", "001-reading-list-us2?", "001-reading-list-us1?",
    ],
    "FxRates_speckit": ["002-rate-history-us1", "integration"],
    "WordCount_speckit": ["001-word-count-us2", "001-word-count-us1?"],
}


def hashes(root):
    return {
        str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in root.rglob("*") if p.is_file() and "__pycache__" not in p.parts
    }


def stories(kit, pending):
    """Render story blocks in the form ``plan_topology.render_story_block`` writes."""
    spec = importlib.util.spec_from_file_location("scenario", kit / "bin/scenario.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return "# Manifest\n\n" + "".join(
        f"## story {number}: {node}\nid:           {node}\n"
        f"state:        {'pending' if node in pending else 'closed/verified'}\n\n"
        for number, node in enumerate(sorted(module.EXPECTED_STORIES), 1)
    )


class Driver:
    def __init__(self, kit):
        self.kit = kit
        self.trace = []
        self.ready = True
        self.applied = False

    def __call__(self, argv, cwd, env, output_dir, label):
        kit = self.kit
        name = kit.name
        ws = Path(env["DRYDOCK_WORKSPACE"])
        target = ws / "targets" / name
        run = ws.parent
        app = run / "build" / name
        manifest = target / "MANIFEST.md"
        if tuple(argv[1:3]) != ("-m", "drydock"):
            assert cwd == app
            self.trace.append(tuple(argv))
            return subprocess_runner(argv, cwd, env, output_dir, label)
        parts = tuple(argv[3:])
        self.trace.append(parts)
        code = 0
        if parts[0] == "init":
            target.mkdir(parents=True, exist_ok=True)
        elif parts[0] == "speckit":
            assert Path(parts[2]) == run / "speckit"
            (target / "SPECKIT.json").write_text(json.dumps({"root": parts[2]}))
            manifest.write_text("# Manifest\n")
        elif parts[-1] == "--ready":
            code = 0 if self.ready else 1
        elif parts[:2] == ("build", name):
            source = kit / "grader/controls" / ("revised" if self.applied else "baseline")
            shutil.copytree(source, app, dirs_exist_ok=True)
            manifest.write_text(stories(kit, ()) if self.applied else "# Complete\n")
            self.ready = False
        elif parts == ("refit", name):
            assert json.loads((target / "SPECKIT.json").read_text())["root"] == str(run / "speckit")
            for path, digest in hashes(kit / "changes/R01").items():
                assert hashes(run / "speckit")[path] == digest
            if not self.applied:
                self.applied = True
                self.ready = True
                manifest.write_text(stories(
                    kit, [node for node in SCHEDULE[name] if not node.endswith("?")]
                ))
        elif parts[:2] == ("score", "release"):
            evidence = target / "evidence"
            evidence.mkdir(exist_ok=True)
            (evidence / "score-release.json").write_text('{"verdict":"PASSED"}')
        out = output_dir / f"{label}.stdout.log"
        err = output_dir / f"{label}.stderr.log"
        out.write_text("")
        err.write_text("")
        return CommandResult(tuple(argv), code, 1, str(out), str(err), label, str(cwd))


def expected(kit, run, campaign):
    name = kit.name
    app = str(run / "build" / name)
    local_root = str(run / "speckit")
    statuses = [("build", "status", name), ("status", name), ("status",)]
    build = [
        ("status", name, "--ready"), ("build", name, "--override", "--repair-attempts", "2"),
        ("status", name, "--ready"), ("status", name, "--check"), *statuses,
    ]

    def oracle(script, *args):
        return ("python3", str(kit / script), *args)

    baseline = oracle("grader/baseline.py", app)
    if campaign:
        sqlite = name == "ReadingList_speckit"
        state = str(run / "evidence/readinglist-persist.json")
        start = [
            baseline,
            *([oracle("grader/persist.py", "seed", app, state)] if sqlite else []),
            oracle("grader/delta.py", "--against-baseline", app),
            oracle("bin/apply_change.py", "R01", local_root),
            ("refit", name), oracle("bin/scenario.py", "scheduled", *SCHEDULE[name]),
            *build, baseline, oracle("grader/delta.py", app),
            *([oracle("grader/persist.py", "verify", app, state)] if sqlite else []),
            ("refit", name), oracle("bin/scenario.py", "nothing-owed"),
        ]
    else:
        start = [("init", name), ("speckit", name, local_root), *statuses, *build]
    return [
        *start, oracle("grader/baseline.py", "."),
        *(("score", phase, name) for phase in ("ac", "build", "release")),
    ]


@pytest.mark.parametrize("name", SCHEDULE)
def test_published_campaign(tmp_path, monkeypatch, name):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PYTHONDONTWRITEBYTECODE", "1")
    kit = tmp_path / "fixtures" / name
    shutil.copytree(REPO / "uat" / name, kit, ignore=shutil.ignore_patterns(
        ".git", "runs", "__pycache__",
    ))
    before = {part: hashes(kit / part) for part in ("speckit", "changes", "grader", "bin")}
    config = (kit / "uat.json").read_bytes()
    original = None
    for second in (0, 1):
        runner = Driver(kit)
        run_id, (result,) = run_uat(
            tmp_path, selected=name, uat_root=kit.parent, model="offline", provider="codex",
            runner=runner, repair_attempts=2, now=datetime(2026, 12, 2, 0, 0, second, tzinfo=UTC),
            original_run=original,
        )
        run = kit / "runs" / run_id
        assert result.status == "passed", (result.error, result.commands[-1])
        assert runner.trace == expected(kit, run, bool(second))
        receipt = json.loads((run / "result.json").read_text())
        assert receipt["observed_verdict"] == receipt["release_verdict"] == "PASSED"
        assert receipt["score_exit_codes"] == {"acceptance": 0, "build-report": 0, "release": 0}
        assert all((run / file).is_file() for file in ("index.html", "README.md", "SHA256SUMS"))
        assert (kit / "uat.json").read_bytes() == config
        assert {part: hashes(kit / part) for part in before} == before
        if original is None:
            original = run
            baseline_hashes = hashes(original)
            assert hashes(run / "speckit") == before["speckit"]
        else:
            source = json.loads((run / "original_run.json").read_text())
            assert source["source"] == str(original)
            assert source["receipt_sha256"] == baseline_hashes["result.json"]
            assert hashes(original) == baseline_hashes
            assert hashes(run / "speckit") == before["speckit"] | hashes(kit / "changes/R01")
            assert run != original
