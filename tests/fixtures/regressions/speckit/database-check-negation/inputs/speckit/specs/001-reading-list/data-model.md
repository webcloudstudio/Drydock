# Data Model: Reading List

## Entry

One title on the reading list.

| Field | Type | Rules |
|---|---|---|
| id | integer | Primary key. Assigned ascending from 1 in insertion order. Never reused or renumbered. |
| title | text | Required. The application strips leading and trailing whitespace and rejects an empty title or one containing a tab or newline before it inserts; the store saves the value exactly as given and declares no CHECK constraint. |
| status | text | `unread` or `read`, written only by the application. New entries are `unread` (column default). |

Access patterns: insert an entry and return its id; mark one entry read by id; list all entries
ordered by id ascending.
