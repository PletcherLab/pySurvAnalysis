"""The Analysis Hub — pySurvAnalysis's main window.

A two-tier tile strip over a full-width output area. The ribbon is Batch ·
Project · Experiment, beside a status readout; the Experiment tile's panel
holds the Active Focus selector and the five experiment-level sub-tiles —
QC · Analyze · Plots · Scripts · AI — each opening the panel it always had.
Each tile shows only live status; all of its controls live in an anchored
panel, one open at a time.

Two things differ from the sister app by design:

* the **selection** may be a Batch, a Project, *or* a standalone Experiment
  Directory — a Project is not required to load anything (ADR-0003); and
* the **Analyze** and **Plots** panels are a checkbox per analysis or figure
  the loaded experiment's Experiment Type offers the Active Focus, over one
  button that runs them; the ticks are the config's ``omit:``, so a script or
  a Batch Run includes the same (ADR-0012, amending ADR-0002).

Batch discovery is recursive (ADR-0009), so the selection may name a folder
several levels above the Projects. The walk is expensive next to the single
``iterdir`` it replaced and every tile refresh reads it, so it is done once per
selection and cached on the ``Batch``; **Rescan** re-runs it. A Batch Run is
always confirmed in the preflight, because with recursion the folder the user
picked no longer says what will run.
"""

from __future__ import annotations

import sys
from pathlib import Path

from labkit.gui_env import (
    run_event_loop,
    sanitize_input_method_environment,
    use_agg_matplotlib,
)
from labkit.handover import take_person, titled

from .. import APP_NAME, worm

## Before Qt is imported, not after: the overrides are read when the
## platform plugin initialises.
sanitize_input_method_environment()
use_agg_matplotlib()

from PyQt6.QtCore import QEvent, QObject, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QAction, QBrush
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from labkit.names import name_problem
from labkit.ui import excepthook, tiles
from labkit.ui import settings as ui_settings
from labkit.ui.icons import configure_identity, icon
from labkit.ui.theme import Category, apply_saved_theme, toggle_theme
from labkit.ui.tiles import ClickAwayFilter, StatusPanel, TilePanel
from labkit.ui.widgets import ActionButton, Card, OutputLog, PlotDock
from labkit.worker import TaskWorker, shutdown_worker

from .. import ui  # noqa: F401 - pySurv's choices for the UI kit
from ..help import analysis_topic, plot_topic
from ..help.window import HelpButton, install_f1, show_help, with_help
from ..domain import (
    Batch,
    ExperimentError,
    Project,
    ProjectError,
    SurvivalExperiment,
    config as cfgmod,
    is_experiment_dir,
    is_project_dir,
    layout as layout_mod,
)
from ..script_editor.project_actions import DEFAULT_PROJECT_SCRIPT_NAME
from ..ui import DOCK_LABELS
from ..ui.busy import WorkingCursor, busy
from .batch_preflight import BatchPreflightDialog, blocked_color


class StatusTile(tiles.StatusTile):
    """A tile of the Hub's strip (pyLabKit's ``labkit.ui.tiles.StatusTile``).

    pySurv's tiles take the width Qt's own hint gives them inside their range,
    rather than asking for the top of it."""

    PREFER_FULL_WIDTH = False


PANEL_WIDTH = 540

#: The five experiment sub-panels hold a column of buttons and checkboxes,
#: and a control stretched across 540px was mostly padding. The widest is a
#: Plot Set checkbox ("Nelson-Aalen cumulative hazard", ~290px — a checkbox
#: label cannot wrap) plus its help button, so this leaves it room on a
#: wider system font.
#: The Batch/Project/Experiment panels keep the full width for their tables
#: and the sub-tile row.
NARROW_PANEL_WIDTH = 400
_PANEL_WIDTHS = {key: NARROW_PANEL_WIDTH
                 for key in ("qc", "analyze", "plots", "scripts", "ai")}

#: key, title, icon, category — the strip, left to right. The first three
#: are the wide tier (Batch · Project · Experiment, all one width); the
#: status panel takes what is left of the strip.
#: Categories match the sister app's tiles of the same name, so anyone
#: moving between the two reads the same colour as the same place: Batch
#: blue (LOAD), Project slate (NEUTRAL), Experiment red (QC).
TILES = (
    ("batch", "Batch", "batch", Category.LOAD),
    ("project", "Project", "project", Category.NEUTRAL),
    ("experiment", "Experiment", "experiment", Category.QC),
)

#: The experiment-level surfaces, one level down: the Experiment tile opens a
#: grid of these, and each sub-tile opens the panel it always had. They are
#: sub-tiles because all four wait on the same thing — a loaded experiment —
#: and four dimmed ribbon chips said that four times over.
SUBTILES = (
    ("qc", "QC", "qc", Category.QC),
    ("analyze", "Analyze", "analyze", Category.ANALYZE),
    ("plots", "Plots", "plots", Category.PLOTS),
    ("scripts", "Scripts", "scripts", Category.SCRIPTS),
    ("ai", "AI", "ai", Category.AI),
)

#: Ribbon tiles drawn at 220% width.
_WIDE_TILES = {"batch", "project", "experiment"}


#: The Batch picker's leading entry — designates nothing (see ADR: no
#: designation means each Project runs its own default script).
BATCH_OWN_SCRIPT_ITEM = f"Each project's own {DEFAULT_PROJECT_SCRIPT_NAME!r} script (default)"


class _CloseWatcher(QObject):
    """Calls *callback* once a watched window has closed.

    An event filter rather than a signal, because QMainWindow declares no
    "closed" signal and the windows it watches (the QC viewer) are another
    module's. Deferred to the next event-loop turn so the window has finished
    closing — and any file it wrote on the way out is on disk — before the
    callback reads it.
    """

    def __init__(self, window, callback) -> None:
        super().__init__(window)
        self._callback = callback
        window.installEventFilter(self)

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 (Qt override)
        if event.type() == QEvent.Type.Close:
            QTimer.singleShot(0, self._callback)
        return False


#: The Active group picker's first item, always there: no group, so no
#: chamber is excluded. A group saved with no chambers has no row in
#: remove_chambers.csv, so without it the picker could be empty, with nothing
#: to choose for "exclude nothing".
NO_GROUP_LABEL = "none: exclude no chambers"


class HubWindow(QMainWindow):
    """The Hub. One selection, at most one loaded experiment, one open panel."""

    def __init__(self, initial_path: str | None = None,
                 person: str | None = None) -> None:
        super().__init__()
        #: Who the window was opened for, when a launcher said
        #: (labkit.handover). Kept for as long as it is open.
        self.person: str | None = person
        self.setWindowTitle(titled(f"{APP_NAME} — Analysis Hub", person))
        self.resize(1360, 900)

        self._selection: Path | None = None
        self._batch: Batch | None = None
        self._project: Project | None = None
        self._experiment: SurvivalExperiment | None = None
        self._worker: TaskWorker | None = None
        #: The spinning pointer, on while a task runs in the background.
        self._working = WorkingCursor()
        #: The running task's report listener (see _spawn), so a close that
        #: blocks the worker's signals can still remove it.
        self._report_listener = None
        #: A Batch Run is going: the Batch's controls stay off until it ends,
        #: since Rescan and the script picker change the Batch it is reading.
        self._batch_running = False
        self._tiles: dict[str, StatusTile] = {}
        self._panels: dict[str, TilePanel] = {}
        self._open_panel: str | None = None

        self._build_ui()
        self._click_away = ClickAwayFilter(self)
        app = QApplication.instance()
        app.installEventFilter(self._click_away)
        ## Belt to closeEvent's braces: catch quit paths that never close
        ## the window (see _detach_click_away).
        app.aboutToQuit.connect(self._detach_click_away)

        ## Nothing is selected on launch unless a path was named on the
        ## command line: the Hub opens on no subject, and the user picks one
        ## (Open project…, or Recent). Restoring the last project silently
        ## re-opened work the user may have finished with.
        if initial_path:
            self._set_selection(initial_path)
        self._refresh_all()

    # ── construction ───────────────────────────────────────────────────────

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        outer = QVBoxLayout(central)
        outer.setContentsMargins(10, 8, 10, 10)
        outer.setSpacing(8)

        ## No top bar: the tile strip is the top of the window. The window's
        ## own title names the app, and its icon is the app's badge.
        strip = QWidget()
        strip_lay = QHBoxLayout(strip)
        strip_lay.setContentsMargins(0, 0, 0, 0)
        strip_lay.setSpacing(1)
        for i, (key, title, icon_name, category) in enumerate(TILES):
            tile = StatusTile(key, title, icon_name, category,
                              wide=key in _WIDE_TILES)
            tile.set_rounding(8 if i == 0 else 0, 0)
            tile.clicked.connect(self._toggle_panel)
            self._tiles[key] = tile
            strip_lay.addWidget(tile)
        self._status_panel = StatusPanel()
        strip_lay.addWidget(self._status_panel, 1)
        outer.addWidget(strip)
        self._strip = strip

        # The log is the dock's first tab; figures open beside it.
        self._log = OutputLog(wrap=False)
        ## A report opens with the report icon; a figure keeps the plots icon.
        self._plots = PlotDock(self._log, labels=DOCK_LABELS, widget_icon="report",
                               figure_icon="plots")
        self._report_relay = _ReportRelay(self)
        self._report_relay.ready.connect(
            lambda path, title: self.open_report(Path(path), title))
        outer.addWidget(self._plots, 1)
        self._build_corner_buttons()

        self._central = central
        for key, *_ in TILES + SUBTILES:
            panel = TilePanel(key, _PANEL_WIDTHS.get(key, PANEL_WIDTH),
                              central)
            self._panels[key] = panel
        self._build_panels()

    def _build_corner_buttons(self) -> None:
        """Recent, Help and the theme toggle, at the right end of the output
        area's tab row, after its clear buttons.

        They are what the Hub's top bar held before it was removed. Flat tool
        buttons like the clear buttons beside them, so the row reads as one.
        Opening lives in the Project card, where the work starts; Recent is
        the one way in kept outside a panel.
        """
        def corner_button(icon_name: str, tooltip: str, slot, text: str = "") -> QToolButton:
            btn = QToolButton()
            btn.setIcon(icon(icon_name))
            if text:
                btn.setText(text)
                btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            btn.setAutoRaise(True)
            btn.setToolTip(tooltip)
            btn.clicked.connect(slot)
            ## As the clear buttons are added: the row's height, so an icon alone
            ## is as tall as a button with words, now that the row is no longer
            ## squeezed to the tab bar's height (pyLabKit's PlotDock, HI1).
            btn.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
            self._plots.add_corner_widget(btn, alignment=None)
            return btn

        self._btn_recent = corner_button(
            "menu", "Select a folder you have opened before.",
            self._show_recent_menu, text="Recent")
        ## The manual, opened at the page for whatever panel is open; F1 does
        ## the same from anywhere in the window.
        self._btn_help = corner_button(
            "help", "Help", lambda: show_help(self._help_topic()))
        install_f1(self, self._help_topic)
        self._btn_theme = corner_button(
            "theme_dark", "Toggle light/dark theme", self._toggle_theme)

    def _build_panels(self) -> None:
        self._build_batch_panel()
        self._build_project_panel()
        self._build_experiment_panel()
        self._build_qc_panel()
        self._build_analyze_panel()
        self._build_plots_panel()
        self._build_scripts_panel()
        self._build_ai_panel()
        for panel in self._panels.values():
            panel.finish()

    # ── panels ─────────────────────────────────────────────────────────────

    def _build_batch_panel(self) -> None:
        card = Card("Batch run", Category.NEUTRAL, icon_name="batch",
                    subtitle="Run one Project Script in every Project inside "
                             "this folder, continue-on-error. Projects are "
                             "found recursively, so they can sit at any depth.")
        row = QHBoxLayout()
        open_btn = QPushButton(icon("open"), " Choose batch folder…")
        open_btn.setToolTip(
            "Pick the folder that holds your Projects. They are found "
            "recursively, so grouping folders (Sept2026/, Archive/2025/) are "
            "transparent — every Project found is listed below for the run.")
        open_btn.clicked.connect(self._pick_directory)
        rescan = QPushButton(icon("refresh"), " Rescan")
        rescan.setToolTip(
            "Walk the batch folder again and re-read batch.yaml. The project "
            "list is read once when the folder is selected; rescan after "
            "adding or fixing projects (or batch.yaml) outside the app.")
        rescan.clicked.connect(self._action_rescan_batch)
        self._btn_batch_rescan = rescan
        row.addWidget(open_btn)
        row.addWidget(rescan)
        card.add_body(row)

        self._batch_empty = QLabel(
            "Choose a folder with Projects anywhere inside it, and every one "
            "found is listed here for the run. A Project is a folder with a "
            "project.yaml and at least one member experiment.")
        self._batch_empty.setStyleSheet("color: palette(mid); font-style: italic;")
        self._batch_empty.setWordWrap(True)
        card.add_body(self._batch_empty)

        self._batch_table = self._make_table(
            ["Project", "Type", "Members", "Report", "Status"])
        self._batch_table.setTextElideMode(Qt.TextElideMode.ElideRight)
        self._batch_table.setToolTip(
            "Checked Projects join the next Batch Run. A row's name is its "
            "path inside the batch folder. Double-click to open that Project; "
            "right-click for its blocked members.")
        self._batch_table.doubleClicked.connect(self._on_batch_double_clicked)
        ## What the user ticked or unticked, by key — kept apart from what a
        ## rebuild derives, so a row's default can follow the Project (a
        ## repaired one becomes runnable and checked) while the user's own
        ## choice never does.
        ## Per Batch root, because keys are relative to it: opening a Project
        ## from the table and coming back must not forget them.
        self._batch_choices_by_root: dict[Path, dict[str, bool]] = {}
        self._batch_choices: dict[str, bool] = {}
        self._filling_batch_table = False
        self._batch_table.itemChanged.connect(self._on_batch_item_changed)
        ## Right-click, not double-click: double-click already means "open
        ## this Project", so the repair menu takes the gesture that is free.
        self._batch_table.setContextMenuPolicy(
            Qt.ContextMenuPolicy.CustomContextMenu)
        self._batch_table.customContextMenuRequested.connect(self._batch_menu)
        card.add_body(self._batch_table)
        hint = QLabel("Double-click a project to open its Project panel. "
                      "Right-click to fix its blocked members.")
        hint.setStyleSheet("color: palette(mid); font-style: italic;")
        hint.setWordWrap(True)
        card.add_body(hint)

        row = QHBoxLayout()
        row.addWidget(QLabel("Script:"))
        self._batch_script = QComboBox()
        self._batch_script.setSizePolicy(QSizePolicy.Policy.Ignored,
                                         QSizePolicy.Policy.Fixed)
        self._batch_script.setToolTip(
            "The Project Script a Batch Run executes in every checked "
            "Project. A choice is saved as batch.yaml's designation; the "
            "first entry stores none, so each Project runs its own 'batch' "
            "script.")
        ## `activated`, not `currentIndexChanged`: only a choice the user
        ## made is a designation — the refresh that fills the picker must
        ## never write batch.yaml.
        self._batch_script.activated.connect(self._on_batch_script_chosen)
        row.addWidget(self._batch_script, 1)
        card.add_body(row)

        run = ActionButton("Run batch", Category.NEUTRAL, icon_name="play")
        run.setToolTip(
            "Review the target list, then run the designated Project Script "
            "in every checked Project — continue-on-error, per-Project "
            "summary at the end.")
        ## Through a lambda: clicked() would otherwise pass its bool into the
        ## focus argument.
        run.clicked.connect(lambda: self._action_run_batch())
        card.add_body(with_help(run, "preflight"))

        ## No "Suppress plot tabs during batch runs" box (removed on
        ## 2026-12-20, the Lab Hub's BATCH_SCRIPTING_PLAN.md): a Batch Run
        ## hands the Hub no figure, so the box changed nothing.

        ## Everything that acts on a Batch is off until one is selected, and
        ## while a Batch Run goes (_refresh_batch_table).
        self._batch_widgets = (self._batch_table, self._batch_script, run,
                               rescan)
        for widget in self._batch_widgets:
            widget.setEnabled(False)
        self._batch_card = card
        card.set_help("batch-panel")
        self._panels["batch"].add_card(card)

    def _build_project_panel(self) -> None:
        """Three cards: the ways into a Project, the members themselves, and
        what you do with a Project once its members exist.

        Both action sets are laid out the same way and for the same reason:
        a folder is in one of three states before it is a Project (or a
        member), and each state has its own button. Mirrors the sister app's
        Create/Load and Experiments cards one concept at a time; where a
        button here has no counterpart there, it is one of ADR-0008's ways a
        member arrives from outside the Project.
        """
        card = Card("Create/Load", Category.NEUTRAL, icon_name="project",
                    subtitle="Open a Project directory and edit its project.yaml.")
        self._project_create_card = card
        card.set_help("project-create")

        ## The three states a folder can be in — it is a Project, it does not
        ## exist at all, or its directory exists but its project.yaml does not
        ## — then the editor for the one that is open, in a 2×2 grid laid out
        ## as pyFLIC's Create/Load card is: the two ways in that start from
        ## nothing on top, then the one for a directory already there beside
        ## the editor, "Project design…" as in pyFLIC.
        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(8)
        open_btn = ActionButton("Open project…", Category.NEUTRAL,
                                icon_name="open")
        open_btn.setToolTip(
            "Open a directory that already holds a project.yaml. Picking the "
            "one already open re-reads it from disk, so members added or "
            "analysed outside the Hub show up — the picker is the reload. It "
            "also takes a Batch folder or a standalone Experiment Directory, "
            "which a Project is never required for (ADR-0003).")
        open_btn.clicked.connect(self._pick_directory)
        create_btn = ActionButton("Create project…", Category.NEUTRAL,
                                  icon_name="new")
        create_btn.setToolTip(
            "Make a Project that does not exist yet: choose where it goes, "
            "name it, and fill in its question and defaults. The directory is "
            "created for you.")
        create_btn.clicked.connect(self._action_create_project)
        init_btn = ActionButton("Initialize existing directory…",
                                Category.NEUTRAL, icon_name="project")
        init_btn.setToolTip(
            "Turn a directory you already have into a Project: it keeps its "
            "own name, any experiment subdirectories already in it become the "
            "members, and project.yaml is written there. The path for a study "
            "that started before there were Projects.")
        init_btn.clicked.connect(self._action_initialize_project)
        self._btn_edit_project_cfg = ActionButton(
            "Project design…", Category.NEUTRAL, icon_name="config")
        self._btn_edit_project_cfg.setToolTip(
            "Open the Project editor on the open Project's project.yaml — its "
            "name, question, Experiment Type and Project Defaults. Giving a "
            "directory its first project.yaml is 'Initialize existing "
            "directory…', not this.")
        self._btn_edit_project_cfg.setEnabled(False)
        self._btn_edit_project_cfg.clicked.connect(
            self._action_edit_project_config)
        grid.addWidget(open_btn, 0, 0)
        grid.addWidget(create_btn, 0, 1)
        grid.addWidget(init_btn, 1, 0)
        grid.addWidget(self._btn_edit_project_cfg, 1, 1)
        ## Full width on its own row: not a fifth way in, but the check you
        ## run over the Project that is open.
        validate_btn = ActionButton("Validate YAMLs", Category.NEUTRAL,
                                    icon_name="validate")
        validate_btn.setToolTip(
            "Check the Project's project.yaml and every member's "
            "survival_config.yaml — parse errors and semantic problems alike. "
            "Validating only the loaded member left the rest of a Project "
            "unchecked, which is exactly where a type mismatch hides.")
        validate_btn.clicked.connect(self._action_validate_project)
        grid.addWidget(validate_btn, 2, 0, 1, 2)
        for col in range(2):
            grid.setColumnStretch(col, 1)
        card.add_body(grid)

        ## What is loaded, described: name, type, member count, divergences and
        ## any load problems. Project information, so it sits with the Project
        ## it describes rather than over the members table.
        self._project_summary = QLabel("")
        self._project_summary.setWordWrap(True)
        card.add_body(self._project_summary)
        self._panels["project"].add_card(card)

        # ---- the members themselves ----------------------------------------
        members_card = Card("Experiments", Category.NEUTRAL,
                            icon_name="experiment",
                            subtitle="Double-click a member to load it.")
        self._project_members_card = members_card
        members_card.set_help("project-members")
        self._members_table = self._make_table(
            ["Member", "Config", "Focuses", "N", "Analysed", "Exclusions"])
        ## What each number means, said where it is read: a member holds
        ## several Focuses, so "N" and "Analysed" are each one choice among
        ## several honest answers.
        for column, tip in (
                (3, "Individuals in ONE analysed slice: the Active Focus's for "
                    "the loaded member, otherwise the largest Focus with "
                    "current results. Focuses overlap, so they are never "
                    "added up. '—' when no Focus has current results."),
                (4, "Focuses with current results / declared Focuses, or the "
                    "analysis date when every Focus is current. 're-run "
                    "needed' when a saved result is Out of Date; 'blocked' "
                    "when the member or a Focus cannot run as it stands.")):
            self._members_table.horizontalHeaderItem(column).setToolTip(tip)
        self._members_table.doubleClicked.connect(self._on_member_double_clicked)
        ## Right-click a member to describe it (ADR-0014): what the recording
        ## is, in pysurv-config — beside the members, since an About belongs
        ## to one member, never to the Project.
        self._members_table.setContextMenuPolicy(
            Qt.ContextMenuPolicy.CustomContextMenu)
        self._members_table.customContextMenuRequested.connect(self._members_menu)
        #: Open About editors, kept alive while they are shown.
        self._about_windows: list = []
        members_card.add_body(self._members_table)
        hint = QLabel("A row marked Config: missing is a folder with no "
                      "survival_config.yaml — double-click it to scaffold one. "
                      "Right-click a member to edit its About.")
        hint.setWordWrap(True)
        hint.setStyleSheet("color: palette(mid); font-style: italic;")
        members_card.add_body(hint)

        ## The same three states as the card above, one level down: the member
        ## exists (the table), it does not exist at all (Create), or its
        ## directory exists but its config does not (Initialize).
        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(8)
        create_exp = ActionButton("Create experiment…", Category.NEUTRAL,
                                  icon_name="add")
        create_exp.setToolTip(
            "Create a member directory and scaffold its survival_config.yaml "
            "from the Project Defaults. The scaffold stays minimal, so later "
            "edits to the Project keep reaching it.")
        create_exp.clicked.connect(self._action_create_experiment)
        init_exp = ActionButton("Initialize existing directory…",
                                Category.NEUTRAL, icon_name="project")
        init_exp.setToolTip(
            "Adopt a directory that is already in the Project but has no "
            "survival_config.yaml: the config is scaffolded from the Project "
            "Defaults, and a directory holding several candidate data files "
            "is asked which one is the experiment.")
        init_exp.clicked.connect(self._action_initialize_experiment)
        configs_btn = ActionButton("Experiment configs…", Category.NEUTRAL,
                                   icon_name="config")
        configs_btn.setToolTip(
            "The bulk view: every subdirectory with its config and data "
            "status, so the missing configs can be made and the ambiguous "
            "ones settled without hunting through a file manager.")
        configs_btn.clicked.connect(self._action_member_configs)
        ## One per row, in the order of the card above: the way in for a
        ## member that does not exist, the one for a directory already here,
        ## then the bulk editor. Side by side they asked for more than the
        ## 540px panel has — "Initialize existing directory…" alone is over
        ## half of it — and the panel clips rather than scrolling sideways.
        grid.addWidget(create_exp, 0, 0, 1, 2)
        grid.addWidget(init_exp, 1, 0, 1, 2)
        grid.addWidget(configs_btn, 2, 0, 1, 2)
        for col in range(2):
            grid.setColumnStretch(col, 1)
        members_card.add_body(grid)

        ## ADR-0008's other two ways a member arrives, and the reason this card
        ## has five buttons where the sister app's has three: there, replicates
        ## are always made in place; here one can walk in from a collaborator's
        ## drive or be a single loose workbook. Separated rather than mixed in,
        ## because these two reach OUTSIDE the Project and the three above do
        ## not.
        members_card.add_section_label("Bring one in from outside")
        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(8)
        adopt_dir = ActionButton("Add directory…", Category.NEUTRAL,
                                 icon_name="open")
        adopt_dir.setToolTip("Copy an experiment directory from OUTSIDE the "
                             "Project in (it needs a data/ folder with a "
                             "DLife or worm plate workbook) — the Project owns "
                             "its members' data. A folder already inside the "
                             "Project is 'Initialize existing directory…'s job "
                             "instead.")
        adopt_dir.clicked.connect(self._action_add_directory)
        adopt_file = ActionButton("Add experiment…", Category.NEUTRAL,
                                  icon_name="excel")
        adopt_file.setToolTip("Build a member around one DLife or worm plate "
                              "workbook: it is named after the file, the file "
                              "lands in its data/, and a minimal config is "
                              "written.")
        adopt_file.clicked.connect(self._action_add_experiment)
        ## The third way in from outside (ADR-0013): the member folder is the
        ## Project's, the workbook stays where it is — a locked run, say —
        ## and is only ever read. Its own row: the panel has no room for a
        ## third button beside the other two.
        reference = ActionButton("Reference data file…", Category.NEUTRAL,
                                 icon_name="excel")
        reference.setToolTip(
            "Make a member that reads one DLife or worm plate workbook where "
            "it lies, outside the Project: nothing is copied or moved. The "
            "member folder is named after the file, and its minimal config "
            "names the workbook with a relative data_file:. Everything the "
            "analysis writes stays in the member folder.")
        reference.clicked.connect(self._action_reference_data_file)
        for i, btn in enumerate((adopt_dir, adopt_file)):
            grid.addWidget(btn, 0, i)
        grid.addWidget(reference, 1, 0, 1, 2)
        for col in range(2):
            grid.setColumnStretch(col, 1)
        members_card.add_body(grid)

        ## Nothing here has anything to inherit from until a Project is open.
        self._member_action_buttons = [create_exp, init_exp, configs_btn,
                                       adopt_dir, adopt_file, reference]
        self._set_member_actions_enabled(False)
        self._panels["project"].add_card(members_card)

        actions_card = Card("Actions", Category.NEUTRAL, icon_name="report")
        self._project_actions_card = actions_card
        actions_card.set_help("project-actions")
        ## Every button here is NEUTRAL. They are all project actions, and
        ## colouring each by the category of the work it happens to do made
        ## one card read as a rainbow of unrelated things — the panel's
        ## identity already comes from the tile above it. Category colour is
        ## reserved for the panels where it distinguishes something: the
        ## experiment-level sub-panels below the Experiment tile.
        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(8)
        report_btn = ActionButton("Project report", Category.NEUTRAL,
                                  icon_name="report")
        report_btn.setToolTip(
            "Bind one section per Focus, across every member, from each "
            "Focus's SAVED outputs, behind the Focus Inventory and the "
            "Divergence Note. A Focus that has not been analysed yields a "
            "'not analysed' section rather than being silently analysed.")
        report_btn.clicked.connect(self._action_project_report)
        view_btn = ActionButton("View reports", Category.NEUTRAL,
                                icon_name="pdf")
        view_btn.clicked.connect(self._action_view_reports)
        self._btn_view_reports = view_btn
        plots_btn = ActionButton("Plot editor…", Category.NEUTRAL,
                                 icon_name="plot")
        plots_btn.setToolTip(
            "Author Publication Figures: the Project's Specs and its shared "
            "Styles, drawn from one member's results. Opens on the member "
            "selected in the table above (or the loaded one); with several "
            "to choose from and none picked, it asks which.")
        plots_btn.clicked.connect(self._action_open_plot_editor)
        ## The one statistic across experiments (ADR-0001 as amended
        ## 2026-12-11): enabled only when the Project turns it on in Project
        ## design…, which few Projects here do.
        self._btn_across = ActionButton("Test across experiments",
                                        Category.NEUTRAL, icon_name="analyze")
        self._btn_across.clicked.connect(self._action_test_across_experiments)
        ## The two report buttons side by side, the editor below them: three
        ## across asked for more than the panel has, and it clips.
        grid.addWidget(report_btn, 0, 0)
        grid.addWidget(view_btn, 0, 1)
        grid.addWidget(plots_btn, 1, 0, 1, 2)
        grid.addWidget(self._btn_across, 2, 0, 1, 2)
        for col in range(2):
            grid.setColumnStretch(col, 1)
        actions_card.add_body(grid)

        ## Rendering is project-level: it walks every member. Paired with its
        ## format on one row, the way the Scripts card pairs Run with the
        ## script it runs.
        row = QHBoxLayout()
        self._fig_format = QComboBox()
        self._fig_format.addItems(["svg", "pdf", "png"])
        self._fig_format.setToolTip(
            "svg and pdf keep text editable — the point of a publication "
            "figure. png is for a slide.")
        self._fig_format.setSizePolicy(QSizePolicy.Policy.Ignored,
                                       QSizePolicy.Policy.Fixed)
        render_btn = ActionButton("Render publication figures",
                                  Category.NEUTRAL, icon_name="figures")
        render_btn.setToolTip(
            "Render the Project's curated Publication Figures into each "
            "member's figures/ folder. The curation is the Project's "
            "plot_specs.yaml (ADR-0005 as amended): one set of Specs and "
            "Styles, rendered per member. A Project with nothing curated "
            "renders nothing.")
        render_btn.clicked.connect(self._action_render_figures)
        ## Action first, its modifier second: the button is what you came for,
        ## and the format is a detail of how it writes.
        row.addWidget(render_btn, 2)
        row.addWidget(self._fig_format, 1)
        row.addWidget(HelpButton("publication-figures"))
        actions_card.add_body(row)
        self._panels["project"].add_card(actions_card)

        scripts_card = Card("Scripts", Category.SCRIPTS, icon_name="scripts",
                            subtitle="The Project's own scripts first, then "
                                     "the built-ins.")
        self._project_scripts_card = scripts_card
        scripts_card.set_help("project-scripts")
        row = QHBoxLayout()
        self._project_script = QComboBox()
        self._project_script.setSizePolicy(QSizePolicy.Policy.Ignored,
                                           QSizePolicy.Policy.Fixed)
        row.addWidget(self._project_script, 1)
        run_btn = ActionButton("Run script", Category.NEUTRAL, icon_name="play")
        run_btn.clicked.connect(self._action_run_project_script)
        row.addWidget(run_btn)
        scripts_card.add_body(row)
        edit_btn = ActionButton("Edit scripts…", Category.NEUTRAL,
                                icon_name="config")
        edit_btn.setToolTip(
            "Open the Script Editor on project.yaml — Project Scripts plus "
            "the central experiment_scripts: one recipe serving every member.")
        edit_btn.clicked.connect(
            lambda: self._action_open_script_editor(project_level=True))
        scripts_card.add_body(with_help(edit_btn, "script-editor"))
        self._panels["project"].add_card(scripts_card)

    def _set_member_actions_enabled(self, enabled: bool) -> None:
        for btn in getattr(self, "_member_action_buttons", []):
            btn.setEnabled(enabled)

    def _build_analyze_panel(self) -> None:
        self._analyze_card = Card(
            "Analyze", Category.ANALYZE, icon_name="analyze",
            subtitle="Tick what a run includes, then Run analysis. Results and "
                     "the report go to analysis/<focus>/; the ticks are saved "
                     "in the config, so scripts and Batch Runs match.")
        self._analyze_card.set_help("analyze-panel")
        self._panels["analyze"].add_card(self._analyze_card)

    def _build_experiment_panel(self) -> None:
        """The Experiment tile's panel: the **Active Focus** selector, then the
        five experiment-level sub-tiles.

        The Focus sits above the sub-tiles, not among them: it is the scope
        Analyze, Plots and AI act on, not a sixth place to go (ADR-0011). Its
        shape line says, before anything runs, whether the Factorial Battery
        will be offered. Each sub-tile is a full :class:`StatusTile` — same
        live summaries, same dimming — and clicking one opens the panel it
        always had, anchored under the Experiment tile."""
        focus_card = Card(
            "Focus", Category.QC, icon_name="filter",
            subtitle="The slice of this experiment's data that Analyze, Plots "
                     "and AI act on. Each Focus's results live under its own "
                     "name, so switching changes nothing on disk.")
        row = QHBoxLayout()
        self._focus_combo = QComboBox()
        self._focus_combo.setToolTip(
            "The Active Focus — which declared Focus the experiment-level "
            "surfaces act on. UI state, deliberately: every Focus's outputs "
            "coexist, so this is navigation, not configuration.")
        self._focus_combo.currentIndexChanged.connect(self._on_focus_changed)
        row.addWidget(self._focus_combo, 1)
        new_btn = QPushButton(icon("new"), " New…")
        new_btn.setToolTip("Create a Focus — name a slice of the discovered "
                           "factors and levels.")
        new_btn.clicked.connect(lambda: self._action_edit_focuses(new=True))
        edit_btn = QPushButton(icon("config"), " Edit…")
        edit_btn.setToolTip("Edit, rename, delete, import or copy this "
                            "experiment's Focuses in the Focus window.")
        edit_btn.clicked.connect(lambda: self._action_edit_focuses(new=False))
        self._focus_delete_btn = QPushButton(icon("delete"), " Delete…")
        self._focus_delete_btn.setToolTip(
            "Delete the Active Focus from this experiment's config, and choose "
            "whether its results in analysis/<focus>/ go with it. The last "
            "Focus cannot be deleted.")
        self._focus_delete_btn.clicked.connect(self._action_delete_focus)
        row.addWidget(new_btn)
        row.addWidget(edit_btn)
        row.addWidget(self._focus_delete_btn)
        row.addWidget(HelpButton("focus-window"))
        focus_card.add_body(row)
        focus_card.set_help("focus")
        self._focus_shape = QLabel("")
        self._focus_shape.setWordWrap(True)
        self._focus_shape.setStyleSheet("color: palette(mid);")
        focus_card.add_body(with_help(self._focus_shape, "focus-shape"))
        ## Results no declared Focus names — listed, never bound into a report.
        self._orphan_row = QWidget()
        orow = QHBoxLayout(self._orphan_row)
        orow.setContentsMargins(0, 0, 0, 0)
        self._orphan_label = QLabel("")
        self._orphan_label.setWordWrap(True)
        orow.addWidget(self._orphan_label, 1)
        adopt = QPushButton("Adopt…")
        adopt.setToolTip("Make orphaned results a declared Focus's results — "
                         "judged against that Focus like any other result.")
        adopt.clicked.connect(self._action_adopt_orphan)
        drop = QPushButton("Delete…")
        drop.setToolTip("Delete orphaned or pre-Focus results.")
        drop.clicked.connect(self._action_delete_results)
        orow.addWidget(adopt)
        orow.addWidget(drop)
        orow.addWidget(HelpButton("focus-status"))
        self._orphan_row.setVisible(False)
        focus_card.add_body(self._orphan_row)
        self._panels["experiment"].add_card(focus_card)

        host = QWidget()
        row = QHBoxLayout(host)
        row.setContentsMargins(2, 2, 2, 2)
        row.setSpacing(6)
        self._subtiles: dict[str, StatusTile] = {}
        ## QC first: you decide what to exclude before you analyse it — the
        ## same order the old ribbon kept. One row of compact, title-only
        ## chips: the live summaries move to the tooltips, which is what lets
        ## five of them fit the panel width with room to breathe.
        for key, title, icon_name, category in SUBTILES:
            tile = StatusTile(key, title, icon_name, category,
                              compact=True, max_width=140)
            tile.set_rounding(6, 6)
            tile.clicked.connect(self._open_panel_for)
            self._subtiles[key] = tile
            row.addWidget(tile, 1)
        self._panels["experiment"].add_card(host)

    def _build_qc_panel(self) -> None:
        card = Card("Quality control", Category.QC, icon_name="qc",
                    subtitle="Exclusion groups are configuration: the active "
                             "group is written to survival_config.yaml and "
                             "stamped on every output.")
        row = QHBoxLayout()
        row.addWidget(QLabel("Active group:"))
        self._group_combo = QComboBox()
        self._group_combo.setEditable(True)
        self._group_combo.setToolTip(
            "The Exclusion Groups found in this experiment's "
            "qc/remove_chambers.csv. Groups are created in the Chamber QC "
            "viewer (flag chambers, then Save Exclusions… under a name) — "
            "setting a name no group carries excludes nothing. The first "
            f"item, {NO_GROUP_LABEL!r}, is no group: every chamber is analysed.")
        row.addWidget(self._group_combo, 1)
        row.addWidget(HelpButton("exclusions"))
        card.add_body(row)
        ## The empty state, said where it appears: an empty picker otherwise
        ## reads as broken, when it just means nobody has saved a group yet.
        self._group_hint = QLabel("")
        self._group_hint.setWordWrap(True)
        self._group_hint.setStyleSheet("color: palette(mid); font-style: italic;")
        card.add_body(self._group_hint)

        apply_btn = ActionButton("Set active group", Category.QC, icon_name="check")
        apply_btn.setToolTip(
            "Write `exclusions: {group: …}` into survival_config.yaml. Every "
            "future run drops that group's chambers and stamps the group on "
            "its outputs. A blank name means no group: the key is removed, or "
            "set to an empty group when the Project Defaults name one, so the "
            "member does not silently inherit it.")
        apply_btn.clicked.connect(self._action_set_exclusion_group)
        card.add_body(apply_btn)

        ## A worm plate workbook's OtherDead worms: deaths or censored
        ## (ADR-0018). Shown only when the data is one.
        self._other_deaths_row = QWidget()
        orow = QHBoxLayout(self._other_deaths_row)
        orow.setContentsMargins(0, 0, 0, 0)
        orow.addWidget(QLabel("Other deaths:"))
        self._other_deaths_combo = QComboBox()
        for key, label in worm.OTHER_DEATHS.items():
            self._other_deaths_combo.addItem(label, key)
        self._other_deaths_combo.setToolTip(
            "What this experiment's OtherDead worms are (bagged, ruptured, "
            "crawled off): counted as deaths, the default, or censored at the "
            "census they were found at. Written to survival_config.yaml as "
            "input.other_deaths; a change marks the results Out of Date.")
        self._other_deaths_combo.activated.connect(self._action_set_other_deaths)
        orow.addWidget(self._other_deaths_combo, 1)
        orow.addWidget(HelpButton("worm-workbooks"))
        self._other_deaths_row.setVisible(False)
        card.add_body(self._other_deaths_row)

        viewer = ActionButton("Chamber QC viewer…", Category.QC, icon_name="chamber")
        viewer.clicked.connect(self._action_open_qc_viewer)
        card.add_body(with_help(viewer, "qc-viewer"))
        card.set_help("qc-panel")
        self._panels["qc"].add_card(card)

    def _build_plots_panel(self) -> None:
        ## The Plot Set, one box per figure: the same ticks decide what
        ## Generate plots draws now and what every saved run embeds.
        self._plot_actions_card = Card(
            "Plots", Category.PLOTS, icon_name="plot",
            subtitle="Tick the figures to draw, then Generate plots. Every "
                     "saved run includes the same ticked figures.")
        self._plot_actions_card.set_help("plots-panel")
        self._panels["plots"].add_card(self._plot_actions_card)
        ## No Publication-figure card here. Authoring a figure is Plot Editor
        ## work — the Spec and its Style are what a figure IS (ADR-0005) — and
        ## rendering is a Project action, because it runs over every member.
        ## Two buttons on this tile meant a third and fourth place to think
        ## about figures, each acting on a different subject.

    def _build_scripts_panel(self) -> None:
        card = Card("Experiment scripts", Category.SCRIPTS, icon_name="scripts",
                    subtitle="The Project's central scripts, then the loaded "
                             "experiment's own, then the built-ins — a "
                             "central script wins a name both define, as in "
                             "a Batch Run.")
        self._scripts_combo = QComboBox()
        card.add_body(self._scripts_combo)
        run = ActionButton("Run script", Category.SCRIPTS, icon_name="play")
        run.clicked.connect(self._action_run_experiment_script)
        card.add_body(run)
        edit = ActionButton("Edit scripts…", Category.SCRIPTS, icon_name="config")
        edit.setToolTip("Open the Script Editor on the loaded experiment's "
                        "survival_config.yaml scripts.")
        edit.clicked.connect(lambda: self._action_open_script_editor())
        card.add_body(with_help(edit, "script-editor"))
        card.set_help("experiment-scripts")
        self._panels["scripts"].add_card(card)

    def _build_ai_panel(self) -> None:
        card = Card("AI narrative", Category.AI, icon_name="ai",
                    subtitle="A paragraph per analysed Focus plus a labelled "
                             "across-Focuses paragraph. Summarizes the saved "
                             "numbers; never computes its own.")
        self._ai_status = QLabel("")
        self._ai_status.setWordWrap(True)
        card.add_body(self._ai_status)

        row = QHBoxLayout()
        row.addWidget(QLabel("Provider:"))
        self._ai_provider = QComboBox()
        row.addWidget(self._ai_provider, 1)
        card.add_body(row)

        run = ActionButton("Write narrative", Category.AI, icon_name="ai")
        run.clicked.connect(self._action_ai_narrative)
        card.add_body(run)
        with_report = ActionButton("Project report with narrative",
                                   Category.AI, icon_name="report")
        with_report.clicked.connect(
            lambda: self._action_project_report(with_narrative=True))
        card.add_body(with_report)
        card.set_help("ai-narrative")
        self._panels["ai"].add_card(card)

    @staticmethod
    def _make_table(headers: list[str]) -> QTableWidget:
        table = QTableWidget(0, len(headers))
        table.setHorizontalHeaderLabels(headers)
        table.verticalHeader().setVisible(False)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        header = table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col in range(1, len(headers)):
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        table.setMinimumHeight(150)
        return table

    # ── panel open/close ───────────────────────────────────────────────────

    #: The manual page for each panel — what Help and F1 open.
    _PANEL_HELP = {"batch": "batch-panel", "project": "project-members",
                   "experiment": "experiment-panel", "qc": "qc-panel",
                   "analyze": "analyze-panel", "plots": "plots-panel",
                   "scripts": "experiment-scripts", "ai": "ai-narrative"}

    def _help_topic(self) -> str:
        return self._PANEL_HELP.get(self._open_panel or "", "hub")

    def _toggle_panel(self, key: str) -> None:
        if self._open_panel == key:
            self.close_panel()
            return
        if key == "experiment" and self._experiment is None:
            ## The one tile that is disabled rather than merely dimmed: its
            ## panel holds nothing but the four sub-tiles, all waiting on the
            ## same missing thing, so there is no fixer control inside to
            ## justify opening it. Say where the fix is instead.
            self._log.append_line(
                "! Load an experiment first — double-click a member in the "
                "Project panel, or open a standalone Experiment Directory.")
            return
        self._open_panel_for(key)

    def _anchor_tile(self, key: str) -> StatusTile:
        """The ribbon tile a panel anchors under: its own, or — for the four
        experiment-level panels, whose tiles live inside the Experiment
        panel — the Experiment tile."""
        return self._tiles.get(key) or self._tiles["experiment"]

    def _open_panel_for(self, key: str) -> None:
        """Open *key*'s panel, whatever is open now.

        Separate from :meth:`_toggle_panel` because some flows *move* the user
        to a panel — double-clicking a Batch row lands them on Project, and a
        finished load lands them on Experiment — and a toggle would close it
        again whenever they were already there.
        """
        self.close_panel()
        tile = self._anchor_tile(key)
        panel = self._panels[key]
        top_left = tile.mapTo(self._central, tile.rect().bottomLeft())
        ## rect().bottom* coordinates are inclusive; +1 starts the panel just
        ## below the strip while preserving the caller-owned bottom margin.
        panel.open_at(top_left.x(), top_left.y() + 1, self._central.height() - 8)
        tile.set_active(True)
        self._open_panel = key

    def close_panel(self) -> None:
        if self._open_panel is None:
            return
        self._panels[self._open_panel].hide()
        self._anchor_tile(self._open_panel).set_active(False)
        self._open_panel = None

    def _handle_click_away(self, receiver, event) -> None:
        """Close the open panel when a press lands outside it.

        Called by :class:`ClickAwayFilter` on GUI-thread mouse presses only,
        with the object the press is being delivered to. The click itself is
        never swallowed. Presses on the tile strip are ignored so a tile's own
        toggle still sees the panel as open (and therefore closes it) rather
        than re-opening it.

        The hit test is the press's position in **window** coordinates — its
        local position mapped up from the receiver — rather than
        ``QApplication.widgetAt`` of its global position. Window coordinates
        need no screen position (a Wayland window has none, and the global
        point then resolves to nothing), and they are the same on every
        delivery of one press: Qt re-delivers an unhandled press to each
        ancestor in turn, so the receiver alone would name the central widget
        on a later delivery and close the panel from inside it. A control
        that opens a different panel from its press handler must *accept*
        the press (see :meth:`StatusTile.mousePressEvent`) — a late delivery
        arriving after the swap is judged against the new panel.
        """
        if self._open_panel is None:
            return
        panel = self._panels.get(self._open_panel)
        if panel is None or not panel.isVisible():
            return
        ## The same press reaches the filter addressed to the native QWindow
        ## before the widget. Only the widget delivery carries a position
        ## that maps into this window.
        if not isinstance(receiver, QWidget):
            return
        ## A press in another window (a dialog, the QC viewer, the Script
        ## Editor) is not a click away from this panel — closing it there left
        ## the user's place lost behind a dialog they were about to dismiss.
        if receiver.window() is not self:
            return
        point = receiver.mapTo(self, event.position().toPoint())
        widget = self.childAt(point) or self
        probe = widget
        while probe is not None:
            if probe is panel or probe is self._strip:
                return
            probe = probe.parentWidget()
        self.close_panel()

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt override)
        super().resizeEvent(event)
        ## Keep an open panel anchored under its tile when the window resizes.
        ## getattr: a resize can arrive before __init__ finishes building.
        key = getattr(self, "_open_panel", None)
        if key is not None:
            self._open_panel = None
            self._toggle_panel(key)

    def keyPressEvent(self, event) -> None:  # noqa: N802 (Qt override)
        if event.key() == Qt.Key.Key_Escape:
            self.close_panel()
        super().keyPressEvent(event)

    def _detach_click_away(self) -> None:
        """Uninstall the app-level filter.

        Left installed it outlives the widgets it forwards to, and Qt still
        routes shutdown events through it once a panel has been shown —
        observed as a segfault on quit.
        """
        app = QApplication.instance()
        if app is not None and self._click_away is not None:
            app.removeEventFilter(self._click_away)
        self._click_away = None

    def closeEvent(self, event) -> None:  # noqa: N802 (Qt override)
        self.close_panel()
        self._detach_click_away()
        ## Never let a running task's QThread be destroyed with the window:
        ## Qt aborts the process. shutdown_worker waits for the task, with the
        ## worker's signals blocked, so its `finished` never reaches this
        ## window — and so never removes the report listener either.
        shutdown_worker(self._worker)
        ## Nor stops the spinning pointer, which would then outlive the task.
        self._working.stop()
        if self._report_listener is not None:
            from .. import report_events

            report_events.remove_listener(self._report_listener)
            self._report_listener = None
        super().closeEvent(event)

    # ── selection ──────────────────────────────────────────────────────────

    def _pick_directory(self) -> None:
        path = QFileDialog.getExistingDirectory(
            self, "Open a Batch, Project or Experiment directory",
            str(self._selection or Path.home()))
        if path:
            self._set_selection(path)
            self._refresh_all()

    def _show_recent_menu(self) -> None:
        menu = QMenu(self)
        recent = ui_settings.get("recent_projects", []) or []
        if not recent:
            menu.addAction("(nothing recent)").setEnabled(False)
        for path in recent:
            act = QAction(path, self)
            act.triggered.connect(
                lambda _checked, p=path: (self._set_selection(p), self._refresh_all()))
            menu.addAction(act)
        menu.exec(self.cursor().pos())

    @busy
    def _set_selection(self, path: str | Path) -> None:
        """Classify a directory as Batch, Project, standalone Experiment, or bare.

        The selection names the working container; loading a Member Experiment
        is a separate act (a double-click in the members table), so the two
        contexts can never disagree about the current subject.
        """
        p = Path(path).expanduser().resolve()
        if not p.is_dir():
            self._warn(f"{p} is not a directory.")
            return

        self._selection = p
        self._batch = None
        self._project = None
        self._experiment = None

        ## Every branch reads a YAML file, and one that does not parse raises
        ## a ValueError naming the file and line. Said, not fatal: the
        ## selection stays, so Validate YAMLs and the editors can still reach
        ## the file that needs fixing.
        try:
            if is_project_dir(p):
                self._project = Project(p)
            elif is_experiment_dir(p):
                # A standalone Experiment Directory loads itself: with no
                # pooling, a Project buys it nothing (ADR-0003).
                parent_project = Project(p.parent) if is_project_dir(p.parent) else None
                self._project = parent_project
                defaults = parent_project.defaults if parent_project else {}
                self._experiment = SurvivalExperiment(p, defaults=defaults,
                                                      project=parent_project)
                self._log.append_line(f"Loaded standalone experiment {p.name} "
                                      f"({self._experiment.type.label}).")
            else:
                ## Recursive: Projects need not be immediate children, so a
                ## grouping folder full of dated subfolders is a Batch too.
                ## The walk is done once here and cached on the Batch.
                candidate = Batch(p)
                if candidate.batch_projects():
                    self._batch = candidate
                    if candidate.config_error:
                        ## Listed anyway — the walk finds the Projects — but
                        ## it cannot run until the file parses.
                        self._warn(f"{candidate.config_error}\n\nThe batch is "
                                   f"listed but cannot run until "
                                   f"{cfgmod.BATCH_FILENAME} is fixed.")
        except (ProjectError, ValueError) as exc:
            self._warn(str(exc))
        self._batch_choices = self._batch_choices_by_root.setdefault(p, {})

        ui_settings.add_recent_project(str(p))
        kind = ("Batch" if self._batch is not None else
                "Project" if self._project is not None else
                "Experiment" if self._experiment is not None else "Directory")
        self._log.append_line(f"{kind}: {p}")
        if self._batch is not None:
            for key, why in self._batch.skipped():
                self._log.append_line(f"[batch] {key} skipped — {why}")
            if self._batch.truncated:
                self._log.append_line(
                    f"[batch] the scan of {p} stopped early — this folder is "
                    "larger than a batch should be, and projects deeper in it "
                    "were not found. Choose one closer to the projects.")

    def _members_menu(self, point) -> None:
        """Right-click on a member row: describe it in pysurv-config."""
        item = self._members_table.itemAt(point)
        if item is None or self._project is None:
            return
        row = item.row()
        name_cell = self._members_table.item(row, 0)
        config_cell = self._members_table.item(row, 1)
        if name_cell is None:
            return
        menu = QMenu(self)
        edit_about = menu.addAction(f"Edit About… ({name_cell.text()})")
        ## A folder with no config is not a member yet: scaffold it first.
        is_member = config_cell is not None and config_cell.text() == "yes"
        edit_about.setEnabled(is_member)
        edit_about.setToolTip(
            "What this recording is, in your own words — its title, purpose, "
            "flies, protocol and what each level means — written to the "
            "about: section of its survival_config.yaml and nowhere else. No "
            "analysis reads it.")
        chosen = menu.exec(self._members_table.viewport().mapToGlobal(point))
        if chosen is edit_about:
            self._action_edit_about(self._project.directory / name_cell.text())

    def _action_edit_about(self, directory):
        """Open pysurv-config on one member's folder (ADR-0014).

        The editor writes ``about:`` and nothing else, reading the rest of the
        file as it is at save time, so it cannot undo a Focus or a script
        saved here meanwhile. Nothing the Hub shows depends on the section;
        the refresh after a save is for the warnings it may draw.
        """
        from .config_editor import ConfigEditorWindow

        window = ConfigEditorWindow(directory)

        def _saved(path: str) -> None:
            self._log.append_line(f"Saved the About of {Path(path).parent.name} "
                                  f"in {path}.")
            self._refresh_all()

        window.aboutSaved.connect(_saved)
        self._about_windows = [w for w in self._about_windows if w.isVisible()]
        self._about_windows.append(window)
        window.show()
        return window

    @busy
    def _on_member_double_clicked(self, index) -> None:
        if self._project is None:
            return
        row = index.row()
        item = self._members_table.item(row, 0)
        if item is None:
            return
        name = item.text()
        config_cell = self._members_table.item(row, 1)
        if config_cell is not None and config_cell.text() == "missing":
            ## Not a member yet, so there is nothing to load — but the row is
            ## exactly one scaffolded config away from being one, and asking
            ## is cheaper than sending the user to a button they have not
            ## found yet.
            resp = QMessageBox.question(
                self, "Create config",
                f"'{name}' has no {cfgmod.CONFIG_FILENAME}.\n\nScaffold one "
                f"from the Project Defaults and make it a member?")
            if resp == QMessageBox.StandardButton.Yes:
                self._create_member_config(name)
                self._refresh_all()
            return
        duplicates = dict(zip(self._project.duplicates(),
                              self._project.duplicate_notes()))
        if name in duplicates:
            self._warn(f"{duplicates[name]}.\n\nNothing is loaded: one data "
                       f"file is analysed once per Project.")
            return
        try:
            experiment = self._project.member(name)
            label = experiment.type.label
        except (ProjectError, ValueError) as exc:     # a config that will not parse
            self._warn(str(exc))
            return
        self._experiment = experiment
        location = experiment.data_location().provenance()
        ## Where a Referenced Data File came from, as written and resolved
        ## (ADR-0013); every other load message is as it was.
        where = (f" — data_file: {location['written']} → {location['resolved']}"
                 if location else "")
        self._log.append_line(f"Loaded {name} ({label}){where}.")
        self._refresh_all()
        ## Loading is a means, not an end, but analysing comes second: every
        ## experiment-level surface acts on the Active Focus, so the
        ## double-click lands on the Experiment panel, where the Focus is
        ## chosen (or created) above the sub-tiles that act on it.
        self._open_panel_for("experiment")

    # ── refresh ────────────────────────────────────────────────────────────

    @busy
    def _refresh_all(self) -> None:
        ## Re-read the members from disk first. Project.members() caches, and
        ## every surface below reads through it — so after a config write (an
        ## exclusion group set here, a script run, an edit in another window)
        ## the table went on showing the state the Project was loaded with,
        ## and a member that had just gone stale never said so. Cheap: one
        ## small YAML per member, which is what the status contract assumes.
        ## A config that does not parse raises a ValueError naming the file
        ## and line; said in the log rather than allowed to abort the Hub — a
        ## refresh runs after every action, so one hand-edited YAML would
        ## otherwise take the window down with it.
        try:
            if self._project is not None:
                self._project.members(reload=True)
            self._refresh_tables()
            self._refresh_focuses()
            self._refresh_action_panels()
            self._refresh_scripts()
            self._refresh_exclusion_groups()
            self._refresh_ai()
            self._refresh_project_card()
            self._refresh_tiles()
        except (ValueError, ExperimentError) as exc:
            self._log.append_line(f"! {exc}")

    def _refresh_project_card(self) -> None:
        """The Create/Load card's own state: what the fourth button will do,
        whether the member actions have anything to inherit from, and the
        summary line describing what is loaded."""
        self._set_member_actions_enabled(self._project is not None)
        self._refresh_across_button()

        ## Edit only, never "Create config…": writing a project.yaml into a
        ## directory that has none IS 'Initialize existing directory…', and
        ## two buttons doing one thing made the card look like it had four
        ## ways in when it has three.
        self._btn_edit_project_cfg.setEnabled(self._project is not None)

        if self._project is None:
            self._project_summary.setText(
                "No Project loaded. Open one, create one, or initialize a "
                "directory you already have — a standalone Experiment "
                "Directory loads without any of them (ADR-0003).")
            self._project_summary.setToolTip("")
            return

        project = self._project
        members = project.members()
        pending = project.unconfigured_dirs()
        ## DAM and Worm are named; DLife, every Project's data before the
        ## choice, is not.
        data = (f" · {cfgmod.DATA_SOURCES[project.data_source]}"
                if project.data_source != "dlife" else "")
        parts = [f"<b>{project.name}</b> · {project.type.label}{data} · "
                 f"{len(members)} member(s)"]
        if pending:
            parts.append(f"{len(pending)} directory(ies) with no config: "
                         f"{', '.join(pending[:4])}"
                         + (" …" if len(pending) > 4 else ""))
        if project.question:
            parts.append(f"Question: {project.question}")
        if project.experiment_factor:
            parts.append("Experiment as a factor: on — Test across experiments "
                         "compares the treatments the experiments share.")
        divergences = project.divergences()
        if divergences:
            ## Declared, never fatal: members address one question in
            ## different ways, and the Project Report says so on its own page.
            parts.append("Divergence: "
                         + "; ".join(d.aspect for d in divergences))
        problems = project.validate()
        if problems:
            parts.append(f"{len(problems)} problem(s) — run Validate YAMLs.")
        duplicates = project.duplicates()
        if duplicates:
            parts.append(f"{len(duplicates)} duplicate(s), not analysed: "
                         f"{', '.join(duplicates)}")
        self._project_summary.setText("<br>".join(parts))
        self._project_summary.setToolTip(str(project.directory))

    def _refresh_across_button(self) -> None:
        """Test across experiments needs a Project that turns it on."""
        from .. import across_experiments

        button = getattr(self, "_btn_across", None)
        if button is None:
            return
        if self._project is None:
            button.setEnabled(False)
            button.setToolTip("Select a Project first.")
            return
        on = self._project.experiment_factor
        button.setEnabled(on)
        if on:
            button.setToolTip(
                "For each Focus two or more experiments share: a log-rank test "
                "stratified by experiment and a Cox model with the experiment "
                "as strata, written to the Project's analysis/ folder and shown "
                "in the Project report. Curves stay one experiment at a time.")
        else:
            button.setToolTip(
                f"Off for this Project. Tick '{across_experiments.LABEL}' in "
                "Project design… to test the treatments across experiments.")

    def _refresh_tiles(self) -> None:
        ## Batch and Project are never dimmed, whatever is selected: they are
        ## the two ways INTO the Hub — their panels hold the pickers that
        ## create the state everything else waits on, so they must not read as
        ## unavailable when nothing is loaded yet.
        self._tiles["batch"].set_dimmed(False)
        if self._batch is not None:
            blocked = self._batch.blocked_count()
            headline = f"{len(self._batch.batch_projects())} project(s)"
            if blocked:
                headline += f" · {blocked} blocked"
            self._tiles["batch"].set_summary([headline, self._batch.name])
        elif self._project is not None:
            self._tiles["batch"].set_summary(
                ["selection is a project", "open its parent to batch"])
        else:
            self._tiles["batch"].set_summary(
                ["no batch selected", "click here ▸ Choose batch folder…"])

        self._tiles["project"].set_dimmed(False)
        if self._project is not None:
            members = self._project.members()
            ## Counted per Focus, the unit of analysis, and only CURRENT
            ## results: a member whose every result was Out of Date used to
            ## count as analysed, on the tile beside a table saying "re-run
            ## needed".
            declared = current = 0
            for member in members:
                try:
                    focuses = member.status(check_blocked=False).focuses
                except Exception:  # noqa: BLE001 - a broken member counts nothing
                    continue
                declared += len(focuses)
                current += sum(1 for f in focuses if f.analyzed and not f.out_of_date)
            loaded = (f"loaded: {self._experiment.name}" if self._experiment
                      else "double-click a member to load")
            self._tiles["project"].set_summary(
                [f"{len(members)} member(s) · {current}/{declared} Focuses analysed",
                 loaded,
                 "analysed = saved results that are current; Out of Date "
                 "results are not counted"])
        elif self._experiment is not None:
            self._tiles["project"].set_summary(
                ["standalone experiment", self._experiment.name])
        elif self._batch is not None:
            ## A Batch is selected but no Project inside it: the fix is
            ## double-clicking a row in the Batch panel's table.
            self._tiles["project"].set_summary(
                [self._batch.name, "double-click a project"])
        elif self._selection is None:
            ## Nothing is selected on launch, so the tile has to say where the
            ## way in is: nothing outside the panels has an Open button.
            self._tiles["project"].set_summary(
                ["nothing selected", "click here ▸ Open project…"])
        else:
            self._tiles["project"].set_summary(
                ["not a project yet", "Project ▸ Create / Initialize"])

        has_exp = self._experiment is not None
        ## The Experiment tile fronts the four sub-tiles, so it carries their
        ## shared gate: dimmed (and refusing to open) until a member or a
        ## standalone experiment is loaded.
        self._tiles["experiment"].set_dimmed(not has_exp)
        if has_exp:
            status = self._experiment.status()
            active = self._experiment.active()
            fstatus = next((f for f in status.focuses
                            if active is not None and f.name == active.name), None)
            self._tiles["experiment"].set_summary(
                [f"loaded: {self._experiment.name}",
                 f"focus: {active.name}" if active is not None
                 else self._experiment.type.label])
        else:
            self._tiles["experiment"].set_summary(
                ["no experiment loaded", "double-click a member"])
        for key in ("qc", "analyze", "plots", "scripts"):
            self._subtiles[key].set_dimmed(not has_exp)
        if has_exp:
            self._subtiles["analyze"].set_summary(
                [f"focus: {fstatus.name}" if fstatus else self._experiment.type.label,
                 (f"{fstatus.n_total or '—'} individuals · {fstatus.state}"
                  if fstatus and fstatus.analyzed
                  else (fstatus.state if fstatus else "not analysed yet"))])
            excluded = self._chambers_excluded(self._experiment)
            self._subtiles["qc"].set_summary(
                [f"group: {self._experiment.exclusion_group or 'none'}",
                 f"{'—' if excluded is None else excluded} chamber(s) excluded",
                 "chambers of this data file that the active group and the "
                 "workbook's ChamberFlags remove from every Focus's next run"])
            ## The Headline Figure is a property of the Focus, not the type:
            ## the faceted KM when the Active Focus crosses factors.
            shape = (self._experiment.estimated_shape(active)
                     if active is not None else None)
            self._subtiles["plots"].set_summary(
                [f"focus shape: {fstatus.shape or (shape.describe() if shape else '—')}"
                 if fstatus
                 else f"{len(self._experiment.type.plot_ids())} figure(s) in the set",
                 f"headline: {self._experiment.type.headline_for(shape) or '—'}"])
            self._subtiles["scripts"].set_summary(
                [f"{len(self._experiment.scripts())} experiment script(s)",
                 f"{len(self._project.scripts()) if self._project else 0} "
                 f"project script(s)"])
        else:
            for key, hint in (("qc", "load an experiment"),
                              ("analyze", "load an experiment to analyse"),
                              ("plots", "load an experiment"),
                              ("scripts", "load one to run scripts")):
                self._subtiles[key].set_summary([hint, ""])

        ## The AI tile is about the SUBJECT as much as the provider key: with
        ## a key but no Project loaded it used to sit lit next to a dimmed AI
        ## card.
        providers = self._ai_provider.count()
        if not providers:
            self._subtiles["ai"].set_dimmed(True)
            self._subtiles["ai"].set_summary(["no API key", "add one to .env"])
        else:
            ready = self._project is not None
            self._subtiles["ai"].set_dimmed(not ready)
            self._subtiles["ai"].set_summary(
                [f"{providers} provider(s)",
                 "per Focus + across Focuses" if ready
                 else "select a project first"])
        self._refresh_card_dimming()
        self._refresh_report_button()

        rows = [("Selection", str(self._selection or "none"))]
        if self._project is not None:
            rows.append(("Project", f"{self._project.name} · "
                                    f"{self._project.type.label}"))
        if self._experiment is not None:
            rows.append(("Experiment", f"{self._experiment.name} · "
                                       f"{self._experiment.type.label}"))
            ## "Which experiment" without "which Focus" is half an answer:
            ## every figure and p-value depends on the slice.
            active = self._experiment.active()
            rows.append(("Focus", f"{active.name} — {active.describe()}"
                         if active is not None else "none resolved"))
        else:
            rows.append(("Experiment", "none loaded"))
        ## Last, because the readout shows only its first rows and spills the
        ## rest into the tooltip: placed after Project, the question pushed
        ## the Focus row out of sight exactly when an experiment was loaded,
        ## and the Focus is the half of the answer that changes the numbers.
        if self._project is not None and self._project.question:
            rows.append(("Question", self._project.question))
        self._status_panel.set_rows(rows)

    def _refresh_report_button(self) -> None:
        """View reports needs something to view.

        Enabled on the Project report OR any member report: unlike the sister
        app there is nothing pooled to lay beside the members, so one half on
        its own is still a useful thing to open.
        """
        button = getattr(self, "_btn_view_reports", None)
        if button is None:
            return
        if self._project is None:
            button.setEnabled(False)
            button.setToolTip("Select a Project first.")
            return
        members = self._member_report_paths(self._project)
        project_report = self._project.report_path.is_file()
        button.setEnabled(project_report or bool(members))
        if project_report and members:
            button.setToolTip(f"Open the Project report and {len(members)} "
                              "member report(s), each in your PDF viewer.")
        elif project_report:
            button.setToolTip("Open the Project report. No member reports yet.")
        elif members:
            button.setToolTip(f"Open {len(members)} member report(s). No "
                              "Project report yet — run Project report first.")
        else:
            button.setToolTip("No reports yet — run Project report first.")

    def _refresh_card_dimming(self) -> None:
        """Grey the cards whose actions have no subject yet.

        Same gating as the buttons inside them (and the tiles above them):
        everything experiment-level waits on a loaded Member Experiment, and
        the AI narrative waits on a Project. The cards stay live — dimming
        says "nothing to act on", not "do not touch" — which is why the Batch
        and Project panels are absent from this list: they hold the pickers
        that create the state everything else waits on.
        """
        loaded = self._experiment is not None
        for key, ready in (("qc", loaded), ("analyze", loaded),
                           ("plots", loaded), ("scripts", loaded),
                           ("ai", self._project is not None
                            and self._ai_provider.count() > 0)):
            for card in self._panels[key].cards():
                card.set_dimmed(not ready)
        ## The Project panel is mixed: its first card carries Open and Create,
        ## which must stay bright with nothing selected, while the two below
        ## it act on a Project that may not exist yet.
        for card in (self._project_members_card, self._project_actions_card,
                     self._project_scripts_card):
            card.set_dimmed(self._project is None)

    def _refresh_tables(self) -> None:
        self._filling_batch_table = True
        try:
            self._refresh_batch_table()
        finally:
            self._filling_batch_table = False
        self._refresh_members_table()

    def _on_batch_item_changed(self, item) -> None:
        """Record a tick the user made — not one a rebuild made."""
        if self._filling_batch_table or item.column() != 0:
            return
        self._batch_choices[item.text()] = item.checkState() == Qt.CheckState.Checked

    def _refresh_batch_table(self) -> None:
        ## Rebuilding must not silently re-check a Project the user unchecked;
        ## a row nobody decided is checked exactly when it can run — one with
        ## nothing usable can only produce a failure, and one repaired since
        ## becomes runnable and joins. Carrying the previous check column
        ## instead froze a repaired Project unchecked for the session.
        self._batch_table.setRowCount(0)
        live = self._batch is not None
        self._batch_empty.setVisible(not live)
        ## Off while a Batch Run goes: Rescan and the picker change the Batch
        ## the run is reading on its own thread, and the table's repairs and
        ## Run batch would start a second review of it.
        for widget in self._batch_widgets:
            widget.setEnabled(live and not self._batch_running)
        if not live:
            ## Clear the picker too. Leaving the previous Batch's central
            ## project_scripts: listed made a designation from a folder the
            ## user had navigated away from look like it was still in force.
            self._batch_script.clear()
        if self._batch is not None:
            for entry in self._batch.batch_projects():
                try:
                    project = Project(entry.directory)
                    type_label = project.type.label
                    report = "yes" if project.report_path.is_file() else "no"
                except Exception as exc:  # noqa: BLE001 - a bad Project still lists
                    type_label, report = f"error: {exc}", "—"
                blocked = entry.blocked
                self._append_row(self._batch_table, [
                    entry.key, type_label,
                    f"{len(entry.usable)}/{len(entry.members)}", report,
                    f"{len(blocked)} blocked" if blocked else "ok",
                ])
                row = self._batch_table.rowCount() - 1
                item = self._batch_table.item(row, 0)
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                wanted = self._batch_choices.get(entry.key, entry.runnable)
                item.setCheckState(Qt.CheckState.Checked if wanted
                                   else Qt.CheckState.Unchecked)
                item.setToolTip(str(entry.directory))
                if blocked:
                    ## Red, with the reasons in the tooltip: the panel has no
                    ## room for them and the preflight is one click away.
                    brush = QBrush(blocked_color())
                    detail = "\n".join(m.describe() for m in blocked)
                    for column in range(self._batch_table.columnCount()):
                        cell = self._batch_table.item(row, column)
                        if cell is not None:
                            cell.setForeground(brush)
                            cell.setToolTip(
                                f"{entry.key}\n\n{detail}" if column == 0
                                else detail)
            self._batch_script.clear()
            from ..script_editor import project_actions

            ## The leading entry designates nothing: each Project runs its own
            ## 'batch' script. It stays first so a Batch needs no batch.yaml
            ## until someone deliberately designates one script for all.
            self._batch_script.addItem(BATCH_OWN_SCRIPT_ITEM)
            names = [s["name"] for s in self._batch.project_scripts()]
            names += [n for n in project_actions.builtin_names() if n not in names]
            self._batch_script.addItems(names)
            if self._batch.designated_script:
                ## A designation naming a script only some Projects carry is
                ## still the designation in force — listed, rather than the
                ## picker reading "each project's own" while it applies.
                idx = self._batch_script.findText(self._batch.designated_script)
                if idx < 0:
                    self._batch_script.addItem(self._batch.designated_script)
                    idx = self._batch_script.count() - 1
                self._batch_script.setCurrentIndex(idx)

    def _refresh_members_table(self) -> None:
        self._members_table.setRowCount(0)
        if self._project is not None:
            for member in self._project.members():
                st = member.status()
                focuses = st.focuses
                ## The layout half of being blocked — no data file, or several
                ## and no `data_file:` — is a property of the directory, not of
                ## any Focus, so the Focus states below never saw it and such a
                ## member read as a normal row until a run failed on it.
                try:
                    place = layout_mod.classify(member.directory)
                except ValueError as exc:         # its config does not parse
                    place = layout_mod.MemberLayout(
                        member.directory, member.name, layout_mod.UNREADABLE,
                        str(exc), configured=True)
                ## Per Focus, because the Focus is the unit of analysis: "2/3"
                ## says one slice still needs running, and "re-run needed"
                ## beats a bare date — the saved results are real, they just
                ## describe a slice or a population the config no longer asks
                ## for.
                current = st.n_analyzed
                if place.blocked:
                    analysed = f"blocked: {place.status}"
                elif st.blocked:
                    analysed = f"{current}/{len(focuses)} · {len(st.blocked)} blocked"
                elif st.out_of_date:
                    analysed = "re-run needed"
                elif focuses:
                    analysed = (f"{current}/{len(focuses)}" if current < len(focuses)
                                else (st.analyzed_at or "yes"))
                else:
                    analysed = "no"
                names = ", ".join(f.name for f in focuses[:3]) + \
                    (" …" if len(focuses) > 3 else "")
                ## One slice's N, never a sum — each Focus is its own slice and
                ## they overlap. Which slice is said in the cell's tooltip.
                active = self._experiment.active() if self._is_loaded(member) else None
                shown = self._shown_slice(st, active)
                self._append_row(self._members_table, [
                    member.name,
                    "yes",
                    f"{len(focuses)}: {names}" if focuses else "—",
                    str(shown.n_total) if shown is not None and shown.n_total else "—",
                    analysed,
                    st.exclusion_group or "none",
                ])
                row = self._members_table.rowCount() - 1
                if shown is not None:
                    which = ("the Active Focus" if active is not None
                             and shown.name == active.name
                             else "the largest Focus with current results")
                    self._members_table.item(row, 3).setToolTip(
                        f"N of Focus {shown.name} — {which}.")
                trouble = [f for f in focuses
                           if f.blocked or (f.analyzed and f.out_of_date)]
                if place.blocked or trouble:
                    brush = QBrush(blocked_color())
                    lines = []
                    if place.blocked:
                        lines.append(f"Blocked — {place.detail or place.status}. "
                                     + self._member_fix_hint(place))
                    lines += [
                        f"{f.name}: blocked — {'; '.join(f.blocked)}" if f.blocked
                        else f"{f.name}: out of date — {'; '.join(f.out_of_date_reasons)}"
                        for f in trouble]
                    detail = "\n".join(lines)
                    for column in range(self._members_table.columnCount()):
                        cell = self._members_table.item(row, column)
                        if cell is not None:
                            cell.setForeground(brush)
                            cell.setToolTip(detail)
            ## A duplicate is not a member — an earlier one already reads its
            ## data file (ADR-0013) — but it has a config, so it is listed
            ## the way a blocked member is, and says which member is kept.
            for note, name in zip(self._project.duplicate_notes(),
                                  self._project.duplicates()):
                self._append_row(self._members_table, [
                    name, "yes", "—", "—", f"blocked: {layout_mod.DUPLICATE}",
                    "—",
                ])
                row = self._members_table.rowCount() - 1
                brush = QBrush(blocked_color())
                for column in range(self._members_table.columnCount()):
                    cell = self._members_table.item(row, column)
                    if cell is not None:
                        cell.setForeground(brush)
                        cell.setToolTip(f"Blocked — {note}. Decide which member "
                                        f"should read that file.")
            ## The third state, listed rather than left invisible: a folder in
            ## the Project with no survival_config.yaml is not a member, so
            ## nothing else in the Hub can see it — and a table that shows
            ## only the members says a half-set-up Project is a complete one.
            for item in layout_mod.initializable_dirs(self._project.directory):
                self._append_row(self._members_table, [
                    item.name, "missing", "—", "—", "—", "—",
                ])
                row = self._members_table.rowCount() - 1
                brush = QBrush(blocked_color())
                detail = (item.detail or "No survival_config.yaml — "
                          "double-click to scaffold one from the Project "
                          "Defaults.")
                for column in range(self._members_table.columnCount()):
                    cell = self._members_table.item(row, column)
                    if cell is not None:
                        cell.setForeground(brush)
                        cell.setToolTip(detail)
            self._project_script.clear()
            from ..script_editor import project_actions

            names = [s["name"] for s in self._project.scripts()]
            names += [n for n in project_actions.builtin_names() if n not in names]
            self._project_script.addItems(names)

    @staticmethod
    def _append_row(table: QTableWidget, values: list[str]) -> None:
        row = table.rowCount()
        table.insertRow(row)
        for col, value in enumerate(values):
            table.setItem(row, col, QTableWidgetItem(str(value)))

    @staticmethod
    def _chambers_excluded(experiment) -> int | None:
        """How many of the data file's chambers the active configuration
        removes — the Exclusion Group plus the workbook's ChamberFlags.

        Configuration, like the group named beside it, so it no longer comes
        from whichever Focus happened to be analysed first (under whatever
        group was active then). Chambers a group lists that the file does not
        have are not counted, and a CSV, which has no chamber identities,
        removes none. ``None`` when the data file cannot be read.
        """
        from ..domain.focus import norm_chamber

        design = experiment.try_design()
        if design is None:
            return None
        if not design.chamber_cells:
            return 0
        try:
            excluded = {norm_chamber(c) for c in experiment.all_excluded_chambers()}
        except Exception:  # noqa: BLE001 - an unreadable qc file counts nothing
            return None
        present = {norm_chamber(chamber) for chamber, _cell in design.chamber_cells}
        return len(present & excluded)

    def _is_loaded(self, member) -> bool:
        """Whether *member* is the experiment loaded in the Hub. By directory:
        a refresh re-reads the members, so the objects are never the same."""
        return (self._experiment is not None
                and Path(member.directory) == Path(self._experiment.directory))

    @staticmethod
    def _shown_slice(status, active=None):
        """The Focus whose numbers stand for a member in one cell: the Active
        Focus's when it has current results, otherwise the largest Focus that
        does. ``None`` when nothing current exists.

        Never the first analysed Focus in file order — that was an arbitrary
        slice, out-of-date ones included, presented as the member's N.
        """
        current = [f for f in status.focuses if f.analyzed and not f.out_of_date]
        if active is not None:
            for focus in current:
                if focus.name == active.name:
                    return focus
        return max(current, key=lambda f: f.n_total or 0, default=None)

    @staticmethod
    def _member_fix_hint(place) -> str:
        """What clears a member's layout block, in the words of the button
        that does it."""
        if place.fix == "data_file":
            return ("Name the experiment's file with Experiment configs… → "
                    "Set data file….")
        if place.status == layout_mod.NO_DATA:
            return ("Put its .xlsx/.csv/.tsv in data/ (or the directory root), "
                    "or point `data_file:` at it.")
        if place.status == layout_mod.CONFLICT:
            return ("Remove `data_file:` to analyse the local file, or move the "
                    "local file out to keep reading the referenced one.")
        return "It has to be sorted out by hand."

    def _refresh_action_panels(self) -> None:
        """Rebuild the Analyze and Plots cards for the Active Focus (ADR-0012).

        Each card is a checkbox per item its set offers — the type's Analysis
        Set, its Plot Set — over the one button that runs them. A box's tick
        is the config's ``omit:``, so what the Hub runs is what a script or a
        Batch Run runs. The individual actions remain the script vocabulary;
        as buttons they were a dozen ways to run one analysis piecemeal.
        """
        analyze = self._analyze_card.body_layout()
        plots = self._plot_actions_card.body_layout()
        for layout in (analyze, plots):
            while layout.count():
                item = layout.takeAt(0)
                widget = item.widget()
                if widget is not None:
                    widget.setParent(None)

        experiment = self._experiment
        if experiment is None:
            ## Wrapped: an unwrapped label is as wide as its text, and these
            ## two were wider than the narrow sub-panels they sit in.
            for layout, text in ((analyze, "Load an experiment to see its analyses."),
                                 (plots, "Load an experiment to see its plots.")):
                empty = QLabel(text)
                empty.setWordWrap(True)
                layout.addWidget(empty)
            return

        exp_type = experiment.type
        active = experiment.active()
        shape = experiment.estimated_shape(active) if active is not None else None
        omit_analyses = experiment.omitted("analyses")
        offered = exp_type.analysis_set_for(shape)
        for analysis in offered:
            analyze.addWidget(with_help(self._selection_box(
                "analyses", analysis, shape, checked=analysis.id not in omit_analyses),
                analysis_topic(analysis.id)))
        run = ActionButton("Run analysis", Category.ANALYZE, icon_name="analyze")
        run.setToolTip("Run the ticked analyses and figures under the Active "
                       "Focus, and write the results and the report to "
                       "analysis/<focus>/.")
        run.clicked.connect(lambda: self._run_action("run_analysis"))
        analyze.addWidget(run)
        self._add_not_offered(analyze, active, list(exp_type.analyses_not_offered(shape)))

        labels = {a.id: a.label for a in exp_type.analysis_set}
        omit_plots = experiment.omitted("plots")
        for plot in exp_type.plot_set_for(shape):
            needs = [labels.get(n, n) for n in plot.needs if n in omit_analyses]
            plots.addWidget(with_help(self._selection_box(
                "plots", plot, shape, checked=plot.id not in omit_plots,
                needs=needs), plot_topic(plot.id)))
        generate = ActionButton("Generate plots", Category.PLOTS, icon_name="plot")
        generate.setToolTip("Draw the ticked figures for the Active Focus into "
                            "tabs, and save them to analysis/<focus>/plots/.")
        generate.clicked.connect(self._generate_plots)
        plots.addWidget(generate)
        self._add_not_offered(plots, active, list(exp_type.plots_not_offered(shape))
                              if shape is not None else [])

    def _selection_box(self, kind: str, item, shape, *, checked: bool,
                       needs: list[str] | None = None) -> QCheckBox:
        """One analysis or figure: ticked = included in every run."""
        box = QCheckBox(item.label)
        box.setChecked(checked)
        tip = item.caption
        if shape is not None:
            ok, reason = shape.admits(item.requires)
            if not ok:
                ## Relevant but not computable: the question is asked and the
                ## data cannot answer it — greyed, with the reason, where it
                ## would be ticked.
                tip += f"\n\nNot applicable to Focus {shape.focus_name}: {reason}."
                box.setEnabled(False)
        if needs:
            tip += (f"\n\nDraws from {', '.join(needs)} — tick it on the "
                    f"Analyze panel to draw this figure.")
            box.setEnabled(False)
        box.setToolTip(tip)
        box.toggled.connect(
            lambda on, k=kind, i=item: self._set_included(k, i, on))
        return box

    def _add_not_offered(self, layout, active, items: list) -> None:
        """One quiet line, so a missing box reads as a property of the Focus
        rather than a fault: what is not offered, and why."""
        if not items or active is None:
            return
        from ..domain.focus import requirement

        reasons = {requirement(i.requires).relevant(active)[1]
                   for i in items if i.requires is not None}
        note = QLabel(f"Not offered for Focus {active.name}: "
                      + ", ".join(i.label for i in items) + ".")
        note.setWordWrap(True)
        note.setToolTip("\n".join(sorted(r for r in reasons if r)))
        note.setStyleSheet("color: palette(mid); font-style: italic;")
        layout.addWidget(note)

    def _set_included(self, kind: str, item, included: bool) -> None:
        experiment = self._experiment
        if experiment is None:
            return
        try:
            experiment.set_included(kind, item.id, included)
        except (ExperimentError, ValueError, OSError) as exc:
            ## A config that does not parse refuses every write; put the box
            ## back to what the file says rather than let it lie.
            self._warn(str(exc))
            QTimer.singleShot(0, self._refresh_action_panels)
            return
        self._log.append_line(
            f"{item.label}: {'included in' if included else 'left out of'} "
            f"{experiment.name}'s runs — {cfgmod.CONFIG_FILENAME} omit:.")
        if kind == "analyses":
            ## A figure may draw from what was just unticked. Deferred: this
            ## runs inside the box's own signal, and the rebuild deletes it.
            QTimer.singleShot(0, self._refresh_action_panels)

    def _generate_plots(self) -> None:
        """Draw the ticked Plot Set for the Active Focus into tabs."""
        from .. import pipeline

        experiment = self._experiment
        if experiment is None:
            return
        focus = experiment.active()

        def _job():
            figures = pipeline.render_plots(experiment, focus=focus, log=print)
            return figures or "No figures drawn — tick some on the Plots panel."

        label = f"Generate plots — {focus.name}" if focus is not None else "Generate plots"
        self._spawn(label, _job)

    def _refresh_scripts(self) -> None:
        self._scripts_combo.clear()
        if self._experiment is None:
            return
        from ..script_editor import project_actions

        names = [s["name"] for s in self._experiment.scripts()]
        names += [n for n in project_actions.BUILTIN_EXPERIMENT_SCRIPTS
                  if n not in names]
        self._scripts_combo.addItems(names)

    def _refresh_other_deaths(self) -> None:
        """Show Other deaths: for a worm plate workbook, set to what a run
        would use; hide it for any other data."""
        row = getattr(self, "_other_deaths_row", None)
        if row is None:
            return
        shown = self._experiment is not None and self._experiment.reads_worm_workbook()
        row.setVisible(shown)
        if shown:
            index = self._other_deaths_combo.findData(self._experiment.other_deaths())
            self._other_deaths_combo.setCurrentIndex(max(index, 0))

    def _action_set_other_deaths(self) -> None:
        if self._experiment is None:
            return
        setting = self._other_deaths_combo.currentData()
        if setting == self._experiment.other_deaths():
            return
        try:
            self._experiment.set_other_deaths(setting)
        except (ValueError, OSError) as exc:
            self._warn(str(exc))
            self._refresh_other_deaths()
            return
        self._reload_from_disk()
        self._log.append_line(
            f"OtherDead worms of {self._experiment.name}: "
            f"{worm.describe_other_deaths(setting)} — written to "
            f"{cfgmod.CONFIG_FILENAME} for every future run.")
        self._refresh_all()

    def _refresh_exclusion_groups(self) -> None:
        self._refresh_other_deaths()
        self._group_combo.clear()
        hint = getattr(self, "_group_hint", None)
        if self._experiment is None:
            if hint is not None:
                hint.setText("")
            return
        from .. import exclusions

        groups = exclusions.list_groups(self._experiment.directory)
        self._group_combo.addItem(NO_GROUP_LABEL)
        self._group_combo.addItems(groups)
        if hint is not None:
            if groups:
                hint.setText("")
            else:
                hint.setText(
                    "No group excludes any chamber yet, so every chamber is "
                    "analysed. To leave some out, open the Chamber QC viewer, "
                    "flag them, and Save Exclusions… under a name; it will be "
                    "listed here. (Long-format data has no chambers, and "
                    "then there is nothing to exclude.)")
        active = self._experiment.exclusion_group
        if active:
            idx = self._group_combo.findText(active)
            if idx >= 0:
                self._group_combo.setCurrentIndex(idx)
            else:
                self._group_combo.setEditText(active)
        else:
            self._group_combo.setCurrentIndex(0)
        ## A name typed here that no saved group carries excludes NOTHING —
        ## warn beside the picker rather than let it look like a policy.
        if active and active not in groups and hint is not None:
            hint.setText(
                f"The active group {active!r} is not in "
                f"qc/remove_chambers.csv — it currently excludes no chambers.")

    def _refresh_ai(self) -> None:
        from ..ai import narrative

        self._ai_provider.clear()
        try:
            providers = narrative.available_providers()
        except Exception:  # noqa: BLE001 - a missing optional package is not fatal
            providers = []
        self._ai_provider.addItems([p.name for p in providers])
        self._ai_status.setText(
            "No provider configured — set ANTHROPIC_API_KEY or OPENAI_API_KEY "
            "in your environment or a .env file." if not providers else
            f"Ready: {', '.join(p.name for p in providers)}."
        )

    # ── running work ───────────────────────────────────────────────────────

    def _spawn(self, name: str, fn, *, batch: bool = False) -> None:
        if self._worker is not None and self._worker.isRunning():
            self._warn("A task is already running.")
            return
        self._log.append_line(f"▶ {name}")
        ## A task may return figures, each a tab in the dock; a failure's
        ## traceback goes to the log, and the line under it says why, in one
        ## line (on Windows, a file open in Excel is named, with what to do).
        worker = TaskWorker(
            name, fn, figures=True,
            failure_text="{task} failed: {reason} — see the log above for details.")
        ## append_STREAM: log_text carries raw stdout chunks, and `print`
        ## writes its text and its terminator separately. Treating each chunk
        ## as a finished line put a blank row after every printed line and
        ## broke wide pandas tables apart.
        worker.log_text.connect(self._log.append_stream)
        worker.figure_ready.connect(self._on_figure)
        worker.finished_ok.connect(lambda msg: self._log.append_line(f"✔ {msg}"))
        worker.failed.connect(lambda msg: self._log.append_line(f"✘ {msg}"))
        if batch:
            ## Before _refresh_all, which turns the Batch's controls back on.
            self._batch_running = True
            worker.finished.connect(self._end_batch_run)
        worker.finished.connect(self._refresh_all)
        if not batch:
            ## A report written by this task opens as a tab. A Batch Run
            ## writes one per member, so it does not: View reports opens them.
            from .. import report_events

            def _announce(path: Path, title: str) -> None:
                self._report_relay.ready.emit(str(path), title)

            report_events.add_listener(_announce)
            self._report_listener = _announce
            worker.finished.connect(
                lambda: report_events.remove_listener(_announce))
        ## The spinning pointer for as long as the task runs, so a long run
        ## reads as working rather than stuck. Stopped once, from `finished`,
        ## whatever the outcome.
        worker.finished.connect(self._working.stop)
        self._worker = worker
        self._working.start()
        if batch:
            self._refresh_batch_controls()
        worker.start()

    def _end_batch_run(self) -> None:
        self._batch_running = False

    def _refresh_batch_controls(self) -> None:
        """Turn the Batch's controls on or off, as _refresh_batch_table
        does, without rebuilding its table."""
        live = self._batch is not None and not self._batch_running
        for widget in self._batch_widgets:
            widget.setEnabled(live)

    def _on_figure(self, title: str, figure) -> None:
        self._plots.add_figure(title, figure)

    def open_report(self, path: Path, title: str, *, stale: bool = False) -> bool:
        """Show a report's Markdown copy as a tab in the output dock.

        Runs on the GUI thread. Opening the same report again replaces its tab.
        A report with no ``.md`` (made before the Markdown copy existed) opens
        nothing and says so in the log. A *stale* report is titled
        "(out of date)": shown, not rewritten.
        """
        from labkit.ui.zoom import ZoomableMarkdownView

        path = Path(path)
        if not path.is_file():
            self._log.append_line(
                f"[report] no Markdown copy of {title} at {path} — "
                "run the report again to see it here.")
            return False
        try:
            view = ZoomableMarkdownView(path)
        except Exception as err:  # noqa: BLE001
            self._log.append_line(f"[report] could not open {path.name}: {err}")
            return False
        label = f"{title} (out of date)" if stale else title
        self._plots.add_widget(label, view, replace_existing=True)
        return True

    def _run_action(self, key: str) -> None:
        """Execute one action under the Active Focus — the same action a
        script step names (Run analysis is ``run_analysis``)."""
        from ..script_editor import actions as action_mod
        from ..script_editor.spec import RunContext

        from ..domain.focus import NotApplicable

        experiment = self._experiment
        if experiment is None:
            return
        action = action_mod.registry_for(experiment.type)[key]
        focus = experiment.active()
        figures: list = []

        def _job():
            ctx = RunContext(
                project_dir=experiment.directory,
                experiment=experiment,
                log=print,
                figure=lambda title, fig: figures.append((title, fig)),
                assume_censored=experiment.type.resolve_assume_censored(
                    experiment.config),
                exclusion_group=experiment.exclusion_group,
                focus=focus,
            )
            if key not in {"load_data", "run_analysis"}:
                # Every other action needs data; loading it here keeps a
                # single button click self-contained.
                action_mod.POOL["load_data"].execute({}, ctx)
            try:
                action.execute({}, ctx)
            except NotApplicable as exc:
                ## Not an error: a real action this slice does not admit.
                return (f"{action.title}: not applicable to Focus "
                        f"{focus.name if focus else '—'} — {exc.reason}")
            return figures or f"{action.title} complete."

        label = f"{action.title} — {focus.name}" if focus is not None else action.title
        self._spawn(label, _job)

    # ── Focuses ────────────────────────────────────────────────────────────

    def _refresh_focuses(self) -> None:
        """The Active Focus selector, its shape line and the results that no
        Focus names."""
        combo = self._focus_combo
        blocked = combo.blockSignals(True)
        combo.clear()
        experiment = self._experiment
        if experiment is None:
            combo.blockSignals(blocked)
            self._focus_shape.setText("Load an experiment to choose a Focus.")
            self._orphan_row.setVisible(False)
            self._focus_delete_btn.setEnabled(False)
            return
        status = experiment.status()
        by_name = {f.name: f for f in status.focuses}
        focuses = experiment.focuses()
        for focus in focuses:
            fs = by_name.get(focus.name)
            combo.addItem(f"{focus.name} — {fs.state if fs else '?'}", focus.name)
        ## The last Focus stays: an experiment needs one.
        self._focus_delete_btn.setEnabled(len(focuses) > 1)
        active = experiment.active()
        if active is not None:
            index = combo.findData(active.name)
            combo.setCurrentIndex(index if index >= 0 else 0)
        combo.blockSignals(blocked)

        fs = by_name.get(active.name) if active is not None else None
        if active is None:
            self._focus_shape.setText("No Focus could be resolved — is the data "
                                      "file readable?")
        else:
            from ..domain.focus import describe_offer

            parts = [active.describe(experiment.try_design())]
            shape = experiment.estimated_shape(active)
            if shape is not None:
                parts.append(f"shape {shape.describe()}")
            parts.append(describe_offer(active, shape))
            if fs is not None and fs.not_applicable:
                parts.append("not applicable last run: "
                             + "; ".join(a for a, _ in fs.not_applicable))
            if fs is not None and fs.blocked:
                parts.append("BLOCKED — " + "; ".join(fs.blocked))
            elif fs is not None and fs.out_of_date:
                parts.append("out of date — " + "; ".join(fs.out_of_date_reasons))
            self._focus_shape.setText(" · ".join(parts))

        notes = []
        if status.orphaned:
            notes.append("Orphaned results (no Focus names them): "
                         + ", ".join(status.orphaned))
        if status.legacy_results:
            ## A re-run writes into analysis/<focus>/ and never touches the
            ## bare files, so "re-run to replace them" left them there for
            ## good. Delete… is the only thing that removes them.
            notes.append("Pre-Focus results in analysis/ — never adopted and "
                         "never replaced by a re-run; Delete… removes them.")
        self._orphan_label.setText(" · ".join(notes))
        self._orphan_row.setVisible(bool(notes))

    def _on_focus_changed(self, _index: int) -> None:
        if self._experiment is None:
            return
        name = self._focus_combo.currentData()
        if name and name != self._experiment.active_focus:
            self._experiment.active_focus = name
            self._log.append_line(f"Active Focus: {name}")
            self._refresh_all()

    @busy
    def _action_edit_focuses(self, new: bool = False) -> None:
        if self._experiment is None:
            self._warn("Load an experiment first.")
            return
        from .focus_window import FocusWindow

        active = self._experiment.active()
        try:
            dialog = FocusWindow(self, self._experiment,
                                 select=active.name if active else None,
                                 new=new, log=self._log.append_line)
        except Exception as exc:  # noqa: BLE001 - an unreadable file says why
            self._warn(f"The Focus window could not read this experiment's "
                       f"data:\n{exc}")
            return
        if dialog.exec() == QDialog.DialogCode.Accepted:
            if dialog.selected_name:
                self._experiment.active_focus = dialog.selected_name
            self._refresh_all()

    def _action_delete_focus(self) -> None:
        """Delete the Active Focus, asking first whether its results go too.

        Kept, they are listed as Orphaned Results, to adopt or delete later;
        the last Focus is refused, as the Focus window refuses it."""
        experiment = self._experiment
        if experiment is None:
            self._warn("Load an experiment first.")
            return
        focus = experiment.active()
        if focus is None:
            return
        if len(experiment.focuses()) == 1:
            self._warn(f"'{focus.name}' is this experiment's only Focus, and "
                       f"an experiment needs at least one. Create another "
                       f"(New…) before deleting it.")
            return
        folder = experiment.focus_dir(focus)
        had_results = folder.is_dir()
        answer = self._ask_delete_focus(focus.name, folder.name, had_results)
        if answer is None:
            return
        results = answer == "results"
        try:
            experiment.delete_focus(focus.name, results=results)
        except Exception as exc:  # noqa: BLE001 - the config says why
            self._warn(str(exc))
            return
        if results:
            self._log.append_line(f"Deleted Focus {focus.name} and its results "
                                  f"(analysis/{folder.name}/).")
        elif had_results:
            self._log.append_line(f"Deleted Focus {focus.name}; its results in "
                                  f"analysis/{folder.name}/ are now Orphaned "
                                  f"Results.")
        else:
            self._log.append_line(f"Deleted Focus {focus.name}.")
        self._refresh_all()

    def _ask_delete_focus(self, name: str, folder: str,
                          has_results: bool) -> str | None:
        """Ask before a Focus is deleted: ``"results"`` (its results go too),
        ``"keep"`` (they stay, as Orphaned Results), or ``None`` to cancel."""
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle("Delete Focus")
        cancel = box.addButton(QMessageBox.StandardButton.Cancel)
        with_results = None
        if has_results:
            box.setText(f"Delete Focus '{name}'?\n\nIts results are in "
                        f"analysis/{folder}/. Delete them too, or keep them as "
                        f"Orphaned Results to adopt or delete later?")
            with_results = box.addButton(
                "Delete Focus and results", QMessageBox.ButtonRole.DestructiveRole)
            keep = box.addButton("Delete Focus, keep results",
                                 QMessageBox.ButtonRole.AcceptRole)
        else:
            box.setText(f"Delete Focus '{name}'? It has no results yet.")
            keep = box.addButton("Delete Focus", QMessageBox.ButtonRole.AcceptRole)
        box.setDefaultButton(keep)
        box.exec()
        clicked = box.clickedButton()
        if clicked is None or clicked is cancel:
            return None
        return "results" if clicked is with_results else "keep"

    def _action_adopt_orphan(self) -> None:
        experiment = self._experiment
        if experiment is None:
            return
        orphans = experiment.orphaned_results()
        if not orphans:
            self._warn("There are no orphaned results to adopt — pre-Focus "
                       "results record no Focus, so they are never adopted.")
            return
        source = self._prompt_choice("Adopt results", "Orphaned results:", orphans)
        if not source:
            return
        free = [f.name for f in experiment.focuses()
                if not experiment.focus_dir(f).exists()]
        if not free:
            self._warn("Every Focus already has results — create or rename one "
                       "first.")
            return
        target = self._prompt_choice("Adopt results", f"Make analysis/{source}/ "
                                     f"the results of:", free)
        if not target:
            return
        try:
            experiment.adopt_orphan(source, target)
        except Exception as exc:  # noqa: BLE001
            self._warn(str(exc))
            return
        self._log.append_line(f"Adopted analysis/{source}/ as Focus {target}'s "
                              f"results.")
        self._refresh_all()

    def _action_delete_results(self) -> None:
        experiment = self._experiment
        if experiment is None:
            return
        choices = list(experiment.orphaned_results())
        legacy = "pre-Focus results"
        if experiment.legacy_results():
            choices.append(legacy)
        if not choices:
            return
        choice = self._prompt_choice("Delete results", "Delete:", choices)
        if not choice:
            return
        resp = QMessageBox.question(self, "Delete results",
                                    f"Delete {choice} from analysis/? This "
                                    f"cannot be undone.")
        if resp != QMessageBox.StandardButton.Yes:
            return
        experiment.delete_results(None if choice == legacy else choice)
        self._log.append_line(f"Deleted {choice}.")
        self._refresh_all()

    # ── actions ────────────────────────────────────────────────────────────

    @busy
    def _action_run_batch(self, focus: str | None = None) -> None:
        """Review, then run.

        The preflight is always shown — with recursive discovery the folder
        the user picked no longer says what will run, and that target list is
        the one thing no other surface states.
        """
        if self._batch is None:
            self._warn("Select a directory that holds Projects first.")
            return
        if self._batch.config_error:
            self._warn(f"{self._batch.config_error}\n\nFix "
                       f"{cfgmod.BATCH_FILENAME} before running this batch — its "
                       f"designated script is unknown until it parses.")
            return
        ## The script the run will use, so the review checks that one.
        name = self._batch_script.currentText()
        if name == BATCH_OWN_SCRIPT_ITEM:
            name = None                       # no designation: each its own
        dialog = BatchPreflightDialog(
            self, self._batch.directory,
            checked=self._batch_checked_keys(), log=self._log.append_line,
            script=name)
        if focus is not None:
            dialog.focus_member(focus)
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        if accepted:
            ## What the user decided in the review is what the table shows
            ## next — one set of ticks, not two that drift apart.
            self._batch_choices.update(dialog.user_choices)
        ## Scaffolding inside the dialog changes the tree either way, so the
        ## cached walk is stale whether or not the run goes ahead.
        self._batch.rescan()
        self._refresh_all()
        if not accepted:
            return
        keys = dialog.selected_keys
        if not keys:
            self._warn("No Projects checked — check at least one row.")
            return

        batch = self._batch
        label = name or f"each project's own {DEFAULT_PROJECT_SCRIPT_NAME!r} script"
        ## checked_summary raises with the summary when a Project failed, a
        ## Project whose members failed included, so the task is shown failed
        ## and says what failed (decision 2 of the Lab Hub's batch plan): it
        ## was ticked done with every member failed.
        self._spawn(f"Batch run: {label}",
                    lambda: batch.run(name, log=print,
                                      project_names=keys).checked_summary(),
                    batch=True)

    def _on_batch_script_chosen(self, _index: int) -> None:
        """Persist the picker: the designation lives in ``batch.yaml``, so a
        command-line ``batch`` run and the next session see the same choice.
        It used to be read from the file but never written, so a choice made
        here applied to one click of Run batch and nothing else."""
        if self._batch is None:
            return
        text = self._batch_script.currentText()
        name = None if text == BATCH_OWN_SCRIPT_ITEM else text
        try:
            written = self._batch.designate(name)
        except (OSError, ValueError) as exc:
            self._warn(f"Could not save the designation to "
                       f"{cfgmod.BATCH_FILENAME}:\n{exc}")
            return
        if written:
            self._log.append_line(
                f"[batch] {cfgmod.BATCH_FILENAME}: "
                + (f"every Project runs {name!r}." if name else
                   f"no designation — each Project runs its own "
                   f"{DEFAULT_PROJECT_SCRIPT_NAME!r} script."))

    def _batch_checked_keys(self) -> list[str]:
        """The Projects checked in the Batch table, by key."""
        keys = []
        for row in range(self._batch_table.rowCount()):
            item = self._batch_table.item(row, 0)
            if item is not None and item.checkState() == Qt.CheckState.Checked:
                keys.append(item.text())
        return keys

    @busy
    def _action_rescan_batch(self) -> None:
        if self._batch is None:
            self._warn("Select a directory that holds Projects first.")
            return
        found = self._batch.rescan()
        blocked = self._batch.blocked_count()
        self._log.append_line(
            f"[batch] rescanned {self._batch.directory}: "
            f"{len(found['projects'])} project(s)"
            + (f", {blocked} blocked member(s)" if blocked else ""))
        for key, why in found["skipped"]:
            self._log.append_line(f"[batch] {key} skipped — {why}")
        if self._batch.config_error:
            self._log.append_line(f"! {self._batch.config_error} — the batch "
                                  f"cannot run until it is fixed.")
        self._refresh_all()

    def _batch_entry_at(self, row: int):
        """The scanned Project on table *row*, or None if it has gone."""
        item = self._batch_table.item(row, 0)
        if item is None or self._batch is None:
            return None
        for entry in self._batch.batch_projects():
            if entry.key == item.text():
                return entry
        return None

    def _batch_menu(self, point) -> None:
        """Right-click on a project row: repair its blocked members."""
        item = self._batch_table.itemAt(point)
        if item is None:
            return
        entry = self._batch_entry_at(item.row())
        if entry is None:
            return
        menu = QMenu(self)
        fix = menu.addAction(f"Fix blocked members in {entry.key}…")
        fix.setEnabled(bool(entry.blocked))
        if entry.blocked:
            fix.setToolTip("\n".join(m.describe() for m in entry.blocked))
        open_it = menu.addAction(f"Open {entry.key}")
        chosen = menu.exec(self._batch_table.viewport().mapToGlobal(point))
        if chosen is fix:
            ## The same review window, so its Run button means the same thing
            ## it does everywhere else.
            self._action_run_batch(focus=entry.key)
        elif chosen is open_it:
            self._open_batch_project(entry)

    def _on_batch_double_clicked(self, index) -> None:
        entry = self._batch_entry_at(index.row())
        if entry is not None:
            self._open_batch_project(entry)

    @busy
    def _open_batch_project(self, entry) -> None:
        """Enter a Batch Project and switch the visible panel to it.

        The selection still names exactly one working container, so this is an
        ordinary selection change down to that Project — there is no drill-in
        state and no "up to batch" button; reaching the Batch again is picking
        its folder.
        """
        self._set_selection(entry.directory)
        self._refresh_all()
        self._open_panel_for("project")

    def _action_run_project_script(self) -> None:
        if self._project is None:
            self._warn("No Project selected.")
            return
        from ..domain.batch import resolve_designated_script
        from ..script_editor import project_actions

        project, name = self._project, self._project_script.currentText()
        ## Same resolver a Batch Run uses — no central scripts here, so it
        ## reads the Project's own first, then the built-ins, and reports a
        ## conditionally dropped step the same way.
        try:
            steps, _source, note = resolve_designated_script(name, [], project)
        except ValueError as exc:                 # two scripts of the name
            self._warn(str(exc))
            return
        if steps is None:
            self._warn(f"No Project Script named {name!r}.")
            return
        if note:
            self._log.append_line(f"! {note}")

        def _job():
            ## The script goes on past a member that fails; the task does
            ## not end as done when one did (decision 2).
            ctx = project_actions.run_script(project, steps, log=print)
            ctx.raise_for_failures()
            return f"Project script {name!r} complete."

        self._spawn(f"Project script: {name}", _job)

    def _action_project_report(self, with_narrative: bool = False) -> None:
        if self._project is None:
            self._warn("No Project selected.")
            return
        from .. import project_report
        from ..ai import narrative as ai_narrative

        project = self._project
        ## The AI card's choice, read now on the GUI thread: this button sits
        ## under the Provider picker, and quietly taking the first configured
        ## provider instead made the picker a decoration for it.
        provider = (self._ai_provider.currentText() or None) if with_narrative else None

        def _job():
            text = None
            if with_narrative:
                text = ai_narrative.generate(project, provider=provider, log=print)
            written = project_report.write_project_report(
                project, narrative=text, log=print)
            return f"Project report: {written.get('pdf') or written.get('md')}"

        self._spawn("Project report", _job)

    def _action_test_across_experiments(self) -> None:
        """Run the test across experiments on the open Project — the button
        twin of the ``test_across_experiments`` script step."""
        if self._project is None:
            self._warn("No Project selected.")
            return
        from .. import across_experiments

        project = self._project

        def _job():
            record = across_experiments.run(project, log=print)
            if record is None:
                return f"{across_experiments.TITLE}: off for this Project."
            tested = sum(1 for entry in record.get("focuses") or []
                         if entry.get("tested"))
            return f"{across_experiments.TITLE}: {tested} Focus(es) tested."

        self._spawn(across_experiments.TITLE, _job)

    @busy
    def _action_validate_project(self) -> None:
        """Check the Project's YAML and every member's, not just the loaded one.

        A Project is exactly where a problem hides from a per-member check:
        the one hard cross-member rule is the shared Experiment Type, and a
        member whose config was never scaffolded is invisible to the members
        table until a Batch Run fails on it.
        """
        selection = self._selection
        if self._project is None and self._experiment is None and selection is not None:
            ## Selected but not loaded: its YAML did not parse. That is
            ## precisely the problem this button exists to report.
            reader = (Project if is_project_dir(selection) else
                      SurvivalExperiment if is_experiment_dir(selection) else None)
            if reader is not None:
                try:
                    reader(selection)
                except (ProjectError, ValueError) as exc:
                    self._log.append_line(f"{selection.name}: validation problems:")
                    self._log.append_line(f"  - {exc}")
                    self._log.append_line(
                        "[validate] 1 file(s) checked, 1 problem(s).")
                    return
        if self._project is None:
            ## A standalone experiment has no Project above it (ADR-0003),
            ## but its one config still deserves the button — this absorbed
            ## the Tools panel's "Validate config".
            if self._experiment is not None:
                warnings: list[str] = []
                try:
                    fresh = SurvivalExperiment(self._experiment.directory)
                    problems = fresh.validate()
                    warnings = fresh.warnings()
                except ValueError as exc:         # the file does not parse
                    problems = [str(exc)]
                if problems:
                    self._log.append_line(
                        f"{self._experiment.name} config problems:")
                    for problem in problems:
                        self._log.append_line(f"  - {problem}")
                else:
                    self._log.append_line(
                        f"{self._experiment.name}: config is valid.")
                ## Never fatal: it works, but will not travel (ADR-0013).
                for warning in warnings:
                    self._log.append_line(f"  warning — {warning}")
                return
            self._warn("No Project selected.")
            return
        checked = 1 + len(self._project.member_dirs())
        ## Read fresh: a parse error made since the Project was opened is
        ## exactly what this button is for, and the loaded copy cannot see it.
        ## One that escapes as a ValueError is listed, never raised.
        divergences = []
        warnings: list[str] = []
        try:
            project = Project(self._project.directory)
            problems = project.validate()
            divergences = project.divergences()
            ## Member warnings only: a duplicate is listed with the blocked
            ## members below, the way the preflight lists it.
            warnings = [f"{m.name}: {w}" for m in project.members()
                        for w in m.warnings()]
            ## Members describing one level differently, and a defaults:
            ## about: no member inherits (ADR-0014) — said, never a problem.
            warnings += project.about_warnings()
        except (ProjectError, ValueError) as exc:
            problems = [str(exc)]
        if problems:
            self._log.append_line("Project validation problems:")
            for problem in problems:
                self._log.append_line(f"  - {problem}")
        else:
            self._log.append_line("Project validation passed.")
        for divergence in divergences:
            self._log.append_line(f"  divergence — {divergence}")
        for warning in warnings:
            self._log.append_line(f"  warning — {warning}")

        ## Blocked members are a validation result too — a directory holding
        ## data with no config is not a member yet, so nothing above sees it.
        try:
            blocked = [m for m in layout_mod.members_in(self._project.directory)
                       if m.blocked]
        except ValueError as exc:                # a member config that will not parse
            self._log.append_line(f"  - {exc}")
            blocked = []
        for member in blocked:
            self._log.append_line(f"  blocked — {member.describe()}")
        self._log.append_line(
            f"[validate] {checked} file(s) checked, {len(problems)} "
            f"problem(s), {len(blocked)} blocked member(s).")

    def _member_reports(self, project) -> list[tuple[Path, Path, str, bool]]:
        """Every per-Focus report that exists on disk, in table order, as
        ``(pdf, markdown, tab title, out of date)``.

        A report is named for its member's DIRECTORY and its Focus — the same
        rule the pipeline writes it under — and lives in that Focus's own
        ``analysis/<focus>/``.
        """
        found = []
        for member in project.members():
            try:
                focuses = member.focuses()
            except Exception:  # noqa: BLE001 - a broken member lists nothing
                continue
            for focus in focuses:
                outputs = member.outputs(focus)
                pdf = outputs.report(member.name, ".pdf")
                if pdf.is_file():
                    try:
                        state = member.focus_status(focus, check_blocked=False)
                        stale = bool(state.analyzed and state.out_of_date)
                    except Exception:  # noqa: BLE001 - unknown is not stale
                        stale = False
                    found.append((pdf, outputs.report(member.name, ".md"),
                                  f"{member.name}_report ({focus.name})", stale))
        return found

    def _member_report_paths(self, project) -> list[Path]:
        """The PDF of every per-Focus report that exists on disk."""
        return [pdf for pdf, *_ in self._member_reports(project)]

    @busy
    def _action_view_reports(self) -> None:
        """Open the Project report and every member report at once.

        Each opens as a tab in the output dock from its Markdown copy. A
        report with no Markdown copy (made by an older pySurv) falls back to
        the PDF viewer.
        """
        if self._project is None:
            self._warn("No Project selected.")
            return
        targets = []
        if self._project.report_path.is_file():
            pdf = self._project.report_path
            targets.append((pdf, pdf.with_suffix(".md"),
                            f"{self._project.directory.name}_report", False))
        targets += self._member_reports(self._project)
        if not targets:
            self._warn("No reports yet — run Project report first.")
            return
        tabs = viewer = 0
        for pdf, markdown, title, stale in targets:
            if markdown.is_file():
                tabs += self.open_report(markdown, title, stale=stale)
            else:
                self._log.append_line(
                    f"[reports] {pdf.name} has no Markdown copy; opening the PDF.")
                viewer += self._open_pdf(pdf)
        if tabs:
            self._log.append_line(f"[reports] opened {tabs} report(s) in tabs.")
        if viewer:
            self._log.append_line(
                f"[reports] opened {viewer} report(s) in your PDF viewer.")

    def _open_pdf(self, path: Path) -> bool:
        """Hand *path* to the desktop's PDF viewer; the viewer decides window
        vs tab.

        ``QDesktopServices`` covers all three desktops (ShellExecute, Launch
        Services, xdg-open). It can still fail on a Linux box with no
        xdg-utils and no registered handler, so each platform's own opener is
        tried before giving up.
        """
        import os
        import subprocess

        from PyQt6.QtCore import QUrl
        from PyQt6.QtGui import QDesktopServices

        if QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
            return True
        try:
            if sys.platform == "win32":
                os.startfile(str(path))  # noqa: S606 — the OS picks the app
            elif sys.platform == "darwin":
                ## -n: a new instance, so several files cannot collapse into
                ## one reused window.
                subprocess.Popen(["open", "-n", str(path)], close_fds=True)
            else:
                subprocess.Popen(["xdg-open", str(path)], close_fds=True)
        except Exception as err:  # noqa: BLE001
            self._log.append_line(f"[reports] could not open {path.name}: {err}")
            return False
        return True

    # ── the three states a member directory can be in ──────────────────────

    def _create_member_config(self, name: str):
        """Scaffold *name*'s ``survival_config.yaml`` from the Project Defaults.

        Returns the member, or None when it failed (reported to the user).
        Shared by Create experiment, Initialize existing directory, the
        Experiment configs dialog and the members table's double-click, so
        every one of them inherits the defaults the same way.
        """
        if self._project is None:
            return None
        try:
            member = self._project.add_member(name)
        except (ProjectError, OSError, ValueError) as exc:
            self._warn(f"Could not create the config for '{name}': {exc}")
            return None
        self._log.append_line(
            f"Scaffolded {cfgmod.config_path(member.directory)} from the "
            f"Project Defaults. Put its data file in {member.data_dir}.")
        return member

    def _action_create_experiment(self) -> None:
        """The member does not exist at all: make its directory and scaffold
        its config from the Project Defaults.

        Everything the config needs is already settled in project.yaml and
        inherited from it, so the only thing to ask for is the name.
        """
        if self._project is None:
            self._warn("Create or select a Project first — a member's "
                       "defaults are inherited from its project.yaml.")
            return
        name = self._prompt_text("Create experiment",
                                 "New member directory name:")
        if not name:
            return
        try:
            directory = self._project.member_dir(name)
        except ProjectError as exc:
            self._warn(str(exc))
            return
        if is_experiment_dir(directory):
            self._warn(f"'{name}' already exists and has a config.")
            return
        if directory.exists():
            ## The other state, and it has its own button: initializing looks
            ## at what is already in the directory instead of assuming it is
            ## empty.
            self._warn(
                f"'{name}' already exists.\n\nUse 'Initialize existing "
                "directory…' to give the directory you already have a config.")
            return
        if self._create_member_config(name) is None:
            return
        self._refresh_all()
        ## The scaffold is a starting point, not a finished member: it has no
        ## data file yet. Both ways of finishing it are one click away rather
        ## than left to be found.
        self._finish_new_member_config(name, directory)

    def _finish_new_member_config(self, name: str, directory: Path) -> None:
        """Offer the two ways to finish a just-created member.

        What a fresh member lacks here is its **workbook** — the config is
        conformant the moment it is written, because everything but the data
        is inherited. Copying a config from a member that already works is the
        second offer, for the run whose members share an input format and an
        exclusion group.
        """
        box = QMessageBox(self)
        box.setWindowTitle("Create experiment")
        box.setIcon(QMessageBox.Icon.Question)
        box.setText(f"'{name}' is ready, with a {cfgmod.CONFIG_FILENAME} "
                    f"scaffolded from the Project Defaults.")
        box.setInformativeText(
            "It has no data yet. Add its workbook now, or copy a config from "
            "a member that is already set up.")
        data_btn = box.addButton("Add data file…",
                                 QMessageBox.ButtonRole.AcceptRole)
        copy_btn = box.addButton("Copy config from…",
                                 QMessageBox.ButtonRole.ActionRole)
        box.addButton("Later", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(data_btn)
        box.exec()
        clicked = box.clickedButton()
        if clicked is data_btn:
            self._add_member_data_file(name, directory)
        elif clicked is copy_btn:
            self._copy_member_config(name, directory)
        self._refresh_all()

    def _add_member_data_file(self, name: str, directory: Path) -> None:
        """Copy a chosen data file into a new member's ``data/``."""
        import shutil

        chosen, _filter = QFileDialog.getOpenFileName(
            self, f"Choose the data file for '{name}'",
            str(self._project.directory if self._project else directory),
            "Survival data (*.xlsx *.csv *.tsv);;All files (*)")
        if not chosen:
            return
        source = Path(chosen).resolve()
        target = directory / "data" / source.name
        if target.exists() and target.resolve() == source:
            return
        if target.exists():
            self._warn(f"{target} already exists — nothing was copied.")
            return
        why = name_problem(source.name)
        if why:
            ## A Mac shows a ":" in a file name as "/": "Females/20x" in the
            ## Finder is Females:20x.xlsx, which Windows cannot open.
            self._warn(f"'{source.name}' cannot be copied into the Project: "
                       f"{why}, and a Project must open on every computer. "
                       f"Rename the file and add it again.")
            return
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
        except OSError as exc:
            self._warn(f"Could not copy '{source.name}':\n{exc}")
            return
        self._log.append_line(f"Copied {source} to {target}")

    def _copy_member_config(self, name: str, directory: Path) -> bool:
        """Replace *name*'s scaffolded config with one chosen from elsewhere.

        Checked **before** it is written, with the one rule every member is
        held to at load time (ADR-0001): a config of the wrong Experiment Type
        makes the whole Project refuse to load, and the user would otherwise
        have to find and undo the copy by hand. Differing factors and levels
        are Divergence, not error, so they are not grounds to refuse. The
        source's ``data_file:`` is never copied: it names that member's own
        file (ADR-0013).
        """
        import shutil

        project = self._project
        if project is None:
            return False
        chosen, _filter = QFileDialog.getOpenFileName(
            self, f"Choose a {cfgmod.CONFIG_FILENAME} to copy into '{name}'",
            str(project.directory),
            f"Member config ({cfgmod.CONFIG_FILENAME});;"
            "YAML files (*.yaml *.yml);;All files (*)")
        if not chosen:
            return False
        source = Path(chosen).resolve()
        target = cfgmod.config_path(directory)
        if target.exists() and source == target.resolve():
            self._warn(f"That is '{name}'s own config — nothing was copied.")
            return False
        try:
            config = cfgmod.read_yaml(source)
        except (OSError, ValueError) as exc:
            self._warn(f"'{source.name}' could not be read:\n{exc}\n\n"
                       "The scaffolded config is still in place.")
            return False
        problems = project.type_problems_for(config, source.name)
        if problems:
            self._warn(
                f"'{source.name}' cannot be a member of {project.name}:\n  - "
                + "\n  - ".join(problems[:6])
                + ("\n  - …" if len(problems) > 6 else "")
                + "\n\nNothing was copied; the scaffolded config is still in "
                "place.")
            return False
        ## `data_file:` names the source member's own file (ADR-0013), so it
        ## is never copied: resolved from this folder it points at the same
        ## outside recording — a duplicate of the source — or at a file this
        ## member does not have. This member finds its own data, as a
        ## scaffold does. A config without the key is copied as it is.
        names_its_file = layout_mod.DATA_FILE_KEY in config
        config.pop(layout_mod.DATA_FILE_KEY, None)
        ## `about:` describes the SOURCE recording (ADR-0014). What members
        ## share of it comes along — who ran it, the series, the flies, the
        ## protocol, each factor's kind and each level's whole entry — limited
        ## to this member's factors and levels when its data file can be read.
        ## Its title, purpose, notes and run: describe that recording alone.
        ## A config with neither key is still copied byte for byte.
        from labkit import about as about_mod

        shared, described = None, False
        if about_mod.ABOUT_KEY in config:
            design = layout_mod.folder_design(directory)
            factors = ({f: list(design.levels.get(f, ())) for f in design.factors}
                       if design is not None else None)
            shared = about_mod.shared_about(config[about_mod.ABOUT_KEY], factors) or None
            described = shared != config[about_mod.ABOUT_KEY]
        try:
            if names_its_file or described:
                cfgmod.save_config(directory, config, about=shared)
            else:
                shutil.copyfile(source, target)
        except OSError as exc:
            self._warn(f"Could not copy '{source.name}':\n{exc}")
            return False
        self._log.append_line(f"Copied {source} to {target}")
        if names_its_file:
            self._log.append_line(
                f"[config] {name}: `{layout_mod.DATA_FILE_KEY}:` was not copied "
                f"— it names {source.parent.name}'s own data file. {name} reads "
                f"what is in its own folder.")
        if described:
            self._log.append_line(
                f"[config] {name}: of `{about_mod.ABOUT_KEY}:` only what members "
                f"share was copied — the title, the purpose, the notes and run: "
                f"describe {source.parent.name} alone. Right-click {name} → "
                f"Edit About… to describe it.")
        ## Conforming is not the same as usable. Report what is left rather
        ## than let the member fail at run time — the same split upstream
        ## makes between "would break the Project" (refused above) and "would
        ## break this member" (said here).
        remaining = cfgmod.validate_config(
            cfgmod.merge_defaults(config, project.defaults))
        if remaining:
            self._log.append_line(
                f"[config] {name}: {len(remaining)} thing(s) still to fix — "
                + "; ".join(remaining[:3]))
        ## A copied config restates what the scaffold inherited, which freezes
        ## today's Project Defaults into this member. `experiment_type` is
        ## exempt: every member states its own, minimal scaffolds included.
        restated = sorted(set(config) & set(project.defaults)
                          - {"experiment_type"})
        if restated:
            self._log.append_line(
                f"[config] {name}: {', '.join(restated)} now stated in the "
                f"member, so edits to the Project Defaults no longer reach "
                f"it.")
        return True

    def _action_initialize_experiment(self) -> None:
        """The member's directory exists but its config does not: scaffold one.

        Nothing is moved on the way — unlike the sister app, this loader reads
        ``data/`` *and* the directory root, so a workbook loose in the folder
        is already where it will be found (ADR-0009). What remains is the
        config, and the one question the loader refuses to answer for itself:
        which file is the experiment, when there is more than one.
        """
        project = self._project
        if project is None:
            self._warn("Create or select a Project first — a member's "
                       "defaults are inherited from its project.yaml.")
            return
        candidates = layout_mod.initializable_dirs(project.directory)
        if not candidates:
            self._warn(
                f"Every directory in '{project.name}' already has a "
                f"{cfgmod.CONFIG_FILENAME}.\n\nUse 'Create experiment…' to "
                f"make a new member.")
            return
        labels = [f"{item.name}  —  {item.status or 'empty'}"
                  for item in candidates]
        choice = self._prompt_choice(
            "Initialize existing directory",
            f"Directory to make a member of '{project.name}':", labels)
        if choice is None:
            return
        item = candidates[labels.index(choice)]

        ## Re-classify rather than trusting the listing: it was built before
        ## the user had a chance to change anything on disk.
        state = layout_mod.classify(item.directory)
        if state.status == layout_mod.UNREADABLE:
            self._warn(f"'{state.name}': {state.detail or state.status}\n\n"
                       "This one has to be sorted out by hand.")
            return
        member = self._create_member_config(item.name)
        if member is None:
            return
        ## Several candidate files and no `data_file:` is the one blocked
        ## state a scaffold does not clear, and the answer is the user's.
        after = layout_mod.classify(item.directory)
        if after.fix == "data_file" and after.candidates:
            self._name_member_data_file(after)
        self._refresh_all()

    def _name_member_data_file(self, item) -> None:
        """Write ``data_file:`` into an ambiguous member's config."""
        choice = self._prompt_choice(
            f"Which file is {item.name}?", "The experiment's data file:",
            list(item.candidates))
        if choice is None:
            return
        try:
            config = cfgmod.load_config(item.directory)
        except ValueError as exc:                 # never written over
            self._warn(f"{item.name}'s config could not be read, so nothing "
                       f"was written:\n{exc}")
            return
        ## Relative to the member folder (data/a.csv), not the bare name the
        ## choice was offered under — that named a file at the root.
        value = layout_mod.data_file_value(item.directory, choice)
        config["data_file"] = value
        cfgmod.save_config(item.directory, config)
        self._log.append_line(f"{item.name}: data_file: {value}")

    @busy
    def _action_member_configs(self) -> None:
        """The bulk view over every subdirectory's config."""
        if self._project is None:
            self._warn("Create or select a Project first.")
            return
        from .project_dialogs import MemberConfigsDialog

        dialog = MemberConfigsDialog(self, self._project,
                                     log=self._log.append_line)
        dialog.exec()
        self._refresh_all()

    # ── ADR-0008: the two ways a member arrives from outside ───────────────

    def _action_add_directory(self) -> None:
        if self._project is None:
            self._warn("Create or select a Project first.")
            return
        path = QFileDialog.getExistingDirectory(
            self, "Add an experiment directory from outside the Project",
            str(self._project.directory.parent))
        if not path:
            return
        chosen = Path(path).resolve()
        ## Strictly the way in from OUTSIDE (ADR-0010): a folder already in
        ## the Project is the other button's state, and letting this one take
        ## it too meant two buttons covering one case with different rules —
        ## this one refuses an empty folder or a bare CSV that Initialize
        ## handles fine.
        if chosen.parent == self._project.directory:
            self._warn(
                f"'{chosen.name}' is already in this Project.\n\nUse "
                "'Initialize existing directory…' to make a folder that is "
                "already here a member — Add directory is for copying one in "
                "from outside.")
            return
        try:
            member = self._project.adopt_directory(chosen)
        except (ProjectError, OSError, ValueError) as exc:
            self._warn(str(exc))
            return
        moved = "" if Path(path).resolve() == member.directory else \
            f" (copied from {Path(path).resolve()})"
        self._log.append_line(f"Added member {member.name}{moved}.")
        self._refresh_all()

    def _action_add_experiment(self) -> None:
        if self._project is None:
            self._warn("Create or select a Project first.")
            return
        path, _filter = QFileDialog.getOpenFileName(
            self, "Add a DLife or worm plate workbook",
            str(self._project.directory),
            "DLife or worm plate workbook (*.xlsx)")
        if not path:
            return
        source = Path(path).resolve()
        inside = self._project.directory in source.parents
        try:
            member = self._project.adopt_data_file(source)
        except (ProjectError, OSError, ValueError) as exc:
            self._warn(str(exc))
            return
        verb = "moved" if inside else "copied"
        self._log.append_line(
            f"Added member {member.name}: {verb} {source.name} into "
            f"{member.data_dir}.")
        self._refresh_all()

    def _action_reference_data_file(self) -> None:
        """A member that reads its workbook where it is (ADR-0013). Thin on
        purpose: the rules — validation, the relative path, the refusals —
        are :meth:`Project.reference_data_file`'s."""
        if self._project is None:
            self._warn("Create or select a Project first.")
            return
        path, _filter = QFileDialog.getOpenFileName(
            self, "Reference a DLife or worm plate workbook where it is",
            str(self._project.directory.parent),
            "DLife or worm plate workbook (*.xlsx)")
        if not path:
            return
        try:
            member = self._project.reference_data_file(Path(path))
        except (ProjectError, OSError, ValueError) as exc:
            self._warn(str(exc))
            return
        location = member.data_location()
        self._log.append_line(
            f"Added member {member.name}: reads {location.describe()} — "
            f"nothing copied.")
        self._refresh_all()

    # ── the three states a Project directory can be in ─────────────────────

    def _action_create_project(self) -> None:
        """The Project does not exist yet: choose where it goes and name it."""
        from .project_dialogs import ProjectInfoDialog

        start = str(self._selection) if self._selection else ""
        dialog = ProjectInfoDialog(self, start_dir=start)
        if dialog.exec() and dialog.saved_dir:
            self._log.append_line(
                f"Wrote {Path(dialog.saved_dir) / cfgmod.PROJECT_FILENAME}")
            self._set_selection(dialog.saved_dir)
            self._refresh_all()

    def _action_initialize_project(self) -> None:
        """Promote a directory that already exists — usually with experiment
        subdirectories in it — into a Project, keeping its own name.

        The third way in: Open project wants a project.yaml already there,
        Create project makes the directory too.
        """
        from .project_dialogs import ProjectInfoDialog

        ## Prefilling a directory that is already a Project would only earn the
        ## dialog's refusal, so offer the selection only when it is the kind of
        ## directory this button takes.
        start = ""
        if self._selection is not None and not is_project_dir(self._selection):
            start = str(self._selection)
        dialog = ProjectInfoDialog(self, start_dir=start,
                                   initialize_existing=True)
        if dialog.exec() and dialog.saved_dir:
            self._log.append_line(
                f"Initialized {Path(dialog.saved_dir) / cfgmod.PROJECT_FILENAME}")
            self._set_selection(dialog.saved_dir)
            self._refresh_all()

    def _action_edit_project_config(self) -> None:
        """Edit the open Project's ``project.yaml``.

        Only ever an edit. Writing the file into a directory that has none is
        the third button's job — 'Initialize existing directory…' does exactly
        that, and having this one do it too meant two controls with one
        behaviour.
        """
        from .project_dialogs import ProjectInfoDialog

        if self._project is None:
            self._warn("Open a Project first. To give a directory its first "
                       "project.yaml, use 'Initialize existing directory…'.")
            return
        dialog = ProjectInfoDialog(self, start_dir=str(self._project.directory))
        if dialog.exec() and dialog.saved_dir:
            self._log.append_line(
                f"Saved {Path(dialog.saved_dir) / cfgmod.PROJECT_FILENAME}")
            self._set_selection(dialog.saved_dir)
        self._refresh_all()

    @busy
    def _action_set_exclusion_group(self) -> None:
        if self._experiment is None:
            self._warn("Load an experiment first.")
            return
        group = self._group_combo.currentText().strip()
        if group == NO_GROUP_LABEL:
            group = ""
        ## From disk, not the cached raw_config: writing the copy the
        ## experiment was loaded with would undo any edit made since — a
        ## script saved in the Script Editor, say.
        try:
            config = cfgmod.load_config(self._experiment.directory)
        except ValueError as exc:
            self._warn(str(exc))
            return
        inherited = cfgmod.exclusion_group(
            self._project.defaults if self._project else {})
        if group:
            config["exclusions"] = {"group": group}
        elif inherited:
            ## Clearing the key would hand the member straight back to the
            ## Project Defaults' group — the opposite of "none". An explicit
            ## empty group overrides it (`exclusions` merges key by key).
            config["exclusions"] = {"group": ""}
        else:
            config.pop("exclusions", None)
        cfgmod.save_config(self._experiment.directory, config)
        self._reload_from_disk()
        self._log.append_line(
            f"Active exclusion group for {self._experiment.name}: "
            f"{group or 'none'} — written to {cfgmod.CONFIG_FILENAME} and "
            f"stamped on every future run"
            + (f" (overriding the Project default {inherited!r})."
               if not group and inherited else "."))
        self._refresh_all()

    @busy
    def _action_open_qc_viewer(self) -> None:
        if self._experiment is None:
            self._warn("Load an experiment first.")
            return
        from .qc_viewer import QcViewerWindow

        ## The loaded experiment itself, so the viewer reads the same config
        ## and the Project's defaults rather than re-deriving them.
        viewer = QcViewerWindow(str(self._experiment.directory),
                                focus=self._experiment.active(),
                                experiment=self._experiment)
        ## The viewer writes the groups the Active group picker lists: re-read
        ## after every save (it can save while staying open) and once more
        ## when it closes. Without either, a group saved there was missing
        ## here until something else happened to refresh the Hub.
        viewer.exclusionsSaved.connect(self._on_exclusions_saved)
        _CloseWatcher(viewer, self._refresh_all)
        viewer.show()
        self._qc_window = viewer

    def _on_exclusions_saved(self, group: str) -> None:
        self._log.append_line(
            f"Exclusion group {group!r} saved in the Chamber QC viewer.")
        self._refresh_all()

    def _action_render_figures(self) -> None:
        """Render every member's curated Publication Figures.

        Runs the registered ``render_publication_figures`` action rather than
        calling ``pubfigures.render_all`` directly, so this button and a
        Batch Run cannot drift apart about which members get figures — the
        skip-the-uncurated rule (ADR-0005) is stated once, in the action.
        """
        if self._project is None:
            self._warn("Select a Project first — rendering walks its members.")
            return
        from ..script_editor import project_actions

        project, fmt = self._project, self._fig_format.currentText()

        def _job():
            project_actions.run_script(
                project,
                [{"action": "render_publication_figures", "format": fmt}],
                log=print)
            return f"Publication figures rendered as {fmt}."

        self._spawn("Render publication figures", _job)

    def _selected_member(self):
        """The member the members table is pointing at, if it is one.

        A row for an unconfigured directory is not a member and answers None,
        the same as no selection at all.
        """
        if self._project is None:
            return None
        rows = {i.row() for i in self._members_table.selectedIndexes()}
        if len(rows) != 1:
            return None
        row = rows.pop()
        name_cell = self._members_table.item(row, 0)
        config_cell = self._members_table.item(row, 1)
        if name_cell is None or config_cell is None or config_cell.text() != "yes":
            return None
        try:
            return self._project.member(name_cell.text())
        except ProjectError:
            return None

    def _plot_editor_subject(self):
        """Which member the Plot Editor opens on, from the Project panel.

        Specs are per-experiment (ADR-0005), so the editor always has one
        member as its subject — but this is now the only way in, so it
        resolves one rather than refusing without a loaded experiment: the
        selected row, else the loaded member, else the only member there is,
        else ask.
        """
        member = self._selected_member()
        if member is not None:
            return member
        if self._experiment is not None:
            return self._experiment
        if self._project is None:
            return None
        members = self._project.members()
        if len(members) == 1:
            return members[0]
        if not members:
            self._warn("This Project has no Member Experiments yet — a Plot "
                       "Spec belongs to one, so there is nothing to author.")
            return None
        names = [m.name for m in members]
        choice = self._prompt_choice(
            "Plot editor", "Author which member's figures?", names)
        return members[names.index(choice)] if choice in names else None

    @busy
    def _action_open_plot_editor(self) -> None:
        subject = self._plot_editor_subject()
        if subject is None:
            return
        from .plot_editor import PlotEditorWindow

        try:
            editor = PlotEditorWindow(subject)
        except (ValueError, ExperimentError) as exc:
            ## A plot_specs.yaml (or config) that will not parse is the
            ## user's file to fix — say which, rather than open nothing.
            self._warn(f"Cannot open the Plot Editor on {subject.name}: {exc}")
            return
        editor.show()
        self._plot_editor = editor
        self._log.append_line(f"Plot Editor: {subject.name}")

    def _action_run_experiment_script(self) -> None:
        if self._experiment is None:
            self._warn("Load an experiment first.")
            return
        from ..script_editor import project_actions

        experiment = self._experiment
        name = self._scripts_combo.currentText()
        ## The resolver run_in_experiments uses — central, then the member's
        ## own, then the built-ins — so a name means the same recipe here as
        ## in a Batch Run.
        try:
            steps = project_actions.resolve_experiment_script(
                experiment, experiment.project, name)
        except ValueError as exc:                 # two scripts of the name
            self._warn(str(exc))
            return
        if steps is None:
            self._warn(f"No Experiment Script named {name!r}.")
            return

        figures: list = []
        focus = experiment.active()

        def _job():
            ## Under the Active Focus — unless the script has a
            ## run_in_focuses step, which repeats the rest per Focus itself.
            project_actions.run_experiment_script(
                experiment, steps, log=print,
                figure=lambda t, f: figures.append((t, f)), focus=focus)
            return figures or f"Script {name!r} complete."

        self._spawn(f"Experiment script: {name}", _job)

    @busy
    def _action_open_script_editor(self, *, project_level: bool = False) -> None:
        """Open the Script Editor — on ``project.yaml`` from the Project's
        Scripts card, on the loaded experiment from the Experiment scripts
        card.

        The Project card's button used to open whichever experiment was
        loaded, so "Edit scripts…" under the Project Scripts it lists landed
        on a member's survival_config.yaml instead.
        """
        from ..script_editor.window import ScriptEditorWindow

        if project_level:
            if self._project is None:
                self._warn("Open a Project first — Project Scripts live in its "
                           "project.yaml.")
                return
            target = self._project.directory
        else:
            target = self._experiment.directory if self._experiment else self._selection
        if target is None:
            self._warn("Open a directory first.")
            return
        try:
            editor = ScriptEditorWindow(str(target))
        except ValueError as exc:                 # a YAML the editor cannot parse
            self._warn(str(exc))
            return
        ## The Hub holds the configs it runs in memory; without this it went
        ## on running the scripts as they were before the save, until the
        ## experiment was loaded again.
        editor.scriptsSaved.connect(self._on_scripts_saved)
        editor.show()
        self._script_editor = editor

    def _on_scripts_saved(self, path: str) -> None:
        """The Script Editor wrote *path*: re-read the Project and the loaded
        experiment from disk, then refresh everything that lists scripts."""
        self._log.append_line(f"Scripts saved to {path} — reloaded.")
        self._reload_from_disk()
        self._refresh_all()

    def _reload_from_disk(self) -> None:
        """Rebuild the loaded Project and experiment from their files.

        Both cache their YAML when constructed (``Project.config``, the
        experiment's ``raw_config``), so anything that writes a config behind
        their backs — a script save, a group set here — must swap them for
        fresh ones. The Active Focus is UI state and survives the swap.
        """
        active = self._experiment.active_focus if self._experiment else None
        try:
            if self._project is not None:
                self._project = Project(self._project.directory)
            if self._experiment is not None:
                self._experiment = SurvivalExperiment(
                    self._experiment.directory,
                    defaults=self._project.defaults if self._project else {},
                    project=self._project)
                self._experiment.active_focus = active
        except (ProjectError, ValueError) as exc:
            self._warn(f"Could not re-read the configuration:\n{exc}")

    def _action_ai_narrative(self) -> None:
        if self._project is None:
            self._warn("The narrative is written per Project.")
            return
        from ..ai import narrative as ai_narrative

        project = self._project
        provider = self._ai_provider.currentText() or None

        def _job():
            ## Saved as it is written (beside the Project Report), so the
            ## text outlives the log — until a re-run deletes it.
            text = ai_narrative.generate(project, provider=provider, log=print)
            for name, paragraph in text.items():
                print(f"\n[{name}]\n{paragraph}")
            return f"{len(text)} narrative section(s)."

        self._spawn("AI narrative", _job)

    # ── small dialogs ──────────────────────────────────────────────────────

    def _warn(self, message: str) -> None:
        self._log.append_line(f"! {message}")
        QMessageBox.warning(self, APP_NAME, message)

    def _prompt_text(self, title: str, label: str) -> str | None:
        from PyQt6.QtWidgets import QInputDialog

        text, ok = QInputDialog.getText(self, title, label, QLineEdit.EchoMode.Normal)
        return text.strip() if ok else None

    def _prompt_choice(self, title: str, label: str,
                       options: list[str]) -> str | None:
        from PyQt6.QtWidgets import QInputDialog

        text, ok = QInputDialog.getItem(self, title, label, options, 0, False)
        return text if ok else None

    def _toggle_theme(self) -> None:
        ## Every card in the window repaints with the theme; the strip and the
        ## panels after them.
        toggle_theme(window=self, then=self._restyle_chrome)

    def _restyle_chrome(self) -> None:
        for tile in self._tiles.values():
            tile.restyle()
        self._status_panel.restyle()
        for panel in self._panels.values():
            panel.restyle()


class _ReportRelay(QObject):
    """Carries a finished report's Markdown path from the worker thread to the
    GUI thread, where its tab is made. Emitting from the worker queues the call
    on the Hub's thread, so no widget is ever built off-thread."""

    ready = pyqtSignal(str, str)


#: The heading above an uncaught exception's traceback in the Output tab.
UNEXPECTED_ERROR = "✘ Unexpected error — the action was abandoned, the Hub carries on:"


def install_excepthook(window: HubWindow) -> None:
    """Log uncaught exceptions — to stderr and the Hub's Output tab — instead
    of losing the app to them (pyLabKit's ``labkit.ui.excepthook``).

    PyQt6 treats an exception escaping a slot as fatal and aborts the process
    when ``sys.excepthook`` is the default, so one unexpected error in a
    button handler (a YAML edited into a shape nothing anticipated, say) took
    every open window down with it. The handler that raised is abandoned; the
    Hub stays up, and the traceback is in the log for the bug report.
    """
    excepthook.install_excepthook(window._log.append_line, owner=window,
                                  message=UNEXPECTED_ERROR)


def main() -> None:
    app = QApplication.instance() or QApplication(sys.argv)
    configure_identity(app)
    apply_saved_theme(app)
    person, rest = take_person(sys.argv[1:])
    initial = rest[0] if rest else None
    window = HubWindow(initial, person=person)
    install_excepthook(window)
    window.show()
    raise SystemExit(run_event_loop(app))


if __name__ == "__main__":
    main()
