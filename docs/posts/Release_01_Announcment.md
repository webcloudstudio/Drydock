# Drydock 1.0 is generally available — build and maintain software with low-end models

I’m releasing Drydock 1.0, an open-source software builder that runs on your existing Codex or Claude subscription. I built it to answer a practical question: how much software can I build with Luna or Haiku if I give the model one buildable story at a time, the interfaces it depends on, and a test that tells it when it’s done?

Drydock 1.0 brings the first build and the changes that follow into one workflow:

- **Full change management.** Start from a passing application. Submit a change request, revise your original notes, or edit a Blueprint directly. Refit routes requests to the Blueprints that own the behavior and records direct edits as new Blueprint versions. Drydock tests the change against the existing application, rebuilds affected steps, and checks for regressions. Once the change passes, you can fold its tickets and tests back into the Blueprint and keep the history.
- **GitHub Spec Kit compatibility.** Point `drydock import` at your Spec Kit directory. Drydock reads your specs, plan, and tasks in place and turns your Given/When/Then scenarios into executable acceptance tests. When you edit a story later, Refit picks up the change from the same tree.
- **Agile.** If you start with raw notes or design documents, Drydock breaks them into user stories and brings unresolved questions to the product owner in QuarterDeck, its local web console. Each buildable story gets a Blueprint. Their dependencies determine build order and which context the model gets at each step.
- **Test Driven Development.** Each Blueprint carries acceptance criteria written before implementation. Drydock pretests the criteria, runs them against the delivered software, and feeds failures back to the Builder for repair. A downstream story can then build on behavior the upstream story has demonstrated.

![Raw notes or Spec Kit feed Blueprints. Change requests, revised notes and Blueprint edits go through Refit. Both paths feed the same Builder.](Release_01_Workflow.png)

**How far did the low-end models get?** The published 0.8 release test matrix recorded passes on ten projects with both Codex Luna and Claude Haiku. Two Haiku runs used Sonnet for planning. On a Codex subscription, Luna built jq, CommonMark, TOML, and a SQLite reading-list app. You can inspect the applications and their build evidence. [jq](https://webcloudstudio.github.io/drydock-example-jq/) · [CommonMark](https://webcloudstudio.github.io/drydock-example-commonmark/) · [TOML](https://webcloudstudio.github.io/drydock-example-toml/) · [Reading List](https://webcloudstudio.github.io/drydock-example-readinglist/)

I also tested what happens *after* a build passes. On a working currency-rate service, Luna passed a 12-case Refit suite covering changes that cross Blueprint boundaries, requirements that replace earlier ones, and database changes. One distinction matters in practice: changing how rates are stored can leave callers alone. Changing what a rate lookup returns requires rebuilding the callers that consume it.

Install with `uv tool install drydock-sdd`. [GitHub repository (MIT)](https://github.com/webcloudstudio/Drydock) · [WebCloudStudio quick start](https://webcloudstudio.com/project-docs/drydock/QUICK_START.html)
