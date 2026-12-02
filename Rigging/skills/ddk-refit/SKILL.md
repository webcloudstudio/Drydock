---
name: ddk-refit
description: 'Turn a change request for a built Drydock Target into REFIT tickets, resolving a page URL, API route, command, error, or plain description to its owning Blueprints. Invoke with "/ddk-refit <Target> <change request>" (Claude Code) or "$ddk-refit <Target> <change request>" (Codex). One-shot; never builds. Trigger: "/ddk-refit", "$ddk-refit".'
version: 1.4.0
---

# ddk-refit — plain text to REFIT tickets

`/ddk-refit <Target> <change request>` (`$ddk-refit` in Codex) records a change to a built Target as REFIT tickets and
stops. The user runs `drydock build <Target>` when ready. This skill never builds.
The request may identify a page URL, API method and route, CLI command, screen, feature, Blueprint,
file, error message, or only the desired behavior. The user need not identify the underlying API
or Blueprint.

## Terms

- **REFIT ticket:** `targets/<Target>/blueprint/<Blueprint-stem>_refit_<NNN>.md`. It amends one
  Blueprint. Its filename is a label; `drydock_*` metadata and `refit/` records own its identity.
  A ticket without verified acceptance criteria stays PROPOSED and receives no Manifest story.
- **CHANGE ticket:** raw input in `targets/<Target>/blueprint/changes/`. This skill does not
  write CHANGE tickets.

## Procedure

1. Resolve the workspace with `drydock config show` and the Target under `targets/<Target>/`. If
   the Target is missing or ambiguous, ask once and stop.
2. Split the request into changes. Run `drydock refit route <Target> <query>` for each
   identified URL, method/route, command, file or feature. Routing reads committed Cores and
   measured impact. Exact declared providers can resolve ownership; `ambiguous` candidates need
   one focused ownership question before intake. Inspect the authored Blueprints and relevant
   implementation to resolve plain descriptions; measured overlap is a clue, never proof of
   ownership or non-impact. A page-only change does not imply a service/schema change.
   If `new_core` and source inspection confirm no existing owner, report the new-Core planning
   handoff `drydock plan <Target>` with the requested capability and stop; never attach it to an
   arbitrary Core or start planning/building. If inputs are not registered, run `drydock refit
   <Target>` before routing. Resolve each change to one Core; group all changes for a Core into
   one ticket. Include additional Cores only for actual requested contract changes or explicit
   consumed-contract impact. Do not route every measured overlap as another ticket.
3. For each Blueprint, read it and its existing `_refit_` chain in order, then write one ticket
   body covering all its items.
4. Write the body as acceptance criteria in the Blueprint's own form, never as narrative:

   ```markdown
   # <Short imperative title>

   ## Programmatic Acceptance

   === AC <blueprint-stem>-<slug> ===
   Intent: <one sentence stating what must hold>
   <executable assertions in the style of the Blueprint's existing AC blocks>
   === END AC <blueprint-stem>-<slug> ===

   ## User Acceptance

   - <observable condition that must hold>
   ```

   Each criterion states an end state that holds on every later build, for example "The button
   reads Process Raw". Quote required text exactly as the user gave it. State removals as absence.
   Never write "the user wants". Add a `## Layout` section only when element order or composition
   changes, and restate the full layout it replaces.
5. Allocate one request UUID and save one body per affected Core. Reuse the UUID for every
   related ticket and exact retry. Add a `| Depends On | <ticket UUID or Blueprint filename> |`
   header only for actual work references, not merely because tickets share a request. Submit
   prerequisite tickets first; a reference requires an executable story. Preserve Core dependency
   references. Never claim later chronology automatically supersedes earlier criteria: validated
   Build conflict review and passing publication own retirement. Run once per Blueprint:

   ```bash
   drydock refit add <Target> <Blueprint> <file> --request-id <UUID>
   ```

6. Print command output, or the unresolved ownership/new-Core planning handoff, for example:

   ```text
   Ticket SCREEN-SETUP-WORKSPACE_refit_001 created
   Manifest updated
   ```

Do not show drafts or ask for confirmation after ownership is resolved. do not run `drydock build`. A wrong ticket is
corrected by the next `/ddk-refit`.
