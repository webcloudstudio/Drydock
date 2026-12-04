"""``drydock diagnose``: evidence collection, verification, confirmation, and every exit path.

No test spends a model call or touches a terminal: the runner and the confirmer are injected.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import pytest

from drydock.decisions import load_decisions, render_commander_guidance
from drydock.diagnose_apply import resolve
from drydock.diagnose_command import _report_outcome, parse_mode
from drydock.diagnose_console import Style
from drydock.diagnose_evidence import collect
from drydock.diagnose_report import assemble, render_report, verify, write_report
from drydock.errors import UsageError, write_error_record
from drydock.patch import parse_amendments
from drydock.prompts import load_prompt

# ── fixtures ─────────────────────────────────────────────────────────────────────────

STATUS_ROWS = [
    {"label": "INITIALIZED", "result": "pass", "at": "2026-08-21T17:07:00.000+00:00"},
    {"label": "IMPORTED", "result": "pass", "at": "2026-08-21T17:10:00.000+00:00"},
    {"label": "ANALYZED", "result": "pass", "at": "2026-08-21T17:12:00.000+00:00"},
    {
        "label": "PLAN CREATED",
        "result": "fail",
        "at": "2026-08-21T19:18:00.000+00:00",
        "detail": "malformed batch",
        "attempts": 3,
    },
    {"label": "PLAN REPAIRED", "result": "pass", "at": "2026-08-21T19:25:00.000+00:00"},
    {"label": "BUILT", "result": "pass", "at": "2026-08-22T00:36:00.000+00:00"},
    {
        "label": "SCORE AC",
        "result": "fail",
        "at": "2026-08-22T02:01:00.000+00:00",
        "detail": "programmatic acceptance failed: 6 of 45",
        "attempts": 7,
    },
]

GOOD_ANSWER = """### Root Cause

`SCORE AC` stopped the run at `blueprint/FEATURE-Lexer.md:41`.
Governed-input defect: the criteria do not name the assertion they run.

### Details

- `SCORECARD.md:5` — `PASS 39 FAIL 6`.
- Not a defect: `PLAN CREATED` failed and `PLAN REPAIRED` answered it.
- Not a defect: the seven attempts at `SCORE AC` are one failure retried.

### Commander Feedback Requested

None.

### Repair Proposal

#### 1. Require every criterion to name its assertion

File: `PLAN_COMPASS.md`
Why: Six criteria failed because the assertion was implicit.

```diff
--- a/PLAN_COMPASS.md
+++ b/PLAN_COMPASS.md
@@ -1,3 +1,5 @@
 # Plan Compass

 Rules that govern planning.
+
+Every acceptance criterion must name the assertion it runs.
```

#### 2. A diff that cannot apply

File: `COMPASS.md`
Why: deliberately wrong, to prove verification.

```diff
--- a/COMPASS.md
+++ b/COMPASS.md
@@ -1,2 +1,3 @@
 lines that do not exist
 nor these
+added
```
"""


@dataclass
class FakeRun:
    """Stand-in for an LlmResult — never spends API credits."""

    ok: bool = True
    text: str = GOOD_ANSWER
    execution_id: str = "exec-fake"


def fake_runner(text: str = GOOD_ANSWER, *, ok: bool = True):
    seen: list[str] = []

    def run(prompt, working_directory, **kwargs):
        seen.append(prompt)
        return FakeRun(ok=ok, text=text)

    run.seen = seen  # type: ignore[attr-defined]
    return run


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    """A Target that planned, repaired, built, and then failed acceptance."""
    ws = tmp_path / "ws"
    target = ws / "targets" / "Demo"
    target.mkdir(parents=True)
    (ws / "logs").mkdir(parents=True)

    (target / "PROJECT_STATUS.jsonl").write_text(
        "\n".join(json.dumps(row) for row in STATUS_ROWS) + "\n", encoding="utf-8"
    )
    (target / "PLAN_COMPASS.md").write_text(
        "# Plan Compass\n\nRules that govern planning.\n", encoding="utf-8"
    )
    (target / "COMPASS.md").write_text("# Compass\n\nProject intent.\n", encoding="utf-8")
    (target / "ANALYZE_COMPASS.md").write_text("# Analyze Compass\n\nRules.\n", encoding="utf-8")
    (target / "MANIFEST.md").write_text(
        "# Manifest\n\n### story-one\n\n### story-two\n", encoding="utf-8"
    )
    (target / "SCORECARD.md").write_text(
        "# Scorecard: Demo\n\n## Acceptance\n\nPASS 39 FAIL 6\n", encoding="utf-8"
    )
    (ws / "logs" / "history.jsonl").write_text(
        "\n".join(
            json.dumps(row)
            for row in [
                {
                    "command": "drydock init Demo",
                    "time": "2026-08-21 17:07",
                    "return_code": 0,
                    "argv": ["init", "Demo"],
                    "stamp": "20260821.170700.000Z",
                },
                {
                    "command": "drydock score ac Demo",
                    "time": "2026-08-22 02:01",
                    "return_code": 1,
                    "argv": ["score", "ac", "Demo"],
                    "stamp": "20260822.020100.000Z",
                    "transcript": "logs/20260822.020100.000Z_Demo_score-ac_codex.log",
                },
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    (ws / "logs" / "20260822.020100.000Z_Demo_score-ac_codex.log").write_text(
        "running acceptance\nFAIL lexer-core-syntax\n", encoding="utf-8"
    )
    return ws


@pytest.fixture
def bundle(workspace: Path):
    return collect("Demo", workspace, workspace / "targets" / "Demo")


# ── evidence ─────────────────────────────────────────────────────────────────────────


def test_bundle_names_the_live_stop_not_the_repaired_one(bundle):
    assert bundle.stop is not None
    assert bundle.stop.milestone == "SCORE"
    assert bundle.stop.classification == "programmatic acceptance failed"
    assert [entry.label for entry in bundle.superseded] == ["PLAN CREATED"]


def test_bundle_collects_the_failed_command_transcript(bundle):
    assert bundle.transcripts
    assert "FAIL lexer-core-syntax" in bundle.transcripts[0].text


def test_bundle_reads_every_amendable_file(bundle):
    from drydock.diagnose_evidence import AMENDABLE

    assert {excerpt.name for excerpt in bundle.governed} == set(AMENDABLE)


def test_bundle_reports_absent_evidence_rather_than_inventing_it(workspace):
    bare = workspace / "targets" / "Bare"
    bare.mkdir()
    empty = collect("Bare", workspace, bare)
    assert "SCORECARD.md" in empty.missing
    assert empty.stop is None
    assert all(row.state == "not run" for row in empty.ladder)


def test_bundle_survives_a_corrupt_status_file(workspace):
    target = workspace / "targets" / "Demo"
    (target / "PROJECT_STATUS.jsonl").write_text("{ not json\n", encoding="utf-8")
    result = collect("Demo", workspace, target)
    assert result.stop is None
    assert all(row.state == "not run" for row in result.ladder)


def test_bundle_survives_a_truncated_scorecard(workspace):
    target = workspace / "targets" / "Demo"
    (target / "SCORECARD.md").write_text("# Scorecard\n\n> **FAI", encoding="utf-8")
    assert collect("Demo", workspace, target).scorecard is not None


def test_ladder_notes_come_from_target_artifacts(bundle):
    analyzed = next(row for row in bundle.ladder if row.milestone == "ANALYZE")
    assert analyzed.note == "2 stories"


# ── prompt assembly ──────────────────────────────────────────────────────────────────


def test_prompt_carries_the_deterministic_facts_and_the_amendable_files(bundle):
    text = assemble(bundle, load_prompt("diagnose_report").body).rendered_text
    assert "SCORE" in text
    assert "Superseded failures" in text
    assert "PLAN CREATED" in text
    assert "PLAN_COMPASS.md" in text
    assert "Rules that govern planning." in text


def test_prompt_numbers_the_amendable_lines_so_a_diff_can_apply(bundle):
    text = assemble(bundle, load_prompt("diagnose_report").body).rendered_text
    assert "    1\t# Plan Compass" in text


# ── verification ─────────────────────────────────────────────────────────────────────


def test_a_conforming_answer_verifies_and_keeps_only_applicable_diffs(bundle):
    diagnosis = verify(GOOD_ANSWER, bundle)
    assert diagnosis.ok
    assert [item.file for item in diagnosis.amendments] == ["PLAN_COMPASS.md"]
    assert [item.file for item in diagnosis.unapplicable] == ["COMPASS.md"]
    assert "does not apply" in diagnosis.unapplicable[0].rejection


def test_a_missing_section_is_a_contract_violation(bundle):
    diagnosis = verify(GOOD_ANSWER.replace("### Details", "### Notes"), bundle)
    assert not diagnosis.ok
    assert any("Details" in problem for problem in diagnosis.problems)


def test_an_amendment_against_a_forbidden_file_is_never_offered(bundle):
    answer = GOOD_ANSWER.replace("File: `PLAN_COMPASS.md`", "File: `src/drydock/cli.py`")
    diagnosis = verify(answer, bundle)
    assert diagnosis.amendments == ()
    assert "not an amendable file" in diagnosis.unapplicable[0].rejection


def test_prose_without_a_diff_is_not_an_amendment():
    assert parse_amendments("#### 1. Do something\n\nFile: `COMPASS.md`\nWhy: because.\n") == ()


# ── the report ───────────────────────────────────────────────────────────────────────


def test_report_carries_every_section_and_the_log_paths(bundle):
    diagnosis = verify(GOOD_ANSWER, bundle)
    text = render_report(bundle, diagnosis, stamp="20260830.120000.000Z")
    for heading in ("Root Cause", "Details", "Commander Feedback Requested", "Log Files"):
        assert f"## {heading}" in text
    assert "## Stage Ladder" in text
    assert "[FAIL] SCORE" in text
    assert "programmatic acceptance failed" in text


def test_report_shows_the_rejected_amendment_rather_than_hiding_it(bundle):
    text = render_report(bundle, verify(GOOD_ANSWER, bundle), stamp="x")
    assert "### Not Offered" in text
    assert "COMPASS.md" in text


def test_a_malformed_answer_is_still_written_with_the_raw_text(bundle):
    diagnosis = verify("the model said something else entirely", bundle)
    text = render_report(bundle, diagnosis, stamp="x")
    assert "**MALFORMED**" in text
    assert "## Contract Violations" in text
    assert "the model said something else entirely" in text


def test_write_report_writes_both_surfaces_in_the_target_root(bundle):
    written = write_report(bundle, verify(GOOD_ANSWER, bundle), stamp="20260830.120000.000Z")
    assert written.markdown.name == "DIAGNOSE_20260830.120000.000Z.md"
    assert written.html.name == "DIAGNOSE_20260830.120000.000Z.html"
    # The Target root, beside SCORECARD.md and MANIFEST.md — not a subdirectory.
    assert written.markdown.parent == bundle.target_dir
    assert written.html.parent == bundle.target_dir
    assert written.markdown.is_file() and written.html.is_file()


# ── confirmation and application ─────────────────────────────────────────────────────


def test_confirming_an_amendment_edits_the_file(bundle, workspace):
    target = workspace / "targets" / "Demo"
    diagnosis = verify(GOOD_ANSWER, bundle)
    outcome = resolve(diagnosis.amendments, target, mode="confirm", confirm=lambda _: True)
    assert outcome.changed_files == ("PLAN_COMPASS.md",)
    assert "must name the assertion" in (target / "PLAN_COMPASS.md").read_text(encoding="utf-8")


def test_declining_leaves_the_file_alone_and_records_a_decision(bundle, workspace):
    target = workspace / "targets" / "Demo"
    before = (target / "PLAN_COMPASS.md").read_text(encoding="utf-8")
    diagnosis = verify(GOOD_ANSWER, bundle)
    outcome = resolve(diagnosis.amendments, target, mode="confirm", confirm=lambda _: False)

    assert outcome.applied == ()
    assert (target / "PLAN_COMPASS.md").read_text(encoding="utf-8") == before
    recorded = json.loads((target / "DECISIONS.json").read_text(encoding="utf-8"))
    assert recorded[0]["origin"] == "diagnose"
    assert recorded[0]["status"] == "recommended"


def test_apply_mode_asks_nothing(bundle, workspace):
    target = workspace / "targets" / "Demo"

    def never(question):
        raise AssertionError("--apply must not prompt")

    outcome = resolve(verify(GOOD_ANSWER, bundle).amendments, target, mode="apply", confirm=never)
    assert len(outcome.applied) == 1


def _diagnose_records(target: Path) -> list[dict]:
    path = target / "DECISIONS.json"
    if not path.is_file():
        return []
    rows = json.loads(path.read_text(encoding="utf-8"))
    return [row for row in rows if row["origin"] == "diagnose"]


def test_apply_mode_logs_each_unreviewed_change(bundle, workspace):
    target = workspace / "targets" / "Demo"
    resolve(verify(GOOD_ANSWER, bundle).amendments, target, mode="apply", report_path=Path("R.md"))

    (row,) = _diagnose_records(target)
    assert row["title"].startswith("Applied without review: ")
    assert row["blueprint"] == "PLAN_COMPASS.md"
    assert row["status"] == "recommended"
    assert row["description"].startswith("drydock diagnose --apply changed PLAN_COMPASS.md. ")
    assert row["description"].endswith("Report: R.md")


def test_an_unreviewed_change_is_never_commander_guidance(bundle, workspace):
    target = workspace / "targets" / "Demo"
    resolve(verify(GOOD_ANSWER, bundle).amendments, target, mode="apply")

    decisions = load_decisions(target / "DECISIONS.json")
    assert not any(decision.is_human_authored for decision in decisions)
    assert render_commander_guidance(decisions) == ""


def test_an_applied_change_replaces_its_declined_proposal(bundle, workspace):
    target = workspace / "targets" / "Demo"
    amendments = verify(GOOD_ANSWER, bundle).amendments
    resolve(amendments, target, mode="none")
    resolve(amendments, target, mode="apply")

    (row,) = _diagnose_records(target)
    assert row["title"].startswith("Applied without review: ")


def test_a_confirmed_change_is_not_logged(bundle, workspace):
    target = workspace / "targets" / "Demo"
    resolve(verify(GOOD_ANSWER, bundle).amendments, target, mode="confirm", confirm=lambda _: True)
    assert _diagnose_records(target) == []


def test_outcome_names_the_review_log_only_for_unreviewed_changes(bundle, workspace):
    target = workspace / "targets" / "Demo"
    outcome = resolve(verify(GOOD_ANSWER, bundle).amendments, target, mode="apply")
    for unreviewed in (True, False):
        lines: list[str] = []
        _report_outcome(outcome, "Demo", target, Path("R.md"), lines.append, unreviewed=unreviewed)
        assert any("Logged them for review" in line for line in lines) is unreviewed


def test_no_apply_mode_changes_nothing_and_records_everything(bundle, workspace):
    target = workspace / "targets" / "Demo"
    before = (target / "PLAN_COMPASS.md").read_text(encoding="utf-8")
    outcome = resolve(verify(GOOD_ANSWER, bundle).amendments, target, mode="none")

    assert outcome.applied == ()
    assert len(outcome.declined) == 1
    assert (target / "PLAN_COMPASS.md").read_text(encoding="utf-8") == before
    assert (target / "DECISIONS.json").is_file()


def test_recording_the_same_amendment_twice_files_it_once(bundle, workspace):
    target = workspace / "targets" / "Demo"
    amendments = verify(GOOD_ANSWER, bundle).amendments
    resolve(amendments, target, mode="none")
    resolve(amendments, target, mode="none")
    assert len(json.loads((target / "DECISIONS.json").read_text(encoding="utf-8"))) == 1


def test_recording_preserves_decisions_another_command_wrote(bundle, workspace):
    target = workspace / "targets" / "Demo"
    (target / "DECISIONS.json").write_text(
        json.dumps([
            {
                "id": "build-existing",
                "type": "text",
                "severity": "low",
                "origin": "build",
                "status": "open",
                "title": "Pre-existing",
            }
        ]),
        encoding="utf-8",
    )
    resolve(verify(GOOD_ANSWER, bundle).amendments, target, mode="none")
    ids = [row["id"] for row in json.loads((target / "DECISIONS.json").read_text(encoding="utf-8"))]
    assert "build-existing" in ids
    assert len(ids) == 2


# ── the command ──────────────────────────────────────────────────────────────────────


def test_contradictory_flags_are_a_usage_error():
    with pytest.raises(UsageError):
        parse_mode(apply_all=True, no_apply=True)


@pytest.mark.parametrize(
    ("apply_all", "no_apply", "expected"),
    [(False, False, "confirm"), (True, False, "apply"), (False, True, "none")],
)
def test_flags_map_to_modes(apply_all, no_apply, expected):
    assert parse_mode(apply_all=apply_all, no_apply=no_apply) == expected


def _run(workspace, monkeypatch, **kwargs):
    import drydock.config as config
    import drydock.diagnose_command as command

    monkeypatch.setattr(config, "get_workspace", lambda: workspace)
    monkeypatch.setattr(config, "get_target_directory", lambda: workspace / "targets")
    monkeypatch.setattr(command, "_provider_unavailable", lambda llm=None: "")
    printed: list[str] = []
    kwargs.setdefault("runner", fake_runner())
    kwargs.setdefault("style", Style(width=1000))
    result = command.run(out=printed.append, **kwargs)
    return result, "\n".join(printed)


def test_run_prints_the_ladder_before_diagnosing(workspace, monkeypatch):
    result, output = _run(workspace, monkeypatch, target="Demo", mode="none")
    assert output.index("DRYDOCK DIAGNOSE · Demo") < output.index("[FAIL] SCORE")
    assert output.index("[FAIL] SCORE") < output.index("── Diagnosing ")
    assert "✗ Drydock failed at SCORE — programmatic acceptance failed" in output
    assert result.report_path is not None


def test_run_prints_the_findings_before_the_report_paths(workspace, monkeypatch):
    result, output = _run(workspace, monkeypatch, target="Demo", mode="none")
    assert "Governed-input defect: the criteria do not name the assertion they run." in output
    assert "· `PLAN CREATED` failed and `PLAN REPAIRED` answered it." in output
    assert output.index("Not defects") < output.index("`PLAN CREATED` failed")
    assert "1. Require every criterion to name its assertion\n     PLAN_COMPASS.md  +2 -0" in output
    assert output.index("── Root Cause ") < output.index(f"Markdown  {result.report_path}")


def test_run_exits_one_while_a_live_failure_stands(workspace, monkeypatch):
    result, _ = _run(workspace, monkeypatch, target="Demo", mode="none")
    assert result.exit_code == 1


def test_an_unknown_target_names_the_command_that_creates_it(workspace, monkeypatch):
    result, output = _run(workspace, monkeypatch, target="Nope", mode="none")
    assert result.exit_code == 2
    assert "drydock init Nope" in output


def test_a_malformed_diagnosis_names_the_rerun(workspace, monkeypatch):
    result, output = _run(
        workspace, monkeypatch, target="Demo", mode="none", runner=fake_runner("nonsense")
    )
    assert result.exit_code == 1
    assert "Diagnosis incomplete" in output
    assert output.index("── Raw Model Answer ") < output.index("\nnonsense")
    assert output.rstrip().endswith("Next: drydock diagnose Demo")
    assert result.report_path.is_file()


def test_a_provider_failure_still_names_a_next_step(workspace, monkeypatch):
    result, output = _run(
        workspace, monkeypatch, target="Demo", mode="none", runner=fake_runner(ok=False, text="")
    )
    assert result.exit_code == 1
    assert "Next: drydock diagnose Demo" in output


@pytest.mark.parametrize(
    "classification",
    [
        "provider rate limit",
        "provider error",
        "context/token limit",
        "execution environment unavailable",
        "execution security policy blocked",
    ],
)
def test_recorded_deterministic_failure_skips_the_llm(workspace, monkeypatch, classification):
    target = workspace / "targets" / "Demo"
    write_error_record(
        target,
        command="build",
        phase="BUILD",
        classification=classification,
        detail="The prior build already established the failure.",
        recovery="Correct the condition before rerunning the build.",
    )
    runner = fake_runner()
    result, output = _run(workspace, monkeypatch, target="Demo", mode="apply", runner=runner)
    assert result.exit_code == 1
    assert runner.seen == []
    assert "Diagnosis Not Run" in output
    assert classification in output
    assert "No LLM call was made." in output
    assert "Correct the condition before rerunning the build." in output
    assert "after completing the required action, run: drydock build Demo" in output


def test_a_missing_provider_is_reported_as_setup_not_diagnosis(workspace, monkeypatch):
    import drydock.config as config
    import drydock.diagnose_command as command

    monkeypatch.setattr(config, "get_workspace", lambda: workspace)
    monkeypatch.setattr(config, "get_target_directory", lambda: workspace / "targets")
    monkeypatch.setattr(command, "_provider_unavailable", lambda llm=None: "no agent installed")
    printed: list[str] = []
    result = command.run("Demo", out=printed.append)
    assert result.exit_code == 2
    assert "drydock config set llm-provider" in "\n".join(printed)


def test_no_apply_reports_where_the_amendments_went(workspace, monkeypatch):
    result, output = _run(workspace, monkeypatch, target="Demo", mode="none")
    assert "Recorded 1 declined amendment(s)" in output
    assert "drydock diagnose Demo --apply" in output


def test_confirm_mode_applies_what_the_operator_accepts(workspace, monkeypatch):
    asked: list[str] = []

    def accept(question: str) -> bool:
        asked.append(question)
        return True

    result, output = _run(workspace, monkeypatch, target="Demo", mode="confirm", confirm=accept)
    assert "✓ Applied 1 amendment(s) to PLAN_COMPASS.md" in output
    # The operator sees the diff before being asked to apply it.
    assert "Amendment 1 of 1" in asked[0]
    assert "+Every acceptance criterion must name the assertion it runs." in asked[0]
    assert asked[0].endswith("Apply? [y/N] ")
    target = workspace / "targets" / "Demo"
    assert "must name the assertion" in (target / "PLAN_COMPASS.md").read_text(encoding="utf-8")


# ── Blueprint repair ─────────────────────────────────────────────────────────────────

SCREEN_A = "# SCREEN-A\nShows the list.\nNo filters.\n"

BLUEPRINT_ANSWER = """### Root Cause

`BUILD` blocked `screen-a`: `blueprint/SCREEN-A.md:2` leaves the empty list unspecified.

### Details

- `MANIFEST.md` — `screen-a` is `blocked/questions`.

### Commander Feedback Requested

None.

### Repair Proposal

#### 1. Specify the empty list state

File: `SCREEN-A.md`
Why: the build could not infer the empty state.

```diff
--- a/blueprint/SCREEN-A.md
+++ b/blueprint/SCREEN-A.md
@@ -1,3 +1,4 @@
 # SCREEN-A
 Shows the list.
 No filters.
+An empty list shows "No items".
```

#### 2. Patch an imported source

File: `blueprint/sources/raw.md`
Why: never allowed.

```diff
--- a/blueprint/sources/raw.md
+++ b/blueprint/sources/raw.md
@@ -1 +1,2 @@
 raw
+more
```

#### 3. Patch a Blueprint the diagnosis never read

File: `blueprint/OTHER.md`
Why: not a failing block's Blueprint.

```diff
--- a/blueprint/OTHER.md
+++ b/blueprint/OTHER.md
@@ -1 +1,2 @@
 other
+more
```
"""


@pytest.fixture
def repairable(workspace: Path) -> Path:
    """The Demo workspace with a blocked screen whose Blueprint a repair can specify."""
    import hashlib

    target = workspace / "targets" / "Demo"
    blueprint = target / "blueprint"
    (blueprint / "sources").mkdir(parents=True)
    (blueprint / "SCREEN-A.md").write_text(SCREEN_A, encoding="utf-8")
    (blueprint / "SCREEN-A_compact.md").write_text("stale compact\n", encoding="utf-8")
    (blueprint / "OTHER.md").write_text("other\n", encoding="utf-8")
    (blueprint / "sources" / "raw.md").write_text("raw\n", encoding="utf-8")
    other_hash = hashlib.sha256(b"other\n").hexdigest()
    (target / "MANIFEST.md").write_text(
        f"""# MANIFEST: Demo
state: approved
applied_specs: |
  OTHER.md sha256={other_hash} commit=- applied_by=unrelated applied_at=2026-07-01

## story 1: Foundation
id: foundation
implements: ARCHITECTURE.md
state: closed/verified

## story 2: Screen A
id: screen-a
implements: SCREEN-A.md
depends: foundation
state: blocked/questions

## story 3: Screen B
id: screen-b
implements: SCREEN-B.md
depends: screen-a
state: closed/verified

## story 4: Unrelated
id: unrelated
implements: OTHER.md
state: closed/verified
""",
        encoding="utf-8",
    )
    return workspace


def test_parsed_blueprint_path_keeps_its_directory():
    section = BLUEPRINT_ANSWER.split("### Repair Proposal", 1)[1]
    assert [item.file for item in parse_amendments(section)][1] == "blueprint/sources/raw.md"


def test_bundle_carries_only_the_failing_blocks_blueprints(repairable):
    bundle = collect("Demo", repairable, repairable / "targets" / "Demo")
    assert [excerpt.name for excerpt in bundle.blueprints] == ["blueprint/SCREEN-A.md"]
    text = assemble(bundle, load_prompt("diagnose_report").body).rendered_text
    assert "    2\tShows the list." in text


def _failed_database_story(target: Path) -> None:
    (target / "blueprint" / "DATABASE.md").write_text("# DATABASE: Demo\n", encoding="utf-8")
    manifest = target / "MANIFEST.md"
    manifest.write_text(
        manifest.read_text(encoding="utf-8")
        + "\n## story 5: Database\nid: database\nimplements: DATABASE.md\nstate: closed/failed\n",
        encoding="utf-8",
    )


def test_spec_kit_binding_keeps_its_database_owner_out_of_repairs(repairable):
    """ReadingList_speckit 20261204.004437: diagnose amended the pinned DATABASE.md and the next
    build refused `Spec Kit work owner changed outside Refit` (RLS-005)."""
    target = repairable / "targets" / "Demo"
    _failed_database_story(target)
    (target / "SPECKIT.json").write_text("{}\n", encoding="utf-8")
    bundle = collect("Demo", repairable, target)
    assert "blueprint/DATABASE.md" not in [excerpt.name for excerpt in bundle.blueprints]


def test_native_database_owner_stays_repairable(repairable):
    target = repairable / "targets" / "Demo"
    _failed_database_story(target)
    bundle = collect("Demo", repairable, target)
    assert "blueprint/DATABASE.md" in [excerpt.name for excerpt in bundle.blueprints]


def test_blueprint_repairs_verify_and_sources_never_do(repairable):
    bundle = collect("Demo", repairable, repairable / "targets" / "Demo")
    diagnosis = verify(BLUEPRINT_ANSWER, bundle)
    assert diagnosis.ok
    assert [item.file for item in diagnosis.amendments] == ["blueprint/SCREEN-A.md"]
    rejected = {item.file: item.rejection for item in diagnosis.unapplicable}
    assert "not an amendable file" in rejected["blueprint/sources/raw.md"]
    assert "not read in full" in rejected["blueprint/OTHER.md"]


def test_apply_repairs_the_blueprint_resets_its_owner_and_commits(repairable, monkeypatch):
    import subprocess

    from drydock.build_plan import parse_build_plan

    for name in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{name}_NAME", "Test")
        monkeypatch.setenv(f"GIT_{name}_EMAIL", "test@example.com")
    target = repairable / "targets" / "Demo"
    subprocess.run(["git", "init", "-q"], cwd=target, check=True)

    result, output = _run(
        repairable, monkeypatch, target="Demo", mode="apply", runner=fake_runner(BLUEPRINT_ANSWER)
    )

    blueprint = target / "blueprint"
    assert (
        (blueprint / "SCREEN-A.md")
        .read_text(encoding="utf-8")
        .endswith('An empty list shows "No items".\n')
    )
    assert not (blueprint / "SCREEN-A_compact.md").exists()
    assert (blueprint / "sources" / "raw.md").read_text(encoding="utf-8") == "raw\n"
    plan = parse_build_plan(target / "MANIFEST.md")
    states = {block.block_id: block.state for block in plan.blocks}
    assert states == {
        "foundation": "closed/verified",
        "screen-a": "pending",
        # Only a contract change reaches dependents (Ed, 2026-11-12); SCREEN-A has none.
        "screen-b": "closed/verified",
        "unrelated": "closed/verified",
    }
    assert "OTHER.md" in plan.applied_specs
    assert "Reset 1 Manifest block(s) to pending for rebuild:\n      screen-a." in output
    subject = subprocess.run(
        ["git", "log", "-1", "--format=%s"], cwd=target, capture_output=True, text=True
    ).stdout.strip()
    assert subject == "Apply drydock diagnose repairs: Specify the empty list state"
    # The commit is reported once, by diagnose, and the next command is the last line.
    assert "Target - committed" not in output
    assert output.index("Committed repairs to the Target repository as") < output.index("Next:")
    assert output.rstrip().endswith("Next: drydock build Demo")


def test_operator_handoff_and_saved_repair_history(workspace, monkeypatch):
    import shlex

    from drydock.build_run import _parse_build_report
    from drydock.recovery_templates import diagnosis_command, failure_handoff

    command = diagnosis_command("Demo", workspace)
    assert shlex.split(command) == [
        f"DRYDOCK_WORKSPACE={workspace}",
        "drydock",
        "diagnose",
        "Demo",
        "--no-apply",
    ]
    assert failure_handoff("Demo", ["scalar check selected zero cases"], command).endswith(command)
    _, blockers = _parse_build_report(
        "BLOCKERS:\nSelector selected no cases.\n<blueprint-decisions>\n[]\n</blueprint-decisions>"
    )
    assert blockers == "Selector selected no cases."
    result, output = _run(workspace, monkeypatch, target="Demo", mode="none")
    for text in (
        output,
        result.report_path.read_text(),
        result.report_path.with_suffix(".html").read_text(),
    ):
        assert "Run Diagnosis" in text
        assert "Code/Blueprint Repair" in text
    for path in (result.report_path, result.report_path.with_suffix(".html")):
        assert "Deferred: PLAN_COMPASS.md" in path.read_text()
        assert "Repair history" in path.read_text()


def test_historical_zero_case_record_produces_actionable_report(workspace, monkeypatch):
    target = workspace / "targets" / "Demo"
    write_error_record(
        target,
        command="build",
        phase="governing verification",
        classification="Refit governing set incomplete: every required criterion and governed gate must pass",
        detail="criterion: execution UNVERIFIED: selector matched zero cases [story scalars]",
        recovery="Resolve the named verification, execution or gate failures through Drydock.",
    )
    runner = fake_runner()
    result, text = _run(workspace, monkeypatch, target="Demo", mode="none", runner=runner)
    assert not runner.seen
    assert "Required acceptance check selected zero cases" in text
    assert "Resolve the named verification" not in text
    assert "fresh kit run" in result.report_path.read_text()


def test_repair_reports_link_previous_target_history(bundle):
    diagnosis = verify(GOOD_ANSWER, bundle)
    first = write_report(bundle, diagnosis, stamp="20261119.020100.000Z")
    second = write_report(bundle, diagnosis, stamp="20261119.020200.000Z")
    write_report(bundle, diagnosis, stamp=second.stamp)
    assert f"]({first.markdown.name})" in second.markdown.read_text()
    assert f'href="{first.html.name}"' in second.html.read_text()
    assert "Previous Target diagnosis" not in first.markdown.read_text()


def test_kit_recovery_binds_stopped_run_to_frozen_story_gate(tmp_path):
    from argparse import Namespace

    from drydock.cli import _stop_target_dir
    from drydock.diagnose_command import _kit_selector_recovery

    case = tmp_path / "Example Kit" / "runs" / "20261119.010203"
    target = case / "workspace" / "targets" / "example"
    target.mkdir(parents=True)
    receipt = {"fixture": "Example Kit", "run_id": case.name, "target": "example"}
    (case / "result.json").write_text(json.dumps(receipt))
    (target / "STORY_GUIDANCE.json").write_text(
        json.dumps({
            "stories": [{"id": "scalar", "provenance": "commander", "gate": ["check", "a|b"]}]
        })
    )
    assert _stop_target_dir(Namespace(command="diagnose", no_apply=True)) is None
    detail = "selector matched zero cases [story scalar]"
    recovery, action = _kit_selector_recovery(target, detail)
    assert "acceptance.stages.scalar" in recovery and "check 'a|b'" in recovery
    assert "drydock uat 'Example Kit'" in action
    receipt["target"] = "other"
    (case / "result.json").write_text(json.dumps(receipt))
    assert _kit_selector_recovery(target, detail) is None
