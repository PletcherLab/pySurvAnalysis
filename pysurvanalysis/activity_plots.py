"""Figures of a DAM recording's activity (ADR-0017): the raster, activity over
time, activity by treatment, and each tube's movement trace.

Every figure takes an :class:`~pysurvanalysis.activity.ActivityResult` and the
Focus's look (``colours``, ``display_names``), draws its treatments in the
Focus's order, and returns a matplotlib Figure. Time is in **hours from the
start of the monitor's recording** whatever the run's time unit, as the
settings' windows and bins are. :func:`draw_tube` is one tube on one axes,
shared with the Chamber QC viewer.
"""

from __future__ import annotations

import math
from typing import Optional

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.ticker import MaxNLocator

from . import activity as act
from .dam import CENSORED, DEAD, NEVER_ALIVE
from .plotting import _name, _treatment_colors

HOURS_LABEL = "Hours from the start of the recording"
#: Activity over time is drawn while at least this many of a treatment's
#: flies are alive: one or two flies' counts are not a treatment's mean. The
#: table keeps every bin, with how many flies it holds.
MIN_FLIES_DRAWN = 3
#: The marks of a fly's end: dead (red) or alive at the last reading (green),
#: as DAMSurvival's traces mark them.
DEAD_COLOUR, CENSORED_COLOUR = "#dc2626", "#16a34a"
TRACE_COLOUR = "#334155"


def _colours(result: act.ActivityResult, colours: Optional[dict]) -> dict[str, str]:
    return _treatment_colors(list(result.order), colours)


def _treatments(result: act.ActivityResult) -> list[str]:
    present = set(result.treatments.values())
    return [t for t in result.order if t in present] + \
        sorted(present - set(result.order))


def _grid(n: int, cols: int) -> tuple[int, int]:
    cols = max(1, min(cols, n))
    return int(math.ceil(n / cols)), cols


def _minutes(value) -> str:
    return f"{act._plain(float(value)):g}"


# ---------------------------------------------------------------------------
# One tube
# ---------------------------------------------------------------------------

def draw_tube(ax, tube, *, title: str | None = None, compact: bool = False) -> None:
    """*tube*'s counts at each reading, with its end marked: a red line and
    dot where the fly died, green at the last reading for one alive then.
    A fly never alive is drawn grey, with no mark."""
    hours, counts = tube.hours, tube.counts
    never = tube.fate.fate == NEVER_ALIVE
    ax.plot(hours, counts, color="#94a3b8" if never else TRACE_COLOUR,
            linewidth=0.4 if compact else 0.7)
    if tube.fate.hours is not None:
        colour = DEAD_COLOUR if tube.fate.fate == DEAD else CENSORED_COLOUR
        ax.axvline(tube.fate.hours, color=colour, linewidth=0.8 if compact else 1.2,
                   alpha=0.8)
        at = int(np.argmin(np.abs(hours - tube.fate.hours)))
        ax.plot([tube.fate.hours], [counts[at]], "o", color=colour,
                markersize=2.5 if compact else 5)
    last = float(hours[-1]) if len(hours) else 1.0
    ax.set_xlim(0, last * 1.02)
    ax.set_ylim(bottom=0)
    ax.yaxis.set_major_locator(MaxNLocator(nbins=4, integer=True))
    if title:
        ax.set_title(title, fontsize=7 if compact else 10)
    if compact:
        ax.tick_params(labelsize=6, length=2, pad=1)
    else:
        ax.set_xlabel(HOURS_LABEL)
        ax.set_ylabel("Movement counts per reading")


def fate_text(tube) -> str:
    """``dead at 31.5 h``, ``alive at 72 h (censored)`` or ``never alive``."""
    if tube.fate.fate == DEAD:
        return f"dead at {tube.fate.hours:.1f} h"
    if tube.fate.fate == CENSORED:
        return f"alive at the last reading, {tube.fate.hours:.1f} h (censored)"
    return "never alive (not analysed)"


def plot_tube_traces(result: act.ActivityResult, *, colours: Optional[dict] = None,
                     display_names: Optional[dict] = None, cols: int = 8):
    """Every fly's trace, one small panel each, grouped by treatment in the
    Focus's order: the check of each death time by eye."""
    shades = _colours(result, colours)
    panels = [(c, t) for t in _treatments(result)
              for c in sorted(result.chambers_of(t),
                              key=lambda c: (result.tubes[c].monitor, result.tubes[c].channel))]
    rows, cols = _grid(max(1, len(panels)), cols)
    ## Constrained, so the title clears the first row of panel titles
    ## however many rows a recording has (tight_layout ignores a suptitle).
    fig, axes = plt.subplots(rows, cols, figsize=(1.7 * cols, 1.25 * rows + 0.6),
                             squeeze=False, layout="constrained")
    for ax in axes.flat[len(panels):]:
        ax.set_visible(False)
    for ax, (chamber, treatment) in zip(axes.flat, panels):
        draw_tube(ax, result.tubes[chamber], compact=True)
        ax.set_title(f"{chamber} · {_name(treatment, display_names)}", fontsize=6.5,
                     color=shades.get(treatment, TRACE_COLOUR))
    fig.suptitle("Movement of each fly — red: died; green: alive at the last "
                 "reading", fontsize=10)
    fig.supxlabel(HOURS_LABEL, fontsize=8)
    fig.supylabel("Counts per reading", fontsize=8)
    return fig


# ---------------------------------------------------------------------------
# The raster
# ---------------------------------------------------------------------------

def plot_activity_raster(result: act.ActivityResult, *, colours: Optional[dict] = None,
                         display_names: Optional[dict] = None, cols: int = 2):
    """One panel per treatment: a row per fly, longest-lived at the bottom,
    its counts in each bin as a colour, blank once it died. One colour scale
    for every panel, capped at the 99th percentile of all bins (R's
    ``MakeRasterPlots``)."""
    width = result.settings["raster_bin_minutes"]
    treatments = _treatments(result)
    blocks = []
    for treatment in treatments:
        ## Longest-lived first is row 0, drawn at the bottom.
        chambers = act.lifespan_order(result.tubes, result.chambers_of(treatment))
        edges, matrix = act.raster(result.tubes, chambers, width)
        blocks.append((treatment, chambers, edges, matrix))
    finite = np.concatenate([m[np.isfinite(m)] for *_x, m in blocks if m.size] or [np.zeros(1)])
    top = float(np.quantile(finite, 0.99)) if finite.size else 1.0
    top = top if top > 0 else 1.0
    rows, cols = _grid(max(1, len(blocks)), cols)
    fig, axes = plt.subplots(rows, cols, figsize=(7.0 * cols, 3.6 * rows), squeeze=False,
                             layout="constrained")
    for ax in axes.flat[len(blocks):]:
        ax.set_visible(False)
    mesh = None
    cmap = plt.get_cmap("viridis").with_extremes(bad="white")
    for ax, (treatment, chambers, edges, matrix) in zip(axes.flat, blocks):
        if matrix.size:
            mesh = ax.pcolormesh(edges, np.arange(len(chambers) + 1),
                                 np.ma.masked_invalid(np.minimum(matrix, top)),
                                 cmap=cmap, vmin=0, vmax=top, shading="flat")
        ax.set_title(f"{_name(treatment, display_names)} — {len(chambers)} flies",
                     color=_colours(result, colours).get(treatment))
        ax.set_xlabel(HOURS_LABEL)
        ax.set_ylabel("Fly (longest-lived at the bottom)")
        ax.set_yticks([])
    if mesh is not None:
        bar = fig.colorbar(mesh, ax=list(axes.flat[:len(blocks)]), shrink=0.85)
        bar.set_label(f"Counts per {_minutes(width)} min (capped at the 99th percentile, "
                      f"{top:g})")
    fig.suptitle("Activity raster")
    return fig


# ---------------------------------------------------------------------------
# Over time, and by treatment
# ---------------------------------------------------------------------------

def plot_activity_over_time(result: act.ActivityResult, *, colours: Optional[dict] = None,
                            display_names: Optional[dict] = None):
    """Mean counts per hour of each treatment's flies in each bin, with a
    band of ± one SEM; a bin counts only the flies alive through it."""
    table = result.over_time
    if table is None or not len(table):
        table = act.over_time(result.tubes, result.treatments,
                              result.settings["bin_minutes"], result.order)
    shades = _colours(result, colours)
    fig, ax = plt.subplots(figsize=(10, 5))
    for treatment in _treatments(result):
        rows = table[(table["treatment"] == treatment) & (table["n"] >= MIN_FLIES_DRAWN)]
        if not len(rows):
            continue
        x = (rows["bin_start_hours"] + rows["bin_end_hours"]).to_numpy() / 2.0
        y = rows["mean"].to_numpy(dtype=float)
        sem = np.nan_to_num(rows["sem"].to_numpy(dtype=float))
        colour = shades.get(treatment)
        ax.plot(x, y, color=colour, linewidth=1.5, label=_name(treatment, display_names))
        ax.fill_between(x, y - sem, y + sem, color=colour, alpha=0.2, linewidth=0)
    ax.set_xlabel(HOURS_LABEL)
    ax.set_ylabel("Activity (counts per hour)")
    ax.set_xlim(left=0)
    ax.set_ylim(bottom=0)
    ax.set_title(f"Activity over time — flies alive through each "
                 f"{_minutes(result.settings['bin_minutes'])}-minute bin, mean ± SEM, "
                 f"while {MIN_FLIES_DRAWN} or more are alive")
    ax.grid(True, alpha=0.3)
    if ax.get_legend_handles_labels()[0]:
        ax.legend(loc="best", frameon=True)
    fig.tight_layout()
    return fig


def plot_activity_by_treatment(result: act.ActivityResult, *, colours: Optional[dict] = None,
                               display_names: Optional[dict] = None):
    """One panel per window: each treatment's mean counts per hour while
    alive, ± one SEM, over its flies' own values, with how many flies."""
    summary, table = result.summary, result.per_tube
    windows = list(dict.fromkeys(summary["window"])) if len(summary) else []
    shades = _colours(result, colours)
    n = max(1, len(windows))
    fig, axes = plt.subplots(1, n, figsize=(max(5.0, 1.2 * len(result.order) + 2.5) * n, 5),
                             squeeze=False)
    rng = np.random.default_rng(0)
    for ax, window in zip(axes.flat, windows):
        part = summary[summary["window"] == window]
        labels = list(part["treatment"])
        x = np.arange(len(labels))
        means = part["mean"].to_numpy(dtype=float)
        sems = np.nan_to_num(part["sem"].to_numpy(dtype=float))
        ax.bar(x, means, yerr=sems, capsize=4, edgecolor="black", linewidth=0.5,
               color=[shades.get(t) for t in labels], alpha=0.85)
        for i, treatment in enumerate(labels):
            values = table.loc[(table["window"] == window) & (table["treatment"] == treatment),
                               "counts_per_hour"].to_numpy(dtype=float)
            ax.scatter(i + rng.uniform(-0.18, 0.18, len(values)), values, s=8,
                       color="black", alpha=0.5, zorder=3, linewidths=0)
        top = max([float(np.nanmax(means + sems))] if len(means) else [0.0])
        for i, count in enumerate(part["n"]):
            ax.text(i, 0, f"n={int(count)}", ha="center", va="bottom", fontsize=8,
                    color="white" if means[i] > 0.08 * max(top, 1e-9) else "black")
        ax.set_xticks(x)
        ax.set_xticklabels([_name(t, display_names) for t in labels], rotation=30,
                           ha="right")
        ax.set_ylabel("Activity while alive (counts per hour)")
        ax.set_title(str(window))
        ax.grid(axis="y", alpha=0.3)
    for ax in axes.flat[len(windows):]:
        ax.set_visible(False)
    fig.suptitle("Activity by treatment — mean ± SEM, a dot per fly")
    fig.tight_layout()
    return fig
