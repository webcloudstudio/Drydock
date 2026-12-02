---
drydock_blueprint_id: 5bd9595e-8311-40eb-9f5d-79f41cf7112f
drydock_core_id: 5bd9595e-8311-40eb-9f5d-79f41cf7112f
---
# FEATURE: Strings

| Field       | Value |
|-------------|-------|
| Version     | 20261119 V1 |
| Description | Parses basic, multi-line basic, literal, and multi-line literal TOML strings with their escape and trimming rules. |

## Purpose

This feature adds the four TOML string forms to the parser in `internal/toml`. Every string must be valid UTF-8.

## Behavior

- Basic strings are in double quotes and end on the same line. They support the escapes `\b \t \n \f \r \" \\ \uXXXX` and `\UXXXXXXXX`. Each `\u` or `\U` value must be a Unicode scalar value; surrogates and values above U+10FFFF are errors. Any other backslash escape is an error. Unescaped double quotes, unescaped backslashes, and control characters other than tab are errors.
- Literal strings are in single quotes, have no escapes, and end on the same line. Control characters other than tab are errors.
- Multi-line basic strings are in triple double quotes. A newline (LF or CRLF) immediately after the opening delimiter is trimmed. A line-ending backslash, which is an unescaped backslash that is the last non-whitespace character on a line, is removed together with all whitespace and newlines up to the next non-whitespace character or the closing delimiter. One or two adjacent double quotes are allowed anywhere inside, including immediately before the closing delimiter. Escapes valid for basic strings apply. Allowed control characters are tab, LF, and CR. Newlines are normalized to LF.
- Multi-line literal strings are in triple single quotes. A newline immediately after the opening delimiter is trimmed. There are no escapes. One or two single quotes are allowed anywhere, including immediately before the closing delimiter. Three or more consecutive single quotes inside the content are errors.
- Strings encode with type `string` and the decoded text as `value`.

## Programmatic Acceptance

=== AC string-stage-gate ===
Intent: The supplied conformance cases for string forms run through the scoped stage gate.
Suite: scoped

import subprocess
import sys

pattern = "valid/string/**|invalid/string/**"
result = subprocess.run(
    ["sh", "sources/stage_test.sh", pattern],
    capture_output=True,
    text=True,
)
print(result.stdout)
print(result.stderr, file=sys.stderr)
assert result.returncode == 0, (result.returncode, result.stdout, result.stderr)
=== END AC string-stage-gate ===

=== AC basic-string-escapes-decode ===
Intent: A basic string containing every short escape, a non-ASCII letter, a supplementary-plane character, and a control character decodes to the same text it was built from.
Requires: executable=go; scope=test

import json
import sys
from drydock_go import cli_runner

expected = "\b\t\n\f\r\"\\\u00e9\U0001F600\u0001"
source = "key = " + json.dumps(expected, ensure_ascii=False) + "\n"
code, out, err = cli_runner(input=source)
print(out)
print(err, file=sys.stderr)
assert code == 0, (code, out, err)
assert json.loads(out) == {"key": {"type": "string", "value": expected}}
=== END AC basic-string-escapes-decode ===

=== AC basic-string-unicode-escapes-decode ===
Intent: The \u and \U escape forms decode to the Unicode scalar values they name.
Requires: executable=go; scope=test

import json
import sys
from drydock_go import cli_runner

source = r'key = "\u0041\U00000042"' + "\n"
expected = "AB"
code, out, err = cli_runner(input=source)
print(out)
print(err, file=sys.stderr)
assert code == 0, (code, out, err)
assert json.loads(out) == {"key": {"type": "string", "value": expected}}
=== END AC basic-string-unicode-escapes-decode ===

=== AC basic-string-malformed-rejects ===
Intent: Unknown escapes, surrogate and out-of-range Unicode escapes, raw control characters, stray quotes, and unterminated strings are refused without any output.
Requires: executable=go; scope=test

import sys
from drydock_go import cli_runner

sources = [
    r'key = "\q"' + "\n",
    r'key = "\uD800"' + "\n",
    r'key = "\U00110000"' + "\n",
    'key = "a' + "\x01" + 'b"\n',
    'key = "a"b"\n',
    'key = "unterminated\n',
]
for source in sources:
    code, out, err = cli_runner(input=source)
    print(out)
    print(err, file=sys.stderr)
    assert code == 1, (source, code, out, err)
    assert out == "", (source, out)
=== END AC basic-string-malformed-rejects ===

=== AC basic-string-tab-accepted ===
Intent: A literal tab inside a basic string is ordinary content and decodes unchanged.
Requires: executable=go; scope=test

import json
import sys
from drydock_go import cli_runner

value = "a\tb"
source = 'key = "' + value + '"\n'
code, out, err = cli_runner(input=source)
print(out)
print(err, file=sys.stderr)
assert code == 0, (code, out, err)
assert json.loads(out) == {"key": {"type": "string", "value": value}}
=== END AC basic-string-tab-accepted ===

=== AC literal-string-decodes-verbatim ===
Intent: A literal string keeps its backslashes and decodes to exactly the text between its single quotes.
Requires: executable=go; scope=test

import json
import sys
from drydock_go import cli_runner

raw = "C:\\Users\\nodejs\\templates"
source = "key = '" + raw + "'\n"
code, out, err = cli_runner(input=source)
print(out)
print(err, file=sys.stderr)
assert code == 0, (code, out, err)
assert json.loads(out) == {"key": {"type": "string", "value": raw}}
=== END AC literal-string-decodes-verbatim ===

=== AC literal-string-rejects-control-and-newline ===
Intent: A literal string containing a control character or a line break is refused without any output.
Requires: executable=go; scope=test

import sys
from drydock_go import cli_runner

for source in ["key = 'a" + "\x01" + "b'\n", "key = 'a\nb'\n"]:
    code, out, err = cli_runner(input=source)
    print(out)
    print(err, file=sys.stderr)
    assert code == 1, (source, code, out, err)
    assert out == "", (source, out)
=== END AC literal-string-rejects-control-and-newline ===

=== AC multiline-basic-leading-newline-trimmed ===
Intent: A newline immediately after the opening delimiter of a multi-line basic string is removed, and the remaining text is kept, with CRLF input normalized to LF.
Requires: executable=go; scope=test

import json
import sys
from drydock_go import cli_runner

body = "Roses are red\nViolets are blue"
expected = body
for source in [
    'key = """\n' + body + '"""\n',
    'key = """\r\n' + body.replace("\n", "\r\n") + '"""\n',
]:
    code, out, err = cli_runner(input=source)
    print(out)
    print(err, file=sys.stderr)
    assert code == 0, (source, code, out, err)
    assert json.loads(out) == {"key": {"type": "string", "value": expected}}
=== END AC multiline-basic-leading-newline-trimmed ===

=== AC multiline-basic-line-ending-backslash ===
Intent: A line-ending backslash removes the backslash and the following whitespace and newlines, so the words join with the single spaces that preceded each backslash.
Requires: executable=go; scope=test

import json
import sys
from drydock_go import cli_runner

words = ["The", "quick", "brown", "fox", "jumps", "over", "the", "lazy", "dog."]
source = 'key = """\\\n  ' + " \\\n\n  ".join(words) + '"""\n'
expected = " ".join(words)
code, out, err = cli_runner(input=source)
print(out)
print(err, file=sys.stderr)
assert code == 0, (code, out, err)
assert json.loads(out) == {"key": {"type": "string", "value": expected}}
=== END AC multiline-basic-line-ending-backslash ===

=== AC multiline-basic-quotes-inside ===
Intent: One or two adjacent double quotes are allowed inside a multi-line basic string, including immediately before the closing delimiter.
Requires: executable=go; scope=test

import json
import sys
from drydock_go import cli_runner

inside = 'Here are two quotation marks: "". Simple enough.'
ending = 'The string ends with two quotes ""'
for expected in [inside, ending]:
    source = 'key = """' + expected + '"""\n'
    code, out, err = cli_runner(input=source)
    print(out)
    print(err, file=sys.stderr)
    assert code == 0, (expected, code, out, err)
    assert json.loads(out) == {"key": {"type": "string", "value": expected}}
=== END AC multiline-basic-quotes-inside ===

=== AC multiline-basic-escapes-decode ===
Intent: Escapes valid for basic strings decode inside a multi-line basic string.
Requires: executable=go; scope=test

import json
import sys
from drydock_go import cli_runner

expected = "a\tb"
source = 'key = """' + json.dumps(expected, ensure_ascii=False)[1:-1] + '"""\n'
code, out, err = cli_runner(input=source)
print(out)
print(err, file=sys.stderr)
assert code == 0, (code, out, err)
assert json.loads(out) == {"key": {"type": "string", "value": expected}}
=== END AC multiline-basic-escapes-decode ===

=== AC multiline-basic-three-quotes-rejected ===
Intent: A run of three double quotes inside a multi-line basic string ends the string, so the text that follows it is refused.
Requires: executable=go; scope=test

import sys
from drydock_go import cli_runner

source = 'key = """a"""b"""\n'
code, out, err = cli_runner(input=source)
print(out)
print(err, file=sys.stderr)
assert code == 1, (code, out, err)
assert out == "", out
=== END AC multiline-basic-three-quotes-rejected ===

=== AC multiline-literal-trimmed-and-verbatim ===
Intent: A multi-line literal string trims its leading newline and keeps every other character, including backslashes and indentation, unchanged.
Requires: executable=go; scope=test

import json
import sys
from drydock_go import cli_runner

expected = "The first newline is\ntrimmed in raw strings.\n   All other whitespace\n   is preserved.\n"
source = "key = '''\n" + expected + "'''\n"
code, out, err = cli_runner(input=source)
print(out)
print(err, file=sys.stderr)
assert code == 0, (code, out, err)
assert json.loads(out) == {"key": {"type": "string", "value": expected}}
=== END AC multiline-literal-trimmed-and-verbatim ===

=== AC multiline-literal-quotes-inside ===
Intent: One or two single quotes are allowed inside a multi-line literal string, including immediately before the closing delimiter.
Requires: executable=go; scope=test

import json
import sys
from drydock_go import cli_runner

for expected in ['"' * 15, "it's ''ok''"]:
    source = "key = '''" + expected + "'''\n"
    code, out, err = cli_runner(input=source)
    print(out)
    print(err, file=sys.stderr)
    assert code == 0, (expected, code, out, err)
    assert json.loads(out) == {"key": {"type": "string", "value": expected}}
=== END AC multiline-literal-quotes-inside ===

=== AC multiline-literal-three-quotes-rejected ===
Intent: A run of three single quotes inside a multi-line literal string ends the string, so the text that follows it is refused.
Requires: executable=go; scope=test

import sys
from drydock_go import cli_runner

source = "key = '''a'''b'''\n"
code, out, err = cli_runner(input=source)
print(out)
print(err, file=sys.stderr)
assert code == 1, (code, out, err)
assert out == "", out
=== END AC multiline-literal-three-quotes-rejected ===

## User Acceptance

- None.

## Guardrails

- Accept only the escape sequences the specification lists; any other escape is an error.
- A string is never accepted as permissive input; malformed strings are refused.
- Newlines inside multi-line strings are normalized to LF in the decoded value.
