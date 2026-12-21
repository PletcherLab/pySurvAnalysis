"""The manual window and the ``?`` buttons that open it at a topic.

The reader is pyLabKit's (:mod:`labkit.help.window`): one window per application, which
every ``?`` turns to the page it names, so the manual keeps its place in Back and
Forward. Importing this module makes pySurv's manual (:data:`.pages.MANUAL`) the app's,
and makes pySurv's ``?`` the one a card's ``set_help`` puts in its title row.

pySurv's ``?`` is 27 px, half as large again as the 18 px it was (Scott asked for it,
2026-12-20). pySurv gives its own size, so pyLabKit's default does not reach it.
"""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QHBoxLayout, QWidget

from labkit import help as labhelp
from labkit.help import button as _button
from labkit.help import window as _window
from labkit.ui import widgets as _widgets

from .pages import MANUAL

#: The edge of pySurv's ``?``, in pixels.
BUTTON_SIZE = 27

HelpWindow = _window.HelpWindow
help_window = _window.help_window
show_help = _window.show_help
close_help = _window.close_help
#: F1 in a window opens the page its reference names: a topic, or a callable that
#: gives one, so it can follow whatever panel is open.
install_f1 = _button.install_f1


class HelpButton(_button.HelpButton):
    """The small round ``?`` beside an action or group: opens its page."""

    def __init__(
        self,
        ref: str,
        parent: QWidget | None = None,
        *,
        tooltip: str | None = None,
        size: int = BUTTON_SIZE,
    ) -> None:
        super().__init__(ref, parent, tooltip=tooltip, size=size)


def with_help(widget: QWidget, topic: str, *, stretch: bool = True) -> QWidget:
    """*widget* in a row with a ``?`` for *topic* on its right."""
    row = QWidget()
    lay = QHBoxLayout(row)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(4)
    lay.addWidget(widget, 1 if stretch else 0)
    if not stretch:
        lay.addStretch(0)
    lay.addWidget(HelpButton(topic), 0, Qt.AlignmentFlag.AlignVCenter)
    return row


def _card_help_button(topic: str, parent: QWidget) -> HelpButton:
    return HelpButton(topic, parent)


labhelp.configure(MANUAL, card_help=False)
_widgets.set_help_button_factory(_card_help_button)

__all__ = [
    "BUTTON_SIZE",
    "HelpButton",
    "HelpWindow",
    "close_help",
    "help_window",
    "install_f1",
    "show_help",
    "with_help",
]
