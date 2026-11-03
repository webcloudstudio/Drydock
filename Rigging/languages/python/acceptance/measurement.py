"""Subscription-independent application tracing, loaded by a private sitecustomize.

Only structural observations are recorded: no arguments, locals, returned values or credentials.
This is measurement, not a sandbox. Uninstrumented services/native code remain unknown.
"""

from __future__ import annotations

import atexit
import json
import os
import sys
import threading
from pathlib import Path


def start():
    directory = os.environ.get("DRYDOCK_MEASUREMENT_DIRECTORY")
    root = os.environ.get("DRYDOCK_MEASUREMENT_ROOT")
    if not directory or not root:
        return
    root = Path(root).resolve()
    root_prefix = str(root) + os.sep
    elements = set()
    interactions = set()
    active = True
    process = str(os.getpid())

    excluded = {".git", ".venv", "venv", "__pycache__", ".drydock-tests"}
    resolved = {}

    def relative(filename):
        # The tracer runs on every Python call, and resolving a path stats each component. Decide
        # each file once, and reject the environment inside the root without touching the disk.
        try:
            return resolved[filename]
        except KeyError:
            result = resolved[filename] = locate(filename)
            return result

    def locate(filename):
        if filename.startswith("<"):
            return None
        if os.path.isabs(filename):
            if not filename.startswith(root_prefix):
                return None
            if excluded.intersection(filename[len(root_prefix) :].split(os.sep)):
                return None
        try:
            path = Path(filename).resolve().relative_to(root)
        except (ValueError, OSError):
            return None
        if excluded.intersection(path.parts):
            return None
        return path.as_posix()

    def element(frame):
        path = relative(frame.f_code.co_filename)
        return (path, frame.f_code.co_qualname, frame.f_code.co_firstlineno) if path else None

    def trace(frame, event, arg):
        item = element(frame)
        if item:
            elements.add(item)
            if event == "line":
                elements.add((item[0], item[1], frame.f_lineno))
            if event == "call" and frame.f_back is not None:
                parent = element(frame.f_back)
                if parent:
                    interactions.add(("call", parent, item))
        return trace if item else None

    def audit(event, args):
        if not active or event != "open" or not args or not isinstance(args[0], (str, bytes)):
            return
        path = relative(os.fsdecode(args[0]))
        if path:
            flags = args[2] if len(args) > 2 and isinstance(args[2], int) else 0
            mode = args[1] if len(args) > 1 and isinstance(args[1], str) else ""
            if any(char in mode for char in "wax+") or flags & (os.O_WRONLY | os.O_RDWR):
                interactions.add(("file-write", ("<process>", "", 0), (path, "<file>", 0)))

    def finish():
        nonlocal active
        active = False
        sys.settrace(None)
        threading.settrace(None)
        row = {
            "schema_version": 1,
            "producer": "drydock.python",
            "producer_version": "1",
            "process_id": process,
            'run_id': os.environ.get('DRYDOCK_MEASUREMENT_CORRELATION', ''),
            'build_id': os.environ.get('DRYDOCK_MEASUREMENT_BUILD', ''),
            'criterion_id': os.environ.get('DRYDOCK_MEASUREMENT_CRITERION', ''),
            'revision_sha256': os.environ.get('DRYDOCK_MEASUREMENT_REVISION', ''),
            'application_commit': os.environ.get('DRYDOCK_MEASUREMENT_COMMIT', ''),
            "parent_process_id": str(os.getppid()),
            "service_correlation": os.environ.get("DRYDOCK_MEASUREMENT_CORRELATION", ""),
            "elements": [
                {"path": path, "symbol": symbol, "line": line}
                for path, symbol, line in sorted(elements)
            ],
            "interactions": [
                {"kind": kind, "source": list(source), "target": list(target)}
                for kind, source, target in sorted(interactions)
            ],
            "coverage": {
                "python": "observed",
                "threads": "observed",
                "child_processes": "partial",
                "services": "unknown",
                "native": "unavailable",
                "file_writes": "partial",
            },
            "errors": [],
            "complete": True,
        }
        Path(directory).mkdir(parents=True, exist_ok=True)
        path = Path(directory) / f"python-{process}.jsonl"
        with path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(row, sort_keys=True) + "\n")

    sys.addaudithook(audit)
    sys.settrace(trace)
    threading.settrace(trace)
    atexit.register(finish)
