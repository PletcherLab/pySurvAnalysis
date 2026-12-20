"""The Batch Run preflight.

Recursive discovery means the folder you picked no longer tells you what will
run: Projects can sit at any depth, and a Batch Run rewrites analysis in every
one of them. This dialog is the one surface that states the target list, and
the last point at which it can be changed.

It shows, per Project, its relative-path key, how many Member Experiments the
run can actually use, every **Blocked Member** with its reason and the action
that clears it — scaffolding a missing ``survival_config.yaml``, or naming which
of several data files is the experiment — and every **Blocked Focus**: a Focus
naming levels its data file no longer has (fixable here when each has a close
match), or one whose cells the active Exclusion Group empties.

It also checks the script each Project will run, as the run will find it: the
Project Script (the designated one, or the Project's own ``batch``), its
steps, and the Experiment Script each ``run_in_experiments`` step names, in
every member it runs in. A Project whose script cannot start starts unchecked,
like one with nothing usable: it could only fail.

Nothing here is a gate. A Project with blocked members still runs its healthy
ones, and the run is never refused — a stale folder must not stop ten Projects
at 2am. It is shown even when nothing is wrong, because with recursive
discovery the target list is the one thing no other surface states.
"""

from __future__ import annotations

from pathlib import Path
from typing import NamedTuple

from labkit.ui.icons import icon
from labkit.ui.theme import Category, resolved_mode
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QBrush, QColor
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QMessageBox,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
)

from ..domain import Project, ProjectError, config as cfgmod, layout as layout_mod
from ..domain.batch import Batch, discover, resolve_designated_script
from .. import ui  # noqa: F401 - pySurv's choices for the UI kit
from ..ui.busy import busy
from ..help.window import HelpButton, install_f1, with_help

#: Roles on a tree row: which Project key, which member directory, and (for a
#: Blocked Focus row) which Focus.
_KEY_ROLE = Qt.ItemDataRole.UserRole
_DIR_ROLE = Qt.ItemDataRole.UserRole + 1
_FOCUS_ROLE = Qt.ItemDataRole.UserRole + 2
#: Set on a row naming a problem with the script a Project will run.
_SCRIPT_ROLE = Qt.ItemDataRole.UserRole + 3

# Keys are relative paths in a recursive Batch. Keep the first column bounded
# so a deeply-nested Project cannot force the Batch surfaces wider than their
# panels; Qt paints the hidden tail with an ellipsis.
PROJECT_COLUMN_MAX_WIDTH = 280


def blocked_color() -> QColor:
    """Red that stays legible on both themes — the light theme's red is
    unreadable on the dark surface and vice versa."""
    return QColor("#f87171") if resolved_mode() == "dark" else QColor("#b91c1c")


class BatchPreflightDialog(QDialog):
    """Confirm (and repair) what a Batch Run is about to do.

    ``exec()`` returning ``Accepted`` means run; :attr:`selected_keys` then
    carries the confirmed target list.
    """

    def __init__(self, parent, root, *, checked=None, log=None,
                 script=None) -> None:
        super().__init__(parent)
        self._root = Path(root)
        self._log = log or (lambda _text: None)
        #: The script the run is asked for (the Hub's picker); ``None`` for
        #: the Batch's designation, or each Project's own ``batch`` script.
        self._script = script
        #: ``{key: [ScriptProblem, …]}``, from the last build.
        self._script_problems: dict[str, list[ScriptProblem]] = {}
        self._preferred = None if checked is None else {str(k) for k in checked}
        self._projects: list = []
        self._skipped: list = []
        self._truncated = False
        self._loading = False
        #: Keys the USER unchecked. A Project with nothing usable starts
        #: unchecked on its own, so "do not touch what I unchecked" has to
        #: mean the user's own act — otherwise repairing a Project here would
        #: not put it back in the run.
        self._user_unchecked: set[str] = set()
        #: Keys the user checked by hand — a Project nothing can run in still
        #: joins the run if they insist.
        self._user_checked: set[str] = set()
        self._seeded = False

        self.setWindowTitle("Batch Run — review")
        self.setMinimumSize(760, 520)

        outer = QVBoxLayout(self)
        outer.setSpacing(10)

        self._heading = QLabel("")
        self._heading.setWordWrap(True)
        self._heading.setStyleSheet("font-weight: 600;")
        outer.addWidget(with_help(self._heading, "batch-panel"))
        install_f1(self, lambda: "preflight")

        self._tree = QTreeWidget()
        self._tree.setColumnCount(3)
        self._tree.setHeaderLabels(["Project", "Members", "Status"])
        self._tree.setTextElideMode(Qt.TextElideMode.ElideRight)
        self._tree.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._tree.setRootIsDecorated(True)
        self._tree.setUniformRowHeights(True)
        self._tree.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection)
        header = self._tree.header()
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        self._tree.setColumnWidth(0, PROJECT_COLUMN_MAX_WIDTH)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self._tree.itemSelectionChanged.connect(self._sync_fix_button)
        self._tree.itemChanged.connect(self._on_item_changed)
        outer.addWidget(self._tree, 1)

        actions = QHBoxLayout()
        self._btn_fix = QPushButton("Fix selected…")
        self._btn_fix.setIcon(icon("config", category=Category.TOOLS))
        self._btn_fix.setToolTip(
            "Repair the selected member: scaffold its config from the "
            "Project's defaults, or name which data file is the experiment.")
        self._btn_fix.clicked.connect(self._fix_selected)
        self._btn_fix.setEnabled(False)
        actions.addWidget(self._btn_fix)
        self._btn_fix_all = QPushButton("Scaffold every missing config")
        self._btn_fix_all.setToolTip(
            "Write a minimal survival_config.yaml, from each Project's own "
            "defaults, into every member that holds data but has no config. "
            "Ambiguous members are left alone and reported.")
        self._btn_fix_all.clicked.connect(self._fix_all)
        actions.addWidget(self._btn_fix_all)
        btn_rescan = QPushButton("Rescan")
        btn_rescan.setToolTip("Walk the batch folder again — for changes made "
                              "outside the app.")
        btn_rescan.clicked.connect(self.reload)
        actions.addWidget(btn_rescan)
        actions.addStretch(1)
        actions.addWidget(HelpButton("preflight"), 0, Qt.AlignmentFlag.AlignVCenter)
        outer.addLayout(actions)

        self._note = QLabel("")
        self._note.setWordWrap(True)
        self._note.setStyleSheet("color: palette(mid); font-style: italic;")
        outer.addWidget(self._note)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Cancel)
        self._run_btn = buttons.addButton("Run batch",
                                          QDialogButtonBox.ButtonRole.AcceptRole)
        self._run_btn.setIcon(icon("play", category=Category.ANALYZE))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        outer.addWidget(buttons)

        self.reload()

    # ── state the caller reads ─────────────────────────────────────────────

    @property
    def selected_keys(self) -> list[str]:
        """The confirmed target list, in run order."""
        keys = []
        for i in range(self._tree.topLevelItemCount()):
            item = self._tree.topLevelItem(i)
            if item.checkState(0) == Qt.CheckState.Checked:
                keys.append(str(item.data(0, _KEY_ROLE)))
        return keys

    # ── building ───────────────────────────────────────────────────────────

    @busy
    def reload(self) -> None:
        """Walk the batch folder and rebuild the tree.

        Check state is re-derived from what the user actually said plus what
        each Project can do *now* — never from the previous check column.
        Scaffolding a config is what MAKES a Project runnable, so re-deriving
        "unchecked" from the pre-repair state would exclude the very Project
        the user had just fixed.
        """
        found = discover(self._root)
        self._projects = found["projects"]
        self._skipped = found["skipped"]
        self._truncated = bool(found["truncated"])
        ## As the run reads them: batch.yaml's designation and central
        ## scripts, again on every build (Rescan re-reads the file).
        batch = Batch(self._root)
        wanted = self._script or batch.designated_script
        central = [] if batch.config_error else batch.project_scripts()

        self._loading = True
        self._tree.clear()
        self._blocked_focuses = {}
        self._script_problems = {}
        for entry in self._projects:
            stuck = entry.blocked_focuses()
            self._blocked_focuses[entry.key] = stuck
            problems = script_problems(entry.directory, wanted, central)
            self._script_problems[entry.key] = problems
            status = []
            if entry.blocked:
                status.append(f"{len(entry.blocked)} blocked")
            if stuck:
                status.append(f"{len(stuck)} focus(es) blocked")
            if any(p.stops for p in problems):
                status.append("script will not start")
            elif problems:
                status.append(f"script: {len(problems)} problem(s)")
            item = QTreeWidgetItem([entry.key, f"{len(entry.usable)}/"
                                               f"{len(entry.members)}",
                                    ", ".join(status) or "ok"])
            item.setData(0, _KEY_ROLE, entry.key)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(0, Qt.CheckState.Checked
                               if self._wanted(entry) else Qt.CheckState.Unchecked)
            item.setToolTip(0, str(entry.directory))
            if entry.blocked or stuck or problems:
                brush = QBrush(blocked_color())
                for column in range(3):
                    item.setForeground(column, brush)
            for member in entry.blocked:
                child = QTreeWidgetItem([member.name, "", member.status])
                child.setData(0, _KEY_ROLE, entry.key)
                child.setData(0, _DIR_ROLE, str(member.directory))
                child.setToolTip(0, member.detail or member.status)
                child.setToolTip(2, member.detail or member.status)
                child.setForeground(2, QBrush(blocked_color()))
                item.addChild(child)
            for member_name, focus_name, reasons in stuck:
                child = QTreeWidgetItem([f"{member_name} · {focus_name}", "",
                                         "focus blocked"])
                child.setData(0, _KEY_ROLE, entry.key)
                child.setData(0, _DIR_ROLE, str(entry.directory / member_name))
                child.setData(0, _FOCUS_ROLE, focus_name)
                detail = "\n".join(reasons)
                child.setToolTip(0, detail)
                child.setToolTip(2, detail)
                child.setForeground(2, QBrush(blocked_color()))
                item.addChild(child)
            for problem in problems:
                child = QTreeWidgetItem([problem.where, "", problem.status])
                child.setData(0, _KEY_ROLE, entry.key)
                child.setData(0, _SCRIPT_ROLE, True)
                child.setToolTip(0, problem.text)
                child.setToolTip(2, problem.text)
                child.setForeground(2, QBrush(blocked_color()))
                item.addChild(child)
            self._tree.addTopLevelItem(item)
            if entry.blocked or stuck or problems:
                item.setExpanded(True)
        self._loading = False
        self._seeded = True
        self._refresh_heading()
        self._sync_fix_button()

    def _wanted(self, entry) -> bool:
        """Whether *entry* is checked.

        What the user said wins, on every rebuild; otherwise a Project starts
        checked exactly when it can run — one with nothing usable can only
        produce a failure, and one repaired here joins the run.

        The Batch table's column (*checked*) is read on the first build only,
        and turned into what the user said there: the table checks a runnable
        Project unless someone unchecks it, so a runnable row arriving
        unchecked (or an unrunnable one arriving checked) is the user's own
        act. Recording it as one is what keeps it after a Fix or a Rescan —
        when this was a first-build special case, the second build fell back
        to "runnable" and re-checked the Projects the user had unchecked.
        """
        if not self._seeded and self._preferred is not None:
            in_table = entry.key in self._preferred
            if in_table != entry.runnable:
                (self._user_checked if in_table
                 else self._user_unchecked).add(entry.key)
        if entry.key in self._user_unchecked:
            return False
        if entry.key in self._user_checked:
            return True
        ## A script that cannot start can only fail, like a Project with
        ## nothing usable.
        return entry.runnable and not any(
            p.stops for p in self._script_problems.get(entry.key, ()))

    @property
    def user_choices(self) -> dict[str, bool]:
        """``{key: checked}`` for every Project whose box the user decided —
        here or, before this dialog opened, in the Batch table."""
        choices = {key: True for key in self._user_checked}
        choices.update({key: False for key in self._user_unchecked})
        return choices

    def _on_item_changed(self, item, column) -> None:
        if self._loading or column != 0 or item.parent() is not None:
            return
        key = str(item.data(0, _KEY_ROLE))
        if item.checkState(0) == Qt.CheckState.Checked:
            self._user_checked.add(key)
            self._user_unchecked.discard(key)
        else:
            self._user_unchecked.add(key)
            self._user_checked.discard(key)
        self._refresh_heading()

    def _refresh_heading(self) -> None:
        chosen = len(self.selected_keys)
        blocked = sum(len(p.blocked) for p in self._projects)
        stuck = sum(len(v) for v in getattr(self, "_blocked_focuses", {}).values())
        scripts = sum(1 for v in self._script_problems.values() if v)
        self._heading.setText(
            f"{self._root} — {len(self._projects)} project(s) found, "
            f"{chosen} checked to run"
            + (f", {blocked} blocked member(s)" if blocked else "")
            + (f", {stuck} blocked focus(es)" if stuck else "")
            + (f", {scripts} with a script problem" if scripts else ""))
        notes = []
        if self._skipped:
            notes.append(f"{len(self._skipped)} directory(ies) skipped — see "
                         "the Output log after the run.")
        if self._truncated:
            notes.append("The scan stopped early: this folder is larger than "
                         "a batch should be. Choose one closer to the projects.")
        if not self._projects:
            notes.append("Nothing to run. A Project is a folder with a "
                         "project.yaml and at least one member experiment.")
        self._note.setText(" ".join(notes))
        self._run_btn.setEnabled(bool(chosen))

    # ── repairs ────────────────────────────────────────────────────────────

    def _selected_member(self):
        """``(project_key, MemberLayout)`` for the selected member row."""
        items = self._tree.selectedItems()
        if not items:
            return None, None
        item = items[0]
        directory = item.data(0, _DIR_ROLE)
        if not directory or item.data(0, _FOCUS_ROLE):
            return None, None
        ## Re-read with the Project's own walk: a duplicate is a fact about
        ## two members, which classifying one folder alone cannot see.
        directory = Path(directory)
        found = next((m for m in layout_mod.members_in(directory.parent)
                      if m.name == directory.name), None)
        return (str(item.data(0, _KEY_ROLE)),
                found or layout_mod.classify(directory))

    def _selected_focus(self):
        """``(project_key, member directory, focus name)`` for a selected
        Blocked Focus row."""
        items = self._tree.selectedItems()
        if not items or not items[0].data(0, _FOCUS_ROLE):
            return None
        item = items[0]
        return (str(item.data(0, _KEY_ROLE)), Path(item.data(0, _DIR_ROLE)),
                str(item.data(0, _FOCUS_ROLE)))

    def _focus_repair(self, key: str, directory: Path, focus_name: str):
        """The repaired Focus a stale row would get, or ``None``."""
        from ..domain import focus as focusmod
        from ..domain.experiment import SurvivalExperiment

        try:
            project = Project(self._root / key if key else self._root)
            exp = SurvivalExperiment(directory, defaults=project.defaults,
                                     project=project)
            focus = exp.focus(focus_name)
            return exp, focusmod.repair_stale(focus, exp.design())
        except Exception:  # noqa: BLE001 - no repair is the honest answer
            return None, None

    def _sync_fix_button(self) -> None:
        items = self._tree.selectedItems()
        if items and items[0].data(0, _SCRIPT_ROLE):
            self._btn_fix.setEnabled(False)
            self._btn_fix.setToolTip(
                "A script is fixed in the Script Editor: open the Project, "
                "then Edit scripts… on its Scripts card.")
            return
        picked = self._selected_focus()
        if picked is not None:
            _exp, repaired = self._focus_repair(*picked)
            self._btn_fix.setEnabled(repaired is not None)
            self._btn_fix.setToolTip(
                "Rename the Focus's stale levels to their close matches in the "
                "data file." if repaired is not None else
                f"{picked[2]}: no one-click fix — edit the Focus, or change the "
                "Exclusion Group that empties its cells.")
            return
        _key, member = self._selected_member()
        self._btn_fix.setEnabled(member is not None and member.fix is not None)
        if member is not None and member.fix is None and member.blocked:
            self._btn_fix.setToolTip(
                f"{member.name}: {member.detail or member.status} — no "
                "one-click fix for this one.")

    def _fix_selected(self) -> None:
        picked = self._selected_focus()
        if picked is not None:
            exp, repaired = self._focus_repair(*picked)
            if exp is None or repaired is None:
                return
            resp = QMessageBox.question(
                self, "Repair Focus",
                f"Rewrite Focus {picked[2]!r} in {picked[1].name} as:\n\n"
                f"{repaired.describe()}\n\nIts saved results will then be "
                f"out of date until it is re-run.")
            if resp == QMessageBox.StandardButton.Yes:
                try:
                    exp.repair_focus(picked[2])
                except (RuntimeError, ValueError, OSError) as exc:
                    ## A config that cannot be read refuses every write.
                    self._log(f"[preflight] {picked[1].name}: {exc}")
                    QMessageBox.warning(self, "Repair Focus", str(exc))
                else:
                    self._log(f"[preflight] {picked[1].name}: Focus {picked[2]!r} "
                              f"repaired — {repaired.describe()}")
            self.reload()
            return
        key, member = self._selected_member()
        if member is None or member.fix is None:
            return
        if member.fix == "config":
            self._scaffold_config(key, member)
        elif member.fix == "data_file":
            self._name_data_file(member)
        self.reload()

    def _fix_all(self) -> None:
        """Scaffold every missing config across the whole Batch.

        Only the unambiguous repair is offered in bulk: naming which of
        several data files is the experiment is a question only the
        experimenter can answer, one member at a time.
        """
        done = 0
        for entry in self._projects:
            for member in entry.blocked:
                if member.fix == "config" and self._scaffold_config(entry.key, member):
                    done += 1
        if not done:
            QMessageBox.information(
                self, "Nothing to scaffold",
                "No member is blocked on a missing config. Ambiguous members "
                "are left alone — name their data file one at a time.")
        self.reload()

    def _scaffold_config(self, key: str, member) -> bool:
        """Write a minimal config into *member* from its Project's defaults.

        The Project's own scaffolding path, not a second one: a config written
        any other way would not inherit the Project Defaults, and a member
        that restates a default freezes it.
        """
        try:
            project = Project(self._root / key if key else self._root)
            project.add_member(member.name)
        except (ProjectError, OSError, ValueError) as exc:
            self._log(f"[preflight] {key}/{member.name}: {exc}")
            QMessageBox.warning(self, "Could not scaffold a config", str(exc))
            return False
        self._log(f"[preflight] scaffolded {cfgmod.CONFIG_FILENAME} in "
                  f"{key}/{member.name} from the project defaults.")
        return True

    def _name_data_file(self, member) -> None:
        """Write ``data_file:`` into an ambiguous member's config.

        The loader refuses to guess between several candidates, so this is the
        answer written down where the next run will read it — not a pick made
        silently on the user's behalf.
        """
        if not member.candidates:
            return
        choice, ok = QInputDialog.getItem(
            self, f"Which file is {member.name}?",
            "The experiment's data file:", list(member.candidates), 0, False)
        if not ok or not choice:
            return
        ## Never written over a config that does not parse — the write would
        ## replace the user's file with this one key.
        try:
            config = cfgmod.load_config(member.directory)
        except ValueError as exc:
            self._log(f"[preflight] {member.name}: {exc}")
            QMessageBox.warning(self, "Could not name the data file", str(exc))
            return
        ## Relative to the member folder (data/a.csv), not the bare name the
        ## choice was offered under — that named a file at the root.
        value = layout_mod.data_file_value(member.directory, choice)
        config["data_file"] = value
        cfgmod.save_config(member.directory, config)
        self._log(f"[preflight] {member.name}: data_file: {value}")

    def focus_member(self, key: str) -> None:
        """Select and reveal the Project *key* — the entry point used by the
        Batch table's 'Fix blocked members…'."""
        for i in range(self._tree.topLevelItemCount()):
            item = self._tree.topLevelItem(i)
            if str(item.data(0, _KEY_ROLE)) == key:
                item.setExpanded(True)
                child = item.child(0) if item.childCount() else item
                self._tree.setCurrentItem(child)
                self._tree.scrollToItem(child)
                return


class ScriptProblem(NamedTuple):
    """One thing wrong with the script a Project will run."""

    #: Where: the script, or ``member · Experiment Script``.
    where: str
    #: A word or two for the Status column.
    status: str
    #: The whole sentence, shown on hover.
    text: str
    #: Whether it stops the Project's run (the script refuses to start),
    #: rather than costing one member.
    stops: bool


def script_problems(directory, wanted: str | None,
                    central: list[dict]) -> list[ScriptProblem]:
    """What is wrong with the script the Project at *directory* will run.

    *wanted* is the script asked for (``None``: the Project's own ``batch``
    script) and *central* the Batch's ``project_scripts:``. The run's own
    resolvers and checks, in the run's order, so what is shown is what the
    run will meet: a script found nowhere, a step the check refuses, and, for
    each ``run_in_experiments`` step, each member it runs in that has no
    Experiment Script of that name or one the check refuses. Never raises: a
    check that fails is itself a row.
    """
    from ..script_editor import project_actions

    try:
        project = Project(directory)
    except Exception as exc:  # noqa: BLE001 - the run would skip it the same way
        return [ScriptProblem(cfgmod.PROJECT_FILENAME, "cannot be read",
                              str(exc), True)]
    try:
        try:
            steps, _source, _note = resolve_designated_script(wanted, central, project)
        except ValueError as exc:
            ## Two scripts of the name where it resolves: the run skips the
            ## Project rather than guess which one was meant.
            return [ScriptProblem("script", "two of one name", str(exc), True)]
        if steps is None:
            text = (f"No Project Script named {wanted!r} in this Project, in "
                    f"{cfgmod.BATCH_FILENAME} or among the built-ins."
                    if wanted else
                    "This Project has no Project Script to run: write one in "
                    "the Script Editor (the default is named "
                    f"{project_actions.DEFAULT_PROJECT_SCRIPT_NAME!r}).")
            return [ScriptProblem("script", "not found", text, True)]
        name = wanted or _own_script_name(project)
        refused = project_actions.validate_project_steps(steps)
        if refused:
            return [ScriptProblem(f"script {name!r}", "will not start",
                                  f"{name}: {text}", True) for text in refused]
        problems: list[ScriptProblem] = []
        for step in steps:
            if isinstance(step, dict) and step.get("action") == "run_in_experiments":
                problems += _member_script_problems(project, step)
        return problems
    except Exception as exc:  # noqa: BLE001 - shown, never a dialog that will not open
        return [ScriptProblem("script", "cannot be checked",
                              f"The script could not be checked: {exc}", False)]


def _own_script_name(project) -> str:
    """The name of the script a Project runs with no designation."""
    from ..script_editor import project_actions

    names = [str(s.get("name")) for s in project.scripts()]
    default = project_actions.DEFAULT_PROJECT_SCRIPT_NAME
    return default if default in names or not names else names[0]


def _member_script_problems(project, step: dict) -> list[ScriptProblem]:
    """What a ``run_in_experiments`` step will meet in each member it runs in."""
    from ..script_editor import project_actions
    from ..script_editor.actions import validate_steps

    name = str(step.get("script") or "").strip()
    if not name:
        return [ScriptProblem("run_in_experiments", "will not start",
                              "A run_in_experiments step names no Experiment "
                              "Script (script:).", True)]
    try:
        ## Two central scripts of the name stop the step in every member
        ## alike: one row, before any member's.
        project_actions.single_script(
            project.experiment_scripts(), name,
            f"{project.name}'s experiment_scripts:", "Experiment")
    except ValueError as exc:
        return [ScriptProblem("run_in_experiments", "will not start", str(exc), True)]
    only = _names(step.get("only"))
    members = project.members()
    problems = [
        ScriptProblem(f"only: {missing}", "not a member",
                      f"run_in_experiments names {missing!r} under only:, and "
                      f"no member of this Project is called that.", False)
        for missing in sorted(only - {m.name for m in members})]
    for member in members:
        if only and member.name not in only:
            continue
        if member.config_error:
            continue                          # a blocked member: its own row
        where = f"{member.name} · {name}"
        try:
            try:
                steps = project_actions.resolve_experiment_script(member, project, name)
            except ValueError as exc:
                ## Two of the name in the member's own config: the run fails
                ## this member, and the others go on.
                problems.append(ScriptProblem(where, "two of one name",
                                              f"{member.name}: {exc}", False))
                continue
            if steps is None:
                problems.append(ScriptProblem(
                    where, "not found",
                    f"{member.name} has no Experiment Script named {name!r} "
                    f"(in the Project's experiment_scripts:, its own scripts: "
                    f"or the built-ins), so it will fail.", False))
                continue
            problems += [ScriptProblem(where, "will not start",
                                       f"{member.name}: {text}", True)
                         for text in validate_steps(steps, member.type)]
        except Exception as exc:  # noqa: BLE001 - an unknown type, say
            problems.append(ScriptProblem(member.name, "cannot be checked",
                                          f"{member.name}: {exc}", False))
    return problems


def _names(value) -> set[str]:
    """``only:`` as the run reads it: a YAML list, or names separated by
    commas; blank means every member."""
    if not value:
        return set()
    items = value if isinstance(value, (list, tuple)) else str(value).split(",")
    return {str(item).strip() for item in items if str(item).strip()}
