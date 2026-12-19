"""The About Editor's Design tab for a DAM recording (ADR-0016): the factors,
levels and tubes typed there, written as ``dam_design.csv``. No test opens a
modal: every question the window can ask goes through a method replaced."""

from __future__ import annotations

from pathlib import Path

import pytest

from pysurvanalysis import dam
from pysurvanalysis.domain import config as cfgmod

from tests.dam_fixtures import TUBES, write_recording


@pytest.fixture
def editors(qapp):
    from pysurvanalysis.apps.config_editor import ConfigEditorWindow

    opened: list = []

    def _open(directory=None):
        window = ConfigEditorWindow(directory)
        window._confirm_discard = lambda: True
        opened.append(window)
        return window

    yield _open
    for window in opened:
        window._confirm_discard = lambda: True
        window.close()


@pytest.fixture
def warnings(monkeypatch):
    """What the window would have warned about, instead of a modal."""
    from PyQt6.QtWidgets import QMessageBox

    said: list[str] = []
    monkeypatch.setattr(QMessageBox, "warning",
                        staticmethod(lambda _parent, _title, text, *a, **k: said.append(text)))
    return said


def _undesigned(tmp_path) -> Path:
    """A recording's folder: two monitors' files in ``data/``, no design."""
    write_recording(tmp_path / "R-1" / "data", design=False)
    return tmp_path / "R-1"


def test_a_recording_with_a_design_shows_it_for_editing(editors, tmp_path):
    write_recording(tmp_path / "R-1" / "data")
    window = editors(tmp_path / "R-1")
    editor = window.dam_editor
    assert window.design_stack.currentWidget() is editor
    assert editor.files_label.text() == "Monitor files: Monitor2.txt, Monitor16.txt"
    assert [editor.monitor_combo.itemData(i) for i in range(editor.monitor_combo.count())] == [2, 16]
    assert editor.design().tubes == {k: (s, g) for k, (s, g, _l) in TUBES.items()}
    assert window.about_form.kinds() == {"Sex": "", "Genotype": ""}
    combo = editor.tubes_table.cellWidget(4, 2)          # monitor 2, tube 5, Genotype
    assert combo.currentText() == "nsyb"
    assert not window.is_dirty()


def test_a_recording_without_a_design_is_typed_and_saved(editors, tmp_path):
    folder = _undesigned(tmp_path)
    window = editors(folder)
    editor = window.dam_editor
    assert "No dam_design.csv" in editor.notice.text()
    assert window.about_form.kinds() == {}

    editor.add_factor("Sex", ["m", "f"])
    editor.add_factor("Genotype", ["fic", "nsyb", "NsybFic"])
    editor.assign(2, 1, 10, ["m", "fic"])
    editor.assign(2, 11, 20, ["m", "nsyb"])
    editor.assign(16, 1, 10, ["f", "NsybFic"])
    assert window.is_dirty()
    ## The About's rows follow the levels the tubes hold.
    assert list(window.about_form.meanings()) == [
        ("Sex", "m"), ("Sex", "f"), ("Genotype", "fic"), ("Genotype", "nsyb"),
        ("Genotype", "NsybFic")]

    assert window.save()
    design = dam.read_design(folder / "data")
    assert len(design.tubes) == 30
    assert design.tubes[(16, 3)] == ("f", "NsybFic")
    assert not window.is_dirty()
    ## The About was untouched, so no config was written for it.
    assert not (folder / cfgmod.CONFIG_FILENAME).exists()


def test_a_range_of_tubes_is_emptied(editors, tmp_path):
    write_recording(tmp_path / "R-1" / "data")
    editor = editors(tmp_path / "R-1").dam_editor
    editor.monitor_combo.setCurrentIndex(0)
    editor.first_tube.setValue(1)
    editor.last_tube.setValue(4)
    editor._clear_range()
    assert not {(2, c) for c in range(1, 5)} & set(editor.design().tubes)


def test_renaming_a_level_renames_it_in_every_tube(editors, tmp_path):
    write_recording(tmp_path / "R-1" / "data")
    editor = editors(tmp_path / "R-1").dam_editor
    editor.factors_table.item(1, 1).setText("fic, Nsyb")
    tubes = editor.design().tubes
    assert tubes[(2, 5)] == ("m", "Nsyb")
    assert tubes[(2, 1)] == ("m", "fic")
    ## A level dropped leaves its tubes blank for that factor.
    editor.factors_table.item(1, 1).setText("fic")
    assert editor.design().tubes[(2, 5)] == ("m", None)


def test_a_fly_needs_a_level_of_every_factor_and_an_empty_tube_none(editors, tmp_path,
                                                                     warnings):
    """Every tube is a fly with a level of every factor, or empty with none."""
    from pysurvanalysis.apps.dam_design_editor import A_FLY, NO_FLY

    write_recording(tmp_path / "R-1" / "data")
    window = editors(tmp_path / "R-1")
    editor = window.dam_editor
    editor.add_factor("Diet", ["none", "sugar"])
    assert editor.holds(2, 1) == f"{A_FLY}: choose Diet"
    assert editor.holds(2, 20) == NO_FLY
    assert "no level of Diet" in " ".join(editor.problems())
    assert not window.save()
    assert "no level of Diet" in warnings[0]
    assert (tmp_path / "R-1" / "data" / "dam_design.csv").read_text().startswith(
        "DAM,Channel,Sex,Genotype\n")                  # untouched

    editor.assign(2, 1, 32, ["m", "fic", "none"])    # every tube a fly...
    editor.assign(2, 20, 32, [None, None, None])     # ...then 20-32 empty
    for monitor, channel in editor.design().tubes:
        if monitor == 16:
            editor.set_tube(16, channel, 2, "sugar")
    assert editor.holds(2, 1) == A_FLY
    assert editor.holds(2, 20) == NO_FLY
    status = editor.tubes_table.item(19, editor.tubes_table.columnCount() - 1)
    assert status.text() == NO_FLY
    assert editor.problems() == []
    assert window.save()
    rows = (tmp_path / "R-1" / "data" / "dam_design.csv").read_text().splitlines()
    assert rows[0] == "DAM,Channel,Sex,Genotype,Diet"
    assert len(rows) == 1 + 19 + sum(1 for m, _ in TUBES if m == 16)
    assert all(cell for row in rows for cell in row.split(","))   # no blank cell


def test_a_design_with_something_to_fix_is_not_saved(editors, tmp_path, warnings):
    folder = _undesigned(tmp_path)
    window = editors(folder)
    window.dam_editor.add_factor("Sex", [])
    assert not window.save()
    assert "no levels" in warnings[0] or "No tube" in warnings[0]
    assert not (folder / "data" / dam.DESIGN_FILENAME).exists()


def test_a_design_file_that_cannot_be_read_is_never_overwritten(editors, tmp_path):
    write_recording(tmp_path / "R-1" / "data")
    bad = tmp_path / "R-1" / "data" / dam.DESIGN_FILENAME
    bad.write_text("DAM,Channel,Sex\n2,99,m\n")
    window = editors(tmp_path / "R-1")
    editor = window.dam_editor
    assert "channels 1 to 32" in editor.notice.text()
    assert not editor.factors_table.isEnabled()
    assert not editor.assign_button.isEnabled()
    window.about_form.title.setText("Starved")
    assert window.save()
    assert bad.read_text() == "DAM,Channel,Sex\n2,99,m\n"


def test_a_design_changed_on_disk_is_asked_about(editors, tmp_path, monkeypatch):
    from PyQt6.QtWidgets import QMessageBox

    write_recording(tmp_path / "R-1" / "data")
    window = editors(tmp_path / "R-1")
    window.dam_editor.assign(2, 9, 9, ["m", "fic"])
    path = tmp_path / "R-1" / "data" / dam.DESIGN_FILENAME
    path.write_text(path.read_text() + "16,30,f,fic\n")
    monkeypatch.setattr(QMessageBox, "question", staticmethod(
        lambda *a, **k: QMessageBox.StandardButton.Cancel))
    assert not window.save()
    assert "16,30,f,fic" in path.read_text()
    monkeypatch.setattr(QMessageBox, "question", staticmethod(
        lambda *a, **k: QMessageBox.StandardButton.Yes))
    assert window.save()
    assert dam.read_design(path.parent).tubes[(2, 9)] == ("m", "fic")


def test_saving_the_about_and_the_design_writes_both(editors, tmp_path):
    folder = _undesigned(tmp_path)
    window = editors(folder)
    window.dam_editor.add_factor("Diet", ["sugar", "none"])
    window.dam_editor.assign(2, 1, 16, ["none"])
    window.about_form.title.setText("Starvation, two diets")
    assert window.save()
    assert cfgmod.load_config(folder)["about"]["title"] == "Starvation, two diets"
    assert dam.read_design(folder / "data").factors == {"Diet": ["none"]}


def test_a_workbook_folder_keeps_the_read_only_design(editors, tmp_path):
    from tests.conftest import write_dlife_workbook

    write_dlife_workbook(tmp_path / "R-2" / "data" / "R-2.xlsx")
    window = editors(tmp_path / "R-2")
    assert window.design_stack.currentWidget() is window.design_view
    assert window.design.dam_folder is None


def test_opening_the_data_folder_opens_the_recording(editors, tmp_path):
    write_recording(tmp_path / "R-1" / "data")
    window = editors(tmp_path / "R-1" / "data")
    assert window.directory == (tmp_path / "R-1").resolve()


def _excel_design(path: Path) -> Path:
    """An Excel workbook whose second sheet is the design: numbers typed as
    numbers, the lab's Empty for tubes with no fly."""
    import pandas as pd

    rows = [(2, c, "SI") for c in range(1, 5)] + [(2, c, 20) for c in range(5, 9)] + \
        [(16, c, 40.0) for c in range(1, 5)] + [(16, c, "Empty") for c in range(5, 9)]
    with pd.ExcelWriter(path) as writer:
        pd.DataFrame({"Notes": ["crowding, run 1"]}).to_excel(writer, sheet_name="About",
                                                              index=False)
        pd.DataFrame(rows, columns=["DAM", "Channel", "Trt"]).to_excel(
            writer, sheet_name="Design", index=False)
    return path


def test_a_design_is_imported_from_an_excel_workbook(editors, tmp_path):
    folder = _undesigned(tmp_path)
    window = editors(folder)
    editor = window.dam_editor
    assert editor.import_button.isEnabled()
    design = editor.import_design(_excel_design(tmp_path / "ExpDesign.xlsx"))
    ## Whole numbers read as typed, never 40.0; Empty is no fly, not a level.
    assert design.factors == {"Trt": ["SI", "20", "40"]}
    assert editor.design().tubes[(16, 1)] == ("40",)
    assert (16, 5) not in editor.design().tubes
    assert "Imported from ExpDesign.xlsx: 12 tube(s) hold flies" in editor.notice.text()
    assert window.is_dirty()
    assert list(window.about_form.meanings()) == [("Trt", "SI"), ("Trt", "20"), ("Trt", "40")]
    ## Levels are renamed before saving, as typed ones are.
    editor.factors_table.item(0, 1).setText("1x, 20x, 40x")
    assert window.save()
    saved = dam.read_design(folder / "data")
    assert saved.factors == {"Trt": ["1x", "20x", "40x"]}
    assert saved.tubes[(2, 5)] == ("20x",) and len(saved.tubes) == 12


def test_an_imported_design_s_missing_monitor_is_said(editors, tmp_path):
    folder = _undesigned(tmp_path)
    (tmp_path / "ExpDesign.csv").write_text("DAM,Channel,Trt\n2,1,SI\n7,1,SI\n")
    editor = editors(folder).dam_editor
    editor.import_design(tmp_path / "ExpDesign.csv")
    assert "No monitor file for monitor(s) 7" in editor.notice.text()
    assert [editor.monitor_combo.itemData(i)
            for i in range(editor.monitor_combo.count())] == [2, 7, 16]


def test_a_file_that_is_not_a_design_is_said_and_changes_nothing(editors, tmp_path,
                                                                 warnings, monkeypatch):
    import pandas as pd
    from PyQt6.QtWidgets import QFileDialog

    write_recording(tmp_path / "R-1" / "data")
    window = editors(tmp_path / "R-1")
    before = window.dam_editor.design().tubes
    other = tmp_path / "lifespan.xlsx"
    pd.DataFrame({"Chamber": [1], "SampleSize": [20]}).to_excel(other, index=False)
    monkeypatch.setattr(QFileDialog, "getOpenFileName",
                        staticmethod(lambda *a, **k: (str(other), "")))
    window.dam_editor._choose_import()
    assert warnings and "no sheet has a DAM column and a Channel column" in warnings[0]
    assert window.dam_editor.design().tubes == before
    assert not window.is_dirty()


@pytest.mark.parametrize("name, words", [
    ("design.txt", "a design is read from a CSV or an Excel workbook"),
    ("design.xlsx", "cannot be read as an Excel workbook"),
])
def test_a_design_file_of_another_kind_is_refused(tmp_path, name, words):
    path = tmp_path / name
    path.write_text("not a design")
    with pytest.raises(dam.DamError, match=words):
        dam.read_design_file(path)


def test_the_factors_table_is_only_as_big_as_its_factors(editors, tmp_path):
    from PyQt6.QtCore import Qt

    from pysurvanalysis.apps import dam_design_editor as ed

    write_recording(tmp_path / "R-1" / "data")
    window = editors(tmp_path / "R-1")
    window.resize(1200, 850)
    window.show()
    table = window.dam_editor.factors_table
    two_rows = table.maximumHeight()
    assert table.sizeHint().width() < 600                   # not the window's width
    assert table.verticalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff
    for i in range(ed.FACTOR_ROWS_SHOWN):
        window.dam_editor.add_factor(f"F{i}", ["a", "b"])
    ## Taller with each factor up to FACTOR_ROWS_SHOWN rows, then it scrolls.
    assert table.maximumHeight() > two_rows
    assert table.verticalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOn
    rows_shown = table.maximumHeight()
    window.dam_editor.add_factor("One more", ["a"])
    assert table.maximumHeight() == rows_shown


def test_a_dropdown_s_list_shows_each_monitor_whole(editors, tmp_path):
    from PyQt6.QtWidgets import QStyledItemDelegate

    write_recording(tmp_path / "R-1" / "data", extra_monitors=(140,))
    combo = editors(tmp_path / "R-1").dam_editor.monitor_combo
    ## No check-mark column before the text, and the list as wide as it.
    assert type(combo.itemDelegate()) is QStyledItemDelegate
    longest = max(combo.view().fontMetrics().horizontalAdvance(combo.itemText(i))
                  for i in range(combo.count()))
    assert combo.view().minimumWidth() > longest + 2 * combo.view().frameWidth()
