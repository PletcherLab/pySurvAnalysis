"""Worm plate workbooks (ADR-0018): C. elegans plates censused by date, read
from the lab's template — About, Design and Data sheets."""

from __future__ import annotations

import datetime as dt
import json

import openpyxl
import pytest

from pysurvanalysis import data_loader, worm
from pysurvanalysis.domain import Project, SurvivalExperiment, config as cfgmod
from tests.conftest import write_dlife_workbook

START = dt.datetime(2026, 11, 30)

#: Plate → (Genotype, Color), as the lab's first workbook lays them out.
PLATES = {1: ("N2", "Blue"), 2: ("N2", "Red"), 3: ("TPH-1", "Blue"), 4: ("TPH-1", "Red")}

#: (days after the start, plate, dead, other dead, censored).
CENSUSES = [
    (0, 1, 0, 0, 0), (4, 1, 2, 1, 0), (8, 1, 5, 0, 1), (12, 1, 4, 0, 0),
    (0, 2, 0, 0, 0), (4, 2, 1, 0, 0), (8, 2, 6, 2, 0), (12, 2, 3, 0, 0),
    (0, 3, 0, 0, 0), (4, 3, 3, 0, 0), (8, 3, 4, 1, 0), (12, 3, 2, 0, 1),
    (0, 4, 0, 0, 0), (4, 4, 0, 0, 0), (8, 4, 2, 0, 0), (12, 4, 7, 1, 0),
]


def write_worm_workbook(path, *, start_date="11/30/2026", start_time="12:00pm",
                        plates=None, censuses=None, counts=None, times=True,
                        name="TPH-1 KO Trazodone Lifespan",
                        notes="50uM Trazodone, 10uM FuDR"):
    """A worm plate workbook in the lab's template. *counts* adds a Worms
    column to the Design sheet; *times* False leaves every census's Time
    blank."""
    plates = PLATES if plates is None else plates
    censuses = CENSUSES if censuses is None else censuses
    book = openpyxl.Workbook()
    about = book.active
    about.title = "About"
    for row in (("Experiment Name:", name), ("Notes:", notes),
                ("Start Date:", start_date), ("Start Time:", start_time)):
        about.append(row)
    design = book.create_sheet("Design")
    design.append(["Plate", *(["Worms"] if counts else []), "Genotype", "Color"])
    for plate, levels in plates.items():
        design.append([plate, *([counts.get(plate)] if counts else []), *levels])
    design.append([" "])                      # the template's stray blank rows
    data = book.create_sheet("Data")
    data.append(["Date", "Time", "Plate", "Dead", "OtherDead", "Censored"])
    for days, plate, dead, other, censored in censuses:
        data.append([START + dt.timedelta(days=days), "12:00pm" if times else None,
                     plate, dead, other, censored])
    path.parent.mkdir(parents=True, exist_ok=True)
    book.save(path)
    return path


def _member(directory, **kwargs):
    write_worm_workbook(directory / "data" / "lifespan.xlsx", **kwargs)
    cfgmod.save_config(directory, {"experiment_type": "standard_lifespan",
                                   "global": {"time_unit": "days"},
                                   "input": {"format": "worm"}})
    return directory


# ---------------------------------------------------------------------------
# Recognising a workbook, and reading dates and times
# ---------------------------------------------------------------------------

def test_a_worm_workbook_is_recognised_by_its_sheets_not_its_name(tmp_path):
    book = write_worm_workbook(tmp_path / "anything.xlsx")
    assert worm.is_workbook(book)
    dlife = write_dlife_workbook(tmp_path / "dlife.xlsx")
    assert not worm.is_workbook(dlife)
    assert not worm.is_workbook(tmp_path / "missing.xlsx")
    (tmp_path / "table.csv").write_text("Age,Event\n1,1\n")
    assert not worm.is_workbook(tmp_path / "table.csv")
    assert data_loader.validate_workbook(book) == []
    assert data_loader.validate_workbook(dlife) == []


@pytest.mark.parametrize("text, expected", [
    ("12:00pm", dt.time(12, 0)), ("12:00 PM", dt.time(12, 0)), ("12am", dt.time(0, 0)),
    ("9:30 a.m.", dt.time(9, 30)), ("13:45", dt.time(13, 45)), ("noon", dt.time(12, 0)),
    (0.5, dt.time(12, 0)), (dt.time(8, 15), dt.time(8, 15)),
    ("13:00pm", None), ("soon", None), (1.5, None),
])
def test_times_of_day_read_as_the_lab_writes_them(text, expected):
    assert worm.parse_time(text) == expected


@pytest.mark.parametrize("text, expected", [
    ("11/30/2026", dt.date(2026, 11, 30)), ("11/30/26", dt.date(2026, 11, 30)),
    ("2026-11-30", dt.date(2026, 11, 30)), (dt.datetime(2026, 11, 30), dt.date(2026, 11, 30)),
    ("11/302026", None), ("", None),
])
def test_dates_read_as_the_lab_writes_them(text, expected):
    assert worm.parse_date(text) == expected


# ---------------------------------------------------------------------------
# Day 0, and nothing guessed
# ---------------------------------------------------------------------------

def test_a_start_date_that_is_not_a_date_is_refused_with_the_fix(tmp_path):
    book = write_worm_workbook(tmp_path / "w.xlsx", start_date="11/302026")
    assert worm.is_workbook(book)
    assert worm.problems(book) == [
        "w.xlsx: the About sheet's Start Date, '11/302026', is not a date, so Day 0 "
        "is unknown: write it as m/d/yyyy, such as 11/30/2026."]
    with pytest.raises(worm.WormError, match="Start Date"):
        data_loader.load_experiment(book)


@pytest.mark.parametrize("kwargs, words", [
    ({"start_time": None}, "Start Time is blank, but the censuses have times (row 2)"),
    ({"times": False}, "row 2 of the Data sheet has no Time"),
    ({"censuses": [(-1, 1, 1, 0, 0)]}, "is before Day 0 (11/30/2026 12:00pm"),
    ({"censuses": [(4, 1, 2.5, 0, 0)]}, "Dead is '2.5', not a whole number of worms"),
    ({"censuses": [(4, 1, -1, 0, 0)]}, "Dead is '-1', not a whole number of worms"),
    ({"plates": {1: ("N2", "Blue"), "1": ("N2", "Red")}},
     "plate 1 is in the Design sheet twice (rows 2 and 3)"),
])
def test_what_cannot_be_read_is_refused_naming_the_row(tmp_path, kwargs, words):
    book = write_worm_workbook(tmp_path / "w.xlsx", **kwargs)
    found = worm.problems(book)
    assert len(found) == 1 and words in found[0], found


def test_with_no_times_anywhere_ages_are_whole_days(tmp_path):
    book = write_worm_workbook(tmp_path / "w.xlsx", start_time=None, times=False)
    assert worm.problems(book) == []
    frame, _ = data_loader.load_experiment(book, time_unit="days")
    assert sorted(frame["time"].unique()) == [4.0, 8.0, 12.0]


def test_ages_are_counted_from_day_0_in_the_configured_unit(tmp_path):
    book = write_worm_workbook(tmp_path / "w.xlsx", start_time="6:00am")
    days, _ = data_loader.load_experiment(book, time_unit="days")
    assert sorted(days["time"].unique()) == [4.25, 8.25, 12.25]
    hours, _ = data_loader.load_experiment(book, time_unit="hours")
    assert sorted(hours["time"].unique()) == [102.0, 198.0, 294.0]
    assert days.attrs["worm"]["day_0_text"] == "11/30/2026 6:00am"


# ---------------------------------------------------------------------------
# From counts to worms
# ---------------------------------------------------------------------------

def test_other_deaths_count_as_deaths_unless_censored(tmp_path):
    book = write_worm_workbook(tmp_path / "w.xlsx")
    frame, factors = data_loader.load_experiment(book, time_unit="days")
    assert factors == ["Genotype", "Color"]
    dead = sum(c[2] for c in CENSUSES)
    other = sum(c[3] for c in CENSUSES)
    censored = sum(c[4] for c in CENSUSES)
    assert len(frame) == dead + other + censored
    assert frame["event"].sum() == dead + other
    assert frame.attrs["worm"] == {"day_0": "2026-11-30T12:00",
                                   "day_0_text": "11/30/2026 12:00pm",
                                   "other_deaths": "death", "other_dead": other}
    plate_1 = frame[frame["chamber"] == 1]
    assert set(plate_1["treatment"]) == {"N2/Blue"}
    assert len(plate_1[(plate_1["time"] == 4.0) & (plate_1["event"] == 1)]) == 3

    censored_frame, _ = data_loader.load_experiment(book, time_unit="days",
                                                    other_deaths="censored")
    assert len(censored_frame) == len(frame)
    assert censored_frame["event"].sum() == dead
    assert censored_frame.attrs["worm"]["other_deaths"] == "censored"


def test_worms_scored_at_day_0_are_left_out_and_said(tmp_path):
    censuses = [(0, 1, 1, 0, 2), (4, 1, 3, 0, 0), (4, 2, 2, 0, 0)]
    book = write_worm_workbook(tmp_path / "w.xlsx", censuses=censuses)
    frame, _ = data_loader.load_experiment(book, time_unit="days")
    assert len(frame) == 5 and (frame["time"] > 0).all()
    assert any("scored at Day 0 itself, in plate 1 (3)" in w
               for w in frame.attrs["load_warnings"])


def test_a_starting_count_censors_the_worms_never_scored(tmp_path):
    counts = {1: 15, 2: 12, 3: None, 4: 5}
    book = write_worm_workbook(tmp_path / "w.xlsx", counts=counts)
    frame, factors = data_loader.load_experiment(book, time_unit="days")
    assert factors == ["Genotype", "Color"]               # Worms is not a factor
    per_plate = frame.groupby("chamber").size().to_dict()
    assert per_plate[1] == 15                              # 13 scored + 2 censored
    assert per_plate[2] == 12
    survivors = frame[(frame["chamber"] == 1) & (frame["event"] == 0)]
    assert sorted(survivors["time"]) == [8.0, 12.0, 12.0]
    warnings = " ".join(frame.attrs["load_warnings"])
    assert "Plate 3: its Worms is blank, so no survivors are assumed" in warnings
    assert "Plate 4: the Data sheet scores 10 worms but its Worms is 5" in warnings
    as_scored, _ = data_loader.load_experiment(book, time_unit="days",
                                               assume_censored=False)
    assert as_scored.groupby("chamber").size().to_dict()[1] == 13


def test_plates_without_a_design_row_or_a_census_are_said(tmp_path):
    plates = {1: ("N2", "Blue"), 2: ("N2", "Red"), 9: ("N2", "Red")}
    censuses = [(4, 1, 2, 0, 0), (4, 2, 1, 0, 0), (4, 5, 3, 0, 0)]
    book = write_worm_workbook(tmp_path / "w.xlsx", plates=plates, censuses=censuses)
    frame, _ = data_loader.load_experiment(book, excluded_chambers={"2"})
    assert set(frame["chamber"]) == {1}
    warnings = " ".join(frame.attrs["load_warnings"])
    assert "Plate 5: in the Data sheet (3 worms scored) but not in the Design" in warnings
    assert "Plate(s) 9: in the Design sheet but never censused" in warnings


def test_the_design_is_the_design_sheet_one_row_per_plate(tmp_path):
    from pysurvanalysis.domain import focus as focusmod

    book = write_worm_workbook(tmp_path / "w.xlsx")
    design = focusmod.discover_design(book)
    assert design.factors == ("Genotype", "Color")
    assert design.levels == {"Genotype": ("N2", "TPH-1"), "Color": ("Blue", "Red")}
    assert dict(design.chamber_cells)[3] == ("TPH-1", "Blue")


def test_a_config_written_around_one_says_worm(tmp_path):
    from pysurvanalysis.domain.upgrade import sniff_config

    config = sniff_config(write_worm_workbook(tmp_path / "w.xlsx"))
    assert config["input"] == {"format": "worm"}
    assert cfgmod.validate_config({"input": {"format": "worm",
                                             "other_deaths": "dropped"}}) == [
        "`input.other_deaths` must be death or censored (got 'dropped')."]


# ---------------------------------------------------------------------------
# An experiment, a run, and Out of Date
# ---------------------------------------------------------------------------

def test_an_experiment_runs_and_records_day_0_and_other_deaths(tmp_path):
    member = _member(tmp_path / "run1")
    experiment = SurvivalExperiment(member)
    assert experiment.validate() == []
    assert experiment.reads_worm_workbook()
    assert experiment.other_deaths() == "death"
    focus = experiment.focuses()[0]
    lines: list[str] = []
    experiment.run_analysis(focus, log=lines.append)
    assert any("Day 0: 11/30/2026 12:00pm" in line and "5 OtherDead worm(s) counted "
               "as deaths" in line for line in lines), lines
    summary = json.loads(next((member / "analysis").rglob("run_summary_*.json"))
                         .read_text())
    assert summary["worm"]["other_deaths"] == "death"
    assert summary["time_unit"] == "days"
    report = next((member / "analysis").rglob("report_*.md")).read_text()
    assert "Day 0" in report and "Other deaths" in report
    assert not experiment.focus_status(focus).out_of_date

    experiment.set_other_deaths("censored")
    assert cfgmod.load_config(member)["input"] == {"format": "worm",
                                                   "other_deaths": "censored"}
    status = SurvivalExperiment(member).focus_status(focus)
    assert status.out_of_date
    assert ("OtherDead worms were counted as deaths, config now has them censored "
            "at their census") in status.out_of_date_reasons


def test_an_experiment_with_a_bad_start_date_is_named_before_it_runs(tmp_path):
    member = _member(tmp_path / "run1", start_date="11/302026")
    problems = SurvivalExperiment(member).validate()
    assert len(problems) == 1 and "Start Date, '11/302026', is not a date" in problems[0]


def test_format_worm_refuses_a_dlife_workbook(tmp_path):
    member = tmp_path / "run1"
    write_dlife_workbook(member / "data" / "cohort.xlsx")
    cfgmod.save_config(member, {"experiment_type": "standard_lifespan",
                                "input": {"format": "worm"}})
    problems = SurvivalExperiment(member).validate()
    assert any("cohort.xlsx is not a worm plate workbook" in p for p in problems)


# ---------------------------------------------------------------------------
# A Project of worm experiments
# ---------------------------------------------------------------------------

def test_a_worm_project_writes_its_format_and_its_other_deaths(tmp_path):
    assert cfgmod.with_data_source({}, "worm") == {"input": {"format": "worm"}}
    assert cfgmod.data_source({"input": {"format": "worm"}}) == "worm"
    assert cfgmod.with_other_deaths({"input": {"format": "worm"}}, "censored") == {
        "input": {"format": "worm", "other_deaths": "censored"}}
    assert cfgmod.with_other_deaths(
        {"input": {"format": "worm", "other_deaths": "censored"}}, "death") == {
        "input": {"format": "worm"}}
    project = Project.create(tmp_path / "p", name="P", data_source="worm")
    assert project.data_source == "worm"
    member = project.add_member("run1")
    assert member.validate() == [
        "No worm plate workbook (.xlsx) in run1's data/ folder yet."]
    write_worm_workbook(member.directory / "data" / "lifespan.xlsx")
    assert Project(project.directory).validate() == []


def test_a_member_s_own_other_deaths_overrides_its_project_s(tmp_path):
    project = Project.create(tmp_path / "p", name="P", data_source="worm")
    project.config["defaults"] = cfgmod.with_other_deaths(project.defaults, "censored")
    project.save()
    project = Project(project.directory)
    member = project.add_member("run1")
    write_worm_workbook(member.directory / "data" / "lifespan.xlsx")
    member = Project(project.directory).members()[0]
    assert member.other_deaths() == "censored"
    member.set_other_deaths("death")
    assert cfgmod.load_config(member.directory)["input"]["other_deaths"] == "death"
    member.set_other_deaths("censored")                   # the Project's again
    assert "other_deaths" not in (cfgmod.load_config(member.directory).get("input") or {})


def _dialog(start_dir, **kwargs):
    from pysurvanalysis.apps.project_dialogs import ProjectInfoDialog

    return ProjectInfoDialog(None, start_dir=str(start_dir), **kwargs)


def test_the_dialog_asks_about_other_deaths_only_for_worm_data(qapp, tmp_path):
    dialog = _dialog(tmp_path / "new")
    try:
        assert dialog._data_form.isRowVisible(dialog._other_row) is False
        dialog.data_combo.setCurrentIndex(dialog.data_combo.findData("worm"))
        assert dialog._data_form.isRowVisible(dialog._other_row)
        assert [dialog.other_combo.itemText(i) for i in range(dialog.other_combo.count())] \
            == ["Count as deaths", "Censor them"]
        dialog.other_combo.setCurrentIndex(dialog.other_combo.findData("censored"))
        dialog.accept()
    finally:
        dialog.close()
    project = Project(tmp_path / "new")
    assert project.defaults["input"] == {"format": "worm", "other_deaths": "censored"}
    dialog = _dialog(tmp_path / "new")
    try:
        dialog._load_existing(tmp_path / "new")
        assert dialog.data_combo.currentData() == "worm"
        assert dialog.other_combo.currentData() == "censored"
    finally:
        dialog.close()


def test_initialize_infers_worm_from_the_members_data(qapp, tmp_path):
    root = tmp_path / "lab"
    write_worm_workbook(root / "Run1" / "data" / "lifespan.xlsx")
    dialog = _dialog(root, initialize_existing=True)
    try:
        assert dialog.data_combo.currentData() == "worm"
    finally:
        dialog.close()


# ---------------------------------------------------------------------------
# The windows
# ---------------------------------------------------------------------------

def test_the_about_editor_shows_plates_and_starts_a_worm_s_about(tmp_path):
    from pysurvanalysis.apps.config_editor import (
        ABOUT_DEFAULTS, about_defaults_for, describe_folder)

    member = _member(tmp_path / "run1", counts={1: 15, 2: 12, 3: 20, 4: 10})
    design = describe_folder(member, cfgmod.load_config(member))
    assert design.problem == ""
    assert design.factors == {"Genotype": ["N2", "TPH-1"], "Color": ["Blue", "Red"]}
    assert design.chambers[0] == {"Chamber": 1, "SampleSize": 15,
                                  "Genotype": "N2", "Color": "Blue"}
    assert design.worm_counts
    defaults = about_defaults_for(design)
    assert defaults.fields == {"organism": "Caenorhabditis elegans",
                               "title": "TPH-1 KO Trazodone Lifespan",
                               "notes": "50uM Trazodone, 10uM FuDR"}
    dlife = tmp_path / "fly"
    write_dlife_workbook(dlife / "data" / "cohort.xlsx")
    assert about_defaults_for(describe_folder(dlife, {})) is ABOUT_DEFAULTS


def test_a_worm_member_with_no_workbook_yet_is_told_so(tmp_path):
    from pysurvanalysis.apps.config_editor import describe_folder

    project = Project.create(tmp_path / "p", name="P", data_source="worm")
    member = project.add_member("run1")
    design = describe_folder(member.directory, cfgmod.load_config(member.directory))
    assert design.problem.startswith("No worm plate workbook (.xlsx) in the data/ folder")


def test_the_qc_panel_sets_other_deaths_for_a_worm_experiment(qapp, tmp_path):
    from pysurvanalysis.apps.hub import HubWindow

    project = Project.create(tmp_path / "p", name="P", data_source="worm")
    member = project.add_member("run1")
    write_worm_workbook(member.directory / "data" / "lifespan.xlsx")
    window = HubWindow(str(project.directory))
    try:
        window._members_table.selectRow(0)
        window._on_member_double_clicked(window._members_table.model().index(0, 0))
        assert window._experiment is not None
        assert not window._other_deaths_row.isHidden()
        assert window._other_deaths_combo.currentData() == "death"
        window._other_deaths_combo.setCurrentIndex(
            window._other_deaths_combo.findData("censored"))
        window._action_set_other_deaths()
        assert cfgmod.load_config(member.directory)["input"]["other_deaths"] == "censored"
        assert window._experiment.other_deaths() == "censored"
        assert "Worm plate workbook" in window._project_summary.text()
    finally:
        window.close()
