"""Treatments tested across a Project's experiments — the one statistic a
Project computes (ADR-0001, amended 2026-12-11).

A Project still never pools curves: every Kaplan–Meier curve, life table and
model stays one experiment's. With :data:`OPTION` on in ``project.yaml``
(``experiment_factor: true``, off by default — the Lab Hub's
``docs/PROJECT_REPLICATES_PLAN.md``, decision 11), the step
``test_across_experiments`` takes each Focus that two or more experiments
declare under one name with the same factors, and tests its treatments across
those experiments:

* a **log-rank test stratified by experiment**;
* a **Cox model with the experiment as strata**, the treatment its only
  covariate — every experiment keeps its own baseline hazard, and the
  treatment's hazard ratios are shared;
* whether the **treatment's effect differs between experiments** (the
  treatment-by-experiment term, a likelihood-ratio test), as a warning only.

The step reads each experiment's data as its own run would (the Focus's
slice, its exclusions applied) and never writes into a member. It writes into
the Project's ``analysis/`` folder: the record :data:`RECORD`, the tables
:data:`TESTS` and :data:`HAZARD_RATIOS`, and :data:`MADE_WITH`, which pySurv
made them (:mod:`pysurvanalysis.made_with`). The Project Report reads them back
(:func:`load_record`) and, by the report's own rule, shows nothing a change
has made out of date (:func:`out_of_date_reasons`).

The option's key and label, and the test of whether the experiment can be
told apart from the treatment (:func:`labkit.project.experiment.why_not`), are
pyLabKit's, the same in every lab app. The sentences are pySurv's own: it
corrects no plot and pools no value.
"""

from __future__ import annotations

import itertools
import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import pandas as pd
from labkit.project import experiment as factor

from . import made_with
from . import statistics as st
from .domain import config as cfgmod
from .domain import focus as focusmod

#: The option's key at the top of ``project.yaml``.
OPTION = factor.OPTION
#: Off unless the Project turns it on: Projects whose experiments share a
#: design are rare here.
DEFAULT = False
#: The tick box's words, the same in every lab app.
LABEL = factor.LABEL
#: What the option does in pySurv — not pyLabKit's default tooltip, which
#: speaks of pooling and corrected plots.
TOOLTIP = (
    "Test the treatments across the Project's experiments: for each Focus two "
    "or more experiments declare with the same factors, a log-rank test "
    "stratified by experiment and a Cox model with the experiment as strata, "
    "so each experiment keeps its own baseline. Kaplan–Meier curves and every "
    "other result stay one experiment at a time; nothing is pooled. Runs as "
    "'Test across experiments', and changes no experiment's own results."
)

#: The Project Script action, and the Hub's button.
ACTION = "test_across_experiments"
TITLE = "Test across experiments"
#: The report's section, and its divider.
SECTION = "Across experiments"

#: The Project's results folder, and the files the step writes there.
FOLDER = "analysis"
RECORD = "across_experiments.json"
TESTS = "across_experiments_tests.csv"
HAZARD_RATIOS = "across_experiments_hazard_ratios.csv"
MADE_WITH = "made_with_across_experiments.json"

#: The three tests, as the tables name them.
LOGRANK = "Log-rank, stratified by experiment"
COX = "Cox model, experiment as strata"
INTERACTION = "Treatment by experiment"
NOT_TESTED = "Not tested"

TEST_COLUMNS = ("focus", "test", "experiments", "treatments", "n", "deaths",
                "statistic", "df", "p_value", "note")
HAZARD_RATIO_COLUMNS = ("focus", "treatment", "reference", "hazard_ratio",
                        "hr_ci_lo", "hr_ci_hi", "p_value")


# ---------------------------------------------------------------------------
# The option
# ---------------------------------------------------------------------------

def is_on(config: dict | None) -> bool:
    """Whether a ``project.yaml``'s mapping turns the option on. Raises
    ValueError on a value that is neither true nor false."""
    return factor.is_on(config, default=DEFAULT)


def option_problem(config: dict | None) -> str:
    """Why the option's value cannot be read, or ``""``."""
    try:
        is_on(config)
    except ValueError as exc:
        return f"{cfgmod.PROJECT_FILENAME}: {exc}."
    return ""


def with_option(config: dict, on: bool) -> dict:
    """*config* with the option set as *on*, written after ``question:``
    where a reader of the file looks first.

    Off, a file that never stated it is left without the key, so a Project
    that never used the option reads as it always did.
    """
    if not on and OPTION not in config:
        return dict(config)
    out: dict = {}
    placed = False
    for key, value in config.items():
        if key == OPTION:
            continue
        out[key] = value
        if key == "question":
            out[OPTION] = bool(on)
            placed = True
    if not placed:
        out[OPTION] = bool(on)
    return out


# ---------------------------------------------------------------------------
# Where it writes
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Outputs:
    """The Project's ``analysis/`` folder and the step's files."""

    folder: Path

    @classmethod
    def of(cls, project) -> "Outputs":
        return cls(Path(project.directory) / FOLDER)

    @property
    def record(self) -> Path:
        return self.folder / RECORD

    @property
    def tests(self) -> Path:
        return self.folder / TESTS

    @property
    def hazard_ratios(self) -> Path:
        return self.folder / HAZARD_RATIOS

    @property
    def made_with(self) -> Path:
        return self.folder / MADE_WITH


# ---------------------------------------------------------------------------
# Which Focuses the experiments share
# ---------------------------------------------------------------------------

@dataclass
class Shared:
    """One Focus two or more experiments declare with the same factors.

    *factors* are the varying factors in the first experiment's order, the
    order every treatment label is built in, whatever order another
    experiment lists them in.
    """

    name: str
    factors: tuple[str, ...]
    members: list = field(default_factory=list)       # [(member, Focus)]
    #: Experiments declaring the Focus with other factors: named, not tested.
    left_out: list = field(default_factory=list)      # [{"experiment", "reason"}]


def _design(focus: focusmod.Focus) -> tuple:
    return (tuple(sorted(focus.varying_factors)),
            tuple(sorted(focus.filter_factors.items())))


def _describe(focus: focusmod.Focus) -> str:
    text = " × ".join(focus.varying_factors) or "no varying factor"
    filters = focus.filter_factors
    if filters:
        text += "; only " + ", ".join(f"{f} = {v}" for f, v in filters.items())
    return text


def shared_focuses(project) -> tuple[list[Shared], list[dict]]:
    """The Focuses the Project's experiments share, and a note on each Focus
    they do not: ``{"focus", "shared": False, "tested": False, "why_not"}``.

    A Focus is shared when two or more experiments declare it under one name
    and vary the same factors, with the same filters. Its levels may differ:
    a treatment one experiment lacks contributes nothing there, and
    :func:`labkit.project.experiment.why_not` later says when the
    experiments cannot be compared at all. When the experiments declaring it
    disagree on its factors, the design most of them share is tested (the
    first experiment's on a tie) and the others are left out, by name. Reads
    configs and (cached) Design sheets only, never the census.
    """
    found: dict[str, list] = {}
    for member in project.members():
        try:
            focuses = member.focuses()
        except Exception:  # noqa: BLE001 - an unreadable member shares nothing
            continue
        for focus in focuses:
            found.setdefault(focus.name, []).append((member, focus))

    shared: list[Shared] = []
    notes: list[dict] = []
    for name, pairs in found.items():
        designs: dict[tuple, list] = {}
        for pair in pairs:
            designs.setdefault(_design(pair[1]), []).append(pair)
        ## The design most experiments share; dict order breaks a tie in
        ## favour of the first experiment's.
        kept = max(designs.values(), key=len)
        why = ""
        if len(pairs) < 2:
            why = f"only {pairs[0][0].name} declares it"
        elif len(kept) < 2:
            why = ("the experiments declare it with different factors ("
                   + "; ".join(f"{m.name}: {_describe(f)}" for m, f in pairs) + ")")
        elif not kept[0][1].varying_factors:
            why = "it varies no factor, so it holds one treatment and there is nothing to compare"
        if why:
            notes.append({"focus": name, "shared": False, "tested": False, "why_not": why})
            continue
        others = [{"experiment": m.name, "kind": "design",
                   "reason": f"it declares Focus {name!r} with other factors "
                             f"({_describe(f)}, where the others have "
                             f"{_describe(kept[0][1])})"}
                  for m, f in pairs if (m, f) not in kept]
        shared.append(Shared(name, tuple(kept[0][1].varying_factors), list(kept), others))
    return shared, notes


def _project_why_not(project, shared: list[Shared]) -> str:
    """Why nothing at all can be tested in *project*, or ``""``."""
    if len(project.members()) < 2:
        return factor.why_not([], [])          # "the Project holds one experiment"
    if not shared:
        return ("the experiments share no Focus of one design: a Focus is "
                "tested across experiments when two or more declare it under "
                "one name, varying the same factors")
    return ""


# ---------------------------------------------------------------------------
# The step
# ---------------------------------------------------------------------------

def _inputs(member, focus) -> dict:
    """What a test's numbers depend on in one experiment, in the Run
    Summary's own keys, so :func:`focus.out_of_date_reasons` can compare
    them. Leaves ``omit:`` and the time unit out: they change nothing here."""
    current = dict(member.run_inputs())
    current.pop("omit", None)
    ## Nor does the unit: each test is rank-based within each experiment,
    ## and rescaling an experiment's ages leaves its ranks as they were.
    current.pop("time_unit", None)
    return {"focus": {"definition": focus.analytic_definition()},
            "exclusion_group": member.exclusion_group, **current}


def _labels(frame: pd.DataFrame, factors: tuple[str, ...]) -> pd.Series:
    return frame[list(factors)].astype(str).agg("/".join, axis=1)


def _order(item: Shared, used: list) -> list[str]:
    """Every treatment the experiments' Focuses imply, in their declared
    level order, the first experiment's first."""
    order: list[str] = []
    for _member, focus in used:
        for combo in itertools.product(*(focus.factors[f] for f in item.factors)):
            label = "/".join(str(v) for v in combo)
            if label not in order:
                order.append(label)
    return order


def _warning(p: float | None) -> str:
    """pySurv's sentence when the treatment's effect differs between
    experiments: there is no pooled result here to be an average."""
    if p is None or p >= factor.ALPHA:
        return ""
    return ("The treatment's effect differs between experiments "
            f"({factor.format_p(p)}): the hazard ratios shared by every "
            "experiment average over experiments that disagree. Read each "
            "experiment's own section before the shared result.")


def _test(item: Shared, emit) -> dict:
    entry: dict = {"focus": item.name, "shared": True, "tested": False,
                   "why_not": "", "factors": list(item.factors),
                   "experiments": [], "left_out": [dict(o) for o in item.left_out]}
    frames: list[pd.DataFrame] = []
    used: list = []
    for member, focus in item.members:
        try:
            data, _factors = member.load(focus=focus)
            reasons = member.block_reasons(focus, data)
        except Exception as exc:  # noqa: BLE001 - one experiment, not the step
            entry["left_out"].append({"experiment": member.name, "kind": "unreadable",
                                      "reason": str(exc)})
            continue
        if reasons:
            entry["left_out"].append({
                "experiment": member.name, "kind": "blocked",
                "reason": f"Focus {focus.name!r} is blocked: "
                          + "; ".join(str(r) for r in reasons)})
            continue
        if not len(data):
            entry["left_out"].append({"experiment": member.name, "kind": "empty",
                                      "reason": "no individual is left in the Focus"})
            continue
        labels = _labels(data, item.factors)
        frames.append(pd.DataFrame({
            "time": data["time"].to_numpy(dtype=float),
            "event": data["event"].to_numpy(dtype=int),
            "treatment": labels.to_numpy(),
            "experiment": member.name,
        }))
        used.append((member, focus))
        entry["experiments"].append({
            "experiment": member.name,
            "treatments": list(dict.fromkeys(labels)),
            "n": int(len(data)),
            "deaths": int(data["event"].sum()),
            "inputs": _inputs(member, focus),
        })
    for gone in entry["left_out"]:
        emit(f"  {item.name}: {gone['experiment']} left out — {gone['reason']}")

    if len(used) < 2:
        entry["why_not"] = (f"only {used[0][0].name} could be used, so there is "
                            f"nothing to compare across experiments" if used else
                            "no experiment could be used")
        return entry

    ## Stacked, never pooled: every row keeps its experiment, the stratum
    ## each test is computed within.
    stacked = pd.concat(frames, ignore_index=True)
    present = set(stacked["treatment"])
    order = [t for t in _order(item, used) if t in present]
    order += sorted(present - set(order))
    entry["treatments"] = order
    for experiment in entry["experiments"]:
        held = set(experiment["treatments"])
        experiment["treatments"] = [t for t in order if t in held]
    if len(order) < 2:
        entry["why_not"] = "the experiments hold one treatment between them"
        return entry
    pairs = stacked[["treatment", "experiment"]].drop_duplicates()
    why = factor.why_not(pairs["treatment"], pairs["experiment"])
    if why:
        entry["why_not"] = why
        return entry

    first = used[0][1]
    reference = "/".join(str(first.reference_level(f)) for f in item.factors)
    if reference not in present:
        reference = order[0]
    logrank = st.stratified_logrank(stacked, order=order)
    cox = st.stratified_cox(stacked, reference, order)
    interaction = st.treatment_by_stratum(stacked, cox, order)
    entry.update({
        "tested": True,
        "reference": reference,
        "n": int(len(stacked)),
        "deaths": int(stacked["event"].sum()),
        "logrank": _logrank_record(logrank),
        "cox": {k: cox[k] for k in ("statistic", "df", "p_value", "warnings", "error")},
        "hazard_ratios": cox["hazard_ratios"],
        "interaction": {k: interaction[k]
                        for k in ("statistic", "df", "p_value", "warnings", "error")},
        "warning": _warning(interaction["p_value"]),
    })
    return entry


def _logrank_record(result: dict) -> dict:
    """The stratified log-rank as the record keeps it, in the models' shape:
    why it could not be made is its *error*, a treatment it does not cover
    its *warning*."""
    note = st.comparison_note(result)
    tested = st.has_p_value(result)
    return {**{k: result[k] for k in ("statistic", "df", "p_value")},
            "warnings": [note] if note and tested else [],
            "error": "" if tested else note}


def run(project, log=None) -> dict | None:
    """Run the step on *project* and write its files; the record, or
    ``None`` when the option is off (nothing is run or written then).

    Raises ValueError when the option's value cannot be read.
    """
    emit = log or (lambda _m: None)
    problem = option_problem(project.config)
    if problem:
        raise ValueError(problem)
    if not is_on(project.config):
        emit(f"{TITLE}: off for this Project ('{LABEL}' in Project design…) "
             f"— nothing run.")
        return None
    shared, notes = shared_focuses(project)
    record: dict = {
        "action": ACTION,
        "analyzed_at": datetime.now().isoformat(timespec="seconds"),
        OPTION: True,
        "why_not": _project_why_not(project, shared),
        "focuses": [],
    }
    if record["why_not"]:
        emit(f"{TITLE}: nothing tested — {record['why_not']}.")
    else:
        for item in shared:
            entry = _test(item, emit)
            record["focuses"].append(entry)
            emit(_log_line(entry))
        for note in notes:
            record["focuses"].append(note)
            emit(f"  {note['focus']}: not tested — {note['why_not']}.")
    for path in write(project, record).values():
        emit(f"Wrote {path}")
    stamp = Outputs.of(project).made_with
    emit(made_with.save_across(stamp, SECTION, project, record) or f"Wrote {stamp}")
    return record


def _log_line(entry: dict) -> str:
    if not entry.get("tested"):
        return f"  {entry['focus']}: not tested — {entry['why_not']}."
    parts = [f"  {entry['focus']}: {len(entry['experiments'])} experiments, "
             f"{len(entry['treatments'])} treatments"]
    for name, key in (("stratified log-rank", "logrank"),
                      ("Cox with experiment as strata", "cox")):
        result = entry[key]
        if result.get("p_value") is not None:
            parts.append(f"{name}: χ² = {result['statistic']} (df {result['df']}), "
                         f"{factor.format_p(result['p_value'])}")
        elif result.get("error"):
            parts.append(f"{name}: {result['error']}")
        if key == "logrank":
            parts += result.get("warnings") or []
    line = "; ".join(parts) + "."
    if entry.get("warning"):
        line += f"\n  {entry['focus']}: warning — {entry['warning']}"
    return line


# ---------------------------------------------------------------------------
# The files
# ---------------------------------------------------------------------------

def tables(record: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    """The record as its two tables: one row per test (and one for each
    Focus not tested, saying why), one row per hazard ratio."""
    tests: list[dict] = []
    ratios: list[dict] = []
    for entry in record.get("focuses") or []:
        name = entry.get("focus")
        if not entry.get("tested"):
            tests.append({"focus": name, "test": NOT_TESTED, "note": entry.get("why_not", "")})
            continue
        common = {"focus": name,
                  "experiments": ", ".join(e["experiment"] for e in entry["experiments"]),
                  "treatments": len(entry.get("treatments") or []),
                  "n": entry.get("n"), "deaths": entry.get("deaths")}
        for test, key in ((LOGRANK, "logrank"), (COX, "cox"), (INTERACTION, "interaction")):
            result = entry.get(key) or {}
            note = result.get("error") or "; ".join(result.get("warnings") or [])
            if key == "interaction" and entry.get("warning"):
                note = entry["warning"]
            tests.append({**common, "test": test, "statistic": result.get("statistic"),
                          "df": result.get("df"), "p_value": result.get("p_value"),
                          "note": note})
        for ratio in entry.get("hazard_ratios") or []:
            ratios.append({"focus": name, **ratio})
    return (pd.DataFrame(tests, columns=list(TEST_COLUMNS)),
            pd.DataFrame(ratios, columns=list(HAZARD_RATIO_COLUMNS)))


def write(project, record: dict) -> dict[str, Path]:
    """Write the record and its tables into the Project's ``analysis/``.

    A table with no row is not written, and an older copy of it is removed:
    a table left from an earlier run would be read as this one's.
    """
    out = Outputs.of(project)
    out.folder.mkdir(parents=True, exist_ok=True)
    made_with.clear(out.made_with)
    out.record.write_text(json.dumps(record, indent=2, default=str),
                          encoding="utf-8", newline="\n")
    written = {"record": out.record}
    tests, ratios = tables(record)
    for key, frame, path in (("tests", tests, out.tests),
                             ("hazard_ratios", ratios, out.hazard_ratios)):
        if len(frame):
            focusmod.write_table(frame, path)
            written[key] = path
        elif path.is_file():
            path.unlink()
    return written


def load_record(project) -> dict | None:
    """The step's saved record, or ``None`` when it has not run (or its file
    cannot be read, which reads the same: run it again)."""
    path = Outputs.of(project).record
    if not path.is_file():
        return None
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return None
    return record if isinstance(record, dict) else None


def out_of_date_reasons(project, record: dict) -> list[str]:
    """Why a saved record no longer describes *project* (empty = current).

    Compared experiment by experiment with the Run Summary's own rule
    (:func:`focus.out_of_date_reasons`): the Focus's definition, the
    Exclusion Group and the chambers it removes, the data file's contents,
    the censoring policy. And by what is shared: an experiment that joined or
    left a tested Focus, one left out that would be used now (its Focus has
    the shared factors, or is no longer blocked), or a Focus that is shared
    now and was not then. Reads configs and Design sheets, never the census.
    """
    recorded_shared = {e.get("focus"): e for e in record.get("focuses") or []
                       if isinstance(e, dict) and e.get("shared")}
    shared, _notes = shared_focuses(project)
    now = {item.name: item for item in shared}
    reasons: list[str] = []
    for name in now:
        if name not in recorded_shared:
            reasons.append(f"Focus {name!r} is now shared by "
                           f"{', '.join(m.name for m, _f in now[name].members)} "
                           f"and was not tested")
    for name, entry in recorded_shared.items():
        item = now.get(name)
        if item is None:
            reasons.append(f"Focus {name!r} is no longer shared by two experiments "
                           f"with the same factors")
            continue
        members = {m.name: (m, f) for m, f in item.members}
        recorded = {e["experiment"]: e for e in entry.get("experiments") or []}
        left_out = {e["experiment"]: e for e in entry.get("left_out") or []}
        for joined in sorted(set(members) - set(recorded) - set(left_out)):
            reasons.append(f"{name}: {joined} now declares it and was not in the test")
        for experiment, gone in left_out.items():
            if experiment not in members:
                continue
            if gone.get("kind") == "design":
                reasons.append(f"{name}: {experiment} now declares it with the "
                               f"shared factors and was not in the test")
            elif gone.get("kind") == "blocked":
                member, focus = members[experiment]
                try:
                    blocked = member.block_reasons(focus)
                except Exception:  # noqa: BLE001 - unreadable: still out
                    blocked = True
                if not blocked:
                    reasons.append(f"{name}: {experiment}'s Focus is no longer "
                                   f"blocked, and it was not in the test")
        for experiment, saved in recorded.items():
            if experiment not in members:
                reasons.append(f"{name}: {experiment} no longer declares it")
                continue
            member, focus = members[experiment]
            try:
                current = dict(member.run_inputs())
                current.pop("omit", None)
                why = focusmod.out_of_date_reasons(
                    focus, saved.get("inputs") or {}, member.exclusion_group,
                    current=current, design=member.try_design())
            except Exception:  # noqa: BLE001 - a status must still answer
                why = []
            reasons.extend(f"{name}, {experiment}: {r}" for r in why)
    return reasons
