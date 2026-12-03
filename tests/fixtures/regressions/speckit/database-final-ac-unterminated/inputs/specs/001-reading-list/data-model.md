# Data Model: Reading List

## Entry

One title on the reading list.

| Field | Type | Rules |
|---|---|---|
| id | integer | Primary key. Assigned ascending from 1 in insertion order. Never reused or renumbered. |
| title | text | Required. Stored stripped of leading and trailing whitespace. Nonempty. Contains no tab or newline. |
| status | text | `unread` or `read`. New entries are `unread`. |

Access patterns: insert an entry and return its id; mark one entry read by id; list all entries
ordered by id ascending.
