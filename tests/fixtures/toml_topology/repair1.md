## Declarations

## story architecture
summary:      Compilable standard-library-only Go module and decoder command boundary.
type:         foundational
kind:         capability
phase:        1
implements:   ARCHITECTURE.md
covers:       
context:      TECHNOLOGY_STACK.md
stack:        go.md, common.md
provides:     go module, cmd/toml-decoder, internal/toml package boundary
consumes:     
depends:      
acceptance:   yes
instructions: |
  Create go.mod at the module root with no require directives and the Go 1.22 floor.
  Create cmd/toml-decoder/main.go as package main that reads, delegates, and encodes.
  Create internal/toml as the parser package boundary, exposing Decode(string) returning a tagged structure and error.
  Build ./cmd/toml-decoder without error.

## story decoder-contract
summary:      Stdin, tagged JSON, diagnostic-stream, and exit-status contract.
type:         service
kind:         capability
phase:        1
implements:   ARCHITECTURE.md
covers:       
accepts:      st-001
context:      COMPASS.md
stack:        go.md, common.md
provides:     stdin to tagged JSON stdout filter, exit status contract
consumes:     toml.Decode
depends:      architecture
acceptance:   yes
instructions: |
  Valid input writes tagged JSON to stdout and exits 0. Invalid input writes nothing to stdout, writes a diagnostic to stderr, and exits 1. A harness precondition failure exits 2 and is never charged to the product.
  Empty stdin decodes to an empty JSON object and exits 0.
  Encode tables as objects, arrays as arrays, and every value as {"type","value"} with value always a JSON string.

## story parser-strings
summary:      TOML string cases.
type:         service
kind:         capability
phase:        1
implements:   FEATURE-Strings.md
covers:       parser-strings
accepts:      st-001
context:      ARCHITECTURE.md
stack:        go.md
provides:     string value decoding
consumes:     toml.Decode
depends:      decoder-contract
acceptance:   yes
instructions: |
  Implement basic, multi-line basic, literal, and multi-line literal strings per the TOML 1.0.0 String section, including escape rules and line-ending backslash trimming.
  Run only the scoped slice valid/string/** and invalid/string/** through stage_test.sh.

## story parser-lexical-scalars
summary:      Booleans, integers, and floats.
type:         service
kind:         capability
phase:        1
implements:   FEATURE-LexicalScalars.md
covers:       parser-lexical-scalars
accepts:      st-001
context:      ARCHITECTURE.md
stack:        go.md
provides:     boolean, integer, float value decoding
consumes:     string value decoding
depends:      parser-strings
acceptance:   yes
instructions: |
  Implement booleans, decimal, hex, octal and binary integers with underscores, 64-bit range checking, and floats including inf, nan, and exponents.
  Run only the scoped slice valid/bool, valid/integer, valid/float, and their invalid counterparts through stage_test.sh.

## story parser-lexical-boundaries
summary:      Comments, control characters, and encoding.
type:         service
kind:         capability
phase:        1
implements:   FEATURE-LexicalBoundaries.md
covers:       parser-lexical-boundaries
accepts:      st-001
context:      ARCHITECTURE.md
stack:        go.md
provides:     comment handling, control character rejection, UTF-8 validation, line ending rules
consumes:     boolean, integer, float value decoding
depends:      parser-lexical-scalars
acceptance:   yes
instructions: |
  Implement comment stripping outside strings, rejection of disallowed control characters, UTF-8 validity, and CR-without-LF rejection outside strings.
  Run only the scoped comment, control, and encoding slice through stage_test.sh.

## story parser-keys
summary:      Key forms and key-definition semantics.
type:         service
kind:         capability
phase:        1
implements:   FEATURE-Keys.md
covers:       parser-keys
accepts:      st-001
context:      ARCHITECTURE.md
stack:        go.md
provides:     bare, quoted, and dotted key parsing and redefinition rules
consumes:     comment handling, UTF-8 validation, line ending rules
depends:      parser-lexical-boundaries
acceptance:   yes
instructions: |
  Implement bare, quoted, and dotted keys, the empty quoted key, and rejection of redefinition of a directly defined key.
  Run only the scoped key slice through stage_test.sh.

## story parser-tables
summary:      Standard tables, redefinition, arrays of tables, and ordering.
type:         service
kind:         capability
phase:        1
implements:   FEATURE-Tables.md
covers:       parser-tables
accepts:      st-001
context:      ARCHITECTURE.md
stack:        go.md
provides:     standard tables, implicit super-tables, arrays of tables
consumes:     bare, quoted, and dotted key parsing and redefinition rules
depends:      parser-keys
acceptance:   yes
instructions: |
  Implement [table], implicit super-table creation, [[array of tables]], and rejection of table redefinition and array-of-tables conflicts.
  Run only the scoped table slice through stage_test.sh.

## story parser-arrays-inline
summary:      Arrays, inline tables, and inline-table closure.
type:         service
kind:         capability
phase:        1
implements:   FEATURE-ArraysInline.md
covers:       parser-arrays-inline
accepts:      st-001
context:      ARCHITECTURE.md
stack:        go.md
provides:     array and inline table values
consumes:     standard tables, redefinition, arrays of tables
depends:      parser-tables
acceptance:   yes
instructions: |
  Implement nested and multi-line arrays with trailing commas and comments, and inline tables with closure against later extension.
  Run only the scoped array and inline-table slice through stage_test.sh.

## story parser-datetimes
summary:      Offset and local date and time forms.
type:         service
kind:         capability
phase:        1
implements:   FEATURE-Datetimes.md
covers:       parser-datetimes
accepts:      st-001
context:      ARCHITECTURE.md
stack:        go.md
provides:     offset date-time, local date-time, local date, local time values
consumes:     array and inline table values
depends:      parser-arrays-inline
acceptance:   yes
instructions: |
  Implement offset and local date-time forms, including the space delimiter normalized to T, millisecond truncation, and rejection of malformed forms.
  Run only the scoped datetime slice through stage_test.sh.

## story conformance
summary:      Complete unfiltered suite after every implementation stage.
type:         feature
kind:         test harness
phase:        1
implements:   FEATURE-Conformance.md
covers:       conformance
accepts:      st-001
context:      ARCHITECTURE.md
stack:        go.md, common.md
provides:     full conformance verdict
consumes:     array and inline table values, offset date-time, local date-time, local date, local time values
depends:      parser-datetimes
acceptance:   yes
instructions: |
  Terminal story. Run sh sources/full_test.sh unfiltered and assert exit status zero. Declare Suite: full. Do not filter, skip, or assert a case count.
