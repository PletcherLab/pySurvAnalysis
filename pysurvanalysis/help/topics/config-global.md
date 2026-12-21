# The global: section

The `global:` section of `survival_config.yaml` holds the data-source settings an Experiment Type supplies defaults for: the time unit and axis label, the censoring policy, and a quality threshold. In a Project these usually live once in `project.yaml` under `defaults: global:` and are inherited key by key by every member that does not state its own value.

## Example

```yaml
global:
  time_unit: days
  time_label: Age (days)
  assume_censored: true
  min_n_per_chamber: 5
```

This is exactly what a Standard Lifespan experiment is scaffolded with. A [Starvation](help:experiment-types) experiment starts the same, except `time_unit: hours` and `time_label: Age (hours)`.

## Keys

| Key | Type | Default (Standard Lifespan) | Effect |
|---|---|---|---|
| `time_unit` | `days`, `hours` or `minutes` | `days` (`hours` for Starvation) | The unit every age is analysed and shown in. A DLife workbook records ages in hours (its `AgeH` column), and a run **converts** them into this unit as the data loads: the lifetables, medians, means, RMST, the AFT fits, the Run Summary and every figure's time axis are all in it. A DAM recording's ages are hours too, and so are a worm plate workbook's (counted from its Day 0), converted in the same way. A CSV's time column names no unit, so its ages are read as already being in this one and are not converted. Case and a missing plural are forgiven (`Day` is `days`). The Project Report's Divergence Note compares it across members. |
| `time_label` | string | `Age (days)` (`Age (hours)` for Starvation) | The time-axis label on every analysis figure (and the QC viewer), and the default x-axis label of Publication Figures in the Plot Editor. A label of the form `Age (<unit>)` follows `time_unit`: with `time_unit: hours`, `Age (days)` is drawn as `Age (hours)`. Any other label is drawn as written. |
| `assume_censored` | true / false | `true` | DLife workbooks, and worm plate workbooks whose Design sheet gives starting counts. When true, each chamber starts with its Design-sheet `SampleSize` (a worm plate its `Worms`), and individuals not accounted for by deaths or explicit censorings are right-censored at the chamber's last census. When false, only what the census records is counted. No effect on CSV data or DAM recordings. See [Censoring policy](help:censoring). |
| `min_n_per_chamber` | non-negative integer | `5` | A per-chamber minimum sample size, where `0` means "off". Not applied to a DAM recording, whose chambers are tubes of one fly. A chamber with fewer individuals is **flagged, never excluded**: the Chamber QC viewer draws it in amber and lists it, and the report's Data quality section names it as a warning. Whether to exclude it is your QC decision. |

Keys the type does not define are kept as they are. The Project editor shows them too, so they are not lost when the project is saved.

## Where to set it

- **For a whole Project:** open the Project panel and choose **Project design…**. The *Project Defaults* box has a **Global** form, built from the Experiment Type's own keys. `time_unit` is a list of days, hours and minutes, and choosing one changes an `Age (<unit>)` label beside it to match. A blank text field means "use the type's default", and nothing is written for it. A checkbox or a list is always written. See [project.yaml and Project Defaults](help:config-project).
- **For one experiment:** add the key under `global:` in its `survival_config.yaml`. Only state the keys you want to differ. Restating a Project default freezes it in this member, so later Project edits stop reaching it.

## Checking it

**Validate YAMLs** reports:

| Message | Fix |
|---|---|
| `` `global:` must be a mapping. `` | `global:` must be followed by indented `key: value` lines, not a list or a single value. |
| `` `global.time_unit` must be a string (e.g. days). `` | Write a word, e.g. `time_unit: days`. |
| `` `global.time_unit` must be one of days, hours, minutes (it is '…'). `` | Choose one of the three. A run refuses a unit it cannot convert to. |
| `` `global.assume_censored` must be true or false. `` | Write `true` or `false`, without quotes. `"yes"` or `1` are not accepted. |
| `` `global.min_n_per_chamber` must be a non-negative integer (0 turns the check off). `` | Write a whole number ≥ 0, without quotes. |

## Pitfalls

- **Changing the unit rescales a workbook's numbers.** A workbook's `AgeH` hours become days (÷ 24) or minutes (× 60), so a median of 360 hours reads 15 days. Its Focuses are then Out of Date until they are run again. Results saved before the unit converted anything are in hours, so with `time_unit: days` they are Out of Date too.
- **Numbers you typed are in the unit.** The Plot Editor's band times and X limits, and an RMST script step's τ, are in `time_unit`. Change them when you change the unit.
- **A CSV is never converted.** Set `time_unit` to the unit its time column is already in.
- **`time_label` labels every figure's time axis**: the Hub's and the report's figures, the Defined Plots, and a new Publication Figure's x label. A Publication Figure saved earlier keeps the labels stored in its Spec, except that an `Age (<unit>)` in them follows `time_unit`. Other words stay until you change them in the Plot Editor.
- **Censoring differences between members.** If members of a Project use different `assume_censored` values, the Project Report declares it in its Divergence Note. This difference changes how every unscored individual is counted.

## See also

- [Censoring policy](help:censoring)
- [survival_config.yaml reference](help:config-experiment)
- [project.yaml and Project Defaults](help:config-project)
- [Experiment Types](help:experiment-types)
- [Validating configuration](help:validation)
