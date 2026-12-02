"""Failure lines point at logs only when an LLM execution exists."""

from drydock.cli import _logs_hint


def test_logs_hint_omitted_without_execution():
    assert _logs_hint(None) == ""
    assert _logs_hint("") == ""


def test_logs_hint_names_execution():
    assert _logs_hint("20261115.x") == "  see logs/ (20261115.x)"
