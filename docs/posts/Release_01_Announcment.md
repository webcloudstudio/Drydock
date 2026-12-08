Drydock 1.0 is now generally available.  Drydock is a best-practices-based MIT-licensed software builder that turns specifications into tested software. Input specifications can be in any form from notes/images to spec-kit projects.

* **Agile Process**
* **Test Driven Design**
* **Tailored Builder User Interface**
* **Build with low end models**
* **Graph Build Database**
* **Self Repairing Builds, Acceptance Criteria, and Planning**
* **Context Optimization**
* **Spec Kit Compatible**
* **Enterprise Technology Rules and Branding**
* **Best of Breed Software Maintenance Process**
* **Audit Trail/Resumable Builds**

Drydock is designed for large specifications. Builds are tested with Haiku and Luna.  

The Drydock Web Portal provides a step by step web interface governing builds your builds - This makes it easy to use and helps govern your builds.  Feedback at every step. Diagnostics show English when issues arise and can repair both the build and your specs.  

# Updated Drydock Workflow

    Project Design / Specification Collection
    Agile Decomposition
      Questionnaires based story refinement. Identify Blockers.
    Feature and Story Planning
      Layered Blueprints
      Test Driven AC Added To Stories 
      AC is Pretested and Repaired
    Build Optimization
    Iterative Build 
      Diagnose Errors and Repair
    Verify Build

The below workflow can be run with:  `drydock run builder MyApp --model haiku --indir "$INPUT_DIR"`

    drydock init MyApp                      
    drydock import MyApp "$INPUT_DIR"       # load specs, notes, images
    drydock analyze MyApp                   # stories, questions, blockers
    drydock plan MyApp                      # Blueprints, Manifest
    
    # verify and repair acceptance criteria
    drydock plan verify MyApp || drydock plan repair MyApp  
    
    # self-repairing build loop
    n=1; max=3
    while drydock status MyApp --ready
    do
        if [ "$n" -gt "$max" ]; then
            echo "hit $max build attempts - aborting"
            exit 1
        fi
        echo "*** BUILD ATTEMPT $n ***"
        drydock build MyApp || drydock diagnose MyApp --apply
        n=$((n+1))
    done
    
    drydock status MyApp --check            # Deterministic
    drydock score release MyApp             # LLM Analysis

# V1.0 Feature: Spec Kit Compatibility

Regression tested spec kit compatibility.  Drydock will read any specifications and will use all information provided in the process.

# V0.9 Feature: Refits / Software Maintenance

Edit the raw specs you input or the created blueprints. Add changes via tickets or raw text. Refit will correctly maintain your software using the minimum build.  Designed for quick iteration of new software.

# V0.8 Feature: Specification Versioning, Impact Tracking

Lineage is discovered and maintained.  Blueprint Versioning combines specifications and change tickets into an managed update.

Patent Pending: **Acceptance Criteria Conflict Detection, Specification Versioning, and Impact Tracking for Maintaining Specification-Built Software**

# V0.4 Feature: Encapsulated Persistence Layer

`DATABASE.md` encapsulates database access using pre-built native persistence libraries based on "named" SQL operations.  This minimizes change impact radius so most database changes will NOT require downstream blueprint rebuilds and enables database portability and versioning.

# V0.3 Feature: self-correcting acceptance criteria.

AC are recorded, categorized, and corrected before each build step so we can correctly measure "done" and code impact.

Patent Pending: **Verification, Repair, and Ledger Tracking of Acceptance Criteria for Staged Software Construction**

# V0.3 Feature: Self-Improving Builds

*drydock build* iterates until all Acceptance Criteria succeed, no progress is detected, or it fails.  Errors are picked up by *drydock diagnose* to identify root cause and propose/implement corrections.

# V0.2 UAT Testing

Automated Drydock Release Test Suite contains various projects of deterministic builds and is run under both Haiku and Luna with evidence maintained and published.  I had some trouble with larger corpus (test kit driven) projects which required *--plan-override-model sonnet* as planning failed on haiku (Luna worked well). Gemini was tested.

# Other Major Release Notes

* Builds tested using Haiku and Luna
   * Haiku 5.5 Builds with 100K-token escalation respected
* Token cost optimization by effort / model
* `BUILD_LINEAGE.jsonl` traces lineage - specs to code to specs.
* `drydock report` provides a core reporting suite
* `drydock uat` runs full build test suite and publishes output which can be found on webcloudstudio.com
* blueprint types: Foundational, Persistence, Core Services, Web services/API, UX screens.

# Try Drydock

    uv tool install drydock-sdd

* **Code Repository** (MIT)**:** [https://github.com/webcloudstudio/Drydock](https://github.com/webcloudstudio/Drydock)
* **Documentation/Home Page:** [https://webcloudstudio.com](https://webcloudstudio.com)

Please like/star the repository if Drydock is useful to you!
