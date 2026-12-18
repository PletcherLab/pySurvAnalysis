# A starvation assay is its own Experiment Type, analysed in hours

Amends ADR-0011, which left **Standard Lifespan** as "the general case and
the only type". It stays the general case; it is no longer the only one.

## Context

The lab records starvation assays on the same DLife rig as lifespans: the
same workbook, the same Design and RawData sheets, chambers of flies scored
until they die. The difference is the time scale. A starved fly lives hours
to a few days, so its survival is read and drawn in hours, where a lifespan's
is read in days.

An Experiment Type already describes the data source, the time unit
included (ADR-0011), and a Project enforces its type across members
(ADR-0001). A starvation member bound into a lifespan Project would put
hours beside days in one report.

## Decision

**Starvation** (`experiment_type: starvation`) is a second Experiment Type,
a subclass of Standard Lifespan. It inherits everything: input shape,
censoring default, quality criterion, Plot Set, Analysis Set, report
sections, script actions and validation. It differs only in:

- its default `time_unit: hours` and `time_label: Age (hours)`;
- the words it uses for itself: its description, the report's opening
  paragraph and the AI narrative's instructions call it a starvation assay,
  not a lifespan.

A config with no `experiment_type` is still a Standard Lifespan, and Standard
Lifespan stays first in the Project editor's list. Differences starvation
needs later (other figures, other analyses) are overridden on its class.

## Considered alternatives

- **A Standard Lifespan with `time_unit: hours` in the Project Defaults.**
  Rejected: nothing would say the experiment is a starvation assay, so the
  report and the narrative would call it a lifespan; nothing would stop a
  lifespan member joining a starvation Project; and the next difference
  between the assays would have nowhere to go.
- **A type of its own, not a subclass.** Rejected for now: a copy of
  Standard Lifespan's Plot Set and actions would drift from it unnoticed. The
  subclass shares them until a difference is decided.

## Consequences

- The Project editor's **Experiment type** list offers Standard Lifespan and
  Starvation. Changing the type changes the *Global* fields to the new
  type's defaults, except a value the person set, which is kept.
- A Starvation member cannot join a Standard Lifespan Project, nor the
  reverse. That check could not fail while there was one type.
- No existing config changes: each one names `standard_lifespan`, a retired
  key, or none.
- LabData recognises a DLife workbook by its sheets and never reads
  `experiment_type`, so the shared contract is unchanged. If it is to file
  starvation assays apart from lifespans, `experiment_type: starvation` is
  where pySurv says which a recording is.
