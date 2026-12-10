"""pySurv's choices for pyLabKit's UI kit, made once, when this package is imported.

The theme, icons, widgets, settings, zoom views, tile strip and exception hook are
pyLabKit's (``labkit.ui``, in ``../pyLabKit``); pySurv's windows import them from there.
What is pySurv's own is said here, and every pySurv module that builds a window imports
this package first, so the choices are in place before the first widget:

* its glyphs: the survival ones and the others only pySurv names, and its own versions
  of the five the apps draw differently (``ai``, ``batch``, ``csv``, ``help``,
  ``report``);
* its look: the log in one fixed-width family, cards outlined at rest, and a card's
  ``?`` at the right of its title row;
* its own setting, ``interactive_plots``, off until the user turns it on;
* the plot dock's words (:data:`DOCK_LABELS`);
* the card's ``?``, pySurv's 18 px help button, which :mod:`pysurvanalysis.help.window`
  registers with its manual.

The app's identity (its name, badge, ``Psurv*`` object names and settings folder) is
said in :mod:`pysurvanalysis` itself.
"""

from __future__ import annotations

from labkit.ui import icons as _icons
from labkit.ui import settings as _settings
from labkit.ui import theme as _theme
from labkit.ui.theme import Category
from labkit.ui.widgets import DockLabels

#: pySurv's glyphs beyond the 32 every app shares (``labkit.ui.icons.SHARED_GLYPHS``):
#: logical name -> (qtawesome glyph, the category it is tinted with).
GLYPHS: dict[str, tuple[str, Category | None]] = {
    # The five each app draws its own way.
    "ai":           ("fa5s.robot",               Category.AI),
    "batch":        ("fa5s.layer-group",         Category.NEUTRAL),
    "csv":          ("fa5s.file-csv",            Category.LOAD),
    "help":         ("fa5s.question-circle",     Category.NEUTRAL),
    "report":       ("fa5s.file-alt",            Category.ANALYZE),
    # Navigation and actions.
    "experiment":   ("fa5s.flask",               Category.NEUTRAL),
    "analyze":      ("fa5s.microscope",          Category.ANALYZE),
    "excel":        ("fa5s.file-excel",          Category.LOAD),
    "filter":       ("fa5s.filter",              Category.LOAD),
    "factors":      ("fa5s.tags",                Category.LOAD),
    "up":           ("fa5s.chevron-up",          Category.NEUTRAL),
    "down":         ("fa5s.chevron-down",        Category.NEUTRAL),
    "check":        ("fa5s.check-circle",        Category.ANALYZE),
    "upgrade":      ("fa5s.level-up-alt",        Category.TOOLS),
    "figures":      ("fa5s.image",               Category.PLOTS),
    "validate":     ("fa5s.clipboard-check",     Category.TOOLS),
    # Survival.
    "km":           ("fa5s.chart-line",          Category.PLOTS),
    "hazard":       ("fa5s.heartbeat",           Category.PLOTS),
    "risk":         ("fa5s.shield-alt",          Category.PLOTS),
    "forest":       ("fa5s.tree",                Category.PLOTS),
    "interaction":  ("fa5s.random",              Category.PLOTS),
    "logrank":      ("fa5s.balance-scale",       Category.ANALYZE),
    "cox":          ("fa5s.project-diagram",     Category.ANALYZE),
    "rmst":         ("fa5s.calculator",          Category.ANALYZE),
    "parametric":   ("fa5s.wave-square",         Category.ANALYZE),
    "chamber":      ("fa5s.th",                  Category.QC),
}  # fmt: skip

#: The plot dock's clear buttons, in pySurv's words; its one fixed tab is "Output".
DOCK_LABELS = DockLabels(
    "Clear plot tabs",
    "Close every figure tab and show the Output tab.",
    "Clear output",
)

_icons.register_glyphs(GLYPHS)
_theme.configure(log_font="fixed", card_title_widgets="right", card_outline=True)
_settings.set_defaults({"interactive_plots": False})

# The card's ``?`` and the manual: imported last, as it draws on the glyphs above.
from ..help import window as _help_window  # noqa: E402, F401

__all__ = ["DOCK_LABELS", "GLYPHS"]
