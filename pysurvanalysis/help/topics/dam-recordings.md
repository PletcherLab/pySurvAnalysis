# DAM activity monitor recordings

pySurv reads a **DAM recording**: the files TriKinetics' DAM activity monitors write, one fly per tube, 32 tubes per monitor. A fly is dead when it stops moving, so pySurv finds each fly's death from its movement counts. It then analyses the flies like any other cohort: Focuses, every analysis and figure, reports, Projects and Batch runs. Starvation assays are the usual case, analysed in hours with the [Starvation](help:experiment-types) Experiment Type.

## The files

A DAM recording is a folder, usually the experiment's `data/`, holding:

| File | What it is |
|---|---|
| `Monitor<N>.txt` | One per monitor, as DAMSystem writes it; `N` is the monitor's number. Tab-separated, 42 columns: the reading's index, date, time, status, five unused columns, light, then the movement counts of tubes 1 to 32. |
| `dam_design.csv` | The design: which flies are in which tube. Columns `DAM` (the monitor's number) and `Channel` (the tube, 1 to 32), then one column per factor. One row per tube that holds a fly, with a level of every factor. |

```
DAM,Channel,Sex,Genotype
2,1,m,fic
2,2,m,fic
2,11,m,nsyb
16,1,f,fic
```

- Every tube that holds a fly has a level of **every** factor. Where a factor does not apply to a fly, give it a level that says so, such as `none`, and say what that level means in the About. A row with some factors blank and others filled is refused, naming the row, the tube and the factors.
- A tube with no fly is **empty** and needs no level: leave it out of the design, or give it a row with every factor blank or `Empty` (in any capitals), as the lab's `ExpDesign.csv` files write it. `Empty` is never a level, and a row that reads `Empty` for one factor and gives a level of another is refused. An empty tube is not read.
- The levels of each factor are listed in the order the rows first give them, as a workbook's Design sheet lists them. Put the control first if it should be the Reference Level.
- A design file called `ExpDesign.csv`, the lab's older name for the same shape, is read when there is no `dam_design.csv`. `Monitor` is read as `DAM`, and column names ignore case.
- Other files beside the monitors (notes, a spreadsheet) are not data files. A folder holding `Monitor<N>.txt` files is read as one recording, whatever else is in it.
- `data_file:` in `survival_config.yaml` may name a DAM recording's folder kept elsewhere, as it names a workbook. See [survival_config.yaml reference](help:config-experiment).

The design belongs to the recording, not to pySurv's config, so any app that reads the same monitor files reads the same design, and the lab's catalogue keeps it with the recording.

## A Project of DAM recordings

In **Create project…** (or **Initialize existing directory…**, or **Project design…** for a Project you have), choose **Data: DAM monitor files**. It is written as `input: {format: dam}` in the Project Defaults, so each new member reads its `data/` folder as a DAM recording without saying so itself, and a member with no files yet is told what is missing: `No DAM monitor files (Monitor<N>.txt) in <member>'s data/ folder yet.` Copy each recording's `Monitor<N>.txt` files into its member's `data/`, then make the design below. The Experiment Type is chosen apart from it: Starvation for a starvation assay, Standard Lifespan for a lifespan. See [Creating and opening a Project](help:project-create).

**Initialize existing directory…** proposes **DAM monitor files** only when every member that holds data holds DAM monitor files (following each member's `data_file:`), and **DLife workbook** for any mix. One analysis may hold DLife workbooks and DAM recordings together: that is a DLife Project, whose DAM members each state `input: {format: dam}` in their own config, as the lab's catalogue writes them. A DAM Project, the other way round, refuses a member that reads a workbook, and **Validate YAMLs** names it.

## Making the design

Open the folder in the About Editor (`pysurv-config`, or **Edit About…** in the Hub). For a DAM recording, its **Design** tab is where the design is typed, or imported:

- **Import design…** reads a design from a file laid out the same way — `DAM`, `Channel`, then one column per factor, one row per tube — such as the lab's `ExpDesign.csv`, or an Excel workbook (`.xlsx`, `.xlsm`; the first sheet with a `DAM` and a `Channel` column). It replaces what the tab shows; tubes marked `Empty` stay empty, and a whole number typed in Excel reads as written (`20`, not `20.0`). Rename levels in the factors table if they need it (`SI` to `1x`, say), then **Save**. A file that is not a design is said, and nothing changes. An old binary `.xls` cannot be read: save it as `.xlsx` first.

To type it:

1. **Factors and levels:** **Add factor**, then type its name and its levels, separated by commas, in the order they should be listed. Changing a level's name renames it in every tube that holds it. **Remove factor** takes the selected factor away, and its level from every tube.
2. **Tubes:** choose a **Monitor:**, set **Tubes** *from* and *to*, choose each factor's level beside them, and press **Assign**. **Empty** marks those tubes empty: no fly, so no levels. Each tube's levels can also be changed in its own row, where `—` is a level not chosen yet. The last column, *Tube holds*, says what each tube holds: *no fly (empty)*, *a fly*, or a fly that still needs a level (*a fly: choose Diet*). **Save** refuses a design while any fly still needs one.
3. **Save** writes `dam_design.csv` beside the monitor files, and the `about:` section if you changed it.

The About tab's factor rows follow the design as you type it. A design file that cannot be read is said on the tab and is never overwritten. Fix it by hand, or delete it to type the design again.

## How a death is found

The rule is the lab's R code's (`GetSingleDeathTime`), unchanged:

1. A reading is **busy** when more than `threshold` readings in a window of `window_hours`, centred on it, record movement. Near the start or the end of the recording, the window is cut short.
2. A tube with no busy reading that records movement was **never alive**. It is not analysed, and the run's Data quality section names it. An empty tube belongs out of the design, or marked `Empty`. A fly that escaped or was dead at the start belongs in an [Exclusion Group](help:exclusions).
3. A tube still busy at the last reading is **censored** at that reading.
4. Otherwise the fly **died** at its last busy reading that records movement. A lone twitch long after it stopped is not life.

With one-minute readings and the defaults, a fly is alive while it moves in more than 3 of any 360 minutes around a moment.

```yaml
input:
  format: dam
  death_detection:
    window_hours: 6      # the window, in hours (default 6)
    threshold: 3         # more than this many readings with movement is alive (default 3)
```

Both settings are optional. A run records them in its Run Summary, and changing either makes the results [Out of Date](help:focus-status).

## Times and the experiment

- Each fly's age is hours from its monitor's first reading of the experiment, converted into `global.time_unit` (hours for Starvation, days for a Standard Lifespan). See [The global: section](help:config-global).
- DAMSystem may write several experiments into one monitor file. The experiment is the last unbroken run of readings with status 1 that records any movement: the readings before the monitor started (status 51), and a restart with no flies in it, are passed over.
- Dates are read as DAMSystem writes them (`17 Dec 25` or `17-Dec-25`), with English month names on any computer.

## Tubes as chambers

Each tube is a chamber of one fly, named `M<monitor>-<tube>`: `M2-05` is monitor 2, tube 5. Exclusion Groups name tubes that way, and `m2-5` typed by hand is read as `M2-05`. A chamber of one fly says nothing about chamber size, so `global.min_n_per_chamber` is not applied.

## Activity

A DAM recording also holds how much each fly moved, and pySurv measures that as well as its lifespan. The **Activity** analysis gives each fly's counts per hour while it was alive in each window of `input.activity.windows_hours` and compares the treatments; four figures go with it:

- [Activity raster](help:plot-activity-raster): each fly's activity over the recording, one row per fly.
- [Activity over time](help:plot-activity-over-time): each treatment's mean activity, bin by bin.
- [Activity by treatment](help:plot-activity-by-treatment): each window's counts per hour, treatment by treatment.
- [Tube movement traces](help:plot-tube-traces): every tube's readings with its death marked, the figure to check a death against.

See [Activity](help:analysis-activity) for what is measured and how. None of it is offered for a DLife workbook or a CSV, which hold no movement.

The Chamber QC viewer shows a DAM recording as these traces, one panel per tube, and a click excludes a tube (see [Chamber QC viewer](help:qc-viewer)).

**Not yet compared with DAMSurvival.** pySurv's DAM reading and activity measures were built from DAMSurvival's reader and R code, tested on made-up monitor files, and then run on one real recording (six monitors read every 30 seconds), which they read without trouble. Its deaths have not yet been compared with DAMSurvival's R output. Before you rely on the deaths and activity pySurv finds, compare a recording's results with the R output, and report any difference. Expect one: pySurv counts a fly's activity only while it was alive (see [Activity](help:analysis-activity)).

## See also

- [Input data formats](help:data-formats)
- [The input: section](help:config-input)
- [The about: section and pysurv-config](help:config-about)
- [Experiment Types](help:experiment-types)
