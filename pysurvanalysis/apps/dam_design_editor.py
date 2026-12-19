"""The About Editor's Design tab for a DAM recording: which flies are in which
tube (ADR-0016).

A DLife workbook brings its own design. A DAM recording's monitor files say
only how much each tube's fly moved, so its design is typed here: the factors
and their levels, then each monitor's tubes, a range at a time. **Save**
writes it as ``dam_design.csv`` beside the monitor files
(:func:`pysurvanalysis.dam.write_design`) — the recording's design, read by
any app that reads these files, never the config's.

The editor holds a :class:`~pysurvanalysis.dam.DamDesign` as plain data and
shows it; nothing is written until the window saves.
"""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QAbstractScrollArea,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QStyledItemDelegate,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .. import dam

#: The words of the tab.
INTRO = ("Which flies are in which tube. The monitor files record only how much "
         "each tube's fly moved, so the design is typed here: the factors and "
         "their levels, then each monitor's tubes; or imported from a file laid "
         "out the same way, such as the lab's ExpDesign. Save writes it as "
         f"{dam.DESIGN_FILENAME} beside the monitor files: it is the recording's "
         "own design, read by any app that reads them. A tube that holds a fly "
         "needs a level of every factor: where a factor does not apply, give it "
         "a level such as none. A tube with no fly is empty, needs no level, "
         "and is not analysed.")
#: A tube's level of a factor, not chosen yet.
UNCHOSEN = "—"
#: What the last column says a tube holds.
HOLDS_HEADER = "Tube holds"
NO_FLY = "no fly (empty)"
A_FLY = "a fly"
#: Factor rows the table shows before it scrolls, and the Levels column's
#: least width, so there is room to type a level more.
FACTOR_ROWS_SHOWN = 6
LEVELS_MIN_PX = 240


def _levels_text(levels: list[str]) -> str:
    return ", ".join(levels)


def _split_levels(text: str) -> list[str]:
    return [part.strip() for part in str(text or "").split(",") if part.strip()]


class DamDesignEditor(QWidget):
    """Factors, levels and tubes of one DAM recording."""

    #: Something was edited.
    changed = pyqtSignal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        #: ``[(factor, [levels])]`` in order; each tube's tuple follows it.
        self._factors: list[tuple[str, list[str]]] = []
        self._tubes: dict[tuple[int, int], tuple[str | None, ...]] = {}
        self._monitors: list[int] = []
        self._at_load: tuple = ((), ())
        self._folder: Path | None = None
        self._showing = False
        self._build()
        self.load(None, None, [])

    # -- UI ------------------------------------------------------------------

    def _build(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        outer.addWidget(scroll)
        page = QWidget()
        scroll.setWidget(page)
        layout = QVBoxLayout(page)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        intro = QLabel(INTRO)
        intro.setWordWrap(True)
        layout.addWidget(intro)
        self.files_label = QLabel("")
        self.files_label.setWordWrap(True)
        self.files_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.files_label)
        self.notice = QLabel("")
        self.notice.setWordWrap(True)
        self.notice.setStyleSheet("color: #d97706;")
        layout.addWidget(self.notice)
        row = QHBoxLayout()
        self.import_button = QPushButton("Import design…")
        self.import_button.setToolTip(
            "Read the factors and tubes from a file laid out as the design is: "
            f"{dam.MONITOR_COLUMN}, {dam.CHANNEL_COLUMN}, then one column per factor, "
            "one row per tube — such as the lab's ExpDesign.csv, or an Excel workbook "
            "(.xlsx). It replaces what is here; nothing is written until Save.")
        self.import_button.clicked.connect(self._choose_import)
        row.addWidget(self.import_button)
        row.addStretch(1)
        layout.addLayout(row)

        layout.addWidget(_heading("Factors and levels"))
        hint = QLabel("One row per factor; its levels separated by commas, in the "
                      "order they should be listed. Renaming a level renames it in "
                      "every tube that has it.")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        ## As wide and as tall as its factors need, no more: it scrolls past
        ## FACTOR_ROWS_SHOWN rows (:meth:`_fit_factors`).
        self.factors_table = QTableWidget(0, 2)
        self.factors_table.setHorizontalHeaderLabels(["Factor", "Levels"])
        self.factors_table.verticalHeader().setVisible(False)
        self.factors_table.horizontalHeader().setStretchLastSection(False)
        self.factors_table.setSizeAdjustPolicy(
            QAbstractScrollArea.SizeAdjustPolicy.AdjustToContents)
        self.factors_table.setSizePolicy(QSizePolicy.Policy.Maximum,
                                         QSizePolicy.Policy.Maximum)
        self.factors_table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.factors_table.itemChanged.connect(self._on_factor_edited)
        layout.addWidget(self.factors_table, 0, Qt.AlignmentFlag.AlignLeft)
        row = QHBoxLayout()
        self.add_factor_button = QPushButton("Add factor")
        self.add_factor_button.setToolTip("Add a factor, then type its name and levels.")
        self.add_factor_button.clicked.connect(self.add_factor)
        self.remove_factor_button = QPushButton("Remove factor")
        self.remove_factor_button.setToolTip(
            "Remove the selected factor, and its level from every tube.")
        self.remove_factor_button.clicked.connect(self._remove_selected_factor)
        row.addWidget(self.add_factor_button)
        row.addWidget(self.remove_factor_button)
        row.addStretch(1)
        layout.addLayout(row)

        layout.addWidget(_heading("Tubes"))
        row = QHBoxLayout()
        row.addWidget(QLabel("Monitor:"))
        self.monitor_combo = QComboBox()
        self.monitor_combo.setToolTip("The monitor whose tubes are shown: one per "
                                      "Monitor<N>.txt file.")
        self.monitor_combo.currentIndexChanged.connect(self._show_tubes)
        row.addWidget(self.monitor_combo)
        row.addStretch(1)
        layout.addLayout(row)

        assign = QHBoxLayout()
        assign.addWidget(QLabel("Tubes"))
        self.first_tube = QSpinBox()
        self.first_tube.setRange(1, dam.CHANNELS)
        self.last_tube = QSpinBox()
        self.last_tube.setRange(1, dam.CHANNELS)
        self.last_tube.setValue(dam.CHANNELS)
        assign.addWidget(self.first_tube)
        assign.addWidget(QLabel("to"))
        assign.addWidget(self.last_tube)
        self._assign_combos_row = QHBoxLayout()
        assign.addLayout(self._assign_combos_row)
        self.assign_button = QPushButton("Assign")
        self.assign_button.setToolTip(
            "Give these tubes of this monitor the levels chosen beside them.")
        self.assign_button.clicked.connect(self._assign_range)
        self.clear_button = QPushButton("Empty")
        self.clear_button.setToolTip(
            "Mark these tubes of this monitor empty: no fly, so no levels.")
        self.clear_button.clicked.connect(self._clear_range)
        assign.addWidget(self.assign_button)
        assign.addWidget(self.clear_button)
        assign.addStretch(1)
        layout.addLayout(assign)
        self._assign_combos: list[QComboBox] = []

        self.tubes_table = QTableWidget(dam.CHANNELS, 1)
        self.tubes_table.verticalHeader().setVisible(False)
        self.tubes_table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.tubes_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        layout.addWidget(self.tubes_table)
        self.summary = QLabel("")
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        layout.addStretch(1)

    # -- the model -----------------------------------------------------------

    def load(self, folder: Path | None, design: dam.DamDesign | None,
             monitors: list[int], problem: str = "", *, editable: bool = True) -> None:
        """Show *design* for the recording in *folder*, whose monitor files are
        *monitors*. *problem* is said above the tables; with *editable* False
        nothing can be changed (a design file that cannot be read, which a
        save must never overwrite)."""
        self._folder = Path(folder) if folder is not None else None
        self._files = sorted(set(monitors))
        self._take(design or dam.DamDesign())
        self._at_load = self._snapshot()
        files = ", ".join(f"Monitor{m}.txt" for m in self._files) or "none"
        self.files_label.setText(f"Monitor files: {files}")
        self._say(problem)
        for widget in (self.factors_table, self.add_factor_button,
                       self.remove_factor_button, self.assign_button, self.clear_button,
                       self.tubes_table, self.import_button):
            widget.setEnabled(editable)
        self._editable = editable
        self._show_all()

    def _take(self, design: dam.DamDesign) -> None:
        self._factors = [(name, list(levels)) for name, levels in design.factors.items()]
        self._tubes = dict(design.tubes)
        self._monitors = sorted(set(self._files) | {m for m, _ in self._tubes})

    def _say(self, text: str) -> None:
        self.notice.setText(text)
        self.notice.setVisible(bool(text))

    def _show_all(self) -> None:
        self._show_factors()
        self.monitor_combo.blockSignals(True)
        self.monitor_combo.clear()
        for monitor in self._monitors:
            self.monitor_combo.addItem(f"Monitor {monitor}", monitor)
        _fit_combo(self.monitor_combo)
        self.monitor_combo.blockSignals(False)
        self._rebuild_tubes()

    def import_design(self, path: str | Path) -> dam.DamDesign:
        """Replace the factors and tubes with those of the design file at
        *path* (a CSV or an Excel workbook, :func:`dam.read_design_file`),
        tubes the lab marks Empty left empty. Nothing is written: Save does
        that. Raises :class:`dam.DamError` for a file that is not a design,
        changing nothing."""
        path = Path(path)
        design = dam.read_design_file(path)
        self._take(design)
        self._show_all()
        flies = len(design.tubes)
        text = (f"Imported from {path.name}: {flies} tube(s) hold flies. Rename "
                f"levels above if they need it, then Save to write "
                f"{dam.DESIGN_FILENAME}.")
        absent = [m for m in design.monitors() if m not in self._files]
        if absent:
            text += (" No monitor file for monitor(s) "
                     f"{', '.join(map(str, absent))}: a run needs Monitor"
                     f"{absent[0]}.txt beside the others.")
        self._say(text)
        self.changed.emit()
        return design

    def _choose_import(self) -> None:
        kinds = " ".join(f"*{suffix}" for suffix in dam.DESIGN_IMPORT_SUFFIXES)
        path, _ = QFileDialog.getOpenFileName(
            self, "Import a design", str(self._folder or ""),
            f"Design files ({kinds});;All files (*)")
        if not path:
            return
        try:
            self.import_design(path)
        except dam.DamError as err:
            QMessageBox.warning(self, "Cannot import the design", str(err))

    def design(self) -> dam.DamDesign:
        """The design as it stands, levels in each factor's order."""
        return dam.DamDesign({name: list(levels) for name, levels in self._factors},
                             {key: tuple(levels) for key, levels in self._tubes.items()
                              if any(level is not None for level in levels)})

    def declared(self) -> dict[str, list[str]]:
        """``{factor: levels}`` the tubes hold, as the About's rows follow them."""
        design = self.design()
        used: dict[str, list[str]] = {}
        for i, (name, levels) in enumerate(self._factors):
            held = {tube[i] for tube in design.tubes.values()}
            used[name] = [level for level in levels if level in held]
        return used

    def problems(self) -> list[str]:
        out = self.design().problems()
        if not self.design().tubes:
            out.append("No tube holds a fly yet: assign levels to the tubes.")
        return out

    def is_untouched(self) -> bool:
        return self._snapshot() == self._at_load

    def note_saved(self) -> None:
        self._at_load = self._snapshot()

    def _snapshot(self) -> tuple:
        return (tuple((name, tuple(levels)) for name, levels in self._factors),
                tuple(sorted((k, v) for k, v in self._tubes.items()
                             if any(level is not None for level in v))))

    # -- factors -------------------------------------------------------------

    def _show_factors(self) -> None:
        self._showing = True
        self.factors_table.setRowCount(0)
        for name, levels in self._factors:
            r = self.factors_table.rowCount()
            self.factors_table.insertRow(r)
            self.factors_table.setItem(r, 0, QTableWidgetItem(name))
            self.factors_table.setItem(r, 1, QTableWidgetItem(_levels_text(levels)))
        self._showing = False
        self._fit_factors()

    def _fit_factors(self) -> None:
        """The factors table as wide as its columns' text (Levels at least
        :data:`LEVELS_MIN_PX`) and as tall as its rows, up to
        :data:`FACTOR_ROWS_SHOWN` of them; past that it scrolls."""
        table = self.factors_table
        table.resizeColumnsToContents()
        if table.columnWidth(1) < LEVELS_MIN_PX:
            table.setColumnWidth(1, LEVELS_MIN_PX)
        scrolls = table.rowCount() > FACTOR_ROWS_SHOWN
        ## Always on while it scrolls, so the width counts the scroll bar
        ## and no sideways one appears for want of it.
        table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn if scrolls
                                         else Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        rows = min(max(table.rowCount(), 1), FACTOR_ROWS_SHOWN)
        height = (table.horizontalHeader().sizeHint().height()
                  + rows * table.verticalHeader().defaultSectionSize()
                  + 2 * table.frameWidth())
        table.setMaximumHeight(height)
        table.updateGeometry()

    def add_factor(self, name: str = "", levels: list[str] | None = None) -> None:
        """A factor more, its level of every tube blank."""
        name = name or f"Factor{len(self._factors) + 1}"
        self._factors.append((name, list(levels or [])))
        self._tubes = {key: tuple(value) + (None,) for key, value in self._tubes.items()}
        self._show_factors()
        self._rebuild_tubes()
        self.changed.emit()

    def remove_factor(self, index: int) -> None:
        if not 0 <= index < len(self._factors):
            return
        del self._factors[index]
        self._tubes = {key: value[:index] + value[index + 1:]
                       for key, value in self._tubes.items()}
        self._show_factors()
        self._rebuild_tubes()
        self.changed.emit()

    def _remove_selected_factor(self) -> None:
        self.remove_factor(self.factors_table.currentRow())

    def set_factor(self, index: int, name: str, levels: list[str]) -> None:
        """Rename factor *index* or change its levels. A level kept keeps its
        tubes. With as many levels as before, a level whose place now holds
        another name is renamed in every tube; a level gone leaves its tubes
        blank."""
        old_name, old_levels = self._factors[index]
        levels = list(dict.fromkeys(levels))
        renamed = {}
        if len(levels) == len(old_levels):
            renamed = {old: new for old, new in zip(old_levels, levels) if old != new}
        self._factors[index] = (name, levels)
        tubes = {}
        for key, value in self._tubes.items():
            value = list(value)
            level = value[index]
            if level is not None and level not in levels:
                level = renamed.get(level)
            value[index] = level
            tubes[key] = tuple(value)
        self._tubes = tubes
        self._rebuild_tubes()
        self.changed.emit()

    def _on_factor_edited(self, item: QTableWidgetItem) -> None:
        if self._showing:
            return
        r = item.row()
        name_item, levels_item = self.factors_table.item(r, 0), self.factors_table.item(r, 1)
        name = name_item.text().strip() if name_item else ""
        levels = _split_levels(levels_item.text() if levels_item else "")
        self.set_factor(r, name, levels)
        self._fit_factors()

    # -- tubes ---------------------------------------------------------------

    def current_monitor(self) -> int | None:
        return self.monitor_combo.currentData()

    def _rebuild_tubes(self) -> None:
        """The assign row's level choices and the tubes table's columns follow
        the factors."""
        while self._assign_combos_row.count():
            widget = self._assign_combos_row.takeAt(0).widget()
            if widget is not None:
                ## Hidden now: deleted only when the event loop comes round,
                ## it would be drawn where it stood until then.
                widget.hide()
                widget.deleteLater()
        self._assign_combos = []
        for name, levels in self._factors:
            combo = QComboBox()
            combo.setToolTip(f"The level of {name or 'this factor'} to assign.")
            combo.addItems(levels)
            _fit_combo(combo)
            self._assign_combos_row.addWidget(QLabel(f"{name}:"))
            self._assign_combos_row.addWidget(combo)
            self._assign_combos.append(combo)
        names = [name for name, _ in self._factors]
        self.tubes_table.setColumnCount(2 + len(names))
        self.tubes_table.setHorizontalHeaderLabels(["Tube", *names, HOLDS_HEADER])
        self.tubes_table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.ResizeToContents)
        self._show_tubes()

    def _show_tubes(self) -> None:
        monitor = self.current_monitor()
        n_factors = len(self._factors)
        for channel in range(1, dam.CHANNELS + 1):
            r = channel - 1
            self.tubes_table.setItem(r, 0, _fixed(str(channel)))
            levels = self._tubes.get((monitor, channel), (None,) * n_factors)
            for i in range(n_factors):
                combo = QComboBox()
                combo.addItem(UNCHOSEN, None)
                for level in self._factors[i][1]:
                    combo.addItem(level, level)
                at = combo.findData(levels[i]) if levels[i] is not None else 0
                combo.setCurrentIndex(max(at, 0))
                _fit_combo(combo)
                combo.setEnabled(self._editable)
                combo.currentIndexChanged.connect(
                    lambda _i, ch=channel, f=i, c=combo: self._on_tube_edited(ch, f, c))
                self.tubes_table.setCellWidget(r, i + 1, combo)
            self._show_holds(channel)
        self._show_summary()

    def holds(self, monitor: int, channel: int) -> str:
        """What the tube holds, as its row says it: no fly, a fly, or a fly
        that still needs a level of a factor."""
        levels = self._tubes.get((monitor, channel))
        if levels is None:
            return NO_FLY
        missing = [name for (name, _), level in zip(self._factors, levels) if level is None]
        return f"{A_FLY}: choose {', '.join(missing)}" if missing else A_FLY

    def _show_holds(self, channel: int) -> None:
        monitor = self.current_monitor()
        text = self.holds(monitor, channel) if monitor is not None else NO_FLY
        item = _fixed(text)
        if text == NO_FLY:
            item.setForeground(Qt.GlobalColor.gray)
        elif text != A_FLY:
            item.setForeground(QColor("#d97706"))
        self.tubes_table.setItem(channel - 1, len(self._factors) + 1, item)

    def _on_tube_edited(self, channel: int, factor: int, combo: QComboBox) -> None:
        monitor = self.current_monitor()
        if monitor is None:
            return
        self.set_tube(monitor, channel, factor, combo.currentData())

    def set_tube(self, monitor: int, channel: int, factor: int, level: str | None) -> None:
        """Tube *channel* of *monitor* holds *level* of factor *factor*."""
        value = list(self._tubes.get((monitor, channel), (None,) * len(self._factors)))
        value[factor] = level
        if any(v is not None for v in value):
            self._tubes[(monitor, channel)] = tuple(value)
        else:
            self._tubes.pop((monitor, channel), None)
        if monitor == self.current_monitor():
            self._show_holds(channel)
        self._show_summary()
        self.changed.emit()

    def assign(self, monitor: int, first: int, last: int, levels: list[str | None]) -> None:
        """Tubes *first* to *last* of *monitor* hold a fly of *levels*, one
        per factor; all ``None`` marks them empty."""
        first, last = sorted((int(first), int(last)))
        for channel in range(max(first, 1), min(last, dam.CHANNELS) + 1):
            if any(level is not None for level in levels):
                self._tubes[(monitor, channel)] = tuple(levels)
            else:
                self._tubes.pop((monitor, channel), None)
        if monitor == self.current_monitor():
            self._show_tubes()
        else:
            self._show_summary()
        self.changed.emit()

    def _assign_range(self) -> None:
        monitor = self.current_monitor()
        if monitor is None or not self._factors:
            return
        levels = [combo.currentText() or None for combo in self._assign_combos]
        self.assign(monitor, self.first_tube.value(), self.last_tube.value(), levels)

    def _clear_range(self) -> None:
        monitor = self.current_monitor()
        if monitor is None:
            return
        self.assign(monitor, self.first_tube.value(), self.last_tube.value(),
                    [None] * len(self._factors))

    def _show_summary(self) -> None:
        design = self.design()
        per_monitor = {m: sum(1 for (mm, _c) in design.tubes if mm == m)
                       for m in self._monitors}
        parts = [f"monitor {m}: {n} tube{'s' if n != 1 else ''}"
                 for m, n in per_monitor.items()]
        text = (f"{len(design.tubes)} tube(s) hold flies — " + "; ".join(parts) + "."
                if parts else "No monitor files.")
        problems = self.problems() if self._factors or design.tubes else []
        if problems:
            text += "\nTo fix before saving: " + " ".join(problems[:3])
        self.summary.setText(text)


def _fit_combo(combo: QComboBox) -> QComboBox:
    """*combo* as wide as its longest item, and its open list too, with no
    empty check-mark column left of the text: the style's own list is only
    as wide as the closed box, so it cut ``Monitor 40`` to ``Monitor 4``."""
    combo.setItemDelegate(QStyledItemDelegate(combo))
    combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
    view = combo.view()
    ## The text's own width, measured: the theme's item padding is not in
    ## the view's size hint, so a margin is added for it on both sides.
    text = max((view.fontMetrics().horizontalAdvance(combo.itemText(i))
                for i in range(combo.count())), default=0)
    width = text + 2 * view.frameWidth() + 32
    if combo.count() > combo.maxVisibleItems():
        width += view.verticalScrollBar().sizeHint().width()
    view.setMinimumWidth(max(width, combo.sizeHint().width()))
    return combo


def _heading(text: str) -> QLabel:
    label = QLabel(text)
    label.setStyleSheet("font-weight: 600; margin-top: 8px;")
    return label


def _fixed(text: str) -> QTableWidgetItem:
    item = QTableWidgetItem(text)
    item.setFlags(Qt.ItemFlag.ItemIsEnabled)
    return item
