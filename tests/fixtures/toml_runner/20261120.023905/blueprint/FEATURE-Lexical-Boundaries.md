---
drydock_blueprint_id: 39770573-d3a9-4453-945f-815baf1c8f7e
drydock_core_id: 39770573-d3a9-4453-945f-815baf1c8f7e
---
# FEATURE: Lexical Boundaries

| Field       | Value |
|-------------|-------|
| Version     | 20261119 V1 |
| Description | Comment and whitespace handling, newline recognition, control-character rejection, and UTF-8 validation. |
| Depends On  | ARCHITECTURE.md, FEATURE-Decoder-Contract.md |
| Provides    | comment, whitespace, and newline lexing; control-character and encoding rejection |
| Phase       | 1 |

## Purpose

Treat `#` as a comment start outside strings, recognize tab and space as whitespace and LF and CRLF as newlines, reject disallowed control characters in comments and strings, and reject input that is not valid UTF-8. Behavior is defined by `sources/toml-v1.0.0.md` (Spec, Comment).

## Behavior

- `#` begins a comment running to end of line, except inside a string.
- Tab (0x09) and space (0x20) are whitespace.
- LF (0x0A) and CRLF (0x0D 0x0A) are newlines.
- Control characters U+0000–U+0008, U+000A–U+001F, U+007F are rejected inside comments and strings (tab and newlines excepted where the spec permits).
- Input that is not valid UTF-8 is rejected.

## Trigger

Any document passed to `toml.Decode`.

## Sequence

1. The input is validated as UTF-8.
2. The lexer scans characters, skipping whitespace and comments.
3. Control characters in comments or strings produce an error.
4. Newlines delimit key/value pairs and headers.

## Routes

- None.

## Reads

- Decoder stdin via `toml.Decode`.

## Writes

- None.

## Programmatic Acceptance

=== AC lexical-boundaries-comment-control ===
Intent: Comment and control-character cases from the supplied conformance slices are accepted or rejected as the specification requires.
Suite: scoped
Probe: --list
Probe Count: summary

import os
import subprocess
import sys

result = subprocess.run(
    [sys.executable, "tests/run_suite.py", "--sections", "comment,control"],
    capture_output=True, text=True,
    env={**os.environ, "RUNNER": os.path.abspath("toml-decoder")},
)
print(result.stdout)
print(result.stderr, file=sys.stderr)
assert result.returncode == 0
=== END AC lexical-boundaries-comment-control ===

=== AC lexical-boundaries-encoding ===
Intent: Input that is not valid UTF-8 is rejected with a non-zero exit and no stdout.
Requires: executable=go; scope=test

import subprocess
import sys

result = subprocess.run(
    ["sh", "sources/stage_test.sh", "invalid/encoding/**"],
    capture_output=True, text=True,
)
print(result.stdout)
print(result.stderr, file=sys.stderr)
assert result.returncode == 0
=== END AC lexical-boundaries-encoding ===

## User Acceptance

- None.

## Guardrails

- Rejecting invalid input is scored as heavily as accepting valid input; a permissive lexer fails.
- Never filter, skip, or reinterpret the conformance suite to improve the score.
