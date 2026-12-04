# Implementation Plan: Duplicate File Groups

**Branch**: `001-duplicate-groups` | **Date**: 2026-12-02 | **Spec**: [spec.md](spec.md)

## Summary

A read-only Python command-line tool that groups files with identical contents across one or more
directory trees.

## Technical Context

**Language/Version**: Python 3.11
**Primary Dependencies**: Python standard library only
**Storage**: N/A
**Testing**: pytest
**Target Platform**: Linux and macOS command line
**Project Type**: single

The entry point is `dupfind.py` at the application root, run as `python dupfind.py`. Compare file
contents byte for byte or by a cryptographic digest of the full contents; size alone never makes
files duplicates.
