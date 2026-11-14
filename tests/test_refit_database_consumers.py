"""Refit resets the callers of a changed DATABASE operation, however the caller declares the call."""

from __future__ import annotations

from pathlib import Path

from test_database_operations import _PATTERNS, _declaration, _pattern

from drydock.build_plan import parse_build_plan
from drydock.database_contract import database_operation_fingerprints
from drydock.refit import _database_reset_ids

_ROW = "id date currency rate"


def _story(number: int, ident: str, implements: str, provides: str, depends: str = "") -> str:
    depends_line = f"depends_on:   {depends}\n" if depends else ""
    return (
        f"## story {number}: {ident}\n"
        f"id:           {ident}\n"
        f"summary:      {ident}\n"
        f"type:         {'foundational' if implements == 'DATABASE.md' else 'feature'}\n"
        "kind:         capability\n"
        f"phase:        {number}\n"
        f"block:        {number}\n"
        f"implements:   {implements}\n"
        f"{depends_line}"
        f"provides:     {provides}\n"
        "acceptance:   yes\n"
        "state: closed/implemented\n\n"
    )


def _header(consumes: str, body: str = "") -> str:
    return (
        "# FEATURE: Caller\n\n| Field | Value |\n|---|---|\n"
        f"| Provides | x |\n| Consumes | {consumes} |\n\n## Purpose\n\nCall it.\n{body}"
    )


def _shared(text: str) -> str:
    """FxRates declares every operation shared, owned by DATABASE.md."""
    return text.replace("| Owner | FEATURE-RateStorage.md |", "| Owner | DATABASE.md |").replace(
        "| Compatibility | unchanged |", "| Compatibility | rebuild |"
    )


def _target(tmp_path: Path) -> tuple[Path, Path]:
    blueprint = tmp_path / "blueprint"
    blueprint.mkdir()
    rebuild = {key: _shared(text) for key, text in _PATTERNS.items()}
    applied = _declaration(**rebuild)
    # Caller-visible change to rates.replace_rate only: its Output loses `rate`.
    changed = _declaration(**{
        **rebuild,
        "replace": _shared(
            _pattern(
                "FEATURE-RATE-004",
                "rates.replace_rate",
                "date currency rate",
                "id date currency",
                "`date`, `currency`",
                kind="upsert",
            )
        ),
    })
    (blueprint / "DATABASE.md").write_text(changed, encoding="utf-8")
    # FxRates 20261105.034406 F12: the Loader names its call only in the header row.
    (blueprint / "FEATURE-Loader.md").write_text(_header("rates.replace_rate"), encoding="utf-8")
    (blueprint / "FEATURE-Reader.md").write_text(_header("rates.list"), encoding="utf-8")
    (blueprint / "FEATURE-Cited.md").write_text(
        _header(
            "x.y",
            "\n## Database Interface\n\n- `FEATURE-RATE-004` — write: replace - supplies: "
            "`date`, `currency`, `rate` - returns: `id`\n",
        ),
        encoding="utf-8",
    )
    manifest = tmp_path / "MANIFEST.md"
    manifest.write_text(
        "# MANIFEST: Demo\nstate: approved\nblocks: 4\n\napplied_specs: |\n"
        f"  DATABASE.md sha256={'0' * 64} commit={'a' * 40} applied_by=block-1 "
        "applied_at=2026-11-13T00:00:00+00:00 "
        f"database_operations={database_operation_fingerprints(applied)}\n"
        + _story(1, "persistence", "DATABASE.md", "rates.replace_rate, rates.list")
        + _story(2, "loader", "FEATURE-Loader.md", "load")
        + _story(3, "reader", "FEATURE-Reader.md", "read")
        + _story(4, "cited", "FEATURE-Cited.md", "cite"),
        encoding="utf-8",
    )
    return manifest, blueprint


def test_header_consumer_of_a_changed_rebuild_operation_is_reset(tmp_path):
    manifest, blueprint = _target(tmp_path)

    reset = _database_reset_ids(parse_build_plan(manifest), blueprint)

    assert "loader" in reset
    assert "cited" in reset
    assert "reader" not in reset
    assert "persistence" in reset


def test_header_consumer_of_an_unchanged_operation_is_kept(tmp_path):
    manifest, blueprint = _target(tmp_path)
    (blueprint / "FEATURE-Loader.md").write_text(_header("rates.list"), encoding="utf-8")

    reset = _database_reset_ids(parse_build_plan(manifest), blueprint)

    assert "loader" not in reset
    assert "reader" not in reset
