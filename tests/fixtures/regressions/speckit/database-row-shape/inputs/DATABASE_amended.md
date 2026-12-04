---
drydock_blueprint_id: 1f2afc14-5e9e-42eb-b9d0-b905373499e1
drydock_core_id: 1f2afc14-5e9e-42eb-b9d0-b905373499e1
---
<!-- Spec Kit work source: a2a523e9a9021e6fea0f8936324e8487764a41457ba331bab230ddb7b03ad6af -->
# DATABASE: ReadingList

## `entries`

| Field | Type | Notes |
|---|---|---|
| id | INTEGER PK | `AUTOINCREMENT`. Assigned ascending from 1 in insertion order. Never reused or renumbered. |
| title | TEXT NOT NULL | Required. Stored stripped of leading and trailing whitespace; `create` strips before insert. CHECK: `length(title) > 0` and no tab (`char(9)`) or newline (`char(10)`): `instr(title, char(9)) = 0 AND instr(title, char(10)) = 0`. |
| status | TEXT NOT NULL DEFAULT 'unread' | CHECK: `status IN ('unread', 'read')`. Default `'unread'` because new entries are unread. |

## Access Patterns

### FEATURE-ENTRY-001 — Insert entry

| Field | Value |
|---|---|
| Owner | DATABASE.md |
| Access | write |
| Repository operation | `entries.create` |
| Compatibility | rebuild |

Input: EntryCreate

| Field | Type | Required |
|---|---|---|
| title | TEXT | yes |

Output: EntryId

| Field | Type |
|---|---|
| id | INTEGER |

### FEATURE-ENTRY-002 — Mark entry read

| Field | Value |
|---|---|
| Owner | DATABASE.md |
| Access | write |
| Repository operation | `entries.mark_read` |
| Kind | update |
| Match | `id` |
| Compatibility | rebuild |

Input: EntryMarkRead

| Field | Type | Required |
|---|---|---|
| id | INTEGER | yes |
| status | TEXT | yes |

Output: Entry

| Field | Type |
|---|---|
| id | INTEGER |
| title | TEXT |
| status | TEXT |

### FEATURE-ENTRY-003 — List entries

| Field | Value |
|---|---|
| Owner | DATABASE.md |
| Access | read |
| Repository operation | `entries.list` |
| Order | `id` asc |
| Compatibility | rebuild |

Input: EntryList (no filters)

| Field | Type | Required |
|---|---|---|

Output: Entry

| Field | Type |
|---|---|
| id | INTEGER |
| title | TEXT |
| status | TEXT |

## Programmatic Acceptance

=== AC FEATURE-ENTRY-001 ===
Intent: `entries.create` inserts a title, returns an integer id, and assigns ids in ascending insertion order.
from persistence.testing import db_session

with db_session() as db:
    first = db.entries.create(title="Dune")
    second = db.entries.create(title="Emma")
    assert isinstance(first.id, int)
    assert isinstance(second.id, int)
    assert second.id > first.id
=== END AC FEATURE-ENTRY-001 ===

=== AC FEATURE-ENTRY-002 ===
Intent: `entries.mark_read` sets the status of the entry with the given id to `read` and returns that entry.
from persistence.testing import db_session

with db_session() as db:
    entry_id = db.entries.create(title="Persuasion").id
    result = db.entries.mark_read(id=entry_id, status="read")
    assert result.id == entry_id
    assert result.status == "read"
=== END AC FEATURE-ENTRY-002 ===

=== AC FEATURE-ENTRY-003 ===
Intent: `entries.list` returns all entries ordered by id ascending, with titles stored stripped and new entries unread.
from persistence.testing import db_session

with db_session() as db:
    created = db.entries.create(title="Walden").id
    rows = db.entries.list()
    ids = [row.id for row in rows]
    assert ids == sorted(ids)
    row = next(r for r in rows if r.id == created)
    assert row.title == "Walden"
    assert row.status == "unread"
=== END AC FEATURE-ENTRY-003 ===
