from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from drydock import source_refit
from drydock.errors import SpecificationError
from drydock.target_git import (
    commit_paths,
    commit_target,
    diff,
    file_versions,
    head_commit,
    is_repo,
    setup_target,
    show,
    tracked_sources,
)


def _git(target: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=target, check=True, capture_output=True)


def _repo(tmp_path: Path, name: str = "Demo") -> Path:
    target = tmp_path / name
    target.mkdir()
    _git(target, "init", "-q")
    _git(target, "config", "user.email", "test@example.com")
    _git(target, "config", "user.name", "Test")
    return target


def _write(target: Path, rel: str, text: str) -> None:
    path = target / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _commit(target: Path, message: str) -> None:
    _git(target, "add", "-A")
    _git(target, "commit", "-q", "-m", message)


def test_is_repo_and_head_commit_on_a_bare_directory(tmp_path):
    plain = tmp_path / "NoRepo"
    plain.mkdir()

    assert is_repo(plain) is False
    assert head_commit(plain) is None


def test_setup_target_initializes_quietly_and_reports_one_summary(tmp_path, capsys):
    target = tmp_path / "Demo"
    target.mkdir()

    assert setup_target(target) is True
    assert setup_target(target) is False
    assert capsys.readouterr().out.splitlines() == ["Target - setup project workspace git store"]
    assert is_repo(target)


def test_commit_target_reports_one_line_checkpoint(tmp_path, capsys):
    target = _repo(tmp_path)
    _write(target, "a.md", "a\n")
    _write(target, "b.md", "b\n")

    sha = commit_target(target, "Refresh imported source snapshot")

    lines = capsys.readouterr().out.splitlines()
    assert lines == ["Target - committed project workspace git store"]
    assert sha == head_commit(target)


def test_quiet_commit_target_leaves_reporting_to_the_caller(tmp_path, capsys):
    target = _repo(tmp_path)
    _write(target, "a.md", "a\n")

    sha = commit_target(target, "Apply repairs", quiet=True)

    assert sha == head_commit(target)
    assert capsys.readouterr().out == ""


def test_commit_target_clears_a_stale_index_lock_and_completes(tmp_path, capsys):
    target = _repo(tmp_path)
    _write(target, "a.md", "a\n")
    lock = target / ".git" / "index.lock"
    lock.write_text("", encoding="utf-8")

    sha = commit_target(target, "Refresh imported source snapshot")

    assert sha == head_commit(target)
    assert not lock.exists()
    assert "Target - cleared stale git lock index.lock" in capsys.readouterr().out


def test_commit_target_raises_when_git_commit_fails(tmp_path, monkeypatch):
    target = _repo(tmp_path)
    _write(target, "a.md", "a\n")
    real_run = __import__("drydock.target_git", fromlist=["_run"])._run

    def failing_run(target_dir, *args, timeout=30):
        if args and args[0] == "commit":
            return 1, "simulated commit failure"
        return real_run(target_dir, *args, timeout=timeout)

    monkeypatch.setattr("drydock.target_git._run", failing_run)

    with pytest.raises(SpecificationError, match="simulated commit failure"):
        commit_target(target, "Refresh imported source snapshot")


def test_commit_target_is_silent_without_changes(tmp_path, capsys):
    target = _repo(tmp_path, "Clean")

    assert commit_target(target, "Nothing to do") is None
    assert capsys.readouterr().out == ""


def test_commit_target_is_silent_without_a_repository(tmp_path, capsys):
    target = tmp_path / "NoRepo"
    target.mkdir()
    _write(target, "a.md", "a\n")

    assert commit_target(target, "Nothing to do") is None
    assert capsys.readouterr().out == ""


def test_source_refit_still_exports_commit_target():
    assert source_refit.commit_target is commit_target


def test_commit_paths_leaves_the_prior_commit_reachable(tmp_path):
    target = _repo(tmp_path)
    _write(target, "a.md", "a\n")
    _commit(target, "first")
    first = head_commit(target)
    _write(target, "LINEAGE.json", "{}\n")
    _write(target, "unrelated.md", "keep me out\n")

    sha = commit_paths(target, ["LINEAGE.json"], "Record source lineage")

    assert sha not in (None, first)
    # The sha a lineage record points at must survive the stamp; amending would orphan it.
    assert show(target, first, "a.md") == "a\n"
    files = subprocess.run(
        ["git", "show", "--name-only", "--format=", "HEAD"],
        cwd=target,
        capture_output=True,
        text=True,
        check=True,
    )
    assert files.stdout.split() == ["LINEAGE.json"]


def test_commit_paths_is_a_noop_when_the_path_is_unchanged(tmp_path):
    target = _repo(tmp_path)
    _write(target, "LINEAGE.json", "{}\n")
    _commit(target, "first")

    assert commit_paths(target, ["LINEAGE.json"], "Record source lineage") is None


def test_commit_paths_without_a_repository_is_a_noop(tmp_path):
    plain = tmp_path / "NoRepo"
    plain.mkdir()

    assert commit_paths(plain, ["LINEAGE.json"], "Record source lineage") is None


def test_file_versions_returns_every_version_oldest_first(tmp_path):
    target = _repo(tmp_path)
    _write(target, "blueprint/sources/spec.md", "one\n")
    _commit(target, "import")
    _write(target, "blueprint/sources/spec.md", "one\ntwo\n")
    _commit(target, "update")

    versions = file_versions(target, "blueprint/sources/spec.md")

    assert [v.subject for v in versions] == ["import", "update"]
    assert all(v.commit and v.date for v in versions)


def test_show_returns_content_at_a_commit_and_none_when_absent(tmp_path):
    target = _repo(tmp_path)
    _write(target, "blueprint/sources/spec.md", "one\n")
    _commit(target, "import")
    first = head_commit(target)
    _write(target, "blueprint/sources/spec.md", "one\ntwo\n")
    _commit(target, "update")

    assert show(target, first, "blueprint/sources/spec.md") == "one\n"
    assert show(target, first, "blueprint/sources/missing.md") is None


def test_diff_reports_the_working_tree_change_since_a_base(tmp_path):
    target = _repo(tmp_path)
    _write(target, "blueprint/sources/spec.md", "one\n")
    _commit(target, "import")
    base = head_commit(target)
    _write(target, "blueprint/sources/spec.md", "one\ntwo\n")

    text = diff(target, base, "blueprint/sources/spec.md")

    assert "+two" in text


def test_diff_without_a_base_renders_the_whole_file_as_additions(tmp_path):
    target = _repo(tmp_path)
    _write(target, "blueprint/sources/spec.md", "one\ntwo\n")

    text = diff(target, None, "blueprint/sources/spec.md")

    assert "+one" in text
    assert "+two" in text


def test_tracked_sources_includes_a_withdrawn_source(tmp_path):
    target = _repo(tmp_path)
    _write(target, "blueprint/sources/kept.md", "a\n")
    _write(target, "blueprint/sources/gone.md", "b\n")
    _write(target, "blueprint/sources/.drydock-import", "source: x\n")
    _commit(target, "import")
    (target / "blueprint" / "sources" / "gone.md").unlink()
    _commit(target, "withdraw")

    assert tracked_sources(target) == ("gone.md", "kept.md")


def test_tracked_sources_without_a_repository_is_empty(tmp_path):
    plain = tmp_path / "NoRepo"
    plain.mkdir()

    assert tracked_sources(plain) == ()


def test_git_timeout_is_named_in_the_failure_output(tmp_path, monkeypatch):
    import subprocess

    from drydock import target_git

    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired(cmd="git", timeout=30)

    monkeypatch.setattr(target_git.subprocess, "run", timeout)
    code, out = target_git._invoke(tmp_path, "commit", "-q", timeout=30)
    assert code == 1
    assert out == "git commit timed out after 30s"


def test_evidence_checkpoint_failure_warns_and_continues(tmp_path, monkeypatch, capsys):
    from drydock import target_git

    target = _repo(tmp_path)
    _write(target, "MANIFEST.md", "m\n")
    real_run = target_git._run

    def failing_run(target_dir, *args, timeout=30):
        if args and args[0] == "commit":
            return 1, "git commit timed out after 30s"
        return real_run(target_dir, *args, timeout=timeout)

    monkeypatch.setattr(target_git, "_run", failing_run)
    assert target_git.commit_evidence_paths(target, ["MANIFEST.md"], "Checkpoint") is None
    out = capsys.readouterr().out
    assert "Target Git checkpoint skipped; build continues" in out
    assert "timed out after 30s" in out


def test_repeated_lock_collisions_are_cleared_until_git_succeeds(tmp_path, monkeypatch):
    from drydock import target_git

    target = _repo(tmp_path)
    lock = target / ".git" / "index.lock"
    calls = []

    def invoke(target_dir, *args, timeout):
        calls.append(args)
        if len(calls) <= 2:
            lock.write_text("", encoding="utf-8")
            return 128, f"fatal: Unable to create '{lock}': File exists."
        return 0, "ok"

    monkeypatch.setattr(target_git, "_invoke", invoke)
    assert target_git._run(target, "status") == (0, "ok")
    assert len(calls) == 3
    assert not lock.exists()


def test_traces_never_enter_target_git(tmp_path):
    import subprocess

    from drydock.target_git import commit_target, setup_target

    setup_target(tmp_path)
    for key, value in (("user.email", "t@example.com"), ("user.name", "T")):
        subprocess.run(["git", "config", key, value], cwd=tmp_path, check=True)
    assert "refit/traces/" in (tmp_path / ".gitignore").read_text().splitlines()
    trace = tmp_path / "refit" / "traces" / "run" / "measurement.json"
    trace.parent.mkdir(parents=True)
    trace.write_text("{}")
    (tmp_path / "refit" / "criteria.jsonl").write_text("{}\n")
    commit_target(tmp_path, "checkpoint", quiet=True)
    tracked = subprocess.run(
        ["git", "ls-files"], cwd=tmp_path, capture_output=True, text=True, check=True
    ).stdout.split()
    assert "refit/criteria.jsonl" in tracked
    assert not any(path.startswith("refit/traces/") for path in tracked)
