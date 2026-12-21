# project.yaml and Project Defaults

A **Project** is a directory with a `project.yaml` at its root. Each immediate subdirectory that holds a `survival_config.yaml` is one of its **Member Experiments**. `project.yaml` names the Project, states the question its members address, holds the **Project Defaults** every member inherits, and stores the Project's scripts. A Project never pools its members: each is analysed on its own, and the Project Report binds their results side by side. The one statistic across members is optional: `experiment_factor: true` turns on the [tests across experiments](help:across-experiments).

## In the app

- **Create project…** and **Initialize existing directory…** (Project panel, Create/Load card) write a new `project.yaml`.
- **Project design…** opens the same editor on the open Project. It has fields for the name, the question, **Treat each experiment as a factor** (`experiment_factor:`), and, under *Project Defaults*, **Experiment type:**, **Data:** (**DLife workbook**, **DAM monitor files** or **Worm plate workbook**), **Other deaths:** (shown only for worm plate workbooks) and the `global:` defaults. Everything else in the file (scripts, other default sections, keys from a newer version) is carried through unchanged when you save.
- **Validate YAMLs** checks `project.yaml` and every member's config.

## A complete example

```yaml
name: Crowding study
question: Does larval density change adult lifespan, and does it depend on sex?
experiment_factor: true
defaults:
  experiment_type: standard_lifespan
  global:
    time_unit: days
    time_label: Age (days)
    assume_censored: true
    min_n_per_chamber: 5
  input:
    format: excel
  exclusions:
    group: default
  omit:
    analyses: [parametric_aft]
scripts:
- name: batch
  notes: What a Batch Run runs here unless another script is designated.
  steps:
  - action: run_in_experiments
    script: Standard analysis
  - action: render_publication_figures
  - action: test_across_experiments
  - action: project_report
experiment_scripts: []
```

## Top-level keys

| Key | Type | Default | Effect |
|---|---|---|---|
| `name` | string | the directory name | The Project's display name. |
| `question` | string | empty | The one-line question the members address. It is shown on the Project Report cover and read by the AI narrative. |
| `experiment_factor` | true/false | `false` (also when absent) | **Treat each experiment as a factor.** True turns on the [tests across experiments](help:across-experiments): `test_across_experiments` compares the treatments of each Focus two or more members share, stratified by experiment, and the Project Report shows them. It is the Project's own setting, not a default: no member inherits it, and changing it puts no member's results Out of Date. Any value other than true or false (`yes`/`no`, `on`/`off` and `1`/`0` are read too) is a validation problem. |
| `defaults` | mapping | type defaults | **Project Defaults**: settings every member inherits unless it states its own. |
| `scripts` | list | the `batch` script | Project Scripts. A Batch Run executes `batch` unless another is designated. If the key is missing entirely, `batch` is added on the next save. An empty list is left alone, and such a Project fails a Batch Run that designates no script (the Project card still offers the built-ins). See [Project Scripts](help:project-scripts). |
| `experiment_scripts` | list | `[]` | Central Experiment Scripts. A script here serves every member and takes precedence over a member's own script of the same name — in a Batch Run, in `run_in_experiments` and on the Hub's Experiment scripts card alike. |

The Project Report is written to `<project>/<directory name>_report.pdf` (and `.md`). The tests across experiments write into `<project>/analysis/`. Publication Figure specs and styles live in `<project>/plot_specs.yaml`.

## Keys inside defaults:

| Key | Type | Default | Effect on members |
|---|---|---|---|
| `experiment_type` | string | `standard_lifespan` | The Project's [Experiment Type](help:experiment-types). This is the one value checked across members: every member must resolve to the same type. |
| `global` | mapping | the type's defaults | Merged key by key. See [The global: section](help:config-global). |
| `input` | mapping | none | Merged key by key. See [The input: section](help:config-input). `format: dam` is what the Project dialog's **Data: DAM monitor files** writes: every member that states no format reads its `data/` folder as a [DAM recording](help:dam-recordings), and **Validate YAMLs** names a member whose data is not one. `format: worm` is what **Data: Worm plate workbook** writes, and `other_deaths: censored` what its **Other deaths: Censor them** writes (see [Worm plate workbooks](help:worm-workbooks)). |
| `exclusions` | mapping | none | Merged key by key. `group:` sets the default active Exclusion Group name. Each member has its own `qc/remove_chambers.csv`, so the name only removes chambers in members that define that group. |
| `omit` | mapping | none | Merged per list (`analyses`, `plots`). See [The omit: section](help:config-omit). |
| any other key | any | none | Inherited as a whole value when the member does not state the key. (Experiment Scripts are the exception: share them through `experiment_scripts:` above, not `defaults:`.) |
| `focuses` | — | — | **Never inherited.** Validation warns and the key is ignored. |
| `data_file` | — | — | **Never inherited**: it names one member's own file. Validation warns and the key is ignored. |
| `factors` | — | — | **Legacy.** Validation warns. Members that inherit it become an `Interaction` Focus. |

## How inheritance works

When a member is loaded, its `survival_config.yaml` is merged over `defaults:`:

1. Start from every `defaults:` key except `focuses`, `data_file` and `about`, which describe one member and are never inherited.
2. For each key the member states:
   - `global`, `input`, `exclusions` and `omit` (when both sides are mappings) are merged key by key. The member's value wins for each key it states.
   - Any other key replaces the default wholesale.

Defaults are a *seed and template*, not an authority. A member that states a value keeps it. A member that says nothing follows the next edit to `project.yaml`. That is why members created by the app are deliberately minimal: restating a default in a member freezes today's value there. When you copy a config in from another member, the log names any sections that are now stated in the member and so no longer follow the Project.

### Why Focuses are never inherited

Members of one Project rarely share factors. An inherited Focus would be a Blocked Focus in every member it does not fit, and editing it would put every member's results Out of Date at once. To share a design, use **Copy Focuses from…** in the Focus window, which checks each Focus against the receiving member's data before writing it.

## What is enforced, and what is only declared

- **Enforced:** every member's Experiment Type must match the Project's. A mismatch is a validation problem, and a config of the wrong type is refused when copied into a member. A Starvation member cannot join a Standard Lifespan Project, nor the reverse.
- **Declared, not enforced:** differences in `time_unit`, `assume_censored` and the active Exclusion Group are legal. The Project Report lists them in its **Divergence Note**, and **Validate YAMLs** prints each as `divergence — …`. Differences in factors and Focuses are expected and appear in the Focus Inventory.

## Validation messages from project.yaml

| Message | Fix |
|---|---|
| `` project.yaml: `defaults: focuses:` is ignored — a member never inherits Focuses. Copy them into the members that share the design (the Focus window's Copy Focuses from…). `` | Remove `focuses:` from `defaults:` and copy Focuses into the members that need them. |
| `` project.yaml: `defaults: factors:` predates Focuses. Members that inherit it become an `Interaction` Focus on their next analysis; remove it once each has been analysed. `` | Analyse each member once (so the Focus is written into its config), then delete `factors:` from `defaults:`. |
| `` project.yaml: `defaults: data_file:` is ignored — it names one member's own file, so it belongs in that member's survival_config.yaml and is never inherited. `` | Move `data_file:` into the member that reads that file. |
| `project.yaml: Unknown experiment_type '…'. Known types: standard_lifespan, starvation, or omit the key.` | Fix or remove `defaults: experiment_type`. |
| `project.yaml: experiment_factor must be true or false, not '…'.` | Write `true` or `false`, or tick or untick **Treat each experiment as a factor** in **Project design…** and save. |
| `<member> reads <file>, but the Project's data is DAM monitor files: put the member's Monitor<N>.txt files in its data/ folder, or make the Project's Data a DLife workbook (Project design…).` | The Project says DAM (`defaults: input: format: dam`) but this member holds a workbook or a table. Move the recording's monitor files in, or, if the Project is a DLife one, choose **Data: DLife workbook** in **Project design…** and save. |
| `` <member>: `input.format: worm` (its own, or its Project's Data), but <file> is not a worm plate workbook … `` | The Project says worm plate workbooks (`defaults: input: format: worm`) but this member holds something else. Put its workbook in its `data/` folder, or change **Data:** in **Project design…**. |
| `<member> is a <type> but the Project's type is <type>. Every Member Experiment must share the Project's Experiment Type …` | Make the member's `experiment_type` match, or remove it so it inherits. |

## See also

- [survival_config.yaml reference](help:config-experiment)
- [Creating and opening a Project](help:project-create)
- [The Experiments card — members](help:project-members)
- [Experiment Types](help:experiment-types)
- [Validating configuration](help:validation)
- [Project Scripts](help:project-scripts)
