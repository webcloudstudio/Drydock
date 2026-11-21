"""Diagnose moves an out-of-order criterion, verbatim, to the later story that can satisfy it.

Fixture ``tests/fixtures/toml_out_of_order/`` is the Toml Target as run 20261121.012912 left it:
``decoder-contract`` (block 2) failed on criteria feeding TOML tables, arrays and booleans that
``parser-tables`` (7), ``parser-arrays-inline`` (8) and ``parser-lexical-scalars`` (4) decode.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from drydock.acceptance import parse_programmatic_acceptance
from drydock.build_plan import parse_build_plan
from drydock.criterion_move import CriterionMove, parse_moves, validate_move
from drydock.diagnose_console import Style
from drydock.diagnose_evidence import collect
from drydock.diagnose_report import assemble, verify
from drydock.prompts import load_prompt

FIXTURE = Path(__file__).parent / "fixtures" / "toml_out_of_order"

MOVES = {
    "dc-table-nesting": ("FEATURE-Tables.md", "parser-tables"),
    "dc-array-tags": ("FEATURE-ArraysInline.md", "parser-arrays-inline"),
    "dc-empty-array": ("FEATURE-ArraysInline.md", "parser-arrays-inline"),
    "dc-bool-tag": ("FEATURE-LexicalScalars.md", "parser-lexical-scalars"),
}


def _entry(index: int, check_id: str, destination: str, story: str) -> str:
    return (
        f"#### {index}. Move {check_id} to {story}\n\n"
        f"Move: {check_id}\n"
        "From: blueprint/FEATURE-DecoderContract.md\n"
        f"To: blueprint/{destination}\n"
        f"Why: its input needs a capability `{story}` provides.\n"
    )


def _answer(entries: list[str]) -> str:
    return (
        "### Root Cause\n\nOut-of-order criteria in `blueprint/FEATURE-DecoderContract.md`.\n\n"
        "### Details\n\n- `evidence/block-2.md:389` — parser not built.\n\n"
        "### Commander Feedback Requested\n\nNone.\n\n"
        "### Repair Proposal\n\n" + "\n".join(entries)
    )


ANSWER = _answer([
    _entry(index, check_id, destination, story)
    for index, (check_id, (destination, story)) in enumerate(MOVES.items(), start=1)
])


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    ws = tmp_path / "ws"
    shutil.copytree(FIXTURE, ws / "targets" / "toml")
    return ws


def _target(workspace: Path) -> Path:
    return workspace / "targets" / "toml"


def _ids(target: Path, name: str) -> list[str]:
    return [check.check_id for check in parse_programmatic_acceptance(target / "blueprint" / name)]


def _block(target: Path, name: str, check_id: str) -> str:
    text = (target / "blueprint" / name).read_text(encoding="utf-8")
    start = text.index(f"=== AC {check_id} ===")
    end = text.index(f"=== END AC {check_id} ===") + len(f"=== END AC {check_id} ===")
    return text[start:end]


def _move(check_id: str, destination: str, source: str = "FEATURE-DecoderContract.md"):
    return CriterionMove(
        summary=f"Move {check_id}",
        file=f"blueprint/{source}",
        why="",
        diff="",
        check_id=check_id,
        destination=f"blueprint/{destination}",
    )


def test_parse_moves_reads_each_entry_and_skips_diffs():
    moves = parse_moves(ANSWER.split("### Repair Proposal", 1)[1])
    assert [(item.check_id, item.file, item.destination) for item in moves] == [
        (check_id, "blueprint/FEATURE-DecoderContract.md", f"blueprint/{destination}")
        for check_id, (destination, _) in MOVES.items()
    ]
    assert all(item.importance == "important" for item in moves)
    assert parse_moves("#### 1. A diff\n\nFile: COMPASS.md\nWhy: x\n") == ()


@pytest.mark.parametrize(
    ("check_id", "destination", "source", "reason"),
    [
        # ARCHITECTURE.md builds at block 1, before decoder-contract.
        ("dc-valid-exit", "ARCHITECTURE.md", "FEATURE-DecoderContract.md", "strictly later"),
        # The Commander's gate verifies decoder-contract and stays with it.
        ("dc-stage-gate", "FEATURE-Strings.md", "FEATURE-DecoderContract.md", "governed gate"),
        ("dc-missing", "FEATURE-Tables.md", "FEATURE-DecoderContract.md", "has no criterion"),
        ("dc-bool-tag", "FEATURE-DecoderContract.md", "FEATURE-DecoderContract.md", "same"),
        ("dc-bool-tag", "sources/toml-v1.0.0.md", "FEATURE-DecoderContract.md", "not a Blueprint"),
    ],
)
def test_illegal_moves_are_refused(workspace, check_id, destination, source, reason):
    target = _target(workspace)
    before = {
        path.name: path.read_text(encoding="utf-8") for path in (target / "blueprint").glob("*.md")
    }
    assert reason in validate_move(_move(check_id, destination, source), target)
    assert before == {
        path.name: path.read_text(encoding="utf-8") for path in (target / "blueprint").glob("*.md")
    }


def test_a_destination_that_already_has_the_id_is_refused(workspace):
    target = _target(workspace)
    path = target / "blueprint" / "FEATURE-Tables.md"
    original = _block(target, "FEATURE-DecoderContract.md", "dc-table-nesting")
    path.write_text(
        path.read_text(encoding="utf-8").replace(
            "## User Acceptance", original + "\n\n## User Acceptance"
        ),
        encoding="utf-8",
    )
    assert "already has" in validate_move(_move("dc-table-nesting", "FEATURE-Tables.md"), target)


def test_the_last_criterion_never_moves(workspace):
    target = _target(workspace)
    path = target / "blueprint" / "FEATURE-DecoderContract.md"
    text = path.read_text(encoding="utf-8")
    keep = _block(target, "FEATURE-DecoderContract.md", "dc-bool-tag")
    head = text[: text.index("=== AC ")]
    tail = text[text.index("## User Acceptance") :]
    path.write_text(head + keep + "\n\n" + tail, encoding="utf-8")
    assert "keep no acceptance" in validate_move(
        _move("dc-bool-tag", "FEATURE-LexicalScalars.md"), target
    )


def test_prompt_carries_the_story_build_order(workspace):
    target = _target(workspace)
    text = assemble(collect("toml", workspace, target), load_prompt("diagnose_report").body)
    rendered = text.rendered_text
    assert "- block 2 · decoder-contract · implements FEATURE-DecoderContract.md" in rendered
    assert "- block 7 · parser-tables · implements FEATURE-Tables.md" in rendered
    assert "Out-of-order criteria" in rendered


def test_verify_offers_legal_moves_with_a_review_diff_and_rejects_illegal_ones(workspace):
    target = _target(workspace)
    bad = _entry(9, "dc-stage-gate", "FEATURE-Strings.md", "parser-strings")
    diagnosis = verify(
        _answer([ANSWER.split("### Repair Proposal\n\n", 1)[1], bad]),
        collect("toml", workspace, target),
    )
    assert diagnosis.ok, diagnosis.problems
    assert [item.check_id for item in diagnosis.amendments] == list(MOVES)
    first = diagnosis.amendments[0]
    assert "-=== AC dc-table-nesting ===" in first.diff
    assert "+=== AC dc-table-nesting ===" in first.diff
    assert [item.check_id for item in diagnosis.unapplicable] == ["dc-stage-gate"]
    assert "governed gate" in diagnosis.unapplicable[0].rejection


def test_diagnose_apply_moves_verbatim_resets_both_stories_and_rebuild_inputs_hold(
    workspace, monkeypatch
):
    """Downstream simulation: the applied repair feeds Manifest parsing, plan verify's order
    rule and Build's next-story order, the deterministic consumers before the next model call."""
    import drydock.config as config
    import drydock.diagnose_command as command
    from drydock.plan_verify import cli_order_findings

    for name in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{name}_NAME", "Test")
        monkeypatch.setenv(f"GIT_{name}_EMAIL", "test@example.com")
    target = _target(workspace)
    subprocess.run(["git", "init", "-q"], cwd=target, check=True)
    subprocess.run(["git", "add", "-A"], cwd=target, check=True)
    subprocess.run(["git", "commit", "-qm", "failed run"], cwd=target, check=True)
    originals = {
        check_id: _block(target, "FEATURE-DecoderContract.md", check_id) for check_id in MOVES
    }

    monkeypatch.setattr(config, "get_workspace", lambda: workspace)
    monkeypatch.setattr(config, "get_target_directory", lambda: workspace / "targets")
    monkeypatch.setattr(command, "_provider_unavailable", lambda llm=None: "")

    class Reply:
        ok = True
        text = ANSWER
        execution_id = "exec-fake"

    printed: list[str] = []
    result = command.run(
        target="toml",
        mode="apply",
        runner=lambda prompt, cwd, **kwargs: Reply(),
        out=printed.append,
        style=Style(width=1000),
    )
    output = "\n".join(printed)
    assert result.outcome is not None and not result.outcome.failed, output
    assert len(result.outcome.applied) == 4

    assert _ids(target, "FEATURE-DecoderContract.md") == [
        "dc-valid-exit",
        "dc-invalid-exit",
        "dc-empty-document",
        "dc-stage-gate",
    ]
    for check_id, (destination, _) in MOVES.items():
        assert _block(target, destination, check_id) == originals[check_id]
    assert _ids(target, "FEATURE-Tables.md")[-1] == "dc-table-nesting"
    assert _ids(target, "FEATURE-ArraysInline.md")[-2:] == ["dc-array-tags", "dc-empty-array"]

    plan = parse_build_plan(target / "MANIFEST.md")
    states = {block.block_id: block.state for block in plan.blocks}
    assert states["architecture"] == "closed/verified"
    assert states["decoder-contract"] == "pending"
    assert {states[story] for _, story in MOVES.values()} == {"pending"}

    def checks_for(name):
        path = target / "blueprint" / name
        return parse_programmatic_acceptance(path) if path.is_file() else ()

    assert cli_order_findings(plan, checks_for) == []
    pending = [
        block for block in plan.blocks if block.block_type == "story" and block.state == "pending"
    ]
    assert min(pending, key=lambda block: block.computed_block).block_id == "decoder-contract"

    log = subprocess.run(
        ["git", "log", "-1", "--format=%s"], cwd=target, capture_output=True, text=True
    ).stdout
    assert log.startswith("Apply drydock diagnose repairs: Move dc-table-nesting")
    assert output.rstrip().endswith("Next: drydock build toml")


# ── failure classes ──────────────────────────────────────────────────────────────────

REFUSED_LOG = """

--- stderr ---
toml-decoder: line 2: unsupported value for key "key"

--- drydock: values at failure ---
  code = 1
  EXIT_OK = 0
  out = ''
  err = 'toml-decoder: line 2: unsupported value for key "key"\\n'
--- drydock: end values ---
Traceback (most recent call last):
  File "x.py", line 13, in <module>
    assert code == EXIT_OK, (code, out, err)
           ^^^^^^^^^^^^^^^
AssertionError: (1, '', 'toml-decoder: line 2: unsupported value for key "key"\\n')
"""

MISMATCH_LOG = """
--- drydock: values at failure ---
  code = 0
  out = '{"a": {"type": "integer", "value": "41"}}'
  expected = {'a': {'type': 'integer', 'value': '42'}}
--- drydock: end values ---
Traceback (most recent call last):
  File "x.py", line 15, in <module>
    assert json.loads(out) == expected
AssertionError
"""


def test_a_product_error_where_success_was_required_is_a_refusal():
    from drydock.failure_class import REFUSED, classify_log

    found = classify_log(REFUSED_LOG)
    assert found.kind == REFUSED
    assert found.detail == 'toml-decoder: line 2: unsupported value for key "key"'


def test_a_completed_process_error_with_a_diagnostic_is_a_refusal():
    from drydock.failure_class import REFUSED, classify_log

    log = (
        "--- drydock: values at failure ---\n"
        "  result = CompletedProcess(args=['./app'], returncode=2, stdout='', "
        "stderr='app: feature not available\\n')\n"
        "--- drydock: end values ---\n"
        "Traceback (most recent call last):\n"
        '  File "x.py", line 9, in <module>\n'
        "    assert result.returncode == 0, result.returncode\n"
        "AssertionError: 2\n"
    )
    assert classify_log(log).kind == REFUSED


@pytest.mark.parametrize(
    "log",
    [
        MISMATCH_LOG,
        # A silent non-zero exit names no missing capability.
        REFUSED_LOG.replace(
            "  err = 'toml-decoder: line 2: unsupported value for key \"key\"\\n'\n", "  err = ''\n"
        ),
        # An expected rejection that succeeded is a wrong answer, not a refusal.
        REFUSED_LOG.replace("assert code == EXIT_OK", "assert code == EXIT_FAILURE").replace(
            "  EXIT_OK = 0", "  EXIT_FAILURE = 1"
        ),
    ],
)
def test_wrong_answers_and_silent_exits_are_mismatches(log):
    from drydock.failure_class import MISMATCH, classify_log

    assert classify_log(log).kind == MISMATCH


def test_recorded_toml_logs_classify_by_criterion(workspace):
    from drydock.failure_class import classify_criterion

    target = _target(workspace)
    kinds = {
        check_id: classify_criterion(target, "FEATURE-DecoderContract.md", check_id).kind
        for check_id in (*MOVES, "dc-valid-exit", "dc-stage-gate", "dc-invalid-exit")
    }
    assert kinds == {
        **dict.fromkeys(MOVES, "refused"),
        "dc-valid-exit": "refused",
        "dc-stage-gate": "mismatch",
        "dc-invalid-exit": "unknown",
    }


def test_a_criterion_without_a_recorded_refusal_never_moves(workspace):
    from drydock.specification_lineage import criterion_id

    target = _target(workspace)
    log = (
        target
        / "evidence"
        / "repair"
        / "block-2"
        / (criterion_id("20c8dcba-9bd7-4cb4-b395-ec089fef55b1", "dc-bool-tag") + ".log")
    )
    log.write_text(MISMATCH_LOG, encoding="utf-8")
    assert "assertion mismatch" in validate_move(
        _move("dc-bool-tag", "FEATURE-LexicalScalars.md"), target
    )
    log.unlink()
    assert "no recorded failure log" in validate_move(
        _move("dc-bool-tag", "FEATURE-LexicalScalars.md"), target
    )


def test_prompt_carries_the_failure_classes(workspace):
    target = _target(workspace)
    rendered = assemble(
        collect("toml", workspace, target), load_prompt("diagnose_report").body
    ).rendered_text
    assert (
        "- FEATURE-DecoderContract.md [dc-table-nesting]: refused — toml-decoder: decode: "
        "parser not built" in rendered
    )
    assert "- FEATURE-DecoderContract.md [dc-stage-gate]: mismatch" in rendered
