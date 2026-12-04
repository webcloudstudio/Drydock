"""Console transcript recording and its ANSI rendering."""

from __future__ import annotations

import io
from pathlib import Path

from drydock import console
from drydock.report_render import ansi_to_html
from drydock.uat_transcript import Recorder, TeeStream


def test_ansi_renders_colour_and_intensity_as_escaped_spans() -> None:
    text = "\x1b[34mstep <a>\x1b[0m plain \x1b[1;32mok\x1b[22m done\x1b[0m\x1b[K"
    assert ansi_to_html(text) == (
        '<span class="c34">step &lt;a&gt;</span> plain '
        '<span class="b c32">ok</span><span class="c32"> done</span>'
    )


def test_a_carriage_return_keeps_what_the_terminal_left_with_its_colour() -> None:
    assert ansi_to_html("\x1b[2mloading 1\rloading 2\r\nnext") == (
        '<span class="d">loading 2\nnext</span>'
    )


def test_the_tee_records_colour_and_strips_it_for_a_plain_terminal(tmp_path: Path) -> None:
    recorder = Recorder()
    log = tmp_path / "evidence" / "console.log"
    recorder.begin(log)
    terminal = io.StringIO()
    tee = TeeStream(terminal, recorder)
    assert console.color_enabled(tee)
    tee.write("\x1b[32mdone\x1b[0m\n")
    recorder.end()
    tee.write("after the run\n")
    assert terminal.getvalue() == "done\nafter the run\n"
    assert log.read_text(encoding="utf-8") == "\x1b[32mdone\x1b[0m\n"


def test_a_resumed_run_appends_to_its_log_and_a_fresh_run_replaces_it(tmp_path: Path) -> None:
    log = tmp_path / "console.log"
    recorder = Recorder()
    recorder.begin(log)
    recorder.write("first\n")
    recorder.begin(log, resumed=True)
    recorder.write("second\n")
    recorder.end()
    text = log.read_text(encoding="utf-8")
    assert text.startswith("first\n") and "== resumed " in text and text.endswith("second\n")
    recorder.begin(log)
    recorder.end()
    assert log.read_text(encoding="utf-8") == ""
