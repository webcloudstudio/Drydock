# BIG ERRORS — action required

- Command: `build`
- Phase: LLM execution
- State: Error
- Timestamp: 2026-11-21T01:43:24+00:00
- Execution ID: 20261121.014219.720Z-e955f003
- Challenge Execution ID: -
- Classification: governed acceptance failed: decoder-contract
- Evidence / logs: /home/barlo/projects/drydock/uat/Toml/runs/20261121.012912/workspace/targets/toml/evidence/block-2.md

## Diagnostic

decoder-contract: FAIL (exit 1) · sh sources/stage_contract.sh decoder

## Recovery

Inspect the execution evidence, correct the execution issue, then run: drydock build toml --step block-2

## Diagnosis

CAUSE: The seven decode-dependent checks fail because `internal/toml.Decode` is an intentional stub in this block; the TOML grammar belongs to later parser stories, so no repair pass in this block can make them pass.
DO: Run the parser build stories first (lexical boundaries, lexical scalars, strings, keys, tables, inline arrays, datetimes) so `internal/toml.Decode` is implemented, then rerun `drydock build toml --step block-2`.
DO: If this block is meant to ship the stub, confirm that with the owner of the block plan so its acceptance criteria are scoped to the boundary checks only.
