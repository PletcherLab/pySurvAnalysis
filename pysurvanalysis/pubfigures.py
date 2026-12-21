"""Publication Figures — plotnine renderings of survivorship from a Spec+Style.

One ``plot_specs.yaml`` at the **container** — the Project, or a standalone
Experiment Directory — holds ``plots:`` (each figure's **Plot Spec**),
``styles:`` and ``default_style:`` (ADR-0005 as amended). Every member renders
with that one curation. Each saved figure owns a Style under its own name;
``default_style`` only seeds a figure's first edit. Treatment order, display
names and per-curve colours are not the Spec's: they belong to the **Focus**
the figure is drawn under, and a Spec can only narrow its treatments.

Figures are drawn from the Focus's *saved* results; a statistic a figure
plots that the lifetables do not carry (a cell's median and its interval) is
computed by the same function the analysis figure uses, in
:mod:`pysurvanalysis.plotting`, so the two cannot disagree.

The at-risk counts are a ``geom_text`` layer in a reserved band below the curves
rather than a second axes (ADR-0004: the **At-Risk Band**), so a figure stays
one grammar object and faceting, theming and vector export need no composition
step.

The parts every lab app's figures share are pyLabKit's (:mod:`labkit.figures`):
reading and writing ``plot_specs.yaml`` (:class:`ProjectSpecs`), the forgiving
reading of a style or spec (:class:`PlotStyle`, :class:`PlotSpec` extend its
classes), the plot-kind registry, fonts, and saving a figure with editable
text. The kinds, fields, builders and data here are pySurv's.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, ClassVar

import numpy as np
import pandas as pd

from labkit import figures as _lf
from labkit.figures import (  # noqa: F401 - part of this module's API
    PlotKinds,
    PlotSpecsError,
    render_png_bytes,
    resolve_font_family,
)

#: Brand-neutral, colour-blind-safe default cycle.
DEFAULT_PALETTE = [
    "#4C72B0", "#DD8452", "#55A868", "#C44E52",
    "#8172B3", "#937860", "#DA8BC3", "#8C8C8C",
]

THEMES = ("theme_classic", "theme_bw", "theme_minimal", "theme_light", "theme_matplotlib")


# ---------------------------------------------------------------------------
# Style and Spec
# ---------------------------------------------------------------------------

@dataclass
class PlotStyle(_lf.PlotStyle):
    """One figure's look, saved under that figure's own name.

    A look is shared only deliberately (*Copy style from…* in the Plot
    Editor): with every Spec referencing one ``default``, editing the
    mortality plot's line width restyled the KM curves too (ADR-0005, second
    amendment).

    pyLabKit's base reads it forgivingly (:meth:`read`) and writes its keys in
    :attr:`KEY_ORDER`, this class's own order. Its figures are drawn as
    plotnine draws them (``ONE_FONT`` false): the theme names the font.
    """

    name: str = "default"

    # ── canvas ─────────────────────────────────────────────────────────────
    width_mm: float = 120.0
    height_mm: float = 90.0
    theme: str = "theme_classic"
    #: Empty = the theme's own panel fill. A colour overrides it.
    panel_bg: str = ""
    panel_border: bool = False
    #: Gridlines the survival themes suppress by default: none | y | both.
    grid: str = "none"

    # ── type ───────────────────────────────────────────────────────────────
    font_family: str = "DejaVu Sans"
    #: The size every unset size below is derived from.
    base_size: float = 9.0
    #: Per-element font sizes in points. 0 = derive from ``base_size``, so a
    #: style that only sets the base still scales as a whole — the override is
    #: for the one element that has to differ (a long title, cramped ticks).
    title_pt: float = 0.0
    axis_title_pt: float = 0.0
    tick_pt: float = 0.0
    legend_pt: float = 0.0
    strip_pt: float = 0.0
    #: Colour for ALL text — title, axis titles, ticks, legend, strips.
    text_color: str = "#000000"

    # ── curves ─────────────────────────────────────────────────────────────
    line_width: float = 0.9
    #: How the knots are joined: ``auto`` follows the plot kind (a KM curve
    #: IS a step function; a smoothed hazard is not), ``step`` and ``line``
    #: override it either way.
    line_style: str = "auto"          # auto | step | line
    #: Weight (pt) of axis lines, ticks and panel/strip borders — the figure's
    #: furniture, which is not the same decision as the curve's own weight.
    line_pt: float = 0.8

    # ── points on the curve ────────────────────────────────────────────────
    #: Markers on the step curve. Off by default: a lifespan cohort has an
    #: event at nearly every day, and a marker per event buries the curve.
    show_points: bool = False
    #: Which knots get one: events | censored | all.
    point_at: str = "events"
    point_shape: str = "o"
    point_size: float = 2.0
    point_alpha: float = 1.0
    #: Outline weight around each point. 0 = no outline (drawn solid in the
    #: curve colour); >0 = an edge of this weight with ``point_fill`` inside.
    point_stroke: float = 0.0
    #: Outline colour. Empty = the curve's own colour.
    point_stroke_color: str = "#000000"
    #: Interior. Empty = the curve's colour; "none" = hollow; else a hex.
    point_fill: str = ""

    # ── censor ticks ───────────────────────────────────────────────────────
    #: Kaplan-Meier censor ticks, drawn as short vertical marks on the curve.
    censor_ticks: bool = True
    censor_size: float = 2.0
    censor_shape: str = "|"
    #: Empty = the curve's own colour.
    censor_color: str = ""

    # ── confidence band ────────────────────────────────────────────────────
    ci_band: bool = False
    ci_alpha: float = 0.15

    # ── facet strips ───────────────────────────────────────────────────────
    #: Bare text ("plain") or ggplot's bordered title box ("boxed").
    strip_style: str = "plain"
    strip_bg: str = "#d9d9d9"

    legend_position: str = "right"

    #: The At-Risk Band: counts as text in reserved space below the curves.
    risk_table: bool = True
    risk_table_times: list[float] = field(default_factory=list)
    risk_row_height: float = 0.075
    risk_font_size: float = 7.0

    # ── colour ─────────────────────────────────────────────────────────────
    #: Legacy: curve label → hex colour. Per-curve colours belong to the Focus
    #: now (its ``colours:``); these are honoured only where it names none.
    #: Unlisted labels take the cycle.
    palette: dict[str, str] = field(default_factory=dict)
    #: The cycle unlisted labels take, in order. Editable, so a style can
    #: carry a journal's palette without naming every treatment in advance.
    palette_cycle: list[str] = field(default_factory=lambda: list(DEFAULT_PALETTE))

    IDENTITY: ClassVar[str] = "name"
    KEY_ORDER: ClassVar[tuple[str, ...]] = (
        "width_mm", "height_mm", "theme", "panel_bg", "panel_border", "grid",
        "font_family", "base_size", "title_pt", "axis_title_pt", "tick_pt",
        "legend_pt", "strip_pt", "text_color", "line_width", "line_style",
        "line_pt", "show_points", "point_at", "point_shape", "point_size",
        "point_alpha", "point_stroke", "point_stroke_color", "point_fill",
        "censor_ticks", "censor_size", "censor_shape", "censor_color", "ci_band",
        "ci_alpha", "strip_style", "strip_bg", "legend_position", "risk_table",
        "risk_table_times", "risk_row_height", "risk_font_size", "palette",
        "palette_cycle")
    ONE_FONT: ClassVar[bool] = False

    def _settle(self) -> None:
        """Nothing beyond the base's reading: the palette is a table here."""

    def colour_for(self, labels: list[str]) -> dict[str, str]:
        """Resolve every label to a colour, honouring explicit assignments."""
        out: dict[str, str] = {}
        cycle = [c for c in (self.palette_cycle or DEFAULT_PALETTE)]
        for i, label in enumerate(labels):
            out[label] = self.palette.get(label) or cycle[i % len(cycle)]
        return out

    def size_of(self, element: str) -> float:
        """The point size for one text element, falling back to ``base_size``.

        Each override is 0 by default and 0 means "follow the base", so a
        style that only sets ``base_size`` still scales as one thing — which
        is the common case, and the reason these are not simply five
        independent numbers.
        """
        offsets = {"title": 2.0, "strip": 1.0}
        explicit = float(getattr(self, f"{element}_pt", 0.0) or 0.0)
        if explicit > 0:
            return explicit
        return float(self.base_size) + offsets.get(element, 0.0)


@dataclass
class PlotSpec(_lf.PlotSpec):
    """One figure's content decisions, plus the Style it uses (read and
    written as pyLabKit's base does, :meth:`read` filling ``plot_id``)."""

    plot_id: str = "km"
    style: str = "default"
    title: str = ""
    x_label: str = "Age"
    y_label: str = "Survival probability"
    #: A **narrowing**: show only these of the Focus's treatments. Never an
    #: order — curves always follow the Focus's order, so a legend cannot
    #: disagree with the model printed beside it (ADR-0005, third amendment).
    #: Empty = every treatment of the Focus.
    treatments: list[str] = field(default_factory=list)
    #: Legacy: treatment → display name. Display names belong to the Focus
    #: now; these are honoured only where the Focus names none.
    display_names: dict[str, str] = field(default_factory=dict)
    #: Legend title for the curves. Faceting splits by factor 1, so the
    #: curves are factor 2 — naming it "Treatment" would be wrong.
    series_label: str = "Treatment"
    #: Facet the panel by one of the Focus's varying factors (the faceted KM,
    #: the Headline Figure of a Focus crossing factors, facets by the first).
    facet_by: str = ""
    facet_order: list[str] = field(default_factory=list)
    x_limits: list[float] = field(default_factory=list)
    y_limits: list[float] = field(default_factory=list)
    #: Horizontal reference line, e.g. 0.5 for median survival.
    reference_line: float | None = None

    IDENTITY: ClassVar[str] = "plot_id"
    KEY_ORDER: ClassVar[tuple[str, ...]] = (
        "style", "title", "x_label", "y_label", "treatments", "display_names",
        "series_label", "facet_by", "facet_order", "x_limits", "y_limits",
        "reference_line")


BUILTIN_STYLE = PlotStyle()


def default_spec(plot_id: str = "km", time_label: str = "Age") -> PlotSpec:
    """A sensible starting Spec for one figure.

    The median-survival reference (0.5) is seeded only where the y axis is a
    probability that crosses 0.5 at the median — survival, or its mirror the
    cumulative probability of death. On a hazard rate or a count it marks
    nothing, and the checkbox that governs the line should start unchecked.
    """
    kind = PLOT_KINDS.get(plot_id, PLOT_KINDS["km_curves"])
    survivalish = kind.y in _PROBABILITY_AXES
    ## Axis labels come from the KIND, not the PlotSpec class default: a
    ## mortality spec born saying "Survival probability" renders with the
    ## wrong axis, and the class default is a KM label. Only an axis that IS
    ## time gets the time label — a forest's x is a ratio, an interaction
    ## plot's a factor's levels (named by fill_default_specs, which knows the
    ## Focus).
    if kind.geom == "forest":
        x_label = "Hazard ratio (log scale)"
    elif kind.geom == "interaction":
        x_label = ""
    else:
        x_label = f"log({time_label})" if kind.x == "log_time" else time_label
    y_label = kind.y_label or "Survival probability"
    if kind.geom == "interaction":
        y_label = f"{kind.y_label} — {time_label}"
    return PlotSpec(plot_id=plot_id, x_label=x_label, y_label=y_label, title="",
                    reference_line=0.5 if survivalish else None)


# ---------------------------------------------------------------------------
# Reading and writing the two files
# ---------------------------------------------------------------------------

@dataclass
class ProjectSpecs(_lf.ProjectSpecs):
    """The parsed ``plot_specs.yaml``: the Style library, the default Style,
    and the per-plot Specs.

    **Both halves live in one file at the container** — the Project when there
    is one, the Experiment Directory itself for a standalone (ADR-0003). That
    is the sister app's model, adopted here: a Spec is as much a shared
    editorial decision as a Style (the same axis labels, limits and reference
    line across every member), and splitting them meant curating one figure
    per member by hand. Treatment order and naming are the Focus's, not the
    Spec's (ADR-0005, third amendment).

    Reading and writing are pyLabKit's: each figure owns its style, and a
    ``default`` style is always on file; a Spec saved under a retired id is
    adopted under the one that replaced it (:data:`_SPEC_ALIASES`).
    """

    style_class: ClassVar[type[PlotStyle]] = PlotStyle
    spec_class: ClassVar[type[PlotSpec]] = PlotSpec
    rule: ClassVar[_lf.StyleRule] = replace(_lf.OWN_STYLES, keep_default=True)


def specs_root(experiment) -> Path:
    """Where *experiment*'s ``plot_specs.yaml`` lives.

    The Project, so every member shares one library — or the experiment's own
    directory when it has no Project, which the sister app never has to
    handle because a replicate there cannot exist outside one (ADR-0003).
    """
    project = getattr(experiment, "project", None)
    if project is not None:
        return Path(project.directory)
    return Path(experiment.directory)


def load_project_specs(root: str | Path | None) -> ProjectSpecs:
    """Read a container's ``plot_specs.yaml``. One that cannot be read raises
    :class:`PlotSpecsError` (a ``ValueError``) naming the file."""
    return ProjectSpecs.load(root)


def save_project_specs(root: str | Path, specs: ProjectSpecs) -> Path:
    """Write both halves back to the container's ``plot_specs.yaml``.

    Unknown top-level keys are preserved, the way a config write is: this file
    is hand-editable and a future version may add to it. Those the file holds
    now are kept when *specs* was not read from it, and a file that cannot be
    read is never written over (:class:`PlotSpecsError`).
    """
    on_disk = ProjectSpecs.load(root).extra
    specs.extra = {**on_disk, **specs.extra}
    return specs.save(root).resolve()


def adopt_legacy_member_specs(experiment) -> ProjectSpecs:
    """The container's specs, plus any a member curated under the old layout.

    Specs used to be written into the *member's* own ``plot_specs.yaml``.
    Those are real curation, so they are lifted into the container rather
    than ignored — but only for plot ids the container has no Spec for, since
    a Spec chosen for the whole Project outranks one inherited from whichever
    member happens to be opened first.
    """
    root = specs_root(experiment)
    specs = load_project_specs(root)
    own_dir = Path(experiment.directory)
    if own_dir == root:
        return specs
    legacy = load_project_specs(own_dir).plots
    for plot_id, spec in legacy.items():
        specs.plots.setdefault(plot_id, spec)
    return specs


# ── the older, narrower API, kept for callers that ask one question ────────

def load_styles(root: str | Path | None) -> tuple[dict[str, PlotStyle], str]:
    """A container's Style library and the name of its default."""
    specs = load_project_specs(root)
    return specs.styles, specs.default_style


def save_styles(root: str | Path, styles: dict[str, PlotStyle],
                default_style: str = "default") -> Path:
    specs = load_project_specs(root)
    specs.styles = dict(styles)
    specs.default_style = default_style
    return save_project_specs(root, specs)


def load_specs(root: str | Path) -> dict[str, PlotSpec]:
    """A container's Specs, keyed by plot id."""
    return load_project_specs(root).plots


def save_specs(root: str | Path, specs: dict[str, PlotSpec]) -> Path:
    project_specs = load_project_specs(root)
    project_specs.plots = dict(specs)
    return save_project_specs(root, project_specs)


def migrate_specs(specs: dict[str, PlotSpec]) -> dict[str, PlotSpec]:
    """Fold retired Spec ids onto the ones that replaced them.

    A Spec saved under a retired id still holds the labels and treatment
    order somebody curated; dropping it would silently discard that work, and
    keeping it would show the duplicate this rename exists to remove. It is
    only adopted when the surviving id has no Spec of its own — an explicit
    one always wins over an inherited alias.
    """
    out = dict(specs)
    for old_id, new_id in _SPEC_ALIASES.items():
        spec = out.pop(old_id, None)
        if spec is not None and new_id not in out:
            spec.plot_id = new_id
            out[new_id] = spec
    return out


# ---------------------------------------------------------------------------
# The Focus a figure shows
# ---------------------------------------------------------------------------

def focus_of(experiment, focus=None):
    """The Focus a figure is drawn under: the one given, else the Active."""
    if focus is not None:
        return focus
    active = getattr(experiment, "active", None)
    return active() if callable(active) else None


def effective_spec(spec: PlotSpec, focus, available: list[str] | None = None) -> PlotSpec:
    """*spec* as it applies under *focus*.

    Curves follow the Focus's order; the Spec's ``treatments`` only **narrow**
    them. A narrowing naming nothing in this Focus — written for another one —
    is ignored here rather than emptying the figure. Display names come from
    the Focus, the Spec's legacy ones filling only gaps.
    """
    if focus is None:
        return spec
    order = list(focus.implied_labels())
    if available is not None:
        have = set(available)
        order = [t for t in order if t in have]
    narrowed = [t for t in order if t in set(spec.treatments or [])]
    out = PlotSpec.read(spec.plot_id, spec.to_dict())
    out.treatments = narrowed or order
    out.display_names = {**(spec.display_names or {}), **(focus.display_names or {})}
    return out


def effective_style(style: PlotStyle, focus, spec: PlotSpec | None = None) -> PlotStyle:
    """*style* with the Focus's per-curve colours laid over its legacy palette.

    The palette is keyed by the label a curve shows, so a Focus colour keyed by
    treatment is moved onto that treatment's display name.
    """
    if focus is None or not focus.colours:
        return style
    names = dict(getattr(spec, "display_names", {}) or {})
    names.update(focus.display_names or {})
    palette = dict(style.palette or {})
    for key, colour in focus.colours.items():
        palette[key] = colour
        palette[names.get(key, key)] = colour
    out = PlotStyle.read(style.name, style.to_dict())
    out.palette = palette
    return out


def resolve_style(name: str, experiment) -> PlotStyle:
    """Resolve a style name at the container, then the built-in.

    One lookup now, not two: with both halves in the container's file there is
    no member-level library to fall back from.
    """
    specs = load_project_specs(specs_root(experiment))
    if name in specs.styles:
        return specs.styles[name]
    return specs.styles.get(specs.default_style, BUILTIN_STYLE)


def specs_for(experiment, focus=None) -> dict[str, PlotSpec]:
    """The Specs to offer for an experiment: the container's, plus defaults
    for every plot the Focus's Plot Set holds that has none yet."""
    specs = adopt_legacy_member_specs(experiment)
    return fill_default_specs(specs.plots, experiment, focus)


def _offered_plot_ids(experiment, focus) -> list[str]:
    """The figures a Focus's definition makes relevant: the type's base Plot
    Set less any that need what the Focus lacks (a forest needs two
    treatments), plus the crossing figures when it varies two or more factors.

    Judged by the definition, not populated cells: this decides what the
    editor *offers*, and a preview of a figure the data cannot support says
    why."""
    from .domain.focus import requirement
    from .experiment_types.base import ALL_PLOT_DEFS, SHAPE_GATED_PLOT_DEFS

    needs = {p.id: p.requires for p in ALL_PLOT_DEFS}

    def _relevant(plot_id: str) -> bool:
        req = requirement(needs.get(plot_id))
        return focus is None or req is None or req.relevant(focus)[0]

    ids = [p for p in (experiment.type.plot_ids() or ("km_curves",)) if _relevant(p)]
    ids += [p.id for p in SHAPE_GATED_PLOT_DEFS
            if p.id not in ids and focus is not None and _relevant(p.id)]
    return ids


def _not_offered_reason(plot_id: str, focus) -> str:
    """Why *focus* is not offered *plot_id*, in the Requirement's words."""
    from .domain.focus import requirement
    from .experiment_types.base import ALL_PLOT_DEFS

    req = requirement({p.id: p.requires for p in ALL_PLOT_DEFS}.get(plot_id))
    if req is not None and focus is not None:
        ok, reason = req.relevant(focus)
        if not ok:
            return reason
    return "not in this experiment type's Plot Set"


def _follow_unit(spec: PlotSpec, unit: str | None) -> PlotSpec:
    """*spec* with each ``Age (<unit>)`` in its axis labels saying *unit*.

    A saved Spec keeps the label it was born with, and the ages it draws are
    converted into ``global.time_unit``: a figure saved as ``Age (days)``
    would mislabel hours once the unit changed. Only the automatic label is
    rewritten; any other words are the person's and stay. A copy, never the
    saved object.
    """
    if unit is None:
        return spec
    from . import time_units

    def _relabel(text: str) -> str:
        for other in time_units.UNITS:
            if other != unit:
                text = text.replace(time_units.automatic_label(other),
                                    time_units.automatic_label(unit))
        return text

    x_label, y_label = _relabel(spec.x_label or ""), _relabel(spec.y_label or "")
    if (x_label, y_label) == (spec.x_label or "", spec.y_label or ""):
        return spec
    return replace(spec, x_label=x_label, y_label=y_label)


def _time_unit(experiment) -> str | None:
    """The experiment's ``global.time_unit``; ``None`` when it names an
    unknown unit, which Validate YAMLs names."""
    try:
        return experiment.type.resolve_time_unit(experiment.config)
    except ValueError:
        return None


def following_unit(saved: dict[str, PlotSpec], experiment) -> dict[str, PlotSpec]:
    """*saved*, each Spec's automatic ``Age (<unit>)`` label saying the
    experiment's unit (:func:`_follow_unit`): what the Plot Editor shows,
    what Render publication figures draws and what the report places. The
    saved Specs are not changed."""
    unit = _time_unit(experiment)
    return {plot_id: _follow_unit(spec, unit) for plot_id, spec in saved.items()}


def curated_specs(experiment) -> dict[str, PlotSpec]:
    """The Specs curated for *experiment*'s container, as they are drawn:
    :func:`adopt_legacy_member_specs`'s, following the unit."""
    return following_unit(adopt_legacy_member_specs(experiment).plots, experiment)


def fill_default_specs(saved: dict[str, PlotSpec], experiment,
                       focus=None) -> dict[str, PlotSpec]:
    """*saved*, plus a default Spec for every renderable plot in the Focus's
    Plot Set that has none."""
    focus = focus_of(experiment, focus)
    time_label = experiment.type.resolve_time_label(experiment.config)
    factors = list(focus.varying_factors) if focus is not None else []
    out = following_unit(saved, experiment)
    for plot_id in _offered_plot_ids(experiment, focus):
        plot_id = _SPEC_ALIASES.get(plot_id, plot_id)
        if plot_id not in PLOT_TYPES or plot_id in out:
            continue
        spec = default_spec(plot_id, time_label)
        if PLOT_KINDS[plot_id].faceted:
            spec.facet_by = factors[0] if factors else ""
            if len(factors) > 1:
                spec.series_label = factors[1]
        if PLOT_KINDS[plot_id].geom == "interaction" and len(factors) > 1:
            ## The first varying factor is on x and the others make the
            ## lines — the same way round as the faceted KM's panels.
            spec.x_label = factors[0]
            spec.series_label = " × ".join(factors[1:])
        out[plot_id] = spec
    return out


# ---------------------------------------------------------------------------
# What each plot is made of
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class PlotKind:
    """How one plot id is drawn: where its data comes from, what is on the y
    axis, and which of the Style's features mean anything for it.

    ``supports`` is what makes the editor honest. A censor tick on a hazard
    curve or an at-risk band under a forest plot is not a setting anybody
    wants greyed-in-but-ignored, so the controls that do not apply are
    disabled rather than silently doing nothing.
    """

    source: str                 # lifetables | individual | hazard_ratios
    geom: str                   # step | line | forest | distribution | interaction
    y: str = ""                 # lifetable column, for the series geoms
    y_label: str = ""
    #: x column. ``log_time`` for the log-log diagnostic, which is the one
    #: plot whose x axis is a transform rather than the time itself.
    x: str = "time"
    #: (lower, upper) lifetable columns for the confidence band, when the
    #: estimator publishes one.
    ci: tuple[str, str] | None = None
    #: (x, y) knot prepended to every series, or None when the plot has no
    #: natural origin — survivorship starts at 1, cumulative hazard at 0, but
    #: an interval rate has no value before the first interval.
    origin: tuple[float, float] | None = None
    faceted: bool = False
    supports: frozenset = frozenset()


#: Everything the Style can offer, per feature, so a kind names what it uses.
#: ``fill`` is the band opacity used as an area fill (the distribution's
#: densities); ``markers`` the point shape, size, fill and outline on a plot
#: whose marker IS the estimate (forest, interaction) — drawn always, so the
#: show/where/opacity half of the point controls means nothing there.
_CI = "ci"; _CENSOR = "censor"; _RISK = "risk"; _POINTS = "points"
_FILL = "fill"; _MARKERS = "markers"
_SERIES_FEATURES = frozenset({_POINTS})
_KM_FEATURES = frozenset({_CI, _CENSOR, _RISK, _POINTS})

#: y columns that are probabilities crossing 0.5 at the median: fixed 0–1
#: breaks, and a median reference line by default.
_PROBABILITY_AXES = ("km_lx", "cum_death")

PLOT_KINDS_BY_ID: dict[str, PlotKind] = {
    "km_curves": PlotKind("lifetables", "step", "km_lx", "Survival probability",
                          origin=(0.0, 1.0), ci=("km_ci_lo", "km_ci_hi"),
                          supports=_KM_FEATURES),
    "km_faceted": PlotKind("lifetables", "step", "km_lx", "Survival probability",
                           origin=(0.0, 1.0), ci=("km_ci_lo", "km_ci_hi"),
                           faceted=True, supports=_KM_FEATURES),
    "nelson_aalen": PlotKind("lifetables", "step", "na_H",
                             "Cumulative hazard", origin=(0.0, 0.0),
                             ci=("na_ci_lo", "na_ci_hi"),
                             supports=_SERIES_FEATURES | {_CI}),
    "number_at_risk": PlotKind("lifetables", "step", "n_at_risk",
                               "Individuals at risk",
                               supports=_SERIES_FEATURES),
    ## 1 − S(t), not a running count of deaths: a count ignores censoring and
    ## grows with group size, so treatments of different sizes could not be
    ## compared on it — and the analysis figure was always the probability.
    "cumulative_events": PlotKind("lifetables", "step", "cum_death",
                                  "Cumulative probability of death",
                                  origin=(0.0, 0.0),
                                  ci=("cum_ci_lo", "cum_ci_hi"),
                                  supports=_SERIES_FEATURES | {_CI}),
    "mortality": PlotKind("lifetables", "line", "qx",
                          "Mortality (qx)", supports=_SERIES_FEATURES),
    "hazard": PlotKind("lifetables", "line", "hx", "Hazard rate",
                       supports=_SERIES_FEATURES),
    "smoothed_hazard": PlotKind("lifetables", "line", "hx_smooth",
                                "Smoothed hazard", supports=_SERIES_FEATURES),
    ## Joined with lines, as the analysis figure joins them: the diagnostic
    ## is read for parallel trends, and a staircase on a log-log axis adds
    ## steps nobody is meant to read.
    "log_log": PlotKind("lifetables", "line", "log_neg_log",
                        "log(−log S(t))", x="log_time",
                        supports=_SERIES_FEATURES),
    "survival_distribution": PlotKind("individual", "distribution",
                                      y_label="Density",
                                      supports=frozenset({_FILL})),
    "hazard_ratio_forest": PlotKind("hazard_ratios", "forest",
                                    y_label="Comparison",
                                    supports=frozenset({_MARKERS})),
    "interaction_lifespan": PlotKind("individual", "interaction",
                                     y_label="Median lifespan",
                                     supports=frozenset({_MARKERS})),
}

#: Saved Specs whose id no longer exists, and what they become.
#:
#: ``km_risk_table`` was a second name for ``km_curves``. On the matplotlib
#: side it is a real second figure (``plot_km_with_risk_table`` against
#: ``plot_km_curves``), but here the At-Risk Band is a **Style** toggle, so
#: the two rendered byte-identical output and differed in nothing but a name.
#: The Spec's content decisions are still wanted; only its id was a duplicate.
_SPEC_ALIASES = {"km_risk_table": "km_curves"}

#: Every kind, by plot id, with the retired ids folded onto their successors.
PLOT_KINDS: PlotKinds[PlotKind] = PlotKinds(PLOT_KINDS_BY_ID, aliases=_SPEC_ALIASES)
ProjectSpecs.kinds = PLOT_KINDS

#: Plot ids the publication renderer can draw — the whole Plot Set of every
#: Experiment Type, so anything the Plots panel offers can also be curated.
PLOT_TYPES: tuple[str, ...] = tuple(PLOT_KINDS)


# ---------------------------------------------------------------------------
# Data preparation
# ---------------------------------------------------------------------------

def kind_for(spec_or_id) -> PlotKind:
    """The :class:`PlotKind` for a Spec or a plot id, defaulting to the KM
    curve so an unknown id renders as something rather than raising."""
    plot_id = getattr(spec_or_id, "plot_id", spec_or_id)
    return PLOT_KINDS.get(str(plot_id), PLOT_KINDS["km_curves"])


def _derived(grp: pd.DataFrame, kind: PlotKind,
              smoothing: float | None = None) -> pd.DataFrame:
    """Add whatever column *kind* wants that the lifetable does not carry."""
    grp = grp.sort_values("time").copy()
    if kind.y == "cum_death":
        ## The KM complement and its band reflected — the analysis figure's
        ## quantity (``plotting.plot_cumulative_events``), censoring-aware.
        grp["cum_death"] = 1.0 - grp["km_lx"].astype(float)
        grp["cum_ci_lo"] = 1.0 - grp["km_ci_hi"].astype(float)
        grp["cum_ci_hi"] = 1.0 - grp["km_ci_lo"].astype(float)
    elif kind.y == "hx_smooth":
        ## The same Gaussian kernel and bandwidth the analyst figure uses
        ## (``plotting.plot_smoothed_hazard``), so the publication figure is
        ## the same estimate in a different coat — not a second one.
        from scipy.ndimage import gaussian_filter1d

        from .plotting import SMOOTHED_HAZARD_SIGMA

        values = grp["hx"].to_numpy(dtype=float)
        sigma = SMOOTHED_HAZARD_SIGMA if smoothing is None else smoothing
        grp["hx_smooth"] = (gaussian_filter1d(values, sigma=sigma)
                            if len(values) >= 5 else values)
    elif kind.y == "log_neg_log":
        ## Defined only where survival is strictly between 0 and 1 and time is
        ## positive: log(0) and log(-log(1)) are both infinite, and a curve
        ## running off to infinity is not a diagnostic.
        grp = grp[(grp["km_lx"] > 0) & (grp["km_lx"] < 1) & (grp["time"] > 0)]
        grp = grp.copy()
        grp["log_neg_log"] = np.log(-np.log(grp["km_lx"].to_numpy(dtype=float)))
        grp["log_time"] = np.log(grp["time"].to_numpy(dtype=float))
    return grp


def _facet_index(spec: PlotSpec, factors: tuple[str, ...]) -> int:
    """Which part of a composite ``a/b/…`` treatment label is the facet.

    ``facet_by`` names a FACTOR, and the composite label is the varying
    factors' levels in order — so naming the k-th factor puts part k in the
    panels and the rest, joined, on the curves. The name used to be ignored
    entirely (any non-empty string faceted by factor 1), which made the
    editor's field a decoy. An unknown name keeps the first factor rather
    than failing a render.
    """
    names = [str(f) for f in factors]
    return names.index(spec.facet_by) if spec.facet_by in names else 0


def _apply_facet(data: pd.DataFrame, spec: PlotSpec,
                 factors: tuple[str, ...]) -> pd.DataFrame:
    """Split composite treatment labels into panel and series columns: the
    facet factor's level, and the other factors' levels joined."""
    parts = data["treatment"].astype(str).str.split("/")
    if not len(parts) or parts.map(len).min() < 2:
        return data
    i = _facet_index(spec, factors)
    data["_facet"] = parts.map(lambda p: p[i] if i < len(p) else "")
    data["_series"] = parts.map(
        lambda p: "/".join(x for k, x in enumerate(p) if k != i))
    data["label"] = data["_series"].map(lambda s: spec.display_names.get(s, s))
    return data


def series_data(lifetables: pd.DataFrame, spec: PlotSpec,
                kind: PlotKind | None = None,
                factors: tuple[str, ...] = ()) -> pd.DataFrame:
    """Per-treatment ``(x, value)`` knots for one series-shaped plot.

    One preparation for nine plots: they differ in which lifetable column is
    on the y axis, whether there is a value before the first event, and
    whether the estimator publishes a confidence band — not in how the series
    are selected, ordered, renamed or facetted.
    """
    kind = kind or kind_for(spec)
    lt = lifetables.copy()
    lt["treatment"] = lt["treatment"].astype(str)
    wanted = [t for t in (spec.treatments or [])
              if t in set(lt["treatment"])] or list(dict.fromkeys(lt["treatment"]))

    frames: list[pd.DataFrame] = []
    for treatment in wanted:
        grp = _derived(lt[lt["treatment"] == treatment], kind)
        if grp.empty:
            continue
        x = grp[kind.x].to_numpy(dtype=float)
        y = grp[kind.y].to_numpy(dtype=float)
        lo, hi = ((grp[kind.ci[0]].to_numpy(dtype=float),
                   grp[kind.ci[1]].to_numpy(dtype=float)) if kind.ci
                  else (y, y))
        censored = grp["n_censored"].to_numpy()
        risk = grp["n_at_risk"].to_numpy()

        if kind.origin is not None:
            ## plotnine's geom_step needs the origin point explicitly; without
            ## it the first segment starts at the first event and the figure
            ## silently lies about what happened before it.
            ox, oy = kind.origin
            x = np.concatenate([[ox], x])
            y = np.concatenate([[oy], y])
            lo = np.concatenate([[oy], lo])
            hi = np.concatenate([[oy], hi])
            censored = np.concatenate([[0], censored])
            risk = np.concatenate([[risk[0] if len(risk) else 0], risk])

        block = pd.DataFrame({
            "time": x, "value": y, "ci_lo": lo, "ci_hi": hi,
            "n_censored": censored, "n_risk": risk,
        })
        block["treatment"] = treatment
        block["label"] = spec.display_names.get(treatment, treatment)
        frames.append(block)

    if not frames:
        return pd.DataFrame(columns=["time", "value", "treatment", "label"])
    data = pd.concat(frames, ignore_index=True)
    if spec.facet_by:
        data = _apply_facet(data, spec, factors)
    return data


def curve_data(lifetables: pd.DataFrame, spec: PlotSpec) -> pd.DataFrame:
    """Kaplan-Meier step coordinates — :func:`series_data` for a KM Spec.

    Kept as its own name because it is what every KM caller asks for, and
    because a Spec whose id is not a series plot at all must still get curve
    coordinates when something asks for curves.
    """
    kind = kind_for(spec)
    if kind.source != "lifetables":
        kind = PLOT_KINDS["km_curves"]
    return series_data(lifetables, spec, kind)


def step_expand(data: pd.DataFrame, group_cols: tuple[str, ...] = ("treatment",),
                value_cols: tuple[str, ...] = ("ci_lo", "ci_hi"),
                time_col: str = "time") -> pd.DataFrame:
    """Duplicate rows so a ribbon drawn over *data* is a staircase.

    ``geom_step`` draws the curve; ``geom_ribbon`` has no step of its own
    (plotnine's ribbon takes ``outline_type`` and nothing else), so the band
    has to arrive already stepped or it is drawn as straight lines between
    knots — an interval nobody computed, and visibly detached from the curve
    it is supposed to bound.

    Matches ``geom_step``'s default ``direction="hv"``: each value is held
    from its own time until the next one, so for consecutive knots
    ``(t0, y0), (t1, y1)`` the band emits ``(t0, y0), (t1, y0), (t1, y1)``.
    """
    if data.empty:
        return data
    groups = [c for c in group_cols if c in data.columns]
    values = [c for c in value_cols if c in data.columns]
    if not values:
        return data

    out: list[pd.DataFrame] = []
    for _key, grp in (data.groupby(list(groups), sort=False) if groups
                      else [(None, data)]):
        grp = grp.sort_values(time_col)
        ## The horizontal run of each segment: this row's value carried
        ## forward to the next row's time. The last row has no "next", so it
        ## contributes only its own knot.
        held = grp.iloc[:-1].copy()
        held[time_col] = grp[time_col].to_numpy()[1:]
        ## Held rows FIRST, then the knots, then a stable sort: at a time that
        ## now appears twice the carried-forward value has to come before the
        ## new one, or the ribbon's vertical edge is drawn on the wrong side
        ## of the step and the band leans away from its curve.
        out.append(pd.concat([held, grp], ignore_index=True)
                   .sort_values([time_col], kind="stable"))
    return pd.concat(out, ignore_index=True)


#: Marker shapes offered in the editor. The filled ones come first because
#: only they can show an outline — an unfilled shape has no interior for
#: ``point_fill`` to colour, so a stroke on one is just a thicker mark.
POINT_SHAPES = ("o", "s", "^", "v", "D", "d", "p", "h", "*", "+", "x", "|")
FILLED_SHAPES = ("o", "s", "^", "v", "D", "d", "p", "h", "*")

#: Which knots of a curve carry a marker.
POINT_AT = ("events", "censored", "all")

#: How a series' knots are joined. ``auto`` = the plot kind's own geometry.
LINE_STYLES = ("auto", "step", "line")


def effective_geom(style: PlotStyle, kind: PlotKind) -> str:
    """``"step"`` or ``"line"`` — the Style's choice, else the kind's own.

    One resolver, used by the curve layer AND the confidence band: a band
    stepped one way under a curve drawn the other would bound nothing.
    """
    if style.line_style in ("step", "line"):
        return style.line_style
    return kind.geom


def point_data(data: pd.DataFrame, style: PlotStyle,
               group_cols: tuple[str, ...] = ("treatment",)) -> pd.DataFrame:
    """The knots that get a marker, per :attr:`PlotStyle.point_at`.

    ``events`` is the useful default and the only one that needs deriving: a
    knot where the value actually **changed**, which excludes both the origin
    and the censoring-only knots — marking those would put a dot where
    nothing happened. On a survival curve that is exactly "where survival
    fell", because survival never rises.
    """
    if data.empty:
        return data
    mode = style.point_at if style.point_at in POINT_AT else "events"
    if mode == "all":
        return data[data["time"] > 0]
    if mode == "censored":
        return data[(data["time"] > 0) & (data["n_censored"] > 0)]

    groups = [c for c in group_cols if c in data.columns]
    out: list[pd.DataFrame] = []
    for _key, grp in (data.groupby(list(groups), sort=False) if groups
                      else [(None, data)]):
        grp = grp.sort_values("time")
        changed = grp["value"].diff().fillna(0) != 0
        out.append(grp[changed])
    return (pd.concat(out, ignore_index=True) if out
            else data.iloc[0:0])


def risk_band_data(data: pd.DataFrame, style: PlotStyle,
                   spec: PlotSpec) -> pd.DataFrame:
    """The At-Risk Band's text layer: one row per (curve, time point).

    Counts are read off the step data rather than recomputed, so the band can
    never disagree with the curve above it — and by the same function, at
    the same default ages, as the analysis figure's at-risk table
    (:func:`plotting.at_risk_counts`: at risk at age t means a recorded time
    of t or later).
    """
    from .plotting import at_risk_counts, default_risk_times

    if data.empty:
        return pd.DataFrame(columns=["time", "y", "count", "label"])

    times = list(style.risk_table_times)
    if not times:
        times = default_risk_times(float(data["time"].max()))

    series_col = "_series" if "_series" in data.columns else "label"
    facet_values = data["_facet"].unique() if "_facet" in data.columns else [None]
    labels = list(dict.fromkeys(data[series_col]))

    rows: list[dict] = []
    for facet in facet_values:
        scope = data if facet is None else data[data["_facet"] == facet]
        for i, label in enumerate(labels):
            curve = scope[scope[series_col] == label].sort_values("time")
            if curve.empty:
                continue
            y = -style.risk_row_height * (i + 1)
            counts = at_risk_counts(curve["time"], curve["n_risk"], times)
            for t, count in zip(times, counts):
                row = {"time": t, "y": y, "count": count, "label": label,
                       series_col: label}
                if facet is not None:
                    row["_facet"] = facet
                rows.append(row)
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------

def save_figure(g, path: str | Path, style: PlotStyle, dpi: int = 300) -> Path:
    """Write *g* to *path*, atomically, in the format its suffix names (SVG with
    live text, PDF with TrueType, or PNG). An SVG or PDF gets a PNG of the same
    figure beside it, at the same dpi, so that LabData's AI summaries, which
    read no SVG, see it (``labkit.figures``)."""
    return _lf.save_figure(g, path, style, dpi, png_copy=True)


def build_ggplot(data: pd.DataFrame, spec: PlotSpec, style: PlotStyle):
    """The plotnine figure for one Spec+Style, dispatched on the plot's kind.

    Four shapes cover the whole Plot Set: a series over time (nine plots), a
    forest of ratios, a distribution of lifespans, and an interaction of
    medians. They share the Style — the type, the palette, the panel
    treatment — and diverge only in the layers.
    """
    if data is None or data.empty:
        raise ValueError(f"No data for plot {spec.plot_id!r}.")
    kind = kind_for(spec)
    if kind.geom in ("step", "line"):
        return _build_series(data, spec, style, kind)
    if kind.geom == "forest":
        return _build_forest(data, spec, style, kind)
    if kind.geom == "distribution":
        return _build_distribution(data, spec, style, kind)
    return _build_interaction(data, spec, style, kind)


def _series_column(data: pd.DataFrame) -> str:
    return "_series" if "_series" in data.columns else "label"


def _colour_scale(data: pd.DataFrame, series_col: str, colours: dict[str, str],
                  name: str, labels: list[str]):
    """The curve colour scale, its legend in the data's (the Focus's) order.

    ``breaks`` is what fixes the order: a discrete scale over a string column
    otherwise sorts its levels, which put every publication legend in
    alphabetical order beside curves drawn in the Focus's. The legend text is
    each curve's display name — for a faceted figure the curves are keyed by
    level, so the name comes from the ``label`` column beside it.
    """
    import plotnine as p9

    names = (dict(zip(data[series_col].astype(str), data["label"].astype(str)))
             if "label" in data.columns else {})
    return p9.scale_color_manual(values=colours, breaks=labels, name=name,
                                 labels=[names.get(str(lv), str(lv)) for lv in labels])


def _build_series(data: pd.DataFrame, spec: PlotSpec, style: PlotStyle,
                  kind: PlotKind):
    """Nine of the twelve plots: a step or a line per treatment over time."""
    import plotnine as p9

    series_col = _series_column(data)
    labels = list(dict.fromkeys(data[series_col]))
    colours = style.colour_for(labels)

    geom = effective_geom(style, kind)
    line = p9.geom_step if geom == "step" else p9.geom_line
    g = (p9.ggplot(data, p9.aes(x="time", y="value", color=series_col))
         + line(size=style.line_width))
    ## Both the band and filled points map `fill`, and plotnine warns and
    ## replaces when a scale is added twice — so the flag is set here and the
    ## single scale is added at the end.
    needs_fill_scale = False

    if style.ci_band and _CI in kind.supports:
        ## Stepped by expanding the data, not by a geom parameter: plotnine's
        ## geom_ribbon has no `step`/`direction`, and passing one is a hard
        ## error ("Parameters {'step'} are not understood by either the geom,
        ## stat or layer"), which is what this used to raise the moment anyone
        ## ticked the box.
        band = (step_expand(data, group_cols=(series_col, "_facet"))
                if geom == "step" else data)
        g = g + p9.geom_ribbon(
            data=band,
            mapping=p9.aes(x="time", ymin="ci_lo", ymax="ci_hi",
                           fill=series_col),
            ## No `color=`: geom_ribbon already defaults to "none", and
            ## passing None instead crashed on any faceted plot — plotnine
            ## repeats each default across panels, and None is not iterable.
            alpha=style.ci_alpha, show_legend=False, inherit_aes=False,
        )
        needs_fill_scale = True

    if style.show_points and _POINTS in kind.supports:
        points = point_data(data, style, group_cols=(series_col, "_facet"))
        if len(points):
            layer, mapped_fill = _point_layer(points, style, series_col)
            g = g + layer
            needs_fill_scale = needs_fill_scale or mapped_fill

    if style.censor_ticks and _CENSOR in kind.supports:
        censored = data[(data["time"] > 0) & (data["n_censored"] > 0)]
        if len(censored):
            mapping = {"x": "time", "y": "value"}
            kwargs: dict[str, Any] = {}
            if style.censor_color:
                kwargs["color"] = style.censor_color
            else:
                mapping["color"] = series_col
            g = g + p9.geom_point(
                data=censored, mapping=p9.aes(**mapping),
                shape=style.censor_shape or "|", size=style.censor_size,
                show_legend=False, inherit_aes=False, **kwargs,
            )

    if spec.reference_line is not None:
        g = g + p9.geom_hline(yintercept=float(spec.reference_line),
                              linetype="dashed", color="#888888", size=0.4)

    y_lo = None
    if style.risk_table and _RISK in kind.supports:
        band = risk_band_data(data, style, spec)
        if len(band):
            y_lo = float(band["y"].min()) - style.risk_row_height * 0.6
            if style.grid == "both":
                ## The band is text, not data: vertical gridlines running
                ## through it read as a table ruling nobody drew (ADR-0004
                ## reserves the region free of them). Masked in the panel's
                ## own fill, under the counts.
                g = g + p9.annotate(
                    "rect", xmin=-np.inf, xmax=np.inf, ymin=-np.inf,
                    ymax=-style.risk_row_height * 0.4,
                    fill=style.panel_bg or "#ffffff", alpha=1.0)
            g = g + p9.geom_text(
                data=band,
                mapping=p9.aes(x="time", y="y", label="count", color=series_col),
                size=style.risk_font_size, show_legend=False, inherit_aes=False,
            )

    if spec.facet_by and "_facet" in data.columns:
        order = [f for f in spec.facet_order if f in set(data["_facet"])] \
            or list(dict.fromkeys(data["_facet"]))
        data["_facet"] = pd.Categorical(data["_facet"], categories=order,
                                        ordered=True)
        g = g + p9.facet_wrap("_facet", nrow=1)

    if needs_fill_scale:
        g = g + p9.scale_fill_manual(values=colours, guide=None)
    g = g + _colour_scale(data, series_col, colours,
                          spec.series_label or "Treatment", labels)

    ## A probability gets fixed 0–1 breaks and, with an At-Risk Band, room
    ## below zero for it. Everything else is free: a hazard rate and a count
    ## of survivors have neither an upper bound nor a meaningful 0.25.
    if kind.y in _PROBABILITY_AXES:
        g = g + p9.scale_y_continuous(breaks=[0, 0.25, 0.5, 0.75, 1.0])
    coord_args: dict[str, Any] = {}
    if spec.y_limits:
        coord_args["ylim"] = tuple(spec.y_limits)
    elif y_lo is not None:
        coord_args["ylim"] = (y_lo, 1.02)
    if spec.x_limits:
        coord_args["xlim"] = tuple(spec.x_limits)
    if coord_args:
        g = g + p9.coord_cartesian(**coord_args)

    return (g
            # Centred at-risk labels at t=0 and t=max need room, or they clip.
            + p9.scale_x_continuous(expand=(0.07, 0))
            + p9.labs(title=spec.title or None, x=spec.x_label,
                      y=spec.y_label or kind.y_label)
            + _theme_for(style))


def _build_forest(data: pd.DataFrame, spec: PlotSpec, style: PlotStyle,
                  kind: PlotKind):
    """Pairwise hazard ratios with their intervals, on a log ratio axis.

    Log scale because a ratio is symmetric there: 0.5 and 2 sit the same
    distance from the line of no effect, which is the whole point of reading
    a forest plot by eye.
    """
    import plotnine as p9

    labels = list(dict.fromkeys(data["label"]))
    colours = style.colour_for(labels)
    data = data.copy()
    data["label"] = pd.Categorical(data["label"], categories=labels[::-1],
                                   ordered=True)

    g = (p9.ggplot(data, p9.aes(x="ratio", y="label", color="label"))
         + p9.geom_vline(xintercept=1.0, linetype="dashed", color="#888888",
                         size=0.4)
         + p9.geom_errorbarh(p9.aes(xmin="ci_lo", xmax="ci_hi"),
                             height=0.0, size=style.line_width,
                             show_legend=False))
    layer, _fill = _point_layer_xy(data, style, "label", x="ratio", y="label")
    g = (g + layer
         + p9.scale_color_manual(values=colours, guide=None)
         + p9.scale_x_log10())
    ## Only x is pinnable: the ratio axis is numeric, the other is the list
    ## of comparisons. A limit must stay positive — log10(0) has no where.
    if spec.x_limits and all(v > 0 for v in spec.x_limits):
        g = g + p9.coord_cartesian(xlim=tuple(spec.x_limits))
    return (g
            + p9.labs(title=spec.title or None,
                      x=spec.x_label or "Hazard ratio (log scale)",
                      y=spec.y_label or kind.y_label)
            + _theme_for(style))


def _build_distribution(data: pd.DataFrame, spec: PlotSpec, style: PlotStyle,
                        kind: PlotKind):
    """The distribution of individual lifespans, one density per treatment."""
    import plotnine as p9

    series_col = _series_column(data)
    labels = list(dict.fromkeys(data[series_col]))
    colours = style.colour_for(labels)

    g = (p9.ggplot(data, p9.aes(x="value", color=series_col, fill=series_col))
         + p9.geom_density(alpha=style.ci_alpha, size=style.line_width))
    if spec.facet_by and "_facet" in data.columns:
        g = g + p9.facet_wrap("_facet", nrow=1)
    coord_args = {}
    if spec.x_limits:
        coord_args["xlim"] = tuple(spec.x_limits)
    if spec.y_limits:
        coord_args["ylim"] = tuple(spec.y_limits)
    if coord_args:
        ## coord_cartesian, never scale limits: a scale limit DROPS the data
        ## outside it before the density is estimated, so zooming would
        ## silently re-shape the curves.
        g = g + p9.coord_cartesian(**coord_args)
    return (g
            + _colour_scale(data, series_col, colours,
                            spec.series_label or "Treatment", labels)
            + p9.scale_fill_manual(values=colours, guide=None)
            + p9.labs(title=spec.title or None, x=spec.x_label,
                      y=spec.y_label or kind.y_label)
            + _theme_for(style))


def _build_interaction(data: pd.DataFrame, spec: PlotSpec, style: PlotStyle,
                       kind: PlotKind):
    """Median lifespan by factor level, one line per level of the others.

    Non-parallel lines are the interaction — which is why the lines are drawn
    at all rather than leaving four disconnected points. The x axis is the
    first varying factor's levels in the Focus's order (``x`` arrives as an
    ordered Categorical from :func:`interaction_data`).
    """
    import plotnine as p9

    labels = list(dict.fromkeys(data["label"]))
    colours = style.colour_for(labels)

    g = (p9.ggplot(data, p9.aes(x="x", y="value", color="label", group="label"))
         + p9.geom_line(size=style.line_width)
         + p9.geom_errorbar(p9.aes(ymin="ci_lo", ymax="ci_hi"), width=0.06,
                            size=style.line_width * 0.8, show_legend=False))
    layer, _fill = _point_layer_xy(data, style, "label", x="x", y="value")
    g = g + layer
    ## Only y is pinnable: the other axis is the factor's levels.
    if spec.y_limits:
        g = g + p9.coord_cartesian(ylim=tuple(spec.y_limits))
    return (g
            + _colour_scale(data, "label", colours,
                            spec.series_label or "Treatment", labels)
            + p9.labs(title=spec.title or None, x=spec.x_label or None,
                      y=spec.y_label or kind.y_label)
            + _theme_for(style))


def _point_layer_xy(points: pd.DataFrame, style: PlotStyle, series_col: str,
                    x: str = "time", y: str = "value"):
    """:func:`_point_layer` over an arbitrary pair of columns — the forest and
    interaction plots put their markers on a category, not on a time."""
    return _point_layer(points, style, series_col, x=x, y=y, always=True)


def _point_layer(points: pd.DataFrame, style: PlotStyle, series_col: str,
                 x: str = "time", y: str = "value", always: bool = False):
    """``(layer, maps_fill)`` for the markers drawn on the curve.

    Outline and interior are two aesthetics, not one: matplotlib draws a
    filled marker's edge from ``color`` and its interior from ``fill``, with
    ``stroke`` as the edge weight. So an outlined point needs the curve colour
    in ``fill`` and the outline colour in ``color`` — the reverse of an
    un-outlined one, which is simply drawn in the curve colour.
    """
    import plotnine as p9

    shape = style.point_shape if style.point_shape in POINT_SHAPES else "o"
    stroke = max(0.0, float(style.point_stroke))
    mapping: dict[str, str] = {"x": x, "y": y}
    kwargs: dict[str, Any] = {
        "shape": shape,
        ## On a forest or interaction plot the marker IS the estimate, so it
        ## is never optional and never vanishingly small — the "draw points"
        ## toggle governs decoration on a curve, not the data itself.
        "size": max(style.point_size, 2.0) if always else style.point_size,
        "alpha": 1.0 if always else style.point_alpha,
    }
    maps_fill = False

    if stroke > 0 and shape in FILLED_SHAPES:
        kwargs["stroke"] = stroke
        ## The edge.
        if style.point_stroke_color:
            kwargs["color"] = style.point_stroke_color
        else:
            mapping["color"] = series_col
        ## The interior.
        if style.point_fill == "none":
            kwargs["fill"] = "none"
        elif style.point_fill:
            kwargs["fill"] = style.point_fill
        else:
            mapping["fill"] = series_col
            maps_fill = True
    else:
        ## No outline: one colour, and an explicit fill still wins so a hollow
        ## marker is reachable without turning the outline on.
        if style.point_fill and style.point_fill != "none":
            kwargs["color"] = style.point_fill
        else:
            mapping["color"] = series_col

    return p9.geom_point(data=points, mapping=p9.aes(**mapping),
                         show_legend=False, inherit_aes=False, **kwargs), maps_fill


def _theme_for(style: PlotStyle):
    import plotnine as p9

    base = getattr(p9, style.theme, p9.theme_classic)
    families = _lf.font_families(style)
    ink = style.text_color or "#000000"
    lw = max(0.0, float(style.line_pt))

    overrides: dict[str, Any] = {
        ## Pin every element to the same resolved face. Without it some
        ## elements take the theme's default and others the requested family,
        ## which reads as one font mysteriously condensing at certain sizes.
        "text": p9.element_text(family=families, color=ink),
        "figure_size": (style.width_mm / 25.4, style.height_mm / 25.4),
        "legend_position": style.legend_position,
        "legend_key": p9.element_blank(),
        "plot_title": p9.element_text(size=style.size_of("title"), color=ink),
        "axis_title": p9.element_text(size=style.size_of("axis_title"),
                                      color=ink),
        "axis_text": p9.element_text(size=style.size_of("tick"), color=ink),
        "legend_text": p9.element_text(size=style.size_of("legend"), color=ink),
        "legend_title": p9.element_text(size=style.size_of("legend"), color=ink),
        "strip_text": p9.element_text(size=style.size_of("strip"), color=ink),
        "axis_line": p9.element_line(size=lw),
        "axis_ticks": p9.element_line(size=lw),
        "panel_grid_minor": p9.element_blank(),
    }

    ## Gridlines are off by default here: a survivorship curve is read against
    ## its own steps, and horizontal rules at 0.25/0.5/0.75 compete with them.
    ## When asked for they are DRAWN, not merely kept: theme_classic (the
    ## default theme) has none of its own, so "keep the theme's gridlines"
    ## made y and both do nothing on it.
    rule = p9.element_line(color="#d9d9d9", size=max(0.3, lw * 0.6))
    if style.grid == "y":
        overrides["panel_grid_major_y"] = rule
        overrides["panel_grid_major_x"] = p9.element_blank()
    elif style.grid == "both":
        overrides["panel_grid_major_x"] = rule
        overrides["panel_grid_major_y"] = rule
    else:
        overrides["panel_grid_major"] = p9.element_blank()

    if style.strip_style == "boxed":
        overrides["strip_background"] = p9.element_rect(
            fill=style.strip_bg or "#d9d9d9", color=ink, size=lw)
        ## A boxed strip reads as detached unless the panel is bordered too.
        overrides["panel_border"] = p9.element_rect(color=ink, size=lw,
                                                   fill="none")
    else:
        overrides["strip_background"] = p9.element_blank()
    if style.panel_border and "panel_border" not in overrides:
        overrides["panel_border"] = p9.element_rect(color=ink, size=lw,
                                                   fill="none")
    if style.panel_bg:
        overrides["panel_background"] = p9.element_rect(fill=style.panel_bg)

    ## theme_matplotlib is the one plotnine theme built from an rc dict
    ## rather than (base_size, base_family) — passing those was a TypeError
    ## the moment the theme was picked. The overrides above set every text
    ## element's size and family explicitly, so nothing is lost by not
    ## having base arguments to give it.
    if base is p9.theme_matplotlib:
        themed = base()
    else:
        themed = base(base_size=style.base_size, base_family=families[0])
    return themed + p9.theme(**overrides)


def forest_data(hazard_ratios: pd.DataFrame, spec: PlotSpec) -> pd.DataFrame:
    """One row per pairwise comparison: the ratio and its interval, labelled
    with the Focus's display names as every other figure's legend is."""
    if hazard_ratios is None or not len(hazard_ratios):
        return pd.DataFrame(columns=["label", "ratio", "ci_lo", "ci_hi"])
    hr = hazard_ratios.copy()
    names = spec.display_names or {}
    out = pd.DataFrame({
        "label": (hr["group1"].astype(str).map(lambda t: names.get(t, t))
                  + " vs "
                  + hr["group2"].astype(str).map(lambda t: names.get(t, t))),
        "ratio": hr["hazard_ratio"].astype(float),
        "ci_lo": hr["hr_ci_lo"].astype(float),
        "ci_hi": hr["hr_ci_hi"].astype(float),
    })
    ## A ratio whose interval touches zero cannot be drawn on a log axis;
    ## the matplotlib forest clips these the same way.
    return out[(out["ratio"] > 0) & (out["ci_lo"] > 0)]


def distribution_data(individual_data: pd.DataFrame, spec: PlotSpec,
                      factors: tuple[str, ...] = ()) -> pd.DataFrame:
    """One row per individual death: the lifespan and its treatment.

    Censored individuals are excluded — their lifespan is unknown, not the
    time they were last seen, and a density over last-seen times would be a
    different (and misleading) figure.
    """
    df = individual_data
    if df is None or not len(df):
        return pd.DataFrame(columns=["value", "treatment", "label"])
    df = df[df["event"] == 1] if "event" in df.columns else df
    treatments = df["treatment"].astype(str)
    wanted = [t for t in (spec.treatments or [])
              if t in set(treatments)] or list(dict.fromkeys(treatments))
    df = df[treatments.isin(wanted)]
    out = pd.DataFrame({
        "value": df["time"].astype(float),
        "treatment": df["treatment"].astype(str),
    })
    out["label"] = out["treatment"].map(
        lambda t: spec.display_names.get(t, t))
    if spec.facet_by:
        out = _apply_facet(out, spec, factors)
    return out


def interaction_data(individual_data: pd.DataFrame,
                     spec: PlotSpec) -> pd.DataFrame:
    """Each factorial cell's Kaplan-Meier median lifespan and its 95%
    confidence interval, shaped for the interaction plot: the first varying
    factor's level on x, one line per combination of the others.

    The same statistic, by the same function, as the analysis figure
    (:func:`plotting.cell_lifespan`): censoring-aware, censored individuals
    included as censored, never dropped or counted as deaths. A cell whose
    survival never falls to 0.5 has no median and no point; a limit the band
    never reaches gets no bar on that side. Cells follow the Spec's
    (Focus-ordered) treatments, so x and the lines run in the Focus's order.
    """
    from .plotting import cell_lifespan

    empty = pd.DataFrame(columns=["x", "value", "ci_lo", "ci_hi", "label"])
    df = individual_data
    if df is None or not len(df) or "treatment" not in df.columns:
        return empty
    treatments = df["treatment"].astype(str)
    order = ([t for t in (spec.treatments or []) if t in set(treatments)]
             or list(dict.fromkeys(treatments)))
    if not all("/" in t for t in order):
        ## Not factorial: nothing to cross.
        return empty
    rows = []
    for treatment in order:
        level, series = treatment.split("/", 1)
        stat = cell_lifespan(df[(treatments == treatment).to_numpy()])
        if stat is None:
            continue
        value, low, high = stat
        rows.append({"x": level, "value": value,
                     "ci_lo": low if np.isfinite(low) else value,
                     "ci_hi": high if np.isfinite(high) else value,
                     "series": series})
    out = pd.DataFrame(rows)
    if out.empty:
        return empty
    levels = list(dict.fromkeys(t.split("/", 1)[0] for t in order))
    out["x"] = pd.Categorical(out["x"], categories=levels, ordered=True)
    out["label"] = out["series"].map(lambda s: spec.display_names.get(s, s))
    return out


def data_for(experiment, spec: PlotSpec,
             lifetables: pd.DataFrame | None = None, focus=None) -> pd.DataFrame:
    """The prepared frame for one Spec under one Focus, whatever its kind needs.

    The three sources match the report's own builders (``plot_registry``):
    lifetables for the series plots, the individual data for distributions
    and interactions, the saved hazard ratios for the forest — each from the
    Focus's own ``analysis/<focus>/``. Curves follow the Focus's order and the
    Spec only narrows them (:func:`effective_spec`).
    """
    focus = focus_of(experiment, focus)
    kind = kind_for(spec)
    factors = tuple(focus.varying_factors) if focus is not None else ()
    if kind.source == "lifetables":
        lt = lifetables if lifetables is not None else _load_lifetables(experiment, focus)
        available = list(dict.fromkeys(lt["treatment"].astype(str))) if len(lt) else []
        return series_data(lt, effective_spec(spec, focus, available), kind,
                           factors=factors)
    if kind.source == "hazard_ratios":
        return forest_data(_load_hazard_ratios(experiment, focus),
                           effective_spec(spec, focus))
    individual = _load_individual_data(experiment, focus)
    available = (list(dict.fromkeys(individual["treatment"].astype(str)))
                 if len(individual) and "treatment" in individual.columns else [])
    spec = effective_spec(spec, focus, available)
    if kind.geom == "interaction":
        return interaction_data(individual, spec)
    return distribution_data(individual, spec, factors=factors)


def _saved(experiment, focus, kind: str, stem: str) -> pd.DataFrame | None:
    """A CSV from the Focus's saved analysis, or ``None`` when absent."""
    if focus is None:
        return None
    outs = experiment.outputs(focus)
    path = outs.data(stem) if kind == "data" else outs.stats(stem)
    return pd.read_csv(path) if path.is_file() else None


def _load_individual_data(experiment, focus=None) -> pd.DataFrame:
    """The Focus's saved individual-level frame; fall back to loading it."""
    focus = focus_of(experiment, focus)
    saved = _saved(experiment, focus, "data", "individual_data")
    if saved is not None:
        return saved
    data, _ = experiment.load(focus=focus)
    return data


def _load_hazard_ratios(experiment, focus=None) -> pd.DataFrame:
    """The Focus's saved pairwise hazard ratios. Never recomputed here — a Cox
    fit is analysis, and the Plot Editor must not silently run one."""
    saved = _saved(experiment, focus_of(experiment, focus), "stats", "hazard_ratios")
    return saved if saved is not None else pd.DataFrame()


def figure_for(experiment, plot_id: str, spec: PlotSpec | None = None,
               style: PlotStyle | None = None, lifetables: pd.DataFrame | None = None,
               focus=None):
    """Build the ggplot for one of an experiment's Publication Figures."""
    focus = focus_of(experiment, focus)
    spec = (spec or specs_for(experiment, focus).get(plot_id)
            or default_spec(plot_id, experiment.type.resolve_time_label(experiment.config)))
    style = effective_style(style or resolve_style(spec.style, experiment), focus, spec)
    return build_ggplot(data_for(experiment, spec, lifetables, focus), spec, style)


def _load_lifetables(experiment, focus=None) -> pd.DataFrame:
    """Read the Focus's saved lifetables; fall back to computing them."""
    focus = focus_of(experiment, focus)
    saved = _saved(experiment, focus, "data", "lifetables")
    if saved is not None:
        return saved
    from . import lifetable

    data, _ = experiment.load(focus=focus)
    return lifetable.compute_lifetables(data)


def render_all(experiment, fmt: str = "svg", log=None, focus=None) -> list[Path]:
    """Render every curated Publication Figure for one Experiment Directory —
    under one Focus, or (``None``) under each of its Focuses in turn.

    Figures land in ``<experiment>/figures/<focus>/``, each file carrying the
    Focus's name — per member and per Focus, because a Project never pools and
    so has no pooled figure to render. Only Focuses whose saved results are
    current are drawn: an Out of Date or Blocked Focus is named and skipped,
    since a figure of it would describe a slice its config no longer declares.
    """
    emit = log or (lambda _m: None)
    if focus is None:
        written: list[Path] = []
        statuses = {fs.name: fs for fs in experiment.status(check_blocked=False).focuses}
        for each in experiment.focuses():
            fs = statuses.get(each.name)
            if fs is None or not fs.analyzed:
                emit(f"  Focus {each.name!r}: not analysed — no figures rendered.")
                continue
            if fs.out_of_date:
                emit(f"  Focus {each.name!r}: results out of date "
                     f"({'; '.join(fs.out_of_date_reasons)}) — re-run first.")
                continue
            written += render_all(experiment, fmt=fmt, log=log, focus=each)
        return written
    written = []
    ## Only the plots the container's plot_specs.yaml actually defines — the
    ## sister app's rule. specs_for() fills defaults for the whole Plot Set
    ## so the EDITOR can offer every figure; rendering those defaults headless
    ## would produce a dozen figures nobody curated, and "render" would stop
    ## meaning "render my figures".
    specs = curated_specs(experiment)
    if not specs:
        emit(f"{experiment.name}: nothing curated in plot_specs.yaml — "
             f"no figures rendered. Curate them in the Plot Editor first.")
        return written

    ## A Spec is the Project's, so it meets every Focus of every member — but
    ## a figure is drawn only where it is a question the slice asks. A
    ## curated km_faceted under a one-factor Focus used to fall through to a
    ## plain KM saved as km_faceted_<focus>, a file whose name lies.
    offered = {_SPEC_ALIASES.get(p, p) for p in _offered_plot_ids(experiment, focus)}
    lifetables = None
    for plot_id, spec in specs.items():
        if plot_id not in PLOT_TYPES:
            continue
        if plot_id not in offered:
            emit(f"  {plot_id}: not offered — {_not_offered_reason(plot_id, focus)}"
                 f" — skipped.")
            continue
        try:
            if kind_for(spec).source == "lifetables" and lifetables is None:
                lifetables = _load_lifetables(experiment, focus)
            style = effective_style(resolve_style(spec.style, experiment), focus, spec)
            data = data_for(experiment, spec, lifetables, focus)
            if data.empty:
                ## A forest with no saved pairwise hazard ratios, an
                ## interaction plot whose cells have no median: named and
                ## skipped, not an error — the other figures still render.
                emit(f"  {plot_id}: no data under Focus {focus.name!r} — skipped.")
                continue
            g = build_ggplot(data, spec, style)
            target = (experiment.figures_dir / focus.slug
                      / f"{plot_id}_{focus.slug}.{fmt}")
            save_figure(g, target, style)
            written.append(target)
            emit(f"  wrote {target.name}")
        except Exception as exc:  # noqa: BLE001 - one bad spec, not one dead run
            emit(f"  {plot_id}: skipped ({exc})")
    return written
