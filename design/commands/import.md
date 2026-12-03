# MEMORY: drydock import

| Field | Value |
|---|---|
| Version | 2026-10-15 V1 |
| Description | Bring the Commander's source material into the Target as a read-only snapshot under `blueprint/sources/`, and optionally normalize an intent document into `COMPASS.md`. |
| Route | import |
| Modules | `import_markdown.py`, `import_source.py`, `source_refit.py`, `compass_sources.py`, `lineage.py` |
| Prompts | `import_compass.md` |
| Tests | `tests/test_import_*.py`, `tests/test_compass_sources.py` |
| Topics | — |
| Pending spec | 0 |
| Pending impl | 0 |

## Intent

Bring the Commander's source material into the Target as a read-only snapshot under
`blueprint/sources/`, and optionally normalize an intent document into `COMPASS.md`. The external
authoring tree stays the product's source of truth; the snapshot is Drydock's working copy and
changes only on an explicit import.

## Guardrails

- None.

## Details

### Current contract

`2026-12-02` · **Spec Kit routing.** `import_markdown.is_speckit_tree` checks a directory
`<Source>` before format detection. Both `.specify/` and `specs/` present: `cmd_import` calls
`cli._integrate_speckit` (shared with `drydock speckit`) and nothing is copied into
`blueprint/sources/`. Exactly one present: usage error exit 2, nothing written. Neither:
existing import. A non-`auto` `--format` on a Spec Kit tree exits 2. `--code <app-dir>` is
accepted only for a Spec Kit tree. A failed Spec Kit import records a failed `IMPORTED` status.
This reverses the 2026-11-05 rule that detection never inspects another tool's layout.
Proof: `tests/test_speckit.py` `test_import_*`, `tests/test_cli.py`
`test_import_refuses_a_partial_spec_kit_layout`.

`2026-11-19` · Readers of the imported snapshot use `source_files.iter_source_files`, which excludes `__pycache__`, `.pyc`, and `.pyo` from discovery and subsequent source attribution. Specification readers skip hidden bookkeeping. Verification retains its established hidden fixture inputs. Existing source snapshots and historical lineage records remain intact.

### History

`2026-11-05` · `--format speckit` is removed. Spec Kit trees are integrated in place by
[`drydock speckit`](speckit.md); nothing is copied into `blueprint/sources/`.

`2026-10-24` · The shared artifact parser treats repeated filenames within one response as
updates and selects the final body before normal command validation. Earlier drafts cannot
reject unrelated files; an unclosed final replacement is rejected without restoring the older
draft. Original execution evidence retains every occurrence. See [plan](plan.md) for the shared
replacement contract.

### Syntax

```text
drydock import <Target> <Source> [--format auto|markdown|source|compass|intent] [--force]
drydock import <Target> <speckit-root> [--code <app-dir>]
drydock import <Target> --update
```

`--format auto` (default) requires a file and detects its format; a directory needs `markdown` or
`source`. `--force` applies only to Compass imports.

### Rules

`2026-08-04` · **The snapshot is the Drydock source item.** Commands read
`blueprint/sources/`, never the external tree. Each import commits the Target repository and
records `IMPORTED`. Cost when broken: a silent edit to the external tree changes what the next
build means.

`2026-06-10` · **Copy imports never call a model.** `markdown` and `source` copy files
verbatim, preserving relative paths. Imported files must be UTF-8; a file that fails decoding is
not analyzed. Cost when broken: an import that paraphrases the specification it is meant to
preserve.

`2026-08-04` · **`--update` refreshes from the recorded root and takes no `<Source>`.** It compares
the recorded source root with the snapshot, copies added and changed files, leaves unchanged files
untouched, reports added, changed, deleted, and unchanged counts, and records a new source version
in `LINEAGE.json`. It never opens the Manifest. Cost when broken: a refresh that rewrites unchanged
files and dirties every consumer.

`2026-08-04` · **Compass-owned sources are immutable after setup.** A changed Compass-classified
source fails `--update` with the file names and the statement that a replan is required; it is
never copied and `COMPASS.md` is never modified. Classification comes from the `ANALYSIS.md`
source-role table; unlisted files are ordinary material. Cost when broken: a hard architectural
constraint silently becomes a no-op.

`2026-08-04` · **A deletion is recorded, never applied.** A file in the snapshot and absent from the
recorded root is marked deleted in `LINEAGE.json`; the local copy is retained so a refit ticket can
cite what was withdrawn, and the refresh is not blocked. Drydock never deletes a Blueprint
automatically. Cost when broken: a feature removed because a file moved.

`2026-10-21` · **A reply without artifacts is retried once, with the reason.** A successful reply that holds no artifact delimiter — prose, a question, a refusal — prints
`[import] response without artifacts, retrying once with the reason: "<excerpt>"` and reruns the
unchanged prompt with an appended `Artifact retry` block that quotes the reply and forbids asking,
refusing, or explaining (`--format compass` only). A second such reply fails the ordinary parse. Shared mechanism:
`artifact_blocks.retry_reply_without_artifacts`. *Broken:* LayersTesting `20261021.180733`
ended at analyze when Haiku asked which output form to use instead of emitting.

`2026-07-29` · **A Compass import is one normalization call.** `--format compass` (alias `intent`)
reads one non-empty file, normalizes it into `COMPASS.md` at the Target root with its guardrail,
and refuses an existing `COMPASS.md` unless `--force`. Cost when broken: Commander guidance
overwritten by a re-import.

### Mechanism

1. Resolve the Target; `--update` branches to `source_refit.update_import`.
2. Resolve the format (`auto` detects from a file).
3. Copy into `blueprint/sources/` (or normalize to `COMPASS.md`).
4. Commit the snapshot, record `IMPORTED`, print the imported paths.

### Exit codes

| Code | Condition |
|---|---|
| `0` | Imported or refreshed. |
| `1` | Missing or empty source, changed Compass source on `--update`, existing `COMPASS.md` without `--force`, unavailable recorded root, LLM failure. |
| `2` | Usage error: no `<Source>`, `<Source>` with `--update`, `auto` on a directory, unknown format. |

### Spec divergence

- The specification omits the `intent` alias for `compass`.
- The specification says `--update` "records a new source version"; it does not state that a
  changed Compass source fails the update or that deletions are reported, not applied.

## Decisions

-

## Questions

-

## Actions

-

## Working Notes

-
