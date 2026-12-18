"""The Starvation Experiment Type (ADR-0015): a Standard Lifespan whose ages
are analysed in hours, and which calls itself a starvation assay."""

from __future__ import annotations

import pytest

from pysurvanalysis.domain import Project, SurvivalExperiment, config as cfgmod
from pysurvanalysis.experiment_types import (
    STANDARD,
    STARVATION,
    StandardLifespanType,
    StarvationType,
    available_types,
    get_type,
)

from tests.conftest import write_dlife_workbook

#: write_dlife_workbook's censuses: every 24 h, six of them.
LAST_HOURS = 144.0


def _member(directory, *, type_key="starvation", minimal=False, global_=None):
    write_dlife_workbook(directory / "data" / "run.xlsx")
    config = get_type(type_key).scaffold_config(minimal=minimal)
    if global_:
        config.setdefault("global", {}).update(global_)
    cfgmod.save_config(directory, config)
    return directory


# ---------------------------------------------------------------------------
# the type
# ---------------------------------------------------------------------------

def test_starvation_is_a_registered_type_and_standard_stays_first():
    assert get_type("starvation") is STARVATION
    assert get_type("Starvation") is STARVATION
    assert isinstance(STARVATION, StarvationType)
    assert [t.key for t in available_types()] == ["standard_lifespan", "starvation"]
    assert get_type(None) is STANDARD                # no key: a Standard Lifespan


def test_it_defaults_to_hours():
    assert STARVATION.default_global["time_unit"] == "hours"
    assert STARVATION.resolve_time_unit({}) == "hours"
    assert STARVATION.resolve_time_label({}) == "Age (hours)"
    assert STARVATION.scaffold_config()["global"]["time_label"] == "Age (hours)"
    assert STANDARD.resolve_time_unit({}) == "days"   # untouched


def test_everything_else_is_standard_lifespan_s():
    assert isinstance(STARVATION, StandardLifespanType)
    assert STARVATION.plot_set == STANDARD.plot_set
    assert STARVATION.analysis_set == STANDARD.analysis_set
    assert STARVATION.action_keys == STANDARD.action_keys
    assert STARVATION.report_sections() == STANDARD.report_sections()
    assert STARVATION.headline_plot_id == STANDARD.headline_plot_id
    rest = {k: v for k, v in STARVATION.default_global.items()
            if k not in ("time_unit", "time_label")}
    assert rest == {k: v for k, v in STANDARD.default_global.items()
                    if k not in ("time_unit", "time_label")}
    assert STARVATION.validate_config({"global": {"min_n_per_chamber": -1}})


def test_it_calls_itself_a_starvation_assay():
    assert "starvation" in STARVATION.report_intro().lower()
    assert "lifespan" not in STARVATION.report_intro().lower()
    assert "starvation" in STARVATION.ai_summary_prompt().lower()


def test_an_unknown_type_names_both():
    with pytest.raises(ValueError, match="standard_lifespan, starvation"):
        get_type("starved")


# ---------------------------------------------------------------------------
# an experiment
# ---------------------------------------------------------------------------

def test_a_starvation_experiment_is_analysed_in_hours(tmp_path):
    experiment = SurvivalExperiment(_member(tmp_path / "s"))
    assert experiment.type is STARVATION
    frame, _ = experiment.load()
    assert frame["time"].max() == pytest.approx(LAST_HOURS)
    result = experiment.run_analysis()
    assert result.time_unit == "hours"
    report = experiment.outputs(experiment.active()).root
    text = "\n".join(p.read_text(encoding="utf-8") for p in report.glob("*.md"))
    assert "starvation cohort" in text


def test_its_unit_can_still_be_chosen(tmp_path):
    experiment = SurvivalExperiment(
        _member(tmp_path / "s", global_={"time_unit": "minutes",
                                         "time_label": "Age (hours)"}))
    frame, _ = experiment.load()
    assert frame["time"].max() == pytest.approx(LAST_HOURS * 60)
    assert experiment.type.resolve_time_label(experiment.config) == "Age (minutes)"


def test_a_starvation_project_s_members_inherit_hours(tmp_path):
    root = tmp_path / "P"
    Project.create(root, name="P", type_key="starvation")
    assert cfgmod.read_yaml(root / cfgmod.PROJECT_FILENAME)["defaults"]["global"][
        "time_unit"] == "hours"
    project = Project(root)
    project.add_member("m")
    write_dlife_workbook(root / "m" / "data" / "run.xlsx")
    member = Project(root).members()[0]
    assert cfgmod.load_config(root / "m")["experiment_type"] == "starvation"
    assert member.type is STARVATION
    frame, _ = member.load()
    assert frame["time"].max() == pytest.approx(LAST_HOURS)


def test_a_starvation_member_cannot_join_a_lifespan_project(tmp_path):
    root = tmp_path / "P"
    Project.create(root, name="P")                      # Standard Lifespan
    _member(root / "s")
    problems = Project(root).validate()
    assert any("Starvation" in str(p) and "Standard Lifespan" in str(p)
               for p in problems)


# ---------------------------------------------------------------------------
# the Project design window
# ---------------------------------------------------------------------------

def _dialog(start_dir, **kwargs):
    from pysurvanalysis.apps.project_dialogs import ProjectInfoDialog

    return ProjectInfoDialog(None, start_dir=str(start_dir), **kwargs)


def _choose(dialog, key):
    dialog.type_combo.setCurrentIndex(dialog.type_combo.findData(key))


def test_the_list_offers_both_with_standard_first(qapp, tmp_path):
    dialog = _dialog(tmp_path / "new")
    try:
        items = [dialog.type_combo.itemData(i) for i in range(dialog.type_combo.count())]
        assert items == ["standard_lifespan", "starvation"]
        assert dialog.type_combo.currentData() == "standard_lifespan"
    finally:
        dialog.close()


def test_choosing_starvation_brings_its_hours(qapp, tmp_path):
    dialog = _dialog(tmp_path / "new")
    try:
        _choose(dialog, "starvation")
        assert dialog._global_widgets["time_unit"].currentText() == "hours"
        assert dialog._global_widgets["time_label"].text() == "Age (hours)"
        dialog.accept()
    finally:
        dialog.close()
    defaults = cfgmod.read_yaml(tmp_path / "new" / cfgmod.PROJECT_FILENAME)["defaults"]
    assert defaults["experiment_type"] == "starvation"
    assert defaults["global"]["time_unit"] == "hours"


def test_a_unit_chosen_by_hand_survives_a_change_of_type(qapp, tmp_path):
    dialog = _dialog(tmp_path / "new")
    try:
        unit = dialog._global_widgets["time_unit"]
        unit.setCurrentIndex(unit.findText("minutes"))
        _choose(dialog, "starvation")
        assert dialog._global_widgets["time_unit"].currentText() == "minutes"
        assert dialog._global_widgets["time_label"].text() == "Age (minutes)"
        _choose(dialog, "standard_lifespan")
        assert dialog._global_widgets["time_unit"].currentText() == "minutes"
    finally:
        dialog.close()


def test_back_to_standard_lifespan_brings_back_days(qapp, tmp_path):
    dialog = _dialog(tmp_path / "new")
    try:
        _choose(dialog, "starvation")
        _choose(dialog, "standard_lifespan")
        assert dialog._global_widgets["time_unit"].currentText() == "days"
        assert dialog._global_widgets["time_label"].text() == "Age (days)"
    finally:
        dialog.close()


def test_initializing_a_starvation_folder_offers_hours(qapp, tmp_path):
    root = tmp_path / "study"
    _member(root / "rep1")
    dialog = _dialog(root, initialize_existing=True)
    try:
        assert dialog.type_combo.currentData() == "starvation"
        assert dialog._global_widgets["time_unit"].currentText() == "hours"
        assert dialog._global_widgets["time_label"].text() == "Age (hours)"
    finally:
        dialog.close()


def test_an_existing_starvation_project_opens_as_it_is(qapp, tmp_path):
    root = tmp_path / "P"
    Project.create(root, name="P", type_key="starvation",
                   defaults={"global": {"time_unit": "days"}})
    dialog = _dialog(root)
    try:
        assert dialog.type_combo.currentData() == "starvation"
        assert dialog._global_widgets["time_unit"].currentText() == "days"
    finally:
        dialog.close()
