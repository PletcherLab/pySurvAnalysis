# Tube movement traces

The tube traces show **each fly's movement counts at every reading**, one small panel per tube, with its death marked. They are how a death time is checked by eye: the rule finds the death ([DAM activity monitor recordings](help:dam-recordings)), and the trace shows whether it found the right moment. DAMSurvival's R code drew the same traces, one file per tube. Offered only for a DAM recording.

## In the app

- **Plots panel:** the **Tube movement traces** checkbox (plot id `tube_traces`).
- **The Chamber QC viewer** shows the same traces, a tab per treatment, and there a click on a tube excludes it. See [The Chamber QC viewer](help:qc-viewer).

## What is drawn

- **A panel per fly** of the Focus, eight to a row, grouped by treatment in the Focus's order and in tube order within it. Each panel's title is the tube (`M2-05`) and its treatment, in the treatment's colour.
- **The trace:** the fly's movement counts at each reading against hours from the start of the recording.
- **The end:** a **red** line and dot where the fly died; a **green** one at the last reading for a fly still alive then (censored).
- The flies never alive are not drawn here, since no run analyses them; the QC viewer shows them in a tab of their own.

## Reading it

- The red line should sit where the trace falls silent for good. A trace that carries on well after it, with bursts of movement, may be a fly the rule called dead too early: try a longer `input.death_detection.window_hours`, or exclude the tube.
- A trace that is silent long before its red line may be a fly that stopped moving but was knocked or twitched later.

## Where it appears

- File: `analysis/<focus>/plots/tube_traces_<focus>.png` (150 dpi). It grows with the number of flies.
- **Not in the report**: a panel per fly is too many for a page. The report's Activity section names the file.

## See also

- [The Chamber QC viewer](help:qc-viewer)
- [Activity raster](help:plot-activity-raster)
- [DAM activity monitor recordings](help:dam-recordings)
