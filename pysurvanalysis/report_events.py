"""Tell whoever is listening that a report's Markdown copy was written.

The Hub shows each new report as a tab beside the PDF. The writers run on a
worker thread, so they only *announce* a path here; the Hub's listener hands
it to the GUI thread through a signal. Nothing in this module touches Qt, and
with no listener registered it does nothing.
"""

from __future__ import annotations

import contextlib
from collections.abc import Callable
from pathlib import Path

_listeners: list[Callable[[Path, str], None]] = []


def add_listener(fn: Callable[[Path, str], None]) -> None:
    """Call ``fn(markdown_path, title)`` after each report's ``.md`` is written."""
    _listeners.append(fn)


def remove_listener(fn: Callable[[Path, str], None]) -> None:
    if fn in _listeners:
        _listeners.remove(fn)


def announce(path: Path, title: str) -> None:
    for fn in _listeners[:]:
        ## A listener must never fail a report.
        with contextlib.suppress(Exception):
            fn(Path(path), title)
