"""The faults the help check found in pySurv (the Lab Hub's APP_FAULTS_PLAN,
decisions 12 to 14). Each of 12 and 13 is proved by a test that failed before
its fix; 14 was never checked, and its test passed as it was written."""

from __future__ import annotations

import json

import pytest
from labkit.report import model as m

from pysurvanalysis import pubfigures as pf, report_builder as rb
from pysurvanalysis.domain import Project, SurvivalExperiment, config as cfgmod
from pysurvanalysis.domain.focus import Focus
from pysurvanalysis.experiment_types import get_type

from tests.conftest import make_experiment_dir, write_dlife_workbook
from tests.dam_fixtures import write_recording
from tests.test_worm import CENSUSES, PLATES, _member as _worm_member, write_worm_workbook


def _cover(result) -> dict:
    report = rb.build_experiment_report(result)
    return dict(next(b for b in report.blocks if isinstance(b, m.Cover)).metadata)


# ---------------------------------------------------------------------------
# 12. OtherDead worms are counted over the Focus's plates
# ---------------------------------------------------------------------------

def test_other_deaths_are_counted_only_over_the_focus_s_plates(tmp_path):
    member = _worm_member(tmp_path / "run1")
    experiment = SurvivalExperiment(member)
    experiment.save_focuses([
        *experiment.focuses(),
        Focus("N2", {"Genotype": ["N2"], "Color": ["Blue", "Red"]}),
    ])
    experiment = SurvivalExperiment(member)
    focus = next(f for f in experiment.focuses() if f.name == "N2")
    n2_plates = {p for p, (genotype, _colour) in PLATES.items() if genotype == "N2"}
    in_focus = sum(c[3] for c in CENSUSES if c[1] in n2_plates)
    everywhere = sum(c[3] for c in CENSUSES)
    assert in_focus != everywhere                  # the fixture tells them apart

    lines: list[str] = []
    result = experiment.run_analysis(focus, log=lines.append)
    assert any(f"{in_focus} OtherDead worm(s) counted as deaths" in line
               for line in lines), lines
    assert result.worm["other_dead"] == in_focus
    summary = json.loads(experiment.outputs(focus).summary.read_text())
    assert summary["worm"]["other_dead"] == in_focus
    assert _cover(result)["Other deaths"].startswith(f"{in_focus} OtherDead")


# ---------------------------------------------------------------------------
# 13a. A saved "Age (days)" follows the unit wherever a figure is drawn
# ---------------------------------------------------------------------------

def _hours_member(directory):
    write_dlife_workbook(directory / "data" / "run.xlsx")
    config = get_type("standard_lifespan").scaffold_config()
    config.setdefault("global", {})["time_unit"] = "hours"
    cfgmod.save_config(directory, config)
    return SurvivalExperiment(directory)


@pytest.fixture
def drawn_labels(monkeypatch):
    """The x label of every Spec ``build_ggplot`` is asked to draw."""
    labels: list[str] = []
    real = pf.build_ggplot

    def spy(frame, spec, style, *args, **kwargs):
        labels.append(spec.x_label)
        return real(frame, spec, style, *args, **kwargs)

    monkeypatch.setattr(pf, "build_ggplot", spy)
    return labels


def test_render_publication_figures_relabels_a_saved_age_in_days(tmp_path, drawn_labels):
    experiment = _hours_member(tmp_path / "m")
    experiment.run_analysis()
    pf.save_specs(experiment.directory, {
        "km_curves": pf.PlotSpec(plot_id="km_curves", x_label="Age (days)")})
    written = pf.render_all(experiment, fmt="svg")
    assert written
    assert drawn_labels == ["Age (hours)"]
    assert "Age (hours)" in written[0].read_text(encoding="utf-8")
    ## The file keeps what was saved: only the drawing follows the unit.
    assert pf.load_project_specs(experiment.directory).plots["km_curves"].x_label \
        == "Age (days)"


def test_the_report_s_curated_figure_relabels_a_saved_age_in_days(tmp_path, drawn_labels):
    experiment = _hours_member(tmp_path / "m")
    result = experiment.run_analysis()
    pf.save_specs(experiment.directory, {
        "km_curves": pf.PlotSpec(plot_id="km_curves", x_label="Age (days)")})
    report = rb.build_experiment_report(result)
    assert any("curated" in (b.title or "") for b in report.blocks
               if isinstance(b, m.Figure))
    assert drawn_labels == ["Age (hours)"]


# ---------------------------------------------------------------------------
# 13b. The cover's Censoring policy only where the setting does something
# ---------------------------------------------------------------------------

def test_the_cover_names_a_censoring_policy_for_a_workbook(tmp_path):
    result = _hours_member(tmp_path / "m").run_analysis()
    assert _cover(result)["Censoring policy"] == "unaccounted individuals censored"


def test_the_cover_names_no_censoring_policy_for_a_csv(tmp_path):
    experiment = SurvivalExperiment(make_experiment_dir(tmp_path / "csv"))
    assert "Censoring policy" not in _cover(experiment.run_analysis())


def test_the_cover_names_no_censoring_policy_for_a_dam_recording(tmp_path):
    directory = tmp_path / "dam"
    write_recording(directory / "data")
    config = get_type("starvation").scaffold_config()
    config["input"] = {"format": "dam"}
    cfgmod.save_config(directory, config)
    assert "Censoring policy" not in _cover(SurvivalExperiment(directory).run_analysis())


def test_the_cover_names_a_censoring_policy_for_a_worm_workbook(tmp_path):
    result = SurvivalExperiment(_worm_member(tmp_path / "w")).run_analysis()
    assert "Censoring policy" in _cover(result)


# ---------------------------------------------------------------------------
# 13c. The Data: row's ? follows the choice
# ---------------------------------------------------------------------------

def test_the_data_row_s_help_opens_the_worm_page_for_worm_workbooks(qapp, tmp_path):
    from pysurvanalysis.apps.project_dialogs import ProjectInfoDialog

    dialog = ProjectInfoDialog(None, start_dir=str(tmp_path / "p"))
    try:
        combo = dialog.data_combo
        combo.setCurrentIndex(combo.findData("worm"))
        assert dialog._data_help.topic == "worm-workbooks"
        assert dialog._data_help.toolTip() == "Help: Worm plate workbooks"
        combo.setCurrentIndex(combo.findData("dam"))
        assert dialog._data_help.topic == "dam-recordings"
        combo.setCurrentIndex(combo.findData(next(iter(cfgmod.DATA_SOURCES))))
        assert dialog._data_help.topic == "dam-recordings"
    finally:
        dialog.close()


def test_the_data_row_s_help_starts_on_the_worm_page_for_a_worm_project(qapp, tmp_path):
    from pysurvanalysis.apps.project_dialogs import ProjectInfoDialog

    project = Project.create(tmp_path / "p", name="P", data_source="worm")
    dialog = ProjectInfoDialog(None, start_dir=str(project.directory))
    try:
        assert dialog.data_combo.currentData() == "worm"
        assert dialog._data_help.topic == "worm-workbooks"
    finally:
        dialog.close()


# ---------------------------------------------------------------------------
# 14. Reference data file… takes a worm plate workbook
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("data_source", ["worm", "dlife"])
def test_reference_data_file_takes_a_worm_plate_workbook(tmp_path, data_source):
    book = write_worm_workbook(tmp_path / "elsewhere" / "plates.xlsx")
    project = Project.create(tmp_path / "p", name="P",
                             **({"data_source": "worm"} if data_source == "worm" else {}))
    member = project.reference_data_file(book)

    assert member.name == "plates"
    assert not (member.directory / "data" / "plates.xlsx").exists()   # nothing copied
    config = cfgmod.load_config(member.directory)
    assert config["data_file"] == "../../elsewhere/plates.xlsx"
    member = Project(project.directory).member("plates")
    assert member.validate() == []
    assert member.reads_worm_workbook()

    result = member.run_analysis()
    assert result.worm["other_dead"] == sum(c[3] for c in CENSUSES)
    summary = json.loads(member.outputs(result.focus).summary.read_text())
    assert summary["worm"]["day_0"] == "2026-11-30T12:00"
    assert _cover(result)["Data location"].startswith(
        "data_file: ../../elsewhere/plates.xlsx")
