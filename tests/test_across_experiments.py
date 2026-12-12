"""The Experiment as a factor, pySurv's way (ADR-0001 as amended 2026-12-11):
no curve pooled, one optional test across experiments — the option in
project.yaml, the stratified tests, the step and its files, the Project
Report's section, Project design…'s tick box and the Hub's button."""

from __future__ import annotations

import json
import os
import shutil

import numpy as np
import pandas as pd
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pysurvanalysis import across_experiments as across  # noqa: E402
from pysurvanalysis import statistics as st  # noqa: E402
from pysurvanalysis.domain import Project, config as cfgmod  # noqa: E402
from pysurvanalysis.script_editor import project_actions  # noqa: E402

from conftest import make_experiment_dir, write_cohort  # noqa: E402

REVERSED = {"Genotype": ["mut", "wt"], "Treatment": ["ctrl", "drug"]}


def _turn_on(project) -> Project:
    project.config = across.with_option(project.config, True)
    project.save()
    return Project(project.directory)


def _cohort(seed=0, shift=0.0, effect=(40.0, 50.0), n=40, strata=("E1", "E2")):
    rng = np.random.default_rng(seed)
    rows = []
    for k, stratum in enumerate(strata):
        for treatment, scale in zip(("A", "B"), effect):
            times = np.round(rng.gamma(6.0, (scale + shift * k) / 6.0, n))
            for i, t in enumerate(times):
                rows.append({"time": float(t), "event": 0 if i % 10 == 0 else 1,
                             "treatment": treatment, "experiment": stratum})
    return pd.DataFrame(rows)


# ── the statistics ──────────────────────────────────────────────────────────

def test_one_stratum_is_the_ordinary_log_rank():
    one = _cohort(strata=("E1",))
    ordinary = st.logrank_multi(one.assign(
        treatment=pd.Categorical(one["treatment"], ["A", "B"])))
    stratified = st.stratified_logrank(one, order=["A", "B"])
    assert stratified["statistic"] == pytest.approx(ordinary["chi2"], abs=1e-3)
    assert stratified["df"] == ordinary["df"] == 1


def test_a_stratum_s_own_baseline_does_not_move_the_test():
    """Each experiment keeps its own baseline: an experiment whose flies all
    lived twice as long compares its treatments exactly as before."""
    data = _cohort(seed=4)
    slower = data.copy()
    later = slower["experiment"] == "E2"
    slower.loc[later, "time"] = slower.loc[later, "time"] * 2
    assert st.stratified_logrank(slower)["statistic"] == pytest.approx(
        st.stratified_logrank(data)["statistic"])
    assert st.stratified_cox(slower, "A")["statistic"] == pytest.approx(
        st.stratified_cox(data, "A")["statistic"], abs=1e-3)


def test_the_evidence_of_identical_experiments_adds_up():
    one = _cohort(seed=5, strata=("E1",))
    two = pd.concat([one, one.assign(experiment="E2")], ignore_index=True)
    assert st.stratified_logrank(two)["statistic"] == pytest.approx(
        2 * st.stratified_logrank(one)["statistic"], rel=1e-3)


def test_the_cox_model_gives_one_hazard_ratio_per_treatment():
    cox = st.stratified_cox(_cohort(seed=6), "A", ["A", "B"])
    assert cox["error"] == "" and cox["df"] == 1
    (ratio,) = cox["hazard_ratios"]
    assert ratio["treatment"] == "B" and ratio["reference"] == "A"
    ## B lives longer (scale 50 against 40): it dies at the lower rate.
    assert ratio["hazard_ratio"] < 1
    assert ratio["hr_ci_lo"] < ratio["hazard_ratio"] < ratio["hr_ci_hi"]


def test_a_reversed_effect_is_caught_by_the_treatment_by_experiment_test():
    agree = _cohort(seed=7)
    cox = st.stratified_cox(agree, "A")
    assert st.treatment_by_stratum(agree, cox)["p_value"] > 0.05
    disagree = agree.copy()
    second = disagree["experiment"] == "E2"
    disagree.loc[second, "treatment"] = disagree.loc[second, "treatment"].map(
        {"A": "B", "B": "A"})
    cox = st.stratified_cox(disagree, "A")
    interaction = st.treatment_by_stratum(disagree, cox)
    assert interaction["df"] == 1
    assert interaction["p_value"] < 0.05


def test_no_shared_comparison_means_no_interaction_test():
    data = pd.concat([_cohort(seed=8, strata=("E1",)),
                      _cohort(seed=9, strata=("E2",)).query("treatment == 'A'")],
                     ignore_index=True)
    cox = st.stratified_cox(data, "A")
    interaction = st.treatment_by_stratum(data, cox)
    assert interaction["p_value"] is None
    assert "cannot be tested" in interaction["error"]


# ── the option ──────────────────────────────────────────────────────────────

def test_the_option_is_off_and_absent_by_default(project):
    assert project.experiment_factor is False
    assert across.OPTION not in project.config
    assert across.OPTION not in cfgmod.read_yaml(project.config_path)


def test_create_writes_it_at_the_top_after_the_question(tmp_path):
    project = Project.create(tmp_path / "p", name="P", question="Q?",
                             experiment_factor=True)
    keys = list(cfgmod.read_yaml(project.config_path))
    assert keys[:3] == ["name", "question", "experiment_factor"]
    assert project.experiment_factor is True
    assert project.validate() == []


def test_with_option_leaves_a_file_that_never_had_it_alone():
    config = {"name": "P", "question": "Q", "defaults": {}}
    assert across.with_option(config, False) == config
    on = across.with_option(config, True)
    assert list(on) == ["name", "question", "experiment_factor", "defaults"]
    assert across.with_option(on, False)["experiment_factor"] is False


def test_a_value_that_is_neither_true_nor_false_is_a_validation_problem(project):
    project.config["experiment_factor"] = "maybe"
    project.save()
    reloaded = Project(project.directory)
    assert reloaded.experiment_factor is False
    problems = reloaded.validate()
    assert any("experiment_factor must be true or false" in p for p in problems)
    with pytest.raises(RuntimeError, match="experiment_factor must be true or false"):
        project_actions.run_script(reloaded, [{"action": across.ACTION}],
                                   log=lambda _m: None)


def test_no_member_inherits_it_and_none_goes_out_of_date(analysed_project, tmp_path):
    """Turning it on asks for nothing to be analysed again (decision 13)."""
    source, _results = analysed_project
    copy = tmp_path / "copy"
    shutil.copytree(source.directory, copy)
    before = Project(copy)
    states = {m.name: [f.state for f in m.status().focuses] for m in before.members()}
    assert all(s == ["analysed"] for s in states.values()), states

    after = _turn_on(before)
    assert after.experiment_factor is True
    for member in after.members():
        assert across.OPTION not in member.config
        assert [f.state for f in member.status().focuses] == states[member.name]


# ── the step ────────────────────────────────────────────────────────────────

def _member_files(project):
    return {p: p.stat().st_mtime_ns for m in project.member_dirs()
            for p in m.rglob("*") if p.is_file()}


def test_off_it_runs_nothing_and_writes_nothing(project):
    logged: list[str] = []
    assert across.run(project, log=logged.append) is None
    assert not (project.directory / "analysis").exists()
    assert any("off for this Project" in line for line in logged)


def test_on_it_tests_the_shared_focus_and_writes_three_files(project):
    project = _turn_on(project)
    members_before = _member_files(project)
    record = across.run(project, log=lambda _m: None)

    (entry,) = record["focuses"]
    assert entry["focus"] == "Factorial" and entry["tested"]
    assert [e["experiment"] for e in entry["experiments"]] == ["rep_a", "rep_b"]
    ## The first experiment's Reference Levels, its level order for every one.
    assert entry["reference"] == "wt/ctrl"
    assert entry["treatments"] == ["wt/ctrl", "wt/drug", "mut/ctrl", "mut/drug"]
    assert entry["experiments"][1]["treatments"] == entry["treatments"]
    assert entry["logrank"]["df"] == 3 and entry["cox"]["df"] == 3
    assert entry["n"] == 200

    out = across.Outputs.of(project)
    assert out.folder == project.analysis_dir
    saved = json.loads(out.record.read_text(encoding="utf-8"))
    assert saved["experiment_factor"] is True
    ## UTF-8 with a Byte Order Mark, so Excel reads χ² (2026-12-12).
    assert out.tests.read_bytes().startswith(b"\xef\xbb\xbf")
    tests = pd.read_csv(out.tests)
    assert list(tests.columns) == list(across.TEST_COLUMNS)
    assert list(tests["test"]) == [across.LOGRANK, across.COX, across.INTERACTION]
    ratios = pd.read_csv(out.hazard_ratios)
    assert list(ratios.columns) == list(across.HAZARD_RATIO_COLUMNS)
    assert list(ratios["treatment"]) == ["wt/drug", "mut/ctrl", "mut/drug"]
    assert set(ratios["reference"]) == {"wt/ctrl"}

    ## Nothing is written into a member, and the Project's analysis/ is no member.
    assert _member_files(project) == members_before
    assert [m.name for m in Project(project.directory).members()] == ["rep_a", "rep_b"]
    assert "analysis" not in Project(project.directory).unconfigured_dirs()


def test_experiments_that_disagree_get_the_warning(project):
    """rep_b lists its genotypes the other way round, and the fixture's
    effect follows the order: the genotype's effect is reversed."""
    record = across.run(_turn_on(project), log=lambda _m: None)
    entry = record["focuses"][0]
    assert entry["interaction"]["p_value"] < 0.05
    assert entry["warning"].startswith("The treatment's effect differs between experiments")
    assert "pooled" not in entry["warning"]
    note = pd.read_csv(across.Outputs.of(project).tests).set_index("test").loc[
        across.INTERACTION, "note"]
    assert note == entry["warning"]


def test_experiments_that_agree_get_no_warning(tmp_path):
    root = tmp_path / "agree"
    Project.create(root, name="Agree", experiment_factor=True)
    make_experiment_dir(root / "rep_a", seed=1, minimal=True)
    make_experiment_dir(root / "rep_b", seed=2, minimal=True)
    entry = across.run(Project(root), log=lambda _m: None)["focuses"][0]
    assert entry["logrank"]["p_value"] < 0.001
    assert entry["interaction"]["p_value"] > 0.05
    assert entry["warning"] == ""


def test_one_experiment_says_so_and_tests_nothing(tmp_path):
    root = tmp_path / "one"
    Project.create(root, name="One", experiment_factor=True)
    make_experiment_dir(root / "rep_a", minimal=True)
    logged: list[str] = []
    record = across.run(Project(root), log=logged.append)
    assert record["why_not"] == "the Project holds one experiment"
    assert record["focuses"] == []
    out = across.Outputs.of(Project(root))
    assert out.record.is_file()
    assert not out.tests.exists() and not out.hazard_ratios.exists()
    assert any("nothing tested" in line for line in logged)


def test_experiments_sharing_no_focus_say_so(tmp_path):
    root = tmp_path / "apart"
    Project.create(root, name="Apart", experiment_factor=True)
    make_experiment_dir(root / "rep_a", minimal=True, focus="Males")
    make_experiment_dir(root / "rep_b", minimal=True, focus="Females")
    record = across.run(Project(root), log=lambda _m: None)
    assert record["why_not"].startswith("the experiments share no Focus of one design")
    assert not across.Outputs.of(Project(root)).tests.exists()


def test_an_experiment_declaring_the_focus_with_other_factors_is_left_out(tmp_path):
    root = tmp_path / "differ"
    Project.create(root, name="Differ", experiment_factor=True)
    make_experiment_dir(root / "rep_a", minimal=True)
    make_experiment_dir(root / "rep_b", minimal=True,
                        factors={"Sex": ["F", "M"], "Treatment": ["ctrl", "drug"]})
    make_experiment_dir(root / "rep_c", minimal=True, seed=3)
    record = across.run(Project(root), log=lambda _m: None)
    (entry,) = record["focuses"]
    assert entry["tested"]
    assert [e["experiment"] for e in entry["experiments"]] == ["rep_a", "rep_c"]
    assert [e["experiment"] for e in entry["left_out"]] == ["rep_b"]
    assert "other factors (Sex × Treatment" in entry["left_out"][0]["reason"]
    assert across.out_of_date_reasons(Project(root), record) == []

    make_experiment_dir(root / "rep_b", minimal=True, seed=4)   # now shares it
    assert across.out_of_date_reasons(Project(root), record) == [
        "Factorial: rep_b now declares it with the shared factors and was not in the test"]


def test_two_experiments_with_two_designs_share_nothing(tmp_path):
    root = tmp_path / "two"
    Project.create(root, name="Two", experiment_factor=True)
    make_experiment_dir(root / "rep_a", minimal=True)
    make_experiment_dir(root / "rep_b", minimal=True,
                        factors={"Sex": ["F", "M"], "Treatment": ["ctrl", "drug"]})
    shared, notes = across.shared_focuses(Project(root))
    assert not shared
    assert "different factors" in notes[0]["why_not"]


def test_experiments_that_hold_no_treatment_in_common_cannot_be_compared(tmp_path):
    """pyLabKit's why_not: the experiment cannot be told apart from the
    treatment, so the step says so instead of running."""
    root = tmp_path / "disjoint"
    Project.create(root, name="Disjoint", experiment_factor=True)
    make_experiment_dir(root / "rep_a", minimal=True)
    make_experiment_dir(root / "rep_b", minimal=True,
                        factors={"Genotype": ["x", "y"], "Treatment": ["a", "b"]})
    record = across.run(Project(root), log=lambda _m: None)
    (entry,) = record["focuses"]
    assert entry["shared"] and not entry["tested"]
    assert "cannot be told apart from the treatment" in entry["why_not"]
    tests = pd.read_csv(across.Outputs.of(Project(root)).tests)
    assert list(tests["test"]) == [across.NOT_TESTED]
    assert not across.Outputs.of(Project(root)).hazard_ratios.exists()


def test_a_blocked_focus_leaves_its_experiment_out(project):
    member = project.directory / "rep_b"
    config = cfgmod.load_config(member)
    config["focuses"]["Factorial"]["factors"]["Genotype"] = ["wt", "mutant"]
    cfgmod.save_config(member, config)
    record = across.run(_turn_on(project), log=lambda _m: None)
    (entry,) = record["focuses"]
    assert [e["experiment"] for e in entry["left_out"]] == ["rep_b"]
    assert "blocked" in entry["left_out"][0]["reason"]
    assert not entry["tested"]
    assert entry["why_not"].startswith("only rep_a could be used")

    ## Unblocked since: the saved result no longer describes the Project.
    config["focuses"]["Factorial"]["factors"]["Genotype"] = ["wt", "mut"]
    cfgmod.save_config(member, config)
    assert across.out_of_date_reasons(Project(project.directory), record) == [
        "Factorial: rep_b's Focus is no longer blocked, and it was not in the test"]


def test_a_changed_data_file_or_a_new_experiment_puts_it_out_of_date(project):
    project = _turn_on(project)
    record = across.run(project, log=lambda _m: None)
    assert across.out_of_date_reasons(project, record) == []

    make_experiment_dir(project.directory / "rep_c", seed=3, minimal=True)
    reasons = across.out_of_date_reasons(Project(project.directory), record)
    assert reasons == ["Factorial: rep_c now declares it and was not in the test"]

    shutil.rmtree(project.directory / "rep_c")
    write_cohort(project.directory / "rep_a" / "data" / "cohort.csv", seed=11)
    reasons = across.out_of_date_reasons(Project(project.directory), record)
    assert reasons == ["Factorial, rep_a: the data file's contents changed since the analysis"]


# ── the Project Script ──────────────────────────────────────────────────────

def test_the_built_in_scripts_run_it_before_the_report():
    for name in project_actions.builtin_names():
        actions = [s["action"] for s in project_actions.builtin_steps(name)]
        assert actions.index(across.ACTION) == actions.index("project_report") - 1
    seeded = [s["action"] for s in project_actions.default_project_script()["steps"]]
    assert across.ACTION in seeded
    assert project_actions.PROJECT_ACTIONS[across.ACTION].title == across.TITLE


def test_a_script_step_runs_it(project):
    project = _turn_on(project)
    logged: list[str] = []
    project_actions.run_script(project, [{"action": across.ACTION}], log=logged.append)
    assert across.Outputs.of(project).tests.is_file()
    assert any(line.startswith("  Factorial: 2 experiments, 4 treatments")
               for line in logged)


def test_the_step_joins_the_batch_script_once_before_the_report():
    scripts = [{"name": "Mine", "steps": [{"action": "project_report"}]},
               {"name": "batch", "steps": [{"action": "run_in_experiments",
                                            "script": "Standard analysis"},
                                           {"action": "project_report"}]}]
    assert project_actions.add_across_step(scripts) is True
    assert [s["action"] for s in scripts[1]["steps"]] == [
        "run_in_experiments", across.ACTION, "project_report"]
    assert project_actions.add_across_step(scripts) is False
    assert scripts[0]["steps"] == [{"action": "project_report"}]


# ── the Project Report ──────────────────────────────────────────────────────

def _report_text(project) -> str:
    from labkit.report.render import render

    from pysurvanalysis import project_report

    target = project.directory / "check.md"
    render(project_report.build_project_report(project), str(target), backend="markdown")
    return target.read_text(encoding="utf-8")


def test_off_the_report_has_no_such_section(project):
    text = _report_text(project)
    assert across.SECTION not in text
    assert "Nothing here is pooled across Focuses or members." in text


def test_on_but_not_run_the_report_says_so(project):
    text = _report_text(_turn_on(project))
    assert f"## {across.SECTION}" in text
    assert "Not run yet." in text
    assert "the one statistic across experiments is in Across experiments" in text


def test_the_report_shows_what_the_step_saved(project):
    project = _turn_on(project)
    across.run(project, log=lambda _m: None)
    text = _report_text(project)
    section = text[text.index(f"## {across.SECTION}"):text.index("## rep_a")]
    for words in ("Focus Factorial", "Experiments in the test", across.LOGRANK,
                  across.COX, across.INTERACTION, "Hazard ratios, experiment as strata",
                  "wt/drug", "The treatment's effect differs between experiments"):
        assert words in section, words


def test_an_out_of_date_result_is_named_and_not_shown(project):
    project = _turn_on(project)
    across.run(project, log=lambda _m: None)
    write_cohort(project.directory / "rep_b" / "data" / "cohort.csv", seed=12)
    text = _report_text(Project(project.directory))
    section = text[text.index(f"## {across.SECTION}"):text.index("## rep_a")]
    assert "out of date" in section
    assert "rep_b: the data file's contents changed" in section
    assert across.LOGRANK not in section


# ── Project design… and the Hub ─────────────────────────────────────────────

@pytest.fixture(scope="module")
def qapp():
    from PyQt6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_the_box_says_what_it_does_in_pysurv(qapp, project):
    from pysurvanalysis.apps.project_dialogs import ProjectInfoDialog

    dialog = ProjectInfoDialog(None, start_dir=str(project.directory))
    box = dialog.experiment_box
    assert box.text() == "Treat each experiment as a factor"
    assert not box.isChecked()
    assert "stratified by experiment" in box.toolTip()
    assert "corrected" not in box.toolTip() and "average experiment" not in box.toolTip()


def test_ticking_it_writes_the_key_and_puts_the_step_in_batch(qapp, project):
    from pysurvanalysis.apps.project_dialogs import ProjectInfoDialog

    ## A batch script from before the step existed.
    project.config["scripts"][0]["steps"] = [
        s for s in project.config["scripts"][0]["steps"] if s["action"] != across.ACTION]
    project.save()

    dialog = ProjectInfoDialog(None, start_dir=str(project.directory))
    dialog.experiment_box.setChecked(True)
    dialog.accept()
    reloaded = Project(project.directory)
    assert reloaded.experiment_factor is True
    assert list(reloaded.config)[:3] == ["name", "question", "experiment_factor"]
    batch = [s["action"] for s in reloaded.scripts()[0]["steps"]]
    assert batch[-2:] == [across.ACTION, "project_report"]

    dialog = ProjectInfoDialog(None, start_dir=str(project.directory))
    assert dialog.experiment_box.isChecked()
    dialog.experiment_box.setChecked(False)
    dialog.accept()
    assert cfgmod.read_yaml(project.config_path)["experiment_factor"] is False


def test_saving_with_the_box_unticked_adds_no_key(qapp, project):
    from pysurvanalysis.apps.project_dialogs import ProjectInfoDialog

    dialog = ProjectInfoDialog(None, start_dir=str(project.directory))
    dialog.question_edit.setText("Another question")
    dialog.accept()
    assert across.OPTION not in cfgmod.read_yaml(project.config_path)


def test_creating_with_the_box_ticked(qapp, tmp_path):
    from pysurvanalysis.apps.project_dialogs import ProjectInfoDialog

    dialog = ProjectInfoDialog(None, start_dir=str(tmp_path / "fresh"))
    dialog.experiment_box.setChecked(True)
    dialog.accept()
    assert Project(tmp_path / "fresh").experiment_factor is True


def test_the_hub_s_button_follows_the_option_and_runs_the_step(qapp, project):
    from PyQt6.QtWidgets import QApplication

    from pysurvanalysis.apps.hub import HubWindow

    hub = HubWindow(str(project.directory))
    try:
        assert hub._btn_across.text() == "Test across experiments"
        assert not hub._btn_across.isEnabled()
        assert "Project design" in hub._btn_across.toolTip()

        _turn_on(project)
        hub._set_selection(project.directory)
        hub._refresh_all()
        assert hub._btn_across.isEnabled()
        assert "Experiment as a factor: on" in hub._project_summary.text()

        hub._action_test_across_experiments()
        assert hub._worker is not None and hub._worker.wait(60_000)
        for _ in range(5):
            QApplication.processEvents()
        assert across.Outputs.of(project).tests.is_file()
        assert "Test across experiments: 1 Focus(es) tested." in hub._log.toPlainText()
    finally:
        hub.close()
