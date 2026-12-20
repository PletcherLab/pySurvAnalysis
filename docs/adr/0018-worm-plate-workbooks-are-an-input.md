# A worm plate workbook is an input, read from the lab's template

Follows [ADR-0016](0016-dam-recordings-are-an-input.md): a second kind of data
that is an input format and not an Experiment Type. Decided with Scott on
2026-12-19.

## Context

The lab's nematode work measures *C. elegans* survival on plates: worms on each
plate are censused every few days, and each census counts the worms found
dead, dead of other causes, and lost. Every such experiment is submitted in
one template, an Excel workbook (Scott: "The standard template for which all
experiments will be submitted is an excel sheet"; the first is
`~/Downloads/Data/WormSurvival/Run1/data/TPH1Lifespan.xlsx`):

- `About`: `Experiment Name:`, `Notes:`, `Start Date:`, `Start Time:`, labels in
  column A and values in B. The start is Day 0.
- `Design`: `Plate`, then the factors (`Genotype`, `Color`), one row per plate.
- `Data`: `Date`, `Time`, `Plate`, `Dead`, `OtherDead`, `Censored`, one row per
  plate per census; dates are Excel dates and times text such as `12:00pm`.

It holds no starting count of worms. Scott asked that pySurv recognise it "from
the file type and contents", that the `about:` section be the same as any
survival experiment's, and that OtherDead be combined with the deaths by
default, with run and Project options to treat them otherwise.

## Decision

- **An input, not an Experiment Type.** `input.format: worm` names it, and
  `auto` recognises one by its sheets: `Design` and `Data` and no DLife
  `RawData`, with a Data header naming a date, a plate and the dead. A worm
  lifespan is a Standard Lifespan, in days. The Project dialog's **Data:**
  gains **Worm plate workbook** (`input.format: worm` in the Project
  Defaults), and **Initialize existing directory…** infers it.
- **Ages are counted from Day 0**, the About sheet's Start Date and Start
  Time, to each census's Date and Time, and converted into
  `global.time_unit`.
- **Nothing is guessed** (Scott, 2026-12-19, choosing "Refuse, and say how to
  fix it" over taking the first census as Day 0). A Start Date that is not a
  date (the first workbook's `11/302026`), a census date or time that cannot
  be read, a census before Day 0, a count that is not a whole number, and a
  plate twice in the Design sheet each stop the experiment in Validate YAMLs
  and in a run, naming the sheet, the row and the fix. Times are given
  everywhere or nowhere, the start's included: with none, ages are whole days.
- **OtherDead count as deaths by default; `input.other_deaths: censored`
  censors them at their census** (Scott chose censoring over leaving them out
  of the data, which would take them out of the risk sets before they died).
  The Hub's QC panel sets it for one experiment, the Project dialog for a
  Project; a change makes the results Out of Date, and the Run Summary
  records it under `worm`, with Day 0 and the number of OtherDead worms.
- **A starting count is optional** (Scott chose it over requiring every worm
  to be scored): a Design column named `Worms` (or `N`) gives each plate's
  worms at the start, and the worms a plate never scores are censored at its
  last census under `global.assume_censored`, as a DLife workbook's
  `SampleSize` is. Without it, N is the worms the censuses score.
- **A worm scored at Day 0 itself is left out**, with a warning naming its
  plate: never at risk after the start, it changes no curve or test, and an
  age of 0 is one the parametric (AFT) fits refuse. The first workbook has
  one, a worm censored on plate 5 at the first census.
- **Each plate is a chamber**, named by its number, for Exclusion Groups and
  the Chamber QC viewer.
- **The About is the same.** Opened on a worm plate workbook, the About Editor
  starts the organism as *Caenorhabditis elegans*, and the title and notes as
  the About sheet's Experiment Name and Notes, where the config leaves them
  empty; it does not start the fly's age or the DLife protocol.

## Considered alternatives

- **A "Worm Lifespan" Experiment Type.** Rejected for ADR-0016's reason: the
  type means the time scale and the words, and a worm lifespan's are a Standard
  Lifespan's.
- **Converting the template into a DLife workbook.** Rejected: the lab submits
  the template, and LabData files what was submitted; a second copy could
  disagree with it.
- **Day 0 from the first census when the Start Date cannot be read.**
  Rejected by Scott: right only when the first census is Day 0.

## Consequences

- Everything after the ages is pySurv's as before: Focuses, every analysis and
  figure, reports, Projects and Batch runs.
- LabData does not know the format yet: a worm member is analysed, not filed,
  until LabData adds it. It would read the three sheets; it never reads
  `input:`.
- The first workbook cannot be analysed as it stands: its Start Date is
  `11/302026`. Correcting the cell to `11/30/2026` makes it read: 205 worms on
  8 plates, 16 OtherDead, Genotype (N2, TPH-1) × Color (Blue, Red).
