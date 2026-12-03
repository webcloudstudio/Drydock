# Implementation Plan: Reading List

**Branch**: `001-reading-list` | **Date**: 2026-12-02 | **Spec**: [spec.md](spec.md)

## Summary

A Python command-line reading list stored in SQLite: add titles, mark them read and list them.

## Technical Context

**Language/Version**: Python 3.11
**Primary Dependencies**: Python standard library only (`sqlite3`, `argparse`)
**Storage**: SQLite
**Testing**: pytest
**Target Platform**: Linux, macOS and Windows command line
**Project Type**: single

The entry point is `readinglist.py` at the application root, run as `python readinglist.py`. The
database file path is the value of the environment variable `DATABASE_PATH` when set, otherwise
`data/app.db` relative to the current working directory. Missing parent directories are created.
