# Activity over time

Activity over time is each treatment's **mean activity, hour by hour**, with a band of one standard error. It shows when the treatments are active (the day's rhythm) and how their activity changes as they starve. It is offered only for a DAM recording.

## In the app

- **Plots panel:** the **Activity over time** checkbox (plot id `activity_over_time`).
- It is drawn from the recording, whether or not the [Activity](help:analysis-activity) analysis is ticked.

## What is drawn

- Time is cut into bins of `input.activity.bin_minutes` (60 by default) from the start of the recording.
- In each bin, each fly **alive through the whole bin** gives its movement counts per hour. A fly that died during a bin is left out of that bin and every later one, so its last still minutes do not pull the mean down.
- **A line per treatment**: the mean of its flies' rates, in the Focus's colours and order, with a band of ± one SEM.
- A treatment's line is drawn while **three or more** of its flies are alive: one or two flies are not a treatment's mean. The table keeps every bin, with how many flies it holds.
- **x axis:** hours from the start of the recording. **y axis:** activity, counts per hour.

## Where it appears

- File: `analysis/<focus>/plots/activity_over_time_<focus>.png` (150 dpi); its numbers are `data_output/activity_over_time_<focus>.csv`, written when the Activity analysis runs.
- The experiment report's **Activity** section.

## Reading it

- Later bins hold fewer flies, and the flies left are a treatment's longest-lived. A line rising late may mean the survivors are more active, not that every fly became so.
- The band is the standard error of the mean, not a test. Compare windows with [the Activity analysis](help:analysis-activity).

## See also

- [Activity raster](help:plot-activity-raster)
- [Activity by treatment](help:plot-activity-by-treatment)
