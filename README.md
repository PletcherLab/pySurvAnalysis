# pySurvAnalysis

Survival and demography analysis for lifespan experiments — a headless
pipeline plus a PyQt6 desktop UI, for DLife census workbooks, CSV/TSV
cohorts and DAM activity-monitor recordings.

Structurally a sibling of [PyTrackingAnalysis](../PyTrackingAnalysis): the same
Batch → Project → Experiment layout, the same tile-strip Hub, the same
two-level scripting and publication-figure system. One deliberate difference
runs through everything: **a Project here never pools its members.**

## The three levels

```
Batch/                          a folder of Projects (structural; batch.yaml optional)
└── Project/                    project.yaml — defaults, scripts
    ├── plot_specs.yaml         the Project's Plot Specs and Styles
    ├── rep_a/                  a Member Experiment — one data file
    │   ├── survival_config.yaml    input, censoring, exclusions, its Focuses — and its About
    │   ├── data/                   the workbook or CSV
    │   ├── analysis/
    │   │   ├── Crowding20v40/      one directory per Focus, every file named for it
    │   │   └── DilpOnly/           (…/run_summary_DilpOnly.json, plots/kaplan_meier_DilpOnly.png, …)
    │   ├── qc/                     remove_chambers.csv
    │   └── figures/<focus>/        vector Publication Figures
    └── rep_b/
```

### Data that stays where it is

A member can read a workbook that lives outside the Project, such as a
recording in a locked folder that several studies share. Its config names the
file with `data_file:`, relative to the member folder and with forward
slashes:

```yaml
data_file: ../../../../../runs/lifespan/2026/R-20261020-asmith-01/data/R-20261020-asmith-01.xlsx
```

The member folder and everything the analysis writes stay in the Project.
The workbook is only read, and nothing is ever written beside it. The Hub's
**Reference data file…** writes such a member for you. A member whose folder
also holds a data file of its own is a conflict, and the app refuses to guess.
Two members of one Project that read the same file are one member: the second
is reported as a duplicate. An absolute path works, but Validate YAMLs warns
about it. Without an outside `data_file:`, nothing changes
([ADR-0013](docs/adr/0013-a-member-may-reference-its-data-file.md)).

### DAM activity monitors

A member can read a TriKinetics DAM recording instead of a workbook: its
`Monitor<N>.txt` files in `data/`, with `input.format: dam`. Each fly is
found dead at the last reading at which it was still moving, by DAMSurvival's
R rule (`input.death_detection`: `window_hours: 6`, `threshold: 3`). Which fly
is in which tube is the recording's own `data/dam_design.csv` (`DAM`,
`Channel`, then one column per factor), which `pysurv-config`'s Design tab
types for you. Every fly has a level of every factor (`none` where one does
not apply); a tube with no fly is marked empty and needs none. A DAM starvation assay is a **Starvation** experiment, analysed
in hours ([ADR-0016](docs/adr/0016-dam-recordings-are-an-input.md)). A
Project of DAM recordings says so once: **Data: DAM monitor files** in the
Project dialog writes `input.format: dam` into its defaults, and every member
follows.

A DAM recording's movement is analysed too
([ADR-0017](docs/adr/0017-a-dam-recordings-activity-is-measured-while-alive.md)):
the **Activity** analysis gives each fly's counts per hour while alive in each
window of `input.activity.windows_hours` (default `[[0, 24]]`) and compares the
treatments, with an activity raster, activity over time, activity by treatment
and every tube's movement trace with its death marked. The Chamber QC viewer
shows a DAM recording as those traces, and a click excludes a tube. Sleep is
not analysed.

### Worm plate workbooks

A member can read the lab's *C. elegans* lifespan template, recognised by its
sheets whatever its name: **About** (Experiment Name, Notes, Start Date and
Start Time, which is Day 0), **Design** (`Plate`, then one column per factor,
and optionally `Worms`, each plate's starting count) and **Data** (`Date`,
`Time`, `Plate`, `Dead`, `OtherDead`, `Censored`, one row per plate per
census). Ages are counted from Day 0. OtherDead worms count as deaths, or are
censored at their census with `input.other_deaths: censored` (the QC panel's
**Other deaths** for one experiment, the Project dialog's for a Project). A
cell pySurv cannot read, such as a Start Date of `11/302026`, stops the
experiment and names the fix; nothing is guessed. **Data: Worm plate
workbook** in the Project dialog writes `input.format: worm` into its defaults
([ADR-0018](docs/adr/0018-worm-plate-workbooks-are-an-input.md)).

### Describing a recording

A recording's folder can say what the recording is, in the person's own words,
in an optional `about:` section of its `survival_config.yaml`: a title, why it
was run, who ran it, the flies and their genotype, the protocol, and what each
level of each factor means. Opened from the Lab Hub, the **Genotype** box offers
the lab's list of genotypes; otherwise you type the name. `pysurv-config` edits it for one folder, even one that holds
only a DLife workbook and no config yet, and shows the workbook's design
beside it. It writes `about:` and nothing else:

```bash
uv run pysurv-config path/to/recording
```

No analysis reads the section. No number, Focus or "re-run needed" verdict
depends on it, and none of it goes on a report or to an AI provider. A
Project's defaults never carry one, and nothing is inherited. A catalogue that
files the recording may rewrite the section, so every writer in the app writes
back the About the file holds at save time. In the Hub, right-click a member
for **Edit About…**
([ADR-0014](docs/adr/0014-about-describes-the-recording.md)).

Factors are never declared: they are **discovered** from the data file (the
Design sheet's columns after `StartTime`, or a CSV's factor columns), with each
factor's levels in the order they first appear. What a config declares instead
is one or more **Focuses** — named slices of those factors and levels. One data
file often holds several experiments whose lines must be analysed separately;
each is a Focus, analysed on its own, with its own results and its own report
section.

Nothing is pooled — not across Focuses, and not across a Project's members,
which address one question in different ways. The Project Report binds one
section per Focus behind a **Focus Inventory**, plus a divergence note when
members' data-source settings (censoring, exclusion group, time unit) differ.
An Experiment Directory also works perfectly well on its own, with no Project
above it.

The one statistic across members is optional and off by default. Ticking
**Treat each experiment as a factor** in **Project design…**
(`experiment_factor: true` in `project.yaml`) turns on **Test across
experiments**: for each Focus two or more members share, a log-rank test
stratified by experiment and a Cox model with the experiment as strata, so
each lifespan keeps its own baseline and no curve is pooled. It writes into
the Project's `analysis/` folder, and the Project Report gains an *Across
experiments* section ([ADR-0001](docs/adr/0001-projects-never-pool.md), as
amended 2026-12-11).

See [CONTEXT.md](CONTEXT.md) for the glossary and [docs/adr/](docs/adr/) for the
decisions that shaped this — [ADR-0011](docs/adr/0011-focus-replaces-experiment-type-as-the-design-unit.md)
for Focuses.

## Install

In the lab, the Lab Hub builds and starts pySurv from its card. The full setup
of a computer is in the Lab Hub's user guide, chapter 2, "Setting up a
computer" (`PletcherLabHub/docs/user-guide/2-running-the-lab-hub.md`). In short:

- Install **git** and **[uv](https://docs.astral.sh/uv/)**, and have a GitHub
  account with access to the lab's private repositories (the Lab Hub,
  pyLabKit, pyEggs, pyConEx and LabData are private).
- Clone this repository into a **Software Folder** beside **pyLabKit**, the
  library the analysis apps share. Its folder must be named exactly `pyLabKit`:
  `pyproject.toml` finds it at `../pyLabKit`.
- Keep the Software Folder out of any online, synced folder (OneDrive, iCloud
  Drive, including a Mac's synced Desktop and Documents, Dropbox, Google Drive):
  syncing makes building and running the apps slow, and can lock or half-sync
  files. Use `C:\LabSoftware` on Windows, and `~/LabSoftware` on a Mac.

The same commands work in PowerShell on Windows and in Terminal on a Mac or
Linux:

```bash
cd C:\LabSoftware        # on a Mac or Linux: cd ~/LabSoftware
git clone -b alpha_trial https://github.com/spletcher1/pyLabKit.git
git clone -b alpha_trial https://github.com/spletcher1/pySurvAnalysis.git
cd pySurvAnalysis
uv sync
uv run pysurv            # the Hub
```

On Windows and a Mac:

- **Close a file in Excel before pySurv writes it.** Windows will not let it
  write a results table or `qc/remove_chambers.csv` that Excel has open. A run
  that finds one open stops before writing anything and names the file, and a
  task that fails says why on its `✘` line in the log.
- **Names must work everywhere.** A new member, Project folder or Focus may not
  be given a name Windows cannot make: one holding `< > : " / \ | ? *`, ending
  in a dot or a space, or a device name such as `Con` or `Nul`. Two Focuses
  whose names differ only in capitals are refused too: Windows and a Mac would
  give them one results folder. A folder already on disk is taken as it is.
- **Result tables open in Excel as written.** The CSV tables a run writes are
  UTF-8 with a Byte Order Mark, so Excel shows `25°C` and `χ²` correctly, and
  every text file pySurv writes ends its lines the same way on every computer.

## Use

```bash
# The Hub (default)
uv run python main.py [path]

# Analyse one experiment: every Focus of an Experiment Directory (or just the
# ones named), or a bare data file under Unfiltered
uv run python main.py run path/to/rep_a
uv run python main.py run path/to/rep_a --focus Crowding20v40
uv run python main.py run cohort.csv --format long

# Run a Project Script, then the same across a whole Batch
uv run python main.py project path/to/Project --script "Report pipeline"
uv run python main.py batch   path/to/Batch

# Turn a pre-overhaul folder into an Experiment Directory (nothing is deleted)
uv run python main.py upgrade path/to/old_folder --dry-run

# The other apps
uv run python main.py qc    path/to/rep_a
uv run python main.py plots path/to/rep_a
uv run pysurv-config        path/to/recording   # its About
```

## Focuses

A Focus names, per factor, the levels it keeps, in **display order** (legends,
facets, plot cells), plus an optional **Reference Level** — the Cox baseline,
which defaults to the first level listed and can differ from display order:

```yaml
experiment_type: standard_lifespan
input:
  format: excel
exclusions:
  group: default
focuses:
  Crowding20v40:
    factors:
      Sex:     [Female, Male]
      Density: ["20x", "40x"]
    reference:
      Density: "40x"             # show 20x first, baseline on the 40x control
    display_names: {Female/20x: "F, 20x"}
    colours: {Female/20x: "#b2182b"}
  DilpOnly:
    factors:
      Genotype: [wCS, mDilp235bx]
      Sex:      [Female]         # one level: a filter, not a label
```

A factor named with two or more levels **varies** and labels the treatments; one
named with a single level is a **filter**; a discovered factor the Focus does not
name is **pooled over** — and every report says which. A Focus is the
rectangular product of its levels, so a cell the data never held (an unbalanced
design) is simply absent.

* **No `focuses:` block** means one Focus, `Unfiltered` — every factor at every
  level — written into the file on first use so you can see and rename it.
* **Author them in the Hub**: the Experiment panel's Focus selector picks the
  Active Focus that Analyze, Plots and AI act on, and New…/Edit… open the Focus
  window (live N, treatments and shape; Import from DefinedPlots; Copy Focuses
  from another member). Hand-editing the YAML works too.
* **The Focus decides what is offered.** Each analysis declares what it needs:

  | Needs | Offered when the Focus… | Computed when the data… | Analyses |
  |---|---|---|---|
  | nothing | always | always | KM, Nelson-Aalen, hazard, mortality, distribution, at-risk, parametric fits |
  | a comparison | implies ≥2 treatments | populates ≥2 treatments | log-rank (pairwise, omnibus), Gehan-Wilcoxon, hazard-ratio forest, log-log PH check |
  | a factorial figure | varies ≥2 factors | populates ≥2 treatments | faceted KM (the headline), lifespan interaction plot |
  | a factorial model | varies ≥2 factors | crosses every pair of them fully | Cox and RMST factorial models (main effects + pairwise interactions) |

  Something not offered has no Hub button, no figure and no report section — a
  one-factor Focus is never asked about interactions. Something offered but not
  computable (two varying factors with an empty cell) is greyed in the Hub with
  the reason and recorded as **Not Applicable** in the log, the Run Summary and
  the report — never silently.
* **Results stay honest.** A Focus naming levels the file no longer has, or
  whose cells the Exclusion Group empties, is **Blocked** — named in the Batch
  preflight, skipped, while the member's other Focuses run. Results produced
  under a since-changed Focus definition or Exclusion Group are **Out of Date**
  and are not shown in reports. A Focus renamed in the Focus window takes its
  results with it.

There are two **Experiment Types**, Standard Lifespan and Starvation (a
Standard Lifespan analysed in hours), and a type describes the data source
(input shape, time unit, censoring default, report sections) — not the
design. Configs written before Focuses keep working: a `factors:` block becomes
a Focus named `Interaction`, verbatim, so every Reference Level survives.

## Scripting

Two levels, one visual editor, separate registries.

* **Experiment Scripts** live in `survival_config.yaml` `scripts:` (or centrally
  in the Project's `experiment_scripts:`). A `run_in_focuses` step repeats the
  rest of the script once per Focus (or just those its `only:` names); without
  one, a script runs under the Hub's Active Focus, or under every Focus when
  run unattended. A step naming an action that does not exist is a hard error
  — the script refuses to start — while a real step the Focus Shape does not
  admit is Not Applicable: recorded, and the run goes on.
* **Project Scripts** live in `project.yaml` `scripts:`. The only bridge
  downward is `run_in_experiments`, which runs a named Experiment Script in
  every member.
* A **Batch Run** executes one designated Project Script in every Project,
  continue-on-error.

## Publication figures

The Plot Editor (`main.py plots <experiment>`) renders survivorship figures
with plotnine from a **Plot Spec** + **Plot Style**, and exports SVG/PDF with
editable text. Specs (axis labels, limits, reference line) and Styles live in
the Project's `plot_specs.yaml`, so every member's figures match. Curve order,
display names and per-curve colours belong to the **Focus**; a Spec may only
narrow a figure to some of its Focus's treatments, never reorder them. The
number-at-risk counts are drawn inside the plot as an **At-Risk Band**, keeping
each figure a single grammar object.

## Reports

One backend-agnostic block model, two renderers: `<name>_report_<focus>.pdf`
via reportlab and `report_<focus>.md` via the markdown backend, so the two can
never disagree. Every report names its Focus and describes the slice. An opt-in
AI narrative adds a paragraph per Focus plus a labelled, explicitly qualitative
across-Focuses paragraph — it summarizes the saved numbers and never computes
its own.

## Stuck?

Ask Claude. Press **Chat with Claude…** at the top of the Lab Hub and tell
Claude what you were doing and the message you saw, word for word. Claude
reads the lab's help and guides, explains what the message means and what to
do next, and does the work with you, asking for your folder when the work
needs one. It asks before it saves anything, and it never changes anything
already filed or writes in the Lab Data Store. A Chat needs Claude Code on the
computer, signed in to your own Claude account (see the Lab Hub's help, Chat
with Claude). If it does not help, ask the person who looks after the lab's
software. The in-app manual (**F1**) has a Troubleshooting page listing every
message.

## Tests

```bash
uv run pytest
```

The suite covers the structural layer — discovery, defaults resolution, type
validation, script registries, spec resolution, exclusion stamping, report
block assembly, and UI state. It deliberately does not re-test lifelines' math.
