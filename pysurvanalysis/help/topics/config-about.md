# The about: section and pysurv-config

A lifespan recording's folder can say what the recording is, in your own words: why it was run, who ran it, the flies, the protocol, and what each level of each factor means (`mDilp` is which cross, `20x` is which density). That description goes in an optional `about:` section of the folder's `survival_config.yaml`.

**No analysis reads it.** No number, figure, Focus, Run Summary or "re-run needed" verdict depends on the section. It is never printed on a report and never sent to an AI provider. A config without it behaves exactly as before. Every field is optional, and so is the section.

The design itself is not described here: the factors and levels are the workbook's, read from its Design sheet (see [Input data formats](help:data-formats)). The About only says what they mean. A DAM recording brings no design, so for one the window's **Design** tab is where it is typed (see below and [DAM activity monitor recordings](help:dam-recordings)).

## The section

```yaml
about:
  run: R-20261127-scott-01        # written by a catalogue; shown, never typed
  title: Lifespan on two diets, replicate 1
  purpose: Whether InR knockdown changes the response to dietary restriction.
  experimenter: scott
  series: diet-inr-2026
  organism: Drosophila melanogaster
  sex: [mixed]                    # female, male, hermaphrodite or mixed
  genotype: mixed                 # a lab genotype (GEN-0012), or mixed
  age_at_start: 2-3 days
  protocol: {name: DLife lifespan, version: "4", link: https://example.org/dlife}
  notes: Incubator 3; food changed every 2-3 days.
  factors:
    Genotype:
      kind: genotype               # genotype | treatment | diet | condition | sex | other
      levels:
        wCS: w1118 (Canton-S background)
        mDilp: Dilp2-3-5 deletion
    Diet:
      kind: diet
      levels:
        AL: 15% SY
        DR: 5% SY
```

| Field | What it holds |
|---|---|
| `title` | One line. Up to 60 characters fit on one line in a list of recordings; a longer title is still saved, with a warning. |
| `purpose`, `notes` | Free text. |
| `experimenter`, `series`, `organism`, `age_at_start` | A word or a short phrase. A series names recordings that belong together. |
| `sex` | One word: `female`, `male` or `hermaphrodite` when every animal is that sex (worms are usually hermaphrodites), or `mixed` when the recording holds more than one sex. With a Sex factor in the Design sheet the sex is `mixed`, and the factor's levels say which chambers are which; a chamber housing both sexes is a level of that factor, described under `factors`. It is written as a list of one, `[mixed]`. An older file's `[female, male]` reads as `mixed`. |
| `genotype` | `genotype` is the flies' genotype: one from the lab's list, by its ID such as `GEN-0012`, or `mixed` when the recording holds more than one. Opened from the Lab Hub, the About's **Genotype** box offers the lab's list; otherwise type the name. `mixed` needs a Genotype factor of two or more levels in the design, which says which chambers are which, and the About fills it in when the design has one. A Genotype factor of one level is flagged: give that genotype here instead, and take the factor out. |
| `protocol` | `name`, `version` and `link`. Plain text reads as the name. |
| `factors` | For each factor of the workbook: its `kind`, and a few words for each level. A level's entry may also be a mapping whose `definition:` is that text. |
| `run` | The recording's id in the catalogue that filed it. Written by the catalogue only. |

A catalogue that files the recording, such as the lab's labdata, may rewrite the section afterwards to match its own record. It adds `run:` and, inside a level's mapping, keys such as `term:`, `label:` and `role:`. pySurv keeps every key it does not edit, and every writer in the app writes back the section the file holds at that moment, never an older copy it read earlier.

## pysurv-config: the About Editor

Open a recording folder with:

```
uv run pysurv-config path/to/recording
uv run pysurv-config path/to/recording --person scott   # for a person, as the Lab Hub opens it
```

The folder holds a DLife workbook, a [worm plate workbook](help:worm-workbooks) or a [DAM recording](help:dam-recordings)'s monitor files at its root or in `data/`, or names its data with `data_file:`. It does not need a `survival_config.yaml` yet. You can also pass the workbook itself, or start with no path and use **Open folder…**. The recording folder is the one whose root holds the config: given the workbook in `data/`, or the `data/` folder itself, the editor opens the folder above it, because a config inside `data/` is never read. If it finds one there, left by an earlier save, it says so; when the root has no config yet, it shows that copy's About so that **Save** writes it to the root. The copy in `data/` is left for you to delete.

**Opened for a person.** The lab's Lab Hub opens the About Editor for whoever is using it, by their lab handle: `--person HANDLE`, before or after the folder, or else the environment variable `LABHUB_PERSON`. The title then says whose window it is (*pySurv — About Editor · scott*) for as long as it is open. A recording whose About names no experimenter starts with that handle in **Experimenter**, in the same way as the three lab defaults below: it is saved only with the rest of the About, once you have edited something, and you can clear it to name nobody. An experimenter the file already names is kept. Opened without a person, the editor is as it always was; the Hub's **Edit About…** opens it without one.

The window has two tabs.

- **About** holds the fields above. Three are already typed in when the file gives none, because they are what the lab's lifespans almost always are: **Organism** *Drosophila melanogaster*, **Age at start** *2-3 days old* and **Protocol** *DLife Lifespan*. Change or clear them as needed. A worm plate workbook starts instead with **Organism** *Caenorhabditis elegans*, and the title and notes from its About sheet's Experiment Name and Notes, where the file gives none; no age or protocol is typed in for it. They are saved only with the rest of the About, once you have edited something; a folder you open and close untouched gains nothing. **Sex** is one of *female*, *male*, *hermaphrodite* or *mixed* (worms are usually hermaphrodites; a worm plate workbook starts with none chosen); click the chosen one again to clear it. When the workbook has a factor named Sex, or the About gives a factor the kind *sex*, *mixed* is chosen for you where the file says nothing, and the form says why. A file that lists more than one sex shows as *mixed*, and is rewritten as `[mixed]` only when you save an edit. A word that is not a sex (such as `mated`) is kept beside the choice. The title shows its length against 60. `run:` is shown when present and cannot be typed. Under *Factors and levels* there is one row per factor of the workbook for its kind, and one row per level for what it means. A factor or level the file describes that the workbook lacks has no row; it is kept as it is and listed under *Checks*.
- **Design** shows what the workbook says, read-only: the data file, its factors and their levels in the order the Design sheet first lists them, each chamber with its sample size and levels, and the chambers its ChamberFlags sheet excludes. A workbook whose PrivateData sheet says the lifespan is not finished (`IsCompleted` is 0) is flagged here. For a worm plate workbook the rows are its plates, with their starting worms when its Design sheet has a Worms column. For a folder of DAM monitor files the tab is an editor instead: the factors and their levels, then each monitor's tubes, assigned a range at a time, or **Import design…** from a CSV or Excel file of the same shape, such as the lab's ExpDesign. Save writes them as `dam_design.csv` beside the monitor files. The About's factor rows follow what is typed. A `dam_design.csv` that cannot be read is said there and never overwritten.

**Start from another recording…** fills in what recordings of one series share, from another recording's `survival_config.yaml`: the experimenter, the series, the organism, the sex, the genotype, the age at start, the protocol, and each factor's kind and each level's whole entry, for the factors and levels this workbook has. The title, the purpose and the notes stay this recording's own, and `run:` is never taken. A value typed in for you (a lab default, or your handle as the experimenter) counts as this recording's: the other recording's value replaces it where that recording gives one. Nothing is written until you save.

**Save** writes the `about:` section and nothing else in the config, and a DAM recording's `dam_design.csv` when its design was edited. Every other key of the file (`focuses:`, `scripts:`, `exclusions:`, `omit:`, `global:` and any other) is taken as it is on disk at that moment and kept. A folder with no config gets a `survival_config.yaml` holding `about:` alone. A field left blank is not written, and if every field is blank there is no `about:` at all. Saving with nothing changed writes nothing.

If the file changed on disk since the window read it (a catalogue rewrote the description, or the Hub saved a Focus), **Save** says so, names the sections that differ, and offers **Reload from disk** (your edits in the window are lost and nothing is written), **Overwrite** (the About from the window, every other section as it is now) or **Cancel**, the default.

The editor never loads the folder as an experiment, so it never creates `analysis/`, `qc/` or any other file. It edits only the config: the workbook is never written.

## From the Hub

- Right-click a member in the Project panel's members table and choose **Edit About…**, or select it in *Experiment configs…* and press **Edit About…**. Either opens pysurv-config on that member's folder. A member with no About opens with blank fields, apart from the three lab defaults described above.
- **Copy config from…**, offered after **Create experiment…**, copies another member's config into the new one. Of its `about:` only the shared part comes along: never the title, the purpose, the notes or `run:`. Its factors and levels are limited to the new member's workbook when that can be read.
- **Reference data file…** writes no About into the member. A recording described in its own folder keeps that description there; each analysis that reads it holds its own config, with its own Focuses.

An About belongs to one recording. A Project's `defaults:` never carries one (an `about:` written there is ignored, with a warning), and no member inherits it.

## Warnings, never errors

Nothing in `about:` stops a load, a save or a run. What is odd about it is a warning, listed by **Validate YAMLs**, the command line's `run`, and the editor's *Checks*:

| Warning | Meaning |
|---|---|
| `about.title is 72 characters; keep it to 60 …` | The title will not fit on one line of a list. |
| `about.<field> should be text` | A list or a mapping where a line of text belongs. |
| `about.factors.<factor>.kind is 'strain'; expected one of …` | Use one of the six kinds. |
| `about.factors names '<factor>', which is not a factor of the data file` | The workbook has no such factor. Check the spelling against the Design sheet. |
| `about.factors.<factor> describes level '<level>', which is not a level of <factor> in the data file` | The workbook has no such level. |
| `about: members describe <factor> '<level>' differently (…)` | Two members of a Project say different things about the same level. Their Focus sections sit side by side in the Project Report under the same name, so a reader would take them for one. |

When the workbook cannot be read, the section is still checked, but no factor or level is called undeclared.

## Text encoding

A `survival_config.yaml` is read as UTF-8, with or without a Byte Order Mark. A file saved by Windows Notepad in its older "ANSI" encoding (Windows-1252), say with an accented name in `purpose:`, is read too. Every save writes UTF-8. A file that is neither stops with an error naming the file.

See also: [survival_config.yaml reference](help:config-experiment), [The Experiments card](help:project-members), [Validating configuration](help:validation).
