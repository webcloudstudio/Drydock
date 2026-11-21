# Blockers: Uat Stage
- target: toml
- source: drydock uat Toml
- declared: 2026-11-20T20:43:27-05:00

<!-- drydock-state: {"owner": "uat toml", "execution": "", "attempts": 1} -->

## blocker-001: initial-build-1
- kind: environmental
- class: uat stage
- auto-continue: no

### Error

drydock build toml exited 1.

stderr:
========================================================================
A MAJOR ERROR HAS OCCURRED — drydock build toml --override --repair-attempts 6 has stopped.
claude/haiku is diagnosing. Standing off; this takes up to a minute.
========================================================================
CAUSE: The seven decode-dependent checks fail because `internal/toml.Decode` is an intentional stub in this block; the TOML grammar belongs to later parser stories, so no repair pass in this block can make them pass.
DO: Run the parser build stories first (lexical boundaries, lexical scalars, strings, keys, tables, inline arrays, datetimes) so `internal/toml.Decode` is implemented, then rerun `drydock build toml --step block-2`.
DO: If this block is meant to ship the stub, confirm that with the owner of the block plan so its acceptance criteria are scoped to the boundary checks only.
========================================================================
error: build failed for toml: 1 step(s)
  Run Failed - Next Steps
  Target   toml
  Failed   decoder-contract — closed/failed: governed acceptance failed: decoder-contract
  Next     DRYDOCK_WORKSPACE=/home/barlo/projects/drydock/uat/Toml/runs/20261121.012912/workspace drydock diagnose toml --no-apply

Evidence:
  stderr: /home/barlo/projects/drydock/uat/Toml/runs/20261121.012912/evidence/commands/10-initial-build-1.stderr.log
  stdout: /home/barlo/projects/drydock/uat/Toml/runs/20261121.012912/evidence/commands/10-initial-build-1.stdout.log

### Why blocked

The build did not complete. UAT stopped before acceptance tests and scoring because the application is unfinished. Resolve the build error above before rerunning UAT.
