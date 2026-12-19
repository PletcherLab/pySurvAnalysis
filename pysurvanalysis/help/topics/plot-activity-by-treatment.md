# Activity by treatment

Activity by treatment is a bar per treatment of its flies' **mean activity while alive** in each window, with one standard error and a dot per fly. It draws the [Activity](help:analysis-activity) analysis, and is offered only for a DAM recording.

## In the app

- **Plots panel:** the **Activity by treatment** checkbox (plot id `activity_by_treatment`).
- It draws from the Activity analysis: with **Activity** unticked on the Analyze panel, this figure is left out too, and says so.

## What is drawn

- **A panel per window** of `input.activity.windows_hours`, titled with the window (`0–24 h`).
- **A bar per treatment**, in the Focus's order and colours: the mean counts per hour while alive, with an error bar of ± one SEM.
- **A dot per fly**, jittered sideways, so the spread and any outlying fly are visible; `n=` at the foot of each bar is how many flies were alive in the window.
- **y axis:** activity while alive, counts per hour.

## Reading it

- The bars are means; the [tests](help:analysis-activity) are in the report's Activity section and in `statistics/activity_tests_<focus>.csv`.
- `n` falls in later windows as flies die. A window where one treatment holds only a few flies says little about it.

## Where it appears

- File: `analysis/<focus>/plots/activity_by_treatment_<focus>.png` (150 dpi).
- The experiment report's **Activity** section.

## When it is not drawn

- Only a DAM recording is offered it.
- **Left Out** when unticked, or when the Activity analysis is unticked.
- **Not Applicable** when no fly was alive in any window.

## See also

- [Activity (DAM recordings)](help:analysis-activity)
- [Activity over time](help:plot-activity-over-time)
