# Activity raster

The activity raster shows **every fly's activity over its whole life** at once: one row per fly, its movement counts in each bin of time as a colour, blank once it died. It is the picture DAMSurvival's R code drew (`MakeRasterPlots`). It is offered only for a DAM recording.

## In the app

- **Plots panel:** the **Activity raster** checkbox (plot id `activity_raster`).
- It is drawn from the recording, whether or not the [Activity](help:analysis-activity) analysis is ticked.

## What is drawn

- **A panel per treatment**, in the Focus's order, two to a row, titled with the treatment's display name and how many flies it holds.
- **A row per fly**, longest-lived at the bottom, shortest-lived at the top, so the edge where the colour stops is the treatment's survival curve on its side.
- **x axis:** hours from the start of the recording, in bins of `input.activity.raster_bin_minutes` (30 by default).
- **Colour:** the fly's movement counts in the bin, on one viridis scale for every panel, capped at the 99th percentile of all bins so a few very busy bins do not wash the rest out. The colour bar says the cap.
- **Blank** from the bin the fly died in: the bin a fly died in mixes its last movements with its stillness. A fly alive at the end keeps every bin.

## Reading it

- A **bright band** shortly before the edge is the hyperactivity of starving flies before death.
- **Vertical stripes** shared by every fly are the day: light, temperature or a disturbance in the room.
- A fly whose row goes **dark long before** its edge may have died earlier than the rule found; check it in the [tube traces](help:plot-tube-traces).

## Where it appears

- File: `analysis/<focus>/plots/activity_raster_<focus>.png` (150 dpi).
- The experiment report's **Activity** section.

## When it is not drawn

Only a DAM recording is offered it. It is missing only when unticked (**Left Out**).

## See also

- [Activity (DAM recordings)](help:analysis-activity)
- [Activity over time](help:plot-activity-over-time)
