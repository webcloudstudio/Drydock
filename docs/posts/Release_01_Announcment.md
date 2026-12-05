# Drydock 1.0 — Build software from GitHub Spec Kit or raw notes, then change it with Refit

I built Drydock to turn specifications and design notes into working software using Agile and test-driven development. The part I wanted to get right for 1.0 was the **second build**. Once an application passes its tests, I want to be able to change a requirement, see which parts of the application owe me work, and run the same Builder again.

![Drydock build and change workflows. Raw notes or GitHub Spec Kit feed Blueprints. Change requests and source edits go through Refit as tickets or Blueprint revisions. Both paths use the same Builder to produce tested software.](Release_01_Workflow.png)

**The first build.** If I start with raw notes, Drydock analyzes them into stories, flags questions I need to answer, and plans the stories into Blueprints. Each Blueprint describes a piece of the software and carries executable acceptance criteria. The Builder works through them in dependency order, tests the code, and uses failed checks to guide repairs.

If I already have a **GitHub Spec Kit** project, I can start here:

    drydock init MyApp
    drydock import MyApp ./my-speckit-project
    drydock build MyApp
    drydock score ac MyApp

Drydock reads the Spec Kit files in place. It takes the build order from the plan and tasks, turns Given/When/Then scenarios into runnable checks, and adds checks for requirements the scenarios miss. If a requirement still needs clarification, I get a question before the build starts.

**Changing working software.** I can file a change ticket, edit a Blueprint directly, or revise the original notes. Refit starts from a passing build, identifies the affected Blueprints, and pretests the new criteria against the existing application. A check that already passes tells the Builder which behavior is already there.

For example, if I change how the currency service stores rates, the database step can change while its callers keep their passing results. If I change what a rate lookup returns, the callers that depend on that result have work to do too. Once the change passes, I can fold its tickets and checks back into the Blueprint. The next change starts from that version.

**What I tested.** Five Python Spec Kit projects passed independent black-box graders under both Codex Luna and Claude Haiku, from a word counter and duplicate-file finder to a SQLite reading list. I also ran a 12-case Refit suite against a working currency service with Luna. It covered requests spanning multiple Blueprints, conflicting requirements, database changes, and three changes applied together.

**Try Drydock:** `uv tool install drydock-sdd`

[Source on GitHub (MIT)](https://github.com/webcloudstudio/Drydock) · [WebCloudStudio quick start](https://webcloudstudio.com/project-docs/drydock/QUICK_START.html) · [Published example builds](https://webcloudstudio.github.io/drydock-example-readinglist/)
