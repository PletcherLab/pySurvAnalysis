# Activity (DAM recordings)

A DAM monitor counts how often each tube's fly crosses its infrared beam at every reading. pySurv finds each fly's death from those counts ([DAM activity monitor recordings](help:dam-recordings)), and the **Activity** analysis measures how active each fly was while it was alive, compares the treatments, and tables the activity over time. It is offered only for a DAM recording; a DLife workbook, a worm plate workbook or a CSV has no movement record, and the analysis is not listed for them at all. An Experiment Script has no step of its own for it: a `run_analysis` step computes it with the rest.

## In the app

On the Analyze panel, tick **Activity** and click **Run analysis**. The analysis id for `omit:` is `activity`. Its figures are on the Plots panel: [Activity by treatment](help:plot-activity-by-treatment) draws from this analysis, and [the raster](help:plot-activity-raster), [activity over time](help:plot-activity-over-time) and [the tube traces](help:plot-tube-traces) are drawn from the recording whether or not it is ticked.

## What is measured

**Activity in a window** is a fly's movement counts per hour **while it was alive**, in a span of hours from the start of its monitor's recording:

- the counts of the readings after the window's start, up to the earlier of the window's end and the fly's death (the last reading, for a fly alive at the end);
- divided by those hours.

A fly that died before a window starts has no activity in that window and is not counted in it. A fly that died during it counts only the hours it was alive. The windows are `input.activity.windows_hours`, by default the first 24 hours, `[[0, 24]]`.

DAMSurvival's R code (`GetHoursActivity`) summed each tube's counts over the first hours **whether the fly was alive or not**, then dropped the tubes that summed to 0. A fly that died early then looked inactive. pySurv counts only the hours alive, so a fly's death does not lower its activity. The per-fly table keeps `counts` and `hours_alive` beside the rate, so the R figure can still be worked out from them.

## The tests

Per window, with two or more treatments:

| Test | What it compares |
|---|---|
| One-way ANOVA | The treatments' mean activity, assuming roughly normal values with similar spread (the R code's test). |
| Kruskal-Wallis | The treatments' activity by rank: robust to skewed counts and outlying flies. |
| Welch t-test, each pair | Two treatments' means, without assuming equal variances. Bonferroni-adjusted over the window's pairs, as the survival comparisons are. |

A p is missing where the test cannot be computed: the ANOVA and a pair's t-test need two or more flies in each treatment, and no test can rank flies whose activity is all the same. Each fly is one independent observation; the tests know nothing of monitors.

## The settings

```yaml
input:
  format: dam
  activity:
    windows_hours: [[0, 24], [24, 48]]   # spans of hours from the start
    bin_minutes: 60                      # activity over time
    raster_bin_minutes: 30               # the raster
```

Every key is optional; the defaults are shown in [The input: section](help:config-input). The windows and bins are always in hours and minutes from the start of the recording, whatever `global.time_unit` is. Changing a setting makes the member's Focuses **Out of Date**.

## The outputs

| File | What it holds |
|---|---|
| `data_output/activity_per_fly_<focus>.csv` | One row per fly and window: `window`, `chamber`, `treatment`, `fate`, `alive_until_hours`, `hours_alive`, `counts`, `counts_per_hour`. |
| `statistics/activity_summary_<focus>.csv` | Per window and treatment: `n`, `mean`, `sd`, `sem`, `median` of counts per hour. |
| `statistics/activity_tests_<focus>.csv` | Per window: `anova_F`, `anova_p`, `kruskal_H`, `kruskal_p`. |
| `statistics/activity_pairwise_<focus>.csv` | Per window and pair: `mean1`, `mean2`, `difference`, `t`, `df`, `p_value`, `p_bonferroni`, `significant_0.05`. |
| `data_output/activity_over_time_<focus>.csv` | Per bin and treatment: `n` flies alive through the bin, `mean` and `sem` counts per hour. |

The report's **Activity** section shows the summary, the tests and the figures; the Run Summary records the settings (`activity`) and each window's tests (`activity_tests`).

## Reading it

- Starved flies often grow **more** active before they die. Compare the windows: a treatment whose activity rises more in the second day may be searching for food harder.
- A difference in activity is about the flies **still alive**: if one treatment dies sooner, its later windows hold fewer flies, and those are its longest-lived. Read `n` before the mean.
- The tests take each fly as independent. Flies of one treatment on one monitor share that monitor's room and timing.

## See also

- [DAM activity monitor recordings](help:dam-recordings)
- [Activity by treatment](help:plot-activity-by-treatment)
- [Reading p-values and multiple comparisons](help:p-values)
