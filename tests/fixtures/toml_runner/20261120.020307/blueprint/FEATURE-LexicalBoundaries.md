---
drydock_blueprint_id: 8163d0c1-52a3-47c4-8cce-ca5c1c5a57fb
drydock_core_id: 8163d0c1-52a3-47c4-8cce-ca5c1c5a57fb
---
# FEATURE: Lexical Boundaries

| Field       | Value |
|-------------|-------|
| Version     | 20261119 V1 |
| Description | Enforces comment, whitespace, newline, control-character, and UTF-8 boundaries across the whole document. |

## Purpose

This feature enforces the lexical limits that apply to the whole document: comments, whitespace, newlines, control characters, and UTF-8 validity. Malformed input in these categories is refused. It is never accepted permissively.

## Behavior

- A `#` outside a string starts a comment that runs to the end of the line. A `#` inside a string is ordinary content.
- Comments may not contain control characters other than tab (U+0000 to U+0008, U+000A to U+001F, and U+007F are rejected).
- Whitespace is tab or space. A newline is LF or CRLF. A bare CR not followed by LF is an error.
- The input must be valid UTF-8. Invalid byte sequences are errors wherever they appear, including comments, keys, and strings.
- Control characters that the specification forbids in the document, outside permitted string forms, are errors.

## Programmatic Acceptance

=== AC lexical-boundary-stage-gate ===
Intent: The supplied conformance cases for comments, control characters, and encoding run through the scoped stage gate.
Suite: scoped

import subprocess
import sys

pattern = "valid/comment/**|invalid/control/**|invalid/encoding/**"
result = subprocess.run(
    ["sh", "sources/stage_test.sh", pattern],
    capture_output=True,
    text=True,
)
print(result.stdout)
print(result.stderr, file=sys.stderr)
assert result.returncode == 0, (result.returncode, result.stdout, result.stderr)
=== END AC lexical-boundary-stage-gate ===

=== AC hash-inside-string-is-content ===
Intent: A hash sign inside a basic string is ordinary content and does not start a comment.
Requires: executable=go; scope=test

import json
import sys
from drydock_go import cli_runner

value = "a # b"
source = 'key = "' + value + '"\n'
code, out, err = cli_runner(input=source)
print(out)
print(err, file=sys.stderr)
assert code == 0, (code, out, err)
assert json.loads(out) == {"key": {"type": "string", "value": value}}
=== END AC hash-inside-string-is-content ===

=== AC comments-full-line-and-trailing ===
Intent: Full-line comments and trailing comments are ignored and do not change the decoded document.
Requires: executable=go; scope=test

import json
import sys
from drydock_go import cli_runner

value_text = "1"
source = "# full-line comment\nkey = " + value_text + " # trailing comment\n"
code, out, err = cli_runner(input=source)
print(out)
print(err, file=sys.stderr)
assert code == 0, (code, out, err)
assert json.loads(out) == {"key": {"type": "integer", "value": value_text}}
=== END AC comments-full-line-and-trailing ===

=== AC comment-tab-accepted ===
Intent: A tab inside a comment is permitted and the document still decodes.
Requires: executable=go; scope=test

import json
import sys
from drydock_go import cli_runner

value_text = "1"
source = "# a\tb\nkey = " + value_text + "\n"
code, out, err = cli_runner(input=source)
print(out)
print(err, file=sys.stderr)
assert code == 0, (code, out, err)
assert json.loads(out) == {"key": {"type": "integer", "value": value_text}}
=== END AC comment-tab-accepted ===

=== AC comment-control-characters-rejected ===
Intent: A comment containing a control character other than tab is refused without any output.
Requires: executable=go; scope=test

import sys
from drydock_go import cli_runner

for control in ["\x00", "\x08", "\x1f", "\x7f"]:
    source = "# bad" + control + "\nkey = 1\n"
    code, out, err = cli_runner(input=source)
    print(out)
    print(err, file=sys.stderr)
    assert code == 1, (repr(control), code, out, err)
    assert out == "", (repr(control), out)
=== END AC comment-control-characters-rejected ===

=== AC crlf-newlines-accepted ===
Intent: Lines terminated by CRLF separate key/value pairs in the same way as LF.
Requires: executable=go; scope=test

import json
import sys
from drydock_go import cli_runner

first_text = "1"
second_text = "2"
source = "a = " + first_text + "\r\nb = " + second_text + "\r\n"
code, out, err = cli_runner(input=source)
print(out)
print(err, file=sys.stderr)
assert code == 0, (code, out, err)
assert json.loads(out) == {
    "a": {"type": "integer", "value": first_text},
    "b": {"type": "integer", "value": second_text},
}
=== END AC crlf-newlines-accepted ===

=== AC bare-carriage-return-rejected ===
Intent: A carriage return that is not followed by a line feed is refused without any output.
Requires: executable=go; scope=test

import sys
from drydock_go import cli_runner

source = "a = 1\rb = 2\n"
code, out, err = cli_runner(input=source)
print(out)
print(err, file=sys.stderr)
assert code == 1, (code, out, err)
assert out == "", out
=== END AC bare-carriage-return-rejected ===

=== AC whitespace-tab-accepted-formfeed-rejected ===
Intent: Tabs are accepted as whitespace around the equals sign, while a form feed outside a string is refused.
Requires: executable=go; scope=test

import json
import sys
from drydock_go import cli_runner

value_text = "1"
code, out, err = cli_runner(input="a\t=\t" + value_text + "\t\n")
print(out)
print(err, file=sys.stderr)
assert code == 0, (code, out, err)
assert json.loads(out) == {"a": {"type": "integer", "value": value_text}}

code, out, err = cli_runner(input="a = " + value_text + "\x0c\n")
print(out)
print(err, file=sys.stderr)
assert code == 1, (code, out, err)
assert out == "", out
=== END AC whitespace-tab-accepted-formfeed-rejected ===

=== AC document-control-characters-rejected ===
Intent: A control character outside a string, in a key or after a value, is refused without any output.
Requires: executable=go; scope=test

import sys
from drydock_go import cli_runner

for source in [
    "a = 1" + "\x01" + "\n",
    "a" + "\x7f" + " = 1\n",
    "a" + "\x1b" + " = 1\n",
]:
    code, out, err = cli_runner(input=source)
    print(out)
    print(err, file=sys.stderr)
    assert code == 1, (repr(source), code, out, err)
    assert out == "", (repr(source), out)
=== END AC document-control-characters-rejected ===

=== AC utf8-valid-non-ascii-accepted ===
Intent: Valid UTF-8 non-ASCII characters inside a string decode to the same characters.
Requires: executable=go; scope=test

import json
import sys
from drydock_go import cli_runner

value = "é"
source = 'key = "' + value + '"\n'
code, out, err = cli_runner(input=source)
print(out)
print(err, file=sys.stderr)
assert code == 0, (code, out, err)
assert json.loads(out) == {"key": {"type": "string", "value": value}}
=== END AC utf8-valid-non-ascii-accepted ===

=== AC invalid-utf8-refused-everywhere ===
Intent: Invalid UTF-8 byte sequences are refused whether they appear in a comment, a key, or a string.
Requires: executable=go; scope=test

import os
import shutil
import subprocess
import sys
import tempfile

workdir = tempfile.mkdtemp()
try:
    binary = os.path.join(workdir, "toml-decoder")
    build = subprocess.run(
        ["go", "build", "-o", binary, "./cmd/toml-decoder"],
        capture_output=True,
        text=True,
    )
    print(build.stdout)
    print(build.stderr, file=sys.stderr)
    assert build.returncode == 0, (build.returncode, build.stdout, build.stderr)

    for payload in [b"# \xff\nkey = 1\n", b"k\xffey = 1\n", b'key = "\xff"\n']:
        result = subprocess.run([binary], input=payload, capture_output=True)
        print(result.stdout)
        print(result.stderr)
        assert result.returncode == 1, (payload, result.returncode, result.stdout, result.stderr)
        assert result.stdout == b"", (payload, result.stdout)
finally:
    shutil.rmtree(workdir, ignore_errors=True)
=== END AC invalid-utf8-refused-everywhere ===

## User Acceptance

- None.

## Guardrails

- Comments, keys, and strings all fall under the UTF-8 requirement; no location is exempt.
- Do not accept a bare carriage return or any unlisted whitespace character permissively.
- Do not add any third-party text-normalization module.
