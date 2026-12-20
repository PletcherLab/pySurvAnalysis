"""The windows' side of the engine fixes in ``test_script_engine_fixes.py``.

The Lab Hub's batch plan (`docs/BATCH_SCRIPTING_PLAN.md`), work package
BS-A5, after BS-A6 was merged: what pySurv's D1, D2, D8 and D9 need from
the Hub, the Script Editor and the Batch preflight. Each test here failed
before its fix.
"""

from __future__ import annotations

import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

pytest.importorskip("PyQt6")

from pysurvanalysis.domain import Project, config as cfgmod  # noqa: E402

from conftest import make_experiment_dir  # noqa: E402


def _project(root, *members, scripts=None, central=None):
    Project.create(root, name=root.name)
    for name in members or ("m1",):
        make_experiment_dir(root / name, minimal=True, n_per_cell=6)
    data = cfgmod.read_yaml(root / cfgmod.PROJECT_FILENAME)
    if scripts is not None:
        data["scripts"] = scripts
    if central is not None:
        data["experiment_scripts"] = central
    cfgmod.write_yaml(root / cfgmod.PROJECT_FILENAME, data)
    return root


def _break_type(member_dir):
    """A member whose experiment_type no type provides: it fails when run."""
    path = cfgmod.config_path(member_dir)
    data = cfgmod.read_yaml(path)
    data["experiment_type"] = "lifespann"
    cfgmod.write_yaml(path, data)


def _hub_on(qapp, folder):
    from pysurvanalysis.apps.hub import HubWindow

    hub = HubWindow()
    hub._warned = []
    hub._warn = hub._warned.append
    hub._set_selection(folder)
    hub._refresh_all()
    return hub


def _listen(hub) -> list[str]:
    """The lines the Hub's log is given from now on, ``✔``/``✘`` included."""
    lines: list[str] = []
    shown = hub._log.append_line

    def _append(text):
        lines.append(text)
        shown(text)

    hub._log.append_line = _append
    return lines


def _outcome(qapp, hub, lines, timeout=180):
    """Wait for the Hub's task; its closing line (``✔ …`` or ``✘ …``)."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        qapp.processEvents()
        done = [line for line in lines if line[:1] in "✔✘"]
        if done:
            if hub._worker is not None:
                hub._worker.wait(30_000)
            return done[-1]
        time.sleep(0.02)
    raise AssertionError("the task did not finish")


def _member_scripts(member_dir, scripts):
    path = cfgmod.config_path(member_dir)
    data = cfgmod.read_yaml(path)
    data["scripts"] = scripts
    cfgmod.write_yaml(path, data)


QUICK = [{"name": "batch", "steps": [
    {"action": "run_in_experiments", "script": "quick"}]}]


def _project_with_a_failing_member(root):
    """m1 runs; m2's script fails when it is reached (a factor its data does
    not have), so the check before the run lets it through."""
    _project(root, "m1", "m2", scripts=QUICK)
    _member_scripts(root / "m1", [{"name": "quick", "steps": [{"action": "load_data"}]}])
    _member_scripts(root / "m2", [{"name": "quick", "steps": [
        {"action": "load_data"}, {"action": "filter", "factor": "Nope", "value": "x"}]}])
    return root


# ── D1, decision 2: the Hub shows a run with a failed member as failed ────

def test_d1_a_batch_run_whose_member_failed_is_shown_failed(qapp, tmp_path, monkeypatch):
    from PyQt6.QtWidgets import QDialog

    from pysurvanalysis.apps import hub as hub_mod

    _project_with_a_failing_member(tmp_path / "ProjA")

    class _Accepted(hub_mod.BatchPreflightDialog):
        def exec(self):
            return QDialog.DialogCode.Accepted

    monkeypatch.setattr(hub_mod, "BatchPreflightDialog", _Accepted)
    hub = _hub_on(qapp, tmp_path)
    try:
        lines = _listen(hub)
        hub._action_run_batch()
        last = _outcome(qapp, hub, lines)
        assert last.startswith("✘"), last
        assert "m2" in last and "0/1 Projects completed" in last, last
    finally:
        hub.close()


def test_d1_a_project_script_whose_member_failed_is_shown_failed(qapp, tmp_path):
    root = _project_with_a_failing_member(tmp_path / "P")
    hub = _hub_on(qapp, root)
    try:
        picker = hub._project_script
        picker.setCurrentIndex(picker.findText("batch"))
        lines = _listen(hub)
        hub._action_run_project_script()
        last = _outcome(qapp, hub, lines)
        assert last.startswith("✘"), last
        assert "1 member(s) failed: m2" in last, last
    finally:
        hub.close()


# ── D9, decision 3: two scripts of one name are said, not a crash ─────────

def test_d9_the_hub_warns_of_two_project_scripts_of_one_name(qapp, tmp_path):
    steps = [{"action": "validate_project"}]
    root = _project(tmp_path / "P", scripts=[
        {"name": "batch", "steps": steps}, {"name": "batch", "steps": steps}])
    hub = _hub_on(qapp, root)
    try:
        picker = hub._project_script
        picker.setCurrentIndex(picker.findText("batch"))
        hub._action_run_project_script()
        assert hub._worker is None or not hub._worker.isRunning()
        assert any("two Project Scripts named 'batch'" in w for w in hub._warned), hub._warned
    finally:
        hub.close()


def test_d9_the_hub_warns_of_two_experiment_scripts_of_one_name(qapp, tmp_path):
    root = _project(tmp_path / "P")
    quick = [{"action": "load_data"}]
    _member_scripts(root / "m1", [{"name": "quick", "steps": quick},
                                  {"name": "quick", "steps": quick}])
    hub = _hub_on(qapp, root / "m1")
    try:
        picker = hub._scripts_combo
        picker.setCurrentIndex(picker.findText("quick"))
        hub._action_run_experiment_script()
        assert hub._worker is None or not hub._worker.isRunning()
        assert any("two Experiment Scripts named 'quick'" in w for w in hub._warned), hub._warned
    finally:
        hub.close()


def test_d9_the_preflight_refuses_two_project_scripts_of_one_name(qapp, tmp_path):
    from pysurvanalysis.apps.batch_preflight import script_problems

    steps = [{"action": "validate_project"}]
    root = _project(tmp_path / "P", scripts=[
        {"name": "batch", "steps": steps}, {"name": "batch", "steps": steps}])
    [problem] = script_problems(root, None, [])
    assert problem.stops, problem
    assert "two Project Scripts named 'batch'" in problem.text, problem


def test_d9_the_preflight_refuses_two_central_experiment_scripts_once(qapp, tmp_path):
    from pysurvanalysis.apps.batch_preflight import script_problems

    quick = [{"action": "load_data"}]
    root = _project(tmp_path / "P", "m1", "m2", scripts=QUICK, central=[
        {"name": "quick", "steps": quick}, {"name": "quick", "steps": quick}])
    [problem] = script_problems(root, None, [])
    assert problem.stops, problem
    assert "two Experiment Scripts named 'quick'" in problem.text, problem


def test_d9_the_preflight_names_a_member_with_two_scripts_of_one_name(qapp, tmp_path):
    from pysurvanalysis.apps.batch_preflight import script_problems

    root = _project(tmp_path / "P", "m1", "m2", scripts=QUICK)
    quick = [{"action": "load_data"}]
    _member_scripts(root / "m1", [{"name": "quick", "steps": quick}])
    _member_scripts(root / "m2", [{"name": "quick", "steps": quick},
                                  {"name": "quick", "steps": quick}])
    [problem] = script_problems(root, None, [])
    ## The run fails that member and goes on, so the Project still runs.
    assert problem.status == "two of one name" and not problem.stops, problem
    assert problem.where.startswith("m2") and "m2" in problem.text, problem


# ── D8: a step that is not a mapping, in the Script Editor ────────────────

def test_d8_the_editor_opens_a_script_whose_step_is_not_a_mapping(qapp, tmp_path):
    from pysurvanalysis.script_editor.window import ScriptEditorWindow

    root = _project(tmp_path / "P", scripts=[{"name": "batch", "steps": [
        "run_in_experiments", {"action": ["validate_project"]},
        {"action": "validate_project"}]}])
    editor = ScriptEditorWindow(str(root))
    try:
        steps = editor._canvas.steps()
        assert steps[0] == "run_in_experiments"
        editor._canvas._select(0, steps[0])         # as a click on its card does
        editor._canvas._select(1, steps[1])
        assert editor._canvas.steps() == steps      # kept as written
    finally:
        editor._dirty = False
        editor.close()


# ── The manual says what the engine now does ─────────────────────────────

#: What the pages said that the engine fixes made untrue.
STALE = {
    "script-actions": [
        "a name with no saved group excludes nothing",
        "Chambers excluded by earlier `apply_exclusions` steps are marked.",
        "(`report_<focus>.md`, `<member>_report_<focus>.pdf`)",
        "| choice: blank, `anthropic`, `openai` |",
    ],
    "scripts-overview": ["**Unknown action — the script refuses to start.**"],
    "project-scripts": [
        "A script with a step naming an unknown action refuses to start.",
        "| `provider`: blank, `anthropic` or `openai` |",
    ],
    "batch-panel": ["Batch run: 2/3 Projects completed; failed: ProjC.\n"],
}

#: What each page now says.
SAID = {
    "scripts-overview": ["a setting the action does not have",
                         "two scripts of the name it runs",
                         "never shown as a success"],
    "project-scripts": ["not run: rep4 (no data)", "AI providers the app offers"],
    "script-actions": ["movement trace", "proportional-hazards check",
                       "<member>_report_<focus>.md", "fails the step, naming the groups"],
    "batch-panel": ["(2 member(s) failed: rep1, rep3)"],
    "troubleshooting": ["is not one of its settings", "has two Project Scripts named"],
}


def test_the_pages_say_what_the_engine_now_does():
    from pysurvanalysis.help import pages

    for topic, phrases in STALE.items():
        text = pages.page_path(topic).read_text(encoding="utf-8")
        for phrase in phrases:
            assert phrase not in text, (topic, phrase)
    for topic, phrases in SAID.items():
        text = pages.page_path(topic).read_text(encoding="utf-8")
        for phrase in phrases:
            assert phrase in text, (topic, phrase)
