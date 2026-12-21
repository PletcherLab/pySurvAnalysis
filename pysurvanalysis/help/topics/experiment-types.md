# Experiment Types

An **Experiment Type** describes the *data source*: what kind of file an experiment reads, the time unit and axis label, the default censoring policy, the default quality settings, the report's sections, and the base set of figures and analyses a run can produce. It deliberately says nothing about the experimental *design*. One data file can hold several designs, so which analyses apply is decided per Focus by its [Focus Shape](help:focus-shape).

Every Member Experiment of a Project must share the Project's Experiment Type. This is the only value checked across members.

There are two: **Standard Lifespan**, the general case, and **Starvation**, which reads the same workbook and is analysed in hours.

## Standard Lifespan

| | |
|---|---|
| Key (in YAML) | `standard_lifespan` |
| Label (in the app) | Standard Lifespan |
| Describes | A census-scored lifespan cohort (DLife workbook): chambers of individuals scored to death, with unaccounted individuals treated as censored. |

Standard Lifespan is the general case. Every analysis the app can do is reachable from it, gated by Focus Shape rather than by type. CSV/TSV cohorts, [DAM recordings](help:dam-recordings) and [worm plate workbooks](help:worm-workbooks) are read under it too: the data's kind is `input.format` (in a Project, its **Data:**), not a type (see [Input data formats](help:data-formats)).

### Default global: settings

```yaml
global:
  time_unit: days
  time_label: Age (days)
  assume_censored: true
  min_n_per_chamber: 5
```

See [The global: section](help:config-global) for what each does.

### Base Plot Set, in report order

1. KM curves with at-risk table (`km_risk_table`) — the Headline Figure unless the Focus crosses factors
2. Kaplan-Meier curves (`km_curves`)
3. Cumulative deaths (`cumulative_events`)
4. Lifespan distribution (`survival_distribution`)
5. Mortality (qx) (`mortality`)
6. Hazard rate (`hazard`)
7. Smoothed hazard (`smoothed_hazard`)
8. Nelson-Aalen cumulative hazard (`nelson_aalen`)
9. Number at risk (`number_at_risk`)
10. Hazard-ratio forest (`hazard_ratio_forest`) — only when the Focus implies 2+ treatments
11. Log-log diagnostic (`log_log`) — only when the Focus implies 2+ treatments
12. Activity raster (`activity_raster`), Activity over time (`activity_over_time`), Activity by treatment (`activity_by_treatment`) and Tube movement traces (`tube_traces`) — only for a [DAM recording](help:dam-recordings); a census never shows them

A Focus that varies two or more factors also gets the **Faceted Kaplan-Meier** (`km_faceted`, which becomes its Headline Figure) and the **Lifespan interaction plot** (`interaction_lifespan`).

### Analysis Set

Log-rank pairwise, log-rank omnibus, Gehan-Wilcoxon pairwise, pairwise hazard ratios (each offered when the Focus implies 2+ treatments), parametric AFT models (always offered), the interaction analyses (offered when the Focus varies 2+ factors), and [Activity](help:analysis-activity) (offered only for a DAM recording). Lifetables, summary statistics, median and mean survival always run. See [The Analyze panel and Run analysis](help:analyze-panel).

### Report sections

Each run writes an experiment report for its Focus, with these sections in order: Focus · Experiment summary · Survivorship figures · Factorial analysis · Lifespan statistics · Survival comparisons · Activity · Data quality. A section with nothing to show is left out of that report. See [The experiment report](help:experiment-report).

## Starvation

| | |
|---|---|
| Key (in YAML) | `starvation` |
| Label (in the app) | Starvation |
| Describes | A census-scored starvation assay (DLife workbook): chambers of individuals kept without food and scored to death, with unaccounted individuals treated as censored. |

A starved fly lives hours to a few days rather than weeks, so a Starvation experiment is analysed and drawn **in hours** unless its `time_unit` says otherwise. The workbook is read exactly as a Standard Lifespan's: its `AgeH` hours are used as they are, or converted if you choose days or minutes. Everything else is Standard Lifespan's: the Plot Set, the Analysis Set, the report sections, the script actions and the checks. Only the report's opening paragraph and the AI narrative's instructions call it a starvation assay rather than a lifespan.

A starvation assay recorded in DAM activity monitors is a Starvation experiment too: the type describes the assay, and the recording is chosen with `input.format: dam`, not with a type of its own. Its deaths are found from when each fly stops moving. Assumed censoring and `min_n_per_chamber` do not apply to it, because each tube holds one fly. See [DAM activity monitor recordings](help:dam-recordings).

### Default global: settings

```yaml
global:
  time_unit: hours
  time_label: Age (hours)
  assume_censored: true
  min_n_per_chamber: 5
```

## Where the type is set

- **In a Project:** choose it in the Project editor (**Create project…**, **Initialize existing directory…** or **Project design…**). It is stored as `defaults: experiment_type:` in `project.yaml`. Members scaffolded by the app also write `experiment_type:` into their own config. Choosing another type changes the *Global* fields to that type's defaults (days for Standard Lifespan, hours for Starvation), except a value you set yourself, which is kept. **Initialize existing directory…** starts from the type its experiments already state.
- **For a standalone experiment:** the `experiment_type:` key in its `survival_config.yaml`, for example `experiment_type: starvation`. On the command line, `pysurvanalysis upgrade <dir> --type starvation` scaffolds one.

A standalone config with no `experiment_type` key is a Standard Lifespan. A member that names none takes its Project's type, from `defaults:`, as the members the lab's catalogue (LabData) writes do.

## Retired types

Older configs may name types that no longer exist:

| Old key | What it means now |
|---|---|
| `interaction` | The former "Interaction Experiment" (a 2×2 design). Read as Standard Lifespan. Its 2×2 analyses are now the Factorial Battery, offered to any Focus that varies two or more factors. |
| `custom` | The former "no particular type". Read as Standard Lifespan. |

Both keep working. The key is rewritten to `standard_lifespan` the next time the experiment's Focuses are saved. Any other unknown key is an error rather than a silent fallback. An experiment must not be analysed as though it were something else.

## Validation messages

| Message | Fix |
|---|---|
| `Unknown experiment_type '…'. Known types: standard_lifespan, starvation, or omit the key.` | Correct the spelling, or delete the key. |
| `<member> is a <type> but the Project's type is <type>. …` | Make the member match the Project (or remove its `experiment_type` so it inherits). |
| `<file> is a <type> but the Project's type is <type>. Every Member Experiment must share it …` | Shown when copying a config into a member. Nothing was copied; choose a config of the Project's type. |

## See also

- [The global: section](help:config-global)
- [Focus Shape — what a Focus is offered](help:focus-shape)
- [project.yaml and Project Defaults](help:config-project)
- [The Plots panel and Generate plots](help:plots-panel)
- [Validating configuration](help:validation)
