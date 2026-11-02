# Refit ownership and consumed contracts

`drydock refit route <Target> <query>` reads committed Core revisions and returns JSON. Queries
include Core IDs/files, exact provided CLI symbols, API methods/paths, URLs and measured application
paths (`app.py` or `app.py:qualified_symbol`). URL host, port and query parameters do not select a
Target. A unique declared provider returns `status: matched`. Multiple providers, description
matches and measured impact return `ambiguous` (exit 1); they require ownership resolution before
intake. `new_core` returns a `drydock plan <Target>` handoff (exit 0), creates no ticket and does
not start planning. Malformed usage exits 2. Missing/unregistered ownership must be reconciled
with `drydock refit <Target>` before routing. Missing measurements never establish non-impact.
The derived `refit/catalog.json` is rebuildable; committed source revisions remain authoritative.

Split a resolved request into one authored acceptance ticket per affected Core. Allocate one UUID
for the request and reuse it across `drydock refit add <Target> <Blueprint> <file> --request-id
<UUID>` calls. Retry the same UUID/Core/content to recover partial intake without duplicate work.
Group multiple items for one Core in one file. A later independent request receives a new UUID.
Related request identity adds no dependencies. An explicit `| Depends On | <ticket UUID or
Blueprint-relative filename>, ... |` header adds the referenced executable stories as prerequisites;
unknown references and references without a story are refused before ticket creation. The Core's
existing prerequisites and ticket chronology remain in force. Refit never builds.

A service with a represented input/output surface declares one `## Service Contracts` section
containing a single fenced JSON object. For example, a provider declares:

```json
{"schema_version": 1, "provides": {"GET /rates": {"input": {"date": "str"}, "output": {"rates": "list[Rate]"}}}, "consumes": []}
```

Its consumer declares the exact persistent provider Core UUID and immutable source revision:

```json
{"schema_version": 1, "provides": {}, "consumes": [{"provider": "<provider-Core-UUID>", "revision": 1, "interface": "GET /rates"}]}
```

Input/output mappings contain caller field names and caller type strings. Object order is
irrelevant. Added/removed fields, changed types, removed interfaces and missing prior signatures
are material. Private implementation text does not change this signature. Malformed contracts,
duplicate keys and invalid pins stop processing; prose is not inferred into a contract. Declare
`Provides`/`Consumes` and Manifest prerequisites consistently; this representation does not invent
or rewrite execution dependencies. Unrepresented dependencies retain conservative propagation.

A direct provider revision rebuilds its owner. Changed consumed signatures additionally schedule
explicit consumers and their dependent closure. Unchanged signatures do not rebuild represented
callers solely because they depend on the provider. Each passing copy records exact consumed
provider revisions/signatures in `refit/builds/<build-id>.json` and the passing Build Step. Only
consumers executed in that passing step update these snapshots. Failure/interruption preserves
previous snapshots; a lagging copy still owes changed interfaces after another copy catches up.
Integration preserves consumed references and does not publish consumption or applied state.

`DATABASE.md` continues using its existing `## Access Patterns` / `## Database Interface`
contract and `changed_operation_contracts`. Passing consumer snapshots record the exact DATABASE revision and existing operation fingerprint;
lagging copies compare through `changed_operation_contracts` and preserve its compatibility policy.
Storage length, defaults, indexes and SQL alone do not change caller contracts. Service JSON is not a second database contract or a migration engine.
