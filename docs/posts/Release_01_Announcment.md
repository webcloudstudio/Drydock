# Drydock 1.0 preview — Build from GitHub Spec Kit or raw notes, then change the software

I built Drydock to take a project from notes to working software using test-driven development with low-cost coding models. With 1.0, you can also start from a GitHub Spec Kit project and use the same Builder when the requirements change.

**My workflow**

    Spec Kit or raw notes → Blueprints → Builder → working software

    Change request or edited raw notes → Drydock tickets ─┐
    Edited Blueprint → new Blueprint version ─────────────┴→ Builder → updated software

If you already use Spec Kit, point `drydock import` at the project directory. Drydock reads the specs, plan and tasks in place. It turns acceptance scenarios into executable checks and adds checks for requirements the scenarios miss. Your Spec Kit files stay the source of truth.

After the first build, **Refit** routes a change to the Blueprint that owns the behavior. It runs the new checks against the last passing build to see what the software already does. The Builder then rebuilds the affected steps. For a database change, for example, callers are rebuilt only when their inputs or outputs change. You can fold the finished tickets back into the Blueprint with their checks intact.

**What I tested.** Five Spec Kit projects, from a word counter to a SQLite reading list, passed independent black-box graders with Codex Luna and Claude Haiku. A separate 12-case currency-service suite exercised Refit with Codex Luna, including multi-Blueprint requests, conflicting requirements and database changes.

[GitHub (MIT)](https://github.com/webcloudstudio/Drydock) · [WebCloudStudio quick start](https://webcloudstudio.com/project-docs/drydock/QUICK_START.html)
