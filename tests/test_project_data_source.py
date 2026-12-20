"""A Project states what its members' data is: DLife workbooks or DAM monitor
files (ADR-0016, amended 2026-12-19). The choice is the Project Default
``input.format: dam``; DLife states nothing, as every Project before it."""

from __future__ import annotations

import pytest

from pysurvanalysis.domain import Project, SurvivalExperiment, config as cfgmod
from tests.conftest import make_experiment_dir, write_dlife_workbook
from tests.dam_fixtures import write_recording


# ---------------------------------------------------------------------------
# the defaults
# ---------------------------------------------------------------------------

def test_dam_is_input_format_dam_and_dlife_states_nothing():
    assert cfgmod.data_source({}) == "dlife"
    assert cfgmod.data_source({"input": {"format": "long"}}) == "dlife"
    assert cfgmod.data_source({"input": {"format": "dam"}}) == "dam"
    dam = cfgmod.with_data_source({"global": {"time_unit": "hours"}}, "dam")
    assert dam == {"global": {"time_unit": "hours"}, "input": {"format": "dam"}}
    assert cfgmod.with_data_source(dam, "dlife") == {"global": {"time_unit": "hours"}}


def test_dlife_leaves_a_table_s_input_and_anything_unreadable_as_it_was():
    table = {"input": {"format": "long", "time_col": "Days"}}
    assert cfgmod.with_data_source(table, "dlife") == table
    odd = {"input": "not a mapping"}
    assert cfgmod.with_data_source(odd, "dlife") == odd
    ## DAM keeps the other input settings, and gives them back on DLife.
    both = cfgmod.with_data_source({"input": {"format": "dam", "time_col": "Age"}},
                                   "dlife")
    assert both == {"input": {"time_col": "Age"}}
    with pytest.raises(ValueError, match="dlife or dam"):
        cfgmod.with_data_source({}, "excel")


# ---------------------------------------------------------------------------
# the Project and its members
# ---------------------------------------------------------------------------

def test_a_dam_project_s_members_read_dam_and_validate_their_data(tmp_path):
    root = tmp_path / "dam_project"
    project = Project.create(root, name="DAM", type_key="starvation",
                             data_source="dam")
    written = cfgmod.read_yaml(root / cfgmod.PROJECT_FILENAME)
    assert written["defaults"]["input"] == {"format": "dam"}
    assert project.data_source == "dam"

    waiting = project.add_member("run1")
    ## Minimal: the member inherits the Project's Data rather than freezing it.
    assert "input" not in cfgmod.load_config(waiting.directory)
    assert cfgmod.input_options(waiting.config)["format"] == "dam"
    ## No data yet: said as what is missing, the monitor files.
    assert Project(root).validate() == [
        "run1: No DAM monitor files (Monitor<N>.txt) in run1's data/ folder yet."]

    write_recording(waiting.directory / "data")
    assert Project(root).validate() == []

    workbook = project.add_member("run2")
    write_dlife_workbook(workbook.directory / "data" / "run2.xlsx")
    problems = Project(root).validate()
    assert any("run2 reads run2.xlsx, but the Project's data is DAM monitor files"
               in p for p in problems), problems
    assert not any(p.startswith("run1") for p in problems)


def test_a_project_made_without_the_choice_is_written_as_before(tmp_path):
    project = Project.create(tmp_path / "plain", name="Plain")
    assert "input" not in project.defaults
    assert project.data_source == "dlife"
    member = make_experiment_dir(tmp_path / "plain" / "rep_a", minimal=True)
    assert cfgmod.input_options(SurvivalExperiment(member).config)["format"] != "dam"


# ---------------------------------------------------------------------------
# the dialog
# ---------------------------------------------------------------------------

def _dialog(start_dir, **kwargs):
    from pysurvanalysis.apps.project_dialogs import ProjectInfoDialog

    return ProjectInfoDialog(None, start_dir=str(start_dir), **kwargs)


def _choose_data(dialog, key):
    dialog.data_combo.setCurrentIndex(dialog.data_combo.findData(key))


def test_the_dialog_offers_dlife_dam_and_worm_and_saves_dam(qapp, tmp_path):
    dialog = _dialog(tmp_path / "new")
    try:
        items = [dialog.data_combo.itemText(i) for i in range(dialog.data_combo.count())]
        assert items == ["DLife workbook", "DAM monitor files", "Worm plate workbook"]
        assert dialog.data_combo.currentData() == "dlife"
        _choose_data(dialog, "dam")
        dialog.accept()
    finally:
        dialog.close()
    assert Project(tmp_path / "new").data_source == "dam"


def test_editing_shows_dam_and_dlife_takes_it_away(qapp, tmp_path):
    Project.create(tmp_path / "p", name="P", data_source="dam")
    dialog = _dialog(tmp_path / "p")
    try:
        assert dialog.data_combo.currentData() == "dam"
        _choose_data(dialog, "dlife")
        dialog.accept()
    finally:
        dialog.close()
    assert "input" not in Project(tmp_path / "p").defaults


def test_saving_a_project_from_before_the_choice_leaves_its_defaults_alone(qapp, tmp_path):
    Project.create(tmp_path / "old", name="Old",
                   defaults={"input": {"format": "long", "time_col": "Days"}})
    before = Project(tmp_path / "old").defaults
    dialog = _dialog(tmp_path / "old")
    try:
        assert dialog.data_combo.currentData() == "dlife"
        dialog.accept()
    finally:
        dialog.close()
    assert Project(tmp_path / "old").defaults == before


def test_initializing_a_folder_of_dam_runs_proposes_dam(qapp, tmp_path):
    root = tmp_path / "study"
    write_recording(root / "run1" / "data")
    dialog = _dialog(root, initialize_existing=True)
    try:
        assert dialog.data_combo.currentData() == "dam"
    finally:
        dialog.close()
    lifespan = tmp_path / "lifespans"
    make_experiment_dir(lifespan / "rep_a")
    dialog = _dialog(lifespan, initialize_existing=True)
    try:
        assert dialog.data_combo.currentData() == "dlife"
    finally:
        dialog.close()


def test_a_mix_of_dam_and_dlife_runs_proposes_dlife(qapp, tmp_path):
    """Scott allows a mixed analysis, which is a DLife Project whose DAM
    members state their own format: one DAM run sorting first must not
    propose DAM, which would refuse every workbook member."""
    root = tmp_path / "mixed"
    write_recording(root / "R001" / "data")
    cfgmod.save_config(root / "R001", {"input": {"format": "dam"}})
    make_experiment_dir(root / "R002")
    dialog = _dialog(root, initialize_existing=True)
    try:
        assert dialog.data_combo.currentData() == "dlife"
    finally:
        dialog.close()


def test_members_naming_their_run_s_data_elsewhere_are_followed(qapp, tmp_path):
    """LabData's members hold only a config whose data_file: names the run's
    data/ folder in the store: what that folder is decides the guess."""
    store = tmp_path / "store"
    root = tmp_path / "analysis"
    for run in ("R001", "R002"):
        write_recording(store / run / "data")
        cfgmod.save_config(root / run, {"data_file": f"../../store/{run}/data",
                                        "input": {"format": "dam"}})
    dialog = _dialog(root, initialize_existing=True)
    try:
        assert dialog.data_combo.currentData() == "dam"
    finally:
        dialog.close()


# ---------------------------------------------------------------------------
# where it shows
# ---------------------------------------------------------------------------

def test_a_dam_member_with_no_files_yet_is_told_to_add_monitor_files(tmp_path):
    from pysurvanalysis.apps.config_editor import describe_folder

    project = Project.create(tmp_path / "p", name="P", data_source="dam")
    member = project.add_member("run1")
    design = describe_folder(member.directory, cfgmod.load_config(member.directory))
    assert "No DAM monitor files (Monitor<N>.txt)" in design.problem
    plain = Project.create(tmp_path / "q", name="Q").add_member("run1")
    design = describe_folder(plain.directory, cfgmod.load_config(plain.directory))
    assert design.problem.startswith("No DLife workbook")


def test_the_hub_names_a_dam_project_s_data(qapp, tmp_path):
    from pysurvanalysis.apps.hub import HubWindow

    Project.create(tmp_path / "p", name="P", data_source="dam")
    window = HubWindow(str(tmp_path / "p"))
    try:
        assert "DAM monitor files" in window._project_summary.text()
    finally:
        window.close()
    Project.create(tmp_path / "q", name="Q")
    window = HubWindow(str(tmp_path / "q"))
    try:
        assert "DAM" not in window._project_summary.text()
    finally:
        window.close()
