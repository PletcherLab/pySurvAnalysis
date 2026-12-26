# Tests across experiments

A Project never pools its members: every curve, life table and model is one experiment's. When several lifespans of a Project test the same treatments, though, you may want one answer across them. The option **Treat each experiment as a factor** gives it, without pooling a curve: the step **Test across experiments** compares the treatments within each experiment and sums the evidence across experiments. Here an *experiment* is one Member Experiment, one lifespan.

The option is **off by default**, because Projects whose lifespans share a design are rare. With it off, nothing on this page happens, and the Project Report is as it always was.

## In the app

- **Turn it on:** Project panel → Create/Load card → **Project design…** → tick **Treat each experiment as a factor**, then **Save**. It is written as `experiment_factor: true` at the top of `project.yaml` (see [project.yaml and Project Defaults](help:config-project)). Ticking it also adds the step `test_across_experiments` to the Project's `batch` script, before `project_report`, if the script does not have it yet, so a Batch Run runs it.
- **Run it:** Project panel → **Actions** card → **Test across experiments**. The button is greyed while the option is off. The `test_across_experiments` step of a Project Script does the same; the built-in scripts and the `batch` script of a new Project include it, and with the option off it logs one line and does nothing.
- **Read it:** build the [Project Report](help:project-report). Its section *Across experiments* shows what the step saved.

Turning the option on or off changes no experiment's own results: no Focus becomes Out of Date.

## Which Focuses are tested

A Focus is tested across experiments when **two or more experiments declare it under the same name, varying the same factors** (with the same filters, if any). Its levels may differ between experiments: a treatment one experiment lacks contributes nothing there. A member with no declared Focus has the default `Unfiltered` Focus, so two such members with the same factors share it. When the experiments declaring a Focus disagree on its factors, the factors most of them share are tested (the first experiment's, on a tie), and each other experiment is left out and named.

The treatments are the cells of the Focus's varying factors, labelled as in the member reports (`wt/drug`). The reference is the first experiment's Reference Level of each factor (`wt/ctrl`).

Each experiment's data is read as its own analysis reads it: the Focus's slice, with its Exclusion Group and the workbook's chamber flags applied. An experiment whose Focus is Blocked, or whose data cannot be read, is left out of that Focus's test and named.

## What it runs

For each shared Focus:

| Test | What it asks |
|---|---|
| **Log-rank, stratified by experiment** | Do the treatments differ? Each experiment's observed and expected deaths are computed among its own flies at risk, then summed across experiments and tested together. A treatment that could not be compared in any experiment is named. |
| **Cox model, experiment as strata** | The same question by a likelihood-ratio test, with the treatment as the only covariate. Each experiment has its own baseline hazard; the hazard ratios are shared by every experiment. Its hazard ratios, each treatment against the reference, are reported with 95% intervals. |
| **Treatment by experiment** | Does the treatment's effect differ between experiments? A likelihood-ratio test of the Cox model above against one in which each experiment has its own hazard ratios. |

Because each experiment keeps its own baseline, an experiment whose flies all lived longer does not shift the comparison: only treatments within an experiment are ever compared.

**Treatment by experiment is a warning, never part of the model.** When it is significant (p < 0.05), the report and the log say: *"The treatment's effect differs between experiments (p = …): the hazard ratios shared by every experiment average over experiments that disagree. Read each experiment's own section before the shared result."*

Kaplan–Meier curves stay one experiment at a time: a survival curve has no simple corrected form, so no pooled or corrected curve is drawn.

## When nothing is tested

The step says why, in the log and in the report, and tests nothing for:

- **the whole Project**, when it holds one experiment, or when no Focus is shared;
- **one Focus**, when only one experiment declares it, when no two experiments declare it with the same factors, when it varies no factor, when fewer than two experiments could be used, or when each experiment holds treatments no other experiment holds, so the experiment cannot be told apart from the treatment.

## Where it writes

Into the Project's own `analysis/` folder, never into a member:

| File | What it holds |
|---|---|
| `analysis/across_experiments_tests.csv` | One row per test of each tested Focus: `focus`, `test`, `experiments`, `treatments`, `n`, `deaths`, `statistic` (χ²), `df`, `p_value`, `note` (a model's warning, the warning above, a treatment the log-rank test could not compare, or why a test could not run, with an empty `p_value`). A Focus not tested has one row, `test` = `Not tested`, with the reason in `note`. |
| `analysis/across_experiments_hazard_ratios.csv` | One row per treatment of each tested Focus: `focus`, `treatment`, `reference`, `hazard_ratio`, `hr_ci_lo`, `hr_ci_hi`, `p_value`. |
| `analysis/across_experiments.json` | The record the report reads: when it ran, each Focus's experiments and treatments, those left out and why, the tests, and what each experiment's numbers depended on (its Focus, Exclusion Group, data file and censoring). |
| `analysis/made_with_across_experiments.json` | Which pySurv made the files above: its version and commit, the settings, and the data files of every experiment in a test. |

Each run replaces them. A table with no rows is not written, and an older copy is removed.

## In the Project Report

With the option on, the report has a section **Across experiments** before the per-Focus sections. For each tested Focus: the experiments in the test with their treatments, N and deaths; any experiment left out and why; the three tests (χ², df, p), with the treatment-by-experiment row highlighted when it is significant; the hazard ratios; and the warning. Focuses not tested are listed with the reason.

The report never runs the step itself. It says *Not run yet* when the step has not run, and shows no numbers when they are **out of date**: when an experiment's data file, Focus, Exclusion Group or censoring changed since the step ran, when an experiment joined or left a tested Focus, when an experiment left out could be used now (it declares the shared factors, or its Focus is no longer Blocked), or when a Focus became shared. Run **Test across experiments** again, then rebuild the report.

## Pitfalls

- **A shared name is what joins Focuses.** Two experiments testing the same treatments under different Focus names are not compared. Use **Copy Focuses from…** in the Focus window to give them one name.
- **Different factor names are different designs.** `Genotype` in one workbook and `genotype` in another are not the same factor.
- **The step reads the data, not the saved results.** It does not need the members analysed first, and it does not make their results current.
- **A Project made before this option** keeps its own `batch` script. Ticking the option in Project design… adds the step to it; a script with another name is left alone, so add the step yourself in the Script Editor.

## See also

- [project.yaml and Project Defaults](help:config-project)
- [The Project Report](help:project-report)
- [Project actions — reports, figures, Plot Editor](help:project-actions)
- [Project Scripts](help:project-scripts)
- [Log-rank omnibus](help:analysis-logrank-omnibus)
- [The Cox factorial model](help:cox-factorial)
- [What a Focus is](help:focus)
