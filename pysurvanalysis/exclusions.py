"""Chamber exclusion groups for pySurvAnalysis projects.

Exclusions are stored in ``qc/remove_chambers.csv`` in the Experiment
Directory. Each row names a *group*, a chamber id, and an optional note.
Different groups let different scripts (or manual hub runs) apply different
exclusion sets from the same dataset.

CSV format::

    group,chamber,note
    default,3,low N — early deaths only
    default,7,
    review_v2,12,suspicious survival

Modeled on pyflic's ``base/exclusions.py``; the only difference is the
absence of a ``dfm_id`` column — survival projects don't have DFMs.

Reading and writing the file is pyLabKit's
(:mod:`labkit.description.exclusions`), in this package's format
(:data:`FORMAT`): its name and folder, the older root-level copy read while
``qc/`` has none, its chamber normaliser (:func:`normalize_chamber`), CRLF
line ends, the header kept when no row is left, and other groups' rows kept
exactly as read. What a group means to a run, and how its chambers are listed,
is this module's.
"""

from __future__ import annotations

import math
import numbers
from pathlib import Path
from typing import Any, Iterable

from labkit.description import exclusions as _ex
from labkit.description.exclusions import ExclusionsUnreadable

from .dam import canonical_chamber

__all__ = [
    "FORMAT",
    "ExclusionsUnreadable",
    "chambers_for_group",
    "exclusions_path",
    "list_groups",
    "normalize_chamber",
    "read_exclusions",
    "read_notes",
    "read_path",
    "write_exclusions",
]


def normalize_chamber(value: Any) -> Any:
    """A chamber id as every part of the app compares it.

    A whole number becomes an ``int`` however it arrives — ``12``, ``12.0``
    (a float column with one blank cell), ``"12"`` or ``"12.0"`` (a CSV saved
    by a spreadsheet); a DAM tube becomes ``M2-05`` however it is typed
    (``m2-5``); any other id is stripped text, compared exactly.
    ``None`` for a blank. The loader, the Run Summary, the Design-sheet
    estimate and the QC Viewer all go through this, so a chamber the file
    lists is the chamber the run removes.
    """
    if value is None or isinstance(value, bool):
        return None if value is None else str(value)
    if isinstance(value, numbers.Integral):
        return int(value)
    if isinstance(value, float):
        if math.isnan(value):
            return None
        return int(value) if value.is_integer() else str(value)
    text = str(value).strip()
    if not text or text.lower() == "nan":
        return None
    ## A DAM tube is compared as the loader names it, so a hand-typed
    ## ``m2-5`` removes tube ``M2-05`` (ADR-0016).
    tube = canonical_chamber(text)
    if tube is not None:
        return tube
    try:
        number = float(text)
    except ValueError:
        return text
    if not math.isfinite(number):
        return text
    return int(number) if number.is_integer() else str(number)


def _sort_key(chamber: Any) -> tuple:
    return (isinstance(chamber, str), chamber if not isinstance(chamber, str) else 0,
            str(chamber))


#: ``qc/remove_chambers.csv``, as this package reads and writes it. The file
#: reads come from is ``qc/``'s, or the pre-overhaul root-level copy while
#: ``qc/`` has none; every write goes to ``qc/``, and the first carries the
#: root copy's groups over, so two live files can never let the run and the
#: QC Viewer disagree. A file that exists but cannot be read is never written
#: over (:class:`ExclusionsUnreadable`): rewriting it from nothing would
#: delete every other group.
FORMAT = _ex.ExclusionFormat(
    filename="remove_chambers.csv",
    folder="qc",
    key=("chamber",),
    normalize={"chamber": normalize_chamber},
    legacy=("remove_chambers.csv",),
    unreadable=("{path} cannot be read ({error}) — its exclusions are unknown, "
                "so nothing is analysed as if it excluded none."),
)


def exclusions_path(experiment_dir: str | Path) -> Path:
    """Where an Experiment Directory's exclusion file lives — and where every
    write goes: ``qc/remove_chambers.csv``."""
    return _ex.exclusions_path(experiment_dir, FORMAT)


def read_path(experiment_dir: str | Path) -> Path:
    """The file reads come from: ``qc/remove_chambers.csv``, or the legacy
    root-level copy when ``qc/`` has none yet."""
    return _ex.read_path(experiment_dir, FORMAT)


def _rows(project_dir: str | Path, *, strict: bool) -> tuple:
    """The file's usable rows; none for no file, and for one that cannot be
    read unless *strict*, which raises :class:`ExclusionsUnreadable`."""
    try:
        return _ex.read_file(project_dir, FORMAT).rows
    except ExclusionsUnreadable:
        if strict:
            raise
        return ()


def read_exclusions(project_dir: str | Path, *, strict: bool = False) -> dict[str, list]:
    """Read ``remove_chambers.csv`` and return ``{group: [chamber, ...]}``.

    Returns an empty dict if the file does not exist. One that cannot be
    read is empty too for a listing surface, and an
    :class:`ExclusionsUnreadable` naming the file when *strict* — what a run
    asks for. Chamber lists are sorted (numerically when possible).
    """
    result: dict[str, list] = {}
    for row in _rows(project_dir, strict=strict):
        chamber = row.key[0]
        bucket = result.setdefault(row.group, [])
        if chamber not in bucket:
            bucket.append(chamber)
    for group in result:
        result[group] = sorted(result[group], key=_sort_key)
    return result


def read_notes(project_dir: str | Path, group: str) -> dict:
    """``{chamber: note}`` for *group*'s rows that carry a note."""
    notes: dict = {}
    for row in _rows(project_dir, strict=False):
        if row.group == group and row.note:
            notes[row.key[0]] = row.note
    return notes


def list_groups(project_dir: str | Path) -> list[str]:
    """Return group names in the order they first appear in the CSV."""
    return list(dict.fromkeys(row.group for row in _rows(project_dir, strict=False)))


def write_exclusions(
    project_dir: str | Path,
    group: str,
    chambers: Iterable,
    notes: dict | None = None,
) -> Path:
    """Write/update one named *group* in ``qc/remove_chambers.csv``.

    All rows for *group* are replaced with the entries in *chambers*. Rows
    for all other groups are preserved unchanged. If *chambers* is empty,
    all rows for *group* are removed. A pre-overhaul root-level file is the
    starting point when ``qc/`` has none, so its groups move into ``qc/``
    with the first write rather than being left behind.

    Parameters
    ----------
    project_dir:
        Experiment Directory (the file lives in its ``qc/`` subdirectory).
    group:
        Name of the exclusion group to update (e.g. ``"default"``).
    chambers:
        Iterable of chamber ids (int or str) — the complete desired
        exclusion set for this group.
    notes:
        Optional ``{chamber: note_text}`` for per-entry notes. A chamber it
        does not mention keeps the note the file already has for it — the QC
        Viewer has no notes column, and saving from it must not blank the
        notes someone typed into the file.

    Returns
    -------
    Path
        Absolute path to the written ``remove_chambers.csv``.
    """
    given = {normalize_chamber(k): v for k, v in (notes or {}).items()}
    rows = []
    for chamber in chambers:
        key = normalize_chamber(chamber)
        rows.append((chamber, given[key]) if key in given else (chamber,))
    return _ex.write_group(project_dir, FORMAT, group, rows, keep_notes=True).resolve()


def chambers_for_group(project_dir: str | Path, group: str, *,
                       strict: bool = False) -> set:
    """The set of chambers excluded by *group*. *strict*: a file that exists
    but cannot be read raises :class:`ExclusionsUnreadable` (a run), rather
    than reading as empty (a listing)."""
    return set(read_exclusions(project_dir, strict=strict).get(group, []))
