---
drydock_blueprint_id: db19de5b-ee3d-4b49-9bd3-ebc1896d0abb
drydock_core_id: db19de5b-ee3d-4b49-9bd3-ebc1896d0abb
---
# FEATURE: Strings

| Field       | Value |
|-------------|-------|
| Version     | 20261119 V1 |
| Description | Basic, multi-line basic, literal, and multi-line literal strings with their escape, trimming, and quote-placement rules. |
| Depends On  | ARCHITECTURE.md, FEATURE-Lexical-Boundaries.md |
| Provides    | string value decoding within toml.Decode |
| Phase       | 1 |

## Purpose

Decode the four TOML string forms per `sources/toml-v1.0.0.md` (String section) and emit each as a tagged `string` value.

## Behavior

- Basic strings decode `\b \t \n \f \r \" \\ \uXXXX \UXXXXXXXX`; any other escape is rejected. Escape codes must be Unicode scalar values.
- Multi-line basic strings trim one opening newline, honor the line-ending backslash (trimming following whitespace and newlines), and enforce quote placement rules: up to two adjacent quotes anywhere, and one or two quotes immediately before the closing delimiter.
- Literal strings are verbatim, single-line, with no escapes.
- Multi-line literal strings are verbatim, trim one opening newline, and reject sequences of three or more consecutive single quotes inside the body.

## Trigger

A value position in a key/value pair begins with `"`, `"""`, `'`, or `'''`.

## Sequence

1. The string delimiter is identified.
2. The body is scanned under the rules for that form.
3. Escapes and line-ending backslashes are resolved for basic forms.
4. The result is emitted as `{"type": "string", "value": <decoded>}`.

## Routes

- None.

## Reads

- `sources/toml-v1.0.0.md` (String section).

## Writes

- None.

## Programmatic Acceptance

=== AC strings-valid-slice ===
Intent: Valid basic, multi-line basic, literal, and multi-line literal strings decode as the specification requires.
Suite: scoped
Probe: --list
Probe Count: summary

import os
import subprocess
import sys

result = subprocess.run(
    [sys.executable, "tests/run_suite.py", "--sections", "string"],
    capture_output=True, text=True,
    env={**os.environ, "RUNNER": os.path.abspath("toml-decoder")},
)
print(result.stdout)
print(result.stderr, file=sys.stderr)
assert result.returncode == 0
=== END AC strings-valid-slice ===

=== AC strings-invalid-slice ===
Intent: Invalid string forms, including unknown escapes and forbidden quote runs, are rejected with a non-zero exit.
Requires: executable=sh; scope=test

import subprocess
import sys

result = subprocess.run(
    ["sh", "sources/stage_test.sh", "invalid/string/**"],
    capture_output=True, text=True,
)
print(result.stdout)
print(result.stderr, file=sys.stderr)
assert result.returncode == 0
=== END AC strings-invalid-slice ===

## User Acceptance

- None.

## Guardrails

- Never filter, skip, or reinterpret the conformance suite to improve the score.
- Literal string content is never escape-processed.
