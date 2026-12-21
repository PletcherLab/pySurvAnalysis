"""Worm plate workbooks: *C. elegans* lifespans, plates of worms censused by date.

A **worm plate workbook** is the lab's template for every nematode survival
experiment (ADR-0018): one ``.xlsx`` of three sheets.

* ``About`` — a label in column A and its value in B: ``Experiment Name:``,
  ``Notes:``, ``Start Date:`` and ``Start Time:``. The start is **Day 0**, and
  every age is counted from it.
* ``Design`` — ``Plate``, then one column per factor (``Genotype``,
  ``Color``), one row per plate. A column of starting counts (``Worms``, or
  ``N``) is optional: it gives each plate's worms at the start, and is not a
  factor.
* ``Data`` — one row per plate per census: ``Date``, ``Time``, ``Plate``,
  ``Dead``, ``OtherDead`` and ``Censored``, the worms scored so at that census.

How the counts become worms:

* A plate's ``Dead`` die at the census they are scored at.
* ``OtherDead`` (worms lost to bagging, rupture or crawling off) die there too,
  unless ``input.other_deaths: censored`` says to censor them at that census
  instead (Scott, 2026-12-19: "default is to combine them into a single death
  count").
* ``Censored`` are censored there.
* With a starting count, the worms of a plate never scored are censored at its
  last census, as a DLife workbook's ``SampleSize`` does
  (``global.assume_censored``). Without one, a plate's N is the worms it
  scores, so a lifespan is analysed whole once every worm is scored.
* A worm scored at Day 0 itself was never at risk after the start, and is left
  out with a warning naming its plate: it changes no curve or test, and an
  age of 0 is one the parametric fits cannot take.

Ages are hours from Day 0, converted into ``global.time_unit`` as a DLife
workbook's are. Nothing is guessed (Scott, 2026-12-19): a Start Date that is
not a date, a census before Day 0, a count that is not a whole number, or
times given for some censuses and not others, is refused with the row and the
fix. Times may be left out everywhere, the start's included: ages are then
whole days.

A workbook is recognised by what it holds, whatever its name: ``Design`` and
``Data`` sheets, no DLife ``RawData`` sheet, and a ``Data`` sheet whose header
names a date, a plate and the dead.

Nothing here is Qt, and nothing is written.
"""

from __future__ import annotations

import datetime as dt
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

import pandas as pd

#: The input format's name in ``input.format``.
FORMAT = "worm"

#: What OtherDead worms are: ``input.other_deaths`` → what a window calls it.
OTHER_DEATHS_KEY = "other_deaths"
OTHER_DEATHS = {"death": "Count as deaths", "censored": "Censor them"}
DEFAULT_OTHER_DEATHS = "death"
#: ``frame.attrs`` key: the OtherDead worms scored after Day 0, by plate, on
#: the plates not excluded. A Focus counts its own plates' from it
#: (:func:`counted_over`), so its report and Run Summary name only those.
OTHER_DEAD_BY_PLATE = "worm_other_dead_by_plate"

#: The sheets, by the token their names reduce to (any capitals and spaces).
_ABOUT, _DESIGN, _DATA, _DLIFE_RAW = "about", "design", "data", "rawdata"

#: A Data column's role → the tokens its header may reduce to.
_DATA_COLUMNS = {
    "date": {"date", "censusdate", "day"},
    "time": {"time", "censustime"},
    "plate": {"plate", "plateid", "plateno", "platenumber"},
    "dead": {"dead", "deaths", "death", "died"},
    "other": {"otherdead", "otherdeaths", "otherdeath", "other"},
    "censored": {"censored", "censor", "cens"},
}

#: The Design's plate column, and its optional starting count.
_PLATE_TOKENS = _DATA_COLUMNS["plate"]
_COUNT_TOKENS = {"worms", "nworms", "n", "samplesize", "startcount",
                 "startingcount", "startingworms", "numberofworms", "wormsplated"}

#: The About sheet's labels → what they are.
_ABOUT_LABELS = {
    "experimentname": "name", "name": "name", "title": "name",
    "notes": "notes", "note": "notes",
    "startdate": "start_date", "day0": "start_date", "dayzero": "start_date",
    "starttime": "start_time",
}

_DATE_FORMATS = ("%m/%d/%Y", "%m/%d/%y", "%Y-%m-%d", "%m-%d-%Y", "%m-%d-%y",
                 "%d %b %Y", "%d %B %Y", "%b %d %Y", "%B %d %Y", "%b %d, %Y",
                 "%B %d, %Y", "%d-%b-%Y", "%d-%b-%y")
_TIME_TEXT = re.compile(
    r"^\s*(\d{1,2})(?:[:.](\d{2}))?(?::(\d{2}))?\s*(?:([ap])\.?\s*m\.?)?\s*$",
    re.IGNORECASE)


class WormError(ValueError):
    """A worm plate workbook that cannot be read as it stands: the message
    names the workbook, the sheet and row, and what to change."""


def _token(text: Any) -> str:
    """A header or label reduced for matching: lower-case letters and digits."""
    return "".join(ch for ch in str(text).lower() if ch.isalnum())


def _blank(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    try:
        return bool(value != value)          # NaN, NaT
    except (TypeError, ValueError):
        return False


# ---------------------------------------------------------------------------
# Recognising a workbook
# ---------------------------------------------------------------------------

_RECOGNISED: dict[tuple, bool] = {}


def is_workbook(path: str | Path | None) -> bool:
    """*path* is a worm plate workbook: an ``.xlsx`` with ``Design`` and
    ``Data`` sheets and no ``RawData``, whose Data header names a date, a
    plate and the dead. Read from the header alone, and remembered for an
    unchanged file."""
    if path is None:
        return False
    p = Path(path)
    if p.suffix.lower() != ".xlsx" or p.name.startswith(("~$", "._")):
        return False
    try:
        st = os.stat(p)
    except OSError:
        return False
    if not os.path.isfile(p):
        return False
    key = (str(p.resolve()), st.st_size, st.st_mtime_ns)
    if key in _RECOGNISED:
        return _RECOGNISED[key]
    try:
        import openpyxl

        book = openpyxl.load_workbook(p, read_only=True, data_only=True)
        try:
            sheets = {_token(name): name for name in book.sheetnames}
            found = False
            if _DESIGN in sheets and _DATA in sheets and _DLIFE_RAW not in sheets:
                header = next(book[sheets[_DATA]].iter_rows(max_row=1, values_only=True),
                              ())
                roles = _roles(header)
                found = {"date", "plate", "dead"} <= set(roles)
        finally:
            book.close()
    except Exception:  # noqa: BLE001 — a file that cannot be opened is not one
        found = False
    _RECOGNISED[key] = found
    return found


def _roles(header: Iterable[Any]) -> dict[str, int]:
    """Each Data column's role → its index, the first column of each role."""
    roles: dict[str, int] = {}
    for index, name in enumerate(header):
        if _blank(name):
            continue
        token = _token(name)
        for role, tokens in _DATA_COLUMNS.items():
            if token in tokens:
                roles.setdefault(role, index)
                break
    return roles


# ---------------------------------------------------------------------------
# Reading dates and times
# ---------------------------------------------------------------------------

def parse_date(value: Any) -> dt.date | None:
    """A date cell as a date: an Excel date, its serial number, or text such as
    ``11/30/2026`` or ``2026-11-30``. ``None`` when it is not one."""
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if 1 <= value < 2958466:
            from openpyxl.utils.datetime import from_excel

            try:
                return from_excel(value).date()
            except (ValueError, OverflowError):
                return None
        return None
    if isinstance(value, str):
        text = " ".join(value.split())
        for fmt in _DATE_FORMATS:
            try:
                return dt.datetime.strptime(text, fmt).date()
            except ValueError:
                continue
    return None


def parse_time(value: Any) -> dt.time | None:
    """A time cell as a time of day: an Excel time, a fraction of a day, or
    text such as ``12:00pm``, ``9:30 AM``, ``13:45`` or ``noon``. ``None``
    when it is not one."""
    if isinstance(value, dt.datetime):
        return value.time()
    if isinstance(value, dt.time):
        return value
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if 0 <= value < 1:
            seconds = round(value * 86400)
            return dt.time(seconds // 3600, seconds % 3600 // 60, seconds % 60)
        return None
    if not isinstance(value, str):
        return None
    text = value.strip().lower()
    if text == "noon":
        return dt.time(12, 0)
    if text == "midnight":
        return dt.time(0, 0)
    match = _TIME_TEXT.match(text)
    if match is None:
        return None
    hour, minute, second = (int(g) if g else 0 for g in match.group(1, 2, 3))
    half = match.group(4)
    if half:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if half.lower() == "p" else 0)
    if hour > 23 or minute > 59 or second > 59:
        return None
    return dt.time(hour, minute, second)


def _shown_time(moment: dt.datetime) -> str:
    """A census or the start as a person wrote it: ``11/30/2026 12:00pm``."""
    clock = moment.strftime("%I:%M%p").lstrip("0").lower()
    return f"{moment.month}/{moment.day}/{moment.year} {clock}"


def _shown(value: Any) -> str:
    """A cell's value as it reads in the workbook, for a message."""
    if isinstance(value, dt.datetime):
        return f"{value.month}/{value.day}/{value.year}"
    return str(value).strip()


# ---------------------------------------------------------------------------
# The workbook
# ---------------------------------------------------------------------------

@dataclass
class WormAbout:
    """The About sheet: the experiment's name and notes as written, and Day 0.

    *start* is ``None`` when Day 0 cannot be read, and *problem* says why;
    *timed* is whether the start gives a time of day."""

    name: str = ""
    notes: str = ""
    start: dt.datetime | None = None
    timed: bool = False
    problem: str = ""


@dataclass
class WormDesign:
    """The Design sheet: each plate's levels, in the sheet's order.

    *count_column* is the starting-count column's header, or ``""`` when the
    sheet has none; *counts* then holds each plate's count (``None`` blank)."""

    factor_names: list[str] = field(default_factory=list)
    frame: pd.DataFrame = field(default_factory=pd.DataFrame)
    count_column: str = ""

    @property
    def plates(self) -> list:
        return list(self.frame["Plate"]) if len(self.frame) else []

    def counts(self) -> dict:
        if not self.count_column or not len(self.frame):
            return {}
        return dict(zip(self.frame["Plate"], self.frame["Worms"]))


@dataclass
class Census:
    """One row of the Data sheet: a plate's worms scored at one census."""

    row: int
    plate: Any
    hours: float
    dead: int
    other: int
    censored: int


@dataclass
class WormWorkbook:
    about: WormAbout
    design: WormDesign
    censuses: list[Census]


def _sheet_names(book) -> dict[str, str]:
    return {_token(name): name for name in book.sheetnames}


def read_about(path: str | Path) -> WormAbout:
    """The About sheet, never raising: a Day 0 that cannot be read is
    :attr:`WormAbout.problem`."""
    import openpyxl

    p = Path(path)
    out = WormAbout()
    try:
        book = openpyxl.load_workbook(p, read_only=True, data_only=True)
    except Exception as err:  # noqa: BLE001
        out.problem = f"{p.name} cannot be opened as an Excel workbook ({err})."
        return out
    try:
        sheets = _sheet_names(book)
        if _ABOUT not in sheets:
            out.problem = (f"{p.name} has no About sheet, so Day 0 is unknown: add "
                           f"one with its Start Date and Start Time.")
            return out
        values: dict[str, Any] = {}
        for row in book[sheets[_ABOUT]].iter_rows(values_only=True):
            cells = list(row) + [None, None]
            label = _ABOUT_LABELS.get(_token(cells[0])) if not _blank(cells[0]) else None
            if label is not None:
                values.setdefault(label, cells[1])
    finally:
        book.close()
    out.name = "" if _blank(values.get("name")) else str(values["name"]).strip()
    out.notes = "" if _blank(values.get("notes")) else str(values["notes"]).strip()
    where = f"{p.name}: the About sheet's"
    raw_date = values.get("start_date")
    if _blank(raw_date):
        out.problem = (f"{where} Start Date is blank, so Day 0 is unknown: write "
                       f"it as m/d/yyyy, such as 11/30/2026.")
        return out
    day = parse_date(raw_date)
    if day is None:
        out.problem = (f"{where} Start Date, {_shown(raw_date)!r}, is not a date, "
                       f"so Day 0 is unknown: write it as m/d/yyyy, such as "
                       f"11/30/2026.")
        return out
    raw_time = values.get("start_time")
    clock = dt.time(0, 0)
    if not _blank(raw_time):
        parsed = parse_time(raw_time)
        if parsed is None:
            out.problem = (f"{where} Start Time, {_shown(raw_time)!r}, is not a time "
                           f"of day: write it as h:mm am or pm, such as 12:00pm.")
            return out
        clock, out.timed = parsed, True
    out.start = dt.datetime.combine(day, clock)
    return out


def read_design(path: str | Path) -> WormDesign:
    """The Design sheet: ``Plate``, the optional starting count (as
    ``Worms``), and each factor, one row per plate. Its levels are read as a
    DLife Design sheet's are, so ``1`` and ``2.5`` name levels alike."""
    from .exclusions import normalize_chamber

    p = Path(path)
    try:
        import openpyxl

        book = openpyxl.load_workbook(p, read_only=True)
        sheet = _sheet_names(book).get(_DESIGN)
        book.close()
    except Exception as err:  # noqa: BLE001
        raise WormError(f"{p.name} cannot be opened as an Excel workbook ({err}).") from None
    if sheet is None:
        raise WormError(f"{p.name} has no Design sheet: add one with a Plate "
                        f"column and a column per factor.")
    raw = pd.read_excel(p, sheet_name=sheet)
    columns = [c for c in raw.columns
               if not _blank(c) and not str(c).startswith("Unnamed:")]
    plate_col = next((c for c in columns if _token(c) in _PLATE_TOKENS), None)
    if plate_col is None:
        raise WormError(f"{p.name}: the Design sheet has no Plate column: its first "
                        f"column should be Plate, one row per plate.")
    count_col = next((c for c in columns if c != plate_col
                      and _token(c) in _COUNT_TOKENS), None)
    factors = [str(c).strip() for c in columns if c not in (plate_col, count_col)]
    if not factors:
        raise WormError(f"{p.name}: the Design sheet has no factor columns after "
                        f"Plate, such as Genotype.")
    raw = raw.rename(columns={c: str(c).strip() for c in columns})
    plate_col, count_col = str(plate_col).strip(), (str(count_col).strip()
                                                     if count_col is not None else "")
    keep: list[int] = []
    plates: list[Any] = []
    counts: list[Any] = []
    seen: dict[Any, int] = {}
    for index, record in raw.iterrows():
        excel_row = int(index) + 2
        plate = record[plate_col]
        rest = [record[f] for f in factors] + ([record[count_col]] if count_col else [])
        if _blank(plate):
            if all(_blank(v) for v in rest):
                continue
            raise WormError(f"{p.name}: row {excel_row} of the Design sheet has "
                            f"levels but no Plate: give its plate number, or "
                            f"clear the row.")
        plate = normalize_chamber(plate)
        if plate in seen:
            raise WormError(f"{p.name}: plate {plate} is in the Design sheet twice "
                            f"(rows {seen[plate]} and {excel_row}): each plate has "
                            f"one row.")
        seen[plate] = excel_row
        count = None
        if count_col and not _blank(record[count_col]):
            count = _whole(record[count_col])
            if count is None:
                raise WormError(f"{p.name}: row {excel_row} of the Design sheet: "
                                f"{count_col} is {_shown(record[count_col])!r}, not a "
                                f"whole number of worms.")
        keep.append(index)
        plates.append(plate)
        counts.append(count)
    frame = raw.loc[keep, factors].copy() if keep else pd.DataFrame(columns=factors)
    ## Whole numbers stay whole, as a DLife Design sheet's do: a column the
    ## blank rows made float would name its levels 1.0 and 2.0.
    for factor in factors:
        values = frame[factor].dropna()
        if len(values) and pd.api.types.is_float_dtype(frame[factor]) and \
                all(float(v).is_integer() for v in values):
            frame[factor] = frame[factor].map(lambda v: v if _blank(v) else int(v))
    ## Kept as written: whole plates and counts, never 15.0 for a column
    ## with a blank in it.
    frame.insert(0, "Plate", pd.Series(plates, index=frame.index, dtype=object))
    frame.insert(1, "Worms", pd.Series(counts, index=frame.index, dtype=object))
    frame = frame.reset_index(drop=True)
    return WormDesign(factors, frame, count_col)


def _whole(value: Any) -> int | None:
    """A count as a whole number of worms, or ``None`` when it is not one."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
    elif isinstance(value, str):
        try:
            number = float(value.strip())
        except ValueError:
            return None
    else:
        return None
    if number != number or number < 0 or not number.is_integer():
        return None
    return int(number)


def read_censuses(path: str | Path, about: WormAbout) -> list[Census]:
    """The Data sheet, one :class:`Census` per row that holds anything, its
    age in hours from Day 0. Raises :class:`WormError` for a row that cannot
    be read, naming it."""
    from .exclusions import normalize_chamber

    p = Path(path)
    if about.start is None:
        raise WormError(about.problem)
    import openpyxl

    book = openpyxl.load_workbook(p, read_only=True, data_only=True)
    try:
        sheet = _sheet_names(book).get(_DATA)
        if sheet is None:
            raise WormError(f"{p.name} has no Data sheet.")
        rows = list(book[sheet].iter_rows(values_only=True))
    finally:
        book.close()
    if not rows:
        raise WormError(f"{p.name}: the Data sheet is empty.")
    roles = _roles(rows[0])
    missing = [name for role, name in (("date", "Date"), ("plate", "Plate"),
                                       ("dead", "Dead")) if role not in roles]
    if missing:
        raise WormError(f"{p.name}: the Data sheet has no {' or '.join(missing)} "
                        f"column. Its header is Date, Time, Plate, Dead, OtherDead, "
                        f"Censored.")

    def cell(row: tuple, role: str) -> Any:
        index = roles.get(role)
        return row[index] if index is not None and index < len(row) else None

    out: list[Census] = []
    timed_rows: list[int] = []
    untimed_rows: list[int] = []
    for number, row in enumerate(rows[1:], start=2):
        if all(_blank(v) for v in row):
            continue
        where = f"{p.name}: row {number} of the Data sheet"
        raw_plate = cell(row, "plate")
        if _blank(raw_plate):
            raise WormError(f"{where} has no Plate: give its plate number, or clear "
                            f"the row.")
        raw_date = cell(row, "date")
        if _blank(raw_date):
            raise WormError(f"{where} has no Date: give the census's date as "
                            f"m/d/yyyy, or clear the row.")
        day = parse_date(raw_date)
        if day is None:
            raise WormError(f"{where}: its Date, {_shown(raw_date)!r}, is not a date: "
                            f"write it as m/d/yyyy, such as 12/4/2026.")
        raw_time = cell(row, "time")
        clock = dt.time(0, 0)
        if _blank(raw_time):
            untimed_rows.append(number)
        else:
            parsed = parse_time(raw_time)
            if parsed is None:
                raise WormError(f"{where}: its Time, {_shown(raw_time)!r}, is not a "
                                f"time of day: write it as h:mm am or pm, such as "
                                f"12:00pm.")
            clock = parsed
            timed_rows.append(number)
        counts = {}
        for role, header in (("dead", "Dead"), ("other", "OtherDead"),
                             ("censored", "Censored")):
            value = cell(row, role)
            if _blank(value):
                counts[role] = 0
                continue
            whole = _whole(value)
            if whole is None:
                raise WormError(f"{where}: {header} is {_shown(value)!r}, not a whole "
                                f"number of worms.")
            counts[role] = whole
        moment = dt.datetime.combine(day, clock)
        out.append(Census(number, normalize_chamber(raw_plate),
                          (moment - about.start).total_seconds() / 3600.0,
                          counts["dead"], counts["other"], counts["censored"]))

    ## Times are given everywhere or nowhere: a census with no time beside a
    ## start that has one would be read at midnight, half a day out.
    if about.timed and untimed_rows:
        raise WormError(
            f"{p.name}: row {untimed_rows[0]} of the Data sheet has no Time, but the "
            f"About sheet's Start Time gives one: give every census its time, or "
            f"leave the times out everywhere and ages are whole days.")
    if not about.timed and timed_rows:
        raise WormError(
            f"{p.name}: the About sheet's Start Time is blank, but the censuses have "
            f"times (row {timed_rows[0]}): give the Start Time, such as 12:00pm.")
    for census in out:
        if census.hours < 0:
            moment = about.start + dt.timedelta(hours=census.hours)
            raise WormError(
                f"{p.name}: row {census.row} of the Data sheet, {_shown_time(moment)}, "
                f"is before Day 0 ({_shown_time(about.start)}, the About sheet's "
                f"start): correct its Date, or the Start Date.")
    return out


def read(path: str | Path) -> WormWorkbook:
    """The whole workbook, or :class:`WormError` naming what stops it."""
    about = read_about(path)
    if about.start is None:
        raise WormError(about.problem)
    design = read_design(path)
    return WormWorkbook(about, design, read_censuses(path, about))


_PROBLEMS: dict[tuple, list[str]] = {}


def problems(path: str | Path) -> list[str]:
    """What stops *path* being read as a worm plate workbook; empty = fine.
    Remembered for an unchanged file: Validate YAMLs and the Hub ask it of
    every member on every refresh."""
    try:
        st = os.stat(path)
        key: tuple | None = (str(Path(path).resolve()), st.st_size, st.st_mtime_ns)
    except OSError:
        key = None
    if key is not None and key in _PROBLEMS:
        return list(_PROBLEMS[key])
    try:
        read(path)
        found: list[str] = []
    except WormError as err:
        found = [str(err)]
    except Exception as err:  # noqa: BLE001 — any failure to read is the answer
        found = [f"{Path(path).name} could not be read as a worm plate workbook "
                 f"({type(err).__name__}: {err})."]
    if key is not None:
        _PROBLEMS[key] = found
    return list(found)


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------

def other_deaths_setting(value: Any = None) -> str:
    """``input.other_deaths`` as one of :data:`OTHER_DEATHS`: unset is
    ``death``. An unknown value is :func:`other_deaths_problems`'s to name;
    read here as the default."""
    text = str(value).strip().lower() if isinstance(value, str) else None
    return text if text in OTHER_DEATHS else DEFAULT_OTHER_DEATHS


def other_deaths_problems(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str) and value.strip().lower() in OTHER_DEATHS:
        return []
    return [f"`input.{OTHER_DEATHS_KEY}` must be "
            f"{' or '.join(OTHER_DEATHS)} (got {value!r})."]


def counted_over(record: dict, by_plate: dict, plates: Iterable[Any]) -> dict:
    """*record* (``frame.attrs["worm"]``) with ``other_dead`` counted over
    *plates* alone: the plates a Focus keeps. *by_plate* is
    ``frame.attrs[OTHER_DEAD_BY_PLATE]``; a plate is matched by its text, as
    a Focus may have turned the column's numbers into strings."""
    wanted = {str(plate) for plate in plates}
    counted = dict(record)
    counted["other_dead"] = int(sum(n for plate, n in by_plate.items()
                                    if str(plate) in wanted))
    return counted


def describe_other_deaths(setting: str) -> str:
    """How OtherDead worms were counted, in words for a log or a report."""
    return ("counted as deaths" if other_deaths_setting(setting) == "death"
            else "censored at their census")


# ---------------------------------------------------------------------------
# Loading
# ---------------------------------------------------------------------------

def load(path: str | Path, *, time_unit: str | None = None,
         excluded_chambers: Iterable[Any] | None = None,
         other_deaths: Any = None,
         assume_censored: bool = True) -> tuple[pd.DataFrame, list[str]]:
    """The workbook as one row per worm, the frame every analysis reads:
    ``time``, ``event``, ``chamber`` (the plate), ``treatment`` and each
    factor.

    *other_deaths* is ``input.other_deaths``. *assume_censored* censors a
    plate's unscored worms at its last census when the Design gives starting
    counts. What a person should know is listed in
    ``frame.attrs["load_warnings"]``; Day 0 and the counting of OtherDead in
    ``frame.attrs["worm"]``, and the OtherDead worms of each plate in
    ``frame.attrs[OTHER_DEAD_BY_PLATE]``, for a Focus to count its own.
    """
    from . import time_units
    from .exclusions import normalize_chamber

    p = Path(path)
    book = read(p)
    setting = other_deaths_setting(other_deaths)
    design = book.design
    factors = list(design.factor_names)
    levels = {plate: dict(zip(factors, row))
              for plate, row in zip(design.frame["Plate"],
                                    design.frame[factors].itertuples(index=False,
                                                                     name=None))}
    counts = design.counts()
    excluded = {normalize_chamber(c) for c in excluded_chambers or ()}

    by_plate: dict[Any, list[Census]] = {}
    for census in book.censuses:
        by_plate.setdefault(census.plate, []).append(census)

    rows: list[dict] = []
    warnings: list[str] = []
    day_0_scored: list[str] = []
    other_total = 0
    other_by_plate: dict[Any, int] = {}
    for plate, censuses in by_plate.items():
        if plate in excluded:
            continue
        scored = sum(c.dead + c.other + c.censored for c in censuses)
        if plate not in levels:
            warnings.append(
                f"Plate {plate}: in the Data sheet ({scored} worms scored) but not in "
                f"the Design sheet — it has no treatment and is not analysed; add its "
                f"row to the Design sheet.")
            continue
        factor_values = levels[plate]
        censuses = sorted(censuses, key=lambda c: c.hours)
        for c in censuses:
            if c.hours <= 0:
                at_start = c.dead + c.other + c.censored
                if at_start:
                    day_0_scored.append(f"plate {plate} ({at_start})")
                continue
            other_event = 1 if setting == "death" else 0
            for n, event in ((c.dead, 1), (c.other, other_event), (c.censored, 0)):
                for _ in range(n):
                    rows.append({"time": c.hours, "event": event, "chamber": plate,
                                 **factor_values})
            other_total += c.other
            other_by_plate[plate] = other_by_plate.get(plate, 0) + c.other
        if not design.count_column:
            continue
        start = counts.get(plate)
        if start is None:
            warnings.append(
                f"Plate {plate}: its {design.count_column} is blank, so no survivors "
                f"are assumed — N is the {scored} scored in the Data sheet.")
        elif scored > start:
            warnings.append(
                f"Plate {plate}: the Data sheet scores {scored} worms but its "
                f"{design.count_column} is {start} — N uses the {scored} scored; check "
                f"the Design or the Data sheet.")
        elif assume_censored and start > scored:
            last = censuses[-1].hours
            for _ in range(start - scored):
                rows.append({"time": last, "event": 0, "chamber": plate,
                             **factor_values})
    if day_0_scored:
        warnings.append(
            f"Worms scored at Day 0 itself, in {', '.join(day_0_scored)}: never at "
            f"risk after the start, so left out of the analysis and of N.")
    never = [plate for plate in design.plates
             if plate not in by_plate and plate not in excluded]
    if never:
        warnings.append(
            f"Plate(s) {', '.join(str(p_) for p_ in never)}: in the Design sheet but "
            f"never censused in the Data sheet, so not analysed.")

    frame = pd.DataFrame(rows, columns=["time", "event", "chamber", *factors])
    if time_unit is not None and len(frame):
        frame["time"] = frame["time"].astype(float) * time_units.per_hour(time_unit)
    frame["time"] = frame["time"].astype(float)
    frame["event"] = frame["event"].astype(int)
    frame["treatment"] = (frame[factors].fillna("").astype(str).agg("/".join, axis=1)
                          if len(frame) else pd.Series([], index=frame.index, dtype=str))
    frame = (frame[["time", "event", "chamber", "treatment", *factors]]
             .sort_values(["treatment", "time"], kind="stable").reset_index(drop=True))
    frame.attrs["load_warnings"] = warnings
    frame.attrs["worm"] = {"day_0": book.about.start.isoformat(timespec="minutes"),
                           "day_0_text": day_0_text(book.about),
                           OTHER_DEATHS_KEY: setting, "other_dead": other_total}
    frame.attrs[OTHER_DEAD_BY_PLATE] = other_by_plate
    return frame, factors


def day_0_text(about: WormAbout) -> str:
    """Day 0 as the workbook gives it, for a log line or a report:
    ``11/30/2026 12:00pm``, or the date alone when the start has no time;
    ``""`` when it cannot be read."""
    if about.start is None:
        return ""
    if about.timed:
        return _shown_time(about.start)
    return f"{about.start.month}/{about.start.day}/{about.start.year}"
