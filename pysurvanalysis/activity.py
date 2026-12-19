"""Activity of the flies in a DAM recording: how much each moved while alive
(ADR-0017).

A DAM monitor counts each tube's beam crossings at every reading. Besides when
each fly died (:mod:`pysurvanalysis.dam`), that says how active it was, which
DAMSurvival measured too. Everything here reads a run's tubes
(:func:`pysurvanalysis.dam.tubes`) and the treatment each fly has under the
run's Focus, and nothing here draws (:mod:`pysurvanalysis.activity_plots`
does).

**Activity in a window** is a fly's movement counts per hour **while it was
alive** within a span of hours from the start of its monitor's recording:
the counts of the readings after the window's start up to the earlier of
the window's end and the fly's death (its last reading, for a fly
censored), divided by those hours. A fly dead before a window starts has no
activity in it. DAMSurvival's R code (``GetHoursActivity``) summed the
counts of the first hours whether the fly was alive or not, and dropped the
tubes that summed to 0; counting only the hours alive keeps a fly's death
out of its activity, and each fly's ``counts`` and ``hours_alive`` are kept
beside its rate so the R number can be had from them.

Per window, the treatments are compared by a one-way ANOVA (as the R code
did) and a Kruskal-Wallis test, and each pair by a Welch t-test with a
Bonferroni adjustment, as the survival comparisons are adjusted.

**Activity over time** is the same rate in bins of *bin_minutes*, counting in
each bin only the flies alive for the whole of it, so a dying fly's last
hours do not pull the mean down. The **raster** sums each fly's counts in
bins of *raster_bin_minutes* up to its death.

The settings are ``input.activity`` (:func:`settings`); like
``input.death_detection`` they apply to DAM recordings only.
"""

from __future__ import annotations

import math
import warnings
from collections.abc import Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from itertools import combinations
from typing import Any

import numpy as np
import pandas as pd

from .dam import CENSORED

#: The config key, under ``input:``.
ACTIVITY_KEY = "activity"

#: R's default: the first 24 hours; DAMSurvival's port added bins of an hour
#: and rasters of 30 minutes.
DEFAULT_ACTIVITY: dict[str, Any] = {
    "windows_hours": [[0, 24]],
    "bin_minutes": 60,
    "raster_bin_minutes": 30,
}

PER_TUBE_COLUMNS = ("window", "chamber", "treatment", "fate", "alive_until_hours",
                    "hours_alive", "counts", "counts_per_hour")
SUMMARY_COLUMNS = ("window", "treatment", "n", "mean", "sd", "sem", "median")
TESTS_COLUMNS = ("window", "n_treatments", "n_flies", "anova_F", "anova_p",
                 "kruskal_H", "kruskal_p")
PAIRWISE_COLUMNS = ("window", "group1", "group2", "mean1", "mean2", "difference",
                    "t", "df", "p_value", "p_bonferroni", "significant_0.05")
OVER_TIME_COLUMNS = ("bin_start_hours", "bin_end_hours", "treatment", "n", "mean", "sem")


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------

def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _window(value: Any) -> tuple[float, float] | None:
    """``[start, end]`` hours, start ≥ 0 and end after it; else ``None``."""
    if isinstance(value, (str, bytes)) or not hasattr(value, "__len__") or len(value) != 2:
        return None
    start, end = _number(value[0]), _number(value[1])
    if start is None or end is None or start < 0 or end <= start:
        return None
    return start, end


def settings(section: Any = None) -> dict[str, Any]:
    """The activity settings: *section* (``input.activity``) over
    :data:`DEFAULT_ACTIVITY`, windows as ``[start, end]`` hours. A value that
    cannot be read keeps the default; :func:`problems` names it."""
    out = {"windows_hours": [list(w) for w in DEFAULT_ACTIVITY["windows_hours"]],
           "bin_minutes": DEFAULT_ACTIVITY["bin_minutes"],
           "raster_bin_minutes": DEFAULT_ACTIVITY["raster_bin_minutes"]}
    if not isinstance(section, Mapping):
        return out
    windows = section.get("windows_hours")
    if isinstance(windows, (list, tuple)) and windows:
        read = [_window(w) for w in windows]
        if all(w is not None for w in read):
            out["windows_hours"] = [[_plain(a), _plain(b)] for a, b in read]
    for key in ("bin_minutes", "raster_bin_minutes"):
        value = _number(section.get(key, out[key]))
        if value is not None and value > 0:
            out[key] = _plain(value)
    return out


def _plain(value: float) -> float | int:
    """A whole number as an int, so settings compare and print as written."""
    return int(value) if float(value).is_integer() else float(value)


def problems(section: Any) -> list[str]:
    """What is wrong with ``input.activity`` as written."""
    key = f"`input.{ACTIVITY_KEY}"
    if section is None:
        return []
    if not isinstance(section, Mapping):
        return [f"{key}:` must be a mapping, e.g. `{{windows_hours: [[0, 24]], "
                f"bin_minutes: 60, raster_bin_minutes: 30}}`."]
    out: list[str] = []
    unknown = sorted(set(map(str, section)) - set(DEFAULT_ACTIVITY))
    if unknown:
        out.append(f"{key}` has no setting {', '.join(unknown)} (it has "
                   f"{', '.join(DEFAULT_ACTIVITY)}).")
    if "windows_hours" in section:
        windows = section["windows_hours"]
        if not isinstance(windows, (list, tuple)) or not windows:
            out.append(f"{key}.windows_hours` must be a list of [start, end] hours, "
                       f"e.g. [[0, 24], [24, 48]] (it is {windows!r}).")
        else:
            bad = [w for w in windows if _window(w) is None]
            if bad:
                out.append(f"{key}.windows_hours` has {', '.join(map(repr, bad))}: each "
                           f"window is [start, end] in hours from the start of the "
                           f"recording, start 0 or more and end after it.")
    for name in ("bin_minutes", "raster_bin_minutes"):
        if name in section:
            value = _number(section[name])
            if value is None or value <= 0:
                out.append(f"{key}.{name}` must be a number of minutes above 0 "
                           f"(it is {section[name]!r}).")
    return out


def window_name(window) -> str:
    """``0–24 h``: how a window is named in every table and figure."""
    start, end = window
    return f"{_plain(start):g}–{_plain(end):g} h"


# ---------------------------------------------------------------------------
# Per fly
# ---------------------------------------------------------------------------

def _alive_readings(tube, start: float, end: float) -> tuple[float, float]:
    """``(counts, hours)`` of *tube*'s fly alive between *start* and *end*
    hours: the readings after *start* up to the earlier of *end* and its
    death. ``(0, 0)`` when it was dead before *start*."""
    until = tube.alive_until
    if until is None:
        return 0.0, 0.0
    stop = min(float(end), float(until))
    if stop <= start:
        return 0.0, 0.0
    hours = tube.hours
    inside = (hours > start) & (hours <= stop)
    return float(np.sum(tube.counts[inside])), stop - float(start)


def per_tube(tubes: Mapping[str, Any], treatments: Mapping[str, str],
             windows) -> pd.DataFrame:
    """One row per fly and window: its counts and hours alive in the window
    and their rate (:data:`PER_TUBE_COLUMNS`). *treatments* maps each fly
    analysed (chamber id) to its treatment; a tube not in it is left out."""
    rows = []
    for window in windows:
        start, end = float(window[0]), float(window[1])
        name = window_name(window)
        for chamber, treatment in treatments.items():
            tube = tubes.get(chamber)
            if tube is None or tube.alive_until is None:
                continue
            counts, hours = _alive_readings(tube, start, end)
            if hours <= 0:
                continue
            rows.append({"window": name, "chamber": chamber, "treatment": str(treatment),
                         "fate": tube.fate.fate, "alive_until_hours": tube.alive_until,
                         "hours_alive": hours, "counts": counts,
                         "counts_per_hour": counts / hours})
    return pd.DataFrame(rows, columns=list(PER_TUBE_COLUMNS))


def _in_order(frame: pd.DataFrame, order: list[str]) -> list[str]:
    present = list(dict.fromkeys(frame["treatment"].astype(str)))
    return [t for t in order if t in present] + [t for t in present if t not in order]


def summary(table: pd.DataFrame, order: list[str]) -> pd.DataFrame:
    """Per window and treatment, in the Focus's order: how many flies, and
    the mean, SD, SEM and median of their counts per hour."""
    rows = []
    for name, part in table.groupby("window", sort=False):
        for treatment in _in_order(part, order):
            values = part.loc[part["treatment"] == treatment, "counts_per_hour"].astype(float)
            n = int(len(values))
            sd = float(values.std(ddof=1)) if n > 1 else float("nan")
            rows.append({"window": name, "treatment": treatment, "n": n,
                         "mean": float(values.mean()), "sd": sd,
                         "sem": sd / math.sqrt(n) if n > 1 else float("nan"),
                         "median": float(values.median())})
    return pd.DataFrame(rows, columns=list(SUMMARY_COLUMNS))


def tests(table: pd.DataFrame, order: list[str]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Per window: the treatments compared overall (one-way ANOVA and
    Kruskal-Wallis) and in pairs (Welch t-tests, Bonferroni-adjusted over the
    window's pairs; ``group1`` the treatment earlier in the Focus's order).
    A window with one treatment has no comparison; a test its data cannot
    support (fewer than two flies in a group, every value equal) has no p.
    """
    from scipy import stats

    overall, pairs = [], []
    for name, part in table.groupby("window", sort=False):
        groups = {t: part.loc[part["treatment"] == t, "counts_per_hour"].astype(float).to_numpy()
                  for t in _in_order(part, order)}
        if len(groups) < 2:
            continue
        values = list(groups.values())
        row = {"window": name, "n_treatments": len(groups),
               "n_flies": int(sum(len(v) for v in values)),
               "anova_F": float("nan"), "anova_p": float("nan"),
               "kruskal_H": float("nan"), "kruskal_p": float("nan")}
        if all(len(v) >= 2 for v in values):
            with _quiet():
                result = stats.f_oneway(*values)
            row["anova_F"], row["anova_p"] = float(result.statistic), float(result.pvalue)
        try:
            with _quiet():
                result = stats.kruskal(*values)
            row["kruskal_H"], row["kruskal_p"] = float(result.statistic), float(result.pvalue)
        except ValueError:              # every value the same
            pass
        overall.append(row)
        window_pairs = []
        for g1, g2 in combinations(groups, 2):
            a, b = groups[g1], groups[g2]
            pair = {"window": name, "group1": g1, "group2": g2,
                    "mean1": float(a.mean()) if len(a) else float("nan"),
                    "mean2": float(b.mean()) if len(b) else float("nan"),
                    "t": float("nan"), "df": float("nan"), "p_value": float("nan")}
            pair["difference"] = pair["mean1"] - pair["mean2"]
            if len(a) >= 2 and len(b) >= 2:
                with _quiet():
                    result = stats.ttest_ind(a, b, equal_var=False)
                if result.pvalue == result.pvalue:
                    pair["t"], pair["p_value"] = float(result.statistic), float(result.pvalue)
                    pair["df"] = float(getattr(result, "df", float("nan")))
            window_pairs.append(pair)
        n_tests = sum(1 for p in window_pairs if p["p_value"] == p["p_value"])
        for pair in window_pairs:
            p = pair["p_value"]
            pair["p_bonferroni"] = min(1.0, p * n_tests) if p == p else float("nan")
            pair["significant_0.05"] = bool(pair["p_bonferroni"] < 0.05) \
                if pair["p_bonferroni"] == pair["p_bonferroni"] else False
        pairs += window_pairs
    return (pd.DataFrame(overall, columns=list(TESTS_COLUMNS)),
            pd.DataFrame(pairs, columns=list(PAIRWISE_COLUMNS)))


@contextmanager
def _quiet():
    """No warning from a test given values it cannot use (all equal, say):
    its p is ``nan``, which the tables print as not computable."""
    with warnings.catch_warnings(), np.errstate(all="ignore"):
        warnings.simplefilter("ignore")
        yield


# ---------------------------------------------------------------------------
# Over time
# ---------------------------------------------------------------------------

def _edges(last: float, width: float) -> np.ndarray:
    n = max(1, int(math.ceil(last / width - 1e-9)))
    return np.arange(n + 1, dtype=float) * width


def over_time(tubes: Mapping[str, Any], treatments: Mapping[str, str],
              bin_minutes: float, order: list[str]) -> pd.DataFrame:
    """Counts per hour by treatment in bins of *bin_minutes* from the start,
    each bin counting only the flies alive for the whole of it
    (:data:`OVER_TIME_COLUMNS`); a bin no fly lived through is left out."""
    width = float(bin_minutes) / 60.0
    chosen = [(c, str(t)) for c, t in treatments.items()
              if c in tubes and tubes[c].alive_until is not None]
    if not chosen:
        return pd.DataFrame(columns=list(OVER_TIME_COLUMNS))
    last = max(float(tubes[c].hours[-1]) for c, _ in chosen)
    edges = _edges(last, width)
    rates: dict[str, list[np.ndarray]] = {}
    for chamber, treatment in chosen:
        tube = tubes[chamber]
        index = np.searchsorted(edges, tube.hours, side="left") - 1
        sums = np.bincount(np.clip(index, 0, len(edges) - 2)[tube.hours > 0],
                           weights=tube.counts[tube.hours > 0], minlength=len(edges) - 1)
        rate = sums / width
        ## Alive for the whole bin: dead no earlier than its end, and the
        ## recording reaching it.
        through = min(float(tube.alive_until), float(tube.hours[-1]))
        rate[edges[1:] > through + 1e-9] = np.nan
        rates.setdefault(treatment, []).append(rate)
    rows = []
    present = [t for t in order if t in rates] + [t for t in rates if t not in order]
    for treatment in present:
        matrix = np.vstack(rates[treatment])
        valid = ~np.isnan(matrix)
        n = valid.sum(axis=0)
        total = np.where(valid, matrix, 0.0).sum(axis=0)
        mean = np.divide(total, n, out=np.full(total.shape, np.nan), where=n > 0)
        squares = (np.where(valid, matrix - mean, 0.0) ** 2).sum(axis=0)
        sd = np.sqrt(np.divide(squares, n - 1, out=np.full(total.shape, np.nan), where=n > 1))
        for i in np.flatnonzero(n > 0):
            rows.append({"bin_start_hours": float(edges[i]), "bin_end_hours": float(edges[i + 1]),
                         "treatment": treatment, "n": int(n[i]), "mean": float(mean[i]),
                         "sem": float(sd[i] / math.sqrt(n[i])) if n[i] > 1 else float("nan")})
    return pd.DataFrame(rows, columns=list(OVER_TIME_COLUMNS))


def raster(tubes: Mapping[str, Any], chambers: list[str],
           bin_minutes: float) -> tuple[np.ndarray, np.ndarray]:
    """``(edges, counts)``: each of *chambers*' counts summed in bins of
    *bin_minutes* from the start, one row per chamber in the order given,
    ``nan`` from the bin its fly died in onwards (a fly censored keeps every
    bin the recording reached)."""
    width = float(bin_minutes) / 60.0
    flies = [tubes[c] for c in chambers if c in tubes]
    if not flies:
        return np.zeros(1), np.zeros((0, 0))
    edges = _edges(max(float(t.hours[-1]) for t in flies), width)
    matrix = np.full((len(flies), len(edges) - 1), np.nan)
    for row, tube in enumerate(flies):
        after = tube.hours > 0
        index = np.clip(np.searchsorted(edges, tube.hours[after], side="left") - 1,
                        0, len(edges) - 2)
        sums = np.bincount(index, weights=tube.counts[after], minlength=len(edges) - 1)
        until = tube.alive_until if tube.alive_until is not None else 0.0
        if tube.fate.fate == CENSORED:
            keep = edges[:-1] < float(tube.hours[-1])
        else:
            ## R drops the bins from one bin before the death: the bin a fly
            ## died in mixes its last movements with its stillness.
            keep = edges[1:] <= float(until) + 1e-9
        matrix[row, keep] = sums[keep]
    return edges, matrix


# ---------------------------------------------------------------------------
# A run's activity
# ---------------------------------------------------------------------------

@dataclass
class ActivityResult:
    """What a run found about its flies' activity, and what draws it."""

    settings: dict[str, Any]
    #: Chamber → tube, for every fly the run analysed.
    tubes: dict[str, Any]
    #: Chamber → treatment under the run's Focus.
    treatments: dict[str, str]
    #: The treatments in the Focus's order.
    order: list[str]
    per_tube: pd.DataFrame = field(default_factory=pd.DataFrame)
    summary: pd.DataFrame = field(default_factory=pd.DataFrame)
    tests: pd.DataFrame = field(default_factory=pd.DataFrame)
    pairwise: pd.DataFrame = field(default_factory=pd.DataFrame)
    over_time: pd.DataFrame = field(default_factory=pd.DataFrame)

    def chambers_of(self, treatment: str) -> list[str]:
        return [c for c, t in self.treatments.items() if t == treatment]


def collect(tubes: Mapping[str, Any], individual_data: pd.DataFrame,
            section: Any = None) -> ActivityResult:
    """The flies a run analysed — the Focus's slice, exclusions applied — and
    their tubes, with nothing computed yet. *section* is ``input.activity``."""
    from .statistics import treatment_order

    treatments = {}
    if individual_data is not None and len(individual_data) and "chamber" in individual_data:
        for chamber, treatment in zip(individual_data["chamber"].astype(str),
                                      individual_data["treatment"].astype(str)):
            if chamber in tubes:
                treatments[chamber] = treatment
    order = treatment_order(individual_data)
    ## Treatment by treatment in the Focus's order, then monitor and
    ## channel: the order of every per-fly row and figure.
    rank = {t: i for i, t in enumerate(order)}
    treatments = dict(sorted(treatments.items(), key=lambda item: (
        rank.get(item[1], len(rank)), tubes[item[0]].monitor, tubes[item[0]].channel)))
    return ActivityResult(settings=settings(section),
                          tubes={c: tubes[c] for c in treatments},
                          treatments=treatments, order=order)


def analyse(result: ActivityResult) -> ActivityResult:
    """Fill in *result*'s tables: per fly, by treatment, the tests and the
    activity over time."""
    windows = result.settings["windows_hours"]
    result.per_tube = per_tube(result.tubes, result.treatments, windows)
    result.summary = summary(result.per_tube, result.order)
    result.tests, result.pairwise = tests(result.per_tube, result.order)
    result.over_time = over_time(result.tubes, result.treatments,
                                 result.settings["bin_minutes"], result.order)
    return result


def lifespan_order(tubes: Mapping[str, Any], chambers: list[str]) -> list[str]:
    """*chambers* from the longest-lived fly to the shortest, as the R
    raster ranks them (ties in chamber order)."""
    def _key(c):
        tube = tubes[c]
        return (-(tube.alive_until or 0.0), tube.monitor, tube.channel)
    return sorted([c for c in chambers if c in tubes], key=_key)
