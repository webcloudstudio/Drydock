# ReadingList Constitution

## Core Principles

### I. Command-Line Tool
The application is a single Python 3.11 command-line program using only the standard library. Every command writes results to standard output and diagnostics to standard error.

### II. Durable Local Data
Entries are stored in one SQLite database file. Data written by one invocation is visible to every later invocation. A rebuild or upgrade of the application never discards, renumbers or alters stored entries.

### III. Exact, Testable Output
Output formats, ordering, encoding and exit codes are specified exactly and are part of the contract.

**Version**: 1.0.0 | **Ratified**: 2026-12-02
