# Creating and opening a Project

The **Create/Load** card is the first card in the Project panel (click the **Project** tile). It has one button for each state a folder can be in before it is a Project, an editor for the Project that is open, and a validator. Below the buttons, a summary describes what is loaded.

## The buttons

| Button | Use it when | What it does | Disabled when |
|---|---|---|---|
| **Open project…** | the folder already has a `project.yaml` | Opens a folder picker. The folder you choose becomes the selection: a Project, a Batch, or a standalone Experiment Directory (a Project is never required). Choosing the Project that is already open re-reads it from disk, so changes made outside the Hub show up. | never |
| **Create project…** | the Project does not exist yet | Opens the Project editor (below). The directory you name is created if needed, and `project.yaml` is written into it. | never |
| **Initialize existing directory…** | you have a folder, usually with experiment subfolders in it, but no `project.yaml` | Opens the Project editor in *initialize* mode: the folder keeps its own name, its subfolders become the members, and `project.yaml` is written there. Nothing is moved. | never |
| **Project design…** | a Project is open | Opens the Project editor on the open Project's `project.yaml`. | no Project is open. It only edits: to give a folder its first `project.yaml`, use *Initialize existing directory…* |
| **Validate YAMLs** | any time | Checks the Project's `project.yaml` and every member's `survival_config.yaml`, then writes the results to the Output log. See below. | never (with no Project and no experiment loaded it warns *No Project selected.*) |

## The Project editor

*Create project…*, *Initialize existing directory…* and *Project design…* share one dialog.

- **Directory**: the Project folder. Type a path or use **Browse…**. In create mode a path that does not exist yet is created, unless a folder it would add has a name Windows cannot make (one holding `< > : " / \ | ? *`, ending in a dot or a space, or a reserved name such as `CON`): a Project must open on every computer, so Save refuses it and asks for another name. Choosing a folder that is already a Project loads its values, and saving edits it.
- **Project name**: written as `name:`. It defaults to the folder name. In initialize mode it is read-only and is always the folder's own name. The Project Report's file name always comes from the folder name, not from this field.
- **Question**: the one question the members address. The Project Report's cover and the AI narrative both read it.
- **Treat each experiment as a factor**: off by default. Ticked, the Project's experiments are tested together for each Focus they share — a log-rank test stratified by experiment and a Cox model with the experiment as strata — by **Test across experiments** on the Actions card, and the Project Report gains a section *Across experiments*. Curves stay one experiment at a time. It is written as `experiment_factor: true` at the top of `project.yaml`, not in the Project Defaults, so no member inherits it and no member's results go Out of Date. Ticking it on an existing Project also adds the step `test_across_experiments` to its `batch` script, before `project_report`, when the script does not have it. Unticked, a file that never had the key is left without it. See [Tests across experiments](help:across-experiments).
- **Project Defaults — seeded into every new member**:
  - **Experiment type**: **Standard Lifespan** or **Starvation**, the one value every member must share. In initialize mode it is preset to the type of the first subfolder that already has a config. A member that names no type (as LabData writes them) follows the Project's, so a folder of such members starts at Standard Lifespan: check it, and choose Starvation for a starvation assay.
  - **Data**: what each member's data is. **DLife workbook** (the default) writes nothing, so members read a workbook, or a table, as before. **DAM monitor files** writes `input: {format: dam}` into the Project Defaults, so every member that states no format of its own reads its `data/` folder as a [DAM recording](help:dam-recordings): its `Monitor<N>.txt` files and its design. The choice is separate from the Experiment Type: a DAM recording can be a lifespan or a starvation assay. **Worm plate workbook** writes `input: {format: worm}`, for members that each hold a [worm plate workbook](help:worm-workbooks) (*C. elegans* plates censused by date), and shows one more row, **Other deaths**: *Count as deaths* (the default, which writes nothing) or *Censor them* (`input.other_deaths: censored`), for every member that says nothing of its own. In initialize mode Data is preset from the subfolders that hold data, following a member's `data_file:`: **DAM monitor files** when every one is a DAM recording, **Worm plate workbook** when every one is a worm plate workbook, and **DLife workbook** otherwise. A mix of DLife and DAM runs is a DLife Project: its DAM members say `input: {format: dam}` themselves, and a DAM Project would refuse its workbooks. Switching an existing Project from DAM back to DLife takes `format: dam` away and leaves its other `input:` settings as they were. A DAM Project's members are checked by **Validate YAMLs**: a member whose data is a workbook is named. The Project card's summary line names a DAM or Worm Project's data (`… · Starvation · DAM monitor files · 3 member(s)`).
  - **Global**: one field for each of the type's `global:` settings. For Standard Lifespan these are `time_unit` (a list: `days`, the default, `hours` or `minutes`; a workbook's hours are converted into it, and an `Age (<unit>)` label follows it), `time_label` (default `Age (days)`), the `assume_censored` checkbox (default on) and `min_n_per_chamber` (default `5`). Starvation has the same settings with `hours` and `Age (hours)` as its defaults; changing the type swaps those defaults over and keeps any value you typed. A text field left empty is not written, so the type's default applies.

There are no factor fields. Factors are discovered from each member's data file, and each member names its own Focuses. Keys the dialog does not show (`scripts:`, `experiment_scripts:`, other `defaults:` entries, anything from a newer version) are carried through a save unchanged.

**Save** writes `project.yaml` and opens the Project. A new `project.yaml` is created with a Project Script named `batch` (what a Batch Run runs here) and an empty `experiment_scripts:` list.

### When Save refuses or asks

- No directory entered: *Choose a directory first.*
- Initialize mode, folder does not exist: use *Create project…* instead.
- Initialize mode, folder is already a Project: open it and use *Project design…*.
- The folder holds a `survival_config.yaml` (it is an Experiment Directory): the dialog offers to create the Project on its parent folder instead, so this folder becomes a member.

## The summary line

Under the buttons, the card describes the open Project: **name · Experiment Type · N member(s)**, then, when they apply:

- *N directory(ies) with no config: …*: subfolders that are not members yet (see [The Experiments card — members](help:project-members));
- *Question: …*;
- *Experiment as a factor: on …*, when **Treat each experiment as a factor** is ticked;
- *Divergence: …*: the data-source settings (time unit, censoring, exclusion group) on which members differ;
- *N problem(s) — run Validate YAMLs.*
- *N duplicate(s), not analysed: …*: member folders whose `data_file:` reads the same data as an earlier member, left out of the analysis.

With nothing open it reads *No Project loaded.*, followed by a reminder of the three ways in.

## Validate YAMLs in detail

With a Project open, the Output log lists:

- *Project validation passed.* or *Project validation problems:* followed by each problem. Problems include a member whose Experiment Type differs from the Project's, each member's own config problems, a `defaults:` that contains `focuses:` (ignored, because Focuses are never inherited), `data_file:` (ignored, because it names one member's own file) or a pre-Focus `factors:`, a member of a DAM Project whose data is a workbook, and an `experiment_factor:` that is neither true nor false;
- each divergence (`divergence — …`), and each warning (`warning — …`): a member's warnings (an absolute or backslashed `data_file:`, an odd `about:`, a DLife workbook whose lifespan is still running), members that describe one level differently in their About, and an `about:` in the Project Defaults, which no member inherits. Warnings are never problems;
- each **blocked** member folder: data but no config, a config but no data, or several candidate data files (ambiguous);
- a final line: `[validate] N file(s) checked, N problem(s), N blocked member(s).`

With no Project open but a standalone experiment loaded, it validates that experiment's config alone. See [Validating configuration](help:validation).

## See also

- [project.yaml and Project Defaults](help:config-project)
- [The Experiments card — members](help:project-members)
- [Validating configuration](help:validation)
- [Batches, Projects, Experiments and Focuses](help:concepts)
- [Experiment Types](help:experiment-types)
