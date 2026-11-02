"""Copy an operator-selected UAT baseline without mutating its source."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from pathlib import Path

from drydock.errors import SpecificationError


def copy_original_run(source: Path, kit: Path, target: str) -> Path:
    """Keep the original directory name; refuse replacement and nonportable Git stores.

    Historical evidence is archived unchanged. Active text paths and internal symlinks are
    relocated, never Git objects or immutable Refit records. Copied build identities retain
    their old workspace, so Build allocates a new identity rather than claiming an old pass.
    """
    source = source.resolve()
    destination = kit.resolve() / "runs" / source.name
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
    old = str(source).encode()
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
            if b"\0" not in data and old in data:
                path.write_bytes(data.replace(old, new))
                relocated.append(str(path.relative_to(destination)))
    (destination / "original_run.json").write_text(
        json.dumps(
            {
                "source": str(source),
                "run_id": source.name,
                "target": target,
                "receipt_sha256": hashlib.sha256(receipt_bytes).hexdigest(),
                "relocated_files": sorted(relocated),
                "note": "Run directory name identifies the source; campaign times are in result.json.",
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return destination
