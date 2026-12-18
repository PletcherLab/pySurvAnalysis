"""Starvation — a Standard Lifespan whose flies die within hours (ADR-0015).

The same DLife census workbook, read the same way: chambers of individuals
scored to death, assumed censoring on, the full survivorship battery and the
Factorial Battery for a Focus that crosses factors. What differs is the time
scale. A starved fly lives hours to a few days, so its ages are analysed and
drawn in hours unless the config says otherwise. The report and the AI
narrative call it a starvation assay rather than a lifespan.

Everything else is Standard Lifespan's, inherited, so the two cannot drift
apart by accident. A difference starvation needs later is overridden here.
"""

from __future__ import annotations

from .standard import StandardLifespanType


class StarvationType(StandardLifespanType):
    key = "starvation"
    label = "Starvation"
    description = (
        "A census-scored starvation assay (DLife workbook): chambers of "
        "individuals kept without food and scored to death, with unaccounted "
        "individuals treated as censored. Analysed as a Standard Lifespan, "
        "with ages in hours."
    )

    default_global = {
        **StandardLifespanType.default_global,
        "time_unit": "hours",
        "time_label": "Age (hours)",
    }

    def report_intro(self) -> str | None:
        return (
            "Survival of a census-scored starvation cohort. Curves are "
            "Kaplan-Meier estimates over individuals; individuals unaccounted "
            "for at the final census are right-censored unless that policy is "
            "switched off in the experiment's configuration."
        )

    def ai_summary_prompt(self) -> str:
        return (
            "Summarize this starvation-resistance experiment for a research "
            "audience. State the median and mean survival time under "
            "starvation per treatment, in the time unit given, describe how "
            "the survival curves differ, and report which log-rank comparisons "
            "reached significance. If a factorial model is given, state the "
            "main effect of each factor and whether the interaction term was "
            "significant; its coefficients are relative to each factor's "
            "reference level. Summarize only the numbers given to you — never "
            "compute, infer, or speculate beyond them."
        )
