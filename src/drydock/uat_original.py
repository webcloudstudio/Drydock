"""Copy an operator-selected UAT baseline without mutating its source."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from pathlib import Path

from drydock.errors import SpecificationError


def input_digest(files: list[tuple[str, Path]]) -> str:
    digest = hashlib.sha256()
    for name, path in sorted(files):
        digest.update(name.encode() + b"\0" + hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def tree_files(root: Path) -> list[tuple[str, Path]]:
    return [
        (p.relative_to(root).as_posix(), p)
        for p in root.rglob("*")
        if p.is_file() and "__pycache__" not in p.parts
    ]


def campaign_revision(kit: Path) -> str:
    """Hash authored kit inputs, excluding generated reports and run checkpoints."""
    files = []
    for entry in kit.iterdir():
        if entry.name in {
            "runs",
            "view",
            "assets",
            "index.html",
            "LATEST_RUN",
        } or entry.name.startswith("."):
            continue
        if entry.is_file():
            files.append((entry.name, entry))
        else:
            files.extend((f"{entry.name}/{name}", path) for name, path in tree_files(entry))
    return input_digest(files)


def copy_original_run(
    source: Path,
    kit: Path,
    target: str,
    *,
    campaign_id: str | None = None,
    speckit: Path | None = None,
) -> Path:
    """Keep the original directory name; refuse replacement and nonportable Git stores.

    Historical evidence is archived unchanged. Active text paths and internal symlinks are
    relocated, never Git objects. The copied application keeps the original's passing
    acceptance record, re-pointed at its new directory, so Refit patches it without a rebuild.
    """
    source = source.resolve()
    destination = kit.resolve() / "runs" / (campaign_id or source.name)
    if destination.exists():
        raise SpecificationError(
            f"Destination run already exists: {destination}. Use drydock uat resume {kit.name}."
        )
    if destination.is_relative_to(source) or source.is_relative_to(destination):
        raise SpecificationError("Original and destination runs must be separate directories")
    if (source / "original").exists():
        raise SpecificationError(
            "Select an original baseline, not an already copied Refit campaign"
        )
    try:
        receipt_bytes = (source / "result.json").read_bytes()
        receipt = json.loads(receipt_bytes)
    except (OSError, ValueError) as exc:
        raise SpecificationError(f"Original run has no readable result.json: {source}") from exc
    if not isinstance(receipt, dict) or receipt.get("target") != target:
        raise SpecificationError(f"Original run must contain Target {target}: {source}")
    if any(
        receipt.get(key) != value
        for key, value in (
            ("status", "passed"),
            ("execution_status", "PASS"),
            ("acceptance_status", "PASS"),
        )
    ):
        raise SpecificationError(
            f"Original run must have passed execution and acceptance: {source}"
        )
    if speckit is not None:
        if (
            source.parent != kit.resolve() / "runs"
            or receipt.get("fixture") != kit.name
            or receipt.get("run_id") != source.name
            or receipt.get("environment", {}).get("kit_revision") != campaign_revision(kit)
            or input_digest(tree_files(source / "speckit")) != input_digest(tree_files(speckit))
        ):
            raise SpecificationError(
                "Original run must match this kit, baseline revision and run ID"
            )
        binding = source / "workspace" / "targets" / target / "SPECKIT.json"
        try:
            bound = json.loads(binding.read_text())["root"]
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise SpecificationError("Original run has no valid Spec Kit binding") from exc
        if bound != str(source / "speckit"):
            raise SpecificationError("Original run must bind its own Spec Kit tree")
    for required in (
        f"workspace/targets/{target}/MANIFEST.md",
        f"build/{target}",
    ):
        if not (source / required).exists():
            raise SpecificationError(f"Original run is missing {required}: {source}")
    # Never follow links while inspecting/copying. External Git worktrees and links back into
    # the source kit cannot become writable aliases of published evidence.
    for directory, folders, files in os.walk(source, followlinks=False):
        for name in (*folders, *files):
            path = Path(directory) / name
            if name == ".git-run-parked":
                raise SpecificationError(f"Original run has an unfinished Git checkpoint: {path}")
            if name == ".git" and (path.is_file() or path.is_symlink()):
                raise SpecificationError(f"Original run needs standalone Git directories: {path}")
            if name == ".git" and path.is_dir():
                config = path / "config"
                settings = config.read_text(encoding="utf-8").lower() if config.is_file() else ""
                if (
                    (path / "commondir").exists()
                    or (path / "drydock-publication.json").exists()
                    or (path / "drydock-active-candidate.json").exists()
                    or (path / "objects/info/alternates").exists()
                    or "worktree" in settings
                    or "hookspath" in settings
                    or any(p.is_symlink() for p in path.rglob("*"))
                ):
                    raise SpecificationError(
                        f"Original Git store has external worktree/resources: {path}"
                    )
            if path.is_symlink():
                resolved = path.resolve()
                if resolved.is_relative_to(source.parent.parent) and not resolved.is_relative_to(
                    source
                ):
                    raise SpecificationError(
                        f"Original run links outside its run into its kit: {path}"
                    )
        folders[:] = [name for name in folders if name != ".git"]
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(source, destination, symlinks=True)
    archive = destination / "original"
    archive.mkdir(exist_ok=False)
    for name in ("result.json", "evidence", "README.md", "index.html", "SHA256SUMS"):
        path = destination / name
        if path.exists():
            path.rename(archive / name)
    # Previous model calls remain available, but must not inflate this campaign's usage.
    old_usage = destination / "workspace/logs/llm.jsonl"
    if old_usage.exists():
        old_usage.rename(archive / "llm.jsonl")
    relocated: list[str] = []
    recorded = _recorded_source(source, target)
    olds = sorted({str(source).encode(), str(recorded).encode()}, key=len, reverse=True)
    new = str(destination).encode()
    for directory, folders, files in os.walk(destination, followlinks=False):
        folders[:] = [
            n for n in folders if n not in {".git", "original", "refit", "logs", "__pycache__"}
        ]
        for name in (*folders, *files):
            path = Path(directory) / name
            if path.is_symlink():
                resolved = path.resolve()
                if resolved.is_relative_to(source):
                    path.unlink()
                    path.symlink_to(destination / resolved.relative_to(source))
                    relocated.append(str(path.relative_to(destination)))
        for name in files:
            path = Path(directory) / name
            if (
                path.is_symlink()
                or not path.is_file()
                or path.suffix in {".db", ".sqlite", ".sqlite3", ".pyc"}
            ):
                continue
            data = path.read_bytes()
            if b"\0" in data or not any(old in data for old in olds):
                continue
            for old in olds:
                data = data.replace(old, new)
            path.write_bytes(data)
            relocated.append(str(path.relative_to(destination)))
    try:
        rebound = _rebind_passing_record(recorded, destination, target, source)
    except SpecificationError:
        shutil.rmtree(destination)  # this call's own copy; a rerun starts clean
        raise
    (destination / "original_run.json").write_text(
        json.dumps(
            {
                "source": str(source),
                "run_id": source.name,
                "target": target,
                "receipt_sha256": hashlib.sha256(receipt_bytes).hexdigest(),
                "relocated_files": sorted(relocated),
                "passing_record": rebound,
                "note": "run_id identifies the source; campaign times are in result.json.",
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return destination


def _recorded_source(source: Path, target: str) -> Path:
    """Return the run directory the original recorded, which differs from ``source`` when the
    whole tree moved (for example /mnt/c to /home). Only a path ending in the same
    ``<kit>/runs/<run>`` is accepted; anything else is left for the rebind check to refuse."""
    identity = source / "build" / target / ".git" / "drydock-build-identity.json"
    if not identity.is_file():
        return source
    workspace = json.loads(identity.read_text(encoding="utf-8")).get("workspace") or ""
    run = Path(workspace).parent.parent
    if Path(workspace).parts[-2:] == ("build", target) and run.parts[-3:] == source.parts[-3:]:
        return run
    return source


def _rebind_passing_record(
    recorded: Path, destination: Path, target: str, source: Path | None = None
) -> str | None:
    """Re-point the original application's passing record at its copy.

    ``recorded`` is the run directory the record names. ``source`` is where the run is now
    and defaults to ``recorded``; it differs only when the whole tree was moved.

    The copy's tracked code, commit and store bytes are identical; only its directory and the
    relocated virtual environment differ. The record must still describe the copy exactly,
    so a recorded pass that does not describe the copy is refused, naming the check. An
    original with no recorded pass carries none.
    A resource digest written by another digest version cannot be compared and is
    recomputed; its absence of comparison is recorded by the caller as unverified.
    """
    from drydock.refit_build import (
        ENVIRONMENT_DIGEST_VERSION,
        environment_digest,
        files,
        read_state,
    )

    def refuse(reason: str) -> SpecificationError:
        return SpecificationError(
            f"Original run's passing record cannot be carried to the copy: {reason}. "
            "The partial copy was removed."
        )

    from drydock.refit_records import write_json_atomic

    source = source or recorded
    old_app = str(recorded / "build" / target)
    application = destination / "build" / target
    identity = application / ".git" / "drydock-build-identity.json"
    builds = destination / "workspace" / "targets" / target / "refit" / "builds"
    if not identity.is_file() or not builds.is_dir():
        return None  # no recorded pass to carry; the kit builds the copy itself
    value = json.loads(identity.read_text(encoding="utf-8"))
    record = builds / f"{value['build_id']}.json"
    if value.get("workspace") != old_app:
        raise refuse(f"build identity names {value.get('workspace')}, not {old_app}")
    if not record.is_file():
        raise refuse(f"build record {record.name} is missing")
    state = read_state(record)
    if state["workspace"] != old_app:
        raise refuse(f"build record names {state['workspace']}, not {old_app}")
    if not state["last_passing_commit"]:
        raise refuse("build record has no passing commit")
    from drydock import build_git

    if (head := build_git.head(application)) != state["last_passing_commit"]:
        raise refuse(
            f"application HEAD {head} is not passing commit {state['last_passing_commit']}"
        )
    if state.get("files") is not None and files(application) != state["files"]:
        raise refuse("application files differ from the passing record")
    prefix = f"{ENVIRONMENT_DIGEST_VERSION}:"
    for name, digest in (state.get("resources") or {}).items():
        if digest is None or not digest.startswith(prefix):
            continue  # absent, or another digest version: not comparable, recomputed below
        if environment_digest(source / "build" / target / name) != digest:
            raise refuse(f"original {name} changed after the passing record")
    state["workspace"] = str(application)
    if state.get("resources") is not None:
        state["resources"] = {
            name: environment_digest(application / name) for name in state["resources"]
        }
    write_json_atomic(record, state)
    write_json_atomic(identity, {"build_id": value["build_id"], "workspace": str(application)})
    return value["build_id"]
