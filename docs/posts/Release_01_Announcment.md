# Drydock 1.0 GA Release — A Spec to Software Builder (MIT). 

Drydock 1.0 is now generally available.  Drydock is a best-practices-based MIT-licensed software builder that turns specifications into tested software. Input specifications can be in any form from notes/images to speckit projects. 

*  **Agile Process** 
*  **Test Driven Design**
*  **Build using low end models**
*  **Graph Build Database**
*  **Self Repair Builds and Plans**
*  **Context Optimization**
*  **Full Customized User Interface**
*  **Spec Kit Compatible**
*  **Enterprise Technology Rules and Branding**
*  **Best of Breed Software Maintenance Process**
*  **Audit Trail/Resumable Builds**

Drydock is designed for large specifications. Builds are tested with Haiku and Luna.  Drydock supports Product Owners with a step by step web interface governing builds.  

## Updated Drydock Workflow

    Data Collection
    Agile Decomposition
      Questionnaires for refinement. Identify Blockers.
    Feature and Story Planning
      Create Layered Blueprints
      Add AC For All Stories (Test Driven Development)
      Pretest/Repair AC
    Story Estimation
    Build Optimization
    Iterative Build 
      Diagnose Errors and Repair
    Verify Build

The below script can be run as individual commands or with the command:  `drydock run builder MyApp --model haiku --indir "$INPUT_DIR"`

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
    
    drydock status MyApp --check            
    drydock score release MyApp             # LLM 

## V1.0 Feature: Spec Kit Compatibility

Regression tested spec kit compatibility.  Drydock will read any specifications and will use all information provided in the process.

## V0.9 Feature: Software Maintenance

Edit the raw specs you input or the created blueprints. Add changes via tickets or raw text. Refit will correctly maintain your software using the minimum build.  Designed for quick iteration of new software.

## V0.8 Feature: Acceptance Criteria Self-Repair, Build Self-Repair

Patent Pending: **Verification, Repair, and Ledger Tracking of Acceptance Criteria for Staged Software Construction**

Patent Pending: **Acceptance Criteria Conflict Detection, Specification Versioning, and Impact Tracking for Maintaining Specification-Built Software**


## V0.4 Feature: Encapsulated Persistence Layer

`DATABASE.md` encapsulates db access using pre-built native persistence libraries based on "named" SQL operations.  This minimizes change impact radius so most database changes will NOT require downstream blueprint rebuilds. 

## V0.3 Feature: self-correcting acceptance criteria.  

AC are recorded, categorized, and corrected before each build step so we can correctly measure "done" and code impact.  

## V0.3 Feature: Self-Improving Builds

*drydock build* iterates until all Acceptance Criteria succeed, no progress is detected, or it fails.  Errors are picked up by *drydock diagnose* to identify root cause and propose/implement corrections.

## V0.2 UAT Testing 

The Drydock Release Test Suite is now 17 projects which provide deterministic builds under both Haiku and Luna.  I had some trouble with larger corpus (test kit driven) projects which required *--plan-override-model sonnet* as planning failed on haiku (but not luna). Gemini was spot tested.

## Other Major Release Notes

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
