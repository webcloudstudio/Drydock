# Feature Specification: Duplicate File Groups

**Feature Branch**: `001-duplicate-groups`
**Created**: 2026-12-02
**Status**: Draft

## User Scenarios & Testing

Every scenario runs the command with the directory that directly contains `a` and `b` as its working directory, so the relative arguments `a` and `b` name those two directories. Printed paths begin with the argument exactly as given.

### User Story 1 - Group duplicate files across directories (Priority: P1)

A user lists every set of files with byte-identical contents across the directory trees they name.

**Acceptance Scenarios**:

1. **Given** directories `a` and `b` where `a/x` and `b/y` both contain `dup`, **When** the user runs `python dupfind.py a b` with the directory that directly contains `a` and `b` as the working directory, **Then** standard output is exactly `a/x` and `b/y`, each followed by a newline, and the exit code is 0.
2. **Given** `a/x` containing `abc` and `b/y` containing `abd`, **When** the user runs `python dupfind.py a b`, **Then** standard output is empty and the exit code is 0.
3. **Given** two empty files `a/e1` and `b/e2`, **When** the user runs `python dupfind.py a b`, **Then** they are reported as one group.
4. **Given** `a/x` and `a/y` containing `one` and `b/z` containing `lonely`, **When** the user runs `python dupfind.py a b`, **Then** only the group `a/x`, `a/y` is reported.
5. **Given** a directory that does not exist, **When** the user names it, **Then** the exit code is 1 and standard output is empty.

### Edge Cases

- Files in nested subdirectories are included and printed with their full relative path.
- Two groups of the same size are ordered by their first path.
- Paths that differ only in letter case are distinct and sort by byte value, so `a/B` precedes `a/b`.

## Requirements

### Functional Requirements

- **FR-001**: The CLI accepts one or more directory arguments. With none it exits 2 with empty standard output. If any argument is not an existing directory it exits 1 with empty standard output.
- **FR-002**: Every regular file below each directory, at any depth, is a candidate. Symbolic links are neither followed nor reported.
- **FR-003**: A group is two or more candidates with byte-identical contents. Files of equal size with different contents are not duplicates. Empty files are duplicates of one another. A file with no duplicate is not reported.
- **FR-004**: A file is printed as the directory argument exactly as given, a `/`, and the file's path relative to that directory with `/` separators.
- **FR-005**: Within a group, paths are sorted ascending by their UTF-8 bytes. Groups are sorted by file size ascending, then by their first path ascending by UTF-8 bytes.
- **FR-006**: Each group is printed as its paths, one per line. Consecutive groups are separated by one empty line. There is no empty line before the first group or after the last. Every line ends in LF. No duplicates means empty output.
- **FR-007**: The exit code is 0 whenever all arguments are directories, whether or not duplicates exist. Diagnostics go to standard error.

## Success Criteria

- **SC-001**: Two runs over unchanged trees produce byte-identical output.
