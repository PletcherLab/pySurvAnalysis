"""``pysurv-config`` — describe one recording: its ``about:`` section.

A lifespan recording is described in its own folder, usually before any
Project exists, and a catalogue then files it from there (ADR-0014). This
window opens such a folder — a DLife workbook at its root or in ``data/``, or
the one ``data_file:`` names, with or without a ``survival_config.yaml`` — and
shows two tabs:

* **About** — the section's fields, in the person's own words: title, purpose,
  experimenter, series, the flies, the protocol, notes, each factor's kind
  and a line for what each level means. ``run:`` is the catalogue's and is
  shown, never typed. **Start from another recording…** fills in what
  recordings of one series share.
* **Design** — the workbook's design, read-only: its factors and levels, its
  chambers with their sample sizes, and the chambers its ChamberFlags sheet
  excludes. The design is the workbook's Design sheet; it is never declared
  in the config, and nothing here writes the workbook. A **DAM recording**
  (a folder of ``Monitor<N>.txt`` files, ADR-0016) brings no design, so for
  one the tab is :class:`~.dam_design_editor.DamDesignEditor`: its factors,
  their levels and each monitor's tubes are typed here, and Save writes them
  as ``dam_design.csv`` beside the monitor files — the recording's design,
  still never the config's.

**Save** writes the ``about:`` section and nothing else in the config
(:func:`config.write_about`), and a DAM recording's design file when it was
edited: every other key is taken from the file as it is
on disk at that moment — ``focuses:``, ``scripts:``, ``exclusions:``,
``omit:``, ``global:`` — and a folder with no config gets one holding
``about:`` alone. Before writing, the window checks whether the file changed
since it read it — a catalogue rewrites the section after filing — and if it
did, asks: reload, overwrite, or cancel. It never overwrites silently.

No Experiment is constructed: loading one creates ``analysis/`` and ``qc/``,
and describing a folder must leave nothing in it but the config. Nothing here
is read by an analysis.

**Opened for a person** (the Lab Hub's Current Person, a lab handle such as
``scott``, handed over as ``--person`` or ``LABHUB_PERSON``:
:mod:`labkit.handover`), the window's title names them and keeps them
while it is open, and a lifespan whose About names no experimenter starts with
their handle in Experimenter, as the organism, the age at start and the
protocol start with the lab's usual values (:meth:`AboutForm.starting_values`).
Opened for nobody, it is as it always was.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from labkit.gui_env import run_event_loop, sanitize_input_method_environment

## Before Qt is imported, not after: the overrides are read when the
## platform plugin initialises.
sanitize_input_method_environment()

from PyQt6.QtCore import QSize, Qt, pyqtSignal  # noqa: E402
from PyQt6.QtWidgets import (  # noqa: E402
    QAbstractItemView,
    QApplication,
    QFileDialog,
    QStackedWidget,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMainWindow,
    QMessageBox,
    QScrollArea,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from labkit import about as about_mod  # noqa: E402
from labkit.description import about_form as about_form_mod  # noqa: E402
from labkit.description import disk_conflict  # noqa: E402
from labkit.description.about_form import AboutLabels  # noqa: E402
from labkit.description.about_model import AboutDefaults, DescribedDesign  # noqa: E402
from labkit.description.design_tables import fit_rows  # noqa: E402
from labkit.description.disk_conflict import (  # noqa: E402
    DiffWords,
    DiskQuestionLabels,
    FileGuard,
)
from labkit.handover import take_person, titled  # noqa: E402
from labkit.ui.icons import configure_identity  # noqa: E402
from labkit.ui.theme import (  # noqa: E402
    Category,
    apply_saved_theme,
    theme_toggle_icon,
    toggle_theme,
)
from labkit.ui.widgets import ActionButton, TopBar  # noqa: E402

from .. import APP_NAME  # noqa: E402
from .. import dam  # noqa: E402
from .. import worm  # noqa: E402
from .. import ui  # noqa: E402, F401 - pySurv's choices for the UI kit
from ..ui.busy import busy  # noqa: E402
from ..domain import config as cfgmod  # noqa: E402
from ..help.window import HelpButton, install_f1  # noqa: E402
from .dam_design_editor import DamDesignEditor  # noqa: E402

APP_TITLE = f"{APP_NAME} — About Editor"
HELP_TOPIC = "config-about"

#: Every word the About form shows, in pySurv's words (the form is pyLabKit's,
#: :mod:`labkit.description.about_form`). The rows' labels, the section headings
#: but the first, the Start button and the checks' words are the form's own,
#: which pySurv shares.
ABOUT_LABELS = AboutLabels(
    about_title="This recording",
    intro=("What this recording is, in your own words: why it was run, who ran it, "
           "the flies, the protocol and what each level means. Every field is "
           "optional, and no analysis reads any of it. Save writes only the about: "
           "section of survival_config.yaml; Focuses, scripts, exclusions and every "
           "other setting stay as they are."),
    run_tooltip=("The recording's id in the catalogue that filed it. Written by the "
                 "catalogue, never typed here, and never copied to another recording."),
    run_text="{run}",
    run_row="Run:",
    start_tooltip=(
        "Fill in what recordings of one series share from another recording's "
        "survival_config.yaml: the experimenter, the series, the flies, the "
        "protocol, and each factor's kind and each level's meaning, for the "
        "factors and levels this workbook has. The title, the purpose and the "
        "notes stay this recording's own, and run: is never taken. Nothing is "
        "written until you save."),
    start_filter=(f"Lifespan config ({cfgmod.CONFIG_FILENAME});;"
                  "YAML files (*.yaml *.yml);;All files (*)"),
    placeholders={
        "title": "One line, such as: Lifespan on two diets, InR knockdown, replicate 1",
        "purpose": ("One or two sentences: what was varied, in which flies, and what "
                    "the lifespan should show."),
        "series": "Shared by recordings of one study, such as diet-inr-2026",
        "organism": "Such as Drosophila melanogaster",
        "age_at_start": "At the start of the lifespan, such as 2-3 days",
        "protocol.name": "Such as DLife Lifespan",
        "protocol.version": "Such as 4",
    },
    tooltips={
        "organism": ("Filled in as Drosophila melanogaster when the file names none, "
                     "or Caenorhabditis elegans for a worm plate workbook. Change it, "
                     "or clear it to leave it out."),
        "age_at_start": ("Filled in as 2-3 days old when the file says nothing (not "
                         "for a worm plate workbook). Change it, or clear it to leave "
                         "it out."),
        "protocol.name": ("Filled in as DLife Lifespan when the file names no protocol. "
                          "Change it, or clear it to leave it out."),
    },
    person_tooltip=("Filled in as {person}, whom this window was opened for, when the "
                    "file names no experimenter. Change it, or clear it to leave it "
                    "out."),
    sex_tooltips={
        "female": "Every fly in the recording is female.",
        "male": "Every fly in the recording is male.",
        "hermaphrodite": ("Every animal in the recording is a hermaphrodite, as "
                          "C. elegans usually is."),
        "mixed": ("More than one sex in this recording: the Sex factor says which "
                  "chambers are which. Saved as the word 'mixed'. A chamber housing "
                  "both sexes is a level of that factor, described under Factors "
                  "and levels."),
    },
    nothing_to_start=("{label} has nothing to start from: no about: section, or none "
                      "of what recordings share for the factors this workbook has."),
    left_out=(" What it says of factors or levels this workbook does not have was "
              "left out."),
    started_from=("Started from {label}: {taken}.{left_out} The title, the purpose and "
                  "the notes are this recording's own and were left as they are. "
                  "Nothing is written until you save."),
    sex_factor_note="mixed: the design has a Sex factor",
    kind_tooltip="What kind of variable this factor is (about.factors.<factor>.kind)",
    meaning_tooltip=("A few words: the cross, the dose, the diet. Optional; saved under "
                     "about.factors."),
    factors_hint=("What kind of variable each factor is, and a few words for each "
                  "level: the cross, the dose, the diet. The rows are the workbook's "
                  "factors and levels, from its Design sheet."),
    no_factors_hint=("No factors to describe: the data file's design could not be "
                     "read (see the Design tab). What the file already says about "
                     "factors is kept as it is."),
)

#: What the lab's lifespans usually are, already typed into their fields
#: whenever the file gives none: the organism, the age at the start, and the
#: protocol's name. Part of the form as opened, so a folder never looks
#: changed for them; written with the first edit and save, like any field.
#: A window opened for a person adds their handle as the experimenter.
#:
#: A recording's sex is one word: the sex every fly is, or ``mixed`` when it
#: holds more than one — as when the workbook has a Sex factor, whose levels
#: say which chambers are which (Scott, 2026-11-27, with labdata, which reads
#: the word as a registry term's label). The form starts a recording with a
#: Sex factor, whose file says no sex, as mixed.
ABOUT_DEFAULTS = AboutDefaults(
    fields={"organism": "Drosophila melanogaster", "age_at_start": "2-3 days old"},
    protocol={"name": "DLife Lifespan"},
)

#: The organism of a worm plate workbook's lifespan (ADR-0018).
WORM_ORGANISM = "Caenorhabditis elegans"


def about_defaults_for(design: "FolderDesign") -> AboutDefaults:
    """What starts the About form for the folder *design* describes: the
    lab's fly values (:data:`ABOUT_DEFAULTS`), or for a worm plate workbook
    *C. elegans* and the workbook's own Experiment Name and Notes, from its
    About sheet, as the title and the notes. Like every starting value, each
    fills only a field the file leaves empty, and is written with the first
    save."""
    about = getattr(design, "worm_about", None)
    if about is None:
        return ABOUT_DEFAULTS
    fields = {"organism": WORM_ORGANISM}
    if about.name:
        fields["title"] = about.name
    if about.notes:
        fields["notes"] = about.notes
    return AboutDefaults(fields=fields)

#: The question asked when the config changed on disk since this window read
#: it, or has gone (pyLabKit's :mod:`labkit.description.disk_conflict`).
DISK_QUESTION = DiskQuestionLabels(
    title="The file changed on disk",
    text="{name} has changed on disk since this window read it.",
    informative=(
        "Another program or window wrote it: a catalogue that files the "
        "recording rewrites its description, for one.\n\n{differs}\n\n"
        "Reload it to see what it holds now: the edits in this window are lost "
        "and nothing is written. Or overwrite its about: section with what this "
        "window shows; the file's other sections are kept as they are now."),
    reload="Reload from disk",
    gone_title="The file is gone",
    gone_text="{name} is no longer on disk.",
    gone_informative=(
        "It was there when this window read it, and has since been moved, "
        "renamed or deleted.\n\nSaving writes it again, here, holding the "
        "about: section this window shows."),
    gone_button="Save it again",
)
#: How the file differs, in the sentences the question carries.
DIFF_WORDS = DiffWords()


# ---------------------------------------------------------------------------
# What the folder holds — read, never written
# ---------------------------------------------------------------------------

@dataclass
class FolderDesign:
    """The design of the data file a folder reads, for showing.

    *problem* says why there is none to show; it is ``""`` when *factors*
    were read. *chambers* is one row per Design-sheet chamber of a DLife
    workbook (``Chamber``, ``SampleSize`` and each factor), empty for a CSV.
    *unfinished* is True when the workbook's PrivateData says the lifespan is
    still running.
    """

    data_file: Path | None = None
    referenced: str = ""
    problem: str = ""
    factors: dict[str, list[str]] = field(default_factory=dict)
    chambers: list[dict] = field(default_factory=list)
    excluded: list = field(default_factory=list)
    unfinished: bool = False
    #: A DAM recording (ADR-0016): its folder, its design as read (``None``:
    #: no design file yet), its monitors, and whether the Design tab may
    #: edit it — never a design file it could not read, which a save would
    #: overwrite.
    dam_folder: Path | None = None
    dam_design: Any = None
    monitors: list = field(default_factory=list)
    dam_problem: str = ""
    dam_editable: bool = True
    #: A worm plate workbook (ADR-0018): its About sheet as read, whose name,
    #: notes and organism start the About form; ``None`` for any other data.
    #: Its *chambers* are plates, each with its starting count when the
    #: Design sheet gives one.
    worm_about: Any = None
    worm_counts: bool = False

    @property
    def declared(self) -> dict[str, list[str]] | None:
        """The factors and levels, or None when there is no design to check
        against."""
        return None if self.problem else dict(self.factors)


def _input_options(directory: Path, config: dict) -> dict:
    """How to read the folder's data file: its own ``input:`` over its
    Project's defaults, when it is a member. Only a CSV needs it."""
    defaults: dict = {}
    project_file = directory.parent / cfgmod.PROJECT_FILENAME
    if project_file.is_file():
        try:
            defaults = cfgmod.read_yaml(project_file).get("defaults") or {}
        except (OSError, ValueError):
            defaults = {}
    return cfgmod.input_options(cfgmod.merge_defaults(config, defaults))


def describe_folder(directory: str | Path, config: dict | None = None) -> FolderDesign:
    """What *directory*'s data file says about the design, read the way the
    classifier reads it (:func:`layout.data_location`) and never by
    constructing an Experiment. Nothing is written."""
    from .. import data_loader
    from ..domain import focus as focusmod
    from ..domain import layout

    directory = Path(directory)
    config = config if isinstance(config, dict) else {}
    out = FolderDesign()
    try:
        location = layout.data_location(directory, config=config)
    except Exception as err:  # noqa: BLE001 — said, never raised
        out.problem = f"The data file could not be found: {err}"
        return out
    if location.problem:
        out.problem = location.problem[:1].upper() + location.problem[1:] + "."
        return out
    if location.path is None:
        if location.candidates:
            names = ", ".join(p.name for p in location.candidates)
            out.problem = (f"{len(location.candidates)} data files ({names}): name "
                           f"the one this recording is with data_file: in "
                           f"{cfgmod.CONFIG_FILENAME}.")
        elif str(_input_options(directory, config).get("format")) == "dam":
            ## A DAM member (its own config, or its Project's Data) waits for
            ## its monitor files, not for a workbook.
            out.problem = ("No DAM monitor files (Monitor<N>.txt) in the data/ "
                           "folder yet: copy the recording's Monitor files "
                           "there, then the Design tab can assign the tubes.")
        elif str(_input_options(directory, config).get("format")) == "worm":
            out.problem = ("No worm plate workbook (.xlsx) in the data/ folder "
                           "yet: copy the experiment's workbook there.")
        else:
            out.problem = ("No DLife workbook (.xlsx) or CSV at the folder's root "
                           "or in its data/ folder.")
        return out
    out.data_file = location.path
    if location.external:
        out.referenced = location.describe()
    if dam.is_recording(location.path):
        return _describe_dam(out, location.path)
    if worm.is_workbook(location.path):
        return _describe_worm(out, location.path)
    try:
        design = focusmod.discover_design(location.path,
                                          _input_options(directory, config))
    except Exception as err:  # noqa: BLE001 — said, never raised
        out.problem = f"{location.path.name} could not be read: {err}"
        return out
    out.factors = {str(f): [str(level) for level in design.levels.get(f, ())]
                   for f in design.factors}
    if location.path.suffix.lower() == ".xlsx":
        try:
            frame, factors = data_loader.load_design(location.path)
            columns = ["Chamber", "SampleSize", *factors]
            out.chambers = [{c: row.get(c) for c in columns}
                            for row in frame.to_dict("records")]
        except Exception:  # noqa: BLE001 — the factors are shown without them
            out.chambers = []
        out.excluded = sorted(data_loader.load_chamber_flags(location.path), key=str)
        out.unfinished = data_loader.read_is_completed(location.path) is False
    return out


def _describe_worm(out: FolderDesign, path: Path) -> FolderDesign:
    """A worm plate workbook's design, from its Design sheet: one row per
    plate, and its About sheet, which starts the About form."""
    out.worm_about = worm.read_about(path)
    try:
        design = worm.read_design(path)
    except Exception as err:  # noqa: BLE001 — said, never raised
        out.problem = str(err) if isinstance(err, worm.WormError) else (
            f"{path.name} could not be read: {err}")
        return out
    from ..domain import focus as focusmod

    ## The factors and levels as every Focus reads them.
    found = focusmod.design_from_frame(design.frame, design.factor_names)
    out.factors = {str(f): [str(level) for level in found.levels.get(f, ())]
                   for f in found.factors}
    out.worm_counts = bool(design.count_column)
    out.chambers = [{"Chamber": row["Plate"], "SampleSize": row["Worms"],
                     **{f: row[f] for f in design.factor_names}}
                    for row in design.frame.to_dict("records")]
    return out


def _describe_dam(out: FolderDesign, folder: Path) -> FolderDesign:
    """A DAM recording's design, from its design file: none yet is a design
    to type; one that cannot be read is said, and left as it is."""
    out.dam_folder = folder
    out.monitors = list(dam.monitor_files(folder))
    if dam.design_path(folder) is None:
        out.problem = (f"No {dam.DESIGN_FILENAME} yet: type the design in the "
                       f"Design tab.")
        out.dam_problem = (f"No {dam.DESIGN_FILENAME} beside the monitor files yet. "
                           f"Add the factors and their levels, assign them to "
                           f"tubes, and save.")
        return out
    try:
        design = dam.read_design(folder)
    except dam.DamError as err:
        out.problem = str(err)
        out.dam_problem = (f"{err} Fix the file by hand, or delete it to type the "
                           f"design here; nothing here will overwrite it.")
        out.dam_editable = False
        return out
    out.dam_design = design
    out.factors = {name: list(levels) for name, levels in design.factors.items()}
    return out


def recording_folder(path: str | Path) -> Path:
    """The recording folder *path* names, whose root holds the config.

    A file names its folder. A folder its parent reads as ``data/`` — the
    workbook's folder, when the workbook is in ``data/`` — names the parent:
    the loader looks for ``survival_config.yaml`` at the recording's root,
    beside ``data/``, never inside it, so a config saved beside the workbook
    there would never be read. Decided by the loader's own search
    (:func:`layout.data_candidates`), so the editor climbs exactly when the
    parent would read this folder's files.

    ``os.path``, as everywhere in this window, never ``Path.is_file``: on
    Python 3.13 that raises ``PermissionError`` inside a folder that can be
    listed but not entered (:func:`config.is_experiment_dir` says the same).
    """
    from ..domain import layout

    path = Path(path).expanduser()
    if os.path.isfile(path):
        path = path.parent
    if not os.path.isdir(path):
        return path
    parent = path.parent
    try:
        base, found = layout.data_candidates(parent)
    except OSError:
        return path
    if found and parent != path and _same_file(base, path):
        return parent
    return path


def _cell(value: Any) -> str:
    if value is None:
        return ""
    try:
        if value != value:                  # NaN: a blank cell
            return ""
    except TypeError:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _number(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return None if number != number else number


def _fixed_item(text: str) -> QTableWidgetItem:
    item = QTableWidgetItem(text)
    item.setFlags(Qt.ItemFlag.ItemIsEnabled)
    return item


def _section_label(text: str) -> QLabel:
    label = QLabel(text)
    label.setStyleSheet("font-weight: 600;")
    label.setContentsMargins(0, 10, 0, 0)
    return label


def _same_file(a: Path, b: Path) -> bool:
    try:
        return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))
    except OSError:
        return False


# ---------------------------------------------------------------------------
# The About tab
# ---------------------------------------------------------------------------

def _check_about(section: dict, design: DescribedDesign) -> list[str]:
    """What is odd about *section*, in this package's words: checked against the
    workbook's factors and levels when its design could be read, else on its own."""
    declared = ({name: list(levels) for name, levels in design.factors.items()}
                if design.known else None)
    return cfgmod.check_about(section, declared)


class AboutForm(about_form_mod.AboutForm):
    """The ``about:`` section as a form (ADR-0014): pyLabKit's
    (:mod:`labkit.description.about_form`), laid out and worded as pySurv's.

    One form with a heading per section, the Start button and what it took
    above the fields, each factor's kind and each level's meaning in the form
    itself, and the checks below. Writes the section in the shared contract's
    order and keeps what it has no field for: ``run:``, any key it does not
    know, the other keys of a level's mapping, and a factor or level the
    workbook does not have. A section nobody touched is written back exactly
    as the file had it.
    """

    def __init__(self, parent: QWidget | None = None, *,
                 person: str | None = None):
        super().__init__(
            ABOUT_LABELS, parent, layout="sections", start_place="top",
            start_note_beside=True, start_category=Category.NEUTRAL,
            notes_place="inline", checks=_check_about, reader=cfgmod.read_yaml,
            defaults=ABOUT_DEFAULTS, sex_factor_by_name=True, person=person)
        self.intro_row.addWidget(HelpButton(HELP_TOPIC))

    @property
    def person(self) -> str | None:
        """Whom the window was opened for, a lab handle such as ``scott``, or
        ``None``: the Experimenter of a lifespan whose About names none."""
        return self.model.person

    def starting_values(self) -> dict[str, str]:
        """The text fields typed in for a file that leaves them empty, by the
        key each is saved under (:data:`ABOUT_DEFAULTS`, and the person's
        handle as the experimenter)."""
        return self.model.starting_values()


# ---------------------------------------------------------------------------
# The Design tab
# ---------------------------------------------------------------------------

class DesignView(QWidget):
    """The workbook's design, read-only: what the About's factor rows follow."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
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

        intro = QLabel(
            "Read from the data file; nothing here is written. The design is "
            "the workbook's Design sheet — its columns after StartTime are the "
            "factors — so it is changed there, in DLife, never in the config.")
        intro.setWordWrap(True)
        layout.addWidget(intro)
        self.data_file = QLabel("")
        self.data_file.setWordWrap(True)
        self.data_file.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.data_file)
        self.notice = QLabel("")
        self.notice.setWordWrap(True)
        self.notice.setStyleSheet("color: #d97706;")
        layout.addWidget(self.notice)

        layout.addWidget(_section_label("Factors and levels"))
        self.factors_table = QTableWidget(0, 2)
        self.factors_table.setHorizontalHeaderLabels(["Factor", "Levels"])
        layout.addWidget(self.factors_table)

        layout.addWidget(_section_label("Chambers"))
        self.chambers_table = QTableWidget(0, 0)
        layout.addWidget(self.chambers_table)
        self.excluded = QLabel("")
        self.excluded.setWordWrap(True)
        layout.addWidget(self.excluded)
        for table in (self.factors_table, self.chambers_table):
            table.verticalHeader().setVisible(False)
            table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
            table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
            table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        layout.addStretch(1)
        self.show_design(FolderDesign(problem="No folder open."))

    def show_design(self, design: FolderDesign) -> None:
        if design.data_file is not None:
            text = f"Data file: {design.data_file}"
            if design.referenced:
                text += f"\nRead where it lies ({design.referenced})."
            self.data_file.setText(text)
        else:
            self.data_file.setText("Data file: none")
        notices = [design.problem] if design.problem else []
        if design.unfinished:
            notices.append("The lifespan is still running (PrivateData IsCompleted "
                           "is 0): its survivors are censored at the last census "
                           "until it is complete.")
        self.notice.setText("\n".join(notices))
        self.notice.setVisible(bool(notices))

        self.factors_table.setRowCount(0)
        for name, levels in design.factors.items():
            r = self.factors_table.rowCount()
            self.factors_table.insertRow(r)
            self.factors_table.setItem(r, 0, _fixed_item(name))
            self.factors_table.setItem(r, 1, _fixed_item(", ".join(levels)))
        header = self.factors_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        fit_rows(self.factors_table)

        columns = list(design.chambers[0]) if design.chambers else []
        excluded = {_cell(c) for c in design.excluded}
        ## A worm plate workbook's rows are plates, with no ChamberFlags
        ## sheet to exclude any (ADR-0018).
        plates = design.worm_about is not None
        flags = 0 if plates else 1
        self.chambers_table.clear()
        self.chambers_table.setRowCount(0)
        self.chambers_table.setColumnCount(len(columns) + (flags if columns else 0))
        if columns:
            self.chambers_table.setHorizontalHeaderLabels(
                ["Plate", "Worms", *columns[2:]] if plates else
                ["Chamber", "Sample size", *columns[2:], "Excluded"])
        for row in design.chambers:
            r = self.chambers_table.rowCount()
            self.chambers_table.insertRow(r)
            for c, column in enumerate(columns):
                self.chambers_table.setItem(r, c, _fixed_item(_cell(row.get(column))))
            if plates:
                continue
            flagged = _cell(row.get("Chamber")) in excluded
            self.chambers_table.setItem(r, len(columns),
                                        _fixed_item("yes" if flagged else ""))
        self.chambers_table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.ResizeToContents)
        ## A worm workbook with no starting counts has no Worms to show.
        self.chambers_table.setColumnHidden(1, plates and not design.worm_counts)
        fit_rows(self.chambers_table)
        self.chambers_table.setVisible(bool(columns))
        if design.chambers and plates:
            total = sum(n for n in (_number(r.get("SampleSize"))
                                    for r in design.chambers) if n is not None)
            self.excluded.setText(
                f"{len(design.chambers)} plates, {_cell(total)} worms set up."
                if design.worm_counts else
                f"{len(design.chambers)} plates. The Design sheet gives no starting "
                f"counts, so each plate's N is the worms its censuses score.")
        elif design.chambers:
            total = sum(n for n in (_number(r.get("SampleSize"))
                                    for r in design.chambers) if n is not None)
            flagged = ", ".join(_cell(c) for c in design.excluded)
            self.excluded.setText(
                f"{len(design.chambers)} chambers, {_cell(total)} flies set up. "
                + (f"Excluded by the workbook's ChamberFlags sheet: {flagged}."
                   if flagged else "The workbook's ChamberFlags sheet excludes none."))
        elif design.data_file is not None and not design.problem:
            self.excluded.setText("A CSV cohort has no chambers.")
        else:
            self.excluded.setText("")


# ---------------------------------------------------------------------------
# The window
# ---------------------------------------------------------------------------

class ConfigEditorWindow(QMainWindow):
    """``pysurv-config``: one recording folder's About, and its design."""

    #: The config was written (its path).
    aboutSaved = pyqtSignal(str)

    def __init__(self, directory: str | Path | None = None,
                 parent: QWidget | None = None, *,
                 person: str | None = None) -> None:
        super().__init__(parent)
        #: Whom the window was opened for, a lab handle such as ``scott``, or
        #: ``None``. Fixed for as long as the window is open, whatever folder
        #: it opens next: it is in the title, and is the Experimenter of a
        #: lifespan whose About names none.
        self.person: str | None = person
        self.setWindowTitle(self._title())
        self.resize(980, 860)
        self._directory: Path | None = None
        #: The config's bytes as this window last read or wrote them,
        #: compared before every save.
        self._guard = FileGuard()
        #: A DAM recording's design file, compared the same way (ADR-0016).
        self._dam_guard = FileGuard()
        #: The file could not be read: nothing may be written over it.
        self._blocked = ""
        self.design = FolderDesign(problem="No folder open.")
        self._build_ui()
        install_f1(self, lambda: HELP_TOPIC)
        if directory:
            self.open_folder(directory)

    # -- UI ------------------------------------------------------------------

    def _title(self, folder: str | None = None) -> str:
        """The window's title: its name, the person it was opened for, and
        the folder open, as ``pySurv — About Editor · scott — R-1``."""
        name = titled(APP_TITLE, self.person)
        return f"{name} — {folder}" if folder is not None else name

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        outer = QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self._top_bar = TopBar("About Editor")
        self.open_button = ActionButton("Open folder…", Category.NEUTRAL,
                                        icon_name="open")
        self.open_button.setToolTip(
            "Open a recording folder: a DLife workbook or DAM monitor files at "
            "its root or in data/, or what its survival_config.yaml names with "
            "data_file:.")
        self.open_button.clicked.connect(self._choose_folder)
        self._top_bar.add_right(self.open_button)
        self.save_button = ActionButton("Save", Category.LOAD, icon_name="save",
                                        primary=True)
        self.save_button.setToolTip(
            "Write the about: section into survival_config.yaml, and nothing "
            "else. A folder with no config gets one holding about: alone.")
        self.save_button.clicked.connect(self.save)
        self._top_bar.add_right(self.save_button)
        self._top_bar.add_right(HelpButton(HELP_TOPIC))
        self._btn_theme = QToolButton()
        self._btn_theme.setIcon(theme_toggle_icon())
        self._btn_theme.setIconSize(QSize(18, 18))
        self._btn_theme.setAutoRaise(True)
        self._btn_theme.setToolTip("Toggle light / dark theme")
        self._btn_theme.clicked.connect(self._toggle_theme)
        self._top_bar.add_right(self._btn_theme)
        outer.addWidget(self._top_bar)

        status_row = QHBoxLayout()
        status_row.setContentsMargins(16, 6, 16, 6)
        self.path_label = QLabel("No folder open.")
        self.path_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        ## A share's paths are long: the label never widens the window, and
        ## its tooltip holds the whole of it.
        self.path_label.setSizePolicy(QSizePolicy.Policy.Ignored,
                                      QSizePolicy.Policy.Preferred)
        self.dirty_label = QLabel("")
        self.dirty_label.setStyleSheet("color: #d97706;")
        status_row.addWidget(self.path_label, 1)
        status_row.addWidget(self.dirty_label)
        outer.addLayout(status_row)
        #: Said when data/ holds a config of its own, which nothing reads.
        self.notice_label = QLabel("")
        self.notice_label.setWordWrap(True)
        self.notice_label.setStyleSheet("color: #d97706;")
        self.notice_label.setContentsMargins(16, 0, 16, 6)
        self.notice_label.setVisible(False)
        outer.addWidget(self.notice_label)

        self.tabs = QTabWidget()
        self.about_form = AboutForm(person=self.person)
        self.about_form.changed.connect(self._on_form_changed)
        self.design_view = DesignView()
        self.design_view.data_file.setSizePolicy(QSizePolicy.Policy.Ignored,
                                                 QSizePolicy.Policy.Preferred)
        ## A DAM recording's design is typed here; a workbook's is shown.
        self.dam_editor = DamDesignEditor()
        self.dam_editor.changed.connect(self._on_dam_design_changed)
        self.design_stack = QStackedWidget()
        self.design_stack.addWidget(self.design_view)
        self.design_stack.addWidget(self.dam_editor)
        self.tabs.addTab(self.about_form, "About")
        self.tabs.addTab(self.design_stack, "Design")
        outer.addWidget(self.tabs, 1)
        self.save_button.setEnabled(False)
        self.about_form.setEnabled(False)

    def _toggle_theme(self) -> None:
        ## Applied at once, and remembered for the next launch: this window
        ## owns no tile strip whose colours would need a restart.
        toggle_theme(button=self._btn_theme)

    def _on_form_changed(self) -> None:
        self.about_form.refresh_checks()
        self._refresh_dirty()

    def _on_dam_design_changed(self) -> None:
        """The About's factor rows follow the design typed, keeping what was
        typed for them."""
        self.about_form.set_design(self.dam_editor.declared())
        self._refresh_dirty()

    def _dam_dirty(self) -> bool:
        return self.design.dam_folder is not None and not self.dam_editor.is_untouched()

    def _refresh_dirty(self) -> None:
        self.dirty_label.setText("●  unsaved changes" if self.is_dirty() else "")

    def is_dirty(self) -> bool:
        return self._directory is not None and (
            not self.about_form.is_untouched() or self._dam_dirty())

    def _status(self, text: str) -> None:
        self.statusBar().showMessage(text, 15000)

    # -- open ----------------------------------------------------------------

    @property
    def directory(self) -> Path | None:
        return self._directory

    @property
    def config_path(self) -> Path | None:
        return cfgmod.config_path(self._directory) if self._directory else None

    def _choose_folder(self) -> None:
        if self.is_dirty() and not self._confirm_discard():
            return
        start = str(self._directory.parent) if self._directory else os.getcwd()
        chosen = QFileDialog.getExistingDirectory(self, "Open a recording folder", start)
        if chosen:
            self.open_folder(chosen)

    @busy
    def open_folder(self, directory: str | Path) -> bool:
        """Show *directory* — or the folder of a file inside it, such as its
        config or its workbook. True when it could be read; a config that
        cannot be read is said, and nothing may be saved over it."""
        path = recording_folder(directory)
        if not os.path.isdir(path):
            self._status(f"{path} is not a folder.")
            QMessageBox.warning(self, APP_TITLE, f"{path} is not a folder.")
            return False
        self._directory = path.resolve()
        self.setWindowTitle(self._title(self._directory.name))
        self.about_form.set_location(self.config_path)
        self._guard.read(self.config_path)
        self._blocked = ""
        config: dict = {}
        try:
            config = cfgmod.load_config(self._directory)
        except (OSError, ValueError) as err:
            self._blocked = str(err)
        self.design = describe_folder(self._directory, config)
        self.design_view.show_design(self.design)
        self._show_dam_design()
        ## A worm plate workbook starts as a worm's lifespan, named and noted
        ## as its About sheet has it (ADR-0018).
        self.about_form.model.defaults = about_defaults_for(self.design)
        self.about_form.load(config, self.design.declared)
        has_config = os.path.isfile(self.config_path)
        self.path_label.setToolTip(str(self.config_path))
        if self._blocked:
            self.path_label.setText(
                f"{self.config_path} cannot be read, so nothing will be saved "
                f"over it: {self._blocked}")
        else:
            self.path_label.setText(
                str(self.config_path) if has_config
                else f"{self._directory} — no {cfgmod.CONFIG_FILENAME} yet; "
                     f"Save writes one holding about: alone.")
        self._note_config_in_data(has_config)
        self.about_form.setEnabled(not self._blocked)
        self.save_button.setEnabled(not self._blocked)
        self._refresh_dirty()
        return not self._blocked

    def _note_config_in_data(self, has_config: bool) -> None:
        """Say so when ``data/`` holds a ``survival_config.yaml``: nothing
        reads a config there. With none at the root yet, its About is shown
        as an edit, so Save puts it where it belongs. The copy in ``data/``
        is never changed or removed here."""
        stray = self._directory / "data" / cfgmod.CONFIG_FILENAME
        self.notice_label.setVisible(False)
        if not os.path.isfile(stray):
            return
        where = f"data/{cfgmod.CONFIG_FILENAME}"
        text = (f"{where} is beside the workbook, where nothing reads a config: "
                f"this recording's config belongs at its root, "
                f"{self.config_path}.")
        if not has_config and not self._blocked:
            try:
                section = cfgmod.read_yaml(stray).get(about_mod.ABOUT_KEY)
            except (OSError, ValueError):
                section = None
            if isinstance(section, Mapping) and section:
                self.about_form.fill_from(section)
                text += (f" Its About is shown here: Save writes it to the root. "
                         f"Then delete {where}.")
        else:
            text += f" The About shown is the root's. Delete {where} once checked."
        self.notice_label.setText(text)
        self.notice_label.setVisible(True)

    # -- a DAM recording's design --------------------------------------------

    def _show_dam_design(self) -> None:
        """The Design tab: the DAM editor for a DAM recording, the workbook's
        design otherwise."""
        folder = self.design.dam_folder
        if folder is None:
            self.design_stack.setCurrentWidget(self.design_view)
            self.dam_editor.load(None, None, [])
            return
        self.design_stack.setCurrentWidget(self.dam_editor)
        self.dam_editor.load(folder, self.design.dam_design, self.design.monitors,
                             self.design.dam_problem,
                             editable=self.design.dam_editable and not self._blocked)
        self._dam_guard.read(folder / dam.DESIGN_FILENAME)

    def _save_dam_design(self) -> bool:
        """Write the design typed as ``dam_design.csv``. True when written."""
        folder = self.design.dam_folder
        problems = self.dam_editor.problems()
        if problems:
            QMessageBox.warning(self, APP_TITLE,
                                f"{dam.DESIGN_FILENAME} was not written:\n\n"
                                + "\n".join(problems[:8]))
            self._status("Not saved: the design has something to fix.")
            return False
        state, _now = self._dam_guard.check()
        if state != "same":
            resp = QMessageBox.question(
                self, APP_TITLE,
                f"{dam.DESIGN_FILENAME} has changed on disk since this window read "
                f"it. Overwrite it with the design shown here?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel)
            if resp != QMessageBox.StandardButton.Yes:
                self._status("Not saved.")
                return False
        try:
            path = dam.write_design(folder, self.dam_editor.design())
        except (OSError, dam.DamError) as err:
            QMessageBox.warning(self, APP_TITLE,
                                f"{dam.DESIGN_FILENAME} was not written:\n{err}")
            return False
        self._dam_guard.read(path)
        self.dam_editor.note_saved()
        self.design.dam_design = self.dam_editor.design()
        self.design.factors = self.dam_editor.declared()
        self.design.problem = ""
        return True

    # -- changed on disk -----------------------------------------------------

    def changed_on_disk(self) -> bool:
        """The config is not what this window last read or wrote."""
        return self._guard.changed()

    def _ask_changed_on_disk(self, now: Any) -> str:
        """Ask what to do about the config having changed on disk, or gone
        (*now* is ``None``): ``"reload"``, ``"overwrite"`` or ``"cancel"``,
        the default for Enter and Esc."""
        return disk_conflict.ask_changed_on_disk(
            self, DISK_QUESTION, name=cfgmod.CONFIG_FILENAME,
            differs=self._guard.what_differs(now, DIFF_WORDS), gone=now is None)

    # -- save ----------------------------------------------------------------

    def save(self) -> bool:
        """Write the About. True when the file now holds it."""
        if self._directory is None or self._blocked:
            return False
        design_saved = False
        if self._dam_dirty():
            if not self._save_dam_design():
                return False
            design_saved = True
        state, now = self._guard.check()
        if state != "same":
            choice = self._ask_changed_on_disk(now)
            if choice == "reload":
                self.open_folder(self._directory)
                self._status("Reloaded from disk; nothing was written."
                             if not design_saved else
                             f"Saved {dam.DESIGN_FILENAME}; the config was reloaded "
                             f"from disk.")
                return design_saved
            if choice != "overwrite":
                self._status("Not saved." if not design_saved else
                             f"Saved {dam.DESIGN_FILENAME}; the About was not saved.")
                return design_saved
        elif self.about_form.is_untouched():
            if design_saved:
                self._status(f"Saved {dam.DESIGN_FILENAME} beside the monitor files.")
                self._refresh_dirty()
                return True
            self._status("Nothing has changed; nothing was written.")
            return False
        try:
            written = cfgmod.write_about(self._directory, self.about_form.dump())
        except (OSError, ValueError) as err:
            QMessageBox.warning(self, APP_TITLE,
                                f"{cfgmod.CONFIG_FILENAME} was not written:\n{err}")
            return False
        self._guard.note_written()
        config = cfgmod.load_config(self._directory) if written else {}
        self.about_form.note_saved(config)
        self.path_label.setText(str(self.config_path) if written else
                                f"{self._directory} — no {cfgmod.CONFIG_FILENAME}.")
        self._refresh_dirty()
        warnings = cfgmod.check_about(config.get(about_mod.ABOUT_KEY),
                                      self.design.declared)
        if written is None:
            self._status("The About is blank, so no config was written.")
            return False
        self._status(f"Saved about: in {written}"
                     + (f" — {len(warnings)} thing(s) to check below the form."
                        if warnings else "."))
        self.aboutSaved.emit(str(written))
        return True

    # -- close ---------------------------------------------------------------

    def _confirm_discard(self) -> bool:
        """True when unsaved edits may be dropped (after saving them, if the
        person chooses that)."""
        what = "The design" if self._dam_dirty() and self.about_form.is_untouched() \
            else "The About"
        resp = QMessageBox.question(
            self, APP_TITLE, f"{what} has unsaved changes. Save them?",
            QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Save)
        if resp == QMessageBox.StandardButton.Save:
            return self.save()
        return resp == QMessageBox.StandardButton.Discard

    def closeEvent(self, event):  # noqa: N802 — Qt API
        if self.is_dirty() and not self._confirm_discard():
            event.ignore()
            return
        event.accept()


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

USAGE = """usage: pysurv-config [FOLDER] [--person HANDLE]

Describe one lifespan recording: open FOLDER (a DLife workbook or DAM monitor
files at its root or in data/, or what its survival_config.yaml names with
data_file:) and edit the about: section of its survival_config.yaml. Saving
writes about: and nothing else in the config; a folder with no config gets one
holding about: alone. For DAM monitor files the Design tab types the design,
and saving writes it as dam_design.csv beside them.

--person HANDLE (or --person=HANDLE, before or after FOLDER; without it, the
environment variable LABHUB_PERSON) opens the window for that person, as the
Lab Hub does: the title names them, and a recording whose about: names no
experimenter starts with HANDLE as its experimenter."""


def main(argv: list[str] | None = None) -> int:
    """``pysurv-config [folder | workbook] [--person HANDLE]``. The person is
    ``--person HANDLE`` or ``--person=HANDLE``, before or after the path, else
    ``LABHUB_PERSON`` (:func:`labkit.handover.take_person`); with
    neither, the window is opened for nobody, as it always was."""
    args = list(sys.argv[1:] if argv is None else argv)
    person, args = take_person(args)
    if args and args[0] in ("-h", "--help"):
        print(USAGE)
        return 0
    app = QApplication.instance() or QApplication(sys.argv[:1] + args)
    configure_identity(app)
    apply_saved_theme(app)
    window = ConfigEditorWindow(args[0] if args else None, person=person)
    window.show()
    return run_event_loop(app)


if __name__ == "__main__":
    raise SystemExit(main())
