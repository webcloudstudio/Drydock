"""Record the UAT console, colours included, into each run's evidence.

``drydock uat`` paints its console for a terminal: blue step headers, green completion rules,
red failure boxes. That stream is the most readable account of a run, so every byte written to
``sys.stdout`` and ``sys.stderr`` during one kit's run is also appended to
``<run>/evidence/console.log`` with its ANSI colour sequences intact, whatever the real
terminal supports. A redirected or ``NO_COLOR`` terminal still receives plain text.

The recorder is opened by the run engine when a kit's run directory is known and closed before
the run is sealed, so the log is hashed with the rest of the evidence.
"""

from __future__ import annotations

import contextlib
import io
import re
import sys
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import TextIO

from drydock import console

CONSOLE_LOG = "console.log"

_ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")


def strip_ansi(text: str) -> str:
    return _ANSI.sub("", text)


class Recorder:
    """The transcript file of the kit run in progress; writes are dropped while none is open."""

    # console.color_enabled reads this: the recorded copy always carries colour.
    force_color = True

    def __init__(self) -> None:
        self._handle: TextIO | None = None

    @property
    def active(self) -> bool:
        return self._handle is not None

    def begin(self, path: Path, *, resumed: bool = False) -> None:
        self.end()
        path.parent.mkdir(parents=True, exist_ok=True)
        appending = resumed and path.is_file() and path.stat().st_size > 0
        self._handle = path.open("a" if appending else "w", encoding="utf-8")
        if appending:
            stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")  # noqa: DTZ005 - wall clock
            self.write(f"\n\x1b[34m== resumed {stamp} ==\x1b[0m\n")

    def write(self, text: str) -> int:
        if self._handle is not None:
            self._handle.write(text)
            self._handle.flush()
        return len(text)

    def flush(self) -> None:
        if self._handle is not None:
            self._handle.flush()

    def isatty(self) -> bool:
        return True

    def end(self) -> None:
        if self._handle is not None:
            self._handle.close()
            self._handle = None


class TeeStream(io.TextIOBase):
    """A console stream that also feeds the recorder, colour forced on for both."""

    force_color = True

    def __init__(self, stream: TextIO, recorder: Recorder) -> None:
        self._stream = stream
        self._recorder = recorder
        self._plain = not console.color_enabled(stream)

    def write(self, text: str) -> int:
        self._recorder.write(text)
        self._stream.write(strip_ansi(text) if self._plain else text)
        return len(text)

    def flush(self) -> None:
        self._stream.flush()
        self._recorder.flush()

    def isatty(self) -> bool:
        return console._isatty(self._stream)

    def writable(self) -> bool:
        return True

    def fileno(self) -> int:
        return self._stream.fileno()

    @property
    def encoding(self) -> str:
        return getattr(self._stream, "encoding", None) or "utf-8"

    @property
    def errors(self) -> str | None:
        return getattr(self._stream, "errors", None)

    @property
    def wrapped(self) -> TextIO:
        return self._stream

    def __getattr__(self, name: str) -> object:
        return getattr(self._stream, name)


_ACTIVE: Recorder | None = None


@contextlib.contextmanager
def install() -> Iterator[Recorder]:
    """Tee ``sys.stdout`` and ``sys.stderr`` into a recorder for the duration of the block."""
    global _ACTIVE
    recorder = Recorder()
    saved = sys.stdout, sys.stderr
    sys.stdout = TeeStream(saved[0], recorder)
    sys.stderr = TeeStream(saved[1], recorder)
    _ACTIVE = recorder
    try:
        yield recorder
    finally:
        _ACTIVE = None
        sys.stdout, sys.stderr = saved
        recorder.end()


def begin(case_root: Path, *, resumed: bool = False) -> None:
    """Start recording into ``<case_root>/evidence/console.log`` when a recorder is installed."""
    if _ACTIVE is not None:
        _ACTIVE.begin(case_root / "evidence" / CONSOLE_LOG, resumed=resumed)


def record(text: str) -> None:
    """Append ``text`` to the open transcript only; the terminal does not see it."""
    if _ACTIVE is not None:
        _ACTIVE.write(text)


def recorder() -> Recorder | None:
    return _ACTIVE if _ACTIVE is not None and _ACTIVE.active else None


def end() -> None:
    if _ACTIVE is not None:
        _ACTIVE.end()
