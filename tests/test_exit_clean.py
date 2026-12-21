"""Every window pySurv opens from a command closes without a crash.

A window closed the normal way is hidden, not deleted, so it lived until the
``QApplication`` went, and PyQt then deleted it while walking sip's table of wrapped
objects: now and then the process ended in a segmentation fault (exit code 139) after
the event loop had returned 0, and the Lab Hub said the app closed with an error
(the Lab Hub's ``docs/EXIT_CRASH_PLAN.md``, EX-surv). Each entry point runs its event
loop through pyLabKit's ``labkit.gui_env.run_event_loop``, which deletes the windows
left behind before Python ends.
"""

from __future__ import annotations

import inspect
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PyQt6 import sip  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from pysurvanalysis.apps import config_editor, hub, plot_editor, qc_viewer  # noqa: E402

#: Each module whose ``main()`` runs an event loop: the commands ``pysurv`` and
#: ``pysurv-hub``, ``pysurv-qc``, ``pysurv-plots`` and ``pysurv-config``.
ENTRY_POINTS = (hub, qc_viewer, plot_editor, config_editor)


@pytest.mark.parametrize("module", ENTRY_POINTS, ids=lambda m: m.__name__)
def test_every_entry_point_runs_its_event_loop_through_pylabkit(module):
    source = inspect.getsource(module.main)
    assert "run_event_loop(app)" in source
    assert ".exec()" not in source
    from labkit.gui_env import run_event_loop

    assert module.run_event_loop is run_event_loop


def test_the_scripts_named_in_pyproject_are_the_entry_points_tested_here():
    """A command added later that runs an event loop is caught here."""
    import tomllib
    from pathlib import Path

    pyproject = Path(__file__).resolve().parents[1] / "pyproject.toml"
    scripts = tomllib.loads(pyproject.read_text(encoding="utf-8"))["project"]["scripts"]
    windows = {target.split(":")[0] for name, target in scripts.items()
               if name != "pysurvanalysis"}
    assert windows == {m.__name__ for m in ENTRY_POINTS}


@pytest.fixture
def no_event_loop(qapp, monkeypatch):
    """Start an entry point as a launcher would, with an event loop that returns at
    once, and no saved theme."""
    monkeypatch.setattr(QApplication, "exec", lambda *args: 0)
    monkeypatch.delenv("LABHUB_PERSON", raising=False)
    monkeypatch.setattr(sys, "excepthook", sys.excepthook)
    for module in ENTRY_POINTS:
        monkeypatch.setattr(module, "apply_saved_theme", lambda *args, **kwargs: None)
    return monkeypatch


def _opened(monkeypatch, module, name: str) -> list:
    """Record each *name* window *module*'s ``main()`` opens."""
    opened: list = []
    original = getattr(module, name)

    class Recorded(original):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            opened.append(self)

    Recorded.__name__ = original.__name__
    monkeypatch.setattr(module, name, Recorded)
    return opened


def test_the_about_editor_is_deleted_once_its_event_loop_returns(
        no_event_loop, tmp_path):
    opened = _opened(no_event_loop, config_editor, "ConfigEditorWindow")
    assert config_editor.main([str(tmp_path)]) == 0
    assert len(opened) == 1 and sip.isdeleted(opened[0])


def test_the_hub_is_deleted_once_its_event_loop_returns(no_event_loop, tmp_path):
    """The Hub takes the running ``QApplication``, as the other windows do: a second
    one, made beside the tests', crashed the run as it ended."""
    opened = _opened(no_event_loop, hub, "HubWindow")
    no_event_loop.setattr(sys, "argv", ["pysurv", str(tmp_path), "--person=scott"])
    with pytest.raises(SystemExit) as stopped:
        hub.main()
    assert stopped.value.code == 0
    assert len(opened) == 1 and sip.isdeleted(opened[0])


def test_the_qc_viewer_is_deleted_once_its_event_loop_returns(no_event_loop):
    opened = _opened(no_event_loop, qc_viewer, "QcViewerWindow")
    no_event_loop.setattr(sys, "argv", ["pysurv-qc"])
    with pytest.raises(SystemExit) as stopped:
        qc_viewer.main()
    assert stopped.value.code == 0
    assert len(opened) == 1 and sip.isdeleted(opened[0])


def test_the_plot_editor_is_deleted_once_its_event_loop_returns(no_event_loop, tmp_path):
    from tests.conftest import make_experiment_dir

    make_experiment_dir(tmp_path / "rep_a", minimal=True, n_per_cell=12)
    opened = _opened(no_event_loop, plot_editor, "PlotEditorWindow")
    no_event_loop.setattr(sys, "argv", ["pysurv-plots", str(tmp_path / "rep_a")])
    with pytest.raises(SystemExit) as stopped:
        plot_editor.main()
    assert stopped.value.code == 0
    assert len(opened) == 1 and sip.isdeleted(opened[0])


def test_the_event_loops_code_is_the_commands_exit_code(no_event_loop, tmp_path):
    no_event_loop.setattr(QApplication, "exec", lambda *args: 3)
    assert config_editor.main([str(tmp_path)]) == 3
    no_event_loop.setattr(sys, "argv", ["pysurv-qc"])
    with pytest.raises(SystemExit) as stopped:
        qc_viewer.main()
    assert stopped.value.code == 3
