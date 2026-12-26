"""The Project Report — one bound document, one section per **Focus**.

A Project never pools (ADR-0001), so this binder combines nothing: it reads
each Focus's *saved* analysis outputs and lays them out one after another,
behind a cover carrying the **Focus Inventory** and, when members' data-source
settings differ, the **Divergence Note**. The Focus, not the directory, is the
unit of independent analysis (ADR-0011), so a member whose file holds three
experiments contributes three sections.

One section reads across members, and only when the Project turns it on
(``experiment_factor: true``, ADR-0001 as amended 2026-12-11): **Across
experiments**, the saved results of *Test across experiments* — tests
stratified by experiment, which keep each experiment's own baseline and pool
no curve (:mod:`.across_experiments`).

A declared Focus that has not been analysed yields a "not analysed" section —
the report never silently analyses on the user's behalf. By the same rule it
never silently presents results for something they no longer describe: a
Focus whose saved results predate a change to its definition, its data file
or its exclusions is **Out of Date**, and its section says so instead of
showing them. What a section does show is what the run recorded — the
chambers it excluded, the AFT table, the model warnings — never a stand-in.

Sections are built by the same ``report_builder`` section functions the
per-Focus report uses, fed by :class:`SavedAnalysis` — a read-only view of
``analysis/<focus>/`` shaped like an ``AnalysisResult``. One set of section
builders, two sources.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd
from labkit.report import model as m
from labkit.report.render import render

from labkit.project.experiment import format_p

from . import across_experiments as across
from . import made_with
from . import report_builder as rb
from .domain.focus import FocusOutputs


def section_key(member_name: str, focus_name: str) -> str:
    """How one Focus's section is keyed — in the AI Narrative and the report."""
    return f"{member_name} · {focus_name}"


class SavedAnalysis:
    """One Focus's saved ``analysis/<focus>/`` directory, shaped like an
    AnalysisResult.

    Only the attributes the report sections actually read are provided; each is
    loaded lazily so binding a ten-member Project doesn't read forty CSVs it
    will not use.
    """

    def __init__(self, experiment, focus=None):
        self.experiment = experiment
        self.experiment_type = experiment.type
        if focus is None:
            focus = experiment.active()
        self.focus = focus
        self.outputs = FocusOutputs(experiment.analysis_dir, focus) if focus is not None \
            else None
        self.analysis_dir = self.outputs.root if self.outputs else experiment.analysis_dir
        self.summary_path = self.outputs.summary if self.outputs else None
        self.payload: dict[str, Any] = {}
        if self.summary_path is not None and self.summary_path.is_file():
            try:
                self.payload = json.loads(self.summary_path.read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001 - a corrupt summary reads as "not analysed"
                self.payload = {}

    # ── availability ───────────────────────────────────────────────────────

    @property
    def exists(self) -> bool:
        return bool(self.payload)

    # ── AnalysisResult-shaped attributes ───────────────────────────────────

    @property
    def input_file(self) -> Path:
        return Path(self.payload.get("input_file") or self.experiment.name)

    @property
    def factors(self) -> list[str]:
        return list(self.payload.get("factors") or [])

    @property
    def focus_record(self) -> dict:
        return dict(self.payload.get("focus") or {})

    @property
    def not_applicable(self) -> list[dict]:
        return [dict(i) for i in self.payload.get("not_applicable") or []
                if isinstance(i, dict)]

    @property
    def left_out(self) -> list[dict]:
        return [dict(i) for i in self.payload.get("left_out") or []
                if isinstance(i, dict)]

    @property
    def headline_plot_id(self) -> str | None:
        return self.focus_record.get("headline")

    @property
    def assume_censored(self) -> bool:
        return bool(self.payload.get("assume_censored", True))

    @property
    def exclusion_group(self) -> str | None:
        return self.payload.get("exclusion_group")

    @property
    def excluded_chambers(self) -> set:
        """The chambers the run removed, as saved — empty for a summary
        written before identities were recorded (only the count survives
        there, and no identity is invented for it)."""
        return set(self.excluded_applied() or ())

    def excluded_applied(self) -> list[str] | None:
        """The removed chambers' ids, or ``None`` when the summary predates
        saving them."""
        ids = self.payload.get("excluded_chambers")
        if not isinstance(ids, list):
            return None
        return [str(c) for c in ids]

    def n_excluded_applied(self) -> int:
        ids = self.excluded_applied()
        return len(ids) if ids is not None else int(self.payload.get("n_excluded") or 0)

    def n_excluded_listed(self) -> int:
        listed = self.payload.get("n_excluded_listed")
        return int(listed) if listed is not None else self.n_excluded_applied()

    @property
    def load_warnings(self) -> list[str]:
        return [str(w) for w in self.payload.get("load_warnings") or []]

    @property
    def min_n_per_chamber(self) -> int:
        return int(self.payload.get("min_n_per_chamber") or 0)

    @property
    def small_chambers(self) -> list[dict]:
        return [dict(c) for c in self.payload.get("small_chambers") or []
                if isinstance(c, dict)]

    @property
    def experiment_summary(self) -> dict:
        keys = ("n_total", "n_deaths", "n_censored", "n_treatments", "n_chambers",
                "time_min", "time_max")
        out = {k: self.payload.get(k) for k in keys}
        total, censored = out.get("n_total"), out.get("n_censored")
        if total and censored is not None:
            out["pct_censored"] = round(100.0 * censored / total, 1)
        return out

    @property
    def omnibus_lr(self) -> dict:
        return self.payload.get("omnibus_lr") or {}

    def _csv(self, path: Path | None) -> pd.DataFrame:
        if path is not None and path.is_file():
            try:
                return pd.read_csv(path)
            except Exception:  # noqa: BLE001 - an unreadable CSV is an empty table
                return pd.DataFrame()
        return pd.DataFrame()

    def _data(self, stem: str) -> pd.DataFrame:
        return self._csv(self.outputs.data(stem) if self.outputs else None)

    def _stats(self, stem: str) -> pd.DataFrame:
        return self._csv(self.outputs.stats(stem) if self.outputs else None)

    @property
    def summary(self) -> pd.DataFrame:
        return self._data("summary")

    @property
    def median_surv(self) -> pd.DataFrame:
        return self._data("median_survival")

    @property
    def mean_surv(self) -> pd.DataFrame:
        return self._data("mean_survival")

    @property
    def surv_quantiles(self) -> pd.DataFrame:
        return self._stats("survival_quantiles")

    @property
    def pairwise_lr(self) -> pd.DataFrame:
        return self._stats("logrank_pairwise")

    @property
    def pairwise_gw(self) -> pd.DataFrame:
        return self._stats("gehan_wilcoxon_pairwise")

    @property
    def hazard_ratios(self) -> pd.DataFrame:
        return self._stats("hazard_ratios")

    @property
    def lifespan_stats(self) -> dict:
        return {
            "treatment_stats": self._stats("lifespan_treatment_stats"),
            "factor_stats": self._stats("lifespan_factor_stats"),
        }

    @property
    def parametric_models(self) -> dict:
        """The AFT comparison as the run saved it (``{"table": DataFrame}``),
        or ``{}`` when the run left it out or predates saving it."""
        from .statistics import PARAMETRIC_COLUMNS

        records = self.payload.get("parametric_models")
        if not isinstance(records, list) or not records:
            return {}
        rows = [r for r in records if isinstance(r, dict)]
        return {"table": pd.DataFrame(rows, columns=list(PARAMETRIC_COLUMNS))} if rows else {}

    @property
    def cox_analyses(self) -> list[dict]:
        models: list[dict] = []
        for i, meta in enumerate(self.payload.get("factorial_models") or [], 1):
            model = dict(meta)
            coefs = self._stats(f"factorial_{i:02d}_coefficients")
            if len(coefs):
                model["coefficients"] = coefs
            ph = self._stats(f"factorial_{i:02d}_ph_test")
            if len(ph):
                model["ph_test"] = ph
            models.append(model)
        return models

    def _plot_files(self, key: str) -> dict[str, Path]:
        if self.outputs is None:
            return {}
        plots = self.outputs.plots_dir
        return {
            name: plots / filename
            for name, filename in (self.payload.get(key) or {}).items()
            if (plots / filename).is_file()
        }

    @property
    def figure_paths(self) -> dict[str, Path]:
        return self._plot_files("figures")

    @property
    def activity_settings(self) -> dict | None:
        """A DAM recording's ``input.activity`` as the run used it."""
        found = self.payload.get("activity")
        return dict(found) if isinstance(found, dict) else None

    @property
    def activity(self):
        """A DAM recording's activity tables as the run saved them, or
        ``None`` when it measured none (ADR-0017)."""
        from types import SimpleNamespace

        summary = self._stats("activity_summary")
        if not len(summary):
            return None
        return SimpleNamespace(summary=summary, tests=self._stats("activity_tests"),
                               pairwise=self._stats("activity_pairwise"))

    @property
    def defined_plot_paths(self) -> dict[str, Path]:
        return self._plot_files("defined_plots")


# ---------------------------------------------------------------------------
# Cover, inventory, divergence
# ---------------------------------------------------------------------------

def _focus_rows(project) -> list[tuple]:
    """``(member, FocusStatus, Focus)`` for every Focus of every member, in
    member then declaration order."""
    rows = []
    for member in project.members():
        st = member.status()
        focuses = {f.name: f for f in member.focuses()}
        for fs in st.focuses:
            rows.append((member, fs, focuses.get(fs.name)))
    return rows


def _inventory_table(rows, across_on: bool = False) -> m.Table:
    """One row per Focus — the reader's map of the Project."""
    columns = ["Member", "Focus", "Slice", "N", "Deaths", "Censored",
               "Treatments", "State", "Not applicable"]
    body: list[list[str]] = []
    levels: list[m.Level | None] = []
    for member, fs, _focus in rows:
        censored = (f"{fs.n_censored} ({round(100.0 * fs.n_censored / fs.n_total, 1)}%)"
                    if fs.analyzed and fs.n_total and fs.n_censored is not None else "—")
        na = "; ".join(action for action, _ in fs.not_applicable) or "—"
        body.append([
            member.name, fs.name, fs.description or "—",
            str(fs.n_total or "—") if fs.analyzed else "—",
            str(fs.n_deaths or "—") if fs.analyzed else "—",
            censored,
            str(fs.n_treatments or "—") if fs.analyzed else "—",
            fs.state, na,
        ])
        levels.append(m.Level.NEUTRAL if fs.state == "analysed" else m.Level.WARN)
    caption = ("Each Focus is analysed independently — a slice of one "
               "member's data file, named and declared in its config. ")
    caption += ("No curve is pooled across Focuses or members; the one statistic "
                f"across experiments is in {across.SECTION}, where each "
                "experiment keeps its own baseline." if across_on else
                "Nothing here is pooled across Focuses or members.")
    return m.Table(columns=columns, rows=body, title="Focus inventory",
                   row_levels=levels, caption=caption)


def _divergence_blocks(project) -> list:
    """The Divergence Note: data-source settings only.

    Design divergence is shown by the Focus Inventory instead — members rarely
    share factors, so a note saying so on every Project would teach readers to
    skip it, and with it the one line that mattered.
    """
    divergences = project.divergences()
    if not divergences:
        return []
    blocks: list = [m.Paragraph(
        "Members of this Project differ in the data-source settings listed "
        "below. That is legal — but it changes how every result is computed, "
        "and no result in this report combines across them. Assumed censoring "
        "on in one member and off in another, for instance, changes how every "
        "death is counted and can flip a comparison's conclusion."
    )]
    blocks.append(m.Table(
        columns=["Setting", "How members differ"],
        rows=[[d.aspect, d.detail] for d in divergences],
        title="Divergence note",
        row_levels=[m.Level.WARN] * len(divergences),
    ))
    return blocks


def _data_location_blocks(project) -> list:
    """Where each member reading a Referenced Data File reads it from — a
    ``data_file:`` outside its folder, as written and as resolved (ADR-0013).
    Nothing at all for a Project whose members read their own files."""
    rows = []
    for member in project.members():
        location = member.data_location()
        if location.external:
            rows.append([member.name, str(location.written),
                         location.problem or location.resolved])
    if not rows:
        return []
    return [m.Table(
        columns=["Member", "data_file (as written)", "Resolved"],
        rows=rows, title="Data files read from outside the Project",
        caption="These members read their data file where it lies; nothing "
                "was copied into the Project, and nothing is written there.")]


def _number(value, digits: int = 2) -> str:
    try:
        return f"{float(value):.{digits}f}"
    except (TypeError, ValueError):
        return "—"


def _p(value) -> str:
    """``0.034``, ``< 0.001`` — :func:`format_p` without its ``p``, for a
    column already headed p."""
    try:
        return format_p(float(value)).replace("p = ", "").replace("p < ", "< ")
    except (TypeError, ValueError):
        return "—"


_ACROSS_INTRO = (
    "*Treat each experiment as a factor* is on for this Project. For each Focus "
    "that two or more experiments declare with the same factors, the treatments "
    "are tested across those experiments: by a log-rank test stratified by "
    "experiment, and by a Cox model with the experiment as strata and the "
    "treatment as its only covariate. Each experiment keeps its own baseline "
    "hazard, so no experiment's survival is set against another's — only "
    "treatments within an experiment are, and the evidence is summed across "
    "experiments. Kaplan–Meier curves and every other result stay one "
    "experiment at a time, in the sections that follow."
)


def _across_focus_blocks(entry: dict) -> list:
    """One tested Focus: who went in, the three tests, the hazard ratios."""
    name = entry.get("focus", "")
    blocks: list = [m.Heading(f"Focus {name}", level=2)]
    factors = " × ".join(entry.get("factors") or [])
    blocks.append(m.Paragraph(
        f"Treatments are the cells of {factors}, compared against "
        f"**{entry.get('reference', '—')}**. {entry.get('n', '—')} individuals, "
        f"{entry.get('deaths', '—')} deaths, in "
        f"{len(entry.get('experiments') or [])} experiments."))
    blocks.append(m.Table(
        columns=["Experiment", "Treatments", "N", "Deaths"],
        rows=[[e.get("experiment", ""), ", ".join(e.get("treatments") or []),
               str(e.get("n", "—")), str(e.get("deaths", "—"))]
              for e in entry.get("experiments") or []],
        title="Experiments in the test"))
    left_out = entry.get("left_out") or []
    if left_out:
        blocks.append(m.Table(
            columns=["Experiment", "Left out because"],
            rows=[[e.get("experiment", ""), e.get("reason", "")] for e in left_out],
            title="Experiments left out", row_levels=[m.Level.WARN] * len(left_out)))
    rows, levels = [], []
    for test, key in ((across.LOGRANK, "logrank"), (across.COX, "cox"),
                      (across.INTERACTION, "interaction")):
        result = entry.get(key) or {}
        if result.get("p_value") is None:
            rows.append([test, "—", str(result.get("df") or "—"),
                         result.get("error") or "not tested"])
            levels.append(None)
            continue
        rows.append([test, _number(result.get("statistic")), str(result.get("df")),
                     _p(result.get("p_value"))])
        levels.append(m.Level.WARN if key == "interaction" and entry.get("warning")
                      else None)
    blocks.append(m.Table(
        columns=["Test", "χ²", "df", "p"], rows=rows, row_levels=levels,
        title="Tests across experiments",
        caption="The log-rank and Cox tests ask whether the treatments differ, "
                "every experiment keeping its own baseline. Treatment by "
                "experiment asks whether the treatment's effect differs between "
                "experiments; it is a warning, never part of the model above."))
    ratios = entry.get("hazard_ratios") or []
    if ratios:
        blocks.append(m.Table(
            columns=["Treatment", "vs", "Hazard ratio", "95% CI", "p"],
            rows=[[r.get("treatment", ""), r.get("reference", ""),
                   _number(r.get("hazard_ratio")),
                   f"{_number(r.get('hr_ci_lo'))} – {_number(r.get('hr_ci_hi'))}",
                   _p(r.get("p_value"))] for r in ratios],
            title="Hazard ratios, experiment as strata",
            caption="Each treatment against the reference, one ratio shared by "
                    "every experiment: below 1, the treatment dies at the lower "
                    "rate. 95% interval and p from the Cox model."))
    for note in (entry.get("logrank") or {}).get("warnings") or []:
        blocks.append(m.Paragraph(f"{across.LOGRANK}: {note}."))
    notes = [w for key in ("cox", "interaction")
             for w in (entry.get(key) or {}).get("warnings") or []]
    if entry.get("warning"):
        blocks.append(m.Table(columns=["Warning"], rows=[[entry["warning"]]],
                              row_levels=[m.Level.WARN]))
    if notes:
        blocks.append(m.Table(columns=["The model warned"], rows=[[n] for n in notes],
                              row_levels=[m.Level.WARN] * len(notes)))
    return blocks


def _across_blocks(project) -> list:
    """**Across experiments** — nothing at all unless the Project turns it on.

    Read from what *Test across experiments* saved, never computed here (the
    report never analyses on anyone's behalf); not shown when it has not run,
    or when a change since has made it out of date.
    """
    if not project.experiment_factor:
        return []
    blocks: list = [m.SectionDivider(
        across.SECTION,
        subtitle="Treatments tested across experiments, each experiment "
                 "keeping its own baseline"),
        m.Paragraph(_ACROSS_INTRO)]
    record = across.load_record(project)
    if record is None:
        blocks.append(m.Paragraph(
            f"**Not run yet.** Run *{across.TITLE}* (the Project panel's Actions "
            f"card, or the `{across.ACTION}` step of a Project Script), then "
            f"rebuild this report. Nothing was computed on its behalf here."))
        return blocks
    reasons = across.out_of_date_reasons(project, record)
    if reasons:
        blocks.append(m.Paragraph(
            f"**The tests across experiments are out of date** — they predate a "
            f"change and are not shown: {'; '.join(reasons)}. Run "
            f"*{across.TITLE}* again and rebuild this report."))
        return blocks
    if record.get("why_not"):
        blocks.append(m.Paragraph(f"**Nothing was tested:** {record['why_not']}."))
        return blocks
    entries = [e for e in record.get("focuses") or [] if isinstance(e, dict)]
    for entry in entries:
        if entry.get("tested"):
            blocks.extend(_across_focus_blocks(entry))
    untested = [e for e in entries if not e.get("tested")]
    if untested:
        blocks.append(m.Table(
            columns=["Focus", "Not tested because"],
            rows=[[e.get("focus", ""), e.get("why_not", "")] for e in untested],
            title="Focuses not tested across experiments"))
    return blocks


def build_project_report(project, narrative: dict[str, str] | None = None) -> m.Report:
    """The bound document: cover, inventory, divergence, then Focus sections."""
    rows = _focus_rows(project)
    current = [r for r in rows if r[1].state == "analysed"]

    report = m.Report(title=project.name)
    if rows:
        status = [m.StatusLine(
            f"{len(current)} of {len(rows)} Focus(es) analysed and current.",
            m.Level.OK if len(current) == len(rows) else m.Level.WARN)]
    elif project.members():
        status = [m.StatusLine("No Focus could be resolved for any member.",
                               m.Level.WARN)]
    else:
        status = [m.StatusLine("This Project has no Member Experiments yet.",
                               m.Level.WARN)]
    ## A duplicate is named, never dropped silently: one data file is one
    ## member's, and the report says which one it is bound under.
    status += [m.StatusLine(note, m.Level.WARN)
               for note in project.duplicate_notes()]
    report.add(m.Cover(
        title=f"{project.name} — Project Report",
        subtitle=project.question,
        metadata=[
            ("Experiment type", project.type.label),
            ("Members", str(len(project.members()))),
            ("Focuses", str(len(rows))),
            ("Generated", datetime.now().strftime("%Y-%m-%d %H:%M")),
            ## The report alone: another version may have made the results it
            ## binds, and each says its own in its made_with_<focus>.json.
            ("Report made with", made_with.version()),
            ("Path", str(project.directory)),
        ],
        status=status,
    ))

    across_on = project.experiment_factor
    report.add(m.SectionDivider("Focuses"))
    if rows:
        report.add(_inventory_table(rows, across_on))
    report.extend(_data_location_blocks(project))
    report.extend(_divergence_blocks(project))

    if narrative and narrative.get("__across__"):
        report.add(m.Heading("Across Focuses", level=2))
        report.add(m.Paragraph(narrative["__across__"]))
        report.add(m.Paragraph(
            f"*Qualitative summary only — the one statistic across experiments "
            f"is in {across.SECTION}.*" if across_on else
            "*Qualitative summary only — no statistic in this report combines "
            "Focuses or members.*"
        ))

    report.extend(_across_blocks(project))

    for member, fs, focus in rows:
        key = section_key(member.name, fs.name)
        ## No PageBreak of its own: a SectionDivider already starts on a
        ## fresh page, and asking for one here put an empty page — header and
        ## footer only — in front of every section.
        report.add(m.SectionDivider(key, subtitle=fs.description or member.type.label))
        if fs.blocked:
            report.add(m.Paragraph(
                f"**Focus {fs.name} is blocked** — it cannot run as declared, "
                f"so nothing was analysed for it. {member.name}'s other "
                f"Focuses are unaffected."))
            report.add(m.Table(columns=["Why it is blocked"],
                               rows=[[r] for r in fs.blocked],
                               row_levels=[m.Level.ERROR] * len(fs.blocked)))
            continue
        if not fs.analyzed:
            report.add(m.Paragraph(
                f"**Focus {fs.name} has not been analysed.** Run its analysis "
                f"and rebuild this report; nothing was computed on its behalf "
                f"here."))
            problems = member.validate()
            if problems:
                report.add(m.Table(
                    columns=["Problem"], rows=[[p] for p in problems],
                    row_levels=[m.Level.ERROR] * len(problems),
                    title="Why it cannot be analysed as configured",
                ))
            continue
        if fs.out_of_date:
            report.add(m.Paragraph(
                f"**Focus {fs.name}'s results are out of date** — they predate a "
                f"change and are not shown: "
                f"{'; '.join(fs.out_of_date_reasons)}. Re-run its analysis and "
                f"rebuild this report."))
            continue

        saved = SavedAnalysis(member, focus)
        if narrative and narrative.get(key):
            report.add(m.Paragraph(narrative[key]))
        for section in member.type.report_sections():
            builder = rb._SECTION_BUILDERS.get(section.key)
            if builder is None:
                continue
            try:
                blocks = builder(saved)
            except Exception as exc:  # noqa: BLE001 - one bad section, not one bad report
                blocks = [m.Paragraph(f"*{section.title} could not be rebuilt from "
                                      f"the saved analysis: {exc}*")]
            if not blocks:
                continue
            report.add(m.Heading(section.title, level=1))
            report.extend(blocks)

    return report


def write_project_report(project, formats: tuple[str, ...] = ("pdf", "md"),
                         narrative: dict[str, str] | None = None,
                         log=None) -> dict[str, Path]:
    """Render the Project Report into the Project root. Returns ``{fmt: path}``."""
    emit = log or (lambda _m: None)
    report = build_project_report(project, narrative=narrative)
    written: dict[str, Path] = {}
    stem = project.directory.name

    if "pdf" in formats:
        target = project.directory / f"{stem}_report.pdf"
        try:
            render(report, str(target), backend="reportlab")
            written["pdf"] = target
            emit(f"Wrote {target}")
        except Exception as exc:  # noqa: BLE001 - markdown must still be written
            emit(f"PDF report failed ({exc}); writing markdown only.")
    if "md" in formats:
        target = project.directory / f"{stem}_report.md"
        render(report, str(target), backend="markdown")
        written["md"] = target
        emit(f"Wrote {target}")
        from . import report_events

        report_events.announce(target, f"{stem}_report")
    return written
