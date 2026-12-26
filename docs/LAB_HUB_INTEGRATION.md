# Lab Hub integration: what pySurv must keep working

**Who this is for:** anyone, person or AI agent, changing this repository. pySurv is one of
the lab's apps that the **Lab Hub** opens and talks to, and LabData records what pySurv
works on. Much of pySurv's development happens here, in its own repository, without the
Lab Hub's or LabData's code in view. This file says what other repositories rely on in
this one, so that a change here does not quietly break them.

**Status:** written 2026-11-28 by the Lab Hub's session, from the contract it summarises:
`../PletcherLabHub/docs/LAB_APP_STANDARD.md` (the Lab App Standard). Where this file and
the Standard disagree, the Standard is right. The Lab Hub's words (Lab App, App Manifest,
Window, Lookup, Job, Handover, Current Person, Lab Data Store, Wizard, Chat) are defined in
`../PletcherLabHub/CONTEXT.md`. Vita (BioAI_Initiative) is not covered yet.

## How the pieces fit

- **The Lab Hub** (`../PletcherLabHub`) is one PyQt6 window from which a lab member reaches
  every lab app. It never imports an app's code. It starts each app as a separate process,
  from the root of the app's clone, in the app's own uv environment (`.venv`). Everything
  it knows about an app comes from the app's **App Manifest**, `labapp.toml`, at the root of
  the app's repository, and from **Lookups**: commands named in the manifest that print
  JSON.
- **The Handover** is what the Lab Hub tells an app as it starts it. It goes as a
  command-line option first and an environment variable second:
  - the **Current Person**, a LabData handle such as `scott`, as `--person=HANDLE`, and in
    `LABHUB_PERSON` always;
  - a **folder** to work in, as a bare path for the analysis apps;
  - the **Lab Data Store**, LabData's managed root, as `--managed=FOLDER` for LabData, and
    in `LABHUB_STORE` always.
- **A Chat** is a person having Claude do the lab's work (the Lab Hub's ADR-0011). Claude
  reaches pySurv only through the Lab Hub, with the Lookups and **Jobs** pySurv's manifest
  publishes: `labhub lookup` and `labhub job` now, the Lab Connector (`labhub mcp`) later.
  A Job is work done with no window. Their `help` in the manifest is all Claude is told
  about them. Every command Claude runs in a Chat carries `LABHUB_CHAT=1`, set by the Lab
  Plugin or the Chat Panel; a Lookup or a Job inherits it, and a Window never does, since a
  Window is the person's (the Standard's "In a Chat: `LABHUB_CHAT`"). An analysis app need
  not read it.
- **The Lab Plugin** (`../PletcherLabHub/agent/lab-plugin/`) is what Claude Code loads for
  a Chat. Its Skills follow the Wizards' steps with the apps' Lookups and Jobs. Its guard
  refuses any call to pySurv's own commands, and names the Hub Command that does the same,
  worked out from `labapp.toml` alone. Beside it, `../PletcherLabHub/agent/lab-settings.json`
  denies each program `labapp.toml` starts, by its first word (by its module after
  `python -m`): a new program there must join that list, which the Lab Hub's
  `tests/test_lab_settings.py` checks against this repository.
- **The Wizards** are the Lab Hub's step-by-step pages, one card per analysis app: **File a
  new recording** (pySurv's is **File a finished survival experiment**), **Bring in a Project** and
  **Make an analysis**.
  - Each step tells the person what to press in which app's window, quoting the labels on
    screen.
  - Its shortcuts open an app's Window on a folder, for the person, through the manifest,
    or copy a path or a version to paste.
  - A Wizard never does the work itself: every save, file and seal happens in the app's
    own window.
- **LabData** (`../labdata_project`) holds the lab's records: runs, analyses, studies,
  people. It reads the files the analysis apps write (their configs, their `about:`
  sections, their Projects and results) when a person files a recording or a Project. It
  writes small member files into an analysis folder, which the analysis apps then read.
  Those files are the **data contract** between LabData and each analysis app.
- **The analysis apps** (pyFLIC, pyTrack, pySurv, pyEggs, pyConEx and pySeq) never
  import or call LabData. They reach it only through the Lab Hub's Hub Command: by asking
  for one of its Lookups (since 2026-12-11 pyLabKit asks for the lab's genotypes when an
  About opens, `genotype-terms`) or, for pySeq, by opening one of its Windows (`labhub
  window`). They must keep working for other labs, with no Lab Hub and no LabData: then
  the person types the genotype.

## The hard rules

Break one of these and a Lab Hub card, a Wizard step or LabData's filing stops working,
usually with no test failing in this repository.

1. **Keep `labapp.toml` true, and change it in the same commit as what it names.**
   - Every command it names must be installed by `uv sync` (`[project.scripts]` or
     `[project.gui-scripts]` in `pyproject.toml`).
   - Never rename or remove a Window or a Lookup the Lab Hub uses: they are listed in the
     section for this app below. Add new ones freely.
   - A placeholder (`{person}`, `{folder}`, `{store}`, or in format 2 a value the
     command declares) must stand inside a single argument with its option, as in
     `--person={person}`. The Lab Hub drops the whole argument when it has nothing to
     hand over.
   - **Format 2** (2026-12-02) adds what a Chat needs; the Standard's "Format 2: values,
     help and Jobs" gives it in full:
     - `help` on every Window, Lookup, Job and value: plain text that stands on its own,
       saying what it is for, what it needs and which rule it keeps. Claude reads only this;
     - each command's own values, under `[lookups.<name>.values.<value>]` or
       `[jobs.<name>.values.<value>]`, each with a `kind` (`folder`, `file`, `name`, `text`
       or `flag`), and `required` and `many` when they apply;
     - `stdin = "<value>"` for a value sent on standard input;
     - Jobs, under `[jobs.<name>]`, with `run`, and `commit` naming the argument that makes
       one write.
   - Move to `format = 2` only once Scott says the Lab Hub that reads it is on every
     computer. An older Lab Hub refuses the manifest, and pySurv's card disappears.
   - `needs_folder = true` marks a Window that must only ever be opened on a folder. Keep
     it on any Window that would do harm if started bare.
2. **Take the Handover, option first and variable second, and behave exactly as before
   without it.**
   - Accept `--person HANDLE` and `--person=HANDLE`, before or after other arguments, and
     fall back to `LABHUB_PERSON`. `--person=` (empty) means nobody, whatever the variable
     says.
   - With no Handover at all, the app must behave exactly as it did: its existing tests
     pass unedited. Other labs run the analysis apps with no Lab Hub.
   - A Window started for a person shows whose it is, usually in its title, and keeps that
     person while it is open, even if the Lab Hub's Current Person changes.
   - A person handed over fills in starting values, such as **Experimenter** for a new
     recording, but never replaces a value a file already holds.
3. **A Lookup prints JSON and does nothing else.**
   - It writes nothing, anywhere, and opens no window.
   - It gives every folder as an absolute path valid on this computer.
   - It answers in well under 60 seconds: the Lab Hub gives up after that. It runs from the
     clone's root with `PYTHONIOENCODING=utf-8`.
   - stdout holds the JSON and nothing else. On failure it exits non-zero, and the last
     line of stderr is a sentence a person can act on, because the Lab Hub shows exactly
     that line.
4. **The version comes from git and is never typed.**
   - Use `hatch-vcs` (`dynamic = ["version"]`), and keep `[tool.uv] cache-keys` naming the
     git commit and tags, so a rebuilt environment restates the version.
   - The `version` Lookup prints `{"name": "<the app's name>", "version": "<the version it
     states everywhere>", "commit": "<short hash of the clone's commit, read live, or
     null>"}`. A result's stamp, and a report, may give the version with the commit that
     ran instead: `0.4.1.dev382 (commit a36f8ed)`.
   - Never create or move a version tag: Scott chooses the numbers.
5. **One name and one badge.**
   - People read the app's name as written in `labapp.toml` (`name`), capitals included,
     in every window title, message and report.
   - The badge (the manifest's `icon`, a Font Awesome 5 glyph, in white on a rounded square
     of its `colour`) is the icon of every window and of the taskbar entry. On Windows the
     taskbar identity is `PletcherLab.<name>`.
   - Identifiers never change for the name's sake: the repository, the commands, the Python
     package, file names, column names, record fields and keys.
6. **Carry no copy of another Lab App.** Never add another lab app as a dependency, import
   one, or vendor its code. The four analysis apps share their shell through pyLabKit
   (`../pyLabKit`, package `labkit`), a library and not a Lab App (the Lab Hub's
   ADR-0012): the Handover reader, `about`, the UI kit, help, reports, the AI providers,
   the figure core and the description layer. Change shared code there, following its
   `CLAUDE.md` and its own `docs/LAB_HUB_INTEGRATION.md`, never by copying it into an app.
   What an app still copies is listed in its `MIRRORED.md`. Every label the shell shows is
   passed in by the app, so the labels below stay this app's own words. The About's
   **Genotype** list comes from LabData's `genotype-terms` Lookup, which pyLabKit asks for
   through the Hub Command (`labkit/genotypes.py`); the app never reads the Lab Data Store.
7. **Treat the data contract with LabData as shared.** The files LabData reads from this
   app, and the files it writes for this app to read, are listed in the section for this
   app below and specified in `../labdata_project/specs/SOURCE_FORMATS.md`. Change their
   names, places, keys or meaning only together with LabData: say so to Scott before
   merging, and never "fix" LabData's side from here.
8. **Treat the labels the Wizards and the Lab Plugin's Skills quote as shared.** Each
   Wizard step, and each Skill that tells Claude what to say of a window, names buttons,
   tabs, fields and window titles in this app exactly as they appear on screen. Before you
   rename, move or remove one, search the Lab Hub for it:

   ```
   grep -rn "Old label" ../PletcherLabHub/src/labhub/wizards ../PletcherLabHub/src/labhub/help/content ../PletcherLabHub/agent/lab-plugin/skills
   ```

   If it is quoted, keep the old label, or make the change and tell Scott which Wizard
   step, help topic or Skill now needs new words. The labels quoted today are listed in
   the section for this app below.
9. **Keep `uv sync` enough.** `uv sync` at the clone's root must build everything the app
   needs, with nothing typed. The Lab Hub's **Rebuild its environment…** runs
   `uv sync --inexact`, only after showing the person what it would change. **Get the
   latest** runs it too, on every app, once each clone is on the newest `alpha_trial`
   (ADR-0013).
   - Commit `uv.lock` in step with `pyproject.toml`, and, for an app built on pyLabKit,
     with pyLabKit's. When uv has to write the lock again during **Get the latest**, the
     Lab Hub puts the committed one back, so the clone is not left changed, and the
     tester's report says the lock is behind.
10. **A Job does a window's work with no window, and writes only where that window would**
    (clause 12, widened on 2026-12-02). This holds for any Job pySurv publishes.
    - Name it in `labapp.toml`, in format 2. Nothing runs that is not named there.
    - It writes only where pySurv's own window would write. For an analysis app that is an
      analysis folder, or a recording not yet filed, in the person's own folder; never a
      run's recording.
    - The Lab Hub never gives a Job a place to write inside the Lab Data Store: it compares
      the paths before it starts the Job. Mark a folder or file the Job only reads
      `writes = false`. Only LabData's Jobs name `{store}`; its quarantine submission is
      the one Job that writes there. A Job that names `{store}` is not run when no store
      is set, so it never falls back to a store of the app's own setting.
    - A Job that changes a description, moves a file or makes a Project is a dry run as
      written, and writes only when given its `commit` argument. A dry run checks
      everything, says exactly what it would write, and writes nothing, even on a folder it
      cannot write.
    - It prints one JSON object on stdout, as the Standard's "A Job's answer" says: `ok`,
      `dry_run`, `problems`, what it would write or wrote as absolute paths, `result` and
      `app`. Results, never raw data. Progress goes to stderr. It exits 0 when `ok`, 1 when
      not, and 2 for a command typed wrongly, and on failure the last line of stderr is a
      sentence a person can act on.
11. **Work the same on Windows, macOS and Linux.** The lab's computers run all three, and
    share the Lab Data Store and Projects between them; the code was written on Linux
    (reviewed for the other two on 2026-12-12).
    - Name UTF-8 for every text file and pipe: `encoding="utf-8"` in `open`,
      `read_text`, `write_text`, and in `subprocess.run(..., text=True)`. Windows'
      default is its own code page, which garbles `µ` or `w¹¹¹⁸`, or cannot write them.
      Excel on Windows saves CSV in cp1252: read UTF-8 first, then cp1252.
    - Write the tables an analysis writes for people (results, summaries, statistics,
      exports) as `encoding="utf-8-sig"`, so Excel on Windows shows `µ` and `°`; read
      them back as `utf-8-sig` (Scott, 2026-12-12). LabData's readers accept the mark.
      Exclusion files, member files, configs and other files read as input keep their
      own encoding.
    - Write every text file with `\n` line endings, on Windows too (`newline="\n"`;
      a `csv` writer keeps `newline=""`), so a file is the same bytes on every computer
      (Scott, 2026-12-12). pyLabKit's `atomic_write_text` does so unless told otherwise.
    - Write a path inside a file with `/`, relative to the file's folder (a Project's
      member paths too: Scott, 2026-12-12), and read `\` too. A relative path cannot
      cross drives on Windows (`os.path.relpath` raises `ValueError`): then write it
      absolute, or say so in a sentence.
    - Compare paths without regard to case on Windows and on a Mac. `os.path.normcase`
      folds case only on Windows.
    - Expect a file to be open in another program on Windows (a CSV in Excel, a PDF in a
      reader): replacing or moving it fails with `PermissionError`. Say which file, and to
      close it. pyLabKit's `atomic_write_text` tries again for a moment, then says so.
    - Refuse a name a person types for a new folder or file that Windows cannot make:
      one holding `< > : " / \ | ? *`, ending in a dot or a space, or `CON`, `PRN`,
      `AUX`, `NUL`, `COM1` to `COM9`, `LPT1` to `LPT9`. pyLabKit's `labkit.names` holds
      the rule (`name_problem`). A folder already on disk is taken as it is. The Lab Hub
      refuses such a `name` value before a Job starts.
    - When a task fails in a window, say why in the message, not only in the log:
      pyLabKit's worker puts the reason on the failure's first line, and `{reason}` in a
      `failure_text`.
    - Start any subprocess on Windows with `creationflags=subprocess.CREATE_NO_WINDOW`,
      so no console flashes up.

## Before you finish a change that touches any of this

- Run this repository's integration tests, listed in the section for this app below.
- From the Lab Hub's folder (its own environment; `uv run` is fine there):

  ```
  cd ../PletcherLabHub
  uv run labhub apps                       # this app is listed, and no "unknown key" notes
  uv run labhub lookup pySurv version      # prints the JSON above
  uv run labhub window pySurv <window> --folder <a test folder> --person <your handle>
  uv run labhub job pySurv <job> --help     # a Job's values and their help, as Claude reads them
  ```

  A Job's dry run, with `--folder <a test folder> --person <your handle> --store
  ../labdata_project/test-store/Managed` after the Job's name, writes nothing.

- Never point a test at the lab's real data: use a test folder, or LabData's test store
  (`../labdata_project/test-store/Managed`).
- If the Lab Hub or LabData must change too, do not edit their repositories from here:
  their own sessions work there. Write what is needed, and why, under a heading **For the
  Lab Hub** or **For LabData** in your handoff note or changelog entry, and tell Scott.

## How work reaches this repository

The lab's repositories are built by a small team of Claude sessions, led by the Lab Hub's
session (the Lab Hub's ADR-0014; its `docs/TEAM.md` holds the rules).

- **A worker** may work here: an agent the lead starts for one work package of a plan
  Scott has okayed. It works in a worktree beside this clone,
  `../pySurvAnalysis.worktrees/<branch>`, on a branch of its own. This repository's instructions
  come first for it, as for anyone working here; its brief adds the package.
- **The lead merges** a worker's branch into `alpha_trial` once this repository's whole
  suite passes, run with its own interpreter by the Lab Hub's `tools/check_all.py`, and
  then tells Scott. Scott alone pushes.
- **What this repository needs from the Lab Hub or LabData** goes under **For the Lab
  Hub** or **For LabData** in a handoff note or changelog entry. The lead or Scott takes
  it from there.
- **Its tests run on Windows too** (first run there on 2026-12-25: the Lab Hub's
  `docs/WINDOWS_PLAN.md`). A test that needs a symbolic link, a path past 260 characters,
  or a file `chmod` makes unreadable asks pyLabKit's `labkit.testing` for it by name
  (`needs_symlinks`, `needs_long_paths`, `needs_chmod`), and is skipped, with the
  reason, only where the computer cannot do it. No repository builds a probe of its own.
  Text a test writes and then compares as bytes is written as bytes, or with
  `newline=""`.

## Proposed, not built yet

Build none of these unasked, and avoid choices that would block them.

- **A readiness Lookup** for every app (Standard, clause 13): whether it can work on this
  computer, and if not, what is missing, in words a person can act on.
- **Lab Releases** (clause 10): one commit of each app, tested together. An app will stamp
  the release's name, handed over as `LABHUB_RELEASE`, on its outputs beside its own
  version.
- **The Hub Command** (clause 11): an app asks the Lab Hub, through the `labhub` command
  named in `LABHUB_COMMAND`, to open another app's Window, put it a Lookup or have it do a
  Job. `labhub window`, `labhub lookup` and `labhub job` exist; their names are proposed,
  not agreed. The analysis apps use it once, through pyLabKit, for LabData's
  `genotype-terms` Lookup. Anything new that uses it must work as well without it: no
  `LABHUB_COMMAND`, or no answer, and the window still does its work.
- **API keys** handed over by the Lab Hub, under each provider's own variable name: an app
  reads the environment first, then its own settings.
- **What LabData still owes the Lab Hub** (`../PletcherLabHub/docs/requests/labdata.md`):
  - its version from git, and a `version` Lookup;
  - opening its window on a folder or an analysis.

## Where the Lab Hub's side is

| What | Where, in `../PletcherLabHub` |
|---|---|
| The contract, and where each app stands against it | `docs/LAB_APP_STANDARD.md` |
| The words | `CONTEXT.md` |
| Reading `labapp.toml` | `src/labhub/manifest.py` |
| The Handover | `src/labhub/handover.py` |
| Opening a Window, putting a Lookup, running a Job | `src/labhub/runner.py` |
| A command's values, and keeping a Job out of the Lab Data Store | `src/labhub/values.py` |
| Reading LabData's people and analyses | `src/labhub/people.py`, `src/labhub/tasks.py` |
| Reading a version | `src/labhub/versions.py` |
| The Wizards' steps | `src/labhub/wizards/` (`flic_*`, `track_*`, `surv_*`, `egg_*`) |
| The Wizards' help topics | `src/labhub/help/content/wizard-*.md` |
| What the Lab Hub asked of LabData | `docs/requests/labdata.md` |
| Why it is built this way | `docs/adr/` |

## pySurv's part

### What the Lab Hub uses

| In `labapp.toml` | Command | Used by |
|---|---|---|
| Window `main`, "pySurv" | `pysurv {folder} --person={person}` | The app's card; Wizard steps "Open pySurv on it" (a Project, or an analysis folder LabData made) |
| Window `about`, "pySurv — About Editor", `needs_folder = true` | `pysurv-config {folder} --person={person}` | Wizard step **Describe it in pySurv** |
| Lookup `version` | `pysurvanalysis version --json` | The card's version; **Copy pySurv's version** for LabData's **Code version** |

The Handover is read by pyLabKit's `labkit.handover`, which pySurv shares with the
other analysis apps.

### What the Wizards rely on

The Wizards are `surv-file-recording` ("File a finished survival experiment", until
2026-12-19 "File a finished lifespan"), `surv-bring-project` and `surv-make-analysis`
(`../PletcherLabHub/src/labhub/wizards/surv_*.py`; help topics `wizard-surv-*.md`). Since
2026-12-19 (the Lab Hub's `docs/PYSURV_WIZARDS_PLAN.md`) each takes a DLife workbook or a
DAM recording, and a lifespan or a starvation. They rely on this behaviour:

- **The About Editor.** Opened on an experiment's folder, its workbook or its `data/`, it
  works on the folder above `data/`, and saves `survival_config.yaml` there with the
  `about:` section only.
  - Opened for a person, its title names them, and **Experimenter** starts as their handle
    when the experiment names nobody, without making the folder look changed.
  - On a folder of DAM monitor files, its **Design** tab types the design: **Import
    design…**; **Add factor**, with a factor's levels separated by commas; under **Tubes**,
    the **Monitor:**, a range of tubes and their levels, then **Assign**, or **Empty** for
    tubes with no fly. **Save** writes `dam_design.csv` beside the monitor files.
- **The Project dialog** (**Initialize existing directory…**): **Experiment type:**
  (**Standard Lifespan** or **Starvation**) is the type of every member. **Data:**
  (**DLife workbook**, **DAM monitor files** or, since `6ab0cea`, **Worm plate
  workbook**) is proposed from the members, following each member's `data_file:`: **DAM
  monitor files** when every member holding data holds DAM monitor files, and **DLife
  workbook** for any mix. The Wizard tells the person to check it and leave it so. A DAM
  Project refuses a workbook member, while a DLife Project takes a DAM member that states
  `input: {format: dam}`, as LabData writes it. The Wizards do not take worm runs yet.
- **The main window.**
  - Given a Project's folder, it opens that Project, with no panel open.
  - Given an analysis folder LabData made, it selects it, and **Initialize existing
    directory…** opens with **Directory** filled in.
  - **Edit About…** is on the members table's right-click menu.
- **Never write into a run's folder.** pySurv must never write into a run's folder in the
  Lab Data Store. The Wizards warn people never to open one in pySurv.

Labels the Wizards and the Lab Plugin's Skills quote from pySurv's
windows: **About**, **Actions**, **Activity**, **Add factor**, **Analyze**, **Assign**,
**Chambers**, **Checks**, **Create/Load**, **DAM monitor files**, **DLife workbook**,
**Data file**, **Data:**, **Design**, **Directory**, **Edit About…**, **Edit…**,
**Empty**, **Excluded**, **Experiment**, **Experiment type:**, **Experimenter**,
**Experiments**, **Factors and levels**, **Focus**, **Generate plots**, **Genotype**,
**Import design…**, **Initialize existing directory…**, **Kind**, **Monitor:**, **New…**,
**Output**, **Plots**, **Project**, **Project Defaults**, **Project design…**, **Project report**, **Purpose**,
**Question**, **Run analysis**, **Sample size**, **Save**, **Series**, **Standard
Lifespan**, **Start from another recording…**, **Starvation**, **Test across
experiments**, **Title**, **Treat each experiment as a factor**, **Tubes**,
**Unfiltered**, **Validate YAMLs**, **pySurv — About Editor**.

### The data contract with LabData

Specified in `../labdata_project/specs/SOURCE_FORMATS.md` (sections "DLife lifespan workbook"
and "The `about:` section").

- **Read by LabData:**
  - a lifespan folder: one DLife workbook, in `data/` or loose (its Design, ChamberFlags
    and RawData sheets, and whether DLife marked it finished), and `survival_config.yaml`,
    of which a run keeps the `about:` section only. A Design column of numbers with any
    value that is not whole names its levels as pySurv does (`2.0` and `2.5`, since
    2026-12-13), so the run's units and pySurv's Focuses agree; a column of whole numbers
    names them `1`, `2`;
  - a Project's `project.yaml`, each member's own `survival_config.yaml` (its Focuses and
    settings, which stay the analysis's), `qc/remove_chambers.csv`, and the results
    (each member's `analysis/`, `qc/` and `figures/`, the Project's report and AI
    narrative).
- **A PNG of each Publication Figure** (2026-12-13): `<plot id>_<focus>.png` beside its
  `.svg` or `.pdf`, in a member's `figures/<focus>/` and, from the Plot Editor's **Export
  SVG**, in the container's `figures/`, the same figure at 300 dpi, written by
  `pubfigures.save_figure` through pyLabKit (`save_figure(..., png_copy=True)`). LabData
  files it with the Project's results, and its AI summaries are sent it, since no model is
  sent an SVG (LabData's decision CK). Keep it.
- **Tests across experiments** (2026-12-11, the Lab Hub's `docs/PROJECT_REPLICATES_PLAN.md`,
  decision 11): `experiment_factor` at the top level of `project.yaml`, false when it is
  absent, set by **Treat each experiment as a factor** in the dialog that **Initialize
  existing directory…** opens. No curve is pooled. The Project action **Test across
  experiments** (`test_across_experiments`, in the built-in `batch` scripts) writes
  `across_experiments.json`, `across_experiments_tests.csv` and
  `across_experiments_hazard_ratios.csv` in the Project's `analysis/`. Changing the option
  leaves every member's results current.
- **Written by LabData, read by pySurv:** in each member folder of an analysis, a small
  `survival_config.yaml` whose `data_file:` names the run's workbook where it is. No
  workbook is copied; the member holds no `about:`, and since LabData's decision CY
  (`018cb8a`, 2026-12-19) no `experiment_type`. The person chooses the type once, under
  **Experiment type:** in the dialog **Initialize existing directory…** opens, and every
  member follows the Project's: when it loads, and in the check before a config is copied
  over a member (`Project.type_problems_for`, the Lab Hub's PW1).
- **A Project's Data** (2026-12-19, pySurv `534def4`): **Data:**, under **Experiment
  type:** in the Project dialog, is **DLife workbook** (the default) or **DAM monitor
  files**, and **Initialize existing directory…** infers it from the members' data. **DAM
  monitor files** writes `defaults.input.format: dam` in `project.yaml`, a new value of
  the existing `defaults.input` section, and every member then reads its `data/` folder as
  a DAM recording.
- **Filed by LabData as an analysis of runs** (T26 step 8):
  `labdata file-project`, and so **Add Package Project...** and an AI submission of kind
  `analysis`, files a Project whose members' `data_file:` name runs' workbooks already
  filed as an analysis of those runs, and files no run again. A `data_file:` that names a
  filed run must name that run's own DLife workbook, in its `data/`: another file, or a run
  of another assay, is refused in the dry run, naming the member. A `data_file:` in
  `inbox/`, or inside the Project itself, names a recording, filed as a new run as before;
  any other place in the Lab Data Store is refused. Absolute paths are read as they are. A
  workbook that is not filed is filed as a new run, as before; in an AI submission it is
  refused when the workbook lies outside the Project. Two members that name one run are
  refused, naming both, and nothing is written in a run filed already.
- **Read by LabData, for Code version** (2026-12-26, the Lab Hub's
  `docs/INTEGRITY_FEATURES_PLAN.md`): `made_with_<focus>.json`
  in each `<member>/analysis/<focus>/`, beside its Run Summary, and
  `made_with_across_experiments.json` in a Project's `analysis/`.
  It is written last of all through pyLabKit (`labkit.project.made_with`), and the old one
  is taken away before a run writes its first file, so a run that stops part way leaves
  none, never an old one beside new numbers. When an analysis is marked done, LabData takes
  the version and the commit from `app` and the time from `made`, for the stamps whose
  `app.package` is `pysurvanalysis`, the analysis's **Code name**. The Wizards say that
  **Code version** is filled in. Keep the names (`made_with.json`, `made_with_<set>.json`), the package's name
  and the format `made-with/1`: a change is a change in two repositories.
- **DAM activity monitors** (2026-12-18, pySurv `104408b`, its ADR-0016). pySurv reads
  the lab's first real recording unchanged (six monitors, 30-second readings), as well as
  the made-up files it was built on. Since 2026-12-19 LabData files a described DAM
  recording as a run of assay `dam` with **New run from a folder** (decision CT, step 1,
  labdata `04ada90`; `specs/SOURCE_FORMATS.md`, "DAM recording"), one unit per tube. A
  pySurv analysis of DAM runs is step 2, still to come. Its members will state `input:
  {format: dam}`. One analysis may hold DLife runs and DAM runs (Scott, 2026-12-19): a
  mixed one is a DLife Project. The layout LabData reads:
  - `data/Monitor<N>.txt`, DAMSystem's file (tab-separated, no header, 42 columns), N
    the monitor's number; a tube's chamber ID is `M<monitor>-<channel, 2 digits>`, such
    as `M2-05`;
  - `data/dam_design.csv`: `DAM`, `Channel`, then one column per factor, one row per
    tube with a fly, with a level of every factor: a declared level such as `none` where
    a factor does not apply, its meaning in the About. An empty tube has no row, and a
    row whose every factor is blank or `Empty` (in any capitals, as the lab's
    `ExpDesign.csv` marks one) is read the same way. `Empty` is never a level: beside a
    real level it is refused, and a level called `Empty` cannot be saved. A row with some
    factors blank is refused, naming the row, the tube and the factors (Scott,
    2026-12-19; pySurv `de7262c` and `e91ed52`). pySurv's About Editor writes it, never a
    blank cell nor `Empty`, and nothing else in `data/`; its Design tab can import a
    design from a CSV or an Excel workbook first. The R code's `ExpDesign.csv` is read
    when there is none;
  - `survival_config.yaml`: `input.format: dam` and `input.death_detection`
    (`window_hours`, `threshold`). A DAM starvation assay is `experiment_type:
    starvation`. `about:` is unchanged;
  - the Run Summary records `death_detection` and `time_unit`. A DAM member's
    `data_sha256` fingerprints the design and the monitor files together, not one file;
  - **activity** (2026-12-19, pySurv `e91ed52`, its ADR-0017), offered only for a DAM
    recording and never listed as not offered for a workbook or CSV: settings in
    `input.activity` (`windows_hours`, default `[[0, 24]]`; `bin_minutes`, 60;
    `raster_bin_minutes`, 30), in hours and minutes from the recording's start whatever
    `time_unit` says; a change marks the results Out of Date. Each DAM Focus's
    `analysis/<focus>/` gains `data_output/activity_per_fly_<focus>.csv` and
    `activity_over_time_<focus>.csv`, `statistics/activity_summary_<focus>.csv`,
    `activity_tests_<focus>.csv` and `activity_pairwise_<focus>.csv`, and the plots
    `activity_raster`, `activity_over_time`, `activity_by_treatment` and `tube_traces`
    (`<plot id>_<focus>.png`). The analysis ID `activity` and those plot IDs may be named
    in `omit:`. The Run Summary gains `activity` (the settings) and `activity_tests`, one
    entry per window (`window`, `n_treatments`, `n_flies`, `anova_F`, `anova_p`,
    `kruskal_H`, `kruskal_p`; a p that cannot be tested is null). The Chamber QC viewer
    shows a DAM recording as one movement trace per tube, and a click excludes a tube.

### Integration tests in this repository

`tests/test_handover.py`, `tests/test_about_editor.py`, `tests/test_app_identity.py`.
