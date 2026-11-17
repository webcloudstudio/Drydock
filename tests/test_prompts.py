"""Tests for the prompt loader and the YAML frontmatter contract."""

from __future__ import annotations

from pathlib import Path

import pytest

from drydock.errors import DrydockError
from drydock.prompts import REQUIRED_FIELDS, load_prompt, parse_frontmatter, render_inputs


class TestParseFrontmatter:
    def test_parses_scalars_and_body(self):
        meta, body = parse_frontmatter(
            "---\nname: x\ndescription: a thing\nversion: 2\n---\nhello body\n"
        )
        assert meta == {"name": "x", "description": "a thing", "version": "2"}
        assert body == "hello body"

    def test_strips_quotes_and_ignores_comments(self):
        meta, _ = parse_frontmatter("---\n# a comment\nname: 'quoted'\n---\nbody")
        assert meta["name"] == "quoted"

    def test_missing_block_raises(self):
        with pytest.raises(DrydockError, match="frontmatter"):
            parse_frontmatter("no frontmatter here")

    def test_non_key_value_line_raises(self):
        with pytest.raises(DrydockError, match="key: value"):
            parse_frontmatter("---\nname: x\njust a line\n---\nbody")


class TestLoadPrompt:
    @pytest.mark.parametrize(
        ("prompt_name", "expected_name"),
        (
            ("rigging_compact_contracts", "rigging_compact_contracts"),
            ("rigging_compact_architecture", "rigging_compact_architecture"),
            ("rigging_compact_database", "rigging_compact_database"),
        ),
    )
    def test_loads_role_based_rigging_compact_prompts_with_required_fields(
        self, prompt_name, expected_name
    ):
        prompt = load_prompt(prompt_name)
        assert prompt.name == expected_name
        for field in REQUIRED_FIELDS:
            assert prompt.meta.get(field), f"missing required field {field!r}"
        assert prompt.body  # non-empty body

    def test_unknown_prompt_raises(self):
        with pytest.raises(DrydockError, match="prompt not found"):
            load_prompt("does_not_exist")

    def test_uat_diagnostic_reviews_assumptions_and_requires_explicit_repair_scope(self):
        prompt = load_prompt("uat_diagnostic")

        assert prompt.name == "uat_diagnostic"
        assert "Default scope is investigation" in prompt.body
        assert "explicit request to repair supplies that authorization" in prompt.body
        assert "result.json" in prompt.body
        assert "evidence/llm.jsonl" in prompt.body
        assert "LINEAGE.json" in prompt.body
        assert "specification-contaminated" in prompt.body
        assert "### Assumptions Review" in prompt.body
        assert "### Root Cause" in prompt.body
        assert "design/skills/ddk-uat.md" in prompt.body
        assert "write no other file" in prompt.body
        assert "A failed run always" in prompt.body
        assert "Reporting Defect" in prompt.body

    def test_uat_diagnostic_fixes_gates_in_order_with_downstream_proof_and_replay(self):
        body = " ".join(load_prompt("uat_diagnostic").body.split())

        assert "### Gates" in body and "### Run history" in body
        assert "earliest failing gate only" in body
        assert "every deterministic consumer after it" in body
        assert "not a reply written against the validator" in body
        assert "stop patching" in body
        assert "## Replay of the Failing Step" in body
        assert "Never run `drydock uat`" in body

    def test_missing_required_field_raises(self, tmp_path, monkeypatch):
        (tmp_path / "broken.md").write_text("---\nname: broken\n---\nbody", encoding="utf-8")
        monkeypatch.setattr("drydock.prompts.get_prompts_root", lambda: tmp_path)
        with pytest.raises(DrydockError, match="missing required frontmatter"):
            load_prompt("broken")


class TestInputTokens:
    def test_no_inputs_row_yields_empty_tuple(self):
        assert load_prompt("rigging_compact_contracts").input_tokens == ()

    def test_analyze_inputs_are_ordered_compass_first(self):
        tokens = load_prompt("analyze").input_tokens
        assert tokens == (
            "COMPASS.md",
            "ANALYZE_COMPASS.md",
            "BLOCKERS.md",
            "SEA_TRIALS.md",
            "EXISTING_SPIKES",
            "RIGGING_MANIFEST",
            "IMPORTED_SOURCES",
        )

    def test_analyze_prompt_keeps_questions_out_of_analysis_markdown(self):
        prompt = load_prompt("analyze")
        analysis_contract = prompt.body.split("=== BEGIN ARTIFACT ANALYSIS.md ===", 1)[1].split(
            "=== END ARTIFACT ===", 1
        )[0]

        assert "## Questions" not in analysis_contract
        assert "### Tuning Options" not in analysis_contract
        assert "questions live only in `discovery-*.json`" in prompt.body

    def test_analyze_sizes_stories_in_agile_points(self):
        body = load_prompt("analyze").body
        normalized = " ".join(body.split())

        assert "1 to 5 story points" in normalized
        assert "releasable on its own" in normalized
        assert "a story has no token dimension" in normalized

    def test_analyze_asks_about_high_story_counts_instead_of_capping(self):
        """A high count is a granularity signal for the Commander, never a refusal."""
        body = load_prompt("analyze").body
        normalized = " ".join(body.split())

        assert "discovery-story-count.json" in normalized
        assert "never drop, merge, or withhold stories" in normalized
        assert "never cap the list" in normalized

    def test_render_inputs_emits_in_token_order(self):
        renderers = {
            "A": lambda: ["a-section"],
            "B": lambda: ["b-section"],
            "C": lambda: ["c-section"],
        }
        assert render_inputs(["C", "A", "B"], renderers) == [
            "c-section",
            "a-section",
            "b-section",
        ]

    def test_render_inputs_skips_unknown_and_empty(self):
        renderers = {
            "PRESENT": lambda: ["here"],
            "ABSENT": lambda: [],  # conditional input that resolved to nothing
        }
        assert render_inputs(["UNKNOWN", "ABSENT", "PRESENT"], renderers) == ["here"]

    def test_plan_create_inputs_are_ordered_compass_first(self):
        tokens = load_prompt("plan_create").input_tokens
        assert tokens[0] == "COMPASS.md"
        assert tokens == (
            "COMPASS.md",
            "TECHNOLOGY_STACK.md",
            "PLAN_COMPASS.md",
            "ANALYSIS.md",
            "SEA_TRIALS.md",
            "STORY_GUIDANCE.json",
            "ACCEPTANCE.json",
            "SOUNDINGS.md",
            "BLOCKERS.md",
            "QUESTIONNAIRES",
            "DECISIONS.json",
            "MANIFEST_CONTRACT.md",
            "BLUEPRINTS_CONTRACT.md",
            "TYPED_SPEC",
        )

    def test_plan_create_makes_each_acceptance_check_repeat_its_imports(self):
        body = load_prompt("plan_create").body

        assert "Every `=== AC <id> ===` block is a standalone Python script" in body
        assert (
            "every block that calls `subprocess.run` contains its own `import subprocess`" in body
        )

    def test_plan_create_makes_each_acceptance_check_create_its_own_state(self):
        # Regression shape from LayersTesting 20261020.161323: a valid-load criterion named an
        # account and category it never created, so a correct loader rejected it with exit 3.
        prompt = load_prompt("plan_create")
        plan = " ".join(prompt.body.split())
        contract_path = prompt.path.parent / "BLUEPRINTS_CONTRACT.md"
        contract = " ".join(contract_path.read_text(encoding="utf-8").split())

        assert "Every `=== AC <id> ===` block creates the state it depends on." in plan
        assert "**Every check creates the state it depends on.**" in contract

    def test_plan_create_makes_each_setup_call_assert_success(self):
        # Regression shape from LayersTesting 20261020.183046: setup asserted that loading the
        # valid staged `sources/seed_categories.csv` exits 1, so a correct loader failed the check.
        prompt = load_prompt("plan_create")
        plan = " ".join(prompt.body.split())
        contract_path = prompt.path.parent / "BLUEPRINTS_CONTRACT.md"
        contract = " ".join(contract_path.read_text(encoding="utf-8").split())

        for text in (plan, contract):
            assert "Every setup call asserts the success its source declares" in text
            assert "A setup call that expects failure creates nothing" in text

    def test_plan_create_preserves_commander_owned_story_ids(self):
        body = " ".join(load_prompt("plan_create").body.split())

        assert "Each entry's `id` is an exact story id" in body
        assert "preserve its id verbatim in `TOPOLOGY.md`" in body
        assert "Do not emit or amend `STORY_GUIDANCE.json`" in body
        assert "Do not emit or amend it either" in body

    def test_plan_create_distinguishes_commander_guidance_from_derived(self):
        """Provenance is the authority boundary; the prompt must state both sides of it."""
        body = " ".join(load_prompt("plan_create").body.split())

        assert '`"provenance": "commander"` is binding' in body
        assert '`"provenance": "plan"` was derived' in body

    def test_plan_create_declares_the_graph_and_leaves_ordering_to_drydock(self):
        body = load_prompt("plan_create").body

        # The Manifest is the single work graph; no separate ordering file is emitted.
        assert "BUILD_COMPASS" not in body
        assert "implemented by exactly one story." in body
        # Authorship versus verification: the model declares, Drydock orders, blocks, serializes.
        assert "Do not sort the stories." in body
        assert "Never emit `block:` or `stack_mode:`" in body
        assert "Drydock computes everything positional" in body

    def test_plan_create_declares_the_story_taxonomy(self):
        body = load_prompt("plan_create").body

        assert "`foundational`, `service`, or `feature`" in body
        assert "no `spike` or `ac` story type" in body
        assert "Story count is not capped" in body
        assert "`Phase` is never a Blueprint header field" in body

    def test_plan_create_sizes_stories_in_agile_points_not_tokens(self):
        """A story is sized by Agile judgement. Tokens are a property of its block."""
        body = load_prompt("plan_create").body
        normalized = " ".join(body.split())

        assert "**1 to 5 story points**" in normalized
        assert "releasable on its own" in normalized
        assert "A story has no token dimension" in normalized
        # The superseded framing invited a model to treat capacity as a decomposition boundary.
        assert "implement and verify in a single pass" not in normalized

    def test_plan_create_uses_analysis_decomposition_as_default_work_breakdown(self):
        body = load_prompt("plan_create").body
        normalized = " ".join(body.split())

        assert "completed planning decomposition and the default work breakdown" in normalized
        assert "Preserve their proposed story boundaries and mapped" in normalized
        assert "split, merge, move, replace, or reorder the affected scope" in normalized
        assert "resolve source requirements using the declared precedence" in normalized
        assert "source content is not authoritative" not in normalized
        assert "planning seed, not as the final artifact" not in normalized

    def test_build_prompt_requires_dependency_verification_before_install(self):
        body = load_prompt("build").body

        assert "verify each package name" in body
        assert "fail explicitly" in body
        assert "instead of installing it" in body
        assert "`uv`" in body


def test_uat_diagnosis_ledger_defines_every_outcome_it_uses():
    ledger = (
        Path(__file__).resolve().parent.parent / "design" / "skills" / "ddk-uat.md"
    ).read_text(encoding="utf-8")
    rows = [line for line in ledger.splitlines() if line.startswith("| 2")]
    header = ledger.split("| Date |")[0]

    assert rows
    for row in rows:
        cells = [cell.strip() for cell in row.strip("|").split("|")]
        assert len(cells) == 10, row
        assert f"`{cells[-1]}`" in header, row


def test_planning_checks_structured_cli_output_as_state():
    body = " ".join(load_prompt("plan_create").body.split())
    assert "parse stdout with the format's standard library parser" in body
    assert "Exit zero alone proves only that the command ran" in body
    assert "compare parsed field values with the fixture paths" in body
    assert "Print captured output for diagnosis, never assert on it" not in body


class TestRefitAmendedSectionsContract:
    """RS-06 validator; RS-17: the Plan prompt asks for Manifest rows from inputs it supplies."""

    def test_plan_prompt_asks_only_for_rows_from_supplied_inputs(self):
        body = load_prompt("refit").body
        contract = body.split("## Output contract", 1)[1].split("## Manifest rows", 1)[0]
        assert "=== MANIFEST_ROWS ===" in contract
        assert "{TICKET_PATH} ===" not in contract  # no ticket rewrite block
        # Inputs the assembly never injects may not be named as requirements (R04 refusal).
        for absent in ("BLUEPRINTS_CONTRACT", "MANIFEST_CONTRACT", "## Amended Sections"):
            assert absent not in body
        assert "never a reason to refuse" in body
        assert "missing-information" not in body

    def test_amended_section_must_exist_in_parent(self):
        from drydock.change_ticket import validate_amended_sections
        from drydock.errors import SpecificationError

        parent = "# FEATURE: X\n\n## Behavior\n\ntext\n"
        validate_amended_sections(["Behavior"], amends="X.md", parent_text=parent)
        with pytest.raises(SpecificationError):
            validate_amended_sections(["Invented"], amends="X.md", parent_text=parent)
