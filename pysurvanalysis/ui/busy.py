"""The busy pointer: what tells a person pySurv is working, not hung.

Two kinds, as the desktop draws them:

* :func:`busy_cursor` / :func:`busy` — the **wait** pointer, while a step runs
  on the window's own thread (loading a Project, reading a workbook, drawing
  a figure). The window cannot answer until it ends.
* :class:`WorkingCursor` — the **arrow with a spinner**, for as long as a task
  runs in the background. The window still answers; the pointer says a run
  is going on.

A dialog that opens inside a busy step (a warning, a question, a file
chooser) gets the ordinary arrow while it is shown: it is waiting for the
person, and a wait pointer over it would say the opposite.

Qt keeps override cursors on a stack that pops only from the top, and a
background task ends when it ends, not when the step above it does. So the
requests are kept here, each removed by its own handle in any order, and Qt
is given one override: the newest request's.

Without a ``QApplication`` (a script, a test of the domain) all of this does
nothing. The keeper belongs to the ``QApplication`` it was made under and
goes with it; a later application gets a new one.
"""

from __future__ import annotations

import functools
import inspect
from contextlib import contextmanager
from typing import Callable, Iterator

from PyQt6 import sip
from PyQt6.QtCore import QEvent, QObject, Qt
from PyQt6.QtGui import QCursor
from PyQt6.QtWidgets import QApplication, QDialog


class _Pointer(QObject):
    """Every pointer request now open, and the one Qt is showing."""

    def __init__(self, parent: QObject) -> None:
        super().__init__(parent)
        self._requests: list[tuple[object, Qt.CursorShape]] = []
        self._applied = False
        #: Busy steps now running; dialogs get the arrow only inside one.
        self.steps = 0
        #: Dialogs shown during a busy step → their arrow's handle.
        self._dialogs: dict[QDialog, object] = {}

    def push(self, shape: Qt.CursorShape) -> object:
        handle = object()
        self._requests.append((handle, shape))
        self._apply()
        return handle

    def pop(self, handle: object) -> None:
        self._requests = [r for r in self._requests if r[0] is not handle]
        self._apply()

    def _apply(self) -> None:
        if not self._requests:
            if self._applied:
                QApplication.restoreOverrideCursor()
                self._applied = False
            return
        cursor = QCursor(self._requests[-1][1])
        if self._applied:
            QApplication.changeOverrideCursor(cursor)
        else:
            QApplication.setOverrideCursor(cursor)
            self._applied = True

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 - Qt API
        kind = event.type()
        if kind == QEvent.Type.Show and self.steps and isinstance(obj, QDialog) \
                and obj.isWindow() and obj not in self._dialogs:
            self._dialogs[obj] = self.push(Qt.CursorShape.ArrowCursor)
        elif kind == QEvent.Type.Hide and obj in self._dialogs:
            self.pop(self._dialogs.pop(obj))
        return False

    def release_dialogs(self) -> None:
        """Drop the arrows of dialogs still open as the last busy step ends
        (one it opened with ``show()``): nothing is left to wait over them."""
        for handle in self._dialogs.values():
            self.pop(handle)
        self._dialogs.clear()


_pointer: _Pointer | None = None


def _alive() -> _Pointer | None:
    """The keeper, unless there is none or its application has gone."""
    if _pointer is None or sip.isdeleted(_pointer):
        return None
    return _pointer


def _the_pointer() -> _Pointer | None:
    global _pointer
    app = QApplication.instance()
    if app is None:
        return None
    if _alive() is None:
        _pointer = _Pointer(app)
    return _pointer


@contextmanager
def busy_cursor() -> Iterator[None]:
    """The wait pointer for the length of the ``with`` block. Nests."""
    pointer = _the_pointer()
    if pointer is None:
        yield
        return
    app = QApplication.instance()
    if pointer.steps == 0:
        app.installEventFilter(pointer)
    pointer.steps += 1
    handle = pointer.push(Qt.CursorShape.WaitCursor)
    try:
        yield
    finally:
        pointer.pop(handle)
        pointer.steps -= 1
        if pointer.steps == 0:
            pointer.release_dialogs()
            app.removeEventFilter(pointer)


def busy(fn: Callable) -> Callable:
    """Run *fn* under :func:`busy_cursor`. For methods connected to signals.

    PyQt calls a slot with only as many of a signal's arguments as the
    function accepts: ``clicked`` sends ``checked``, and a handler written
    ``def _action(self)`` never sees it. A wrapper taking ``*args`` would
    receive it and pass it on, so this one passes on only as many positional
    arguments as *fn* itself accepts.
    """
    params = inspect.signature(fn).parameters.values()
    if any(p.kind is p.VAR_POSITIONAL for p in params):
        limit = None
    else:
        limit = sum(p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)
                    for p in params)

    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        with busy_cursor():
            return fn(*(args if limit is None else args[:limit]), **kwargs)

    return wrapper


class WorkingCursor:
    """The arrow-with-spinner pointer from :meth:`start` until :meth:`stop`.

    For a background task: start it when the task starts, stop it from the
    task's ``finished`` signal. Each call is safe to repeat.
    """

    def __init__(self) -> None:
        self._handle: object | None = None

    @property
    def on(self) -> bool:
        return self._handle is not None

    def start(self) -> None:
        pointer = _the_pointer()
        if self._handle is None and pointer is not None:
            self._handle = pointer.push(Qt.CursorShape.BusyCursor)

    def stop(self) -> None:
        handle, self._handle = self._handle, None
        pointer = _alive()
        if handle is not None and pointer is not None:
            pointer.pop(handle)
