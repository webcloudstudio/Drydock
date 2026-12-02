# Frozen regression cases

One minimal case per demonstrated failure class, reproduced offline from a UAT run's recorded
evidence. A case replays the recorded model reply through the fake runner; it never calls a model.
Contract: `design/topics/stabilization.md` (Small frozen regression cases).

## Layout

```text
tests/fixtures/regressions/<capability>/<case>/
  case.json      index (required)
  reply.txt      recorded model reply or bad candidate, trimmed to what the defect needs
  inputs/        only the consumed Blueprint, Compass, criteria or config fragments
```

`<capability>` is the owning command or topic (`plan`, `build`, `refit`, `import`, ...). `<case>`
is a short kebab-case name for the failure class.

## case.json

| Field | Required | Meaning |
|---|---|---|
| `id` | yes | Stable id, `<capability>/<case>` |
| `stage` | yes | Command and stage that failed, e.g. `drydock plan verify` |
| `origin` | yes | `{"kit": ..., "run": ..., "step": ..., "commit": ...}` of the failing run |
| `contract` | yes | The contract the code broke, in one sentence |
| `expected` | yes | Correct disposition: exit code, defect class, or output property |
| `replies` | no | Files under the case directory fed to the fake runner, in call order |

Normalize paths and run ids. Never freeze credentials, `.env`, databases with business data,
caches, entire transcripts, or timestamps as expectations.

## Using a case

```python
from tests.regression_cases import load_case

case = load_case("plan", "duplicate-implements")
replies = case.replies()          # list[str], in call order
inputs = case.dir / "inputs"
```

The replay test lives in the capability's own test module, next to the code it protects.
