"""Tests for deterministic proof-integrity analysis."""

from __future__ import annotations

from drydock.proof_integrity import analyze_proof


def test_real_assertion_is_ok():
    result = analyze_proof('assert Path("marker.txt").read_text() == "built"')
    assert result.ok
    assert result.reasons == ()


def test_assert_true_is_flagged():
    result = analyze_proof("assert True")
    assert not result.ok
    assert "constant literal" in result.reasons[0]


def test_assert_constant_int_is_flagged():
    assert not analyze_proof("assert 1").ok


def test_assert_nonempty_tuple_is_flagged():
    result = analyze_proof("assert (1, 2)")
    assert not result.ok
    assert "collection literal" in result.reasons[0]


def test_tautological_self_comparison_is_flagged():
    result = analyze_proof("x = compute()\nassert x == x")
    assert not result.ok
    assert "self-comparison" in result.reasons[0]


def test_assert_false_is_not_flagged():
    # ``assert False`` always fails — a real gate, not a vacuous pass.
    assert analyze_proof("assert False").ok


def test_empty_body_is_flagged():
    result = analyze_proof('x = 1\nprint("done")')
    assert not result.ok
    assert "no assertion" in result.reasons[0]


def test_docstring_only_is_flagged():
    assert not analyze_proof('"""a proof"""').ok


def test_raise_is_ok():
    assert analyze_proof("if not ready():\n    raise SystemExit('missing')").ok


def test_nonzero_exit_is_ok():
    assert analyze_proof("import sys\nif bad():\n    sys.exit(1)").ok


def test_zero_exit_alone_is_flagged():
    assert not analyze_proof("import sys\nsys.exit(0)").ok


def test_checker_call_is_ok():
    assert analyze_proof("resp = get()\nresp.raise_for_status()").ok


def test_subprocess_check_true_is_ok():
    code = "import subprocess\nsubprocess.run(['true'], check=True)"
    assert analyze_proof(code).ok


def test_real_assert_alongside_vacuous_is_ok():
    # One genuine assertion redeems a sloppy ``assert True`` beside it.
    code = "assert True\nassert value() == 5"
    assert analyze_proof(code).ok


def test_unparseable_is_not_demoted():
    result = analyze_proof("this is not python !!!")
    assert result.ok


def test_vacuous_reasons_are_deduplicated():
    result = analyze_proof("assert True\nassert True")
    assert not result.ok
    assert len(result.reasons) == 1


# --- analyze_literals -------------------------------------------------------


# --- Control flow: unreachable and swallowed assertions ------------------------------------


def test_assertion_under_constant_false_branch_is_flagged():
    result = analyze_proof("if False:\n    assert run() == 3\n")
    assert not result.ok
    assert "assertion is unreachable" in result.reasons


def test_assertion_after_return_is_flagged():
    code = "def probe():\n    return\n    assert run() == 3\nprobe()\n"
    assert not analyze_proof(code).ok


def test_assertion_swallowed_by_assertion_handler_is_flagged():
    code = "try:\n    assert run() == 3\nexcept AssertionError:\n    pass\n"
    result = analyze_proof(code)
    assert not result.ok
    assert "assertion failure is swallowed by an exception handler" in result.reasons


def test_assertion_swallowed_by_broad_handler_is_flagged():
    assert not analyze_proof("try:\n    assert run() == 3\nexcept Exception:\n    pass\n").ok


def test_assertion_inside_suppress_is_flagged():
    code = (
        "from contextlib import suppress\nwith suppress(AssertionError):\n    assert run() == 3\n"
    )
    assert not analyze_proof(code).ok


def test_handler_that_reraises_is_not_swallowing():
    code = "try:\n    assert run() == 3\nexcept AssertionError:\n    log()\n    raise\n"
    assert analyze_proof(code).ok


def test_narrow_handler_is_not_swallowing():
    assert analyze_proof("try:\n    assert run() == 3\nexcept KeyError:\n    pass\n").ok


def test_undetermined_branch_is_live():
    assert analyze_proof("if flag():\n    assert run() == 3\n").ok


def test_else_of_constant_true_branch_is_unreachable():
    assert not analyze_proof("if True:\n    pass\nelse:\n    assert run() == 3\n").ok


def test_live_assertion_beside_dead_one_is_ok():
    assert analyze_proof("if False:\n    assert run() == 2\nassert run() == 3\n").ok


def test_import_only_product_proof_can_fail():
    # FxRates FX-019: run 20261104.055557 criterion e35935be, red on the empty tree.
    code = (
        "import importlib\n\n"
        'for name in ("app_server", "persistence", "cli"):\n'
        "    importlib.import_module(name)\n"
    )
    assert analyze_proof(code).ok
    assert analyze_proof("import app_server\n").ok
    assert analyze_proof("from persistence.rates import delete_from_date\n").ok


def test_stdlib_or_swallowed_import_stays_vacuous():
    assert not analyze_proof("import os\nimport json\n").ok
    assert not analyze_proof('import importlib\nimportlib.import_module("json")\n').ok
    assert not analyze_proof("try:\n    import app_server\nexcept Exception:\n    pass\n").ok
