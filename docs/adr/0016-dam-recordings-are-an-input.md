# A DAM recording is an input, and its design is a file of the recording

Amends [ADR-0011](0011-focus-replaces-experiment-type-as-the-design-unit.md)
on where a design comes from, and extends
[ADR-0013](0013-a-member-may-reference-its-data-file.md) from a data file to
a folder. Decided with Scott on 2026-12-18.

## Context

The lab times starvation with TriKinetics DAM activity monitors as well as
DLife: one fly per tube, 32 tubes per monitor, and a fly is dead when it
stops moving. Each monitor writes its own `Monitor<N>.txt`. Until now these
were analysed by R code, and a later Python port, in DAMSurvival, outside the
Lab Apps. That code read a separate design (`ExpDesign.csv`: DAM, Channel,
then the factors), found each fly's death with a rolling window
(`GetSingleDeathTime`), and drew one Kaplan–Meier figure with one log-rank
test. pySurv already does everything after the death times, and more.

Scott: activity and sleep experiments may read the same files, "so it should
be a data type". LabData is to file DAM recordings as a type of their own
(the Lab Hub's `docs/requests/labdata.md`, Part 18). LabData keeps only the
`about:` section of an app's config when it files a run: a design kept in
pySurv's config would not survive filing.

## Decision

- **A DAM recording is an input, not an Experiment Type.** It is a folder
  holding `Monitor<N>.txt` files and their design file. `input.format: dam`
  names it, and `auto` recognises one by its files. A DAM recording can be a
  **Starvation** (the usual case) or a **Standard Lifespan**. The type still
  means the time scale and the words.
- **The design is a file of the recording:** `dam_design.csv` beside the
  monitor files, with columns `DAM`, `Channel`, then one per factor, and one
  row per tube that holds a fly. Every fly has a level of every factor: where
  a factor does not apply, a level such as `none` says so, and a row with some
  factors blank is refused (decided 2026-12-19, so that every value is a
  declared level, as LabData's unit map needs, and no treatment label has a
  hole in it). A tube with no fly is empty: no row, or a row with every
  factor blank or `Empty` (decided with Scott 2026-12-19, on the lab's first
  real recording, whose `ExpDesign.csv` marks 42 tubes `Empty`: in any
  capitals it is the lab's mark for no fly, never a level, and beside a
  real level it is refused); pySurv writes no row for it and no blank cell.
  The Design tab also imports a design from a CSV or an Excel workbook of
  the same shape. The lab's older `ExpDesign.csv`, of the same
  shape, is read when there is no `dam_design.csv`. Like a workbook's Design
  sheet, it is discovered and never declared in the config, so ADR-0011's
  rule holds: the design comes with the data. What changes is that pySurv
  writes it: the About Editor's **Design** tab types the factors, their
  levels and each monitor's tubes, and **Save** writes the file.
- **The folder is the data location.** A `data/` (or a member root) holding
  `Monitor<N>.txt` files is one candidate, read as one experiment. Files
  beside the monitors, such as the design CSV, are not candidates.
  `data_file:` may name such a folder, in the member or outside it, as it
  names a file. `dam_design.csv` is never a data file by itself.
- **Death is found by the R code's rule, ported exactly.** A reading is busy
  when more than `threshold` readings in a `window_hours` window centred on
  it record movement. The window is centred as `zoo::rollapply` centres it
  and is cut short at the ends.
  - A tube never busy at a reading with movement was never alive. It is left
    out, with a warning.
  - A tube busy at the last reading is censored there.
  - Otherwise the fly died at its last busy reading with movement.

  `input.death_detection` holds the settings (`window_hours: 6`,
  `threshold: 3`). They are recorded in the Run Summary, and a change marks
  results Out of Date.
- **The experiment is the last unbroken run of status-1 readings that
  records any movement.** That is the R code's rule, plus the Python port's
  refinement that a restart with no flies in it is passed over.
- **Ages are hours from each monitor's first reading,** converted into
  `global.time_unit` as a workbook's are.
- **A tube is a chamber of one fly,** named `M<monitor>-<channel>` (`M2-05`),
  however it is typed in `remove_chambers.csv`. The per-chamber size
  criterion (`min_n_per_chamber`) is off for a DAM recording.

## Considered alternatives

- **The design in `survival_config.yaml`,** as pyFLIC keeps its chamber map
  in `flic_config.yaml`. Rejected: LabData drops everything but `about:` when
  it files a run, and an activity or sleep app reading the same recording
  would need pySurv's config to know its design.
- **A "DAM Starvation" Experiment Type.** Rejected: a DAM lifespan would need
  a second type, and the type would mean two things.
- **DAMSurvival's trimming of the all-zero readings at the end** (its Python
  port, not its R code). Not adopted: it moves the end of the recording to
  half an hour after the monitor's last movement, which can censor the last
  fly to die. Left out unless it proves needed.
- **DAMSurvival's automatic removal of flies living more than 3× their
  group's mean.** Not adopted: it changes N on every run with nobody
  deciding. A fly to remove goes in an Exclusion Group.

## Consequences

- Everything after the death times is pySurv's as before: Focuses, every
  analysis and figure, reports, Projects and Batch runs.
- DAMSurvival's activity analyses (counts per hour in windows, rasters,
  per-tube traces) have no counterpart yet. (Since
  [ADR-0017](0017-a-dam-recordings-activity-is-measured-while-alive.md) they
  do, and the QC viewer shows each tube's trace.) The QC viewer draws per-chamber
  survival curves, which for a fly per tube are single steps; showing each
  tube's movement with its death marked is the next step.
- A Project's "copy a folder in" still asks for a workbook; a DAM member is
  made by initialising its folder or by `data_file:`.
- **Amended 2026-12-19 (Scott: "a dlife/dam choice on a new project creation
  is needed"):** a Project states what its members' data is. The Project
  dialog's **Data:** offers *DLife workbook* and *DAM monitor files*; DAM is
  written as the Project Default `input: {format: dam}`, so a member that
  states no format of its own reads its `data/` as a DAM recording, and one
  with no monitor files yet is told so rather than asked for a workbook. DLife
  writes nothing, as every Project before the choice wrote nothing, so an
  existing Project saved without touching it is unchanged. The choice is
  separate from the Experiment Type (a DAM recording is a lifespan or a
  starvation assay alike) and, unlike the type, a default and not an
  authority: a member may state its own format. Validate YAMLs names a DAM
  Project's member whose data is not monitor files. Kept in the defaults
  rather than a new top-level key, because `input.format` is already what
  every reader of a member consults, and a second key saying the same thing
  could disagree with it.
- **A mixed analysis is a DLife Project** (Scott, 2026-12-19: "yes, allow
  mixing DLife and DAM runs"; LabData writes `input: {format: dam}` in every
  DAM member). So **Initialize existing directory…** proposes DAM only when
  every member holding data is a DAM recording (and Worm only when every one
  is a worm plate workbook, ADR-0018), following each member's `data_file:`;
  a mix proposes DLife. It first proposed whatever the first member by name
  held, which made a mixed analysis whose earliest run was DAM a DAM Project
  refusing all its workbooks (found by the Lab Hub on 2026-12-19).
- LabData cannot file a DAM run until it has the format (Part 18). It never
  reads `input:`; it reads the monitor files and `dam_design.csv`.
- No real DAM recording exists here yet (2026-12-18: the lab has no sample
  file on hand). The reader and the rule are built on made-up monitor files,
  written from DAMSurvival's reader and R code, and the rule is pinned with
  hand-worked windows. Before anyone trusts a result, read a real recording
  and compare its deaths with DAMSurvival's R output. LabData likewise
  designs Part 18 but writes no DAM reader until a real file exists.
