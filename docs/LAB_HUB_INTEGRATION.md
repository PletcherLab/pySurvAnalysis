# Lab Hub integration: what pySurv must keep working

**Who this is for:** anyone, person or AI agent, changing this repository. pySurv is one of
the lab's apps that the **Lab Hub** opens and talks to, and LabData records what pySurv
works on. Much of pySurv's development happens here, in its own repository, without the
Lab Hub's or LabData's code in view. This file says what other repositories rely on in
this one, so that a change here does not quietly break them.

**Status:** written 2026-11-28 by the Lab Hub's session, from the contract it summarises:
`../PletcherLabHub/docs/LAB_APP_STANDARD.md` (the Lab App Standard). Where this file and
the Standard disagree, the Standard is right. The Lab Hub's words (Lab App, App Manifest,
Window, Lookup, Handover, Current Person, Lab Data Store, Wizard) are defined in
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
- **The Wizards** are the Lab Hub's step-by-step pages, one card per analysis app: **File a
  new recording** (pySurv's is **File a finished lifespan**), **Bring in a Project** and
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
- **The analysis apps** (pyFLIC, pyTrack, pySurv and pyEggs) never import, call or name
  LabData in code that runs. They must keep working for other labs, with no Lab Hub and
  no LabData.

## The hard rules

Break one of these and a Lab Hub card, a Wizard step or LabData's filing stops working,
usually with no test failing in this repository.

1. **Keep `labapp.toml` true, and change it in the same commit as what it names.**
   - Every command it names must be installed by `uv sync` (`[project.scripts]` or
     `[project.gui-scripts]` in `pyproject.toml`).
   - Never rename or remove a Window or a Lookup the Lab Hub uses: they are listed in the
     section for this app below. Add new ones freely.
   - A placeholder (`{person}`, `{folder}`, `{store}`) must stand inside a single
     argument with its option, as in `--person={person}`. The Lab Hub drops the whole
     argument when it has nothing to hand over.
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
     null>"}`.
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
   one, or vendor its code. The four analysis apps share one small module, `handover.py`,
   and a few others. pyFLIC's `handover.py` is the original. pySurv and pyEggs list their
   copies in `MIRRORED.md`; pyTrack's are pinned by its mirror tests (`tests/*_mirror.py`).
   Keep the copies in step.
7. **Treat the data contract with LabData as shared.** The files LabData reads from this
   app, and the files it writes for this app to read, are listed in the section for this
   app below and specified in `../labdata_project/specs/SOURCE_FORMATS.md`. Change their
   names, places, keys or meaning only together with LabData: say so to Scott before
   merging, and never "fix" LabData's side from here.
8. **Treat the labels the Wizards quote as shared.** Each Wizard step names buttons, tabs,
   fields and window titles in this app exactly as they appear on screen. Before you
   rename, move or remove one, search the Lab Hub for it:

   ```
   grep -rn "Old label" ../PletcherLabHub/src/labhub/wizards ../PletcherLabHub/src/labhub/help/content
   ```

   If it is quoted, keep the old label, or make the change and tell Scott which Wizard
   step and help topic now need new words. The labels quoted today are listed in the
   section for this app below.
9. **Keep `uv sync` enough.** `uv sync` at the clone's root must build everything the app
   needs, with nothing typed. The Lab Hub's **Rebuild its environment…** runs
   `uv sync --inexact`, only after showing the person what it would change.

## Before you finish a change that touches any of this

- Run this repository's integration tests, listed in the section for this app below.
- From the Lab Hub's folder (its own environment; `uv run` is fine there):

  ```
  cd ../PletcherLabHub
  uv run labhub apps                       # this app is listed, and no "unknown key" notes
  uv run labhub lookup pySurv version      # prints the JSON above
  uv run labhub window pySurv <window> --folder <a test folder> --person <your handle>
  ```

- Never point a test at the lab's real data: use a test folder, or LabData's test store
  (`../labdata_project/test-store/Managed`).
- If the Lab Hub or LabData must change too, do not edit their repositories from here:
  their own sessions work there. Write what is needed, and why, under a heading **For the
  Lab Hub** or **For LabData** in your handoff note or changelog entry, and tell Scott.

## Proposed, not built yet

Build none of these unasked, and avoid choices that would block them.

- **A readiness Lookup** for every app (Standard, clause 13): whether it can work on this
  computer, and if not, what is missing, in words a person can act on.
- **Lab Releases** (clause 10): one commit of each app, tested together. An app will stamp
  the release's name, handed over as `LABHUB_RELEASE`, on its outputs beside its own
  version.
- **The Hub Command and Jobs** (clauses 11 and 12): an app asks the Lab Hub, through the
  `labhub` command named in `LABHUB_COMMAND`, to open another app's Window, put it a Lookup
  or have it do a Job. A Job is work with no window and no person; it writes only where the
  same app's Window would. `labhub window` and `labhub lookup` exist; `labhub job` does
  not.
- **API keys** handed over by the Lab Hub, under each provider's own variable name: an app
  reads the environment first, then its own settings.
- **What LabData still owes the Lab Hub** (`../PletcherLabHub/docs/requests/labdata.md`):
  - an `analyses` Lookup listing a person's analyses;
  - its version from git, and a `version` Lookup;
  - opening its window on a folder or an analysis.
- **What LabData still owes pyEggs** (Part 5 of the same file, being built in LabData since
  2026-12-02): filing eggsactly's export for pyEggs (format `/2`, `eggs_config.yaml`) with
  its `pyeggs_config.yaml`; pyEggs analyses, whose members hold `egg_member.yaml`; and
  filing a pyEggs Project. Until each is built, the pyEggs Wizards' steps in LabData say,
  at the top of their pages, that they wait.

## Where the Lab Hub's side is

| What | Where, in `../PletcherLabHub` |
|---|---|
| The contract, and where each app stands against it | `docs/LAB_APP_STANDARD.md` |
| The words | `CONTEXT.md` |
| Reading `labapp.toml` | `src/labhub/manifest.py` |
| The Handover | `src/labhub/handover.py` |
| Opening a Window, putting a Lookup | `src/labhub/runner.py` |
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

The Handover is read by `pysurvanalysis/handover.py`, a copy of pyFLIC's (`MIRRORED.md`).

### What the Wizards rely on

The Wizards are `surv-file-recording` ("File a finished lifespan"), `surv-bring-project`
and `surv-make-analysis` (`../PletcherLabHub/src/labhub/wizards/surv_*.py`; help topics
`wizard-surv-*.md`). They rely on this behaviour:

- **The About Editor.** Opened on a lifespan's folder, its workbook or its `data/`, it
  works on the folder above `data/`, and saves `survival_config.yaml` there with the
  `about:` section only.
  - Opened for a person, its title names them, and **Experimenter** starts as their handle
    when the lifespan names nobody, without making the folder look changed.
- **The main window.**
  - Given a Project's folder, it opens that Project, with no panel open.
  - Given an analysis folder LabData made, it selects it, and **Initialize existing
    directory…** opens with **Directory** filled in.
  - **Edit About…** is on the members table's right-click menu.
- **Never write into a run's folder.** pySurv must never write into a run's folder in the
  Lab Data Store. The Wizards warn people never to open one in pySurv.

Labels the Wizards quote from pySurv's windows: **About**, **Actions**, **Analyze**,
**Chambers**, **Checks**, **Create/Load**, **Data file**, **Design**, **Directory**, **Edit
About…**, **Edit…**, **Excluded**, **Experiment**, **Experimenter**, **Experiments**,
**Factors and levels**, **Focus**, **Generate plots**, **Initialize existing directory…**,
**Kind**, **New…**, **Output**, **Plots**, **Project**, **Project Defaults**, **Project
report**, **Purpose**, **Question**, **Run analysis**, **Sample size**, **Save**,
**Series**, **Start from another recording…**, **Title**, **Unfiltered**, **Validate
YAMLs**, **pySurv — About Editor**.

### The data contract with LabData

Specified in `../labdata_project/specs/SOURCE_FORMATS.md` (sections "DLife lifespan workbook"
and "The `about:` section").

- **Read by LabData:**
  - a lifespan folder: one DLife workbook, in `data/` or loose (its Design, ChamberFlags
    and RawData sheets, and whether DLife marked it finished), and `survival_config.yaml`,
    of which a run keeps the `about:` section only;
  - a Project's `project.yaml`, each member's own `survival_config.yaml` (its Focuses and
    settings, which stay the analysis's), `qc/remove_chambers.csv`, and the results
    (each member's `analysis/`, `qc/` and `figures/`, the Project's report and AI
    narrative).
- **Written by LabData, read by pySurv:** in each member folder of an analysis, a small
  `survival_config.yaml` whose `data_file:` names the run's workbook where it is. No
  workbook is copied; the member holds no `about:`.

### Integration tests in this repository

`tests/test_handover.py`, `tests/test_handover_mirror.py`, `tests/test_about_editor.py`,
`tests/test_about_mirror.py`, `tests/test_app_identity.py`.
