---
drydock_blueprint_id: dbbb4910-3b6a-47cf-9f30-9a4e0616301c
drydock_core_id: dbbb4910-3b6a-47cf-9f30-9a4e0616301c
---
# FEATURE: Comments, Control Characters, and UTF-8

| Field       | Value |
|-------------|-------|
| Version     | 20261121 V1 |
| Description | Comment handling, whitespace and newline rules, forbidden control characters outside strings, and UTF-8 validation of the whole input. |
| Depends On  | FEATURE-LexicalScalars.md |
| Provides    | comment handling, control-character and UTF-8 rejection |
| Phase       | 1 |

## Purpose

These rules apply to the document as a whole. They define which bytes may appear outside string values, where a comment begins and ends, and which input is rejected before parsing. Rules follow the Spec and Comment sections of `sources/toml-v1.0.0.md` and the invalid-input hardening section of `sources/INSTRUCTIONS.md`.

## Status

Planned. Built in the `parser-lexical-boundaries` story.

## Trigger

Every decode. UTF-8 validation runs before any parsing. Control-character checks run wherever the grammar allows a comment or whitespace.

## Sequence

1. Validate that the complete input is well-formed UTF-8. On failure, reject the input.
2. Tokenize. Whitespace is space (U+0020) or tab (U+0009). Newline is LF or CRLF.
3. A `#` outside a string begins a comment that runs to the next newline or to end of input.
4. Reject any forbidden control character found outside a string, including inside a comment.

## Rules

- **UTF-8.** The input must be valid UTF-8. Overlong sequences, UTF-8-encoded surrogates (U+D800 through U+DFFF), code points above U+10FFFF, stray continuation bytes, and bytes 0xC0, 0xC1, and 0xF5 through 0xFF are rejected.
- **Byte order mark.** A leading UTF-8 BOM (U+FEFF) is not whitespace and is not a valid token, so it is rejected by the normal grammar. The specification does not define a BOM.
- **Whitespace.** Only space and tab. Other Unicode spaces are not whitespace.
- **Newlines.** LF and CRLF. A bare CR not followed by LF is a control character and is rejected wherever control characters are forbidden.
- **Comments.** A comment body may contain tab, printable ASCII, and any valid non-ASCII scalar value. Forbidden: U+0000 through U+0008, U+000A through U+001F (a newline ends the comment), and U+007F.
- **Outside strings and comments.** Any forbidden control character is rejected.

## Reads

- The complete decoder input.

## Writes

- None. This feature decides acceptance; it does not emit values.

## Programmatic Acceptance

=== AC lb-comment-eof ===
Intent: A comment that runs to the end of input without a trailing newline is ignored, and the value before it is decoded.
Requires: executable=go; scope=test

import json
import sys
from drydock_go import cli_runner

EXIT_OK = 0
key = "a"
value = "1"
source = key + " = " + value + " # trailing"
expected = {key: {"type": "integer", "value": value}}
code, out, err = cli_runner(input=source, package="./cmd/toml-decoder")
print(out)
print(err, file=sys.stderr)
assert code == EXIT_OK, (code, out, err)
assert json.loads(out) == expected
=== END AC lb-comment-eof ===

=== AC lb-comment-only ===
Intent: A document containing only a comment decodes to an empty table.
Requires: executable=go; scope=test

import json
import sys
from drydock_go import cli_runner

EXIT_OK = 0
source = "# only a comment\n"
expected = {}
code, out, err = cli_runner(input=source, package="./cmd/toml-decoder")
print(out)
print(err, file=sys.stderr)
assert code == EXIT_OK, (code, out, err)
assert json.loads(out) == expected
=== END AC lb-comment-only ===

=== AC lb-hash-in-string ===
Intent: A hash symbol inside a basic string is string content, not the start of a comment.
Requires: executable=go; scope=test

import json
import sys
from drydock_go import cli_runner

EXIT_OK = 0
key = "a"
value = "# not a comment"
source = key + ' = "' + value + '"\n'
expected = {key: {"type": "string", "value": value}}
code, out, err = cli_runner(input=source, package="./cmd/toml-decoder")
print(out)
print(err, file=sys.stderr)
assert code == EXIT_OK, (code, out, err)
assert json.loads(out) == expected
=== END AC lb-hash-in-string ===

=== AC lb-comment-non-ascii ===
Intent: A comment containing valid non-ASCII UTF-8 is accepted, and the document decodes as if the comment were absent.
Encoding: utf-8
Requires: executable=go; scope=test

import json
import sys
from drydock_go import cli_runner

EXIT_OK = 0
key = "a"
value = "1"
comment = chr(0xE9) + chr(0xE9) + " text"
source = key + " = " + value + " # " + comment + "\n"
expected = {key: {"type": "integer", "value": value}}
code, out, err = cli_runner(input=source, package="./cmd/toml-decoder")
print(out)
print(err, file=sys.stderr)
assert code == EXIT_OK, (code, out, err)
assert json.loads(out) == expected
=== END AC lb-comment-non-ascii ===

=== AC lb-comment-tab ===
Intent: A horizontal tab inside a comment is permitted.
Requires: executable=go; scope=test

import json
import sys
from drydock_go import cli_runner

EXIT_OK = 0
key = "a"
value = "1"
tab = chr(9)
source = key + " = " + value + " # x" + tab + "y\n"
expected = {key: {"type": "integer", "value": value}}
code, out, err = cli_runner(input=source, package="./cmd/toml-decoder")
print(out)
print(err, file=sys.stderr)
assert code == EXIT_OK, (code, out, err)
assert json.loads(out) == expected
=== END AC lb-comment-tab ===

=== AC lb-comment-control-rejected ===
Intent: A forbidden control character inside a comment is rejected.
Requires: executable=go; scope=test

import sys
from drydock_go import cli_runner

EXIT_FAILURE = 1
for code_point in [0, 1, 8, 11, 12, 14, 31, 127]:
    source = "a = 1 # x" + chr(code_point) + "\n"
    code, out, err = cli_runner(input=source, package="./cmd/toml-decoder")
    print(code_point, out)
    print(err, file=sys.stderr)
    assert code == EXIT_FAILURE, (code_point, code, out, err)
    assert out == "", (code_point, out)
=== END AC lb-comment-control-rejected ===

=== AC lb-bare-cr-rejected ===
Intent: A carriage return that is not followed by a line feed is rejected inside a comment.
Requires: executable=go; scope=test

import sys
from drydock_go import cli_runner

EXIT_FAILURE = 1
source = "a = 1 # x" + chr(13) + "y\n"
code, out, err = cli_runner(input=source, package="./cmd/toml-decoder")
print(out)
print(err, file=sys.stderr)
assert code == EXIT_FAILURE, (code, out, err)
assert out == "", out
=== END AC lb-bare-cr-rejected ===

=== AC lb-crlf-newlines ===
Intent: Documents using CRLF line endings decode the same as documents using LF line endings.
Requires: executable=go; scope=test

import json
import sys
from drydock_go import cli_runner

EXIT_OK = 0
first_key = "a"
second_key = "b"
first_value = "1"
second_value = "2"
source = (
    first_key + " = " + first_value + "\r\n"
    + second_key + " = " + second_value + "\r\n"
)
expected = {
    first_key: {"type": "integer", "value": first_value},
    second_key: {"type": "integer", "value": second_value},
}
code, out, err = cli_runner(input=source, package="./cmd/toml-decoder")
print(out)
print(err, file=sys.stderr)
assert code == EXIT_OK, (code, out, err)
assert json.loads(out) == expected
=== END AC lb-crlf-newlines ===

=== AC lb-control-outside-comment-rejected ===
Intent: A forbidden control character outside strings and comments is rejected in a key and in a value.
Requires: executable=go; scope=test

import sys
from drydock_go import cli_runner

EXIT_FAILURE = 1
for source in ["a" + chr(1) + " = 1\n", "a = 1" + chr(127) + "\n"]:
    code, out, err = cli_runner(input=source, package="./cmd/toml-decoder")
    print(repr(source), out)
    print(err, file=sys.stderr)
    assert code == EXIT_FAILURE, (source, code, out, err)
    assert out == "", (source, out)
=== END AC lb-control-outside-comment-rejected ===

=== AC lb-invalid-utf8-rejected ===
Intent: Input that is not well-formed UTF-8 is rejected whether the bad bytes fall in a string, a comment, or a bare position. The fixtures are raw bytes, because the specification requires UTF-8 input.
Requires: executable=go; scope=test

import sys
from drydock_go import cli_runner

EXIT_FAILURE = 1
sources = [
    b'a = "\xff"\n',
    b"a = 1 # \xc0\xaf\n",
    b"a = 1 # \xed\xa0\x80\n",
    b'a = "\xf4\x90\x80\x80"\n',
    b'a = "\x80"\n',
]
for source in sources:
    code, out, err = cli_runner(input=source, package="./cmd/toml-decoder")
    print(repr(source), out)
    print(err, file=sys.stderr)
    assert code == EXIT_FAILURE, (source, code, out, err)
    assert out == "", (source, out)
=== END AC lb-invalid-utf8-rejected ===

=== AC lb-valid-multibyte ===
Intent: A valid non-ASCII character inside a basic string is preserved as that character.
Encoding: utf-8
Requires: executable=go; scope=test

import json
import sys
from drydock_go import cli_runner

EXIT_OK = 0
key = "a"
payload = chr(0xE9)
source = key + ' = "' + payload + '"\n'
expected = {key: {"type": "string", "value": payload}}
code, out, err = cli_runner(input=source, package="./cmd/toml-decoder")
print(out)
print(err, file=sys.stderr)
assert code == EXIT_OK, (code, out, err)
assert json.loads(out) == expected
=== END AC lb-valid-multibyte ===

=== AC parser-lexical-boundaries-slice ===
Intent: The comment, control-character, and encoding cases this story owns pass in the supplied toml-test suite.
Suite: scoped
Requires: executable=go; scope=test

import subprocess
import sys

result = subprocess.run(
    [
        "sh",
        "sources/stage_test.sh",
        "valid/comment/after-literal-no-ws,valid/comment/at-eof,valid/comment/at-eof2,valid/comment/noeol,valid/comment/nonascii,invalid/control/**,invalid/encoding/**",
    ],
    capture_output=True, text=True,
)
print(result.stdout)
print(result.stderr, file=sys.stderr)
assert result.returncode == 0, result.returncode
=== END AC parser-lexical-boundaries-slice ===

## User Acceptance

- None.

## Guardrails

- UTF-8 validation uses the standard library's strict check over the whole input before tokenizing.
- A forbidden control character is never silently dropped or replaced.
- Comments never alter the value of the preceding token.
