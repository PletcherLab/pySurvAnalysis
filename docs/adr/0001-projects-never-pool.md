# A Project binds independent analyses; it never pools them

pySurvAnalysis takes its Batch → Project → Experiment structure from
PyTrackingAnalysis, but rejects that app's central premise: there, a Project is
a set of replicates of one design and its whole point is the Combined Analysis
(stacked summaries, pooled tests, a linear mixed model over an experiment
random effect). Here a Project's **Member Experiments** address one question in
slightly different ways, so pooling them would be scientifically meaningless.
We therefore keep the structure and delete the combining: no combined summary
CSVs, no pooled statistics, no mixed model, no pooled figures. The **Project
Report** is one bound PDF whose body is an independent section per member,
built from that member's own saved analysis outputs, preceded by a member
inventory and an explicit divergence note — because divergence between members
is now legal, and therefore the thing a reader most needs told.

## Consequences

- `project.yaml`'s design authority is demoted to **Project Defaults**: a seed
  and template for member configs, with exactly one hard cross-member
  validation — all members share an **Experiment Type**, because the type
  selects the analyses, the Plot Set and the report sections. Differing
  factors, levels, treatments and chamber counts are legal and merely reported.
- A member that has not been analyzed yields a "not analyzed" section; the
  report never silently analyzes on the user's behalf.
- The only cross-member synthesis anywhere in the app is prose: the AI
  narrative's closing paragraph, explicitly captioned as qualitative and
  non-statistical.

## Amended 2026-12-11: one optional test across experiments

The Lab Hub's plan for the Experiment as a factor
(`../PletcherLabHub/docs/PROJECT_REPLICATES_PLAN.md`, decision 11, okayed by
Scott on 2026-12-11) gives each lab app one option, "Treat each experiment as
a factor". The other apps pool their experiments and gain the experiment as a
fixed effect. pySurv still never pools: no curve, life table, summary or
figure combines members, because a Kaplan–Meier curve has no simple corrected
form. What changed is that a Project may now compute **one statistic across
its members**, when it asks to:

- **The option** is `experiment_factor:` at the top of `project.yaml`, **off
  by default**, since Projects whose lifespans share a design are rare here.
  It is the Project's own choice and no member inherits it, so turning it on
  puts no member's results Out of Date. It is set in **Project design…**.
- **The step** is *Test across experiments* (`test_across_experiments`, a
  Project Script action and a button on the Project's Actions card). For each
  Focus that two or more members declare under one name, varying the same
  factors, it runs a **log-rank test stratified by experiment** and a **Cox
  model with the experiment as strata** and the treatment as its only
  covariate. Each experiment keeps its own baseline hazard: only treatments
  within an experiment are compared, and the evidence is summed across
  experiments. Whether the treatment's effect differs between experiments (a
  treatment-by-experiment likelihood-ratio test) is reported as a warning,
  never built into the model.
- **When it cannot run** — the Project holds one experiment, no Focus is
  shared, or each experiment holds treatments no other holds (pyLabKit's
  `why_not`) — it says so and tests nothing.
- **Where it writes:** the Project's own `analysis/` folder,
  `across_experiments.json` with `across_experiments_tests.csv` and
  `across_experiments_hazard_ratios.csv`. Nothing is written into a member.
- **The Project Report** gains a section, *Across experiments*, read from
  those files like every other section: not shown when the step has not run,
  and not shown when a member's data, Focus, exclusions or censoring changed
  since (the Out of Date rule). With the option off, the report is as it was.

The last consequence above is therefore no longer the only cross-member
synthesis: with the option on, the stratified tests are a second one, and the
report's captions say where it is.
