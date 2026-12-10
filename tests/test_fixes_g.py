"""Fixes carried from the sister apps on 2026-12-10 (the Lab Hub's shared-shell
plan, phase 0) — each test would have caught its bug.

The worker and zoom tests follow PyTrackingAnalysis's own
(``tests/test_hub_and_widgets.py``), which pinned the same fixes there. Qt runs
offscreen and no test waits on a modal.
"""

from __future__ import annotations

import copy
import os
import sys
import threading
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

pytest.importorskip("PyQt6")

import matplotlib.pyplot as plt  # noqa: E402
from PyQt6.QtCore import QPoint  # noqa: E402


# ---------------------------------------------------------------------------
# The task worker routes output per thread, and the Hub waits for it on close
# ---------------------------------------------------------------------------

class _Sink:
    def __init__(self):
        self.parts: list[str] = []

    def write(self, text):
        self.parts.append(text)
        return len(text)

    def flush(self):
        pass


def test_worker_output_does_not_steal_main_thread_prints(qapp, capsys):
    """redirect_stdout rebound sys.stdout process-wide from the worker thread,
    so whatever the GUI thread printed during a task went into the task's log."""
    from pysurvanalysis.apps.common import route_output

    sink = _Sink()
    started = threading.Event()
    release = threading.Event()

    def _hold():
        with route_output(sink):
            started.set()
            print("from the worker")
            release.wait(5)

    thread = threading.Thread(target=_hold)
    thread.start()
    started.wait(5)
    try:
        print("from the main thread")
    finally:
        release.set()
        thread.join(5)

    assert "from the worker" in "".join(sink.parts)
    assert "from the main thread" not in "".join(sink.parts)
    assert "from the main thread" in capsys.readouterr().out


def test_a_task_s_prints_reach_the_log_and_its_figures_still_reach_the_dock(qapp):
    """The router replaced the redirect without losing ``figure_ready``, which
    the sister apps' worker does not have."""
    from pysurvanalysis.apps.common import TaskWorker

    figure = plt.figure()
    stdout, stderr = sys.stdout, sys.stderr
    worker = TaskWorker("draw", lambda: print("from the task") or [("a curve", figure)])
    logged: list[str] = []
    shown: list = []
    done: list[str] = []
    worker.log_text.connect(logged.append)
    worker.figure_ready.connect(lambda title, fig: shown.append((title, fig)))
    worker.finished_ok.connect(done.append)
    worker.start()
    assert worker.wait(10_000)
    qapp.processEvents()
    plt.close(figure)

    assert "from the task" in "".join(logged)
    assert shown == [("a curve", figure)]
    assert done == ["draw complete."]
    assert sys.stdout is stdout and sys.stderr is stderr, "the router was left installed"


def test_shutdown_worker_waits_for_a_running_thread(qapp):
    from pysurvanalysis.apps.common import TaskWorker, shutdown_worker

    worker = TaskWorker("slow", lambda: time.sleep(0.2) or "done")
    worker.start()
    assert shutdown_worker(worker) is True
    assert not worker.isRunning(), "the thread was still running after the wait"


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


def test_overlapping_captures_restore_plt_show(qapp):
    """The naive save/restore pair left plt.show pointing at a dead capture."""
    from pysurvanalysis.apps.common import capture_figures

    pristine = plt.show
    with capture_figures() as outer:
        with capture_figures() as inner:
            fig = plt.figure()
            plt.show()
            assert inner and not outer
        plt.show()
        assert len(outer) == 1
    plt.close(fig)

    assert plt.show is pristine


def test_a_capture_in_another_thread_does_not_steal_figures(qapp):
    from pysurvanalysis.apps.common import capture_figures

    pristine = plt.show
    started = threading.Event()
    release = threading.Event()

    def _hold():
        with capture_figures():
            started.set()
            release.wait(5)

    thread = threading.Thread(target=_hold)
    thread.start()
    started.wait(5)
    try:
        with capture_figures() as mine:
            fig = plt.figure()
            plt.show()
        assert len(mine) == 1
        plt.close(fig)
    finally:
        release.set()
        thread.join(5)

    assert plt.show is pristine, "plt.show was left corrupted"


# ---------------------------------------------------------------------------
# Zooming below 100% keeps the point under the pointer
# ---------------------------------------------------------------------------

def test_zoom_anchoring_below_100_percent(qapp, tmp_path):
    """max(1.0, zoom) clamped the denominator, breaking the anchor when zoomed
    out — and Fit, where every image opens, is routinely ~0.3."""
    from PyQt6.QtGui import QColor, QImage

    from pysurvanalysis.ui.zoom import ZoomableImageView

    png = tmp_path / "figure.png"
    image = QImage(800, 600, QImage.Format.Format_RGB32)
    image.fill(QColor("white"))
    assert image.save(str(png))

    view = ZoomableImageView(png)
    view._zoom = 0.25
    view._fit = False
    scroll = view._scroll
    scroll.horizontalScrollBar().setRange(0, 10_000)
    scroll.verticalScrollBar().setRange(0, 10_000)
    scroll.horizontalScrollBar().setValue(400)
    scroll.verticalScrollBar().setValue(400)
    anchor = QPoint(100, 100)

    # The image point under the cursor, computed the way zoom_by must.
    expected_x = (400 + anchor.x()) / 0.25
    view.zoom_by(2.0, anchor=anchor)

    assert view._zoom == pytest.approx(0.5)
    assert scroll.horizontalScrollBar().value() == pytest.approx(
        int(expected_x * view._zoom - anchor.x()), abs=1
    )
    view.deleteLater()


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
