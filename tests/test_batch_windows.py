"""The Batch panel and the Batch preflight.

The Lab Hub's batch plan (`docs/BATCH_SCRIPTING_PLAN.md`, work package BS-A6)
fixes pySurv's D10, D22 and D24 from its audit (`docs/batch-audit/pysurv.md`
there). Each test here failed before its fix.
"""

from __future__ import annotations

import os
import threading
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

pytest.importorskip("PyQt6")

from PyQt6.QtWidgets import QCheckBox, QDialog  # noqa: E402

from pysurvanalysis.domain import Project, config as cfgmod  # noqa: E402

from conftest import make_experiment_dir  # noqa: E402


def _project(root, *members, scripts=None):
    Project.create(root, name=root.name)
    for name in members or ("m1",):
        make_experiment_dir(root / name, minimal=True, n_per_cell=6)
    if scripts is not None:
        data = cfgmod.read_yaml(root / cfgmod.PROJECT_FILENAME)
        data["scripts"] = scripts
        cfgmod.write_yaml(root / cfgmod.PROJECT_FILENAME, data)
    return root


def _rows(dialog):
    tree = dialog._tree
    return {tree.topLevelItem(i).text(0): tree.topLevelItem(i)
            for i in range(tree.topLevelItemCount())}


def _children(item):
    return [item.child(i) for i in range(item.childCount())]


def _hub_on(qapp, folder):
    from pysurvanalysis.apps.hub import HubWindow

    hub = HubWindow()
    hub._warned = []
    hub._warn = hub._warned.append
    hub._set_selection(folder)
    hub._refresh_all()
    return hub


# ── D22: the preflight checks the script each Project will run ────────────

def test_the_preflight_flags_a_project_whose_script_cannot_start(qapp, tmp_path):
    from pysurvanalysis.apps.batch_preflight import BatchPreflightDialog

    _project(tmp_path / "Good")
    ## An experiment action at the Project level: the script refuses to start.
    _project(tmp_path / "Bad", scripts=[
        {"name": "batch", "steps": [{"action": "run_analysis"}]}])
    dialog = BatchPreflightDialog(None, tmp_path)
    try:
        rows = _rows(dialog)
        assert rows["Good"].text(2) == "ok"
        assert "script" in rows["Bad"].text(2)
        ## It could only fail, so it starts unchecked, like a Project with
        ## nothing usable; the user may still check it.
        assert dialog.selected_keys == ["Good"]
        details = [child.toolTip(2) for child in _children(rows["Bad"])]
        assert any("run_analysis" in text for text in details), details
        assert "script" in dialog._heading.text()
    finally:
        dialog.close()


def test_the_preflight_checks_the_script_the_run_will_use(qapp, tmp_path):
    from pysurvanalysis.apps.batch_preflight import BatchPreflightDialog

    _project(tmp_path / "Only")
    dialog = BatchPreflightDialog(None, tmp_path, script="No such script")
    try:
        row = _rows(dialog)["Only"]
        assert "script" in row.text(2)
        assert any("No such script" in child.toolTip(2) for child in _children(row))
        assert dialog.selected_keys == []
    finally:
        dialog.close()
    ## A built-in resolves everywhere.
    dialog = BatchPreflightDialog(None, tmp_path, script="Standard pipeline")
    try:
        assert _rows(dialog)["Only"].text(2) == "ok"
    finally:
        dialog.close()


def test_the_preflight_names_a_member_without_the_experiment_script(qapp, tmp_path):
    from pysurvanalysis.apps.batch_preflight import BatchPreflightDialog

    root = _project(tmp_path / "P", "m1", "m2", scripts=[
        {"name": "batch", "steps": [
            {"action": "run_in_experiments", "script": "Quick look"}]}])
    config = cfgmod.load_config(root / "m1")
    config["scripts"] = [{"name": "Quick look", "steps": [{"action": "run_analysis"}]}]
    cfgmod.save_config(root / "m1", config)
    dialog = BatchPreflightDialog(None, tmp_path)
    try:
        row = _rows(dialog)["P"]
        children = _children(row)
        assert [child.text(0) for child in children] == ["m2 · Quick look"]
        assert "no Experiment Script named 'Quick look'" in children[0].toolTip(2)
        ## m1 still runs: the Project stays in the run.
        assert dialog.selected_keys == ["P"]
    finally:
        dialog.close()


def test_run_batch_reviews_the_script_the_picker_names(qapp, tmp_path, monkeypatch):
    from pysurvanalysis.apps import hub as hub_mod

    _project(tmp_path / "ProjA")
    seen = {}

    class _Cancelled(hub_mod.BatchPreflightDialog):
        def __init__(self, *args, **kwargs):
            seen.update(kwargs)
            super().__init__(*args, **kwargs)

        def exec(self):
            return QDialog.DialogCode.Rejected

    monkeypatch.setattr(hub_mod, "BatchPreflightDialog", _Cancelled)
    hub = _hub_on(qapp, tmp_path)
    try:
        picker = hub._batch_script
        picker.setCurrentIndex(picker.findText("Standard pipeline"))
        hub._action_run_batch()
        assert seen.get("script") == "Standard pipeline"
        picker.setCurrentIndex(0)                 # each Project's own
        hub._action_run_batch()
        assert seen.get("script") is None
    finally:
        hub.close()


# ── D24: the Batch's controls are off while a Batch Run goes ──────────────

class _Finished:
    def summary(self) -> str:
        return "Batch run: done."


def test_the_batch_controls_are_off_while_a_batch_runs(qapp, tmp_path, monkeypatch):
    from pysurvanalysis.apps import hub as hub_mod

    _project(tmp_path / "ProjA")

    class _Accepted(hub_mod.BatchPreflightDialog):
        def exec(self):
            return QDialog.DialogCode.Accepted

    monkeypatch.setattr(hub_mod, "BatchPreflightDialog", _Accepted)
    hub = _hub_on(qapp, tmp_path)
    controls = (hub._btn_batch_rescan, hub._batch_script, hub._batch_table)
    release = threading.Event()

    def held_run(script_name=None, log=None, project_names=None):
        release.wait(30)
        return _Finished()

    try:
        assert all(widget.isEnabled() for widget in controls)
        hub._batch.run = held_run
        hub._action_run_batch()
        try:
            assert hub._worker is not None and hub._worker.isRunning()
            ## Rescan and the picker change the Batch the run is reading.
            assert not any(widget.isEnabled() for widget in controls)
            hub._refresh_all()                    # as any other click does
            assert not any(widget.isEnabled() for widget in controls)
        finally:
            release.set()
            hub._worker.wait(30_000)
        deadline = time.monotonic() + 10
        while not hub._btn_batch_rescan.isEnabled() and time.monotonic() < deadline:
            qapp.processEvents()
            time.sleep(0.01)
        assert all(widget.isEnabled() for widget in controls)
    finally:
        release.set()
        hub.close()


# ── D10: the suppress-tabs box did nothing, and is gone ───────────────────

def test_the_batch_panel_has_no_suppress_tabs_box(qapp, tmp_path):
    from pysurvanalysis.help import pages

    _project(tmp_path / "ProjA")
    hub = _hub_on(qapp, tmp_path)
    try:
        assert not hasattr(hub, "_chk_suppress_tabs")
        assert not [box for box in hub.findChildren(QCheckBox)
                    if "Suppress plot tabs" in box.text()]
    finally:
        hub.close()
    for topic in ("batch-panel", "hub"):
        text = pages.page_path(topic).read_text(encoding="utf-8")
        assert "Suppress plot tabs" not in text, topic
        assert "suppress-tabs" not in text, topic
