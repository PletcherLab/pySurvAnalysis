"""The two dialogs behind the Hub's Create/Load and Experiments cards.

* :class:`ProjectInfoDialog` — the ``project.yaml`` editor. Three of the four
  ways into a Project share it (create the directory outright, initialize one
  already on disk, edit the one that is open), because the *design* half is
  identical and only the directory and the name differ.
* :class:`MemberConfigsDialog` — the bulk view: every subdirectory of a
  Project with its config and data status, so the missing configs can be made
  and the ambiguous ones settled without hunting through a file manager.

**What is edited here is a seed, not an authority** (ADR-0001). Project
Defaults are inherited by a member that says nothing; a member that states its
own value keeps it. Exactly one thing is enforced across members — the
Experiment Type — which is why that is the only field this dialog checks a
copied config against.
"""

from __future__ import annotations

from pathlib import Path

from labkit.ui.experiment_box import ExperimentFactorBox
from labkit.ui.icons import icon
from labkit.ui.theme import Category
from labkit.ui.widgets import ActionButton
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .. import APP_NAME, across_experiments, time_units, worm
from .. import ui  # noqa: F401 - pySurv's choices for the UI kit
from ..ui.busy import busy
from ..domain import (
    Project,
    ProjectError,
    config as cfgmod,
    is_experiment_dir,
    is_project_dir,
    layout as layout_mod,
)
from ..domain.project import refuse_unportable_folder
from ..experiment_types import available_types, get_type
from ..help.pages import MANUAL
from ..help.window import HelpButton, install_f1, with_help

#: ``defaults:`` keys this dialog owns. Anything else in the section rides
#: through an edit untouched — the same promise ``config.py`` makes about
#: unknown keys, and the reason a hand-written project.yaml is safe to open.
#: That includes a pre-Focus ``factors:``: Project Defaults no longer carry
#: design (ADR-0011), but members that inherit one migrate it into their own
#: ``Interaction`` Focus on their next analysis, so it is kept, not edited.
_MANAGED_DEFAULT_KEYS = ("experiment_type", "global")


class ProjectInfoDialog(QDialog):
    """Create, initialize or edit a Project's ``project.yaml``.

    ``saved_dir`` is the Project directory on success, ``None`` on cancel.

    Two of the three ways in share this dialog through the
    *initialize_existing* flag rather than a subclass: creating the directory
    outright and promoting one that already exists differ only in where the
    directory comes from and whether the name is the user's to choose.
    Pointing it at a directory that already is a Project turns it into the
    editor for that Project, which is what the Hub's **Project design…** does.
    """

    def __init__(self, parent=None, start_dir: str | None = None, *,
                 initialize_existing: bool = False) -> None:
        super().__init__(parent)
        self._initialize = bool(initialize_existing)
        self.setWindowTitle("Initialize existing directory"
                            if self._initialize else "Create / edit project")
        self.setMinimumWidth(560)
        self.saved_dir: str | None = None
        #: Everything in ``defaults:`` this form does not own, kept verbatim.
        self._carried_defaults: dict = {}
        #: ``global:`` values read off disk, so a key the chosen type does not
        #: define is still shown rather than silently dropped on the next save.
        self._global_values: dict = {}
        self._global_widgets: dict[str, QWidget] = {}
        self._type_touched = False
        self._data_touched = False
        #: The type whose defaults the Global form was last built from.
        self._shown_type = None
        #: Whether the file on disk had the test across experiments on, so a
        #: save that turns it on can add the step to the batch script once.
        self._factor_was_on = False

        outer = QVBoxLayout(self)
        intro = QLabel(
            "Turn a directory you already have into a Project: it keeps its "
            "own name, its subdirectories become the Member Experiments, and "
            "the type below is inferred from the first one that has a config. "
            "This writes project.yaml into it."
            if self._initialize else
            "A Project is a directory whose subdirectories are independent "
            "Member Experiments of one question. This writes its "
            "project.yaml — choosing a directory that already is a Project "
            "edits it instead."
        )
        intro.setWordWrap(True)
        outer.addWidget(with_help(intro, "project-create"))
        install_f1(self, lambda: "project-create")

        form = QFormLayout()
        form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)

        dir_row = QHBoxLayout()
        self.dir_edit = QLineEdit(start_dir or "")
        self.dir_edit.editingFinished.connect(self._on_dir_changed)
        browse = QPushButton(icon("browse"), " Browse…")
        browse.clicked.connect(self._browse)
        dir_row.addWidget(self.dir_edit, 1)
        dir_row.addWidget(browse)
        holder = QWidget()
        holder.setLayout(dir_row)
        form.addRow("Directory:", holder)

        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("defaults to the directory name")
        if self._initialize:
            ## The directory IS the Project, so it names it. Shown rather than
            ## hidden, so the user can see what it will be called.
            self.name_edit.setReadOnly(True)
            self.name_edit.setToolTip(
                "The chosen directory's own name — initializing in place does "
                "not rename it.")
        form.addRow("Project name:", self.name_edit)

        self.question_edit = QLineEdit()
        self.question_edit.setPlaceholderText(
            "The one question these experiments address — the report cover "
            "and the AI narrative both read it.")
        form.addRow("Question:", with_help(self.question_edit, "config-project"))

        ## Top level of project.yaml, not a Project Default: the Project's own
        ## choice, which no member inherits, so turning it on puts no
        ## member's results out of date (ADR-0001 as amended 2026-12-11).
        self.experiment_box = ExperimentFactorBox(
            checked=across_experiments.DEFAULT, tooltip=across_experiments.TOOLTIP)
        form.addRow("", with_help(self.experiment_box, "across-experiments",
                                  stretch=False))
        outer.addLayout(form)

        # ---- Project Defaults (a seed, not an authority) -------------------
        box = QGroupBox("Project Defaults — seeded into every new member")
        dform = QFormLayout(box)
        dform.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        ## A group box title cannot hold a widget, so its "?" heads the body.
        defaults_help = QHBoxLayout()
        defaults_help.addStretch(1)
        defaults_help.addWidget(HelpButton("config-project"))
        dform.addRow(defaults_help)

        self.type_combo = QComboBox()
        for exp_type in available_types():
            self.type_combo.addItem(exp_type.label, exp_type.key)
        self.type_combo.setToolTip(
            "The one thing enforced across members: every Member Experiment "
            "must share it, because it describes the data source — input "
            "shape, time unit, censoring and report sections.")
        self.type_combo.currentIndexChanged.connect(self._on_type_changed)
        dform.addRow("Experiment type:", with_help(self.type_combo, "experiment-types"))

        ## What the members' data is: separate from the type, since a DAM
        ## recording can be a lifespan or a starvation assay alike.
        self.data_combo = QComboBox()
        for key, label in cfgmod.DATA_SOURCES.items():
            self.data_combo.addItem(label, key)
        self.data_combo.setToolTip(
            "What each member's data is: a DLife workbook, a folder of DAM "
            "monitor files (Monitor<N>.txt) with its design, or a worm plate "
            "workbook (C. elegans plates censused by date). DAM and Worm are "
            "written as input.format: dam or worm in the Project Defaults, so "
            "every member reads its data that way.")
        self.data_combo.currentIndexChanged.connect(self._on_data_changed)
        data_row = with_help(self.data_combo, "dam-recordings")
        ## Its ? follows the choice: the worm page for worm plate workbooks.
        self._data_help = data_row.findChild(HelpButton)
        dform.addRow("Data:", data_row)
        ## A worm plate workbook's OtherDead column: deaths, or censored at
        ## their census (ADR-0018). Shown only for worm plate workbooks.
        self.other_combo = QComboBox()
        for key, label in worm.OTHER_DEATHS.items():
            self.other_combo.addItem(label, key)
        self.other_combo.setToolTip(
            "What each member's OtherDead worms are (bagged, ruptured, crawled "
            "off): counted as deaths, the default, or censored at the census "
            "they were found at. Censor them is written as "
            "input.other_deaths: censored in the Project Defaults; a member's "
            "own setting, from the Hub's QC panel, overrides it.")
        self._other_row = with_help(self.other_combo, "worm-workbooks")
        dform.addRow("Other deaths:", self._other_row)
        self._data_form = dform
        self._sync_other_row()
        design_note = QLabel(
            "No factors here: they are discovered from each member's data "
            "file, and each member names its own Focuses — members rarely "
            "share a design, so a Focus is never inherited.")
        design_note.setWordWrap(True)
        design_note.setStyleSheet("color: palette(mid); font-style: italic;")
        dform.addRow("", design_note)

        ## Built from the selected type's own `default_global`, so a type that
        ## grows a setting grows a field here without this dialog knowing its
        ## name. Keys already in the file survive a type change for the same
        ## reason.
        self._global_form = QFormLayout()
        self._global_form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        global_holder = QWidget()
        global_holder.setLayout(self._global_form)
        global_row = QHBoxLayout()
        global_row.setSpacing(4)
        global_row.addWidget(global_holder, 1)
        global_row.addWidget(HelpButton("config-global"), 0, Qt.AlignmentFlag.AlignTop)
        dform.addRow("Global:", global_row)
        outer.addWidget(box)

        note = QLabel(
            "Defaults are a seed and a template: a member that states its own "
            "value keeps it, and a member that says nothing follows an edit "
            "made here. Only the Experiment Type is enforced across members.")
        note.setWordWrap(True)
        note.setStyleSheet("color: palette(mid); font-style: italic;")
        outer.addWidget(note)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        outer.addWidget(buttons)

        self._rebuild_global_form()
        if start_dir:
            self._on_dir_changed()

    # ── the directory ──────────────────────────────────────────────────────

    def _browse(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self,
            "Choose the directory to initialize" if self._initialize
            else "Choose where the Project goes",
            self.dir_edit.text() or str(Path.home()))
        if chosen:
            self.dir_edit.setText(chosen)
            self._on_dir_changed()

    @busy
    def _on_dir_changed(self) -> None:
        """Re-read whatever the chosen directory already says about itself."""
        text = self.dir_edit.text().strip()
        if not text:
            return
        target = Path(text).expanduser()
        if self._initialize or is_project_dir(target):
            self.name_edit.setText(target.name)
        if is_project_dir(target):
            self._load_existing(target)
        elif self._initialize:
            ## Nothing to load, but its subdirectories may already agree on a
            ## type — a study started before Projects existed.
            self._infer_type_from_members(target)
            self._infer_data_from_members(target)

    def _load_existing(self, directory: Path) -> None:
        """Fill the form from a ``project.yaml`` that is already there."""
        try:
            config = cfgmod.read_yaml(directory / cfgmod.PROJECT_FILENAME)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, self.windowTitle(),
                                f"{directory.name}'s project.yaml could not be "
                                f"read:\n{exc}")
            return
        self.name_edit.setText(str(config.get("name") or directory.name))
        self.question_edit.setText(str(config.get("question") or ""))
        ## A value that is neither true nor false shows unticked; Validate
        ## YAMLs names it, and a save writes what the box shows.
        try:
            self._factor_was_on = across_experiments.is_on(config)
        except ValueError:
            self._factor_was_on = False
        self.experiment_box.setChecked(self._factor_was_on)
        defaults = config.get("defaults")
        defaults = dict(defaults) if isinstance(defaults, dict) else {}
        self._carried_defaults = {k: v for k, v in defaults.items()
                                  if k not in _MANAGED_DEFAULT_KEYS}
        self._set_type(defaults.get("experiment_type"))
        self._set_data(cfgmod.data_source(defaults))
        section = defaults.get("input")
        self._set_other(worm.other_deaths_setting(
            section.get(worm.OTHER_DEATHS_KEY) if isinstance(section, dict) else None))
        section = defaults.get("global")
        self._global_values = dict(section) if isinstance(section, dict) else {}
        self._rebuild_global_form()

    def _infer_type_from_members(self, directory: Path) -> None:
        """Adopt the type of the first subdirectory that already has a config.

        A directory being initialized usually holds experiments already, and
        their type is the answer — offering the alphabetically-first type
        instead would silently propose one the Project's own contents refute.
        """
        if self._type_touched:
            return
        try:
            entries = sorted(directory.iterdir(), key=lambda p: p.name)
        except OSError:
            return
        for path in entries:
            if not path.is_dir() or not is_experiment_dir(path):
                continue
            try:
                config = cfgmod.load_config(path)
            except (OSError, ValueError):
                continue
            self._set_type(config.get("experiment_type"))
            ## The Global form follows, or a Starvation Project would be
            ## offered Standard Lifespan's days.
            self._carry_globals_to_type()
            return

    def _infer_data_from_members(self, directory: Path) -> None:
        """DAM when every subdirectory holding data holds DAM monitor files,
        Worm when every one holds a worm plate workbook, and otherwise DLife,
        whether or not they have configs yet: the folders say what their data
        is better than a default does. A mix is a DLife Project (Scott,
        2026-12-19: "allow mixing DLife and DAM runs"), whose DAM members state
        their own format, so one DAM run among workbooks must not make every
        workbook a member the Project refuses. A member's ``data_file:`` is
        followed, as LabData's members name their run's data that way."""
        if self._data_touched:
            return
        from .. import dam
        from ..domain import layout

        try:
            entries = sorted(directory.iterdir(), key=lambda p: p.name)
        except OSError:
            return
        kinds: set[str] = set()
        for path in entries:
            if not path.is_dir() or path.name.startswith("."):
                continue
            try:
                config = cfgmod.load_config(path) if is_experiment_dir(path) else None
            except (OSError, ValueError):
                config = None
            try:
                found = layout.data_location(path, config=config).path
            except Exception:  # noqa: BLE001 - an unreadable folder says nothing
                continue
            if found is None:
                continue
            kinds.add("dam" if dam.is_recording(found)
                      else "worm" if worm.is_workbook(found) else "dlife")
        if kinds:
            self._set_data(kinds.pop() if len(kinds) == 1 else "dlife")

    def _set_data(self, key: str) -> None:
        index = self.data_combo.findData(key)
        if index >= 0:
            blocked = self.data_combo.blockSignals(True)
            self.data_combo.setCurrentIndex(index)
            self.data_combo.blockSignals(blocked)
        self._sync_other_row()

    def _on_data_changed(self) -> None:
        self._data_touched = True
        self._sync_other_row()

    def _set_other(self, key: str) -> None:
        index = self.other_combo.findData(key)
        if index >= 0:
            self.other_combo.setCurrentIndex(index)

    def _sync_other_row(self) -> None:
        """Other deaths: is a worm plate workbook's question alone, and the
        Data: row's ? opens the page for the data chosen."""
        worm_data = self.data_combo.currentData() == "worm"
        topic = "worm-workbooks" if worm_data else "dam-recordings"
        self._data_help.set_ref(
            topic, tooltip=MANUAL.labels.button_tooltip.format(
                title=MANUAL.pages.title(topic), topic=topic))
        form = getattr(self, "_data_form", None)
        if form is not None:
            form.setRowVisible(self._other_row, worm_data)

    # ── the type and its globals ───────────────────────────────────────────

    def _set_type(self, key) -> None:
        try:
            resolved = get_type(key)
        except ValueError:
            ## A config naming a type this build does not have: leave the
            ## combo alone rather than silently retyping the Project.
            return
        index = self.type_combo.findData(resolved.key)
        if index >= 0:
            blocked = self.type_combo.blockSignals(True)
            self.type_combo.setCurrentIndex(index)
            self.type_combo.blockSignals(blocked)

    def _current_type(self):
        return get_type(self.type_combo.currentData())

    def _on_type_changed(self) -> None:
        self._type_touched = True
        self._carry_globals_to_type()

    def _carry_globals_to_type(self) -> None:
        """Rebuild the Global form for the type now chosen, keeping what the
        form says except the last type's own defaults.

        A value that is only the last type's default is not a choice anyone
        made: carried over, Standard Lifespan's ``days`` would follow a
        Project made a Starvation one, whose default is hours. A value that
        differs from it (one typed here, or one the file states) is kept.
        """
        if self._shown_type is not None and self._shown_type is self._current_type():
            return
        old = dict(self._shown_type.default_global) if self._shown_type else {}
        values = self._read_global_form()
        self._global_values = {k: v for k, v in values.items()
                               if k not in old or v != old[k]}
        self._rebuild_global_form()

    def _rebuild_global_form(self) -> None:
        while self._global_form.rowCount():
            self._global_form.removeRow(0)
        self._global_widgets = {}
        exp_type = self._current_type()
        self._shown_type = exp_type
        seed = dict(exp_type.default_global)
        choices = dict(getattr(exp_type, "global_choices", None) or {})
        ## The type's keys first, then anything the file carries that the type
        ## does not define — dropping those on a save would edit a config the
        ## user never touched.
        keys = list(seed) + [k for k in self._global_values if k not in seed]
        for key in keys:
            value = self._global_values.get(key, seed.get(key))
            if isinstance(value, bool):
                widget: QWidget = QCheckBox()
                widget.setChecked(bool(value))
            elif key in choices:
                widget = _choice_combo(choices[key], value, seed.get(key))
            else:
                widget = QLineEdit("" if value is None else str(value))
                widget.setPlaceholderText(
                    "" if key not in seed else f"default: {seed[key]}")
            self._global_widgets[key] = widget
            self._global_form.addRow(f"{key}:", widget)
        unit = self._global_widgets.get("time_unit")
        if isinstance(unit, QComboBox):
            unit.currentIndexChanged.connect(self._sync_time_label)
            self._sync_time_label()

    def _sync_time_label(self) -> None:
        """Keep an automatic time label (``Age (days)``) saying the chosen
        unit. A label the person wrote themselves is left as it is."""
        unit = self._global_widgets.get("time_unit")
        label = self._global_widgets.get("time_label")
        if not isinstance(unit, QComboBox) or not isinstance(label, QLineEdit):
            return
        chosen = time_units.canonical(unit.currentData() or unit.currentText())
        if chosen is None:
            return
        text = label.text().strip()
        if not text or time_units.is_automatic_label(text):
            label.setText(time_units.automatic_label(chosen))

    def _read_global_form(self) -> dict:
        seed = dict(self._current_type().default_global)
        out: dict = {}
        for key, widget in self._global_widgets.items():
            if isinstance(widget, QCheckBox):
                out[key] = widget.isChecked()
                continue
            if isinstance(widget, QComboBox):
                out[key] = widget.currentData() or widget.currentText()
                continue
            text = widget.text().strip()
            if not text:
                ## Empty means "inherit the type's default"; writing "" would
                ## freeze an empty string into the Project instead.
                continue
            out[key] = _coerce(text, seed.get(key, self._global_values.get(key)))
        return out

    # ── saving ─────────────────────────────────────────────────────────────

    def _resolved_target(self) -> Path | None:
        text = self.dir_edit.text().strip()
        if not text:
            QMessageBox.warning(self, self.windowTitle(),
                                "Choose a directory first.")
            return None
        target = Path(text).expanduser().resolve()

        if self._initialize:
            if not target.is_dir():
                QMessageBox.warning(
                    self, self.windowTitle(),
                    f"{target} does not exist.\n\nUse 'Create project…' to "
                    f"make a Project whose directory does not exist yet.")
                return None
            if is_project_dir(target):
                QMessageBox.warning(
                    self, self.windowTitle(),
                    f"{target.name} is already a Project.\n\nOpen it, then use "
                    f"'Project design…' to change its project.yaml.")
                return None
        else:
            ## A folder typed here that is not on disk yet is made here.
            try:
                refuse_unportable_folder(target)
            except ProjectError as exc:
                QMessageBox.warning(self, self.windowTitle(), str(exc))
                return None

        ## A project.yaml written beside a survival_config.yaml makes a Project
        ## whose only experiment is its own root — zero members and nothing to
        ## bind. The Project belongs on the parent.
        if is_experiment_dir(target) and not is_project_dir(target):
            resp = QMessageBox.question(
                self, self.windowTitle(),
                f"'{target.name}' is an Experiment Directory, not a Project.\n\n"
                f"Create the Project on '{target.parent.name}' instead, so "
                f"'{target.name}' becomes one of its members?")
            if resp != QMessageBox.StandardButton.Yes:
                return None
            target = target.parent
            self.dir_edit.setText(str(target))
            if self._initialize:
                self.name_edit.setText(target.name)
        return target

    def accept(self) -> None:  # noqa: D102 - Qt override
        target = self._resolved_target()
        if target is None:
            return

        exp_type = self._current_type()
        defaults = cfgmod.with_data_source(self._carried_defaults,
                                           self.data_combo.currentData())
        if self.data_combo.currentData() == "worm":
            defaults = cfgmod.with_other_deaths(defaults,
                                                self.other_combo.currentData())
        globals_ = self._read_global_form()
        if globals_:
            defaults["global"] = globals_
        name = self.name_edit.text().strip() or target.name
        question = self.question_edit.text().strip()
        factor = self.experiment_box.isChecked()

        try:
            if is_project_dir(target):
                ## Edit in place: read, mutate, write. Anything this form does
                ## not own — scripts, experiment_scripts, a key from a future
                ## version — is carried through untouched.
                project = Project(target)
                project.config["name"] = name
                project.config["question"] = question
                seed = {"experiment_type": exp_type.key, **dict(defaults)}
                project.config["defaults"] = seed
                project.config = across_experiments.with_option(project.config, factor)
                if factor and not self._factor_was_on:
                    ## Turned on here: a Batch Run of a Project whose batch
                    ## script predates the step runs it too.
                    from ..script_editor import project_actions

                    project_actions.add_across_step(project.config.get("scripts"))
                project.save()
            else:
                target.mkdir(parents=True, exist_ok=True)
                project = Project.create(
                    target, name=name, question=question,
                    type_key=exp_type.key, defaults=defaults,
                    experiment_factor=factor)
        except (ProjectError, OSError, ValueError) as exc:
            QMessageBox.warning(self, self.windowTitle(),
                                f"Could not write project.yaml:\n{exc}")
            return

        self.saved_dir = str(project.directory)
        super().accept()


def _choice_combo(options, value, default) -> QComboBox:
    """A list of a setting's allowed values, showing *value*.

    A value on disk that is none of them (``weeks``) is shown as it is, not
    silently replaced: saving keeps it, and Validate YAMLs names it.
    """
    combo = QComboBox()
    for option in options:
        combo.addItem(str(option), str(option))
    text = "" if value is None else str(value).strip()
    wanted = text or ("" if default is None else str(default))
    for i, option in enumerate(options):
        ## Case and a missing plural forgiven, as the config's reader forgives
        ## them: "Day" is days.
        if str(option).lower() in {wanted.lower(), f"{wanted.lower()}s"}:
            combo.setCurrentIndex(i)
            return combo
    if wanted:
        combo.addItem(f"{wanted} (not one pySurv knows)", wanted)
        combo.setCurrentIndex(combo.count() - 1)
    return combo


def _coerce(text: str, like):
    """Read *text* back as the kind of value *like* is.

    Types declare their defaults as real YAML scalars (``min_n_per_chamber``
    is an int, ``time_label`` a string), and writing every field back as a
    string would turn a validated integer setting into one that fails
    validation the next time the config is read.
    """
    if isinstance(like, bool):
        return text.strip().lower() in {"1", "true", "yes", "on"}
    if isinstance(like, int):
        try:
            return int(text)
        except ValueError:
            return text
    if isinstance(like, float):
        try:
            return float(text)
        except ValueError:
            return text
    return text


class MemberConfigsDialog(QDialog):
    """Create and settle the per-member ``survival_config.yaml`` files.

    ``project.yaml`` holds the shared defaults; the member configs live one
    level down, one per experiment directory — so a Project directory itself
    has no member config to select. This is where those files are made: every
    immediate subdirectory is listed with its config and data status, missing
    ones are scaffolded from the Project Defaults, and an ambiguous one gets
    the ``data_file:`` the loader refuses to guess.
    """

    def __init__(self, parent, project: Project, *, log=None,
                 on_change=None) -> None:
        super().__init__(parent)
        self._project = project
        self._log = log or (lambda _msg: None)
        self._on_change = on_change
        self._rows: list = []
        self.changed = False
        self.setWindowTitle(f"{APP_NAME} — Experiment configs")
        self.setMinimumWidth(600)

        outer = QVBoxLayout(self)
        intro = QLabel(
            f"Each experiment directory in <b>{project.name}</b> carries its "
            f"own {cfgmod.CONFIG_FILENAME}. Missing ones are scaffolded from "
            f"the Project Defaults ({project.type.label}) and stay minimal, so "
            f"later edits to the Project keep reaching them.")
        intro.setWordWrap(True)
        intro.setTextFormat(Qt.TextFormat.RichText)
        outer.addWidget(with_help(intro, "project-members"))
        install_f1(self, lambda: "project-members")

        self._table = QTableWidget(0, 4)
        self._table.setHorizontalHeaderLabels(
            ["Directory", "Config", "Data files", "Status"])
        self._table.verticalHeader().setVisible(False)
        header = self._table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._table.setSelectionBehavior(
            QTableWidget.SelectionBehavior.SelectRows)
        self._table.itemSelectionChanged.connect(self._sync_buttons)
        self._table.itemDoubleClicked.connect(self._on_double_click)
        outer.addWidget(self._table)

        grid = QGridLayout()
        self._btn_create = ActionButton("Create config", Category.TOOLS,
                                        icon_name="new")
        self._btn_create.setToolTip(
            "Scaffold this directory's survival_config.yaml from the Project "
            "Defaults.")
        self._btn_create.clicked.connect(self._create_selected)
        self._btn_create_all = ActionButton("Create all missing",
                                            Category.TOOLS, icon_name="batch")
        self._btn_create_all.clicked.connect(self._create_all_missing)
        self._btn_data_file = ActionButton("Set data file…", Category.TOOLS,
                                           icon_name="excel")
        self._btn_data_file.setToolTip(
            "Name which of several candidate files is this member's data. The "
            "loader refuses to guess, so the answer is written into the "
            "config where the next run reads it.")
        self._btn_data_file.clicked.connect(self._name_data_file)
        self._btn_edit = ActionButton("Edit config…", Category.TOOLS,
                                      icon_name="config")
        self._btn_edit.setToolTip(
            f"Open this member's {cfgmod.CONFIG_FILENAME} in pySurv's config "
            f"editor (the same window as Edit About…): the About LabData files "
            f"the recording by, and the design its data file declares.")
        self._btn_edit.clicked.connect(self._edit_selected)
        ## What the recording is (ADR-0014), in pysurv-config: the one editor
        ## of a member's config here, and it writes about: alone. "Edit
        ## config…" opens it too; this label stays because the Lab Hub's
        ## bring-a-Project Wizard quotes it.
        self._btn_about = ActionButton("Edit About…", Category.TOOLS,
                                       icon_name="info")
        self._btn_about.setToolTip(
            "Describe this member's recording — its title, purpose, flies, "
            "protocol and what each level means — in the about: section of "
            f"its {cfgmod.CONFIG_FILENAME}. Nothing else in the file is "
            "changed, and no analysis reads it.")
        self._btn_about.clicked.connect(self._edit_about_selected)
        #: The About editors this dialog opened, kept alive while shown.
        self._about_windows: list = []
        for i, (btn, topic) in enumerate((
                (self._btn_create, "project-members"),
                (self._btn_create_all, "project-members"),
                (self._btn_data_file, "config-input"),
                (self._btn_edit, "config-experiment"),
                (self._btn_about, "config-about"))):
            grid.addWidget(with_help(btn, topic), i // 2, i % 2)
        for col in range(2):
            grid.setColumnStretch(col, 1)
        outer.addLayout(grid)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        outer.addWidget(buttons)

        self.reload()

    # ── the table ──────────────────────────────────────────────────────────

    @busy
    def reload(self) -> None:
        root = self._project.directory
        ## Both walks, deduplicated by name: members_in answers "what is
        ## experiment-shaped" and drops an empty folder, initializable_dirs
        ## answers "what has no config yet" and drops a healthy member. The
        ## union is every directory this dialog can act on.
        items = {}
        for item in layout_mod.members_in(root):
            items[item.name] = item
        for item in layout_mod.initializable_dirs(root):
            items.setdefault(item.name, item)
        self._rows = [items[name] for name in sorted(items, key=str.lower)]

        self._table.setRowCount(0)
        for item in self._rows:
            row = self._table.rowCount()
            self._table.insertRow(row)
            files = ", ".join(item.candidates) if item.candidates else "none"
            status = item.status or "empty"
            for col, value in enumerate((item.name,
                                         "yes" if item.configured else "missing",
                                         files, status)):
                cell = QTableWidgetItem(value)
                if item.detail:
                    cell.setToolTip(item.detail)
                self._table.setItem(row, col, cell)
        if self._rows:
            self._table.selectRow(0)
        self._sync_buttons()

    def _selected(self):
        rows = {i.row() for i in self._table.selectedIndexes()}
        if len(rows) != 1:
            return None
        row = rows.pop()
        return self._rows[row] if 0 <= row < len(self._rows) else None

    def _sync_buttons(self) -> None:
        item = self._selected()
        self._btn_create.setEnabled(item is not None and not item.configured)
        self._btn_edit.setEnabled(item is not None and item.configured)
        self._btn_about.setEnabled(item is not None and item.configured)
        self._btn_data_file.setEnabled(
            item is not None and item.fix == "data_file")
        self._btn_create_all.setEnabled(
            any(not row.configured for row in self._rows))

    # ── actions ────────────────────────────────────────────────────────────

    def _on_double_click(self, _item) -> None:
        item = self._selected()
        if item is None:
            return
        if item.configured:
            self._edit_selected()
        else:
            self._create_selected()

    def _scaffold(self, name: str) -> bool:
        """The Project's own scaffolding path, not a second one: a config
        written any other way would not inherit the Project Defaults, and a
        member that restates a default freezes it."""
        try:
            self._project.add_member(name)
        except (ProjectError, OSError, ValueError) as exc:
            QMessageBox.warning(self, self.windowTitle(),
                                f"Could not create the config for "
                                f"'{name}':\n{exc}")
            return False
        self._log(f"Scaffolded {cfgmod.CONFIG_FILENAME} in {name} from the "
                  f"Project Defaults.")
        self.changed = True
        return True

    @busy
    def _create_selected(self) -> None:
        item = self._selected()
        if item is None or item.configured:
            return
        if self._scaffold(item.name):
            self._finish()

    @busy
    def _create_all_missing(self) -> None:
        missing = [row.name for row in self._rows if not row.configured]
        if not missing:
            return
        resp = QMessageBox.question(
            self, self.windowTitle(),
            f"Scaffold a {cfgmod.CONFIG_FILENAME} in {len(missing)} "
            f"directory(ies)?\n\n" + ", ".join(missing))
        if resp != QMessageBox.StandardButton.Yes:
            return
        for name in missing:
            self._scaffold(name)
        self._finish()

    def _name_data_file(self) -> None:
        item = self._selected()
        if item is None or not item.candidates:
            return
        choice, ok = QInputDialog.getItem(
            self, f"Which file is {item.name}?", "The experiment's data file:",
            list(item.candidates), 0, False)
        if not ok or not choice:
            return
        ## A config that does not parse is said, never overwritten: writing
        ## `data_file:` into an empty mapping would replace the user's file.
        try:
            config = cfgmod.load_config(item.directory)
        except ValueError as exc:
            QMessageBox.warning(self, self.windowTitle(),
                                f"{item.name}'s config could not be read, so "
                                f"nothing was written:\n{exc}")
            return
        ## Relative to the member folder (data/a.csv), not the bare name the
        ## choice was offered under — that named a file at the root.
        value = layout_mod.data_file_value(item.directory, choice)
        config["data_file"] = value
        cfgmod.save_config(item.directory, config)
        self._log(f"{item.name}: data_file: {value}")
        self.changed = True
        self._finish()

    def _edit_selected(self):
        """Open the selected member in pysurv-config, never a text editor.

        A member's config is edited in the app's own config editor: its About
        is what LabData files the recording by, and a plain YAML file showed
        none of those fields until someone typed them from memory. The rest
        of the file (Focuses, scripts, exclusions, ``omit:``, ``global:``)
        has its own windows in the Hub and is kept as it is on a save.
        """
        return self._edit_about_selected()

    def _edit_about_selected(self):
        """Open pysurv-config on the selected member's folder.

        As this dialog's child window. The Hub runs the dialog modally, and a
        modal dialog blocks every window that is not its own: one opened with
        no parent showed, but took no key or click until the dialog closed.
        A child window is still a window of its own, and stays open when the
        dialog closes.
        """
        from .config_editor import ConfigEditorWindow

        item = self._selected()
        if item is None or not item.configured:
            return None
        window = ConfigEditorWindow(item.directory, self)
        window.aboutSaved.connect(
            lambda path, name=item.name: self._log(f"{name}: saved its About in {path}"))
        self._about_windows = [w for w in self._about_windows if w.isVisible()]
        self._about_windows.append(window)
        window.show()
        return window

    def _finish(self) -> None:
        self._project.members(reload=True)
        self.reload()
        if self._on_change is not None:
            self._on_change()
