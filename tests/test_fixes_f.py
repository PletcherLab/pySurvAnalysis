"""Fixes from the 2026-11-28 review of the ``labapp`` branch — each test would
have caught its bug.

Domain tests first; the few that need a window import Qt inside the test and
never wait on a modal.
"""

from __future__ import annotations

import pandas as pd

from pysurvanalysis import data_loader


# ---------------------------------------------------------------------------
# An empty cohort is an empty frame, with any number of factors
# ---------------------------------------------------------------------------

def _two_factor_census():
    design = pd.DataFrame([(1, 5, 0, "wt", "AL"), (2, 5, 0, "mut", "DR")],
                          columns=["Chamber", "SampleSize", "StartTime",
                                   "Genotype", "Diet"])
    raw = pd.DataFrame([(24, 1, 2, 0), (24, 2, 1, 0)],
                       columns=["AgeH", "Chamber", "IntDeaths", "Censored"])
    return raw, design


def test_every_chamber_excluded_is_an_empty_frame_with_two_factors_too():
    """With two factors — what a DLife workbook usually has — joining an
    empty frame's factor columns gave a frame, not a column, and setting it
    as ``treatment`` raised. One factor happened to work."""
    raw, design = _two_factor_census()
    df = data_loader.build_individual_data(raw, design, ["Genotype", "Diet"],
                                           excluded_chambers={1, 2})
    assert len(df) == 0
    assert list(df.columns) == ["time", "event", "chamber", "treatment",
                                "Genotype", "Diet"]


def test_a_lifespan_with_no_census_yet_is_an_empty_frame():
    """A workbook DLife has only just started: a Design sheet, no RawData
    rows yet."""
    raw, design = _two_factor_census()
    df = data_loader.build_individual_data(raw.iloc[0:0], design,
                                           ["Genotype", "Diet"])
    assert len(df) == 0
    assert list(df.columns) == ["time", "event", "chamber", "treatment",
                                "Genotype", "Diet"]


# ---------------------------------------------------------------------------
# Edit About… in the Experiment configs dialog opens a window that takes input
# ---------------------------------------------------------------------------

def test_edit_about_from_the_configs_dialog_is_not_blocked_by_the_dialog(
        qapp, tmp_path):
    """The Hub runs the dialog modally (``exec()``). A window it opened with no
    parent was blocked by it — shown, but deaf to every key and click until
    the dialog was closed."""
    from PyQt6.QtCore import QEvent, QObject

    from pysurvanalysis.apps import project_dialogs
    from pysurvanalysis.domain import Project
    from tests.test_about_config import full_about, make_member

    root = tmp_path / "P"
    project = Project.create(root, name="P")
    make_member(root / "m1", about=full_about())
    blocked: list = []

    class Spy(QObject):
        def eventFilter(self, obj, event):  # noqa: N802 — Qt API
            if event.type() == QEvent.Type.WindowBlocked:
                blocked.append(obj)
            return False

    spy = Spy()
    qapp.installEventFilter(spy)
    dialog = project_dialogs.MemberConfigsDialog(None, project)
    dialog.setModal(True)                    # what exec() makes it
    dialog.show()
    editor = None
    try:
        dialog._table.selectRow([r.name for r in dialog._rows].index("m1"))
        assert dialog._btn_about.isEnabled()
        editor = dialog._edit_about_selected()
        qapp.processEvents()
        assert editor.directory == (root / "m1").resolve()
        assert editor.isVisible()
        assert editor not in blocked
    finally:
        qapp.removeEventFilter(spy)
        if editor is not None:
            editor._confirm_discard = lambda: True
            editor.close()
        dialog.close()



# ---------------------------------------------------------------------------
# The About Editor says a folder it cannot look inside, and carries on
# ---------------------------------------------------------------------------

def test_the_about_editor_opens_a_folder_it_cannot_look_inside(qapp, tmp_path):
    """A folder that can be listed but not entered (no execute permission).
    ``Path.is_file`` raises ``PermissionError`` there on Python 3.13 — the
    reason ``config.is_experiment_dir`` uses ``os.path.isfile`` — and the
    editor let it escape: out of ``main()`` before any window, and out of
    **Open folder…**'s slot, which aborts the program."""
    import os
    import stat

    import pytest

    from pysurvanalysis.apps.config_editor import ConfigEditorWindow
    from tests.conftest import write_dlife_workbook

    folder = tmp_path / "R-1"
    write_dlife_workbook(folder / "data" / "R-1.xlsx")
    folder.chmod(stat.S_IRUSR | stat.S_IWUSR)            # rw-, no x
    try:
        if os.access(folder / "data", os.F_OK):
            pytest.skip("permissions are not enforced here (root?)")
        window = ConfigEditorWindow()
        window._confirm_discard = lambda: True
        try:
            assert not window.open_folder(folder)         # said, not raised
            assert not window.save_button.isEnabled()
            assert "cannot be read" in window.path_label.text()
        finally:
            window.close()
    finally:
        folder.chmod(stat.S_IRWXU)
# ---------------------------------------------------------------------------
# A config that is not text is said to be, whatever its encoding
# ---------------------------------------------------------------------------

def test_a_config_saved_as_utf16_is_named_as_an_encoding_problem(tmp_path):
    """Notepad's "Unicode" save is UTF-16. Its bytes decoded as Windows-1252
    — every NUL byte included — and the YAML parser then complained of
    "unacceptable character #x0000", where the manual promises the encoding
    message and its fix."""
    import pytest

    from pysurvanalysis.domain import config as cfgmod

    path = tmp_path / cfgmod.CONFIG_FILENAME
    path.write_bytes("experiment_type: standard_lifespan\n"
                     "about:\n  title: Café\n".encode("utf-16"))
    with pytest.raises(cfgmod.ConfigEncodingError, match="neither UTF-8 nor"):
        cfgmod.read_yaml(path)


# ---------------------------------------------------------------------------
# One name in every window title
# ---------------------------------------------------------------------------

def test_the_plot_editors_title_names_the_app(qapp, standalone):
    """The Lab App Standard's one name, in every window's title: the Plot
    Editor is a program of its own (pysurv-plots), and its title named only
    the experiment."""
    from pysurvanalysis import APP_NAME
    from pysurvanalysis.apps.plot_editor import PlotEditorWindow

    window = PlotEditorWindow(standalone)
    try:
        assert window.windowTitle().startswith(f"{APP_NAME} — Plot Editor — "
                                               f"{standalone.name}")
    finally:
        window.close()
