"""Synthetic DAM recordings: ``Monitor<N>.txt`` files as DAMSystem writes them,
and their ``dam_design.csv``. Small enough to write in every test."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import numpy as np

from pysurvanalysis import dam

START = datetime(2025, 12, 17, 9, 0, 0)


def fly(n: int, last: int | None = None, every: int = 3) -> np.ndarray:
    """A fly's counts over *n* one-minute readings: one movement every
    *every* readings, the last at or before reading *last* (``None``: moving
    to the end)."""
    counts = np.zeros(n, dtype=int)
    stop = n if last is None else last + 1
    counts[0:stop:every] = 1
    return counts


def write_monitor(path, counts, *, start: datetime = START, minutes: float = 1,
                  before: int = 0, after_empty: int = 0, dashes: bool = False) -> Path:
    """Write a ``Monitor<N>.txt``: *counts* is ``(readings, ≤32)``, its
    columns channels 1, 2, …. *before* status-51 readings come first (the
    monitor waiting to start); *after_empty* status-1 readings with no
    movement follow a status-51 break (a restart with no flies in it)."""
    counts = np.asarray(counts)
    if counts.ndim == 1:
        counts = counts[:, None]
    full = np.zeros((counts.shape[0], dam.CHANNELS), dtype=int)
    full[:, :counts.shape[1]] = counts
    lines = []
    when = start - timedelta(minutes=minutes * before)
    index = 1

    def line(status: int, row) -> str:
        nonlocal when, index
        fmt = "%d-%b-%y" if dashes else "%d %b %y"
        cells = [str(index), when.strftime(fmt), when.strftime("%H:%M:%S"), str(status),
                 "0", "0", "0", "0", "0", "1", *map(str, row)]
        when += timedelta(minutes=minutes)
        index += 1
        return "\t".join(cells)

    zeros = [0] * dam.CHANNELS
    lines += [line(51, zeros) for _ in range(before)]
    lines += [line(1, row) for row in full]
    if after_empty:
        lines.append(line(51, zeros))
        lines += [line(1, zeros) for _ in range(after_empty)]
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="ascii")
    return path


#: The recording :func:`write_recording` writes: two monitors, two factors.
#: ``(monitor, channel): (Sex, Genotype, last reading with movement or None)``.
N_READINGS = 3000            # 50 hours of one-minute readings
TUBES = {
    (2, 1): ("m", "fic", 1200), (2, 2): ("m", "fic", 1320), (2, 3): ("m", "fic", 1440),
    (2, 4): ("m", "fic", None),                     # moving to the end: censored
    (2, 5): ("m", "nsyb", 1800), (2, 6): ("m", "nsyb", 1920),
    (2, 7): ("m", "nsyb", 2040), (2, 8): ("m", "nsyb", -1),   # never moved
    (16, 1): ("f", "fic", 1500), (16, 2): ("f", "fic", 1560), (16, 3): ("f", "fic", 1620),
    (16, 4): ("f", "fic", 1680),
    (16, 5): ("f", "nsyb", 2100), (16, 6): ("f", "nsyb", 2160),
    (16, 7): ("f", "nsyb", 2220), (16, 8): ("f", "nsyb", 2280),
}


def last_movement(last: int | None, every: int = 3) -> int:
    """The index of the last reading :func:`fly` gives movement at or before
    *last*."""
    stop = N_READINGS - 1 if last is None else last
    return stop - stop % every


def write_recording(folder, *, tubes=None, n: int = N_READINGS,
                    design: bool = True, extra_monitors=()) -> Path:
    """A DAM recording in *folder*: one ``Monitor<N>.txt`` per monitor of
    *tubes* (default :data:`TUBES`), and its ``dam_design.csv``."""
    tubes = TUBES if tubes is None else tubes
    folder = Path(folder)
    for monitor in sorted({m for m, _ in tubes} | set(extra_monitors)):
        counts = np.zeros((n, dam.CHANNELS), dtype=int)
        for (m, channel), (*_levels, last) in tubes.items():
            if m == monitor and last != -1:
                counts[:, channel - 1] = fly(n, last)
        write_monitor(folder / f"Monitor{monitor}.txt", counts)
    if design:
        lines = ["DAM,Channel,Sex,Genotype"]
        lines += [f"{m},{c},{sex},{genotype}"
                  for (m, c), (sex, genotype, _last) in sorted(tubes.items())]
        (folder / dam.DESIGN_FILENAME).write_text("\n".join(lines) + "\n")
    return folder
