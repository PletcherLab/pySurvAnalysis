"""``made_with_<set>.json``: which pySurv made a set of results, beside them (the Lab
Hub's MADE-surv). A Focus's, written by a run, and the tests' across experiments."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import FACTORIAL, make_experiment_dir, write_dlife_workbook
from dam_fixtures import write_recording
from labkit.project import made_with as kit
from labkit.report import model as m

import pysurvanalysis
from pysurvanalysis import across_experiments as across
from pysurvanalysis import (
    cli, exclusions, made_with, pipeline, plot_registry, report_builder,
)
from pysurvanalysis.domain import Project, SurvivalExperiment
from pysurvanalysis.domain import config as cfgmod
from pysurvanalysis.domain import focus as fm
from pysurvanalysis.project_report import build_project_report

REPO = Path(__file__).resolve().parents[1]


def _read(path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _sha(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _tables_and_figures(root) -> dict:
    return {p.relative_to(root).as_posix(): p.read_bytes()
            for p in Path(root).rglob("*") if p.suffix in (".csv", ".png")}


def _without_made(stamp: dict) -> dict:
    return {key: value for key, value in stamp.items() if key != "made"}


@pytest.fixture(scope="module")
def workbook(tmp_path_factory):
    """A DLife workbook analysed by pySurv's own command, chamber 2 excluded; the group
    also names chamber 99, which the workbook does not hold."""
    directory = tmp_path_factory.mktemp("made") / "cohort_a"
    data = write_dlife_workbook(directory / "data" / "cohort_a.xlsx", chambers=8)
    exclusions.write_exclusions(directory, "qc", [2, 99])
    cfgmod.save_config(directory, {
        "experiment_type": "standard_lifespan", "input": {"format": "excel"},
        "exclusions": {"group": "qc"},
        "focuses": {"Both sexes": {"factors": {"Genotype": ["a", "b"]}}}})
    with pytest.MonkeyPatch.context() as patched:
        patched.setattr(sys, "argv", ["pysurv", "run", str(directory)])
        with pytest.raises(SystemExit) as stop:
            cli.main()
    assert stop.value.code == 0
    return SurvivalExperiment(directory), data


# ── a Focus's results ───────────────────────────────────────────────────────

def test_a_run_says_which_pysurv_made_it_and_from_which_file(workbook):
    experiment, data = workbook
    outs = experiment.outputs("Both sexes")
    assert outs.made_with == outs.root / "made_with_Both_sexes.json"
    stamp = _read(outs.made_with)
    commit = subprocess.run(["git", "-C", str(REPO), "rev-parse", "--short", "HEAD"],
                            capture_output=True, text=True).stdout.strip()
    assert stamp["what"] == "Focus Both sexes"
    assert (stamp["app"]["name"], stamp["app"]["package"]) == ("pySurv", "pysurvanalysis")
    assert stamp["app"]["version"] == pysurvanalysis.__version__
    assert stamp["app"]["commit"] == (commit or None)
    assert stamp["library"]["name"] == "pyLabKit"
    assert stamp["libraries"]["lifelines"]
    assert stamp["inputs"] == [{"file": "cohort_a.xlsx", "bytes": data.stat().st_size,
                                "sha256": _sha(data)}]
    ## What the exclusions really took out, as the report names it.
    assert stamp["left_out"] == ["Chamber 2"]


def test_its_settings_are_the_run_summary_s(workbook):
    experiment, _data = workbook
    outs = experiment.outputs("Both sexes")
    summary, settings = _read(outs.summary), _read(outs.made_with)["settings"]
    assert settings.pop("focus") == summary["focus"]["definition"]
    assert settings == {key: summary[key] for key in (
        "experiment_type", "assume_censored", "time_unit", "exclusion_group",
        "excluded_chambers", "omit", "min_n_per_chamber")}


def test_it_names_nobody_s_folder(workbook):
    experiment, _data = workbook
    text = experiment.outputs("Both sexes").made_with.read_text(encoding="utf-8")
    assert str(experiment.directory.parent.name) not in text
    assert "\\\\" not in text


def test_a_second_run_differs_only_in_when_it_was_made(workbook, tmp_path):
    experiment, _data = workbook
    shutil.copytree(experiment.directory, tmp_path / "cohort_a")
    again = SurvivalExperiment(tmp_path / "cohort_a")
    outs = again.outputs("Both sexes")
    stamp, files = _read(outs.made_with), _tables_and_figures(outs.root)
    again.run_analysis(focus="Both sexes")
    assert _without_made(_read(outs.made_with)) == _without_made(stamp)
    assert _tables_and_figures(outs.root) == files


def test_it_is_written_last(workbook):
    root = workbook[0].outputs("Both sexes").root
    written = max((p for p in root.rglob("*") if p.is_file()), key=lambda p: p.stat().st_mtime_ns)
    assert written.name == "made_with_Both_sexes.json"


def test_it_puts_nothing_out_of_date(workbook, tmp_path):
    experiment, _data = workbook
    shutil.copytree(experiment.directory, tmp_path / "cohort_a")
    again = SurvivalExperiment(tmp_path / "cohort_a")
    path = again.outputs("Both sexes").made_with
    path.write_text(path.read_text(encoding="utf-8").replace(
        pysurvanalysis.__version__, "0.0.1"), encoding="utf-8")
    assert [f.state for f in again.status().focuses] == ["analysed"]
    path.unlink()
    assert [f.state for f in again.status().focuses] == ["analysed"]


def test_it_follows_a_renamed_focus(workbook, tmp_path):
    experiment, _data = workbook
    shutil.copytree(experiment.directory, tmp_path / "cohort_a")
    again = SurvivalExperiment(tmp_path / "cohort_a")
    before = _read(again.outputs("Both sexes").made_with)
    again.rename_focus("Both sexes", "Everyone")
    root = again.outputs("Everyone").root
    assert [p.name for p in root.glob("made_with*")] == ["made_with_Everyone.json"]
    assert _read(root / "made_with_Everyone.json") == {**before, "what": "Focus Everyone"}


def test_a_dam_recording_names_its_design_and_each_monitor_it_was_read_from(tmp_path):
    folder = write_recording(tmp_path / "rec" / "data", n=1500, extra_monitors=(7,))
    cfgmod.save_config(tmp_path / "rec", {"experiment_type": "starvation",
                                          "input": {"format": "dam"}})
    experiment = SurvivalExperiment(tmp_path / "rec")
    experiment.run_analysis()
    stamp = _read(experiment.outputs(experiment.focuses()[0]).made_with)
    ## Monitor 7 holds no fly of the design: it is in the folder and was not used.
    assert {i["file"]: i["sha256"] for i in stamp["inputs"]} == {
        name: _sha(folder / name) for name in ("dam_design.csv", "Monitor2.txt", "Monitor16.txt")}
    assert stamp["settings"]["death_detection"] == {"window_hours": 6.0, "threshold": 3}
    assert stamp["settings"]["activity"]


def test_a_worm_workbook_s_setting_is_kept_and_its_count_is_not():
    settings = made_with.settings_of({"focus": {"definition": {"factors": {}}}, "n_total": 3,
                                      "worm": {"day_0": "2026-11-30", "other_deaths": "death",
                                               "other_dead": 4}})
    assert settings == {"focus": {"factors": {}}, "worm": {"other_deaths": "death"}}


# ── a stamp never stops an analysis ─────────────────────────────────────────

@pytest.fixture
def quick(tmp_path):
    """An experiment whose analysis is short: one factor, and no figure."""
    directory = make_experiment_dir(tmp_path / "lone")
    config = cfgmod.load_config(directory)
    config["focuses"] = {FACTORIAL: {"factors": {"Genotype": ["wt", "mut"]}}}
    config["omit"] = {"plots": list(plot_registry.known())}
    cfgmod.save_config(directory, config)
    return SurvivalExperiment(directory)


def test_without_git_the_version_is_still_said(quick, monkeypatch):
    monkeypatch.setattr(kit, "_clone", lambda _root: (None, None))
    result = quick.run_analysis()
    stamp = _read(result.outputs.made_with)
    assert stamp["app"]["version"] == pysurvanalysis.__version__
    assert stamp["app"]["commit"] is None and stamp["app"]["changed"] is None


def test_a_stamp_that_cannot_be_replaced_leaves_the_analysis_finished_and_said(quick):
    outs = quick.outputs(FACTORIAL)
    outs.made_with.mkdir(parents=True)  # a folder: no system can write a file over it
    logged: list[str] = []
    result = quick.run_analysis(log=logged.append)
    assert result.outputs.summary.is_file()
    assert any("made_with_Factorial.json" in line and "was not written" in line
               for line in logged)
    assert logged[-1].startswith("Analysis complete")


def test_a_stamp_that_cannot_be_worked_out_leaves_the_analysis_finished(
        quick, monkeypatch, capsys):
    def _broken(**_about):
        raise RuntimeError("no such library")

    monkeypatch.setattr(kit, "stamp", _broken)
    result = quick.run_analysis()
    assert result.outputs.report("lone", ".pdf").is_file()
    assert not result.outputs.made_with.exists()
    ## With no log given it is printed, as a PDF that fails is.
    assert "was not written: no such library" in capsys.readouterr().out


def test_a_run_that_stops_part_way_leaves_no_stamp_of_the_run_before(quick, monkeypatch):
    outs = quick.run_analysis().outputs
    assert outs.made_with.is_file()
    write = fm.write_table

    def _full(frame, path):
        if Path(path) == outs.data("summary"):
            raise OSError(28, "No space left on device", str(path))
        return write(frame, path)

    monkeypatch.setattr(fm, "write_table", _full)
    with pytest.raises(OSError):
        quick.run_analysis()
    assert not outs.made_with.exists()


def test_a_run_that_stops_before_it_writes_leaves_the_stamp(quick, monkeypatch):
    outs = quick.run_analysis().outputs
    before = outs.made_with.read_bytes()

    def _broken(*_args, **_options):
        raise ValueError("no survival curve")

    monkeypatch.setattr(pipeline.lifetable, "compute_lifetables", _broken)
    with pytest.raises(ValueError):
        quick.run_analysis()
    assert outs.made_with.read_bytes() == before


# ── the tests across a Project's experiments ────────────────────────────────

@pytest.fixture
def tested(project):
    """The Project's two experiments, tested together. Each keeps its data in a file of
    the same name, and rep_b leaves out a chamber."""
    for name, flies, group in (("rep_c", 20, {}), ("rep_d", 22, {"group": "qc"})):
        directory = project.directory / name
        write_dlife_workbook(directory / "data" / "cohort.xlsx", chambers=8, sample_size=flies)
        exclusions.write_exclusions(directory, "qc", [3, 99])
        cfgmod.save_config(directory, {
            "input": {"format": "excel"}, "exclusions": group,
            "focuses": {"Genotype": {"factors": {"Genotype": ["a", "b"]}}}})
    project = Project(project.directory)
    project.config = across.with_option(project.config, True)
    project.save()
    return Project(project.directory)


def test_the_tests_across_experiments_say_which_pysurv_made_them(tested):
    logged: list[str] = []
    record = across.run(tested, log=logged.append)
    path = across.Outputs.of(tested).made_with
    assert path == tested.directory / "analysis" / "made_with_across_experiments.json"
    assert logged[-1] == f"Wrote {path}"
    stamp = _read(path)
    assert stamp["what"] == "Across experiments"
    assert stamp["app"]["version"] == pysurvanalysis.__version__
    ## Every experiment in a test, once, its file told from the others' of that name.
    assert {i["file"]: i["sha256"] for i in stamp["inputs"]} == {
        f"{name}/cohort.{end}": _sha(tested.directory / name / "data" / f"cohort.{end}")
        for name, end in (("rep_a", "csv"), ("rep_b", "csv"), ("rep_c", "xlsx"),
                          ("rep_d", "xlsx"))}
    assert stamp["left_out"] == ["Chamber 3 (rep_d)"]

    entries = {e["focus"]: e for e in record["focuses"]}
    assert set(stamp["settings"]) == set(entries) == {FACTORIAL, "Genotype"}
    saved = {e["experiment"]: e["inputs"] for e in entries["Genotype"]["experiments"]}
    settings = stamp["settings"]["Genotype"]["rep_d"]
    assert settings["focus"] == saved["rep_d"]["focus"]["definition"]
    assert settings["exclusion_group"] == "qc"
    ## Results are the record's, and a file's digest is an input, not a setting.
    assert "data_sha256" not in settings and "p_value" not in path.read_text(encoding="utf-8")

    across.run(tested)
    assert _without_made(_read(path)) == _without_made(stamp)


def test_nothing_to_test_still_says_what_made_the_record(tmp_path):
    root = tmp_path / "one"
    Project.create(root, name="One", experiment_factor=True)
    make_experiment_dir(root / "rep_a", minimal=True)
    across.run(Project(root))
    stamp = _read(across.Outputs.of(Project(root)).made_with)
    assert stamp["inputs"] == [] and stamp["settings"] == {} and stamp["left_out"] == []


def test_the_tests_are_kept_when_their_stamp_cannot_be_written(tested):
    out = across.Outputs.of(tested)
    out.made_with.mkdir(parents=True)
    logged: list[str] = []
    across.run(tested, log=logged.append)
    assert out.record.is_file() and out.tests.is_file()
    assert "was not written" in logged[-1]


# ── the reports ─────────────────────────────────────────────────────────────

def test_the_reports_say_the_version_where_they_say_when(analysed_project):
    project, results = analysed_project
    version = kit.version_text(_read(results["rep_a"].outputs.made_with))
    assert version.startswith("pySurv " + pysurvanalysis.__version__.partition("+")[0])
    report = report_builder.build_experiment_report(results["rep_a"])
    cover = next(b for b in report.blocks if isinstance(b, m.Cover))
    rows = [label for label, _text in cover.metadata]
    assert dict(cover.metadata)["Made with"] == version
    assert rows.index("Made with") == rows.index("Generated") + 1
    cover = next(b for b in build_project_report(project).blocks if isinstance(b, m.Cover))
    assert dict(cover.metadata)["Report made with"] == version
