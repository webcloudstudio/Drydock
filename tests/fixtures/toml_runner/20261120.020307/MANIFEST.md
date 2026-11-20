# MANIFEST: toml
updated:     2026-11-20T02:10:25+00:00
state:       approved
blocks:      10

applied_specs: |
  ARCHITECTURE.md sha256=43979affc4c7c5e79def127daca325706844a8dbca2183b75b91cced8b162f7b commit=b3db3e3034f8ca042dfb6bf7f6d1aebe79b013c6 applied_by=block-1 applied_at=2026-11-20T02:13:39+00:00 build_sha256=b676a929970075f1475b538a848435c3177f300a2a44f1944e43822a1bbb8e7f

## story 1: Establish the standard-library-only Go module and the toml-decoder command boundary with a stub Decode and the tagged-JSON encoder.
id:           architecture
evidence: evidence/block-1.md
summary:      Establish the standard-library-only Go module and the toml-decoder command boundary with a stub Decode and the tagged-JSON encoder.
type:         foundational
kind:         capability
phase:        1
block:        1
implements:   ARCHITECTURE.md
instructions: |
  Create go.mod with a module path and a go directive of 1.22 or newer. Declare no require directives.
  Create internal/toml as package toml. Expose Decode(input string) returning a tagged document value and an error. In this story Decode returns a not-implemented error for every input.
  Create the tagged-JSON encoder in internal/toml. Tables encode as JSON objects (empty tables as {}). Arrays encode as JSON arrays (empty arrays as []). Every scalar encodes as an object with type and value, where value is always a JSON string.
  Create cmd/toml-decoder/main.go as package main. Read all of stdin, call toml.Decode, encode the result to stdout, and on any error write the error to stderr and exit 1. The program reads no arguments and no configuration files.
  Use only the standard library (encoding/json, io, os, fmt, strings, errors). Do not import any third-party TOML module.
  The module must build with go build ./cmd/toml-decoder.
stack:        go.md, common.md
stack_mode:   builder
size:         13743
provides:     toml-decoder, toml.Decode
acceptance:   yes
state: closed/verified

## story 2: Parse booleans, integers, and floats into tagged values, and replace the Decode stub with the document parser core.
id: parser-lexical-scalars
finding: Refit governing set incomplete: every required criterion and governed gate must pass: unverified acceptance: selector matched zero cases
evidence: evidence/block-2.md
summary: Parse booleans, integers, and floats into tagged values, and replace the Decode stub with the document parser core.
type: service
kind: capability
phase: 1
block: 2
implements: FEATURE-LexicalScalars.md
covers: LEX-001, LEX-002, LEX-003
context: ARCHITECTURE_compact.md
stack: go.md
stack_mode: consumer
size: 10474
consumes: toml.Decode
instructions: |
  Build the document lexer and parser core in internal/toml. Support key = value lines whose values are scalars, full-line and trailing comments, and the rule that each key/value pair ends at a newline or EOF.
  Booleans: exactly the lowercase tokens true and false. Encode type bool with value "true" or "false".
  Integers: optional + or - sign on decimal form. Decimal forms have no leading zeros except the single value 0, and +0 and -0 are valid. Underscores are allowed only between two digits. Prefixes 0x (hex, case-insensitive digits), 0o (octal), and 0b (binary) take no sign and allow leading zeros after the prefix. No underscore may sit between a prefix and its digits. Values must fit the signed 64-bit range; values outside it are errors. Encode type integer with the decimal text of the exact value.
  Floats: integer part per the integer rules, then a fractional part and/or an exponent (e or E, optional sign, digits). A decimal point needs at least one digit on each side. Reject forms such as .7, 7., and 3.e+20. Underscores only between digits. Accept the lowercase special values inf, +inf, -inf, nan, +nan, and -nan. Encode type float with decimal text that round-trips the IEEE 754 binary64 value, and infinities and NaN in the representation the suite expects.
  Do not add string, key, table, array, or datetime parsing in this story beyond what the scalar values require.
acceptance: yes
depends: architecture
state: closed/failed

## story 3: Harden the stdin, tagged-JSON, stderr-diagnostic, and exit-status contract of toml-decoder.
id: decoder-contract
summary: Harden the stdin, tagged-JSON, stderr-diagnostic, and exit-status contract of toml-decoder.
type: service
kind: capability
phase: 1
block: 3
implements: FEATURE-DecoderContract.md
covers: ARCH-001, ARCH-002
context: ARCHITECTURE_compact.md
stack: go.md, common.md
stack_mode: consumer
size: 9713
consumes: toml.Decode, toml-decoder
instructions: |
  The program is a filter. It reads all of stdin as UTF-8 TOML text, writes only tagged JSON to stdout, and exits 0 on success.
  On invalid TOML it writes exactly one diagnostic to stderr, writes nothing to stdout, and exits 1.
  Ensure stdout is written only after a successful decode, so a failed decode never leaves partial output.
  The program takes no arguments and reads no configuration files. Do not add flags or option parsing.
  Valid output for scalar-only documents must match the tagged JSON encoding defined in ARCHITECTURE.md.
acceptance: yes
depends: parser-lexical-scalars
state: pending

## story 4: Parse basic, multi-line basic, literal, and multi-line literal strings with their escape and trimming rules.
id: parser-strings
summary: Parse basic, multi-line basic, literal, and multi-line literal strings with their escape and trimming rules.
type: service
kind: capability
phase: 1
block: 4
implements: FEATURE-Strings.md
covers: STR-001, STR-002, STR-003
context: ARCHITECTURE_compact.md
stack: go.md
stack_mode: consumer
size: 11233
consumes: toml.Decode
instructions: |
  Basic strings in double quotes. Support the escapes \b \t \n \f \r \" \\ \uXXXX and \UXXXXXXXX. Each \u and \U value must be a Unicode scalar value (reject surrogates and values above U+10FFFF). Any other backslash escape is an error. Reject unescaped quotation marks, backslashes, and control characters other than tab. A basic string ends on the same line.
  Literal strings in single quotes. No escapes. A single line only. Reject control characters other than tab.
  Multi-line basic strings in triple double quotes. A newline immediately after the opening delimiter is trimmed (LF or CRLF). A line-ending backslash (last non-whitespace character on a line is an unescaped backslash) trims that backslash together with all whitespace and newlines up to the next non-whitespace character or the closing delimiter. One or two adjacent double quotes are allowed anywhere inside, including immediately before the closing delimiter. Escapes valid for basic strings apply. Allowed control characters are tab, LF, and CR. Newlines are normalized to LF.
  Multi-line literal strings in triple single quotes. A newline immediately after the opening delimiter is trimmed. No escapes. One or two single quotes are allowed anywhere, including immediately before the closing delimiter. Three or more consecutive single quotes inside the content are an error.
  Every string must be valid UTF-8.
acceptance: yes
depends: parser-lexical-scalars, decoder-contract
state: pending

## story 5: Enforce comment, whitespace, newline, control-character, and UTF-8 boundaries across the whole document.
id: parser-lexical-boundaries
summary: Enforce comment, whitespace, newline, control-character, and UTF-8 boundaries across the whole document.
type: service
kind: capability
phase: 1
block: 5
implements: FEATURE-LexicalBoundaries.md
covers: LEX-004
context: ARCHITECTURE_compact.md
stack: go.md
stack_mode: consumer
size: 9766
consumes: toml.Decode
instructions: |
  A hash symbol outside a string starts a comment that runs to the end of the line. A hash symbol inside a string is ordinary content.
  Comments may not contain control characters other than tab (U+0000 to U+0008, U+000A to U+001F, U+007F are rejected).
  Whitespace is tab or space only. Newline is LF or CRLF. A bare CR not followed by LF is an error.
  The input must be valid UTF-8. Invalid byte sequences are errors wherever they appear, including comments, keys, and strings.
  Control characters that the spec forbids in the document, outside permitted string forms, are errors.
acceptance: yes
depends: parser-strings
state: pending

## story 6: Parse bare, quoted, and dotted keys and enforce key-definition redefinition rules.
id: parser-keys
summary: Parse bare, quoted, and dotted keys and enforce key-definition redefinition rules.
type: service
kind: capability
phase: 1
block: 6
implements: FEATURE-Keys.md
covers: KEY-001, KEY-002
context: ARCHITECTURE_compact.md
stack: go.md
stack_mode: consumer
size: 8379
consumes: toml.Decode
instructions: |
  Bare keys match A-Za-z0-9_- and are non-empty. All-digit bare keys such as 1234 are valid and are strings.
  Quoted keys follow the basic or literal string rules, including the empty quoted keys "" and '' which are valid keys.
  Dotted keys join bare or quoted keys with dots. Whitespace around dots is ignored. Each dotted key part before the last creates a table level if it does not already exist.
  Defining the same key twice in one table is an error. Dotted keys cannot redefine an integer or other value. Dotted keys cannot redefine a table that was defined in [table] form.
  A key/value pair uses = with optional surrounding whitespace, and must end at a newline or EOF.
  Keys with the same spelling in bare and quoted form are the same key.
acceptance: yes
depends: parser-lexical-boundaries
state: pending

## story 7: Parse standard tables, implicit super-table creation, arrays of tables, and table ordering and conflict rules.
id: parser-tables
summary: Parse standard tables, implicit super-table creation, arrays of tables, and table ordering and conflict rules.
type: service
kind: capability
phase: 1
block: 7
implements: FEATURE-Tables.md
covers: TBL-001, TBL-002, TBL-003, TBL-004
context: ARCHITECTURE_compact.md
stack: go.md
stack_mode: consumer
size: 9060
consumes: toml.Decode
instructions: |
  Standard headers [a.b.c] create intermediate tables implicitly. Whitespace around header key parts is ignored. Defining the same table twice is an error. A later [x] that defines a super-table after its sub-tables is valid.
  Key/value pairs before the first header belong to the root table.
  Table headers cannot redefine a table created by dotted keys in a way that defines it again, and cannot redefine an explicit table. Sub-tables of a dotted-key table may be added with a header.
  Arrays of tables [[name]] append a new table element each time. Sub-tables and sub-arrays attach to the most recently defined element of the array.
  Appending to a statically defined array, including an empty static array, is an error. Defining a [[name]] where name is a table is an error. Defining a [name] where name is an array of tables is an error.
  A child table or array whose parent array element has not yet been defined is an error at parse time.
  Out-of-order table definitions are valid.
acceptance: yes
depends: parser-keys
state: pending

## story 8: Parse arrays with nesting, mixed types, and multi-line layout, and parse inline tables with closure rules.
id: parser-arrays-inline
summary: Parse arrays with nesting, mixed types, and multi-line layout, and parse inline tables with closure rules.
type: service
kind: capability
phase: 1
block: 8
implements: FEATURE-ArraysInlineTables.md
covers: ARR-001, ARR-002
context: ARCHITECTURE_compact.md
stack: go.md
stack_mode: consumer
size: 8481
consumes: toml.Decode
instructions: |
  Arrays are [ ... ] with comma-separated values. Whitespace is ignored. Nested and mixed-type arrays are valid. A trailing comma after the last value is valid.
  Multi-line arrays may contain newlines and comments between values, commas, and the closing bracket. Indentation is whitespace.
  Each array element encodes as its own tagged value. Empty arrays encode as [].
  Inline tables are { key = value, ... } on one line. Zero pairs are valid. A trailing comma is an error. Newlines between the braces are an error unless they fall inside a value such as an array.
  Inline tables are closed. Keys or sub-tables cannot be added to an inline table through dotted keys or a table header. Keys cannot be added to a table through an inline table assignment that redefines it.
  Inline tables may contain other inline tables, dotted keys, and arrays.
acceptance: yes
depends: parser-tables
state: pending

## story 9: Parse offset date-times, local date-times, local dates, and local times with truncation of excess fractional seconds.
id: parser-datetimes
summary: Parse offset date-times, local date-times, local dates, and local times with truncation of excess fractional seconds.
type: service
kind: capability
phase: 1
block: 9
implements: FEATURE-Datetimes.md
covers: DT-001, DT-002
context: ARCHITECTURE_compact.md
stack: go.md
stack_mode: consumer
size: 8461
consumes: toml.Decode
instructions: |
  Offset date-times follow RFC 3339: date, T or a single space as delimiter, time, and Z or a numeric offset (+HH:MM or -HH:MM).
  Local date-times omit the offset. Local dates are YYYY-MM-DD. Local times are HH:MM:SS with optional fractional seconds.
  Fractional seconds are kept to millisecond precision and any further digits are truncated, not rounded.
  Validate calendar and clock ranges (month, day for the month, hour, minute, and second including leap second 60). Reject out-of-range values.
  Encode datetime as RFC 3339 with its offset. Encode datetime-local as RFC 3339 without an offset. Encode date-local as the date part. Encode time-local as the time part.
acceptance: yes
depends: parser-arrays-inline
state: pending

## story 10: Run the complete unfiltered conformance suite as the terminal verification of the parser.
id:           conformance
summary:      Run the complete unfiltered conformance suite as the terminal verification of the parser.
type:         feature
kind:         test harness
phase:        1
block:        10
implements:   VERIFICATION.md
covers:       CONF-001
accepts:      st-001
instructions: |
  Assembly and intent story. It runs after every implementation story and carries no implementation work.
  Its single acceptance assertion runs sh sources/full_test.sh unfiltered and requires exit status zero. That assertion declares Suite: full.
  The harness is installed by sources/setup_harness.sh as a one-time precondition outside this story.
  Do not filter, skip, or reinterpret any conformance case.
stack:        go.md, common.md
stack_mode:   consumer
size:         6601
consumes:     toml-decoder, toml.Decode
depends:      decoder-contract, parser-lexical-scalars, parser-strings, parser-lexical-boundaries, parser-keys, parser-tables, parser-arrays-inline, parser-datetimes
acceptance:   yes
state:        pending
