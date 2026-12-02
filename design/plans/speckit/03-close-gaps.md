# 03 · Implement reviewed gaps and protect shared workflows

Work in `/home/barlo/projects/drydock` on `speckit`. Read AGENTS.md, the topic, the affected command memories and plan 02's `review-results.md`. Implement confirmed gaps required for the five-kit workflow. Use the report's IDs and approved Decisions 5–6 as the backlog. Record out-of-scope findings and questions. Keep the master specification under its block approval rule.

## Work one gap at a time

1. Record the contract, resource owner, affected callers, allowed writes, and a native control case. Demonstrate the failure with temporary inputs through the public command or its application boundary. Capture the pre-change result.
2. Implement the smallest change in the existing owner. Favor an explicit Spec Kit binding over changes to native defaults. Test both branches of each changed dispatch. Update the command memory, user docs and changelog where behavior changes. Commit each proven slice and append its ID, test command and commit to the register.
3. Cover the following end-to-end state transitions. Reuse current revision intake, dependency graph, criterion history, candidate and publication mechanisms. Inspect the actual persisted records identified by plan 02.

| Transition | Required proof |
|---|---|
| Initial bind and build | Sources remain byte-identical. Nodes, dependencies, additive criteria, Questions, pins and published output match the reviewed contract. Reject drift and invalid input without publishing partial work. |
| Existing binding and changed source | Refit reads the bound tree. Initial intake cannot silently replace an accepted revision. A story edit reopens its owner and required dependents. Independent story state and prior evidence survive. Record old and candidate revision IDs and compare the actual reset set to the expected set. |
| Other edits | Exercise new feature, task-only semantic change, dependency edit, checkbox-only edit, revised contract, constitution, clarification resolution and file withdrawal. Assert graph changes, blocking Questions or no new work according to the reviewed contract. Withdrawal alone cannot authorize deletion of delivered behavior. |
| Failure and retry | Inject a failure after intake, during candidate build and before publication. Change an input during an active operation. Assert the last accepted revision and published output stay consistent, retry converges once, and unchanged intake duplicates neither work nor evidence. |
| SQLite | Exercise supported initial model and a supported Refit on a populated store. Assert rows survive, snapshot/recovery operates and candidate failure preserves published data. Enforce explicit unsupported-case diagnostics discovered in the audit. |
| Native controls | Run native new build, pre-satisfied/gated story, existing ticket Refit, SQLite change set, resume, score and report regressions. Compare states, exit codes and publication behavior to plan 02. |

## Verification and exit

Run the owner-specific failing tests, affected CLI/integration tests and then the full offline suite with fake model execution. Run lint and the installed wheel smoke when shared prompts, packaging or launch behavior changes. Account for every new failure against the recorded baseline. Preserve existing tests and independent oracles. Keep UAT runner adaptation and kit authoring in plan 04.

Deliver an updated gap register with fixed, deferred or decision-required disposition and evidence for every row. Gate plan 04 on a passing offline initial build → bound-source edit → Refit → rebuild → unchanged Refit, passing native controls and no unexplained new regression. Any blocking gap still open keeps this gate open.
