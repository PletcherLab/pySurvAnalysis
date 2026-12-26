"""DAM recordings: TriKinetics activity monitors read as survival data.

A **DAM recording** is a folder holding the monitors' own files and a design
file beside them (ADR-0016):

* ``Monitor<N>.txt`` — one per monitor, written by TriKinetics' DAMSystem, N
  being the monitor's number. Tab-separated, no header, 42 columns: the
  reading's index, date (``17 Dec 25``, or ``17-Dec-25`` in older files),
  time, status (1 = recording), five unused, light, then the movement counts
  of channels (tubes) 1-32. One fly per tube.
* ``dam_design.csv`` — the design: columns ``DAM`` (the monitor's number) and
  ``Channel`` (1-32), then one column per factor, one row per tube that holds
  a fly. A tube with no row, or whose every factor is blank or ``Empty``
  (the lab's mark, any capitals), is empty and is not read. The lab's older name for
  the same shape, ``ExpDesign.csv``, is read when there is no
  ``dam_design.csv``. Like a DLife workbook's Design sheet it is the
  recording's own design, never the config's, so any app reading DAM files
  reads the same one.

A fly's death is found from its movement by the rule of the lab's R code
(``GetSingleDeathTime`` in DAMSurvival's ``DAMFunctions.R``), ported exactly:

* a reading is **busy** when more than *threshold* readings in a window of
  *window_hours* centred on it record movement (the window is cut short at
  either end of the recording);
* a tube never busy never counted as alive, and is left out, with a warning;
* a tube still busy at the last reading is **censored** there;
* otherwise the fly died at its last busy reading that recorded movement.

Ages are hours from the monitor's first reading of the experiment, converted
into the config's time unit as a workbook's are. The experiment is the last
unbroken run of status-1 readings that records any movement: DAMSystem may
append several experiments to one file.

Nothing here is Qt, and nothing is written except by :func:`write_design`.
"""

from __future__ import annotations

import hashlib
import math
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Mapping

import numpy as np
import pandas as pd

#: A monitor's file, as DAMSystem names it.
MONITOR_FILE = re.compile(r"^Monitor(\d+)\.txt$", re.IGNORECASE)
#: The design file pySurv writes, then the lab's older name for the same shape.
DESIGN_FILENAME = "dam_design.csv"
LEGACY_DESIGN_FILENAME = "ExpDesign.csv"
DESIGN_FILENAMES = (DESIGN_FILENAME, LEGACY_DESIGN_FILENAME)
#: The design file's two columns that are not factors.
MONITOR_COLUMN = "DAM"
CHANNEL_COLUMN = "Channel"
_MONITOR_NAMES = {"dam", "monitor"}
_CHANNEL_NAMES = {"channel"}

CHANNELS = 32
#: A monitor file's columns: index, date, time, status, five unused, light,
#: then the 32 channels.
N_COLUMNS = 42
_DATE, _TIME, _STATUS, _FIRST_CHANNEL = 1, 2, 3, 10
STATUS_RECORDING = 1

#: The ``input:`` key holding the death-detection settings, and their defaults
#: (the R code's).
DETECTION_KEY = "death_detection"
DEFAULT_DETECTION: dict[str, float | int] = {"window_hours": 6.0, "threshold": 3}

DEAD = "dead"
CENSORED = "censored"
NEVER_ALIVE = "never alive"

_MONTHS = {name: number for number, name in enumerate(
    ("jan", "feb", "mar", "apr", "may", "jun",
     "jul", "aug", "sep", "oct", "nov", "dec"), start=1)}
_DATE_TEXT = re.compile(r"^\s*(\d{1,2})[\s\-/]+([A-Za-z]{3})[A-Za-z]*[\s\-/]+(\d{2,4})\s*$")


class DamError(ValueError):
    """A DAM recording that cannot be read as it stands: the message names the
    file and what to change."""


# ---------------------------------------------------------------------------
# Finding a recording
# ---------------------------------------------------------------------------

def monitor_files(folder: str | Path) -> dict[int, Path]:
    """``{monitor number: file}`` for the ``Monitor<N>.txt`` files directly in
    *folder*, in number order; ``{}`` when it holds none or cannot be listed.

    A Mac's ``._`` copies and Office's ``~$`` lock files are never monitors.
    Two files of one number (``Monitor2.txt``, ``Monitor02.txt``) keep the
    first in name order.
    """
    found: dict[int, Path] = {}
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return {}
    for name in names:
        if name.startswith(("._", "~$")):
            continue
        match = MONITOR_FILE.match(name)
        if match is None:
            continue
        path = Path(folder) / name
        if os.path.isfile(path):
            found.setdefault(int(match.group(1)), path)
    return dict(sorted(found.items()))


def is_recording(path: str | Path | None) -> bool:
    """*path* is a folder holding at least one ``Monitor<N>.txt``: a DAM
    recording, whose files are read together as one experiment."""
    if path is None:
        return False
    try:
        return os.path.isdir(path) and bool(monitor_files(path))
    except OSError:
        return False


def design_path(folder: str | Path) -> Path | None:
    """The recording's design file, ``dam_design.csv`` before
    ``ExpDesign.csv``; ``None`` when it has neither."""
    for name in DESIGN_FILENAMES:
        candidate = Path(folder) / name
        if os.path.isfile(candidate):
            return candidate
    return None


def describe(folder: str | Path) -> str:
    """The recording in a few words, for a window or a log line:
    ``6 DAM monitor files in data/``."""
    folder = Path(folder)
    n = len(monitor_files(folder))
    return f"{n} DAM monitor file{'s' if n != 1 else ''} in {folder.name}/"


def chamber_id(monitor: int, channel: int) -> str:
    """A tube's chamber id, as exclusions and reports name it: ``M2-05`` for
    monitor 2, channel 5."""
    return f"M{int(monitor)}-{int(channel):02d}"


_CHAMBER_ID = re.compile(r"^\s*M\s*(\d+)\s*-\s*(\d+)\s*$", re.IGNORECASE)


def canonical_chamber(text: str) -> str | None:
    """*text* as :func:`chamber_id` writes it when it names a tube
    (``m2-5`` → ``M2-05``), else ``None``."""
    match = _CHAMBER_ID.match(str(text))
    if match is None:
        return None
    return chamber_id(int(match.group(1)), int(match.group(2)))


# ---------------------------------------------------------------------------
# The design
# ---------------------------------------------------------------------------

@dataclass
class DamDesign:
    """Which flies are in which tube.

    *factors* is each factor's levels, in order. *tubes* maps
    ``(monitor, channel)`` to the fly's level of each factor, in factor order.
    A tube with no fly is **empty** and is not in *tubes*. A fly has a level
    of every factor (one such as ``none`` where a factor does not apply); a
    ``None`` is a level not chosen yet, which :meth:`problems` names and the
    design file never holds.
    """

    factors: dict[str, list[str]] = field(default_factory=dict)
    tubes: dict[tuple[int, int], tuple[str | None, ...]] = field(default_factory=dict)

    @property
    def factor_names(self) -> list[str]:
        return list(self.factors)

    def monitors(self) -> list[int]:
        """The monitors that hold at least one fly, in number order."""
        return sorted({monitor for monitor, _ in self.tubes})

    def frame(self) -> pd.DataFrame:
        """One row per tube, in monitor and channel order: ``DAM``,
        ``Channel``, ``chamber`` and each factor."""
        rows = []
        for (monitor, channel), levels in sorted(self.tubes.items()):
            row: dict[str, Any] = {MONITOR_COLUMN: monitor, CHANNEL_COLUMN: channel,
                                   "chamber": chamber_id(monitor, channel)}
            row.update(zip(self.factor_names, levels))
            rows.append(row)
        return pd.DataFrame(rows, columns=[MONITOR_COLUMN, CHANNEL_COLUMN, "chamber",
                                           *self.factor_names])

    def problems(self) -> list[str]:
        """What stops this design being saved or read: factor names, levels,
        tubes outside 1-32, and a fly with no level of a factor."""
        out: list[str] = []
        seen: set[str] = set()
        for name, levels in self.factors.items():
            text = str(name).strip()
            if not text:
                out.append("A factor has no name.")
                continue
            if text.lower() in _MONITOR_NAMES | _CHANNEL_NAMES | {"chamber"}:
                out.append(f"A factor cannot be called {text!r}: the design file "
                           f"uses that column for the tube.")
            if text.lower() in seen:
                out.append(f"Two factors are called {text!r}.")
            seen.add(text.lower())
            cleaned = [str(level).strip() for level in levels]
            if not cleaned:
                out.append(f"Factor {text!r} has no levels.")
            if any(not level for level in cleaned):
                out.append(f"Factor {text!r} has a blank level.")
            if any(is_empty_mark(level) for level in cleaned):
                out.append(f"Factor {text!r} has a level called {EMPTY_MARK}, which "
                           f"marks a tube with no fly: mark such tubes empty instead.")
            if len(set(cleaned)) != len(cleaned):
                out.append(f"Factor {text!r} lists a level twice.")
        names = self.factor_names
        unchosen: dict[str, list[str]] = {}
        for (monitor, channel), levels in sorted(self.tubes.items()):
            where = chamber_id(monitor, channel)
            if not 1 <= channel <= CHANNELS:
                out.append(f"{where}: a monitor has channels 1 to {CHANNELS}.")
            if monitor < 0:
                out.append(f"{where}: a monitor's number is not negative.")
            if len(levels) != len(names):
                out.append(f"{where}: {len(levels)} level(s) for {len(names)} factor(s).")
                continue
            for name, level in zip(names, levels):
                if level is None:
                    unchosen.setdefault(name, []).append(where)
                elif level not in self.factors[name]:
                    out.append(f"{where}: {level!r} is not a level of {name}.")
        for name, where in unchosen.items():
            shown = ", ".join(where[:6]) + (f" and {len(where) - 6} more"
                                            if len(where) > 6 else "")
            out.append(f"{len(where)} tube(s) hold a fly but no level of {name} "
                       f"({shown}): give each one (a level such as none where {name} "
                       f"does not apply), or mark the tube empty.")
        return out


def read_design(folder: str | Path) -> DamDesign:
    """The design file of the recording in *folder*.

    Factors are the columns after ``DAM`` and ``Channel`` (case ignored;
    ``Monitor`` is read as ``DAM``), their levels the values in the order the
    rows first give them, as a workbook's Design sheet is read. A tube with
    no row, or a row with every factor blank or ``Empty`` (any capitals, the
    lab's mark), is empty: ``Empty`` is never a level. Raises
    :class:`DamError` naming the file and the rows to change, among them a
    row with some factors blank and not others.
    """
    from .data_loader import read_csv

    folder = Path(folder)
    path = design_path(folder)
    if path is None:
        raise DamError(
            f"{folder}: no {DESIGN_FILENAME} beside the DAM monitor files, so no "
            f"tube has a treatment. Make it in the About Editor's Design tab "
            f"(pysurv-config), or write it with columns {MONITOR_COLUMN}, "
            f"{CHANNEL_COLUMN} and one column per factor.")
    try:
        raw = read_csv(path, dtype=str, keep_default_na=False)
    except Exception as err:  # noqa: BLE001 - said with the file's name
        raise DamError(f"{path}: cannot be read as a CSV ({err}).") from None
    return design_from_table(raw, source=path.name)


#: What :func:`read_design_file` reads: a CSV, or a spreadsheet of the same
#: shape (old binary ``.xls`` needs a reader this app does not carry).
DESIGN_IMPORT_SUFFIXES = (".csv", ".xlsx", ".xlsm")


def read_design_file(path: str | Path) -> DamDesign:
    """A design from any file of its shape, to import into the Design tab:
    ``dam_design.csv``, the lab's ``ExpDesign.csv``, or a spreadsheet laid out
    the same way (its first sheet with a ``DAM`` and a ``Channel`` column).
    Raises :class:`DamError` saying what is wrong, as :func:`read_design`
    does."""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix not in DESIGN_IMPORT_SUFFIXES:
        raise DamError(f"{path.name}: a design is read from a CSV or an Excel "
                       f"workbook ({', '.join(DESIGN_IMPORT_SUFFIXES)}).")
    if suffix == ".csv":
        from .data_loader import read_csv

        try:
            raw = read_csv(path, dtype=str, keep_default_na=False)
        except Exception as err:  # noqa: BLE001 - said with the file's name
            raise DamError(f"{path.name}: cannot be read as a CSV ({err}).") from None
        return design_from_table(raw, source=path.name)
    try:
        sheets = pd.read_excel(path, sheet_name=None, dtype=object)
    except Exception as err:  # noqa: BLE001 - said with the file's name
        raise DamError(f"{path.name}: cannot be read as an Excel workbook ({err}).") from None
    for name, frame in sheets.items():
        columns = {str(c).strip().lower() for c in frame.columns}
        if columns & (_MONITOR_NAMES | {"dam"}) and columns & _CHANNEL_NAMES:
            return design_from_table(_as_text(frame), source=f"{path.name}, sheet {name}")
    raise DamError(f"{path.name}: no sheet has a {MONITOR_COLUMN} column and a "
                   f"{CHANNEL_COLUMN} column (its sheets: {', '.join(map(str, sheets))}).")


def _as_text(frame: pd.DataFrame) -> pd.DataFrame:
    """A sheet's cells as the text a CSV gives: a blank cell empty, and a
    whole number typed as one (``20``, never ``20.0``)."""
    def text(value) -> str:
        if value is None or (isinstance(value, float) and math.isnan(value)):
            return ""
        if isinstance(value, float) and value.is_integer():
            return str(int(value))
        return str(value)
    return frame.map(text) if hasattr(frame, "map") else frame.applymap(text)


def design_from_table(raw: pd.DataFrame, source: str = DESIGN_FILENAME) -> DamDesign:
    """A :class:`DamDesign` from the design file's rows, as read (all text)."""
    raw = raw.copy()
    raw.columns = [str(c).strip() for c in raw.columns]
    ## A column Excel adds with nothing in it is not a factor.
    raw = raw[[c for c in raw.columns
               if not (c.startswith("Unnamed:") and raw[c].astype(str).str.strip().eq("").all())]]
    lowered = {c.lower(): c for c in raw.columns}
    monitor_col = next((lowered[n] for n in ("dam", "monitor") if n in lowered), None)
    channel_col = lowered.get("channel")
    if monitor_col is None or channel_col is None:
        raise DamError(f"{source}: needs a {MONITOR_COLUMN} column and a "
                       f"{CHANNEL_COLUMN} column (it has {', '.join(raw.columns) or 'none'}).")
    factor_cols = [c for c in raw.columns if c not in (monitor_col, channel_col)]
    if not factor_cols:
        raise DamError(f"{source}: has no factor columns — add one column per factor "
                       f"after {MONITOR_COLUMN} and {CHANNEL_COLUMN}.")
    factors: dict[str, list[str]] = {c: [] for c in factor_cols}
    tubes: dict[tuple[int, int], tuple[str, ...]] = {}
    seen: set[tuple[int, int]] = set()
    problems: list[str] = []
    for i, row in enumerate(raw.to_dict("records"), start=2):
        texts = {c: str(row.get(c, "") or "").strip() for c in raw.columns}
        if not any(texts.values()):
            continue
        monitor, channel = _whole(texts[monitor_col]), _whole(texts[channel_col])
        if monitor is None or channel is None:
            problems.append(f"row {i}: {MONITOR_COLUMN} and {CHANNEL_COLUMN} must be "
                            f"whole numbers (they are {texts[monitor_col]!r} and "
                            f"{texts[channel_col]!r})")
            continue
        if not 1 <= channel <= CHANNELS:
            problems.append(f"row {i}: channel {channel} — a monitor has channels 1 "
                            f"to {CHANNELS}")
            continue
        where = chamber_id(monitor, channel)
        if (monitor, channel) in seen:
            problems.append(f"row {i}: {where} is listed twice")
            continue
        seen.add((monitor, channel))
        blank = [c for c in factor_cols if not texts[c]]
        marked = [c for c in factor_cols if is_empty_mark(texts[c])]
        if len(blank) + len(marked) == len(factor_cols):
            continue                                    # an empty tube
        if marked:
            problems.append(f"row {i}: {where} reads {texts[marked[0]]} for "
                            f"{', '.join(marked)} but has a level of "
                            f"{', '.join(c for c in factor_cols if c not in marked and c not in blank)}"
                            f" — a tube with no fly reads Empty, or nothing, for "
                            f"every factor")
            continue
        if blank:
            problems.append(f"row {i}: {where} has no level of {', '.join(blank)} — "
                            f"give it one (such as none where it does not apply), or "
                            f"leave every factor blank if the tube has no fly")
            continue
        for c in factor_cols:
            if texts[c] not in factors[c]:
                factors[c].append(texts[c])
        tubes[(monitor, channel)] = tuple(texts[c] for c in factor_cols)
    if problems:
        shown = "; ".join(problems[:5])
        more = f"; and {len(problems) - 5} more" if len(problems) > 5 else ""
        raise DamError(f"{source}: {shown}{more}.")
    if not tubes:
        raise DamError(f"{source}: lists no fly — add one row per tube that holds "
                       f"a fly, with a level of every factor.")
    return DamDesign(factors, tubes)


#: What the lab writes for a tube with no fly, in any capitals: never a level.
EMPTY_MARK = "Empty"


def is_empty_mark(text: Any) -> bool:
    """Whether *text* is :data:`EMPTY_MARK`, the lab's word for no fly."""
    return str(text or "").strip().lower() == EMPTY_MARK.lower()


def _whole(text: str) -> int | None:
    try:
        number = float(text)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number) or not number.is_integer():
        return None
    return int(number)


def write_design(folder: str | Path, design: DamDesign) -> Path:
    """Write *design* as ``dam_design.csv`` in *folder*, one row per fly in
    monitor and channel order (an empty tube has none, and no cell is
    blank), and return its path. An older
    ``ExpDesign.csv`` is left as it is; ``dam_design.csv`` is read before it
    from now on. Raises :class:`DamError` for a design :meth:`DamDesign.problems`
    refuses."""
    problems = design.problems()
    if problems:
        raise DamError("The design cannot be saved: " + " ".join(problems[:5]))
    import csv

    path = Path(folder) / DESIGN_FILENAME
    tmp = path.with_name(path.name + ".tmp")
    ## An input read back, not a result table: plain UTF-8 and "\n" line
    ## ends on every system, written whole before it replaces the old file.
    with open(tmp, "w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow([MONITOR_COLUMN, CHANNEL_COLUMN, *design.factor_names])
        for (monitor, channel), levels in sorted(design.tubes.items()):
            writer.writerow([monitor, channel, *levels])
    os.replace(tmp, path)
    return path


# ---------------------------------------------------------------------------
# A monitor's readings
# ---------------------------------------------------------------------------

@dataclass
class MonitorReading:
    """One monitor's experiment: *hours* from its first reading, *counts* one
    column per channel (1-32), and when it started."""

    number: int | None
    path: Path
    start: pd.Timestamp
    hours: np.ndarray
    counts: np.ndarray
    #: The readings' usual spacing, in hours (1 minute is 1/60).
    interval: float
    #: Readings dropped because their date or time could not be read.
    unreadable: int = 0

    @property
    def end(self) -> pd.Timestamp:
        return self.start + pd.to_timedelta(float(self.hours[-1]), unit="h")


def _timestamps(dates: pd.Series, times: pd.Series) -> pd.Series:
    """Each reading's date and time, ``NaT`` where either cannot be read.

    Months are read by their English names whatever the computer's language:
    DAMSystem writes ``Dec``, and a window's locale must not make it
    unreadable.
    """
    parts = dates.astype(str).str.extract(_DATE_TEXT)
    day = pd.to_numeric(parts[0], errors="coerce")
    month = parts[1].str.lower().map(_MONTHS)
    year = pd.to_numeric(parts[2], errors="coerce")
    year = year.where(year >= 100, year + np.where(year < 69, 2000, 1900))
    when = pd.to_datetime(pd.DataFrame({"year": year, "month": month, "day": day}),
                          errors="coerce")
    clock = pd.to_timedelta(times.astype(str).str.strip(), errors="coerce")
    return when + clock


def _last_experiment(status: np.ndarray, moved: np.ndarray) -> slice | None:
    """The last unbroken run of status-1 readings that records any movement;
    the last status-1 run when none does; ``None`` when there is none."""
    recording = status == STATUS_RECORDING
    if not recording.any():
        return None
    edges = np.flatnonzero(np.diff(np.concatenate([[0], recording.astype(int), [0]])))
    runs = [slice(int(a), int(b)) for a, b in zip(edges[0::2], edges[1::2])]
    for run in reversed(runs):
        if moved[run].any():
            return run
    return runs[-1]


def read_monitor(path: str | Path, number: int | None = None) -> MonitorReading:
    """Read one ``Monitor<N>.txt``: its last experiment's readings.

    Raises :class:`DamError` for a file that is not a DAM monitor file, one
    with no status-1 readings, or one whose readings' dates cannot be read.
    """
    path = Path(path)
    try:
        raw = pd.read_csv(path, sep="\t", header=None, dtype=str,
                          keep_default_na=False, engine="c")
    except Exception as err:  # noqa: BLE001 - said with the file's name
        raise DamError(f"{path.name}: cannot be read as a DAM monitor file ({err}).") from None
    if raw.shape[1] < N_COLUMNS:
        raise DamError(f"{path.name}: has {raw.shape[1]} tab-separated columns; a DAM "
                       f"monitor file has {N_COLUMNS} (index, date, time, status, five "
                       f"unused, light, then channels 1-{CHANNELS}).")
    status = pd.to_numeric(raw[_STATUS], errors="coerce").fillna(-1).to_numpy()
    counts = (raw.iloc[:, _FIRST_CHANNEL:_FIRST_CHANNEL + CHANNELS]
              .apply(pd.to_numeric, errors="coerce").fillna(0).to_numpy(dtype=float))
    run = _last_experiment(status, counts.sum(axis=1) > 0)
    if run is None:
        raise DamError(f"{path.name}: no reading has status {STATUS_RECORDING}, so the "
                       f"monitor never recorded an experiment.")
    when = _timestamps(raw[_DATE].iloc[run].reset_index(drop=True),
                       raw[_TIME].iloc[run].reset_index(drop=True))
    counts = counts[run]
    readable = when.notna().to_numpy()
    if not readable.any():
        raise DamError(f"{path.name}: the dates of its readings cannot be read "
                       f"(the first is {raw[_DATE].iloc[run.start]!r}); DAMSystem writes "
                       f"them as 17 Dec 25 or 17-Dec-25.")
    when, counts = when[readable].reset_index(drop=True), counts[readable]
    start = when.iloc[0]
    hours = ((when - start).dt.total_seconds() / 3600.0).to_numpy(dtype=float)
    steps = np.diff(hours)
    steps = steps[steps > 0]
    if not len(steps):
        raise DamError(f"{path.name}: its experiment has fewer than two readings, so "
                       f"no death can be timed.")
    return MonitorReading(number=number, path=path, start=start, hours=hours,
                          counts=counts, interval=float(np.median(steps)),
                          unreadable=int((~readable).sum()))


# ---------------------------------------------------------------------------
# Death
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Fate:
    """What happened to one tube's fly: *fate* is :data:`DEAD`,
    :data:`CENSORED` or :data:`NEVER_ALIVE`; *hours* is when it died or was
    censored, ``None`` for a fly never alive."""

    fate: str
    hours: float | None = None


def detection_settings(section: Any = None) -> dict[str, float | int]:
    """The death-detection settings: *section* (``input.death_detection``)
    over :data:`DEFAULT_DETECTION`. Unreadable values keep the default;
    :func:`detection_problems` names them."""
    out = dict(DEFAULT_DETECTION)
    if isinstance(section, Mapping):
        try:
            hours = float(section.get("window_hours", out["window_hours"]))
            if math.isfinite(hours) and hours > 0:
                out["window_hours"] = hours
        except (TypeError, ValueError):
            pass
        threshold = section.get("threshold", out["threshold"])
        if not isinstance(threshold, bool):
            try:
                value = float(threshold)
                if value.is_integer() and value >= 0:
                    out["threshold"] = int(value)
            except (TypeError, ValueError):
                pass
    return out


def detection_problems(section: Any) -> list[str]:
    """What is wrong with ``input.death_detection`` as written."""
    key = f"`input.{DETECTION_KEY}"
    if section is None:
        return []
    if not isinstance(section, Mapping):
        return [f"{key}:` must be a mapping, e.g. `{{window_hours: 6, threshold: 3}}`."]
    out = []
    unknown = sorted(set(map(str, section)) - set(DEFAULT_DETECTION))
    if unknown:
        out.append(f"{key}` has no setting {', '.join(unknown)} (it has "
                   f"window_hours and threshold).")
    if "window_hours" in section:
        value = section["window_hours"]
        ok = not isinstance(value, bool)
        try:
            ok = ok and math.isfinite(float(value)) and float(value) > 0
        except (TypeError, ValueError):
            ok = False
        if not ok:
            out.append(f"{key}.window_hours` must be a number of hours above 0 "
                       f"(it is {value!r}).")
    if "threshold" in section:
        value = section["threshold"]
        ok = not isinstance(value, bool)
        try:
            ok = ok and float(value).is_integer() and float(value) >= 0
        except (TypeError, ValueError):
            ok = False
        if not ok:
            out.append(f"{key}.threshold` must be a whole number of readings, 0 or "
                       f"more (it is {value!r}).")
    return out


def window_readings(window_hours: float, interval: float) -> int:
    """How many readings a window of *window_hours* holds: 360 for six hours
    of one-minute readings."""
    return max(1, int(round(float(window_hours) / float(interval))))


def rolling_counts(moved: np.ndarray, width: int) -> np.ndarray:
    """How many readings of a centred window of *width* readings record
    movement, at each reading: R's ``zoo::rollapply(moved, width, sum,
    partial = TRUE)``. Centred as zoo centres it, the window holds the
    reading, ``width - 1 - floor(width/2)`` readings before it and
    ``floor(width/2)`` after (for 4: one before, two after; for 5: two and
    two), and at either end of the recording it is cut short."""
    moved = np.asarray(moved, dtype=bool)
    n = len(moved)
    after = int(width) // 2
    before = after - int(width) + 1
    cumulative = np.concatenate([[0], np.cumsum(moved)])
    index = np.arange(n)
    lo = np.clip(index + before, 0, n)
    hi = np.clip(index + after + 1, 0, n)
    return cumulative[hi] - cumulative[lo]


def detect_death(counts: Iterable[float], hours: Iterable[float], *,
                 window_hours: float = DEFAULT_DETECTION["window_hours"],
                 threshold: int = DEFAULT_DETECTION["threshold"],
                 interval: float | None = None) -> Fate:
    """One tube's fate from its movement counts, by the R code's rule (this
    module's docstring). *interval* is the readings' spacing in hours; the
    first two readings' when not given, as the R code takes it.

    The window is centred as R's ``zoo::rollapply`` centres it
    (:func:`rolling_counts`), cut short at the ends.
    """
    counts = np.asarray(list(counts) if not isinstance(counts, np.ndarray) else counts,
                        dtype=float)
    hours = np.asarray(list(hours) if not isinstance(hours, np.ndarray) else hours,
                       dtype=float)
    n = len(counts)
    moved = counts > 0
    if n == 0 or not moved.any():
        return Fate(NEVER_ALIVE)
    if interval is None:
        interval = float(hours[1] - hours[0]) if n > 1 else 1.0
    busy = rolling_counts(moved, window_readings(window_hours, interval)) > threshold
    if not busy.any():
        return Fate(NEVER_ALIVE)
    if busy[-1]:
        return Fate(CENSORED, float(hours[-1]))
    alive = np.flatnonzero(busy & moved)
    if not len(alive):
        return Fate(NEVER_ALIVE)
    return Fate(DEAD, float(hours[alive[-1]]))


# ---------------------------------------------------------------------------
# Loading a recording
# ---------------------------------------------------------------------------

def recording_files(folder: str | Path) -> list[Path]:
    """The files the recording is read from: its design file and the monitor
    files it names (every monitor file when the design cannot be read), in
    name order."""
    folder = Path(folder)
    files = monitor_files(folder)
    try:
        wanted = set(read_design(folder).monitors())
        chosen = [p for number, p in files.items() if number in wanted]
    except DamError:
        chosen = list(files.values())
    design = design_path(folder)
    return sorted(chosen + ([design] if design else []), key=lambda p: p.name)


def fingerprint(folder: str | Path, file_hash) -> str | None:
    """One sha256 for the recording: its :func:`recording_files`, by name and
    content. *file_hash* hashes one file (cached by the caller). ``None`` when
    a file cannot be read."""
    digest = hashlib.sha256()
    for path in recording_files(folder):
        one = file_hash(path)
        if one is None:
            return None
        digest.update(path.name.encode("utf-8") + b"\0" + one.encode("ascii") + b"\n")
    return digest.hexdigest()


#: Monitor files already read, by path, size and modification time: a run
#: reads each one for its deaths and again for its activity, and the QC
#: viewer a third time. A few recordings' worth is kept.
_READINGS: dict[tuple, MonitorReading] = {}
_READINGS_KEPT = 64


def _reading(path: Path, number: int) -> MonitorReading:
    """:func:`read_monitor`, cached on the file's size and modification time,
    so a file changed in place is read again."""
    try:
        st = path.stat()
        key = (str(path.resolve()), number, st.st_size, st.st_mtime_ns)
    except OSError:
        return read_monitor(path, number)
    found = _READINGS.get(key)
    if found is None:
        found = read_monitor(path, number)
        if len(_READINGS) >= _READINGS_KEPT:
            _READINGS.pop(next(iter(_READINGS)))
        _READINGS[key] = found
    return found


@dataclass(frozen=True, eq=False)
class Tube:
    """One tube of a recording, as the design and its monitor give it: its
    movement counts at each reading, *hours* from the monitor's first
    reading, and its fly's fate."""

    chamber: str
    monitor: int
    channel: int
    hours: np.ndarray
    counts: np.ndarray
    #: The monitor's usual spacing between readings, in hours.
    interval: float
    fate: Fate
    #: The fly's level of each factor, in the design's factor order.
    levels: tuple[str | None, ...] = ()

    @property
    def alive_until(self) -> float | None:
        """When the fly was last known alive: its death, or the last reading
        for a fly censored; ``None`` for one never alive."""
        return self.fate.hours


def tubes(folder: str | Path, *, detection: Any = None,
          design: DamDesign | None = None) -> tuple[dict[str, Tube], list[str]]:
    """Every tube that holds a fly in the recording in *folder*, by chamber
    id in monitor and channel order, each with its counts and its fate under
    *detection* (``input.death_detection``); and what a person should know
    about the monitor files (readings left out, monitors no tube names).

    Raises :class:`DamError` when a monitor the design names is not there.
    """
    folder = Path(folder)
    design = design if design is not None else read_design(folder)
    settings = detection_settings(detection)
    files = monitor_files(folder)
    missing = [m for m in design.monitors() if m not in files]
    if missing:
        names = ", ".join(f"Monitor{m}.txt" for m in missing)
        raise DamError(f"{folder}: the design names monitor(s) "
                       f"{', '.join(map(str, missing))}, but {names} "
                       f"{'is' if len(missing) == 1 else 'are'} not there.")
    found: dict[str, Tube] = {}
    notes: list[str] = []
    for monitor in design.monitors():
        reading = _reading(files[monitor], monitor)
        if reading.unreadable:
            notes.append(f"{reading.path.name}: {reading.unreadable} reading(s) "
                         f"whose date or time could not be read were left out.")
        for (m, channel), levels in sorted(design.tubes.items()):
            if m != monitor:
                continue
            counts = reading.counts[:, channel - 1]
            fate = detect_death(counts, reading.hours,
                                window_hours=settings["window_hours"],
                                threshold=settings["threshold"],
                                interval=reading.interval)
            chamber = chamber_id(m, channel)
            found[chamber] = Tube(chamber, m, channel, reading.hours, counts,
                                  reading.interval, fate, tuple(levels))
    unused = [m for m in files if m not in design.monitors()]
    if unused:
        notes.append("Monitor file(s) with no tube in the design, not read: "
                     + ", ".join(files[m].name for m in unused) + ".")
    return found, notes


def load(folder: str | Path, *, time_unit: str | None = None,
         excluded_chambers: Iterable[Any] | None = None,
         detection: Any = None) -> tuple[pd.DataFrame, list[str]]:
    """The recording in *folder* as one row per fly, the frame every analysis
    reads: ``time``, ``event``, ``chamber``, ``treatment`` and each factor.

    *time_unit* converts the ages from hours (``None`` keeps hours).
    *excluded_chambers* are tube ids (``M2-05``) to leave out. *detection* is
    ``input.death_detection``. What a person should know — tubes never alive,
    monitors with no tube in the design — is listed in
    ``frame.attrs["load_warnings"]``.
    """
    from . import time_units
    from .exclusions import normalize_chamber

    folder = Path(folder)
    design = read_design(folder)
    settings = detection_settings(detection)
    found, notes = tubes(folder, detection=detection, design=design)
    unused = [n for n in notes if n.startswith("Monitor file(s)")]
    warnings = [n for n in notes if n not in unused]
    excluded = {normalize_chamber(c) for c in excluded_chambers or ()}
    factors = design.factor_names
    rows: list[dict] = []
    never: list[str] = []
    for chamber, tube in found.items():
        if normalize_chamber(chamber) in excluded:
            continue
        if tube.fate.fate == NEVER_ALIVE:
            never.append(chamber)
            continue
        record = {"time": tube.fate.hours, "event": 1 if tube.fate.fate == DEAD else 0,
                  "chamber": chamber}
        record.update(zip(factors, tube.levels))
        rows.append(record)
    warnings += unused
    if never:
        warnings.append(
            f"Tube(s) {', '.join(never)}: never moved enough to count as alive "
            f"(more than {settings['threshold']} readings with movement within "
            f"{settings['window_hours']:g} hours), so not analysed. An empty tube "
            f"belongs out of the design; a fly that escaped or was dead at the "
            f"start, in the exclusions.")

    frame = pd.DataFrame(rows, columns=["time", "event", "chamber", *factors])
    if time_unit is not None and len(frame):
        frame["time"] = frame["time"].astype(float) * time_units.per_hour(time_unit)
    frame["treatment"] = (frame[factors].fillna("").astype(str).agg("/".join, axis=1)
                          if len(frame) else pd.Series([], index=frame.index, dtype=str))
    frame = (frame[["time", "event", "chamber", "treatment", *factors]]
             .sort_values(["treatment", "time"]).reset_index(drop=True))
    frame.attrs["load_warnings"] = warnings
    return frame, list(factors)
