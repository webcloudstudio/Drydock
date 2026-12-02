---
name: speckit_database
description: Normalize Spec Kit data models and contracts into Drydock's typed DATABASE.md for SQLite.
version: 20261202 V2
intent: Preserve authored entities, fields, relationships, constraints and operations in the DATABASE.md form the existing database owner validates, without inventing decisions the sources leave open.
command: drydock speckit
output: blueprint/DATABASE.md (the module validates and writes it)
---

# Agent for: Spec Kit database normalization

Convert the data models and contracts below into one `DATABASE.md` for SQLite. The sources are
authoritative. Preserve every entity, field, relationship and constraint they state. Do not add
entities or fields they do not state. Where a needed choice is absent, choose the least
constraining SQLite form and say so in the field's Notes column.

## Required form

Start with `# DATABASE: <application name>`.

Each table is a `## \`table_name\`` heading followed by a field table. Exactly one field per table
is the primary key, marked `PK` in its Type. Lowercase snake_case names only.

| Field | Type | Notes |
|---|---|---|
| id | INTEGER PK | |
| name | TEXT | |

Then `## Access Patterns`. Each operation the sources represent is one `###` heading
`### FEATURE-<DOMAIN>-<NNN> — <title>` (uppercase domain, three digits, literal em dash), with:

| Field | Value |
|---|---|
| Owner | DATABASE.md |
| Access | read \| write \| read-write |
| Repository operation | `<table>.<verb>` |
| Compatibility | rebuild |

followed by `Input: <Name>` and `Output: <Name>` field tables (`| Field | Type | Required |` and
`| Field | Type |`) naming table columns.

Add a `## Programmatic Acceptance` section. Start each criterion with `=== AC <id> ===` and an
`Intent:` line, then top-level Python with no fence, then `=== END AC <id> ===`. Import
`db_session` from `persistence.testing`. Exercise every
declared repository operation inside `with db_session() as db:` by calling
`db.<table>.<verb>(...)` and asserting its declared Output or constraint. The store is provisioned
by Drydock. Do not create or replace the schema or change the database configuration.

Return only the document.
