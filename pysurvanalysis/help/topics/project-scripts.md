# Project Scripts

A **Project Script** is a saved, re-runnable list of project-level steps, stored in `project.yaml` under `scripts:`. It is how you analyse every member, render figures and rebuild the Project Report in one action. A Batch Run is the same thing done in many Projects at once. The **Scripts** card, the last card in the Project panel, runs and edits them. It is dimmed until a Project is open.

## The Scripts card

- **The script picker** lists the Project's own scripts first (from `project.yaml`), then the built-ins **Standard pipeline** and **Report pipeline**, unless the Project already has scripts with those names.
- **Run script** runs the picked script in the background. Progress streams to the Output tab as `[1/3] Run in experiments`, `[2/3] …`, with each member's lines prefixed `[member]`. A script the [check](help:scripts-overview) refuses (an unknown action, a misspelt setting, a value of the wrong kind, …) does not start, nor does a pick that two of the Project's scripts are named. When a member fails, the script goes on with the others and then ends as failed, naming them (`✘ … failed: 2 member(s) failed: rep1, rep3`). With no Project open it warns *No Project selected.*
- **Edit scripts…** opens the [Script Editor](help:script-editor) on the Project's `project.yaml`, at the *Project scripts* level, whether or not an experiment is loaded. Switch the level to *Central experiment scripts* to edit `experiment_scripts:`. When you save, the Hub re-reads the Project, so the picker lists the saved scripts at once.

## The `batch` script

Every new `project.yaml` is created with one Project Script named `batch`. It is the script a Batch Run executes in this Project unless another is designated:

```yaml
scripts:
  - name: batch
    notes: Created with the project, and what a Batch Run runs here …
    steps:
      - action: run_in_experiments
        script: Standard analysis
      - action: render_publication_figures
      - action: test_across_experiments
      - action: project_report
experiment_scripts: []
```

A `batch` script written before pySurv had the [tests across experiments](help:across-experiments) has no `test_across_experiments` step. Ticking **Treat each experiment as a factor** in **Project design…** adds it, before `project_report`.

It is an ordinary script: you can edit, rename or replace it. A Project whose `scripts:` list is empty cannot be run by a Batch Run that has no designated script. The run fails that Project, says to author a script, and moves on. A `project.yaml` with no `scripts:` key at all gets the `batch` script added on its next save.

## Project actions

| Action (YAML key) | Parameters | What it does |
|---|---|---|
| **Validate project** (`validate_project`) | none | Checks every member shares the Project's Experiment Type and that each config is valid. Any problem **fails the script**. Divergences are logged without failing. |
| **Run in experiments** (`run_in_experiments`) | `script`: an Experiment Script name (required); `only`: member names (blank = every member) | Runs the named Experiment Script in each member, continue-on-error: a failing member is logged and the others still run, and the script then ends as failed. |
| **Render publication figures** (`render_publication_figures`) | `format`: `svg` (default), `pdf` or `png` | Same as the Actions card button: curated figures for every member and current Focus. |
| **Test across experiments** (`test_across_experiments`) | none | With **Treat each experiment as a factor** on: for each Focus two or more experiments share, a log-rank test stratified by experiment and a Cox model with the experiment as strata, written to the Project's `analysis/`. With the option off it logs one line and does nothing. A value of `experiment_factor:` that is neither true nor false **fails the script**. See [Tests across experiments](help:across-experiments). |
| **Project report** (`project_report`) | `formats`: default `pdf,md`; `with_narrative`: true/false; `provider`: as for the narrative below | Writes the Project Report from saved results. Fails the script if nothing was written. |
| **Generate AI narrative** (`generate_ai_narrative`) | `provider`: blank (the first provider set up) or one of the AI providers the app offers: `anthropic` or `openai` | Writes the narrative. A provider failure is logged and the script continues. |

## How run_in_experiments finds the Experiment Script

For each member, the named Experiment Script is looked up in this order:

1. the Project's central `experiment_scripts:` in `project.yaml` (one recipe serving every member);
2. the member's own `scripts:` in its `survival_config.yaml`;
3. the built-in of that name. The only built-in is `Standard analysis`: `run_in_focuses`, then `run_analysis`.

Every new `survival_config.yaml` is created with its own `Standard analysis` script (the same two steps), so you can see and edit it per member. Because `run_in_focuses` runs the rest of the script once per Focus, the `batch` script analyses **every Focus of every member**, not just the Active Focus.

Every member's script is found and checked before the first member runs. A member with no script of that name is logged as skipped and counted as a failure, and so is a member whose `experiment_type` is not known or whose own `scripts:` holds two of that name. A member whose script the [check](help:scripts-overview) refuses (a step its Experiment Type does not provide, a misspelt setting, …) **stops the whole Project's run** before any member runs: this is a hard error, not a skip, and so are two central scripts of that name. A **Blocked** member (no data, a config that is not valid YAML, …) is not run, and is named rather than counted as a failure. At the end, the step logs what happened to its own members, for example `run_in_experiments(<name>): 2/4 member(s) completed; failed: rep3; not run: rep4 (no data).`, and the script reports `Completed with N member failure(s): …` when any member failed.

## The built-in Project Scripts

| Name | Steps |
|---|---|
| **Report pipeline** | run_in_experiments (`Standard analysis`) → render_publication_figures → test_across_experiments → project_report. When no member has curated figure specs, the render step is dropped up front and the log says so. |
| **Standard pipeline** | validate_project → run_in_experiments (`Standard analysis`) → render_publication_figures → test_across_experiments → project_report. Validation failures stop it before anything runs, which is why Report pipeline suits unattended runs better. |

The seeded `batch` script has the same steps as Report pipeline, but as a copy in your file it always keeps its render step. With nothing curated, that step just logs *nothing rendered*.

## When a picked name is resolved

**Run script** looks the picked name up in the Project's own `scripts:` first, then among the built-ins. A Project script you name `Report pipeline` therefore overrides the built-in.

## See also

- [Experiment and Project Scripts](help:scripts-overview)
- [The Script Editor](help:script-editor)
- [Script action reference](help:script-actions)
- [Running Experiment Scripts](help:experiment-scripts)
- [Batch runs](help:batch-panel)
- [project.yaml and Project Defaults](help:config-project)
