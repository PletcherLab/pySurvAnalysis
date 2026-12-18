"""The units an experiment's ages are analysed in: days, hours or minutes.

``global.time_unit`` chooses one. A DLife workbook records each census age in
hours (its ``AgeH`` column), and a run converts those ages into the chosen
unit as the data loads, so every number a run reports (lifetables, medians,
means, RMST, the AFT fits) and every figure's time axis is in that unit. A
CSV's time column names no unit, so its ages are read as already being in the
chosen one and are not converted.

Pure Python: config validation and the Project dialog read it without the
analysis stack.
"""

from __future__ import annotations

#: The units offered, in the order the Project design window lists them.
UNITS: tuple[str, ...] = ("days", "hours", "minutes")

#: How many of each unit make one hour.
_PER_HOUR: dict[str, float] = {"days": 1 / 24, "hours": 1.0, "minutes": 60.0}

#: The unit a DLife workbook's ``AgeH`` column records ages in.
WORKBOOK_UNIT = "hours"


def canonical(value) -> str | None:
    """*value* as one of :data:`UNITS`, or ``None`` when it names none.

    Case and a missing plural are forgiven (``Day``, ``hour``), so a unit
    typed by hand into a config reads the way it was meant.
    """
    if not isinstance(value, str):
        return None
    text = value.strip().lower()
    if text in _PER_HOUR:
        return text
    if f"{text}s" in _PER_HOUR:
        return f"{text}s"
    return None


def per_hour(unit: str) -> float:
    """How many *unit* make one hour; raises ``ValueError`` for an unknown one."""
    name = canonical(unit)
    if name is None:
        raise ValueError(
            f"The time unit {unit!r} is not one pySurv knows. Set "
            f"global.time_unit to one of: {', '.join(UNITS)}.")
    return _PER_HOUR[name]


def automatic_label(unit: str) -> str:
    """The time-axis label a unit gets when no ``time_label`` is written."""
    return f"Age ({unit})"


def is_automatic_label(label) -> bool:
    """Whether *label* is the automatic label of one of the units.

    Such a label was written by a form, not chosen by a person: a config
    scaffolded with ``time_label: Age (days)`` would otherwise keep saying
    days after its unit became hours.
    """
    return isinstance(label, str) and label.strip() in {
        automatic_label(u) for u in UNITS}
