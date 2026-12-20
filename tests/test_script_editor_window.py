"""The Script Editor's window: its form, its preview, its list of scripts and
the folder it opens on.

The Lab Hub's batch plan (`docs/BATCH_SCRIPTING_PLAN.md`, work package BS-A6)
fixes pySurv's D3, D12, D15, D16, D17, D20 and D25 from its audit
(`docs/batch-audit/pysurv.md` there). Each test here failed before its fix.
"""

from __future__ import annotations

import ast
import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

pytest.importorskip("PyQt6")

from PyQt6 import sip  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402

from pysurvanalysis.domain import Project, config as cfgmod  # noqa: E402
from pysurvanalysis.script_editor import window as editor_mod  # noqa: E402

from conftest import make_experiment_dir  # noqa: E402

PACKAGE = Path(__file__).resolve().parents[1] / "pysurvanalysis"


def _editor(directory):
    return editor_mod.ScriptEditorWindow(str(directory))


def _close(editor):
    editor._dirty = False
    editor.close()


def _write_scripts(directory, scripts, section="scripts"):
    """Write *scripts* under *section* of the folder's own file (a Project's
    project.yaml, else the experiment's config), as by hand."""
    path = directory / cfgmod.PROJECT_FILENAME
    if not path.is_file():
        path = cfgmod.config_path(directory)
    data = cfgmod.read_yaml(path)
    data[section] = scripts
    cfgmod.write_yaml(path, data)
    return path


def _project_with_member(tmp_path):
    root = tmp_path / "P"
    Project.create(root, name="P")
    make_experiment_dir(root / "m1", minimal=True, n_per_cell=6)
    return root


# ── D3: the form keeps the field being typed in ───────────────────────────

@pytest.mark.parametrize("action, param, typed, expected", [
    ("filter", "value", "wt", "wt"),                       # text
    ("km_curves", "treatments", "a, b", ["a", "b"]),       # comma list
    ("report", "output_dir", "out", "out"),                # path
])
def test_typing_into_a_field_keeps_the_field_and_every_key(
        qapp, tmp_path, action, param, typed, expected):
    editor = _editor(make_experiment_dir(tmp_path / "lone"))
    try:
        editor.show()
        editor._on_action_added(action)            # as a double-click does
        index = len(editor._canvas.steps()) - 1
        widget = editor._inspector._widgets[param]
        field = getattr(widget, "_edit", widget)   # a path is a field and "…"
        field.setFocus()
        QTest.keyClicks(field, typed[0])
        qapp.processEvents()
        ## One keystroke used to rebuild the form: the field was deleted and
        ## the next key went elsewhere, so typing `wt` left `w`.
        assert not sip.isdeleted(field)
        assert editor._inspector._widgets[param] is widget
        QTest.keyClicks(field, typed[1:])
        qapp.processEvents()
        assert editor._canvas.steps()[index][param] == expected
        assert editor._scripts[editor._active_idx]["steps"][index][param] == expected
    finally:
        _close(editor)


def test_the_form_never_edits_a_step_of_another_script(qapp, tmp_path):
    """Found while rewiring D3: choosing another script left the last step's
    form showing, and an edit there overwrote the same step of the script
    chosen."""
    lone = make_experiment_dir(tmp_path / "lone")
    _write_scripts(lone, [
        {"name": "one", "steps": [{"action": "filter", "factor": "Genotype",
                                   "value": "wt"}]},
        {"name": "two", "steps": [{"action": "km_curves"}]}])
    editor = _editor(lone)
    try:
        editor._canvas._select(0, editor._canvas.steps()[0])
        left_showing = editor._inspector._widgets["value"]
        editor._scripts_combo.setCurrentIndex(1)
        if not sip.isdeleted(left_showing):
            left_showing.setText("mut")
        assert editor._scripts[1]["steps"] == [{"action": "km_curves"}]
        assert editor._scripts[0]["steps"][0]["value"] == "wt"
    finally:
        _close(editor)


def test_a_number_box_survives_a_change(qapp, tmp_path):
    editor = _editor(make_experiment_dir(tmp_path / "lone"))
    try:
        editor._on_action_added("hazard_plot")
        index = len(editor._canvas.steps()) - 1
        editor._inspector._widgets["smoothed"].setChecked(True)
        spin = editor._inspector._widgets["sigma"]
        spin.setValue(4.5)
        assert not sip.isdeleted(spin)
        assert editor._inspector._widgets["sigma"] is spin
        spin.setValue(5.5)
        assert editor._canvas.steps()[index]["sigma"] == 5.5
        assert editor._canvas.steps()[index]["smoothed"] is True
    finally:
        _close(editor)


# ── D12: a value the form does not list is kept ───────────────────────────

def test_a_central_filter_step_offers_the_members_factors(qapp, tmp_path):
    root = _project_with_member(tmp_path)
    _write_scripts(root, [{"name": "wt only", "steps": [
        {"action": "load_data"},
        {"action": "filter", "factor": "Genotype", "value": "wt"}]}],
        section="experiment_scripts")
    editor = _editor(root)              # as the Project's Edit scripts… opens it
    try:
        editor._level_combo.setCurrentText("Central experiment scripts")
        assert editor._level == "central"
        editor._canvas._select(1, editor._canvas.steps()[1])
        combo = editor._inspector._widgets["factor"]
        listed = [combo.itemText(i) for i in range(combo.count())]
        ## Gathered from the Project's members: no experiment is open here.
        assert {"Genotype", "Treatment"} <= set(listed)
        assert combo.currentText() == "Genotype"
        editor._inspector._widgets["value"].setText("mut")
        assert editor._canvas.steps()[1] == {
            "action": "filter", "factor": "Genotype", "value": "mut"}
    finally:
        _close(editor)


def test_editing_one_field_keeps_values_the_form_does_not_list(qapp, tmp_path):
    lone = make_experiment_dir(tmp_path / "lone")
    _write_scripts(lone, [{"name": "mine", "steps": [
        ## A factor the data file does not hold, and a key the step no longer
        ## declares (rmst's retired include_interactions).
        {"action": "filter", "factor": "Sex", "value": "f"},
        {"action": "rmst", "include_interactions": True, "tau": 5.0}]}])
    editor = _editor(lone)
    try:
        editor._canvas._select(0, editor._canvas.steps()[0])
        factor = editor._inspector._widgets["factor"]
        assert factor.currentText() == "Sex"
        ## A factor can be typed when the data file names none.
        assert factor.isEditable()
        editor._inspector._widgets["value"].setText("m")
        assert editor._canvas.steps()[0] == {
            "action": "filter", "factor": "Sex", "value": "m"}

        editor._canvas._select(1, editor._canvas.steps()[1])
        editor._inspector._widgets["tau"].setValue(7.0)
        assert editor._canvas.steps()[1] == {
            "action": "rmst", "include_interactions": True, "tau": 7.0}
    finally:
        _close(editor)


def test_a_choice_not_in_its_list_is_kept_until_another_is_picked(qapp, tmp_path):
    root = _project_with_member(tmp_path)
    _write_scripts(root, [{"name": "narrated", "steps": [
        {"action": "project_report", "provider": "gemini"}]}])
    editor = _editor(root)
    try:
        assert editor._level == "project"
        editor._canvas._select(0, editor._canvas.steps()[0])
        provider = editor._inspector._widgets["provider"]
        assert provider.currentText() == "gemini"
        editor._inspector._widgets["with_narrative"].setChecked(True)
        assert editor._canvas.steps()[0]["provider"] == "gemini"
        provider.setCurrentText("anthropic")
        assert editor._canvas.steps()[0]["provider"] == "anthropic"
    finally:
        _close(editor)


# ── D15: Save keeps what the editor could not list ────────────────────────

def test_save_keeps_a_script_with_no_name_and_an_entry_that_is_not_one(
        qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(editor_mod.QMessageBox, "information", lambda *a, **k: None)
    lone = make_experiment_dir(tmp_path / "lone")
    scripts = [{"name": "kept", "steps": [{"action": "run_analysis"}]},
               {"steps": [{"action": "run_analysis"}, {"action": "km_curves"}]},
               "run_analysis"]
    path = _write_scripts(lone, scripts)
    editor = _editor(lone)
    try:
        combo = editor._scripts_combo
        assert [combo.itemText(i) for i in range(combo.count())] == [
            "kept", "(unnamed)"]
        editor._save()
    finally:
        _close(editor)
    assert cfgmod.read_yaml(path)["scripts"] == scripts


# ── D16: a folder with no scripts is refused, never given a project.yaml ──

def test_a_folder_that_is_neither_project_nor_experiment_is_refused(qapp, tmp_path):
    bare = tmp_path / "bare"
    bare.mkdir()
    with pytest.raises(ValueError, match="neither a Project nor an experiment"):
        _editor(bare)
    assert not (bare / cfgmod.PROJECT_FILENAME).exists()


def test_the_hub_says_so_when_edit_scripts_has_no_scripts_to_edit(qapp, tmp_path):
    from pysurvanalysis.apps.hub import HubWindow

    _project_with_member(tmp_path / "batch")
    hub = HubWindow()
    warned = []
    hub._warn = warned.append
    try:
        hub._set_selection(tmp_path / "batch")     # a Batch folder, no experiment
        hub._action_open_script_editor()
        assert warned and "neither a Project nor an experiment" in warned[0]
        assert getattr(hub, "_script_editor", None) is None
    finally:
        hub.close()


# ── D17: the preview is what Save writes ──────────────────────────────────

def test_the_preview_is_what_save_writes(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(editor_mod.QMessageBox, "information", lambda *a, **k: None)
    root = _project_with_member(tmp_path)
    data = cfgmod.read_yaml(root / cfgmod.PROJECT_FILENAME)
    data["scripts"][0]["notes"] = "Every member — then the report, kept at 25 °C."
    cfgmod.write_yaml(root / cfgmod.PROJECT_FILENAME, data)
    editor = _editor(root)
    try:
        preview = editor._preview.toPlainText()
        assert "—" in preview and "°" in preview
        editor._save()
    finally:
        _close(editor)
    written = (root / cfgmod.PROJECT_FILENAME).read_text(encoding="utf-8")
    assert preview.strip() in written


# ── D25: two scripts of one name ──────────────────────────────────────────

def test_a_new_or_renamed_script_cannot_take_a_name_in_use(
        qapp, tmp_path, monkeypatch):
    warned = []
    monkeypatch.setattr(editor_mod.QMessageBox, "warning",
                        lambda *a, **k: warned.append(a[2]))
    editor = _editor(make_experiment_dir(tmp_path / "lone"))
    try:
        assert [s["name"] for s in editor._scripts] == ["Standard analysis"]

        def answer(text):
            monkeypatch.setattr(editor_mod.QInputDialog, "getText",
                                lambda *a, **k: (text, True))

        answer(" Standard analysis ")
        editor._new_script()
        assert [s["name"] for s in editor._scripts] == ["Standard analysis"]
        assert warned and "Standard analysis" in warned[-1]

        answer("Quick look")
        editor._new_script()
        warned.clear()
        answer("Standard analysis")
        editor._rename_active()
        assert [s["name"] for s in editor._scripts] == [
            "Standard analysis", "Quick look"]
        assert warned

        warned.clear()
        answer("Quick look")                   # its own name: nothing to refuse
        editor._rename_active()
        assert not warned
    finally:
        _close(editor)


def test_validate_names_two_scripts_of_one_name(qapp, tmp_path, monkeypatch):
    warned = []
    monkeypatch.setattr(editor_mod.QMessageBox, "warning",
                        lambda *a, **k: warned.append(a[2]))
    monkeypatch.setattr(editor_mod.QMessageBox, "information", lambda *a, **k: None)
    lone = make_experiment_dir(tmp_path / "lone")
    _write_scripts(lone, [{"name": "twice", "steps": [{"action": "run_analysis"}]},
                          {"name": "twice", "steps": [{"action": "load_data"}]}])
    editor = _editor(lone)
    try:
        editor._validate_active()
        assert warned and "twice" in warned[0]
    finally:
        _close(editor)


# ── D20: no import goes unused ────────────────────────────────────────────

def _unused_imports(path: Path) -> list[str]:
    """Names a module imports and never uses (a line marked ``noqa: F401``
    imports for its side effect)."""
    source = path.read_text(encoding="utf-8")
    lines = source.splitlines()
    tree = ast.parse(source)
    imported: dict[str, int] = {}
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Import, ast.ImportFrom)):
            continue
        if "noqa: F401" in lines[node.lineno - 1]:
            continue
        if isinstance(node, ast.ImportFrom) and node.module == "__future__":
            continue
        for alias in node.names:
            imported[(alias.asname or alias.name).split(".")[0]] = node.lineno
    used = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
    return sorted(name for name in imported if name not in used)


@pytest.mark.parametrize("module", [
    "script_editor/window.py", "script_editor/canvas.py",
    "script_editor/inspector.py", "apps/batch_preflight.py", "apps/hub.py"])
def test_no_import_goes_unused(module):
    assert _unused_imports(PACKAGE / module) == []
