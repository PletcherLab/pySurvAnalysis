# Troubleshooting

This page collects the messages pySurv shows, grouped by where you meet them, each with its cause and fix. In the Hub, a warning appears in a message box and is copied to the output log with a leading `!`. A task that fails in the background (Run analysis, a script, a Batch Run) is logged with a leading `✘`, as `✘ <task> failed: <reason> — see the log above for details.`; the reason is the message, and the lines above it hold the details. Text in angle brackets, like `<name>`, stands for your own folder, file, Focus or factor names.

## Finding the data file

**`<name>: no .xlsx/.csv/.tsv found in <folder> or its data/ subdirectory, nor DAM monitor files (Monitor<N>.txt).`**
The experiment folder has no data file. Put the workbook or CSV (or a DAM recording's monitor files) in the folder's `data/` subfolder or at its root. (Excel lock files starting `~$`, the `._` files a Mac leaves beside a workbook on a shared drive, and `remove_chambers.csv` are ignored.)

**`<name>: 2 data files in data (a.xlsx, b.xlsx). Name one with` `data_file:` `in survival_config.yaml.`**
More than one candidate file was found, and the app never guesses. Add `data_file: data/a.xlsx` to the config, or move the extra file out. `data/` is searched before the folder root. The Batch preflight shows the same problem as "N data files in data/ (…) — which is the experiment?".

**`` `data_file: <path>` does not exist (looked at <full path>). ``**
The file named in `data_file:` is missing. Correct the path (relative paths are relative to the experiment folder).

**`` `data_file: <path>` resolves to <full path>, which does not exist ``** (or **`…, which is a folder, not a file`**)
The config names a data file outside the experiment folder, and nothing usable is there. Correct the path. It is relative to the experiment folder, so count the `../` steps. A Project copied without the folders its members reference shows this for each of them.

**`` `data_file: <path>` resolves to <full path>, outside <name>, but <name> also holds a data file of its own (<file>) — which is the experiment? ``**
The member reads a file outside its folder, and its folder holds a data file too. The app never guesses. Remove `data_file:` to analyse the local file, or move the local file out to keep the reference.

**`<member> is a duplicate: it reads the same data file as <other> (…) — only <other> is analysed`**
Two members of one Project read the same file. Only the first in name order runs, and the other is listed in red with status `duplicate`. Point it at a different file, or remove it.

**`<name>: <folder>/data cannot be listed (permissions?) — the data file in it cannot be found, and a copy at the directory root is never read in its place.`**
The member's `data/` exists, but the app is not allowed to list it. It will not fall back to a file at the folder root, which is often an older copy. Fix the folder's permissions. The member shows as `blocked: unreadable` until then.

**`No input data file found in <name> (looked in data/ and the directory root).`**
Shown by *Validate YAMLs* and in the Project Report when a member has a config but no data. Add the data file.

**`No worm plate workbook (.xlsx) in <name>'s data/ folder yet.`**
The same, for a member that reads worm data: its Project's **Data** is Worm plate workbook, or its own config says `input.format: worm`. Copy the experiment's workbook into its `data/`.

**`<workbook>: the About sheet's Start Date, '11/302026', is not a date, so Day 0 is unknown: write it as m/d/yyyy, such as 11/30/2026.`**
A worm plate workbook's ages are counted from its About sheet's Start Date and Start Time, and pySurv never guesses one. Correct the cell in the workbook and validate again. The same holds for the messages naming a row of its Data or Design sheet. See [Worm plate workbooks](help:worm-workbooks).

**`No DAM monitor files (Monitor<N>.txt) in <name>'s data/ folder yet.`**
The same, for a member that reads DAM data: its Project's **Data** is DAM monitor files, or its own config says `input.format: dam`. Copy the recording's `Monitor<N>.txt` files into its `data/`. If the member's data is a workbook after all, the Project's Data is wrong: choose **DLife workbook** in **Project design…**.

**Members-table row reading `missing` in the Config column**
That folder holds no `survival_config.yaml`, so it is not a member yet. Double-click it, or use *Initialize existing directory…*, to scaffold one from the Project Defaults. See [The Experiments card — members](help:project-members).

## Reading the data

**`No treatment factor columns found after StartTime in Design sheet`**
The DLife workbook's Design sheet has no factor columns to the right of `StartTime`. Factors are discovered from those columns, so add them.

**`RawData sheet missing columns: [...]`**, or when adding a workbook: **`<file>: RawData sheet is missing AgeH, ...`**, **`<file>: no 'Design' sheet.`**, **`<file>: Design sheet has no 'Chamber' column.`**
The workbook is not in DLife layout. The Design sheet needs `Chamber`, `SampleSize`, `StartTime` and factor columns after `StartTime`. RawData needs `AgeH`, `Chamber`, `IntDeaths` and `Censored`. See [Input data formats](help:data-formats).

**`Long-format CSV missing columns: [...]`**
The time or event column named in `input:` (default `Age` and `Event`) is not in the CSV. Rename the columns or set `time_col` / `event_col` in [the input: section](help:config-input).

**`Event column must contain only 0 and 1 values.`**
Use 1 for a death and 0 for a censored individual.

**`No factor columns found in CSV. Specify factor_cols explicitly.`** / **`Factor columns not found in CSV: [...]`**
The CSV has no columns besides time and event, or `factor_cols` names columns the file does not have.

**`Wide format requires exactly 2 factor names.`** / **`A wide-format CSV needs input.col_mapping, or input.factor_levels …`** / **`Could not infer complete wide mapping from column names. ... Provide explicit col_mapping.`**
A wide-format CSV needs `factor_names` (two of them) and either `factor_levels` with column names the app can parse, or an explicit `col_mapping`. See [the input: section](help:config-input).

**`Chamber <id>: RawData records <n> deaths and censorings but its SampleSize is <s> …`** (log, report's Data quality section)
More individuals were scored in that chamber than the Design sheet says were set up. The run uses the recorded count. Correct `SampleSize` or the RawData rows.

**`dam_design.csv: row N: M2-05 has no level of Diet — give it one (such as none where it does not apply), or leave every factor blank if the tube has no fly.`**
A DAM recording's design gives a fly a level of some factors and not others. Every fly needs a level of every factor; a factor that does not apply gets a level such as `none`. A tube with no fly is empty: every factor blank, or no row. Fix it in the Design tab of `pysurv-config`, or in the file. In the Design tab the same thing reads *N tube(s) hold a fly but no level of Diet*. See [DAM activity monitor recordings](help:dam-recordings).

**`dam_design.csv: row N: M2-05 reads Empty for Trt but has a level of Sex — a tube with no fly reads Empty, or nothing, for every factor.`**
`Empty` is the lab's mark for a tube with no fly, so it cannot stand beside a real level. If the tube has no fly, write `Empty` (or nothing) for every factor; if it has one, give it a level of every factor. See [DAM activity monitor recordings](help:dam-recordings).

**`Chamber <id>: in RawData (<n> deaths and censorings) but not in the Design sheet …`** (log, report's Data quality section)
RawData scores a chamber the Design sheet has no row for, so it has no treatment and its flies are not analysed. Add the chamber's row to the Design sheet, or correct the chamber number in RawData.

**`Chamber <id>: SampleSize is blank, so no survivors are assumed …`** (log, report's Data quality section)
With assumed censoring on, survivors are `SampleSize` minus those scored; a blank `SampleSize` gives no number to assume, so N is what RawData recorded. Fill in `SampleSize`.

**`N row(s) dropped: their time or event is blank or not a number.`** (log, report's Data quality section)
Some CSV rows could not be read as an individual. Fix or delete them.

**`Unsupported file type: '.xls'. Expected .xlsx, .csv, or .tsv, or a folder of DAM monitor files (Monitor<N>.txt).`**
Save the file in one of the supported formats.

## Configuration (Validate YAMLs)

**`<file>, line N: not valid YAML — <problem>. (<path>)`**
The file is not YAML at all: often a tab used for indentation ("YAML indents with spaces, never tabs"), an unclosed quote or bracket, or a key missing its colon. Fix that line. A member with a broken `survival_config.yaml` is listed with this problem (and as a `bad config` Blocked Member) while the rest of the Project carries on; nothing runs or saves for that member until it is fixed. A broken `project.yaml` stops the Project opening at all: the Hub shows this message when you select it and keeps the folder selected, so **Validate YAMLs** still reports the line to fix. See [Validating configuration](help:validation).

**`<file>: cannot be read as text — it is neither UTF-8 nor Windows-1252. Save it again as UTF-8. (<path>)`**
The file's bytes are not text in either encoding a config is read in, often a file saved as UTF-16 or a binary file given the config's name. Open it in a text editor and save it as UTF-8. Like a YAML error, it blocks that member only. A config with an accented name saved by Windows Notepad ("ANSI") is read without this message.

**`about.…`** (in Validate YAMLs, as a `warning —` line)
Something odd in the recording's description. No analysis reads `about:`, so nothing needs fixing for a run. See [The about: section and pysurv-config](help:config-about).

**`` `input.format` must be auto, excel, long, wide, worm or dam (got '…'). ``** Fix the value in `input:`.

**`` `input.activity.windows_hours` has [24, 12]: each window is [start, end] in hours from the start of the recording, start 0 or more and end after it. ``** / **`` `input.activity.bin_minutes` must be a number of minutes above 0 (it is 0). ``**
A DAM recording's activity setting is one pySurv cannot use. Write each window as `[start, end]` hours with the end after the start, for example `windows_hours: [[0, 24], [24, 48]]`, and each bin as minutes above 0. Until it is fixed, the run measures activity with the default for that setting. See [Activity](help:analysis-activity).

**`` `exclusions:` must be a mapping, e.g. `{group: default}`. ``** Write `exclusions: {group: <name>}`.

**`Unknown experiment_type '…'. Known types: standard_lifespan, starvation, or omit the key.`** Remove the key or correct it. A config with no `experiment_type` is a Standard Lifespan. See [Experiment Types](help:experiment-types).

**`` `global.assume_censored` must be true or false. ``** / **`` `global.min_n_per_chamber` must be a non-negative integer (0 turns the check off). ``** Fix the value in [the global: section](help:config-global).

**`` `omit.analyses` names '…', which no run produces. Known: … ``**
A misspelt id in `omit:` would leave nothing out without telling you. Use one of the listed ids, or tick and untick the box in the Hub, which writes the id for you. See [The omit: section](help:config-omit).

**`Focus '<F>' names no factors — give` `factors:` `at least one factor with its levels.`**
**`Focus '<F>': factor '<x>' lists no levels.`** / **`… lists a level twice.`**
Each Focus needs at least one factor, and each factor a non-empty list of distinct levels.

**`Focus '<F>': reference level '<lv>' is not one of <x>'s levels (…).`** / **`Focus '<F>': reference names factor '<x>', which the Focus does not name.`**
The `reference:` must name a level the Focus keeps, for a factor it names. See [Reference Levels](help:reference-level).

**`Focus '<F>' would write to analysis/plots/, which is reserved for pre-Focus results; rename it.`**
A Focus cannot be named `plots`, `statistics` or `data_output`.

**`Focus '<A>' and Focus '<B>' would write to the same output directory (<slug>); rename one.`**
Two names that differ only in spaces, punctuation or capitals produce the same folder name: Windows and a Mac do not tell `analysis/Males/` from `analysis/males/`. Rename one.

**`project.yaml:` `defaults: focuses:` `is ignored — a member never inherits Focuses.`**
Focuses belong to each member. Remove the block and use *Copy Focuses from…* in the [Focus window](help:focus-window).

**`project.yaml:` `defaults: factors:` `predates Focuses. …`**
An old shared `factors:` block. Members that inherit it become an `Interaction` Focus on their next analysis. Remove it once each member has been analysed.

**`<member> is a … but the Project's type is …`**
Every member must share the Project's Experiment Type. A member that names no `experiment_type` follows the Project's, so the simplest fix is often to delete the member's own line.

**`project.yaml:` `defaults: data_file:` `is ignored — …`**
A `data_file:` names one member's own file, so it is never inherited. Move it into that member's `survival_config.yaml`.

**`<member> reads <file>, but the Project's data is DAM monitor files: …`** / **`` <member>: `input.format: worm` (its own, or its Project's Data), but <file> is not a worm plate workbook … ``**
The Project's **Data:** says one kind of data and this member holds another. Put the right data in the member's `data/`, or change **Data:** in **Project design…**. See [project.yaml and Project Defaults](help:config-project).

## Focuses

**`Focus '<F>' is blocked:` followed by reasons**
The Focus cannot run as declared, and nothing was written. The reasons say which of these applies:

- *names factor/level '…', which the data file does not contain … — rename it to '…'?* The Focus is **stale**: the Design sheet changed. Use *Fix selected…* in the Batch preflight, or edit the Focus.
- *treatment '…' is in the data file but has no individuals once exclusions are applied.* The active Exclusion Group (or the workbook's chamber flags) removed every chamber of that cell. Change the Exclusion Group or drop that level from the Focus.
- *Focus '…' selects no individuals.* Edit the Focus.

See [Analysed, Out of Date, Blocked and Orphaned results](help:focus-status).

**`Focus '<F>' cannot write its results to a folder named <F>: Windows keeps the name <F> for a device, and an experiment must open on every computer. Choose another name for the Focus.`**
A Focus's results go in `analysis/<focus>/`, and Windows cannot make a folder called `Con`, `Prn`, `Aux`, `Nul`, `Com1`–`Com9` or `Lpt1`–`Lpt9`, in any capitals. Pick another name in the Focus window. The run says the same of such a Focus typed into the YAML by hand, before it writes anything. A folder already on disk is taken as it is.

**`<experiment>: no Focus could be resolved — is the data file readable?`**
The config declares no Focus, and the data file could not be read to build Unfiltered. Fix the data file first.

**`<experiment> has no Focus named '<F>'. Focuses: …`**
A script, a `run_in_focuses` list or a command named a Focus this member does not declare. In `run_in_focuses`, an unknown name is logged as `Focus '<F>': not declared here — skipped.`

**`The Focus window could not read this experiment's data:` …**
The Focus window needs the data file to discover factors. Fix the error shown, usually one from *Finding the data file* or *Reading the data* above.

**`Cannot save` (Focus window)**
The set of Focuses fails validation (see *Configuration* above), or **`Two Focuses share a name.`**, or **`Focus '<F>': factor '<x>' is ticked but none of its levels is …`** (tick a level, or untick the factor to pool over it). Correct it. The window stays open.

**`Save blocked Focuses?`** (Focus window)
A Focus still names a factor or level the data file lacks (shown in red in the window). Cancel and untick it, or Save to keep it as written; it stays Blocked until the names match the data.

**`analysis/<new>/ already exists; delete or adopt it before renaming '<old>' to '<new>'.`**
A results folder of the new name is already on disk (often an orphan). Delete or adopt it from the Focus card, then rename again.

**`An experiment needs at least one Focus.`** (Focus window) / **`'<F>' is this experiment's only Focus, and an experiment needs at least one. Create another (New…) before deleting it.`** (**Delete…** on the Focus card) You tried to delete the last Focus.

**`This workbook has no DefinedPlots sheet.`** *Import from DefinedPlots…* has nothing to import. See [Defined Plots](help:defined-plots).

**`This Project has no other member.`** *Copy Focuses from…* needs a second member.

**`Not copied — they would be blocked here or clash by name:` …**
Each listed Focus either names a factor or level this member's data file lacks, has a treatment this member's active exclusions would empty, or has a name a Focus here already uses. Copy the others, then create the rest by hand.

**`There are no orphaned results to adopt — pre-Focus results record no Focus, so they are never adopted.`**
Only folders left by a deleted or hand-renamed Focus can be adopted. Old pre-Focus results can only be deleted.

**`Every Focus already has results — create or rename one first.`** / **`Focus '<F>' already has results.`**
Orphaned results can only be adopted by a Focus with no results folder of its own.

**`N individual(s) have no recorded level of <factors> and belong to no treatment — outside this Focus.`** (log)
Some individuals have a blank level for a factor the Focus names. They are not analysed. Fill in the Design sheet or CSV if they should be.

## "Why is this missing?"

**The *Interaction analyses* box is not on the Analyze panel.** The Active Focus varies fewer than two factors, so the interaction analyses are not offered. Vary a second factor, or make a Focus that does. See [Focus Shape](help:focus-shape).

**The Activity analysis and its figures are not on the Analyze and Plots panels.** They are offered only for a [DAM recording](help:dam-recordings): a DLife workbook or a CSV holds no movement. They are not listed as *Not offered* either, since no Focus of such data could have them.

**The Activity over time line stops before the end of the recording.** It is drawn only while three or more of a treatment's flies are alive through a whole bin; the CSV `activity_over_time_<focus>.csv` still has every bin. See [Activity over time](help:plot-activity-over-time).

**A box is greyed out.** Hover over it. *Not applicable to Focus …* means the data cannot compute it (for example a crossing gap, or only one populated treatment). *Draws from Pairwise hazard ratios* means the forest needs that analysis ticked.

**`Not applicable — <item>: <reason>`** in the log, or a *Not applicable to this Focus* table in the report: the item was relevant but the data could not support it. See [Not Applicable and Left Out](help:not-applicable).

**`Left out — <item>: unticked in the Hub (…)`**, or a *Left out of this run* table: the box is unticked, so it is in `omit:`. Tick it and re-run. An earlier copy of a left-out figure or table is deleted on purpose.

**A Defined Plot is never drawn.** It is drawn only for a Focus that pools over nothing and contains every listed treatment the data has. For other Focuses it is silently not relevant. If it is relevant but a treatment is missing, the run records it as Not Applicable with the missing labels. A plot whose labels are not full treatments of the file (the wrong number of `/` parts), or name nothing the file contains, is recorded as Not Applicable under every Focus. See [Defined Plots](help:defined-plots).

**A Focus's section in the Project Report shows no results.** The Focus is not analysed, Out of Date or blocked, and the section says which. Re-run the Focus (or fix it) and rebuild the report.

**A treatment reads `not fitted: …` in the parametric AFT table.** It has fewer than 5 individuals or fewer than 2 deaths (`only N individual(s)`, `only N death(s)`), or that model family failed to converge (`fit failed: …`). The other treatments and families are unaffected. See [Parametric AFT models](help:analysis-parametric-aft).

**Data quality says "This run recorded only the count" of excluded chambers.** The Focus was analysed by an earlier version, whose Run Summary saved how many chambers were excluded but not which. Re-run the Focus to have them listed by id.

**A median's upper confidence limit (`median_ci_hi`) is blank.** The upper edge of the KM confidence band never fell to 50%, so the limit is "not reached". The median itself can still exist. See [Summary statistics](help:survival-summary).

**A Focus reads `out of date` and I changed nothing in its definition.** Out of Date also notices an edited data file, a change to the chambers the active group lists (within that Focus), a change of `assume_censored`, and boxes ticked or unticked on the Analyze or Plots panels. The reason is in the tooltip. Re-run the Focus. See [Analysed, Out of Date, Blocked and Orphaned results](help:focus-status).

**`Pre-Focus results in analysis/ — never adopted and never replaced by a re-run; Delete… removes them.`** Results from before Focuses existed are still in bare `analysis/`. A re-run writes new results under `analysis/<focus>/` and leaves the old ones in place. Delete them with **Delete…** → *pre-Focus results* on the Focus card.

## Scripts and Batch Runs

**`Step N uses action '<x>', which a Standard Lifespan does not provide. Available: …`**
A typo or unknown action. This is a hard error: the script refuses to start, and in a Batch Run that Project is counted as failed while the Batch continues. A real action that merely does not fit the Focus is *Not Applicable* instead. See [Script action reference](help:script-actions).

**`Step N has no action.`** Give the step an action, or delete it.

**`Step N is not written as a mapping: 'run_analysis' …`** The step is a bare word. Write it `- action: run_analysis`, with each setting on its own line below it.

**`Step N (<action>): '<setting>' is not one of its settings (…)`** A misspelt or made-up setting. The message lists the action's settings; correct the name, or delete the line. It used to be ignored without a word, so the step ran with its default.

**`Step N (<action>): '<setting>' must be a number, not 'abc'`** (or *one of svg, pdf, png*, *true or false*, …) The value is not of the setting's kind, or not one of its choices. Correct it in the Script Editor, whose form offers only what the setting takes.

**`Step N (<action>): '<setting>' is required (…)`** The step cannot run without it: `script` on `run_in_experiments`, `factor` and `value` on `filter`.

**`The script has no steps.`** Add a step, or delete the script.

**`… has two Project Scripts named 'batch': rename one in the Script Editor …`** (or *two Experiment Scripts*) Two scripts in one file share the name being run, and which one ran used to depend on its place in the file. Rename one. In a Batch Run that Project is counted as failed; under `run_in_experiments`, two in a member's own `scripts:` fail that member, and two in the Project's `experiment_scripts:` stop the step.

**`apply_exclusions: no Exclusion Group named 'x' in remove_chambers.csv (groups: …)`** The group is mistyped, or was never saved. Use a name the message lists, or save the group on the QC panel first.

**`run_in_focuses appears more than once; …`** Keep only one `run_in_focuses` step.

**`run_in_focuses can only run inside an Experiment Script — …`** The step was used where it cannot split the script (for example as a one-off action).

**`<member>: script '<name>' cannot run as a Standard Lifespan:` …** The Experiment Script that `run_in_experiments` named has invalid steps, so the Project's run stops there.

**`batch.yaml, line N: not valid YAML — … The batch is listed but cannot run until batch.yaml is fixed.`** The Batch folder's `batch.yaml` does not parse. Its Projects are still found and listed, but **Run batch** refuses, and choosing a script in the picker is not saved, until the file is fixed: its designated script and central `project_scripts:` are unknown, and writing to it would replace your file. Fix the line, then click **Rescan**, which re-reads `batch.yaml`.

**`Not saved — <file> could not be read, so it was not overwritten`** (Script Editor). The `survival_config.yaml` or `project.yaml` you are editing no longer parses — perhaps it was edited by hand while the editor was open. Fix the file; the editor never writes over one it cannot read.

**`[<member>] no Experiment Script named '<name>' — skipped.`** / **`<member>: not a member of this Project — skipped.`** The script name or an `only:` entry in `run_in_experiments` does not resolve. That member is counted as failed.

**`No Experiment Script named '<name>'.`** / **`No Project Script named '<name>'.`** The chosen script no longer exists in the config.

**`Project validation failed:` …** The `validate_project` step found problems. They are the same ones *Validate YAMLs* shows.

**`<action>: no data loaded — add a 'Load data' step first.`** Add a *Load data* step before steps that need data.

**`Select a directory that holds Projects first.`** / **`No Projects checked — check at least one row.`** A Batch Run needs a folder containing Projects and at least one checked Project in the preflight. See [Batch runs](help:batch-panel).

## Projects and members

**`<folder> is not a Project — no project.yaml. Create one with the Hub's Create/Load card.`** Open a folder that has a `project.yaml`, or initialize one.

**`'<name>' already exists. Use 'Initialize existing directory…' …`** *Create experiment…* makes new folders only. Use Initialize for a folder you already have.

**`'<name>' is already in this Project. Use 'Initialize existing directory…' …`** *Add directory…* copies folders in from **outside** the Project.

**`Every directory in '<project>' already has a survival_config.yaml. …`** Nothing to initialize. Use *Create experiment…* for a new member.

**`'<name>' cannot be a member's folder name: it holds ":", which Windows does not allow in a name, and a Project must open on every computer. …`**
A new member's folder must be one Windows can make, because a Project made on a Mac or on Linux is opened on Windows too. Windows does not allow `< > : " / \ | ? *` in a name, drops a space or a dot at its end, and keeps the names `CON`, `PRN`, `AUX`, `NUL`, `COM1`–`COM9` and `LPT1`–`LPT9` for devices (*Windows keeps the name … for a device*). Choose another name. When the name comes from a workbook (*Add experiment…*, *Reference data file…*), rename the workbook first: a Mac shows a `:` in a file name as `/`, so a workbook called `Females/20x` in the Finder is `Females:20x.xlsx`. A folder already on disk is taken as it is.

**`'<name>' cannot be a new folder's name: … and a Project must open on every computer. Choose another name.`**
*Create project…* makes the folder you typed, and it must be one Windows can make, for the same reasons. A folder already on disk is taken as it is.

**`'<file>' cannot be copied into the Project: … Rename the file and add it again.`**
*Add data file…* copies the workbook into the member's `data/` under its own name, which Windows must be able to open. Rename it (on a Mac, a name shown with a `/`), then add it again.

**`<folder> has no data/ subdirectory.`** / **`No .xlsx file in <folder>/data.`** *Add directory…* expects an experiment folder with a workbook in `data/`.

**`Create or select a Project first — a member's defaults are inherited from its project.yaml.`** Member actions need a Project selected.

**`No reports yet — run Project report first.`** Build the Project Report before viewing it.

**`A task is already running.`** Wait for the current task to finish (watch the log).

**`Load an experiment first.`** Double-click a member in the Project panel's members table, or select a standalone experiment folder.

## A file open in Excel

Windows will not let a program write a file that Excel, or a PDF reader, has open. Close the file and try again.

**`✘ <task> failed: <file> could not be written: it may be open in another program, such as Excel. Close it and run again. — see the log above for details.`** (Windows)
A task stopped at a file it could not write. Close that file in Excel, or whichever program has it open, and run the task again.

**`Nothing was written: <files> in <folder> cannot be written over. Close them in Excel, or whichever program has them open, and run again.`**
A result of this Focus (a table in `data_output/` or `statistics/`, a figure, or its Run Summary) is open in another program, or is read-only. The run stops before it writes anything, so the folder still holds the last run's results, all of a piece. Close the file and run again.

**`analysis/<old>/ could not be renamed to analysis/<new>/ (…). Close any of its files open in Excel or another program, and try again.`**
Renaming a Focus moves its results folder, and Windows will not rename a folder while one of its files is open. The folder is left as it was. Close the file and save the Focuses again.

**`<file> cannot be moved (…). Close it in Excel, or whichever program has it open, and add it again; nothing was moved.`**
*Add experiment…* moves a workbook that lies loose in the Project into the new member's `data/`, and Windows will not move a workbook Excel has open. Close it and add it again.

**`Exclusions not saved`** (Chamber QC viewer)
`qc/remove_chambers.csv` could not be written, usually because it is open in Excel. The chambers you clicked are kept, and the viewer stays open. Close the file and save again.

**`The PDF report … could not be written (…); writing the Markdown only.`** (log)
The report's PDF is open in a PDF reader. The Markdown report is written; close the PDF and run the report again.

## Still stuck? Ask Claude

Press **Chat with Claude…** at the top of the Lab Hub and tell Claude what you were doing and the message you saw, word for word. Claude reads the lab's help and guides, explains what the message means and what to do next, and does the work with you, asking for your folder when the work needs one. It asks before it saves anything, and it never changes anything already filed or writes in the Lab Data Store. A Chat needs Claude Code on the computer, signed in to your own Claude account (see the Lab Hub's help, *Chat with Claude*). If it does not help, ask the person who looks after the lab's software.

## See also

- [Analysed, Out of Date, Blocked and Orphaned results](help:focus-status)
- [Not Applicable and Left Out](help:not-applicable)
- [Validating configuration](help:validation)
- [Input data formats](help:data-formats)
- [The Batch preflight](help:preflight)
- [Glossary](help:glossary)
