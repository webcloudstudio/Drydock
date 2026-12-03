"""Tests for drydock refit — change ticket conformance."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from drydock.refit import (
    RefitResult,
    _assemble_refit_prompt,
    _find_block_boundaries,
    _parse_amends,
    _parse_parent_depends,
    _parse_refit_output,
    _patch_manifest,
    _resolve_ticket_deps,
    _split_manifest_blocks,
    refit_target,
)
from drydock.refit_transaction import RefitEnv

# ---------------------------------------------------------------------------
# Fake runner helpers
# ---------------------------------------------------------------------------


@dataclass
class FakeRun:
    ok: bool = True
    text: str = ""
    execution_id: str = "exec-fake"


def _fake_runner(response_text: str, *, ok: bool = True):
    """Return a runner that captures prompts and returns a canned response."""
    seen: list[str] = []

    def run(prompt, working_directory, **kwargs):
        seen.append(prompt)
        return FakeRun(ok=ok, text=response_text)

    run.seen = seen  # type: ignore[attr-defined]
    return run


AC = "=== AC T-1 ===\nIntent: x\nfrom product import f\nassert f() == 1\n=== END AC T-1 ===\n"
VERIFIED = RefitEnv(verifier=lambda check, target: "VALID")


def _make_response(ticket_filename: str, ticket_content: str, manifest_rows: str) -> str:
    return (
        f"=== changes/{ticket_filename} ===\n"
        f"{ticket_content}\n"
        f"=== END changes/{ticket_filename} ===\n\n"
        f"=== MANIFEST_ROWS ===\n"
        f"{manifest_rows}\n"
        f"=== END MANIFEST_ROWS ===\n"
    )


# ---------------------------------------------------------------------------
# _parse_amends
# ---------------------------------------------------------------------------


class TestParseAmends:
    def test_from_header_table(self):
        text = "# CHANGE: Test\n\n| Amends | FEATURE-Copy.md |\n"
        assert _parse_amends(text) == "FEATURE-Copy.md"

    def test_from_header_table_with_spaces(self):
        text = "| Field | Value |\n|---|---|\n| Amends      | FEATURE-Copy.md   |\n"
        assert _parse_amends(text) == "FEATURE-Copy.md"

    def test_from_bare_line(self):
        text = "Some content\nAmends: FEATURE-Copy.md\nMore content"
        assert _parse_amends(text) == "FEATURE-Copy.md"

    def test_missing_returns_none(self):
        text = "# CHANGE: Test\n\n| Version | 20260101 V1 |\n"
        assert _parse_amends(text) is None

    def test_empty_returns_none(self):
        assert _parse_amends("") is None


# ---------------------------------------------------------------------------
# _parse_parent_depends
# ---------------------------------------------------------------------------


class TestParseParentDepends:
    def test_extracts_comma_list(self):
        text = "| Depends On | DATABASE.md, ARCHITECTURE.md |\n"
        result = _parse_parent_depends(text)
        assert result == ["DATABASE.md", "ARCHITECTURE.md"]

    def test_single_dep(self):
        text = "| Depends On | DATABASE.md |\n"
        assert _parse_parent_depends(text) == ["DATABASE.md"]

    def test_no_field_returns_empty(self):
        assert _parse_parent_depends("| Version | 20260101 V1 |") == []

    def test_strips_whitespace(self):
        text = "| Depends On  |  DATABASE.md ,  ARCHITECTURE.md  |\n"
        result = _parse_parent_depends(text)
        assert result == ["DATABASE.md", "ARCHITECTURE.md"]


# ---------------------------------------------------------------------------
# _resolve_ticket_deps
# ---------------------------------------------------------------------------


class TestResolveTicketDeps:
    def test_prepends_parent_to_deps(self, tmp_path):
        blueprint = tmp_path / "blueprint"
        blueprint.mkdir()
        (blueprint / "FEATURE-Copy.md").write_text(
            "| Depends On | DATABASE.md, ARCHITECTURE.md |", encoding="utf-8"
        )
        result = _resolve_ticket_deps("FEATURE-Copy.md", blueprint)
        assert result == ["FEATURE-Copy.md", "DATABASE.md", "ARCHITECTURE.md"]

    def test_parent_not_in_deps_twice(self, tmp_path):
        blueprint = tmp_path / "blueprint"
        blueprint.mkdir()
        (blueprint / "FEATURE-Copy.md").write_text(
            "| Depends On | FEATURE-Copy.md, DATABASE.md |", encoding="utf-8"
        )
        result = _resolve_ticket_deps("FEATURE-Copy.md", blueprint)
        assert result.count("FEATURE-Copy.md") == 1

    def test_parent_absent_returns_amends_only(self, tmp_path):
        blueprint = tmp_path / "blueprint"
        blueprint.mkdir()
        result = _resolve_ticket_deps("FEATURE-Missing.md", blueprint)
        assert result == ["FEATURE-Missing.md"]

    def test_no_depends_on_in_parent(self, tmp_path):
        blueprint = tmp_path / "blueprint"
        blueprint.mkdir()
        (blueprint / "FEATURE-Copy.md").write_text("| Version | 20260101 V1 |", encoding="utf-8")
        result = _resolve_ticket_deps("FEATURE-Copy.md", blueprint)
        assert result == ["FEATURE-Copy.md"]


# ---------------------------------------------------------------------------
# _assemble_refit_prompt
# ---------------------------------------------------------------------------


class TestAssembleRefitPrompt:
    def test_contains_job_block_fields(self):
        assembly = _assemble_refit_prompt(
            "## Prompt body",
            ticket_filename="TICKET-001-Test.md",
            ticket_text="Amends: FEATURE-Copy.md\n\nDo the thing.",
            parent_filename="FEATURE-Copy.md",
            parent_text="# FEATURE: Copy\n\n| Version | 20260101 V1 |",
            resolved_deps=["FEATURE-Copy.md", "DATABASE.md"],
            today="2026-06-30",
        )
        rendered = assembly.rendered_text
        assert "TICKET_PATH: changes/TICKET-001-Test.md" in rendered
        assert "DATE: 2026-06-30" in rendered
        assert "AMENDS: FEATURE-Copy.md" in rendered
        assert "DEPENDS_ON: FEATURE-Copy.md, DATABASE.md" in rendered

    def test_declares_scope_and_omits_story_ids_when_absent(self):
        assembly = _assemble_refit_prompt(
            "## Prompt body",
            ticket_filename="TICKET-001-Test.md",
            ticket_text="Amends: FEATURE-Copy.md",
            parent_filename="FEATURE-Copy.md",
            parent_text="# FEATURE: Copy",
            resolved_deps=["FEATURE-Copy.md"],
            today="2026-06-30",
        )
        rendered = assembly.rendered_text
        assert "SCOPE: amending" in rendered
        assert "STORY_IDS" not in rendered

    def test_hands_back_declared_story_ids_so_reconforming_replaces_in_place(self):
        # refit_target reprocesses every ticket on every run. Without the declared ids the model
        # invents new ones and _patch_manifest appends duplicate stories instead of replacing.
        assembly = _assemble_refit_prompt(
            "## Prompt body",
            ticket_filename="TICKET-007-Mark-Read.md",
            ticket_text="Amends: DATABASE.md",
            parent_filename="DATABASE.md",
            parent_text="# DATABASE",
            resolved_deps=["DATABASE.md"],
            today="2026-08-06",
            scope="additive",
            declared_stories=("mark-read-schema", "mark-read-route"),
        )
        rendered = assembly.rendered_text
        assert "SCOPE: additive" in rendered
        assert "STORY_IDS: mark-read-schema, mark-read-route" in rendered

    def test_contains_ticket_content(self):
        assembly = _assemble_refit_prompt(
            "body",
            ticket_filename="TICKET-001-Test.md",
            ticket_text="Amends: FEATURE-Copy.md\nDo the thing.",
            parent_filename="FEATURE-Copy.md",
            parent_text="parent content here",
            resolved_deps=["FEATURE-Copy.md"],
            today="2026-06-30",
        )
        rendered = assembly.rendered_text
        assert "Do the thing." in rendered
        assert "parent content here" in rendered

    def test_empty_deps_shows_none(self):
        assembly = _assemble_refit_prompt(
            "body",
            ticket_filename="TICKET-001-Test.md",
            ticket_text="Amends: FEATURE-Copy.md",
            parent_filename="FEATURE-Copy.md",
            parent_text="",
            resolved_deps=[],
            today="2026-06-30",
        )
        assert "DEPENDS_ON: (none)" in assembly.rendered_text


# ---------------------------------------------------------------------------
# _parse_refit_output
# ---------------------------------------------------------------------------


class TestParseRefitOutput:
    def test_rows_only_reply_is_complete(self):
        """RS-17: Plan emits Manifest rows only; no ticket block is expected."""
        rows = "## story 1: Do thing\nid: ticket-001\nstate: pending"
        m, err = _parse_refit_output(f"=== MANIFEST_ROWS ===\n{rows}\n=== END MANIFEST_ROWS ===\n")
        assert m == rows and err is None

    def test_a_ticket_block_in_the_reply_is_ignored(self):
        text = _make_response("TICKET-001-Test.md", "# CHANGE: rewritten", "## story 1: X\nid: x")
        m, err = _parse_refit_output(text)
        assert m == "## story 1: X\nid: x" and err is None

    def test_error_block_sets_error(self):
        text = (
            "=== REFIT_ERROR.txt ===\n"
            "Error type: conflict\n"
            "Reason:\n- Ticket contradicts parent\n"
            "=== END REFIT_ERROR.txt ===\n"
        )
        m, err = _parse_refit_output(text)
        assert m is None and "conflict" in err

    def test_reply_without_rows_sets_error(self):
        for text in ("", _make_response("TICKET-001-Test.md", "# CHANGE: only", "")):
            m, err = _parse_refit_output(text)
            assert m is None and "MANIFEST_ROWS" in err


# ---------------------------------------------------------------------------
# _split_manifest_blocks / _find_block_boundaries / _patch_manifest
# ---------------------------------------------------------------------------


class TestSplitManifestBlocks:
    def test_splits_multiple_blocks(self):
        rows = (
            "## story 1: First\nid: first\nstate: pending\n\n"
            "## story 2: Second\nid: second\nstate: pending\n"
        )
        blocks = _split_manifest_blocks(rows)
        assert len(blocks) == 2
        assert any("first" in b for b in blocks)
        assert any("second" in b for b in blocks)

    def test_empty_returns_empty(self):
        assert _split_manifest_blocks("") == []


class TestFindBlockBoundaries:
    def test_finds_existing_block(self):
        text = "# MANIFEST: P\nstate: draft\n\n## story 1: Do thing\nid: do-thing\nstate: pending\n"
        bounds = _find_block_boundaries(text, "do-thing")
        assert bounds is not None
        start, end = bounds
        assert "do-thing" in text[start:end]

    def test_returns_none_for_missing_id(self):
        text = "## story 1: Do thing\nid: do-thing\nstate: pending\n"
        assert _find_block_boundaries(text, "nonexistent") is None


_MANIFEST_HEADER = (
    "# MANIFEST: TestProject\nupdated: 2026-06-30T00:00:00\nplan_hash: abc123\nstate: approved\n\n"
)


class TestPatchManifest:
    def test_appends_new_block(self, tmp_path):
        manifest = tmp_path / "MANIFEST.md"
        manifest.write_text(
            _MANIFEST_HEADER + "## story 1: Foundation\nid: foundation\nstate: closed/verified\n",
            encoding="utf-8",
        )
        new_rows = "## story 2: New thing\nid: new-thing\nstate: pending\n"
        _patch_manifest(manifest, new_rows)
        result = manifest.read_text(encoding="utf-8")
        assert "new-thing" in result
        assert "foundation" in result

    def test_replaces_pending_block(self, tmp_path):
        manifest = tmp_path / "MANIFEST.md"
        manifest.write_text(
            _MANIFEST_HEADER
            + "## story 1: Old summary\nid: ticket-001\nstate: pending\ninstructions: old\n",
            encoding="utf-8",
        )
        new_rows = "## story 1: New summary\nid: ticket-001\nstate: pending\ninstructions: new\n"
        _patch_manifest(manifest, new_rows)
        result = manifest.read_text(encoding="utf-8")
        assert "New summary" in result
        assert "Old summary" not in result

    def test_preserves_verified_block(self, tmp_path):
        manifest = tmp_path / "MANIFEST.md"
        manifest.write_text(
            _MANIFEST_HEADER + "## story 1: Done thing\nid: done-thing\nstate: closed/verified\n",
            encoding="utf-8",
        )
        new_rows = "## story 1: Done thing\nid: done-thing\nstate: pending\n"
        _patch_manifest(manifest, new_rows)
        result = manifest.read_text(encoding="utf-8")
        assert "closed/verified" in result

    def test_noop_when_manifest_absent(self, tmp_path):
        manifest = tmp_path / "MANIFEST.md"
        _patch_manifest(manifest, "## story 1: Thing\nid: thing\nstate: pending\n")
        assert not manifest.exists()

    def test_noop_when_rows_empty(self, tmp_path):
        manifest = tmp_path / "MANIFEST.md"
        original = _MANIFEST_HEADER + "## story 1: X\nid: x\nstate: pending\n"
        manifest.write_text(original, encoding="utf-8")
        _patch_manifest(manifest, "")
        assert manifest.read_text(encoding="utf-8") == original


# ---------------------------------------------------------------------------
# refit_target integration
# ---------------------------------------------------------------------------


def _make_target(tmp_path: Path, tickets: dict[str, str], parent_specs: dict[str, str]) -> Path:
    """Create a minimal target directory structure."""
    target = tmp_path / "targets" / "MyProject"
    target.mkdir(parents=True)
    blueprint = target / "blueprint"
    blueprint.mkdir()
    changes = blueprint / "changes"
    changes.mkdir()

    for name, content in tickets.items():
        (changes / name).write_text(content, encoding="utf-8")

    for name, content in parent_specs.items():
        (blueprint / name).write_text(content, encoding="utf-8")

    return target


class TestRefitTarget:
    def test_no_changes_dir_returns_empty_result(self, tmp_path, monkeypatch):
        target = tmp_path / "targets" / "MyProject"
        target.mkdir(parents=True)
        (target / "blueprint").mkdir()
        monkeypatch.setenv("DRYDOCK_WORKSPACE", str(tmp_path))

        result = refit_target(target, runner=_fake_runner(""))
        assert isinstance(result, RefitResult)
        assert result.items == []
        assert result.exit_code() == 0

    def test_unmatched_ticket_is_reported_as_failed(self, tmp_path, monkeypatch):
        monkeypatch.setenv("DRYDOCK_WORKSPACE", str(tmp_path))
        target = _make_target(
            tmp_path,
            tickets={"TICKET-001-Test.md": "# CHANGE: Test\n\nNo amends field here."},
            parent_specs={},
        )
        result = refit_target(target, runner=_fake_runner(""))
        assert len(result.items) == 1
        assert result.items[0].status == "failed"
        assert result.exit_code() == 1

    def test_raw_ticket_with_explicit_target_is_normalized(self, tmp_path, monkeypatch):
        monkeypatch.setenv("DRYDOCK_WORKSPACE", str(tmp_path))
        target = _make_target(
            tmp_path,
            tickets={
                "incoming.md": "---\nsummary: Add copy\namends: FEATURE-Copy.md\n---\n\nAdd copy.\n"
            },
            parent_specs={"FEATURE-Copy.md": "# FEATURE: Copy\n"},
        )
        runner = _fake_runner("")
        result = refit_target(target, runner=runner)
        normalized = list((target / "blueprint/changes").glob("TICKET-*.md"))
        assert result.exit_code() == 0
        assert [item.status for item in result.items] == ["proposed"]
        assert result.items[0].error == "no acceptance criteria"
        assert len(normalized) == 1  # Committed input survives; only READY work gets a story.
        assert runner.seen == []

    def test_failed_conformance_keeps_committed_ticket_and_writes_blocker(
        self, tmp_path, monkeypatch
    ):
        monkeypatch.setenv("DRYDOCK_WORKSPACE", str(tmp_path))
        target = _make_target(
            tmp_path,
            tickets={
                "incoming.md": (
                    f"---\nsummary: Add copy\namends: FEATURE-Copy.md\n---\n\nAdd copy.\n\n{AC}"
                )
            },
            parent_specs={"FEATURE-Copy.md": "# FEATURE: Copy\n"},
        )
        result = refit_target(target, runner=_fake_runner(""), env=VERIFIED)
        normalized = list((target / "blueprint/changes").glob("TICKET-*.md"))
        assert result.exit_code() == 1
        assert len(normalized) == 1
        blockers = (target / "BLOCKERS.md").read_text(encoding="utf-8")
        assert "empty output" in blockers
        from drydock.blockers import parse_blockers

        assert parse_blockers(blockers).owner == f"refit {target.name}"
        assert "- kind: decision\n" in blockers

    def test_conforms_ticket_and_patches_manifest(self, tmp_path, monkeypatch):
        monkeypatch.setenv("DRYDOCK_WORKSPACE", str(tmp_path))
        target = _make_target(
            tmp_path,
            tickets={
                "TICKET-001-AddCopy.md": (
                    "Amends: FEATURE-Copy.md\n\nAdd a copy button to the status screen.\n\n" + AC
                )
            },
            parent_specs={
                "FEATURE-Copy.md": (
                    "# FEATURE: Copy\n\n| Depends On | DATABASE.md |\n\n## Summary\n\nCopy feature."
                )
            },
        )
        manifest = target / "MANIFEST.md"
        manifest.write_text(
            _MANIFEST_HEADER + "## story 1: Foundation\nid: foundation\nstate: closed/verified\n",
            encoding="utf-8",
        )

        ticket_content = (
            "# CHANGE: AddCopy\n\n"
            "| Field | Value |\n"
            "|-------|-------|\n"
            "| Version | 20260630 V1 |\n"
            "| Amends | FEATURE-Copy.md |\n"
            "| Depends On | FEATURE-Copy.md, DATABASE.md |\n\n"
            "## Summary\n\nAdd a copy button.\n\n"
            "## Acceptance Criteria\n\n- Button is present.\n\n"
            "## Guardrails\n\n- None.\n\n"
            "## Questions\n\n- None.\n"
        )
        manifest_rows = (
            "## story 2: Add copy button\n"
            "id: ticket-001-add-copy\n"
            "summary: Add copy button to status screen.\n"
            "implements: changes/TICKET-001-AddCopy.md\n"
            "context: FEATURE-Copy.md, ARCHITECTURE.md\n"
            "depends: foundation\n"
            "instructions: |\n  Add the copy button per the change ticket.\n"
            "state: pending\n"
        )
        runner = _fake_runner(
            _make_response("TICKET-001-AddCopy.md", ticket_content, manifest_rows)
        )

        result = refit_target(target, runner=runner, env=VERIFIED)

        assert result.exit_code() == 0
        assert len(result.items) == 1
        assert result.items[0].status == "conformed"

        # The imported ticket is preserved; Refit writes a separate normalized ticket.
        normalized = [
            path
            for path in (target / "blueprint" / "changes").glob("TICKET-*.md")
            if "drydock_id:" in path.read_text(encoding="utf-8")
        ]
        assert len(normalized) == 1
        updated_ticket = normalized[0].read_text(encoding="utf-8")
        assert "drydock_amends: FEATURE-Copy.md" in updated_ticket
        assert "Add a copy button" in updated_ticket

        # Manifest should have the new story row
        updated_manifest = manifest.read_text(encoding="utf-8")
        assert "ticket-001-add-copy" in updated_manifest
        # Existing verified row preserved
        assert "foundation" in updated_manifest

    def test_llm_failure_sets_failed_status(self, tmp_path, monkeypatch):
        monkeypatch.setenv("DRYDOCK_WORKSPACE", str(tmp_path))
        target = _make_target(
            tmp_path,
            tickets={"TICKET-001-Test.md": "Amends: FEATURE-Copy.md\n\nSomething.\n\n" + AC},
            parent_specs={"FEATURE-Copy.md": "| Version | 20260101 V1 |"},
        )
        result = refit_target(target, runner=_fake_runner("", ok=False), env=VERIFIED)
        assert result.exit_code() == 1
        assert result.items[0].status == "failed"

    def test_llm_error_block_sets_failed_status(self, tmp_path, monkeypatch):
        monkeypatch.setenv("DRYDOCK_WORKSPACE", str(tmp_path))
        target = _make_target(
            tmp_path,
            tickets={"TICKET-001-Test.md": "Amends: FEATURE-Copy.md\n\nSomething.\n\n" + AC},
            parent_specs={"FEATURE-Copy.md": "| Version | 20260101 V1 |"},
        )
        error_response = (
            "=== REFIT_ERROR.txt ===\n"
            "Error type: missing-information\n"
            "Reason:\n- Cannot process\n"
            "=== END REFIT_ERROR.txt ===\n"
        )
        result = refit_target(target, runner=_fake_runner(error_response), env=VERIFIED)
        assert result.exit_code() == 1
        assert result.items[0].status == "failed"


# ---------------------------------------------------------------------------
# drift reconciliation
# ---------------------------------------------------------------------------


def _drift_manifest(db_hash: str, screen_hash: str) -> str:
    return f"""# MANIFEST: TestProject
state: approved
applied_specs: |
  DATABASE.md sha256={db_hash} commit=- applied_by=foundation applied_at=2026-07-01
  SCREEN-A.md sha256={screen_hash} commit=- applied_by=screen-a applied_at=2026-07-01

## story 1: Foundation
id: foundation
implements: DATABASE.md
state: closed/verified

## story 2: Screen A
id: screen-a
implements: SCREEN-A.md
context: DATABASE_compact.md
depends: foundation
state: closed/verified

## story 3: Unrelated
id: unrelated
implements: OTHER.md
state: closed/verified
"""


def _make_drift_target(
    tmp_path: Path,
    *,
    db_content: str = "db\n",
    screen_content: str = "screen\n",
    tickets: dict[str, str] | None = None,
) -> Path:
    import hashlib

    target = _make_target(
        tmp_path,
        tickets=tickets or {},
        parent_specs={"DATABASE.md": db_content, "SCREEN-A.md": screen_content},
    )
    db_hash = hashlib.sha256(b"db\n").hexdigest()
    screen_hash = hashlib.sha256(b"screen\n").hexdigest()
    (target / "MANIFEST.md").write_text(_drift_manifest(db_hash, screen_hash), encoding="utf-8")
    return target


class TestDriftReconciliation:
    def test_no_drift_leaves_manifest_untouched(self, tmp_path, monkeypatch):
        monkeypatch.setenv("DRYDOCK_WORKSPACE", str(tmp_path))
        target = _make_drift_target(tmp_path)
        original = (target / "MANIFEST.md").read_text(encoding="utf-8")

        result = refit_target(target, runner=_fake_runner(""))
        assert result.resets == []
        assert result.drift_errors == []
        assert result.exit_code() == 0
        assert (target / "MANIFEST.md").read_text(encoding="utf-8") == original

    def test_invalid_manifest_is_restored_and_refit_reruns_once(self, tmp_path, monkeypatch):
        import drydock.refit as refit_module

        monkeypatch.setenv("DRYDOCK_WORKSPACE", str(tmp_path))
        target = _make_drift_target(tmp_path, screen_content="screen changed\n")
        answers = iter(["block numbers are not contiguous", None])
        monkeypatch.setattr(refit_module, "manifest_problem", lambda path: next(answers))

        result = refit_target(target, runner=_fake_runner(""))

        assert result.exit_code() == 0
        assert len(result.resets) == 1
        assert next(answers, "spent") == "spent"

    def test_manifest_invalid_twice_restores_it_and_blocks(self, tmp_path, monkeypatch):
        import pytest

        import drydock.refit as refit_module
        from drydock.blockers import INVALID_MANIFEST, read_blockers
        from drydock.errors import SpecificationError

        monkeypatch.setenv("DRYDOCK_WORKSPACE", str(tmp_path))
        target = _make_drift_target(tmp_path, screen_content="screen changed\n")
        original = (target / "MANIFEST.md").read_text(encoding="utf-8")
        monkeypatch.setattr(refit_module, "manifest_problem", lambda path: "not contiguous")

        with pytest.raises(SpecificationError, match="invalid MANIFEST.md twice"):
            refit_target(target, runner=_fake_runner(""))

        assert (target / "MANIFEST.md").read_text(encoding="utf-8") == original
        blockers = read_blockers(target)
        assert blockers.blockers[0].blocker_class == INVALID_MANIFEST
        assert blockers.source == "drydock refit MyProject"
        assert "not contiguous" in blockers.blockers[0].error

    def test_ordinary_drift_resets_cascade_without_ticket(self, tmp_path, monkeypatch):
        from drydock.build_plan import parse_build_plan

        monkeypatch.setenv("DRYDOCK_WORKSPACE", str(tmp_path))
        target = _make_drift_target(tmp_path, screen_content="screen changed\n")

        result = refit_target(target, runner=_fake_runner(""))
        assert result.exit_code() == 0
        assert result.drift_errors == []
        assert len(result.resets) == 1
        reset = result.resets[0]
        assert reset.path == "SCREEN-A.md"
        assert not reset.foundational
        assert set(reset.reset_ids) == {"screen-a"}

        plan = parse_build_plan(target / "MANIFEST.md")
        states = {b.block_id: b.state for b in plan.blocks}
        assert states["screen-a"] == "pending"
        assert states["foundation"] == "closed/verified"
        assert states["unrelated"] == "closed/verified"
        assert "SCREEN-A.md" not in plan.applied_specs
        assert "DATABASE.md" in plan.applied_specs

    def test_direct_blueprint_drift_creates_no_ticket(self, tmp_path, monkeypatch):
        from drydock.build_plan import parse_build_plan

        monkeypatch.setenv("DRYDOCK_WORKSPACE", str(tmp_path))
        target = _make_drift_target(tmp_path, screen_content="screen changed\n")
        result = refit_target(target, runner=_fake_runner(""))
        assert result.exit_code() == 0
        assert list((target / "blueprint/changes").glob("TICKET-*.md")) == []
        plan = parse_build_plan(target / "MANIFEST.md")
        assert plan.by_id()["screen-a"].state == "pending"

    def test_feature_blueprint_comment_creates_one_context_ticket(self, tmp_path, monkeypatch):
        import hashlib

        from drydock.build_plan import parse_build_plan

        monkeypatch.setenv("DRYDOCK_WORKSPACE", str(tmp_path))
        target = _make_target(
            tmp_path,
            tickets={},
            parent_specs={
                "FEATURE-Order.md": "# FEATURE: Order\n\n<!-- Add export to the order view. -->\n"
            },
        )
        blueprint = target / "blueprint"
        old = "# FEATURE: Order\n"
        manifest = target / "MANIFEST.md"
        manifest.write_text(
            "# MANIFEST: Test\nstate: approved\napplied_specs: |\n"
            f"  FEATURE-Order.md sha256={hashlib.sha256(old.encode()).hexdigest()} "
            "commit=- applied_by=orders applied_at=2026-09-12\n\n"
            "## story 1: Orders\nid: orders\nimplements: FEATURE-Order.md\n"
            "state: closed/verified\n",
            encoding="utf-8",
        )

        result = refit_target(target, runner=_fake_runner(""))

        assert result.exit_code() == 0
        tickets = list((blueprint / "changes").glob("TICKET-*.md"))
        assert len(tickets) == 1
        content = tickets[0].read_text(encoding="utf-8")
        assert "drydock_source: blueprint-comment" in content
        plan = parse_build_plan(manifest)
        assert plan.by_id()["orders"].state == "pending"
        assert f"changes/{tickets[0].name}" in plan.by_id()["orders"].fields["context"]

    def test_foundational_drift_without_ticket_resets_its_consumers(self, tmp_path, monkeypatch):
        from drydock.build_plan import parse_build_plan

        monkeypatch.setenv("DRYDOCK_WORKSPACE", str(tmp_path))
        target = _make_drift_target(tmp_path, db_content="db changed\n")

        result = refit_target(target, runner=_fake_runner(""))
        assert result.exit_code() == 0
        assert result.drift_errors == []
        assert len(result.resets) == 1
        reset = result.resets[0]
        assert reset.path == "DATABASE.md"
        assert reset.foundational
        assert set(reset.reset_ids) == {"foundation", "screen-a"}

        plan = parse_build_plan(target / "MANIFEST.md")
        states = {b.block_id: b.state for b in plan.blocks}
        assert states["foundation"] == "pending"
        assert states["screen-a"] == "pending"
        assert states["unrelated"] == "closed/verified"
        assert "DATABASE.md" not in plan.applied_specs
        assert "SCREEN-A.md" not in plan.applied_specs

    def test_foundational_drift_with_active_ticket_stops_explicitly(self, tmp_path, monkeypatch):
        from drydock.build_plan import parse_build_plan

        monkeypatch.setenv("DRYDOCK_WORKSPACE", str(tmp_path))
        ticket_content = "Amends: DATABASE.md\n\nAllow null in a column."
        target = _make_drift_target(
            tmp_path,
            db_content="db changed\n",
            tickets={"TICKET-001-NullColumn.md": ticket_content + "\n\n" + AC},
        )
        manifest_rows = (
            "## story 4: Null column change\n"
            "id: ticket-001-null-column\n"
            "implements: changes/TICKET-001-NullColumn.md\n"
            "state: pending\n"
        )
        runner = _fake_runner(
            _make_response("TICKET-001-NullColumn.md", ticket_content, manifest_rows)
        )

        result = refit_target(target, runner=runner, env=VERIFIED)
        assert result.exit_code() == 1
        assert "Selected-ticket integration requires explicit selection" in result.drift_errors[0]
        assert result.resets == []
        plan = parse_build_plan(target / "MANIFEST.md")
        assert plan.by_id()["foundation"].state == "closed/verified"
        assert "DATABASE.md" in plan.applied_specs

    def _run(self, tmp_path, monkeypatch, result_items, resets=()):
        import argparse

        from drydock import cli
        from drydock.refit import RefitItem, RefitResult

        target_dir = tmp_path / "targets" / "widget"
        target_dir.mkdir(parents=True, exist_ok=True)
        monkeypatch.setattr(cli, "_stream_stdout", lambda *a, **k: None, raising=False)
        monkeypatch.setattr("drydock.config.require_target_dir", lambda _t: target_dir)
        monkeypatch.setattr("drydock.config.get_workspace", lambda: tmp_path)
        monkeypatch.setattr("drydock.config.get_model", lambda _m: "model")
        monkeypatch.setattr("drydock.config.get_llm_provider", lambda _p: "fake")
        monkeypatch.setattr(
            "drydock.refit.refit_target",
            lambda *a, **k: RefitResult(
                target_dir=target_dir,
                items=[RefitItem(ticket=target_dir / t, status=s) for t, s in result_items],
                resets=list(resets),
            ),
        )
        args = argparse.Namespace(Target="widget", sources=False, relineage=False)
        cli.cmd_refit(args)
        return target_dir

    def _ladder(self, target_dir):
        from drydock.project_status import read_status, record_status

        for label in ("PLAN CREATED", "BUILT", "SCORE AC", "SCORE RELEASE"):
            record_status(target_dir, label, passed=True)
        return read_status

    def test_a_conform_voids_every_state_above_the_plan(self, tmp_path, monkeypatch, capsys):
        target_dir = self._run(tmp_path, monkeypatch, [("T-1.md", "conformed")])
        read_status = self._ladder(target_dir)
        self._run(tmp_path, monkeypatch, [("T-1.md", "conformed")])
        capsys.readouterr()

        assert [e.label for e in read_status(target_dir)] == ["PLAN CREATED"]

    def test_a_refit_that_conformed_nothing_voids_nothing(self, tmp_path, monkeypatch, capsys):
        target_dir = self._run(tmp_path, monkeypatch, [])
        read_status = self._ladder(target_dir)
        self._run(tmp_path, monkeypatch, [("T-1.md", "skipped-no-amends")])
        capsys.readouterr()

        assert [e.label for e in read_status(target_dir)] == [
            "PLAN CREATED",
            "BUILT",
            "SCORE AC",
            "SCORE RELEASE",
        ]


def test_blueprint_without_contract_resets_owner_not_dependents(tmp_path):
    from drydock.build_plan import parse_build_plan
    from drydock.refit import owner_reset_ids

    manifest = tmp_path / "MANIFEST.md"
    manifest.write_text(
        """# MANIFEST: Demo
state: approved
blocks: 2

## story 1: History
id: history
implements: HISTORY.md
state: closed/verified

## story 2: Tests
id: tests
implements: TESTS.md
depends: history
state: closed/verified
""",
        encoding="utf-8",
    )
    assert owner_reset_ids(parse_build_plan(manifest), "HISTORY.md") == ("history",)


def test_failed_conformance_reports_restored_manifest(tmp_path, monkeypatch):
    monkeypatch.setenv("DRYDOCK_WORKSPACE", str(tmp_path))
    target = _make_drift_target(
        tmp_path,
        screen_content="screen changed\n",
        tickets={"incoming.md": "---\namends: DATABASE.md\n---\n\nChange database.\n\n" + AC},
    )
    before = (target / "MANIFEST.md").read_bytes()
    result = refit_target(target, runner=_fake_runner(""), env=VERIFIED)
    assert result.exit_code() == 1
    assert result.rolled_back
    assert result.resets
    assert (target / "MANIFEST.md").read_bytes() == before


def test_cli_reports_rolled_back_work_and_retained_revision(tmp_path, monkeypatch, capsys):
    import argparse

    from drydock import cli
    from drydock.refit import RefitItem, RefitReset

    target = tmp_path / "targets/widget"
    target.mkdir(parents=True)
    monkeypatch.setattr("drydock.config.require_target_dir", lambda _: target)
    monkeypatch.setattr("drydock.config.get_workspace", lambda: tmp_path)
    monkeypatch.setattr("drydock.config.get_model", lambda _: "model")
    monkeypatch.setattr("drydock.config.get_llm_provider", lambda _: "fake")
    monkeypatch.setattr(
        "drydock.refit.refit_target",
        lambda *a, **k: RefitResult(
            target_dir=target,
            items=[RefitItem(target / "ticket.md", "conformed", "id")],
            resets=[RefitReset("SCREEN.md", False, ("home",))],
            drift_errors=["blocked"],
            revisions=[("blueprint/SCREEN.md", 2)],
            rolled_back=True,
        ),
    )
    voided = []
    monkeypatch.setattr("drydock.project_status.void_above", lambda *a: voided.append(a))
    assert cli.cmd_refit(argparse.Namespace(Target="widget", sources=False, relineage=False)) == 1
    out = capsys.readouterr().out
    assert "[rolled back]" in out
    assert "blocks -> rolled back" in out
    assert "0 conformed" in out and "0 reset" in out
    assert "[revision]" in out and "[blocked]" in out
    assert voided == [(target, "PLAN REPAIRED")]


# ---------------------------------------------------------------------------
# DATABASE change sets (RS-14)
# ---------------------------------------------------------------------------

_DATABASE = (Path(__file__).parent / "fixtures/changeset/DATABASE.md").read_text()
_RATES = (
    "## `rates`\n\n| Field | Type | Notes |\n|-------|------|-------|\n"
    "| date | TEXT NOT NULL | d |\n| currency | TEXT NOT NULL | c |\n| rate | TEXT NOT NULL | r |\n"
    "| source | TEXT NOT NULL DEFAULT 'ECB' | s |\n| id | INTEGER PK | k |\n\n"
    "- UNIQUE (date, currency)\n- INDEX (currency, date)\n"
)
_STORE_AC = (
    "=== AC rates-source-default ===\nIntent: stored rates default to ECB.\n"
    "from persistence.testing import db_session\nassert db_session\n"
    "=== END AC rates-source-default ===\n"
)


def _change_set_reply(sql: str, *, ac: str = _STORE_AC, extra: str = "") -> str:
    """A ``refit_change_set`` reply: SQL and store acceptance (``extra`` is ignored noise)."""
    return (
        f"## Change Set\n\n```sql\n{sql}\n```\n\n{extra}"
        f"## Programmatic Acceptance\n\n{ac or '- None.'}\n"
    )


_DB_ROWS = (
    "## story 2: Source\nid: ticket-001-source\nsummary: s\n"
    "implements: changes/TICKET-001-Source.md\ncontext: DATABASE.md\ndepends: foundation\n"
    "instructions: |\n  do it\nstate: pending\n"
)


def _role_runner(change_sets: list[str], conform: str):
    """Answer the change set step from ``change_sets`` in order and the Plan step with ``conform``.

    Records ``(role, prompt, show_text, ticket text at call time)`` for every call.
    """
    import re

    calls: list[tuple[str, str, bool, str]] = []

    def run(prompt, working_directory, **kwargs):
        name = re.search(r"changes/(TICKET-\d+-[A-Za-z0-9-]+\.md)", prompt)
        ticket = Path(working_directory) / "changes" / name.group(1) if name else None
        role = "change-set" if "## Change set job" in prompt else "conform"
        snapshot = ticket.read_text() if ticket is not None and ticket.is_file() else ""
        calls.append((role, prompt, kwargs.get("show_text", True), snapshot))
        if role == "change-set":
            count = sum(1 for call in calls if call[0] == "change-set")
            return FakeRun(text=change_sets[min(count, len(change_sets)) - 1])
        return FakeRun(text=conform.replace("TICKET-001-Source.md", name.group(1)))

    run.calls = calls  # type: ignore[attr-defined]
    return run


def _db_target(tmp_path, monkeypatch):
    monkeypatch.setenv("DRYDOCK_WORKSPACE", str(tmp_path))
    target = _make_target(
        tmp_path,
        tickets={"TICKET-001-Source.md": "Amends: DATABASE.md\n\nAdd a source column.\n\n" + AC},
        parent_specs={"DATABASE.md": _DATABASE},
    )
    (target / "MANIFEST.md").write_text(
        _MANIFEST_HEADER + "## story 1: Foundation\nid: foundation\nstate: closed/verified\n",
        encoding="utf-8",
    )
    return target


GOOD_SQL = "ALTER TABLE rates ADD COLUMN source TEXT NOT NULL DEFAULT 'ECB';"
_CONFORM = _make_response("TICKET-001-Source.md", "# CHANGE: Source\n", _DB_ROWS)


def _ticket(target: Path) -> Path:
    return next(
        p
        for p in (target / "blueprint/changes").glob("TICKET-*.md")
        if "drydock_id:" in p.read_text()
    )


def _authored(text: str) -> str:
    return "\n".join(line for line in text.splitlines() if not line.startswith("drydock_status:"))


def test_change_set_is_written_before_verify_and_plan_never_edits_it(tmp_path, monkeypatch):
    """RS-16: Write -> Verify -> Plan. The contract is derived from the SQL, never the model.

    R09 failed when the model wrote `Compatibility | changed: output adds `source``. A model
    contract section is now ignored: Drydock dry-runs the SQL and writes the delta itself.
    """
    from drydock.refit import version_preflight

    target = _db_target(tmp_path, monkeypatch)
    bogus = (
        "## Contract Changes\n\n```markdown\n### FEATURE-ECB-001 — x\n\n| Field | Value |\n"
        "|---|---|\n| Compatibility | output adds `source` |\n```\n\n"
    )
    runner = _role_runner([_change_set_reply(GOOD_SQL, extra=bogus)], _CONFORM)
    result = refit_target(target, runner=runner, env=VERIFIED)

    assert result.exit_code() == 0, result.items
    assert [call[0] for call in runner.calls] == ["change-set", "conform"]
    assert [call[2] for call in runner.calls] == [False, False]
    text = _ticket(target).read_text()
    assert "output adds" not in text
    assert "| Compatibility | rebuild |" in text
    assert "| source | TEXT NOT NULL DEFAULT 'ECB' |" in text
    assert text.count("| source | str |") == 3  # get, list and upsert return the whole row
    assert "rates-source-default" in text
    # Plan saw the finished ticket and changed nothing a reader authored.
    assert "## Contract Changes" in runner.calls[1][3]
    assert _authored(runner.calls[1][3]) == _authored(text)
    assert "source" not in (target / "blueprint/DATABASE.md").read_text().split("## `rates`")[1]
    version_preflight(target, VERIFIED)  # the drydock build gate (RS-15 failure)
    # The change set is the only migration record; the per-operation ledger is gone.
    assert not (target / "blueprint/migrations").exists()


def test_change_set_without_store_ac_is_retried_with_the_refusal(tmp_path, monkeypatch):
    target = _db_target(tmp_path, monkeypatch)
    runner = _role_runner(
        [_change_set_reply(GOOD_SQL, ac=""), _change_set_reply(GOOD_SQL)], _CONFORM
    )
    result = refit_target(target, runner=runner, env=VERIFIED)
    assert result.exit_code() == 0, result.items
    assert [call[0] for call in runner.calls] == ["change-set", "change-set", "conform"]
    retry = runner.calls[1][1]
    assert "Your previous reply was refused" in retry and "=== AC <label> ===" in retry


def test_change_set_with_an_omitted_ac_terminator_is_repaired_not_retried(tmp_path, monkeypatch):
    target = _db_target(tmp_path, monkeypatch)
    unterminated = _STORE_AC.replace("=== END AC rates-source-default ===\n", "")
    runner = _role_runner([_change_set_reply(GOOD_SQL, ac=unterminated)], _CONFORM)
    result = refit_target(target, runner=runner, env=VERIFIED)
    assert result.exit_code() == 0, result.items
    assert [call[0] for call in runner.calls] == ["change-set", "conform"]
    assert "=== END AC rates-source-default ===" in _ticket(target).read_text()


def test_broken_change_set_sql_fails_after_one_retry_and_nothing_is_planned(tmp_path, monkeypatch):
    target = _db_target(tmp_path, monkeypatch)
    bad = _change_set_reply("ALTER TABLE rates ADD COLUMN source TEXT NOT NULL DEFAULT ECB x;")
    runner = _role_runner([bad, bad], _CONFORM)
    result = refit_target(target, runner=runner, env=VERIFIED)
    assert result.exit_code() == 1
    assert [call[0] for call in runner.calls] == ["change-set", "change-set"]
    error = next(item.error for item in result.items if item.status == "failed") or ""
    assert "change set SQL failed" in error and "quote string literals" in error
    assert "## Change Set" not in _ticket(target).read_text()


def test_a_written_change_set_is_rederived_without_a_model_call(tmp_path, monkeypatch):
    """A ticket already carrying SQL and acceptance only has its contract derived again."""
    target = _db_target(tmp_path, monkeypatch)
    ticket = target / "blueprint/changes/TICKET-001-Source.md"
    ticket.write_text(ticket.read_text() + "\n" + _change_set_reply(GOOD_SQL))
    runner = _role_runner([], _CONFORM)
    result = refit_target(target, runner=runner, env=VERIFIED)
    assert result.exit_code() == 0, result.items
    assert [call[0] for call in runner.calls] == ["conform"]
    assert "| Compatibility | rebuild |" in _ticket(target).read_text()


def test_change_set_without_its_own_ac_cannot_borrow_a_siblings_verdict(tmp_path, monkeypatch):
    """RS-16: a migration is proved by its own store AC, never by a sibling's behavior AC."""
    import drydock.refit_ticket as refit_ticket
    from drydock.refit_ticket import verify_ticket

    target = tmp_path / "T"
    (target / "blueprint/changes").mkdir(parents=True)
    (target / "blueprint/DATABASE.md").write_text(_DATABASE)
    ticket = target / "blueprint/changes/TICKET-001-X-DATABASE.md"
    ticket.write_text("---\ndrydock_id: TICKET-001\ndrydock_amends: DATABASE.md\n---\n\n# X\n")
    monkeypatch.setattr(refit_ticket, "_split_sibling_with_criteria", lambda path: path)
    state, reason = verify_ticket(ticket, target, VERIFIED)
    assert state == "PROPOSED" and "change set not written" in reason
    ticket.write_text(ticket.read_text() + f"\n## Change Set\n\n```sql\n{GOOD_SQL}\n```\n")
    state, reason = verify_ticket(ticket, target, VERIFIED)
    assert state == "PROPOSED" and "its own store acceptance" in reason


def test_a_split_ticket_waits_for_an_unready_sibling(tmp_path, monkeypatch):
    """Plan schedules a split request's tickets together (the feature needs its schema)."""
    import drydock.refit as refit

    changes = tmp_path / "T/blueprint/changes"
    changes.mkdir(parents=True)

    def ticket(number: int, owner: str) -> Path:
        path = changes / f"TICKET-00{number}-Src-{owner}.md"
        path.write_text(
            f"---\ndrydock_id: TICKET-00{number}\ndrydock_subject: s\ndrydock_description: d\n"
            "drydock_create_dtm: 2026-11-17T00:00:00+00:00\n"
            "drydock_source_dtm: 2026-11-17T00:00:00+00:00\ndrydock_source: ticket-file\n"
            f"drydock_source_ref: src.md#abc@{owner}.md\ndrydock_amends: {owner}.md\n"
            "drydock_kind: blueprint\ndrydock_operation: change\ndrydock_status: pending\n"
            f"drydock_blueprint_id: id-{number}\ndrydock_core_id: core-{number}\n"
            f"drydock_request_id: req-{number}\n---\n\n## Change\n\nx\n"
        )
        return path

    database, feature = ticket(4, "DATABASE"), ticket(5, "FEATURE-API-Rates")

    class Stub:
        integrated: set = set()
        readiness = {"id-4": {"state": "PROPOSED"}, "id-5": {"state": "READY_TO_BUILD"}}

        def id_at_path(self, rel):
            return "id-4" if "DATABASE" in rel else "id-5"

    monkeypatch.setattr(refit.Registry, "load", staticmethod(lambda target: Stub()))
    kept, held = refit._hold_unready_split_siblings(
        tmp_path / "T", [feature], {"id-4": "rates-source-default is not verified"}
    )
    assert kept == [] and held[0].status == "proposed"
    assert database.name in held[0].error and "rates-source-default" in held[0].error
    Stub.readiness["id-4"] = {"state": "READY_TO_BUILD"}
    assert refit._hold_unready_split_siblings(tmp_path / "T", [feature], {})[0] == [feature]


def test_plan_reply_with_rows_only_conforms_and_leaves_the_ticket_as_verified(
    tmp_path, monkeypatch
):
    """RS-17: R04 failed when the Plan prompt demanded a ticket rewrite from absent inputs.

    Plan now returns Manifest rows only; a ticket block in a reply is ignored, never written.
    """
    monkeypatch.setenv("DRYDOCK_WORKSPACE", str(tmp_path))
    target = _make_target(
        tmp_path,
        tickets={"TICKET-001-Copy.md": "Amends: FEATURE-X.md\n\nAdd copy.\n\n" + AC},
        parent_specs={"FEATURE-X.md": "# FEATURE: X\n\n## Behavior\n\nx\n"},
    )
    (target / "MANIFEST.md").write_text(
        _MANIFEST_HEADER
        + "## story 1: X\nid: x\nimplements: FEATURE-X.md\nstate: closed/verified\n",
        encoding="utf-8",
    )
    rows = (
        "## story 2: Copy\nid: ticket-001-copy\nsummary: s\nimplements: changes/TICKET-001-Copy.md\n"
        "context: FEATURE-X.md\ndepends: x\ninstructions: |\n  add copy\nstate: pending\n"
    )
    seen: list[str] = []

    def run(prompt, working_directory, **kwargs):
        seen.append(_authored(_ticket(target).read_text()))
        reply = f"=== MANIFEST_ROWS ===\n{rows}=== END MANIFEST_ROWS ===\n"
        if len(seen) > 1:
            return FakeRun(text=reply)
        return FakeRun(
            text=f"=== changes/{_ticket(target).name} ===\n# CHANGE: rewritten\n"
            f"=== END changes/{_ticket(target).name} ===\n" + reply
        )

    result = refit_target(target, runner=run, env=VERIFIED)
    assert result.exit_code() == 0, result.items
    assert "rewritten" not in _ticket(target).read_text()
    assert _authored(_ticket(target).read_text()) == seen[0]
    assert "id: ticket-001-copy" in (target / "MANIFEST.md").read_text()
