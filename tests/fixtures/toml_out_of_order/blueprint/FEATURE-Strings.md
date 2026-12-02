---
drydock_blueprint_id: d1cd9ee9-0d40-42c8-8d52-d49aeffc6527
drydock_core_id: d1cd9ee9-0d40-42c8-8d52-d49aeffc6527
---
# FEATURE: TOML String Forms

| Field       | Value |
|-------------|-------|
| Version     | 20261121 V1 |
| Description | Decoding of TOML basic, multi-line basic, literal, and multi-line literal strings, including escapes, line-ending backslash, and newline trimming. |
| Depends On  | FEATURE-DecoderContract.md |
| Provides    | string value decoding |
| Phase       | 1 |

## Purpose

Strings are the first value type decoded by `internal/toml`. Every string value is emitted as a tagged `string` whose `value` is the decoded text. Decoding follows the String section of `sources/toml-v1.0.0.md`.

## Status

Planned. Built in the `parser-strings` story.

## Trigger

The value parser encounters a `"`, `"""`, `'`, or `'''` delimiter at the start of a value or key.

## Sequence

1. Identify the form from the opening delimiter.
2. Read content up to the closing delimiter, applying the rules for that form.
3. Return the decoded text as a string value.

## Behavior by Form

**Basic `"..."`.** Single line. Recognized escapes: `\b`, `\t`, `\n`, `\f`, `\r`, `\"`, `\\`, `\uXXXX` (exactly 4 hex digits), and `\UXXXXXXXX` (exactly 8 hex digits). A code point must be a Unicode scalar value: not in U+D800 through U+DFFF, and not above U+10FFFF. Any other backslash sequence is reserved and rejected. A raw LF or CR ends the line and is rejected. Forbidden raw characters: U+0000 through U+0008, U+000A through U+001F, and U+007F. Tab (U+0009) is allowed. An unterminated string is rejected.

**Multi-line basic `"""..."""`.**
- A newline (LF or CRLF) immediately after the opening delimiter is trimmed.
- A raw CRLF inside the string is decoded as LF. A bare CR is kept as CR.
- Forbidden raw characters: U+0000 through U+0008, U+000B, U+000C, U+000E through U+001F, and U+007F. Tab, LF, and CR are allowed.
- A single `"` or a pair `""` is content anywhere inside. The string ends at the first run of three or more `"`. In that run, the final three quotes close the string and up to two preceding quotes are content. A run of six or more `"` is rejected.
- Line-ending backslash: an unescaped `\` that is the last non-whitespace character on its line removes the backslash, the line break, and all following spaces, tabs, and newlines, up to the next non-whitespace character or the closing delimiter. A `\\` followed by a newline is an escaped backslash and does not trigger trimming.
- All basic-string escapes are valid here.
- Text after the closing delimiter must be a valid continuation of the value (see FEATURE-Keys). Otherwise the value is rejected.

**Literal `'...'`.** Single line. No escapes. Forbidden raw characters: U+0000 through U+0008, U+000A through U+001F, and U+007F. Tab is allowed. An unterminated string is rejected.

**Multi-line literal `'''...'''`.**
- A newline (LF or CRLF) immediately after the opening delimiter is trimmed.
- No escapes. A raw CRLF is decoded as LF.
- Forbidden raw characters: U+0000 through U+0008, U+000B, U+000C, U+000E through U+001F except LF, and U+007F. A bare CR is rejected. Tab and LF are allowed.
- The quote-run rule matches multi-line basic, with `'` in place of `"`.

## Output

Every string value is `{"type": "string", "value": <decoded text>}`.

## Reads

- The decoder input bytes, already validated as UTF-8 by FEATURE-LexicalBoundaries.md.

## Writes

- A string value in the decoded tree.

## Programmatic Acceptance

=== AC str-basic-round-trip ===
Intent: A basic string containing plain ASCII text decodes to a string value holding exactly that text.
Requires: executable=go; scope=test

import json
import sys
from drydock_go import cli_runner

EXIT_OK = 0
key = "a"
text = "plain"
source = key + ' = "' + text + '"\n'
expected = {key: {"type": "string", "value": text}}
code, out, err = cli_runner(input=source, package="./cmd/toml-decoder")
print(out)
print(err, file=sys.stderr)
assert code == EXIT_OK, (code, out, err)
assert json.loads(out) == expected
=== END AC str-basic-round-trip ===

=== AC str-basic-escapes ===
Intent: Each compact and unicode escape in a basic string decodes to the single character it names.
Requires: executable=go; scope=test

import json
import sys
from drydock_go import cli_runner

EXIT_OK = 0
cases = [
    ("\\b", chr(8)),
    ("\\t", chr(9)),
    ("\\n", chr(10)),
    ("\\f", chr(12)),
    ("\\r", chr(13)),
    ("\\\"", chr(34)),
    ("\\\\", chr(92)),
    ("\\u00E9", chr(0xE9)),
    ("\\U0001F600", chr(0x1F600)),
]
for escape, expected_char in cases:
    source = 'a = "' + escape + '"\n'
    code, out, err = cli_runner(input=source, package="./cmd/toml-decoder")
    print(escape, out)
    print(err, file=sys.stderr)
    assert code == EXIT_OK, (escape, code, out, err)
    assert json.loads(out) == {"a": {"type": "string", "value": expected_char}}, (escape, out)
=== END AC str-basic-escapes ===

=== AC str-reserved-escapes-rejected ===
Intent: Escape sequences outside the specified set, and code points that are not Unicode scalar values, are rejected.
Requires: executable=go; scope=test

import sys
from drydock_go import cli_runner

EXIT_FAILURE = 1
rejected = ["\\x41", "\\a", "\\e", "\\'", "\\uD800", "\\U00110000", "\\u12"]
for escape in rejected:
    source = 'a = "' + escape + '"\n'
    code, out, err = cli_runner(input=source, package="./cmd/toml-decoder")
    print(escape, out)
    print(err, file=sys.stderr)
    assert code == EXIT_FAILURE, (escape, code, out, err)
    assert out == "", (escape, out)
=== END AC str-reserved-escapes-rejected ===

=== AC str-basic-control-rejected ===
Intent: A basic string containing a forbidden control character is rejected, and a literal tab inside it is accepted.
Requires: executable=go; scope=test

import json
import sys
from drydock_go import cli_runner

EXIT_OK = 0
EXIT_FAILURE = 1
for code_point in [0, 1, 8, 31, 127]:
    source = 'a = "x' + chr(code_point) + 'y"\n'
    code, out, err = cli_runner(input=source, package="./cmd/toml-decoder")
    print(code_point, out)
    print(err, file=sys.stderr)
    assert code == EXIT_FAILURE, (code_point, code, out, err)
    assert out == "", (code_point, out)
tab = chr(9)
source = 'a = "' + tab + '"\n'
code, out, err = cli_runner(input=source, package="./cmd/toml-decoder")
print(out)
print(err, file=sys.stderr)
assert code == EXIT_OK, (code, out, err)
assert json.loads(out) == {"a": {"type": "string", "value": tab}}
=== END AC str-basic-control-rejected ===

=== AC str-unterminated-rejected ===
Intent: A basic string that is unterminated, or that contains a raw newline, is rejected.
Requires: executable=go; scope=test

import sys
from drydock_go import cli_runner

EXIT_FAILURE = 1
for source in ['a = "abc\n', 'a = "ab\nc"\n']:
    code, out, err = cli_runner(input=source, package="./cmd/toml-decoder")
    print(repr(source), out)
    print(err, file=sys.stderr)
    assert code == EXIT_FAILURE, (source, code, out, err)
    assert out == "", (source, out)
=== END AC str-unterminated-rejected ===

=== AC str-literal-verbatim ===
Intent: A literal string keeps its backslashes verbatim, so its decoded text equals the text between its quotes.
Requires: executable=go; scope=test

import json
import sys
from drydock_go import cli_runner

EXIT_OK = 0
key = "a"
raw = "C:\\Users\\nodejs\\templates"
source = key + " = '" + raw + "'\n"
expected = {key: {"type": "string", "value": raw}}
code, out, err = cli_runner(input=source, package="./cmd/toml-decoder")
print(out)
print(err, file=sys.stderr)
assert code == EXIT_OK, (code, out, err)
assert json.loads(out) == expected
=== END AC str-literal-verbatim ===

=== AC str-literal-control-rejected ===
Intent: A single-line literal string containing a forbidden control character is rejected.
Requires: executable=go; scope=test

import sys
from drydock_go import cli_runner

EXIT_FAILURE = 1
source = "a = 'x" + chr(1) + "y'\n"
code, out, err = cli_runner(input=source, package="./cmd/toml-decoder")
print(out)
print(err, file=sys.stderr)
assert code == EXIT_FAILURE, (code, out, err)
assert out == "", out
=== END AC str-literal-control-rejected ===

=== AC str-multiline-basic-leading-newline ===
Intent: A newline immediately after the opening delimiter of a multi-line basic string is trimmed, and the remaining lines are kept.
Requires: executable=go; scope=test

import json
import sys
from drydock_go import cli_runner

EXIT_OK = 0
key = "str1"
lines = ["Roses are red", "Violets are blue"]
value = "\n".join(lines)
source = key + ' = """\n' + value + '"""\n'
expected = {key: {"type": "string", "value": value}}
code, out, err = cli_runner(input=source, package="./cmd/toml-decoder")
print(out)
print(err, file=sys.stderr)
assert code == EXIT_OK, (code, out, err)
assert json.loads(out) == expected
=== END AC str-multiline-basic-leading-newline ===

=== AC str-multiline-basic-line-ending-backslash ===
Intent: A line-ending backslash removes the line break and the following whitespace, so the folded string equals the single-line string.
Requires: executable=go; scope=test

import json
import sys
from drydock_go import cli_runner

EXIT_OK = 0
sentence = "The quick brown fox jumps over the lazy dog."
source = (
    'str1 = "' + sentence + '"\n'
    'str2 = """\n'
    'The quick brown \\\n'
    '\n'
    '\n'
    '  fox jumps over \\\n'
    '    the lazy dog."""\n'
)
expected = {
    "str1": {"type": "string", "value": sentence},
    "str2": {"type": "string", "value": sentence},
}
code, out, err = cli_runner(input=source, package="./cmd/toml-decoder")
print(out)
print(err, file=sys.stderr)
assert code == EXIT_OK, (code, out, err)
assert json.loads(out) == expected
=== END AC str-multiline-basic-line-ending-backslash ===

=== AC str-multiline-basic-quotes ===
Intent: Up to two quotation marks are content anywhere in a multi-line basic string, and a run of six or more quotation marks is rejected.
Requires: executable=go; scope=test

import json
import sys
from drydock_go import cli_runner

EXIT_OK = 0
EXIT_FAILURE = 1
q = chr(34)
for count in (1, 2):
    payload = q * count
    source = 'a = """' + payload + '"""\n'
    code, out, err = cli_runner(input=source, package="./cmd/toml-decoder")
    print(count, out)
    print(err, file=sys.stderr)
    assert code == EXIT_OK, (count, code, out, err)
    assert json.loads(out) == {"a": {"type": "string", "value": payload}}, (count, out)
for source in ['a = """x""" ."""\n', 'a = """x""""""\n']:
    code, out, err = cli_runner(input=source, package="./cmd/toml-decoder")
    print(repr(source), out)
    print(err, file=sys.stderr)
    assert code == EXIT_FAILURE, (source, code, out, err)
    assert out == "", (source, out)
=== END AC str-multiline-basic-quotes ===

=== AC str-multiline-literal-leading-newline ===
Intent: A newline immediately after the opening delimiter of a multi-line literal string is trimmed, and interior indentation is preserved.
Requires: executable=go; scope=test

import json
import sys
from drydock_go import cli_runner

EXIT_OK = 0
key = "lines"
text_lines = [
    "The first newline is",
    "trimmed in raw strings.",
    "   All other whitespace",
    "   is preserved.",
]
value = "\n".join(text_lines) + "\n"
source = key + " = '''\n" + value + "'''\n"
expected = {key: {"type": "string", "value": value}}
code, out, err = cli_runner(input=source, package="./cmd/toml-decoder")
print(out)
print(err, file=sys.stderr)
assert code == EXIT_OK, (code, out, err)
assert json.loads(out) == expected
=== END AC str-multiline-literal-leading-newline ===

=== AC str-multiline-literal-quotes ===
Intent: Up to two apostrophes are content in a multi-line literal string, a run of fifteen double quotes is kept verbatim, and a run of six apostrophes is rejected.
Requires: executable=go; scope=test

import json
import sys
from drydock_go import cli_runner

EXIT_OK = 0
EXIT_FAILURE = 1
payload = '"' * 15
source = "a = '''" + payload + "'''\n"
code, out, err = cli_runner(input=source, package="./cmd/toml-decoder")
print(out)
print(err, file=sys.stderr)
assert code == EXIT_OK, (code, out, err)
assert json.loads(out) == {"a": {"type": "string", "value": payload}}
source = "a = '''x''''''\n"
code, out, err = cli_runner(input=source, package="./cmd/toml-decoder")
print(out)
print(err, file=sys.stderr)
assert code == EXIT_FAILURE, (code, out, err)
assert out == "", out
=== END AC str-multiline-literal-quotes ===

=== AC parser-strings-slice ===
Intent: The string forms pass every supplied toml-test valid and invalid string case that this story owns.
Suite: scoped
Requires: executable=go; scope=test

import subprocess
import sys

result = subprocess.run(
    ["sh", "sources/stage_test.sh", "valid/string/**,invalid/string/**"],
    capture_output=True, text=True,
)
print(result.stdout)
print(result.stderr, file=sys.stderr)
assert result.returncode == 0, result.returncode
=== END AC parser-strings-slice ===

## User Acceptance

- None.

## Guardrails

- Strings are decoded from the specification only. No third-party TOML module is used.
- Escapes outside the listed set are rejected, not passed through.
- Unicode normalization is not applied to decoded text.
- Escape validation rejects surrogate code points and values above U+10FFFF.
