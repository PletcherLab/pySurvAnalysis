"""What broke when a lab member ran pySurv on Windows or a Mac (the review of
2026-12-12) — each test would have caught its bug on Linux, where the suite
runs, except the one that needs a disk that ignores case, which runs only
where the temporary folder is on one (Windows, macOS).
"""

from __future__ import annotations

import os

import pytest

from pysurvanalysis import data_loader, exclusions
from pysurvanalysis.domain import Project, SurvivalExperiment, config as cfgmod, layout
from pysurvanalysis.domain import focus as focusmod
from pysurvanalysis.domain.experiment import ExperimentError
from pysurvanalysis.domain.focus import Focus
from pysurvanalysis.domain.project import ProjectError
from tests.conftest import FACTORIAL, make_experiment_dir, write_dlife_workbook

IS_ROOT = hasattr(os, "geteuid") and os.geteuid() == 0


# ── A Mac's ._ file beside a workbook ─────────────────────────────────────

def test_a_macs_appledouble_file_is_not_a_second_workbook(tmp_path):
    """macOS leaves ``._R.xlsx`` beside ``R.xlsx`` on a share or drive that
    cannot hold its metadata; Windows and Linux list it. The member was
    "ambiguous — 2 data files"."""
    member = tmp_path / "member"
    write_dlife_workbook(member / "data" / "R.xlsx")
    (member / "data" / "._R.xlsx").write_bytes(b"\x00\x05\x16\x07 AppleDouble")
    cfgmod.save_config(member, {"experiment_type": "standard_lifespan"})
    assert layout.classify(member).status == layout.OK
    assert SurvivalExperiment(member).data_file() == member / "data" / "R.xlsx"


# ── A CSV Excel saved on a Windows PC ─────────────────────────────────────

def test_a_csv_saved_by_excel_on_windows_is_read(tmp_path):
    """Excel's "CSV (Comma delimited)" is Windows-1252: one ``°`` in a level
    was a UnicodeDecodeError."""
    path = tmp_path / "cohort.csv"
    rows = ["Age,Event,Temp"] + [f"{10 + i},1,{t}" for i in range(6)
                                 for t in ("25°C", "18°C")]
    path.write_bytes(("\r\n".join(rows) + "\r\n").encode("cp1252"))
    frame, factors = data_loader.load_experiment(path)
    assert factors == ["Temp"] and set(frame["treatment"]) == {"25°C", "18°C"}
    design = focusmod.discover_design(path, {"format": "long"})
    assert design.levels["Temp"] == ("25°C", "18°C")


def test_a_utf8_csv_with_a_byte_order_mark_still_reads_as_utf8(tmp_path):
    path = tmp_path / "cohort.csv"
    path.write_bytes("Age,Event,Temp\n10,1,25 °C\n".encode("utf-8-sig"))
    frame = data_loader.read_csv(path)
    assert list(frame.columns) == ["Age", "Event", "Temp"]
    assert frame["Temp"].tolist() == ["25 °C"]


# ── A result file open in Excel ───────────────────────────────────────────

@pytest.mark.skipif(IS_ROOT, reason="root writes a read-only file")
def test_a_result_open_in_excel_stops_the_run_before_anything_is_written(tmp_path):
    """Windows will not let a file Excel has open be written. The run found
    out at that table: the ones before it new, the rest and the Run Summary
    the last run's. A read-only file stands in for Excel's lock here."""
    directory = make_experiment_dir(tmp_path / "locked")
    experiment = SurvivalExperiment(directory)
    experiment.run_analysis()
    outs = experiment.outputs(FACTORIAL)
    locked = outs.data("median_survival")
    before = {p: p.stat().st_mtime_ns for p in outs.root.rglob("*") if p.is_file()}
    locked.chmod(0o444)
    try:
        with pytest.raises(PermissionError) as err:
            experiment.run_analysis()
    finally:
        locked.chmod(0o644)
    message = str(err.value)
    assert locked.name in message and "Excel" in message
    assert message.startswith("Nothing was written")
    after = {p: p.stat().st_mtime_ns for p in outs.root.rglob("*") if p.is_file()}
    assert after == before


def test_the_qc_viewer_keeps_its_clicks_when_the_exclusions_file_is_locked(
        qapp, tmp_path, monkeypatch):
    """Saving to a ``remove_chambers.csv`` open in Excel raised in a slot: a
    viewer started on its own closed, and the chambers clicked were lost."""
    from PyQt6.QtWidgets import QInputDialog, QMessageBox

    from pysurvanalysis.apps.qc_viewer import QcViewerWindow

    directory = tmp_path / "qc"
    write_dlife_workbook(directory / "data" / "R.xlsx")
    cfgmod.save_config(directory, {"experiment_type": "standard_lifespan",
                                   "exclusions": {"group": "strict"}})
    exclusions.write_exclusions(directory, "strict", [1])
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning",
                        staticmethod(lambda *a, **k: warnings.append(a[2])))

    def locked(*_a, **_k):
        raise PermissionError(13, "Permission denied",
                              str(exclusions.exclusions_path(directory)))

    viewer = QcViewerWindow(str(directory))
    try:
        viewer._on_panel_toggle(2, True)                      # an unsaved click
        monkeypatch.setattr(exclusions, "write_exclusions", locked)
        viewer._ask_unsaved = lambda: "save"
        assert viewer._settle_unsaved() is False              # stay, not lose it
        assert viewer._excluded == {1, 2} and viewer._dirty()
        assert "close it and save again" in warnings[-1]

        monkeypatch.setattr(QInputDialog, "getText",
                            staticmethod(lambda *a, **k: ("strict", True)))
        viewer._save_exclusions()                             # no exception
        assert len(warnings) == 2 and viewer._dirty()
    finally:
        viewer._saved = set(viewer._excluded)
        viewer.close()
    assert exclusions.chambers_for_group(directory, "strict") == {1}


# ── Names that differ only in case ────────────────────────────────────────

def test_two_focuses_whose_folders_differ_only_in_case_are_refused(tmp_path):
    """``analysis/Males/`` and ``analysis/males/`` are one folder on Windows
    and macOS: the two Focuses' results overwrote each other."""
    factors = {"Genotype": ["wt", "mut"], "Treatment": ["ctrl", "drug"]}
    problems = focusmod.validate_focus_block(
        {"focuses": {"Males": {"factors": factors}, "males": {"factors": factors}}})
    assert any("same output directory" in p for p in problems)

    experiment = SurvivalExperiment(make_experiment_dir(tmp_path / "case"))
    [focus] = experiment.focuses()
    with pytest.raises(ExperimentError, match="same output directory"):
        experiment.save_focuses([focus, focus.copy(name=FACTORIAL.upper())])
    experiment.save_focuses([focus, Focus("Other", dict(factors))])
    with pytest.raises(ExperimentError, match="already writes to"):
        experiment.rename_focus("Other", FACTORIAL.lower())


def _ignores_case(folder) -> bool:
    probe = folder / "Case_Probe"
    probe.mkdir()
    try:
        return (folder / "case_probe").exists()
    finally:
        probe.rmdir()


def test_a_focus_renamed_only_in_case_takes_its_results_along(tmp_path):
    """On a Mac the rename was refused ("analysis/Main/ already exists"); on
    Windows the folder and files kept their old capitals, which Linux then
    read as another Focus's orphaned results."""
    if not _ignores_case(tmp_path):
        pytest.skip("needs a disk that ignores case (Windows, macOS)")
    directory = make_experiment_dir(tmp_path / "ren", focus="main")
    experiment = SurvivalExperiment(directory)
    experiment.run_analysis()
    experiment.rename_focus("main", "Main")
    assert "Main" in os.listdir(directory / "analysis")
    outs = experiment.outputs("Main")
    assert outs.data("lifetables").name in os.listdir(outs.data_dir)
    assert experiment.orphaned_results() == []


# ── A member's folder name Windows cannot hold ────────────────────────────

@pytest.mark.parametrize("name", ["rep:1", "a|b", "why?", "dose*2", 'say "hi"',
                                  "back\\slash", "trailing.", "trailing ",
                                  "CON", "nul.txt", "Com1"])
def test_a_new_members_name_must_be_one_windows_can_hold(project, name):
    ## On Windows a colon or a backslash is refused one step earlier, as a
    ## drive or a separator.
    with pytest.raises(ProjectError, match="Windows|single folder name"):
        project.member_dir(name)
    with pytest.raises(ProjectError, match="Windows|single folder name"):
        project.add_member(name)
    assert not os.path.lexists(project.directory / name)


@pytest.mark.skipif(os.name == "nt", reason="Windows cannot make the folder")
def test_a_folder_already_on_disk_is_taken_as_it_is(project):
    """Initialize existing directory… on a folder made before: refusing it
    would hide it, and renaming it is the person's call."""
    (project.directory / "rep:old").mkdir()
    assert project.member_dir("rep:old") == project.directory / "rep:old"
    assert project.member_dir("Console") == project.directory / "Console"


@pytest.mark.skipif(os.name == "nt", reason="Windows cannot make the file")
def test_a_workbook_named_with_a_colon_is_refused_before_anything_is_copied(
        tmp_path):
    """A Mac shows ``/`` in a file name for the ``:`` it stores, so a workbook
    named "Females/20x" in the Finder is ``Females:20x.xlsx`` on disk."""
    project = Project.create(tmp_path / "proj", name="P")
    book = write_dlife_workbook(tmp_path / "Females:20x.xlsx")
    with pytest.raises(ProjectError, match="Windows does not allow :"):
        project.reference_data_file(book)
    with pytest.raises(ProjectError, match="Windows does not allow :"):
        project.adopt_data_file(book)
    assert sorted(p.name for p in project.directory.iterdir()) == ["project.yaml"]


# ── The command line's output in a file on Windows ────────────────────────

def _ansi_streams(monkeypatch):
    import io
    import sys

    streams = [io.TextIOWrapper(io.BytesIO(), encoding="cp1252", newline="\n")
               for _ in range(2)]
    monkeypatch.setattr(sys, "stdout", streams[0])
    monkeypatch.setattr(sys, "stderr", streams[1])
    return streams


def test_the_command_line_prints_utf8_into_a_file_on_windows(monkeypatch):
    """Windows writes a redirected output in Windows-1252, which has no ``→``
    or ``─``: ``pysurvanalysis run … > log.txt`` stopped at the first one."""
    from pysurvanalysis import cli

    monkeypatch.delenv("PYTHONIOENCODING", raising=False)
    out, _err = _ansi_streams(monkeypatch)
    cli._utf8_output()
    print("  data_file: a.xlsx → b.xlsx  ── Focus 'Main' ──")
    out.flush()
    assert out.buffer.getvalue().decode("utf-8") == \
        "  data_file: a.xlsx → b.xlsx  ── Focus 'Main' ──\n"


def test_an_encoding_the_person_chose_is_left_alone(monkeypatch):
    from pysurvanalysis import cli

    monkeypatch.setenv("PYTHONIOENCODING", "cp1252")
    out, err = _ansi_streams(monkeypatch)
    cli._utf8_output()
    assert out.encoding == err.encoding == "cp1252"


# ── Moving files Excel has open ───────────────────────────────────────────

def test_a_focus_folder_that_cannot_be_renamed_is_left_whole(tmp_path, monkeypatch):
    """On Windows a folder holding a file open in Excel cannot be renamed:
    shutil.move then copied it and deleted what it could of the original,
    leaving neither Focus's results whole."""
    from pysurvanalysis.domain import experiment as experiment_mod

    directory = make_experiment_dir(tmp_path / "ren")
    experiment = SurvivalExperiment(directory)
    experiment.run_analysis()
    old = experiment.focus_dir(FACTORIAL)
    before = sorted(p.relative_to(old) for p in old.rglob("*"))
    real_rename = os.rename

    def windows_rename(src, dst, *a, **k):
        if os.path.normpath(str(src)) == os.path.normpath(str(old)):
            raise PermissionError(13, "Access is denied", str(src))
        return real_rename(src, dst, *a, **k)

    monkeypatch.setattr(experiment_mod.os, "rename", windows_rename)
    with pytest.raises(ExperimentError, match="open in Excel"):
        experiment.rename_focus(FACTORIAL, "Main")
    monkeypatch.undo()
    assert sorted(p.relative_to(old) for p in old.rglob("*")) == before
    assert not (directory / "analysis" / "Main").exists()
    assert [f.name for f in SurvivalExperiment(directory).focuses()] == [FACTORIAL]


@pytest.mark.skipif(IS_ROOT, reason="root writes a read-only file")
def test_a_workbook_open_in_excel_is_not_moved_into_a_member(tmp_path, monkeypatch):
    """Add experiment… moves a workbook loose in the Project into a member. On
    Windows one open in Excel cannot be moved: it was copied, the original
    stayed, and the Project held it twice. A read-only file stands in for
    Excel's lock."""
    from pysurvanalysis.domain import project as project_mod

    monkeypatch.setattr(project_mod, "_WINDOWS", True)
    project = Project.create(tmp_path / "proj", name="P")
    book = write_dlife_workbook(project.directory / "loose" / "cohort_a.xlsx")
    book.chmod(0o444)
    try:
        with pytest.raises(ProjectError, match="Close it in Excel"):
            project.adopt_data_file(book)
    finally:
        book.chmod(0o644)
    assert book.is_file() and not (project.directory / "cohort_a").exists()
    project.adopt_data_file(book)                             # once it is closed
    assert not book.exists()
    assert (project.directory / "cohort_a" / "data" / "cohort_a.xlsx").is_file()

