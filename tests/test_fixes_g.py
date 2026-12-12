"""Fixes carried from the sister apps on 2026-12-10 (the Lab Hub's shared-shell
plan, phase 0) — each test would have caught its bug.

The worker and the zoom views are pyLabKit's now, and their own tests are the
library's (``tests/test_worker.py``, ``tests/test_zoom.py``); what stays here
is the Hub's use of the worker. Qt runs offscreen and no test waits on a modal.
"""

from __future__ import annotations

import copy
import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

pytest.importorskip("PyQt6")

import matplotlib.pyplot as plt  # noqa: E402


# ---------------------------------------------------------------------------
# The Hub's task worker, and the Hub waits for it on close
# ---------------------------------------------------------------------------

def _wait_for(hub, qapp) -> None:
    worker = hub._worker
    assert worker is not None and worker.wait(10_000)
    qapp.processEvents()


def test_a_task_s_prints_reach_the_log_and_its_figures_the_dock(qapp):
    """The Hub's worker (pyLabKit's ``labkit.worker``, whose own tests cover the
    routing) is started with figures on: a task that returns figures has each one
    shown as a tab, and the line under it says the task is complete."""
    from pysurvanalysis.apps.hub import HubWindow

    hub = HubWindow()
    try:
        figure = plt.figure()
        tabs = hub._plots.count()
        hub._spawn("draw", lambda: print("from the task") or [("a curve", figure)])
        _wait_for(hub, qapp)
        text = hub._log.toPlainText()
        assert "from the task" in text
        assert "✔ draw complete." in text
        assert hub._plots.count() == tabs + 1
        assert hub._plots.tabText(hub._plots.count() - 1) == "a curve"
    finally:
        hub.close()


def test_a_task_that_fails_puts_its_traceback_in_the_log(qapp):
    from pysurvanalysis.apps.hub import HubWindow

    def _fail():
        raise ValueError("the census is short")

    hub = HubWindow()
    try:
        hub._spawn("draw", _fail)
        _wait_for(hub, qapp)
        text = hub._log.toPlainText()
        assert "ValueError: the census is short" in text
        ## The line says why (the review of 2026-12-12), so the person need
        ## not read the traceback to know.
        assert ("✘ draw failed: the census is short — see the log above for "
                "details.") in text
    finally:
        hub.close()


def test_closing_the_hub_waits_for_a_running_task(qapp, analysed_project):
    """Closing the Hub mid-task destroyed a running QThread, which Qt answers
    by aborting the process."""
    from pysurvanalysis import report_events
    from pysurvanalysis.apps.hub import HubWindow

    project, _results = analysed_project
    hub = HubWindow(str(project.directory))
    listeners = list(report_events._listeners)
    hub._spawn("slow", lambda: time.sleep(0.3) or "done")
    worker = hub._worker
    assert worker is not None and worker.isRunning()

    hub.close()

    assert not worker.isRunning(), "the Hub closed with its task still running"
    ## The worker's signals are blocked while the Hub waits, so its
    ## `finished` cannot remove the report listener: the close does.
    assert report_events._listeners == listeners


# ---------------------------------------------------------------------------
# A PDF report that fails says so
# ---------------------------------------------------------------------------

def _result_writing_into(analysed_project, directory):
    """rep_a's result, its report redirected into *directory* — the session
    project's own report stays as it is."""
    from pysurvanalysis.domain.focus import FocusOutputs

    _project, results = analysed_project
    result = copy.copy(results["rep_a"])
    result.outputs = FocusOutputs.at(directory, result.focus)
    return result


@pytest.fixture
def failing_pdf(monkeypatch):
    from pysurvanalysis import report_builder

    real = report_builder.render

    def _render(report, path, backend="reportlab"):
        if backend == "reportlab":
            raise RuntimeError("no font for the page")
        return real(report, path, backend=backend)

    monkeypatch.setattr(report_builder, "render", _render)


def test_a_pdf_that_fails_is_logged_and_the_markdown_still_written(
        analysed_project, tmp_path, failing_pdf):
    """`except Exception: pass` dropped the failure: the run said nothing and
    the folder simply had no PDF."""
    from pysurvanalysis import report_builder

    lines: list[str] = []
    written = report_builder.write_experiment_report(
        _result_writing_into(analysed_project, tmp_path), tmp_path, log=lines.append)

    assert "pdf" not in written
    assert written["md"].is_file()
    assert any("could not be written" in line and "no font for the page" in line
               for line in lines), lines


def test_a_pdf_that_fails_with_no_log_is_printed(analysed_project, tmp_path,
                                                failing_pdf, capsys):
    """With no log the failure is printed, which the Hub's worker routes to its
    log — never passed over."""
    from pysurvanalysis import report_builder

    report_builder.write_experiment_report(
        _result_writing_into(analysed_project, tmp_path), tmp_path)

    assert "could not be written" in capsys.readouterr().out
