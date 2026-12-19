"""Fixes H: the time unit converts, a member's config opens in pySurv's config
editor, and the pointer says when pySurv is busy.

* ``global.time_unit`` is days, hours or minutes. A DLife workbook records
  age in hours (``AgeH``), and a run converts it into the chosen unit as the
  data loads, so every statistic and every axis is in that unit. A CSV's
  ages name no unit and are read as written.
* **Edit config…** in Member configs opens pysurv-config, whose About is
  what LabData files a recording by, never the desktop's text editor.
* A slow step on the window's thread shows the wait pointer, a background
  task the spinning arrow, and a dialog opened meanwhile the plain arrow.
"""

from __future__ import annotations

import pytest

from pysurvanalysis import data_loader, time_units
from pysurvanalysis.domain import Project, SurvivalExperiment, config as cfgmod
from pysurvanalysis.domain import focus as fm
from pysurvanalysis.experiment_types import STANDARD

from tests.conftest import make_experiment_dir, write_dlife_workbook

#: write_dlife_workbook's censuses: every 24 h, six of them.
LAST_HOURS = 144.0


def _workbook_member(directory, *, unit=None, label=None, minimal=False):
    write_dlife_workbook(directory / "data" / "run.xlsx")
    config = STANDARD.scaffold_config(minimal=minimal)
    if unit is not None or label is not None:
        config.setdefault("global", {})
        if unit is not None:
            config["global"]["time_unit"] = unit
        if label is not None:
            config["global"]["time_label"] = label
    cfgmod.save_config(directory, config)
    return directory


# ---------------------------------------------------------------------------
# the units
# ---------------------------------------------------------------------------

def test_the_three_units_and_their_hours():
    assert time_units.UNITS == ("days", "hours", "minutes")
    assert time_units.per_hour("days") == pytest.approx(1 / 24)
    assert time_units.per_hour("hours") == 1.0
    assert time_units.per_hour("minutes") == 60.0


@pytest.mark.parametrize("written, unit", [
    ("days", "days"), ("Days", "days"), ("day", "days"), (" Hour ", "hours"),
    ("minute", "minutes"), ("weeks", None), (3, None), (None, None)])
def test_a_unit_is_read_forgivingly(written, unit):
    assert time_units.canonical(written) == unit


def test_an_unknown_unit_is_refused_with_the_ones_allowed():
    with pytest.raises(ValueError, match="days, hours, minutes"):
        time_units.per_hour("weeks")


def test_validation_names_a_unit_pysurv_does_not_know():
    problems = STANDARD.validate_config({"global": {"time_unit": "weeks"}})
    assert any("days, hours, minutes" in p for p in problems)
    assert STANDARD.validate_config({"global": {"time_unit": "Hours"}}) == []


def test_the_type_defaults_to_days():
    assert STANDARD.resolve_time_unit({}) == "days"
    assert STANDARD.resolve_time_unit({"global": {"time_unit": "Minute"}}) == "minutes"


# ---------------------------------------------------------------------------
# the label follows the unit
# ---------------------------------------------------------------------------

def test_an_automatic_label_follows_the_unit():
    """A config scaffolded with ``Age (days)`` says hours once its unit is."""
    config = {"global": {"time_unit": "hours", "time_label": "Age (days)"}}
    assert STANDARD.resolve_time_label(config) == "Age (hours)"
    config = {"global": {"time_unit": "minutes"}}
    assert STANDARD.resolve_time_label(config) == "Age (minutes)"


def test_a_label_the_person_wrote_is_kept():
    config = {"global": {"time_unit": "hours", "time_label": "Adult age (h)"}}
    assert STANDARD.resolve_time_label(config) == "Adult age (h)"


# ---------------------------------------------------------------------------
# the loader converts a workbook, never a CSV
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("unit, last", [
    (None, LAST_HOURS), ("hours", LAST_HOURS), ("days", LAST_HOURS / 24),
    ("minutes", LAST_HOURS * 60)])
def test_a_workbook_s_hours_are_converted(tmp_path, unit, last):
    path = write_dlife_workbook(tmp_path / "run.xlsx")
    frame, _factors = data_loader.load_experiment(path, time_unit=unit)
    assert frame["time"].max() == pytest.approx(last)


def test_a_csv_is_read_as_written(tmp_path):
    directory = make_experiment_dir(tmp_path / "csv")
    path = directory / "data" / "cohort.csv"
    as_is, _ = data_loader.load_experiment(path, csv_format="long")
    in_days, _ = data_loader.load_experiment(path, csv_format="long", time_unit="days")
    assert list(in_days["time"]) == list(as_is["time"])


@pytest.mark.parametrize("unit, last", [
    ("days", LAST_HOURS / 24), ("hours", LAST_HOURS), ("minutes", LAST_HOURS * 60)])
def test_an_experiment_loads_in_its_unit(tmp_path, unit, last):
    experiment = SurvivalExperiment(_workbook_member(tmp_path / "m", unit=unit))
    frame, _ = experiment.load()
    assert frame["time"].max() == pytest.approx(last)


def test_a_member_inherits_the_project_s_unit(tmp_path):
    root = tmp_path / "P"
    Project.create(root, name="P", defaults={"global": {"time_unit": "minutes"}})
    _workbook_member(root / "m", minimal=True)
    member = Project(root).members()[0]
    assert member.type.resolve_time_unit(member.config) == "minutes"
    frame, _ = member.load()
    assert frame["time"].max() == pytest.approx(LAST_HOURS * 60)


def test_an_unknown_unit_refuses_the_load(tmp_path):
    experiment = SurvivalExperiment(_workbook_member(tmp_path / "m", unit="weeks"))
    with pytest.raises(ValueError, match="global.time_unit"):
        experiment.load()


# ---------------------------------------------------------------------------
# the statistics are in the unit, and a change of unit is Out of Date
# ---------------------------------------------------------------------------

def test_the_statistics_and_the_run_summary_are_in_the_unit(tmp_path):
    import json

    directory = _workbook_member(tmp_path / "m", unit="hours")
    in_hours = SurvivalExperiment(directory).run_analysis()
    cfgmod.save_config(directory, {**cfgmod.load_config(directory),
                                   "global": {"time_unit": "days"}})
    experiment = SurvivalExperiment(directory)
    focus = experiment.active()
    stale = experiment.focus_status(focus)
    assert stale.out_of_date
    assert any("in hours" in r and "days" in r for r in stale.out_of_date_reasons)

    in_days = experiment.run_analysis()
    assert in_days.time_unit == "days"
    hours = in_hours.median_surv.select_dtypes("number").to_numpy()
    days = in_days.median_surv.select_dtypes("number").to_numpy()
    finite = hours == hours                       # leave NaN (not reached) out
    assert days[finite] == pytest.approx(hours[finite] / 24)
    assert experiment.focus_status(focus).out_of_date is False
    summary = json.loads(experiment.outputs(focus).summary.read_text())
    assert summary["time_unit"] == "days"
    assert summary["time_max"] == pytest.approx(LAST_HOURS / 24)


def test_a_summary_from_before_the_unit_converted_kept_hours():
    focus = fm.Focus("F", factors={"Genotype": ["a", "b"]})
    payload = {"focus": {"definition": focus.analytic_definition()}}
    assert fm.out_of_date_reasons(focus, payload, None,
                                  current={"time_unit": "hours"}) == []
    reasons = fm.out_of_date_reasons(focus, payload, None,
                                     current={"time_unit": "days"})
    assert reasons == ["analysed with ages in hours, config now asks for days"]
    ## A CSV records no unit now either: nothing to compare.
    assert fm.out_of_date_reasons(focus, payload, None, current={}) == []


def test_a_csv_s_unit_is_no_reason_to_rerun(tmp_path):
    experiment = SurvivalExperiment(make_experiment_dir(tmp_path / "csv"))
    assert "time_unit" not in experiment.run_inputs()


def test_divergence_reads_days_and_Days_as_one_unit(tmp_path):
    root = tmp_path / "P"
    Project.create(root, name="P")
    _workbook_member(root / "a", unit="days")
    _workbook_member(root / "b", unit="Days")
    assert not [d for d in Project(root).divergences() if d.aspect == "time unit"]


# ---------------------------------------------------------------------------
# the Project design window
# ---------------------------------------------------------------------------

def test_the_unit_is_a_choice_of_three_and_the_label_follows_it(qapp, tmp_path):
    from PyQt6.QtWidgets import QComboBox, QLineEdit

    from pysurvanalysis.apps.project_dialogs import ProjectInfoDialog

    root = tmp_path / "P"
    Project.create(root, name="P")
    dialog = ProjectInfoDialog(None, start_dir=str(root))
    try:
        unit = dialog._global_widgets["time_unit"]
        label = dialog._global_widgets["time_label"]
        assert isinstance(unit, QComboBox) and isinstance(label, QLineEdit)
        assert [unit.itemText(i) for i in range(unit.count())] == \
            ["days", "hours", "minutes"]
        assert unit.currentText() == "days"
        assert label.text() == "Age (days)"
        unit.setCurrentIndex(unit.findText("minutes"))
        assert label.text() == "Age (minutes)"
        dialog.accept()
    finally:
        dialog.close()
    written = cfgmod.read_yaml(root / cfgmod.PROJECT_FILENAME)["defaults"]["global"]
    assert written["time_unit"] == "minutes"
    assert written["time_label"] == "Age (minutes)"


def test_a_label_the_person_wrote_survives_a_change_of_unit(qapp, tmp_path):
    from pysurvanalysis.apps.project_dialogs import ProjectInfoDialog

    root = tmp_path / "P"
    Project.create(root, name="P")
    dialog = ProjectInfoDialog(None, start_dir=str(root))
    try:
        dialog._global_widgets["time_label"].setText("Adult age")
        unit = dialog._global_widgets["time_unit"]
        unit.setCurrentIndex(unit.findText("hours"))
        assert dialog._global_widgets["time_label"].text() == "Adult age"
    finally:
        dialog.close()


def test_a_unit_on_disk_pysurv_does_not_know_is_shown_not_replaced(qapp, tmp_path):
    from pysurvanalysis.apps.project_dialogs import ProjectInfoDialog

    root = tmp_path / "P"
    Project.create(root, name="P", defaults={"global": {"time_unit": "weeks"}})
    dialog = ProjectInfoDialog(None, start_dir=str(root))
    try:
        unit = dialog._global_widgets["time_unit"]
        assert unit.currentData() == "weeks"
        assert "not one pySurv knows" in unit.currentText()
        assert dialog._read_global_form()["time_unit"] == "weeks"
    finally:
        dialog.close()


# ---------------------------------------------------------------------------
# Edit config… opens pySurv's config editor
# ---------------------------------------------------------------------------

@pytest.fixture
def configs_dialog(qapp, tmp_path):
    from pysurvanalysis.apps import project_dialogs

    root = tmp_path / "P"
    project = Project.create(root, name="P")
    _workbook_member(root / "m1", minimal=True)
    dialog = project_dialogs.MemberConfigsDialog(None, Project(root))
    dialog._table.selectRow([r.name for r in dialog._rows].index("m1"))
    yield dialog
    for window in dialog._about_windows:
        window.close()
    dialog.close()


def test_edit_config_opens_the_config_editor_not_a_text_editor(configs_dialog,
                                                               monkeypatch):
    from PyQt6.QtGui import QDesktopServices

    from pysurvanalysis.apps.config_editor import ConfigEditorWindow

    handed_over: list = []
    monkeypatch.setattr(QDesktopServices, "openUrl",
                        staticmethod(lambda url: handed_over.append(url) or True))
    window = configs_dialog._edit_selected()
    assert isinstance(window, ConfigEditorWindow)
    assert window.directory == configs_dialog._rows[0].directory
    assert window.tabs.tabText(0) == "About"
    assert handed_over == []
    assert "Edit About" in configs_dialog._btn_edit.toolTip()


def test_double_clicking_a_member_opens_the_config_editor(configs_dialog):
    from pysurvanalysis.apps.config_editor import ConfigEditorWindow

    configs_dialog._on_double_click(None)
    assert [type(w) for w in configs_dialog._about_windows] == [ConfigEditorWindow]


# ---------------------------------------------------------------------------
# the busy pointer
# ---------------------------------------------------------------------------

def _shape():
    from PyQt6.QtWidgets import QApplication

    cursor = QApplication.overrideCursor()
    return None if cursor is None else cursor.shape()


def test_a_busy_step_shows_the_wait_pointer_and_puts_it_back(qapp):
    from PyQt6.QtCore import Qt

    from pysurvanalysis.ui.busy import busy_cursor

    assert _shape() is None
    with busy_cursor():
        assert _shape() == Qt.CursorShape.WaitCursor
        with busy_cursor():
            assert _shape() == Qt.CursorShape.WaitCursor
        assert _shape() == Qt.CursorShape.WaitCursor
    assert _shape() is None


def test_the_pointer_is_put_back_when_the_step_fails(qapp):
    from pysurvanalysis.ui.busy import busy_cursor

    with pytest.raises(RuntimeError):
        with busy_cursor():
            raise RuntimeError("boom")
    assert _shape() is None


def test_the_pointer_outlives_the_application_it_was_made_under(qapp):
    """A test module that makes its own QApplication and lets it go takes the
    pointer's keeper with it: the next busy step must make a new one, not
    call into the deleted one."""
    from PyQt6 import sip
    from PyQt6.QtCore import Qt

    from pysurvanalysis.ui import busy as busy_module
    from pysurvanalysis.ui.busy import WorkingCursor, busy_cursor

    working = WorkingCursor()
    working.start()
    sip.delete(busy_module._pointer)          # as its application's end does
    working.stop()                            # nothing left to stop: no error
    assert not working.on
    while _shape() is not None:               # the dead keeper's override
        qapp.restoreOverrideCursor()
    with busy_cursor():
        assert _shape() == Qt.CursorShape.WaitCursor
    assert _shape() is None


def test_a_busy_slot_drops_the_arguments_it_does_not_take(qapp):
    """``clicked`` sends ``checked``; a handler that takes none must not get it."""
    from PyQt6.QtCore import Qt
    from PyQt6.QtWidgets import QPushButton

    from pysurvanalysis.ui.busy import busy

    seen: list = []

    class Window:
        @busy
        def plain(self):
            seen.append(("plain", _shape()))

        @busy
        def with_flag(self, new=False):
            seen.append(("with_flag", new))

    window = Window()
    for slot in (window.plain, window.with_flag):
        button = QPushButton()
        button.clicked.connect(slot)
        button.click()
    assert seen == [("plain", Qt.CursorShape.WaitCursor), ("with_flag", False)]
    assert _shape() is None


def test_a_dialog_opened_in_a_busy_step_gets_the_arrow(qapp):
    from PyQt6.QtCore import Qt
    from PyQt6.QtWidgets import QDialog

    from pysurvanalysis.ui.busy import busy_cursor

    with busy_cursor():
        dialog = QDialog()
        dialog.show()
        qapp.processEvents()
        assert _shape() == Qt.CursorShape.ArrowCursor
        dialog.hide()
        qapp.processEvents()
        assert _shape() == Qt.CursorShape.WaitCursor
        left_open = QDialog()
        left_open.show()
        qapp.processEvents()
    ## The step is over: nothing is left waiting over the open dialog.
    assert _shape() is None
    left_open.close()
    qapp.processEvents()
    assert _shape() is None


def test_a_background_task_spins_until_it_ends_whatever_is_above_it(qapp):
    from PyQt6.QtCore import Qt

    from pysurvanalysis.ui.busy import WorkingCursor, busy_cursor

    working = WorkingCursor()
    working.start()
    working.start()                              # once is once
    assert _shape() == Qt.CursorShape.BusyCursor
    with busy_cursor():
        assert _shape() == Qt.CursorShape.WaitCursor
        working.stop()                           # the task ends mid-step
        assert _shape() == Qt.CursorShape.WaitCursor
    assert _shape() is None
    working.stop()                               # and stopping twice is harmless
    assert _shape() is None


def test_the_hub_spins_while_a_task_runs(qapp, project):
    import threading

    from PyQt6.QtCore import Qt

    from pysurvanalysis.apps.hub import HubWindow

    hub = HubWindow(str(project.directory))
    release = threading.Event()
    try:
        hub._spawn("wait", lambda: release.wait(10))
        assert _shape() == Qt.CursorShape.BusyCursor
        release.set()
        hub._worker.wait(10_000)
        qapp.processEvents()
        assert _shape() is None
    finally:
        release.set()
        hub.close()


# ---------------------------------------------------------------------------
# a saved Publication Figure's label follows the unit
# ---------------------------------------------------------------------------

def test_a_saved_figure_s_automatic_label_follows_the_unit(tmp_path):
    from pysurvanalysis import pubfigures as pf

    experiment = SurvivalExperiment(_workbook_member(tmp_path / "m", unit="hours"))
    saved = {
        "km_curves": pf.PlotSpec(plot_id="km_curves", x_label="Age (days)"),
        "log_log": pf.PlotSpec(plot_id="log_log", x_label="log(Age (days))"),
        "hazard": pf.PlotSpec(plot_id="hazard", x_label="Adult age (d)"),
    }
    specs = pf.fill_default_specs(saved, experiment)
    assert specs["km_curves"].x_label == "Age (hours)"
    assert specs["log_log"].x_label == "log(Age (hours))"
    assert specs["hazard"].x_label == "Adult age (d)"        # the person's words
    assert saved["km_curves"].x_label == "Age (days)"        # a copy, not the saved one
