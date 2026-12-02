"""Shared enumeration of imported source files, excluding generated Python bytecode."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path


def is_hidden(path: Path, root: Path) -> bool:
    """Whether ``path`` is hidden relative to ``root``, including under a hidden directory."""
    return any(part.startswith(".") for part in path.relative_to(root).parts)


def iter_source_files(root: Path, *, include_hidden: bool = False) -> Iterator[Path]:
    """Yield imported files in arbitrary order, skipping Python caches.

    Specification readers skip hidden bookkeeping by default. Verification can include hidden
    fixture files. A missing directory yields nothing.
    """
    if not root.is_dir():
        return
    for path in root.rglob("*"):
        if path.suffix in {".pyc", ".pyo"} or "__pycache__" in path.relative_to(root).parts:
            continue
        if path.is_file() and (include_hidden or not is_hidden(path, root)):
            yield path
