"""The app's signature: its name, its badge, and the manifest that states them.

The Pletcher Lab's Lab Hub shows each lab app as a card: a Font Awesome glyph in
white on a rounded square of the app's colour, beside the app's name. The package
states the three once (``pysurvanalysis.APP_NAME``, ``APP_GLYPH``, ``APP_COLOR``),
``labapp.toml`` states them for the Lab Hub, and every window the app opens wears the
same badge as its icon. These tests hold those together. The badge is not drawn inside
any window: the Hub has no top bar (``test_ui.py`` pins that layout).

The Windows half of :func:`apply_app_identity` (an AppUserModelID, so the taskbar
shows the badge and not Python's icon) is only simulated here: nothing below runs
on Windows unless the suite does.
"""

from __future__ import annotations

import inspect
import os
import sys
import tomllib
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

from pysurvanalysis import APP_COLOR, APP_GLYPH, APP_NAME  # noqa: E402

REPO = Path(__file__).resolve().parents[1]


# --------------------------------------------------------------------------- the manifest


def test_the_name_is_the_labs_standard_one():
    """Case and all: it is what a person reads on the card and in every title."""
    assert APP_NAME == "pySurv"


def test_the_manifest_agrees_on_name_icon_and_colour():
    manifest = tomllib.loads((REPO / "labapp.toml").read_text(encoding="utf-8"))
    assert manifest["app"]["name"] == APP_NAME
    assert manifest["app"]["icon"] == APP_GLYPH
    assert manifest["app"]["colour"] == APP_COLOR
    assert manifest["windows"]["main"]["title"] == APP_NAME


# --------------------------------------------------------------------------- the badge


def _rgba(image, x: int, y: int) -> tuple[int, int, int, int]:
    return image.pixelColor(x, y).getRgb()


def _mostly_white(image, x: int, y: int) -> bool:
    """White, or an edge pixel most of the way there. The app colour never is:
    its green is 39 of 255."""
    red, green, blue, alpha = _rgba(image, x, y)
    return alpha == 255 and min(red, green, blue) >= 200


@pytest.mark.parametrize("size", [16, 256])
def test_the_badge_is_the_glyph_in_white_on_a_rounded_square_of_the_colour(qapp, size):
    from PyQt6.QtGui import QColor

    from pysurvanalysis.ui import render_app_badge

    badge = render_app_badge(size)
    assert (badge.width(), badge.height()) == (size, size)
    image = badge.toImage()

    ## Rounded: the corners are cut away, down to nothing.
    for x, y in ((0, 0), (size - 1, 0), (0, size - 1), (size - 1, size - 1)):
        assert _rgba(image, x, y)[3] == 0, (x, y)

    ## The square fills the side: just inside the top edge, clear of the
    ## corners and above the glyph, it is the app colour and nothing else.
    colour = QColor(APP_COLOR)
    assert _rgba(image, size // 2, 1) == (colour.red(), colour.green(), colour.blue(), 255)

    ## The glyph is white, in the middle.
    quarter = size // 4
    middle = range(size // 2 - quarter, size // 2 + quarter)
    white = sum(_mostly_white(image, x, y) for x in middle for y in middle)
    assert white >= 1
    if size >= 64:
        assert any(_rgba(image, x, y) == (255, 255, 255, 255) for x in middle for y in middle)
        ## A glyph, not a white square: most of the middle is still the colour.
        assert white < len(middle) ** 2


def test_the_icon_holds_the_badge_at_every_size(qapp):
    from pysurvanalysis.ui import app_icon
    from pysurvanalysis.ui.icons import APP_ICON_SIZES

    icon = app_icon()
    assert not icon.isNull()
    assert APP_ICON_SIZES == (16, 24, 32, 48, 64, 128, 256)
    assert sorted(size.width() for size in icon.availableSizes()) == list(APP_ICON_SIZES)


# --------------------------------------------------------------------------- the windows


def test_the_hub_window_wears_the_badge(qapp):
    """Once the program has taken its identity, the Hub's icon is the badge."""
    from PyQt6.QtCore import QSize
    from PyQt6.QtGui import QColor, QIcon

    from pysurvanalysis.apps.hub import HubWindow
    from pysurvanalysis.ui import apply_app_identity

    qapp.setWindowIcon(QIcon())
    apply_app_identity(qapp)
    window = HubWindow()
    try:
        icon = window.windowIcon()
        assert not icon.isNull()
        colour = QColor(APP_COLOR)
        at_32 = icon.pixmap(QSize(32, 32), 1.0).toImage()
        assert _rgba(at_32, 16, 1) == (colour.red(), colour.green(), colour.blue(), 255)
    finally:
        window.close()


def test_every_program_that_opens_a_window_takes_the_identity():
    """Each ``main()`` that makes a QApplication makes one call, right after it."""
    from pysurvanalysis.apps import config_editor, hub, plot_editor, qc_viewer

    programs = {p.name for p in (REPO / "pysurvanalysis").rglob("*.py")
                if "QApplication(sys.argv" in p.read_text(encoding="utf-8")}
    assert programs == {"hub.py", "qc_viewer.py", "plot_editor.py", "config_editor.py"}
    for module in (hub, qc_viewer, plot_editor, config_editor):
        lines = [line.strip() for line in inspect.getsource(module.main).splitlines()]
        made = next(i for i, line in enumerate(lines) if "QApplication(sys.argv" in line)
        assert lines[made + 1] == "apply_app_identity(app)", module.__name__


# --------------------------------------------------------------------------- Windows, simulated


def test_off_windows_the_taskbar_call_is_never_made(monkeypatch):
    import ctypes

    from pysurvanalysis.ui import icons

    called = []

    class _Shell32:
        def SetCurrentProcessExplicitAppUserModelID(self, app_id):  # noqa: N802 (Windows API)
            called.append(app_id)

    class _Windll:
        shell32 = _Shell32()

    monkeypatch.setattr(ctypes, "windll", _Windll(), raising=False)
    monkeypatch.setattr(sys, "platform", "linux")
    icons._claim_windows_taskbar_entry()
    assert called == []


def test_on_windows_the_process_is_given_an_id_of_its_own(monkeypatch):
    import ctypes

    from pysurvanalysis.ui import icons

    called = []

    class _Shell32:
        def SetCurrentProcessExplicitAppUserModelID(self, app_id):  # noqa: N802 (Windows API)
            called.append(app_id)

    class _Windll:
        shell32 = _Shell32()

    monkeypatch.setattr(ctypes, "windll", _Windll(), raising=False)
    monkeypatch.setattr(sys, "platform", "win32")
    icons._claim_windows_taskbar_entry()
    assert called == ["PletcherLab.pySurv"]


def test_a_failing_taskbar_call_never_stops_the_app(monkeypatch):
    import ctypes

    from pysurvanalysis.ui import icons

    class _Shell32:
        def SetCurrentProcessExplicitAppUserModelID(self, app_id):  # noqa: N802 (Windows API)
            raise OSError("shell32 said no")

    class _Windll:
        shell32 = _Shell32()

    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(ctypes, "windll", _Windll(), raising=False)
    icons._claim_windows_taskbar_entry()

    ## Nor does a ctypes with no windll at all.
    monkeypatch.delattr(ctypes, "windll")
    icons._claim_windows_taskbar_entry()


def test_a_pdf_report_names_the_app_by_its_official_name(tmp_path):
    """The PDF's Author is pySurv. It had been PyTrackingAnalysis, copied with the file."""
    from reportlab.platypus import Paragraph

    from pysurvanalysis import APP_NAME
    from pysurvanalysis.report_pkg.backends.reportlab_backend import _Doc

    path = tmp_path / "report.pdf"
    _Doc(str(path), "A report").build([Paragraph("text")])
    data = path.read_bytes()
    assert APP_NAME == "pySurv"
    assert b"/Author (pySurv)" in data
    assert b"PyTrackingAnalysis" not in data


def test_the_exported_user_guide_is_titled_with_the_official_name():
    from pysurvanalysis.help.export import manual_markdown

    assert manual_markdown().startswith("# pySurv — User Guide\n")
