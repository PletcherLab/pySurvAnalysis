"""The script and batch engine: the defects of the Lab Hub's batch audit that
lie in the engine's files (its batch plan, work package BS-A5; pySurv's audit
``docs/batch-audit/pysurv.md`` in the Lab Hub).

Each section names the audit's defect. Every test here failed before its fix.
"""

from __future__ import annotations

import argparse
import json

import pytest

from pysurvanalysis.domain import Batch, Project, SurvivalExperiment, config as cfgmod
from pysurvanalysis.domain.focus import Focus
from pysurvanalysis.experiment_types import get_type
from pysurvanalysis.script_editor import actions, project_actions
from pysurvanalysis.script_editor.spec import RunContext
from tests.conftest import FACTORIAL, make_experiment_dir, write_dlife_workbook

STANDARD = get_type("standard_lifespan")


def _quiet(_message: str) -> None:
    pass


def _batch_of_one_project(tmp_path, *, member_steps, members=("m0", "m1")):
    """A Batch holding Project ``P``, whose ``batch`` script runs the central
    Experiment Script ``Standard analysis`` (*member_steps*) in every member,
    and nothing else."""
    root = tmp_path / "batch"
    project_dir = root / "P"
    Project.create(project_dir, name="P")
    for i, name in enumerate(members):
        make_experiment_dir(project_dir / name, minimal=True, seed=i, n_per_cell=10)
    body = cfgmod.read_yaml(project_dir / cfgmod.PROJECT_FILENAME)
    body["scripts"] = [{"name": "batch", "steps": [
        {"action": "run_in_experiments", "script": "Standard analysis"}]}]
    body["experiment_scripts"] = [{"name": "Standard analysis", "steps": member_steps}]
    cfgmod.write_yaml(project_dir / cfgmod.PROJECT_FILENAME, body)
    return root, project_dir


#: An Experiment Script that fails in every member: a filter with no data.
FAILING = [{"action": "filter", "factor": "Genotype", "value": "wt"}]
#: One that succeeds quickly.
CHEAP = [{"action": "load_data"}]


@pytest.fixture
def dlife(tmp_path):
    """A standalone DLife experiment of eight chambers with two Exclusion
    Groups: ``base`` (the config's, chamber 1) and ``extra`` (chamber 2)."""
    from pysurvanalysis import exclusions

    directory = tmp_path / "dlife"
    write_dlife_workbook(directory / "data" / "census.xlsx", chambers=8)
    cfgmod.save_config(directory, {"exclusions": {"group": "base"}})
    exclusions.write_exclusions(directory, "base", [1])
    exclusions.write_exclusions(directory, "extra", [2])
    return SurvivalExperiment(directory)


# ── D1. failed members fail the Project, the Batch and the command line ──

def test_d1_a_project_whose_members_failed_is_a_failed_project(tmp_path):
    root, _project = _batch_of_one_project(tmp_path, member_steps=FAILING)
    logged: list[str] = []
    result = Batch(root).run(log=logged.append)
    [outcome] = result.outcomes
    assert not outcome.ok
    assert outcome.failed_members == ("m0", "m1")
    assert [o.name for o in result.failures] == ["P"]
    ## The last line says how many Projects completed, and names the rest
    ## and the members that failed in them.
    assert logged[-1] == result.summary()
    assert "0/1 Projects completed" in logged[-1]
    assert "P (2 member(s) failed: m0, m1)" in logged[-1]


def test_d1_a_project_whose_members_all_ran_still_completes(tmp_path):
    root, _project = _batch_of_one_project(tmp_path, member_steps=CHEAP)
    result = Batch(root).run(log=_quiet)
    assert not result.failures
    assert result.outcomes[0].failed_members == ()
    assert result.checked_summary() == result.summary()


def test_d1_the_hub_can_tell_a_failed_run_from_a_good_one(tmp_path):
    """What the Hub's task returns or raises: a failure must reach it as one,
    naming what failed, so it is marked failed and not ticked."""
    root, project_dir = _batch_of_one_project(tmp_path, member_steps=FAILING)
    result = Batch(root).run(log=_quiet)
    with pytest.raises(RuntimeError, match=r"failed: P \(2 member\(s\) failed"):
        result.checked_summary()
    ctx = project_actions.run_script(
        Project(project_dir),
        [{"action": "run_in_experiments", "script": "Standard analysis"}], log=_quiet)
    with pytest.raises(RuntimeError, match="2 member\\(s\\) failed: m0, m1"):
        ctx.raise_for_failures()


def test_d1_the_project_command_exits_1_when_members_fail(tmp_path, capsys):
    from pysurvanalysis import cli

    _root, project_dir = _batch_of_one_project(tmp_path, member_steps=FAILING)
    assert cli._cmd_project(argparse.Namespace(path=str(project_dir), script=None)) == 1


def test_d1_the_batch_command_exits_1_when_members_fail(tmp_path, capsys):
    from pysurvanalysis import cli

    root, _project = _batch_of_one_project(tmp_path, member_steps=FAILING)
    assert cli._cmd_batch(argparse.Namespace(path=str(root), script=None)) == 1
    root2, _project2 = _batch_of_one_project(tmp_path / "ok", member_steps=CHEAP)
    assert cli._cmd_batch(argparse.Namespace(path=str(root2), script=None)) == 0


# ── D2. one member's unknown experiment type fails that member only ──────

def test_d2_an_unknown_type_fails_its_member_and_the_others_still_run(tmp_path):
    root, project_dir = _batch_of_one_project(tmp_path, member_steps=CHEAP)
    config = cfgmod.load_config(project_dir / "m0")
    config["experiment_type"] = "lifespann"
    cfgmod.save_config(project_dir / "m0", config)

    logged: list[str] = []
    result = Batch(root).run(log=logged.append)
    assert any("[m1]" in line and "Loaded" in line for line in logged)
    assert any("[m0]" in line and "lifespann" in line for line in logged)
    assert result.outcomes[0].failed_members == ("m0",)


# ── D4. filter and apply_exclusions drop the life tables they made stale ─

def test_d4_a_figure_after_filter_draws_the_filtered_data(standalone):
    focus = standalone.focuses()[0]
    ctx = project_actions.run_experiment_script(
        standalone,
        [{"action": "load_data"}, {"action": "km_curves", "show_ci": False},
         {"action": "filter", "factor": "Genotype", "value": "wt"},
         {"action": "km_curves", "show_ci": False}],
        log=_quiet, focus=focus)
    assert (set(ctx.lifetables["treatment"].astype(str))
            == set(ctx.data["treatment"].astype(str)))


def test_d4_a_figure_after_apply_exclusions_draws_without_those_chambers(dlife):
    from pysurvanalysis import lifetable

    ctx = project_actions.run_experiment_script(
        dlife,
        [{"action": "load_data"}, {"action": "km_curves", "show_ci": False},
         {"action": "apply_exclusions", "group": "extra"},
         {"action": "km_curves", "show_ci": False}],
        log=_quiet, focus=dlife.focuses()[0])
    fresh = lifetable.compute_lifetables(ctx.data)
    assert ctx.lifetables.equals(fresh)


def test_d4_filter_and_apply_exclusions_drop_an_analysis_they_changed(dlife):
    for step in ({"action": "filter", "factor": "Genotype", "value": "a"},
                 {"action": "apply_exclusions", "group": "extra"}):
        ctx = RunContext(experiment=dlife, focus=dlife.focuses()[0])
        actions.POOL["load_data"].execute({}, ctx)
        ctx.lifetables, ctx.result = "stale", "stale"
        actions.POOL[step["action"]].execute(
            {k: v for k, v in step.items() if k != "action"}, ctx)
        assert ctx.lifetables is None and ctx.result is None, step


# ── D5. one output_dir for several members keeps every member's report ──

def test_d5_reports_copied_into_one_folder_are_named_by_member(analysed_project, tmp_path):
    project, results = analysed_project
    shared = tmp_path / "all_reports"
    for member in project.members():
        result = results[member.name]
        ctx = RunContext(experiment=member, focus=result.focus, result=result, log=_quiet)
        actions.POOL["report"].execute({"output_dir": str(shared)}, ctx)
    slug = results["rep_a"].focus.slug
    assert sorted(p.name for p in shared.glob("*.md")) == [
        f"rep_a_report_{slug}.md", f"rep_b_report_{slug}.md"]
    assert (shared / f"rep_a_report_{slug}_figures").is_dir()
    assert (shared / f"rep_b_report_{slug}_figures").is_dir()
    ## The report in the member's own analysis/<focus>/ keeps its name.
    assert (results["rep_a"].output_dir / f"report_{slug}.md").is_file()


# ── D6. a group that does not exist is refused, not recorded ─────────────

def test_d6_apply_exclusions_refuses_a_group_that_does_not_exist(dlife):
    ctx = RunContext(experiment=dlife)
    with pytest.raises(RuntimeError, match="'typo'.*base, extra"):
        actions.POOL["apply_exclusions"].execute({"group": "typo"}, ctx)
    assert ctx.script_groups == []
    assert ctx.exclusion_group is None


def test_d6_a_script_with_a_mistyped_group_writes_no_results(dlife):
    with pytest.raises(RuntimeError, match="typo"):
        project_actions.run_experiment_script(
            dlife, [{"action": "apply_exclusions", "group": "typo"},
                    {"action": "run_in_focuses"}, {"action": "run_analysis"}],
            log=_quiet)
    assert not dlife.outputs(dlife.focuses()[0]).summary.exists()


# ── D7. the chamber QC overlay shows and marks the excluded chambers ─────

def _overlay_lines(figures):
    marked, drawn = set(), set()
    for title, fig in figures:
        if not title.startswith("QC"):
            continue
        for line in fig.axes[0].get_lines():
            gid = line.get_gid() or ""
            if gid.startswith("chamber-"):
                drawn.add(gid)
                if line.get_linestyle() == "--":
                    marked.add(gid)
    return drawn, marked


def test_d7_the_overlay_marks_the_configs_group_and_the_scripts(dlife):
    figures: list = []
    project_actions.run_experiment_script(
        dlife, [{"action": "load_data"},
                {"action": "apply_exclusions", "group": "extra"},
                {"action": "chamber_overlay_qc"}],
        log=_quiet, figure=lambda t, f: figures.append((t, f)),
        focus=dlife.focuses()[0])
    drawn, marked = _overlay_lines(figures)
    assert drawn == {f"chamber-{n}" for n in range(1, 9)}
    assert marked == {"chamber-1", "chamber-2"}


def _dam_project(tmp_path):
    """A Starvation Project whose Data is DAM monitor files (534def4), with one
    member holding a recording and naming no format of its own."""
    from tests.dam_fixtures import write_recording

    root = tmp_path / "batch"
    project_dir = root / "Starve"
    Project.create(project_dir, name="Starve", type_key="starvation",
                   data_source="dam")
    write_recording(project_dir / "dam1" / "data")
    cfgmod.save_config(project_dir / "dam1",
                       get_type("starvation").scaffold_config(minimal=True))
    return root, project_dir


def test_d7_on_a_dam_recording_the_overlay_draws_each_tube_s_trace(tmp_path):
    from pysurvanalysis import exclusions

    _root, project_dir = _dam_project(tmp_path)
    exclusions.write_exclusions(project_dir / "dam1", "extra", ["M2-02"])
    member = Project(project_dir).member("dam1")
    figures: list = []
    project_actions.run_experiment_script(
        member, [{"action": "load_data"},
                 {"action": "apply_exclusions", "group": "extra"},
                 {"action": "chamber_overlay_qc"}],
        log=_quiet, figure=lambda t, f: figures.append((t, f)),
        focus=member.focuses()[0])
    titles = [ax.get_title() for _t, fig in figures for ax in fig.axes
              if ax.get_visible()]
    ## One small trace per tube, named by its id, as the QC Viewer shows it;
    ## not a one-step Kaplan-Meier curve per tube.
    assert titles and all(t.startswith("M") for t in titles)
    assert "M2-02 — excluded" in titles
    assert "M2-01" in titles


# ── D8. a step that is not a mapping is a problem, not a crash ──────────

def test_d8_a_bare_string_step_is_named_by_both_checks():
    [problem] = actions.validate_steps(["run_analysis"], STANDARD)
    assert "Step 1" in problem and "action:" in problem
    [problem] = project_actions.validate_project_steps(["project_report"])
    assert "Step 1" in problem and "action:" in problem
    ## An action that is not a name is said too, never a TypeError.
    [problem] = actions.validate_steps([{"action": ["run_analysis"]}], STANDARD)
    assert problem.startswith("Step 1's action must be")


def test_d8_a_batch_names_the_step_written_as_text(tmp_path):
    root, project_dir = _batch_of_one_project(tmp_path, member_steps=CHEAP)
    body = cfgmod.read_yaml(project_dir / cfgmod.PROJECT_FILENAME)
    body["scripts"] = [{"name": "batch", "steps": ["run_in_experiments"]}]
    cfgmod.write_yaml(project_dir / cfgmod.PROJECT_FILENAME, body)
    result = Batch(root).run(log=_quiet)
    [failure] = result.failures
    assert "Step 1" in failure.message and "has no attribute" not in failure.message


# ── D9. the check refuses what decision 3 lists ──────────────────────────

@pytest.mark.parametrize("step, words", [
    ({"action": "km_curves", "treatmants": "wt"}, "'treatmants'"),
    ({"action": "hazard_plot", "smoothed": True, "sigma": "abc"}, "'sigma'"),
    ({"action": "km_curves", "show_ci": "no"}, "'show_ci'"),
    ({"action": "render_publication_figures", "format": "tiff"}, "'format'"),
    ({"action": "filter", "value": "wt"}, "'factor'"),
    ({"action": "km_curves", "treatments": {"wt": 1}}, "'treatments'"),
])
def test_d9_an_experiment_step_s_settings_are_checked(step, words):
    problems = actions.validate_steps([{"action": "load_data"}, step], STANDARD)
    assert len(problems) == 1, problems
    assert problems[0].startswith(f"Step 2 ({step['action']})")
    assert words in problems[0]


@pytest.mark.parametrize("step, words", [
    ({"action": "run_in_experiments"}, "'script'"),
    ({"action": "run_in_experiments", "script": "  "}, "'script'"),
    ({"action": "render_publication_figures", "format": "tiff"}, "'format'"),
    ({"action": "project_report", "provider": "gemini"}, "'provider'"),
    ({"action": "project_report", "with_narative": True}, "'with_narative'"),
])
def test_d9_a_project_step_s_settings_are_checked(step, words):
    [problem] = project_actions.validate_project_steps([step])
    assert problem.startswith(f"Step 1 ({step['action']})") and words in problem


def test_d9_what_is_right_still_passes():
    steps = [
        {"action": "load_data"},
        {"action": "apply_exclusions", "group": "extra"},
        {"action": "filter", "factor": "Genotype", "value": 2.5},
        {"action": "run_in_focuses", "only": ["A", "B"]},
        {"action": "km_curves", "treatments": "wt, mut", "show_ci": False,
         "with_risk_table": True},
        {"action": "nelson_aalen", "treatments": None},
        {"action": "hazard_plot", "smoothed": True, "sigma": 3},
        {"action": "rmst", "factors": ["Genotype"], "tau": 40.0,
         ## Retired, never had an effect, and still on disk: let through.
         "include_interactions": True},
        {"action": "render_publication_figures", "format": "pdf"},
        {"action": "report", "output_dir": "/tmp/reports"},
    ]
    assert actions.validate_steps(steps, STANDARD) == []
    assert project_actions.validate_project_steps([
        {"action": "run_in_experiments", "script": "Standard analysis",
         "only": "rep_a, rep_b"},
        {"action": "project_report", "formats": ["pdf"], "with_narrative": True,
         "provider": "anthropic"},
        {"action": "generate_ai_narrative", "provider": ""},
    ]) == []


def test_d9_a_script_with_no_steps_is_refused():
    assert actions.validate_steps([], STANDARD) == ["The script has no steps."]
    assert project_actions.validate_project_steps([]) == ["The script has no steps."]


def test_d9_a_wrong_setting_stops_the_script_before_its_first_step(standalone):
    logged: list[str] = []
    with pytest.raises(RuntimeError, match="'treatmants'"):
        project_actions.run_experiment_script(
            standalone, [{"action": "load_data"},
                         {"action": "km_curves", "treatmants": "wt"}],
            log=logged.append, focus=standalone.focuses()[0])
    assert logged == []


def _two_named(project, key: str, name: str, steps_a, steps_b):
    body = cfgmod.read_yaml(project.config_path)
    body[key] = [{"name": name, "steps": steps_a}, {"name": name, "steps": steps_b}]
    cfgmod.write_yaml(project.config_path, body)
    return Project(project.directory)


def test_d9_two_project_scripts_of_one_name_are_refused(tmp_path):
    from pysurvanalysis.domain.batch import resolve_designated_script

    root, project_dir = _batch_of_one_project(tmp_path, member_steps=CHEAP)
    project = _two_named(Project(project_dir), "scripts", "batch",
                         [{"action": "validate_project"}],
                         [{"action": "run_in_experiments", "script": "Standard analysis"}])
    with pytest.raises(ValueError, match="two Project Scripts named 'batch'"):
        resolve_designated_script(None, [], project)
    with pytest.raises(ValueError, match="two Project Scripts named 'batch'"):
        resolve_designated_script("batch", [], project)
    result = Batch(root).run(log=_quiet)
    [failure] = result.failures
    assert "two Project Scripts named 'batch'" in failure.message


def test_d9_two_central_scripts_of_one_name_are_refused_before_any_member_runs(project):
    project = _two_named(project, "experiment_scripts", "Twice", CHEAP, CHEAP)
    logged: list[str] = []
    with pytest.raises(RuntimeError, match="two Experiment Scripts named 'Twice'"):
        project_actions.run_script(
            project, [{"action": "run_in_experiments", "script": "Twice"}],
            log=logged.append)
    assert not any("Loaded" in line for line in logged)


def test_d9_a_member_with_two_scripts_of_one_name_fails_that_member(project):
    member = project.member("rep_a")
    config = cfgmod.load_config(member.directory)
    config["scripts"] = [{"name": "Mine", "steps": CHEAP}, {"name": "Mine", "steps": CHEAP}]
    cfgmod.save_config(member.directory, config)
    config = cfgmod.load_config(project.member("rep_b").directory)
    config["scripts"] = [{"name": "Mine", "steps": CHEAP}]
    cfgmod.save_config(project.member("rep_b").directory, config)
    logged: list[str] = []
    ctx = project_actions.run_script(
        Project(project.directory),
        [{"action": "run_in_experiments", "script": "Mine"}], log=logged.append)
    assert ctx.failures == ["rep_a"]
    assert any("two Experiment Scripts named 'Mine'" in line for line in logged)


# ── D11. quick-look figures of an unattended run are closed ──────────────

def test_d11_an_unattended_run_leaves_no_figure_open(standalone):
    import matplotlib.pyplot as plt

    before = set(plt.get_fignums())
    project_actions.run_experiment_script(
        standalone, [{"action": "load_data"}, {"action": "km_curves"},
                     {"action": "mortality"}],
        log=_quiet, focus=standalone.focuses()[0])
    assert set(plt.get_fignums()) == before


# ── D13. the "k/n member(s) completed" line counts this step ─────────────

def test_d13_each_step_counts_its_own_members(project):
    logged: list[str] = []
    body = cfgmod.read_yaml(project.config_path)
    body["experiment_scripts"] = [{"name": "cheap", "steps": CHEAP}]
    cfgmod.write_yaml(project.config_path, body)
    project_actions.run_script(
        Project(project.directory),
        [{"action": "run_in_experiments", "script": "no such script"},
         {"action": "run_in_experiments", "script": "cheap"}], log=logged.append)
    counts = [line for line in logged if "member(s) completed" in line]
    assert counts[0].startswith("run_in_experiments(no such script): 0/2")
    assert counts[1].startswith("run_in_experiments(cheap): 2/2")


def test_d13_a_member_that_cannot_run_is_not_counted_as_completed(project):
    body = cfgmod.read_yaml(project.config_path)
    body["experiment_scripts"] = [{"name": "cheap", "steps": CHEAP}]
    cfgmod.write_yaml(project.config_path, body)
    (project.directory / "rep_b" / cfgmod.CONFIG_FILENAME).write_text(
        "experiment_type: [standard_lifespan\n  oops: :\n", encoding="utf-8")
    logged: list[str] = []
    ctx = project_actions.run_script(
        Project(project.directory),
        [{"action": "run_in_experiments", "script": "cheap"}], log=logged.append)
    [count] = [line for line in logged if "member(s) completed" in line]
    assert "1/2 member(s) completed" in count
    assert "not run: rep_b (bad config)" in count
    ## Blocked, as the Batch Preflight shows it: reported, not a failure.
    assert ctx.failures == []


# ── D14. a step before run_in_focuses that does not apply is skipped ─────

def test_d14_a_step_that_does_not_apply_before_the_bridge_is_logged(project):
    member = project.member("rep_a")
    member.save_focuses(member.focuses()
                        + [Focus("One", {"Genotype": ["wt"], "Treatment": ["ctrl"]})])
    logged: list[str] = []
    project_actions.run_experiment_script(
        member, [{"action": "load_data"}, {"action": "log_rank_pairwise"},
                 {"action": "run_in_focuses"}],
        log=logged.append, focus=member.focus("One"))
    assert any("Not applicable — Log-rank pairwise" in line for line in logged)


def test_d14_report_before_the_bridge_skips_a_blocked_focus(project):
    member = project.member("rep_a")
    member.save_focuses([Focus("Stale", {"Genotype": ["wildtype"]})] + member.focuses())
    logged: list[str] = []
    project_actions.run_experiment_script(
        member, [{"action": "report"}, {"action": "run_in_focuses"}],
        log=logged.append)
    assert member.outputs(FACTORIAL).report(member.name, ".md").is_file()
    assert any("'Stale': BLOCKED" in line for line in logged)


# ── D18. cox_interaction shows the check its description promises ────────

def test_d18_the_cox_factorial_step_logs_the_schoenfeld_check(standalone):
    logged: list[str] = []
    project_actions.run_experiment_script(
        standalone, [{"action": "load_data"}, {"action": "cox_interaction"}],
        log=logged.append, focus=standalone.focus(FACTORIAL))
    assert any("Schoenfeld" in line for line in logged)


# ── D19. the project command runs the script a Batch Run would ───────────

def test_d19_the_project_command_runs_the_projects_own_batch_script(tmp_path, capsys):
    from pysurvanalysis import cli

    _root, project_dir = _batch_of_one_project(tmp_path, member_steps=CHEAP)
    body = cfgmod.read_yaml(project_dir / cfgmod.PROJECT_FILENAME)
    body["scripts"] = [{"name": "batch", "steps": [{"action": "validate_project"}]}]
    cfgmod.write_yaml(project_dir / cfgmod.PROJECT_FILENAME, body)
    assert cli._cmd_project(argparse.Namespace(path=str(project_dir), script=None)) == 0
    out = capsys.readouterr().out
    assert "Validate project" in out and "Run in experiments" not in out


def test_d19_a_named_script_resolves_as_a_batch_resolves_it(tmp_path, capsys):
    from pysurvanalysis import cli

    _root, project_dir = _batch_of_one_project(tmp_path, member_steps=CHEAP)
    assert cli._cmd_project(argparse.Namespace(
        path=str(project_dir), script="Report pipeline")) == 0
    ## The built-in drops its figure step when nothing is curated, and says
    ## so, as a Batch Run does.
    assert "figure step skipped" in capsys.readouterr().out
    assert cli._cmd_project(argparse.Namespace(path=str(project_dir), script="nope")) == 2


# ── D26. the AI providers are the library's ─────────────────────────────

def test_d26_the_provider_choices_follow_labkit(monkeypatch):
    import labkit.ai

    class Other:
        name = "other"

    assert project_actions.PROJECT_ACTIONS["project_report"].params[2].choices \
        == project_actions.provider_choices()
    assert project_actions.provider_choices() == (
        "", *(p.name for p in labkit.ai.PROVIDERS))
    monkeypatch.setattr(labkit.ai, "PROVIDERS", (*labkit.ai.PROVIDERS, Other))
    assert "other" in project_actions.provider_choices()


# ── D27. scripts and batch.yaml are written safely ───────────────────────

def test_d27_a_write_that_fails_leaves_the_file_as_it_was(tmp_path):
    path = tmp_path / cfgmod.BATCH_FILENAME
    path.write_text("script: batch\n", encoding="utf-8")
    with pytest.raises(Exception):
        cfgmod.write_yaml(path, {"script": object()})
    assert path.read_text(encoding="utf-8") == "script: batch\n"
    assert [p.name for p in tmp_path.iterdir()] == [cfgmod.BATCH_FILENAME]


# ── A Batch Run of a DAM Project (named by pySurv's own session) ─────────

def test_a_batch_run_analyses_a_dam_member(tmp_path):
    root, project_dir = _dam_project(tmp_path)
    result = Batch(root).run(log=_quiet)
    assert not result.failures, result.summary()
    member = Project(project_dir).member("dam1")
    summary = json.loads(member.outputs(member.focuses()[0]).summary.read_text(
        encoding="utf-8"))
    assert summary.get("activity")
