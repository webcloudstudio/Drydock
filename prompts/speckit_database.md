---
name: speckit_database
description: Normalize Spec Kit data models and contracts into Drydock's typed DATABASE.md for SQLite.
version: 20261203 V4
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

The operation name is the method callers use, `db.<table>.<name>(...)`. Its Kind is one of
`get`, `list`, `create`, `update`, `upsert`, or `delete`. A name that is one of those words is
its own Kind, such as `entries.get`. Any other name, such as `entries.mark_read`, adds a
`| Kind | <kind> |` row after the operation row.

An optional `| Match |` row names the Input fields, each in backticks, that select the rows,
joined with AND. Each Kind uses its Input exactly as follows:

| Kind | Match | Input fields |
|---|---|---|
| `get` | a unique key; defaults to every Input field | exactly the Match |
| `list` | optional filters | the filters, all optional |
| `create` | not declared | the values inserted |
| `update` | defaults to the `PK` | the Match plus at least one column it sets |
| `upsert` | required; exactly one unique key | the Match plus the columns it sets, including every `NOT NULL` column without a `DEFAULT` |
| `delete` | defaults to every Input field | exactly the Match |

An update that writes a fixed value still carries that column in its Input, and the caller
passes the value: marking an entry read by id is `entries.update` with Input `id` and `status`.
A `list` whose order the sources state adds an `| Order |` row: one or more columns, each in
backticks and followed by `asc` or `desc`.

```markdown
| Repository operation | `entries.list` |
| Order | `id` asc |
```

Add a `## Programmatic Acceptance` section. Start each criterion with `=== AC <id> ===` and an
`Intent:` line, then top-level Python with no fence, then `=== END AC <id> ===`. Import
`db_session` from `persistence.testing`. Exercise every
declared repository operation inside `with db_session() as db:` by calling
`db.<table>.<verb>(...)` and asserting its declared Output or constraint. The store is provisioned
by Drydock. Do not create or replace the schema or change the database configuration.

A call returns its declared Output as a frozen dataclass read by attribute. `create`, `get`,
`update`, `upsert` and `delete` return that one row (`get`, `update` and `delete` may return
`None`); `list` returns a list of rows; an `update` or `delete` reaching many rows returns an `int`
count. Read fields as `entry.id`, never `entry["id"]`; pass a field, never a row, as an argument
(`mark_read(id=created.id)`); check a field's type, never the row's (`isinstance(created.id, int)`).
The generated store writes each Input value exactly as given and never trims, cases or otherwise
changes it; normalization the sources require (such as stripping a title) belongs to the story
that calls the store. A column declares only its type, `NOT NULL`, `PK`, `UNIQUE`, `REFERENCES` and
`DEFAULT`; there is no `CHECK` constraint, so never write one in a Notes cell and never assert that
the store rejects a value. Value rules (nonempty, no tab, one of `read` or `unread`) belong to the
story that calls the store. A criterion here passes values already in stored form and asserts that
they read back unchanged.

Return only the document.
