# Worm plate workbooks

pySurv reads the lab's template for *C. elegans* survival experiments: a workbook (`.xlsx`) recording plates of worms censused by date and time. It recognises one by what it holds, whatever the file is called, and then analyses the worms like any other cohort: Focuses, every analysis and figure, reports, Projects and Batch runs.

## The workbook

| Sheet | What pySurv reads |
|---|---|
| `About` | Labels in column A, values in column B: `Experiment Name:`, `Notes:`, `Start Date:` and `Start Time:`. The start is **Day 0**. |
| `Design` | One row per plate: `Plate`, then one column per factor (such as `Genotype`, `Color`). |
| `Data` | One row per plate per census: `Date`, `Time`, `Plate`, `Dead`, `OtherDead`, `Censored`. |

```
Date        Time     Plate  Dead  OtherDead  Censored
11/30/2026  12:00pm  1      0     0          0
12/4/2026   12:00pm  1      0     0          0
12/11/2026  12:00pm  1      4     1          0
```

- **Every column of the Design sheet after `Plate` is a factor**, discovered as a DLife workbook's are. Its levels are listed in the order the plates first give them, so put the control plates first if the control should be the Reference Level.
- **Starting counts are optional.** A Design column called `Worms` (or `N`) gives each plate's worms at the start. It is not a factor. With it, the worms a plate never scores are censored at its last census (`global.assume_censored`, on by default, as for a DLife workbook's `SampleSize`). Without it, a plate's N is the worms its censuses score, so a lifespan should end with every worm scored as dead or censored.
- Each census's `Dead` die at that census, and its `Censored` are censored there. A worm scored at Day 0 itself was never at risk after the start, so it is left out of the analysis and of N, and the run's Data quality section names its plate.
- Rows that are empty are skipped. Headers ignore capitals and spaces, so `Other Deaths` reads as `OtherDead`. `Time` is optional, but if it is left out it must be left out everywhere, Start Time included; ages are then whole days.

## Day 0 and ages

Every age is counted from Day 0, the About sheet's Start Date and Start Time, and converted into `global.time_unit` (days for a Standard Lifespan; see [The global: section](help:config-global)). A census at 12/4/2026 12:00pm, from a start at 11/30/2026 12:00pm, is 4 days.

pySurv never guesses an age. Each of these stops the experiment, in **Validate YAMLs** and in a run, with the fix:

- a Start Date that is not a date, such as `11/302026` (write it as m/d/yyyy: 11/30/2026);
- a census Date or Time that cannot be read, a census before Day 0, or a count that is not a whole number of worms (each named by its row);
- a Start Time with censuses that have no time, or the other way round;
- a plate twice in the Design sheet.

A plate in the Data sheet but not in the Design sheet has no treatment, so its worms are not analysed. A plate in the Design sheet that is never censused is not analysed either. The run says so in both cases.

## Other deaths

`OtherDead` counts worms lost to other causes: bagging, rupture, crawling off the plate. By default they **count as deaths**, combined with `Dead` at their census. They can instead be **censored** at the census they were found at:

- **For one experiment:** in the Hub's QC panel, **Other deaths:** offers *Count as deaths* and *Censor them*. The choice is written to the experiment's `survival_config.yaml` and used by every future run.
- **For a Project:** in **Project design…**, **Other deaths:** sets it for every member that says nothing of its own. It is shown when **Data:** is *Worm plate workbook*.

```yaml
input:
  format: worm
  other_deaths: censored   # or death, the default
```

Changing it makes the results [Out of Date](help:focus-status). The run log, the Run Summary and the report's cover say how many OtherDead worms there were and how they were counted. Each Focus counts only its own plates, so a Focus of one genotype names that genotype's OtherDead worms alone.

## A Project of worm experiments

In **Create project…** (or **Initialize existing directory…**, which proposes it when every member that holds data holds a worm plate workbook), choose **Data: Worm plate workbook**. It is written as `input: {format: worm}` in the Project Defaults, and a member whose `data/` holds no workbook yet is told so: `No worm plate workbook (.xlsx) in <member>'s data/ folder yet.` See [Creating and opening a Project](help:project-create).

## Plates as chambers

Each plate is a chamber, named by its number. Exclusion Groups and the Chamber QC viewer work plate by plate (see [Exclusion Groups](help:exclusions)). The About Editor's **Design** tab lists the plates, with their starting counts when the Design sheet gives them.

## The About

The `about:` section is the same as any lifespan's (see [The about: section and pysurv-config](help:config-about)). Opened on a worm plate workbook, the About Editor starts the organism as *Caenorhabditis elegans*, and the title and notes as the About sheet's Experiment Name and Notes, wherever the config leaves them empty. Like every starting value, they are written when you save.

## See also

- [Input data formats](help:data-formats)
- [The input: section](help:config-input)
- [Censoring policy](help:censoring)
- [Exclusion Groups](help:exclusions)
