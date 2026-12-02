from __future__ import annotations

import subprocess
from pathlib import Path

from drydock.uat_git import (
    checkpoint_kit_repositories,
    checkpoint_kit_repository,
    ensure_kit_repository,
)


def _git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=root, check=True, capture_output=True, text=True
    ).stdout.strip()


def _identity(monkeypatch) -> None:
    monkeypatch.setenv("GIT_AUTHOR_NAME", "Drydock Test")
    monkeypatch.setenv("GIT_AUTHOR_EMAIL", "drydock@example.test")
    monkeypatch.setenv("GIT_COMMITTER_NAME", "Drydock Test")
    monkeypatch.setenv("GIT_COMMITTER_EMAIL", "drydock@example.test")


def test_ensure_initializes_only_the_direct_kit_repository(tmp_path):
    kit = tmp_path / "ReadingList"
    kit.mkdir()

    assert ensure_kit_repository(kit) is True
    assert ensure_kit_repository(kit) is False
    assert (kit / ".git").is_dir()


def test_checkpoint_tracks_run_files_and_keeps_the_run_repository(tmp_path, monkeypatch):
    _identity(monkeypatch)
    kit = tmp_path / "ReadingList"
    target = kit / "runs" / "run-1" / "workspace" / "targets" / "ReadingList"
    target.mkdir(parents=True)
    (kit / "uat.json").write_text("{}\n", encoding="utf-8")
    (target / "METADATA.md").write_text("# Target\n", encoding="utf-8")
    _git(target, "init", "-q")
    _git(target, "add", "--all")
    _git(target, "commit", "-q", "-m", "target checkpoint")
    _git(kit, "init", "-q")
    _git(kit, "add", "--all")
    assert _git(kit, "ls-files", "--stage").startswith("160000 ")

    commit = checkpoint_kit_repository(kit)

    assert commit
    assert _git(target, "log", "--format=%s") == "target checkpoint"
    assert not list(kit.rglob(".git-run-parked"))
    assert _git(kit, "status", "--short") == ""
    modes = [line.split()[0] for line in _git(kit, "ls-files", "--stage").splitlines()]
    assert "160000" not in modes
    assert (
        _git(kit, "show", "HEAD:runs/run-1/workspace/targets/ReadingList/METADATA.md") == "# Target"
    )


def test_later_checkpoint_records_new_run_files_and_later_run_commits(tmp_path, monkeypatch):
    _identity(monkeypatch)
    kit = tmp_path / "Kit"
    run = kit / "runs" / "run-1" / "build" / "App"
    run.mkdir(parents=True)
    (run / "a.txt").write_text("a\n", encoding="utf-8")
    _git(run, "init", "-q")
    _git(run, "add", "--all")
    _git(run, "commit", "-q", "-m", "one")
    checkpoint_kit_repository(kit)

    (run / "b.txt").write_text("b\n", encoding="utf-8")
    _git(run, "add", "--all")
    _git(run, "commit", "-q", "-m", "two")
    assert checkpoint_kit_repository(kit)

    assert _git(kit, "show", "HEAD:runs/run-1/build/App/b.txt") == "b"
    assert _git(run, "rev-list", "--count", "HEAD") == "2"
    assert _git(kit, "status", "--short") == ""
    tracked = _git(kit, "ls-files")
    assert ".git-run-parked" not in tracked


def test_checkpoint_restores_a_store_left_parked_by_an_interrupted_checkpoint(
    tmp_path, monkeypatch
):
    _identity(monkeypatch)
    kit = tmp_path / "Kit"
    run = kit / "runs" / "run-1"
    run.mkdir(parents=True)
    (run / "a.txt").write_text("a\n", encoding="utf-8")
    _git(run, "init", "-q")
    _git(run, "add", "--all")
    _git(run, "commit", "-q", "-m", "one")
    (run / ".git").rename(run / ".git-run-parked")

    checkpoint_kit_repository(kit)

    assert _git(run, "log", "--format=%s") == "one"
    assert ".git-run-parked" not in _git(kit, "ls-files")


def test_checkpoint_commits_every_later_write(tmp_path, monkeypatch):
    _identity(monkeypatch)
    kit = tmp_path / "Toml"
    kit.mkdir()
    artifact = kit / "index.html"
    artifact.write_text("first\n", encoding="utf-8")
    checkpoint_kit_repository(kit)
    first = _git(kit, "rev-parse", "HEAD")

    artifact.write_text("second\n", encoding="utf-8")
    checkpoint_kit_repository(kit)

    assert _git(kit, "rev-parse", "HEAD") != first
    assert _git(kit, "show", "HEAD:index.html") == "second"


def test_checkpoint_clears_a_stale_lock_and_commits(tmp_path, monkeypatch, capsys):
    _identity(monkeypatch)
    locked = tmp_path / "Locked"
    locked.mkdir()
    _git(locked, "init", "-q")
    (locked / ".git" / "index.lock").write_text("", encoding="utf-8")
    (locked / "index.html").write_text("report\n", encoding="utf-8")
    healthy = tmp_path / "Healthy"
    healthy.mkdir()
    (healthy / "index.html").write_text("report\n", encoding="utf-8")

    checkpoint_kit_repositories((locked, healthy))

    captured = capsys.readouterr()
    assert "UAT kit - cleared stale git lock" in captured.out
    assert "not committed" not in captured.err
    assert not (locked / ".git" / "index.lock").exists()
    assert _git(locked, "show", "HEAD:index.html") == "report"
    assert _git(healthy, "show", "HEAD:index.html") == "report"


def test_checkpoint_commit_skips_hooks(tmp_path, monkeypatch):
    _identity(monkeypatch)
    kit = tmp_path / "Kit"
    kit.mkdir()
    _git(kit, "init", "-q")
    hook = kit / ".git" / "hooks" / "pre-commit"
    hook.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    hook.chmod(0o755)
    (kit / "index.html").write_text("report\n", encoding="utf-8")

    checkpoint_kit_repository(kit)

    assert _git(kit, "show", "HEAD:index.html") == "report"


def test_kit_report_digests_ignore_retained_run_repositories(tmp_path, monkeypatch):
    from drydock.uat_report import build_kit_index

    _identity(monkeypatch)
    kit = tmp_path / "Kit"
    run = kit / "runs" / "run-1"
    run.mkdir(parents=True)
    (kit / "uat.json").write_text("{}\n", encoding="utf-8")
    (run / "a.txt").write_text("a\n", encoding="utf-8")
    _git(run, "init", "-q")
    _git(run, "add", "--all")
    _git(run, "commit", "-q", "-m", "one")

    build_kit_index(kit)

    sums = kit / "SHA256SUMS"
    assert not sums.exists() or "/.git/" not in sums.read_text(encoding="utf-8")


def test_failed_checkpoint_is_reported_not_silent(tmp_path, monkeypatch, capsys):
    _identity(monkeypatch)
    not_a_repo = tmp_path / "Broken"
    not_a_repo.mkdir()
    (not_a_repo / ".git").mkdir()  # an unusable repository

    checkpoint_kit_repositories((not_a_repo,))

    assert "WARNING: UAT kit not committed" in capsys.readouterr().err


def test_timed_out_stage_removes_only_its_own_lock(tmp_path, monkeypatch):
    import drydock.uat_git as uat_git

    kit = tmp_path / "Kit"
    kit.mkdir()
    _git(kit, "init", "-q")
    lock = kit / ".git" / "index.lock"

    def killed(*args, **kwargs):
        lock.write_text("", encoding="utf-8")
        raise subprocess.TimeoutExpired(args[0], kwargs["timeout"])

    monkeypatch.setattr(uat_git.subprocess, "run", killed)

    code, output = uat_git._run(kit, "add", "--all", timeout=1)

    assert code == 1 and "timed out" in output
    assert not lock.exists()
