# A DAM recording's activity is measured while each fly is alive

Extends [ADR-0016](0016-dam-recordings-are-an-input.md), whose Consequences
left DAMSurvival's activity analyses without a counterpart. Built at Scott's
request on 2026-12-19 ("implement the per-tube traces and activity metrics.
Include the raster plots."). The rules below are this ADR's choices, made
without a real recording on hand; where they differ from DAMSurvival they say
so, so that a comparison with its R output knows what to expect.

## Context

A DAM recording holds more than death times: every reading counts each fly's
movement. DAMSurvival used that in three ways:

- `GetHoursActivity` (`DAMFunctions.R`, d2fa240) summed each tube's counts
  over the first `hours` hours of its monitor's recording, dropped tubes whose
  sum was 0, and compared treatments by a one-way ANOVA.
- `MakeRasterPlots` (`RasterFunctions.R`, cfb0161) drew each treatment's flies as rows
  of 30-minute bins coloured by counts, viridis, capped at the 99th percentile
  of all counts. The Python port (c4d5e13: `plotting/raster_plots.py`,
  `plotting/activity_plots.py`, `models/chamber.py`) kept the raster and added
  activity in hourly bins; its `analysis/activity.py` is not in git.
- The port drew each tube's movement with its death marked.

R's sum counts a fly's readings after it died, which are zeros, so a fly that
died at hour 6 of a 24-hour window reads as a quarter as active as one alive
throughout, even if it moved as much while alive. And a fly that never moved
in the window, but lived, was dropped.

## Decision

- **Activity is an analysis of a DAM recording, gated by a Requirement.**
  The Requirement `activity` (`needs_activity`) is relevant only when the data
  holds each individual's movement, that is a DAM recording; it is computable
  when one treatment holds flies. The Activity analysis and its four figures
  declare it. For a workbook or a CSV they are not offered and not listed as
  not offered: no Focus of that data could have them. The Hub knows a DAM
  member before a run by its data location being a folder.
- **The measure is counts per hour while alive** (confirmed by Scott on
  2026-12-19: "pysurv should only measure activity on live flies"), in each
  window of
  `input.activity.windows_hours` (default `[[0, 24]]`), hours from the start
  of the fly's monitor's recording. A reading at time *t* counts when
  `start < t ≤ min(end, alive_until)`, where `alive_until` is the death time,
  or the last reading for a censored fly. The rate is those counts over the
  hours the fly was alive in the window. A fly dead before the window starts
  is not in it. A fly alive but motionless has rate 0 and stays in.
  `activity_per_fly` keeps `counts` and `hours_alive` beside the rate, so R's
  measure (counts in the window, regardless of death) can be rebuilt from it.
- **Treatments are compared per window** by a one-way ANOVA (as R did), a
  Kruskal-Wallis test (activity counts are rarely normal), and pairwise Welch
  t-tests with a Bonferroni adjustment within the window, named as pySurv's
  other pairwise tables (`p_bonferroni`, `significant_0.05`). A p is left
  blank where the test cannot be computed.
- **Activity over time** averages each treatment's counts per hour in bins of
  `input.activity.bin_minutes` (default 60), counting only flies alive through
  the whole bin, so a death inside a bin does not read as a fall in activity.
  The figure draws a treatment's line only while three or more of its flies
  count; the CSV keeps every bin with its n.
- **The raster is R's,** in bins of `input.activity.raster_bin_minutes`
  (default 30): one row per fly, longest-lived at the bottom, viridis capped
  at the 99th percentile of the counts drawn. Bins from a fly's death on are
  blank, not 0, so the end of each row marks its death.
- **Tube movement traces** draw every tube's readings with the death (red) or
  last reading of a censored fly (green) marked. They are a figure in
  `plots/` and the Chamber QC viewer's view of a DAM recording, where a click
  excludes a tube. They are not in the report: a recording has too many tubes
  to read at that size.
- **Settings live in `input.activity`** (`windows_hours`, `bin_minutes`,
  `raster_bin_minutes`), in hours and minutes whatever `global.time_unit`
  says, because they are about the recording's clock, not the ages analysed.
  A value that cannot be used keeps its default, and Validate YAMLs names it.
  They are recorded in the Run Summary (`activity`, with each window's tests
  in `activity_tests`), and a change marks results Out of Date, as does a
  summary of a DAM recording saved before activity was measured.
- **The report's Activity section** follows Survival comparisons, in the
  experiment report and the Project Report alike; the Project Report reads it
  from the saved `activity_*` statistics.

## Considered alternatives

- **R's measure, the window's sum regardless of death.** Rejected as the
  headline: it mixes how long a fly lived into how much it moved, which the
  survival analysis already answers. Recoverable from `activity_per_fly`.
- **Dropping flies with no counts in the window** (R's `remove.zeros`).
  Rejected: a living fly that did not move is the least active fly, not a
  missing one. A tube with no fly is marked empty in the design (ADR-0016).
- **Counting a bin's readings from every fly alive at its start** for
  Activity over time. Rejected: the flies dying in that bin pull its mean
  down, and a starvation assay's late bins would show deaths, not activity.
- **Traces in the report.** Rejected: 64 or more small panels per Focus.

## Consequences

- A DAM Focus gets the Activity analysis and four figures; nothing changes
  for workbooks or CSVs, whose plot and analysis sets are as before.
- New outputs: `data_output/activity_per_fly_<focus>.csv`,
  `activity_over_time_<focus>.csv`; `statistics/activity_summary_<focus>.csv`,
  `activity_tests_<focus>.csv`, `activity_pairwise_<focus>.csv`; `plots/`
  `activity_raster_`, `activity_over_time_`, `activity_by_treatment_`,
  `tube_traces_<focus>.png`.
- DAM results saved before this change read Out of Date until re-run.
- Nothing changes in `dam_design.csv` or the monitor files, so LabData's
  contract is untouched. LabData does not read `input:`.
- Run on the lab's first real recording (2026-12-19: six monitors, readings
  every 30 seconds, 150 flies in three treatments), the tables and figures
  came out as intended: the day/night rhythm is plain in the raster and over
  time. Its deaths are not yet compared with DAMSurvival's R output. Expect
  activity to differ from R's for flies that died inside a window, and the
  tests to differ where R dropped zero tubes.
