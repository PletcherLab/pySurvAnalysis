"""The Project — a binder of independent Member Experiments (ADR-0001).

A directory with ``project.yaml`` at its root whose immediate subdirectories
holding a ``survival_config.yaml`` are its Member Experiments. A Project never
pools: there is no combined analysis, no pooled curve, no mixed model. Its
products are a shared **Plot Style** library, two script levels, and a Project
Report that binds one independent section per **Focus** (ADR-0011). The one
statistic across members is optional and off by default: with
``experiment_factor: true`` the step *Test across experiments* compares the
treatments of a Focus the members share, stratified by experiment, so each
keeps its own baseline (ADR-0001 as amended 2026-12-11;
:mod:`pysurvanalysis.across_experiments`).

``defaults:`` is a seed and template for the data-source settings, not an
authority, and it never carries design: factors are discovered, and
``focuses:`` is never inherited. Exactly one thing is validated across
members: they all share the Project's **Experiment Type** — today there is one,
so the check cannot fail, but it guards the thing that would still be
incoherent: members whose input shape and time unit differ, bound into one
report.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

from labkit.names import name_problem

from .. import time_units
from . import config as cfgmod
from .experiment import SurvivalExperiment, is_data_file


class ProjectError(RuntimeError):
    """A problem that prevents a Project being loaded or run."""


#: Windows cannot move a file another program has open (:func:`_refuse_if_open`).
_WINDOWS = os.name == "nt"


def _refuse_if_open(path: Path) -> None:
    """Refuse to move *path* while another program has it open.

    On Windows a workbook open in Excel cannot be moved or deleted, and
    ``shutil.move`` then copied it into the member and failed to delete the
    original: two copies in the Project, and a member with no config. A file
    Excel holds cannot be opened for writing either, which is the check.
    """
    try:
        with open(path, "r+b"):
            pass
    except OSError as exc:
        raise ProjectError(
            f"{path.name} cannot be moved ({exc.strerror or exc}). Close it in "
            f"Excel, or whichever program has it open, and add it again; "
            f"nothing was moved.") from None


def refuse_unportable_folder(directory: str | Path) -> None:
    """Refuse to make *directory* when a folder it would add is one Windows
    cannot make: a Project made on a Mac or on Linux is opened on Windows too
    (Scott, 2026-12-12). Folders already on disk are taken as they are, and
    asked for as folders: Windows says that ``nul`` exists in every folder,
    though it is a device."""
    d = Path(directory)
    new: list[str] = []
    while not os.path.isdir(d) and d != d.parent:
        new.append(d.name)
        d = d.parent
    for name in reversed(new):
        why = name_problem(name)
        if why:
            raise ProjectError(
                f"{name!r} cannot be a new folder's name: {why}, and a Project "
                f"must open on every computer. Choose another name.")


class ProjectConfigError(ProjectError, ValueError):
    """``project.yaml`` cannot be read — not valid YAML, or not a mapping.

    Both a :class:`ProjectError`, so every place that already reports a
    Project that will not load reports this too, and the ``ValueError``
    :func:`config.read_yaml` raised. Unlike a broken member config (listed
    as that member's problem), a Project cannot load around it: its
    defaults would be unknown, and a save would overwrite the file.
    """


@dataclass(frozen=True)
class Divergence:
    """One way in which Member Experiments differ.

    Divergence is legal here (members address one question different ways),
    which is exactly why the Project Report must declare it.
    """

    aspect: str          # "factors" | "levels" | "treatments" | "censoring" | …
    detail: str

    def __str__(self) -> str:  # pragma: no cover - display helper
        return f"{self.aspect}: {self.detail}"


def is_project_dir(directory: str | Path) -> bool:
    """True when *directory* carries a ``project.yaml``.

    ``os.path.isfile`` for the same reason as
    :func:`config.is_experiment_dir`: a structural predicate the recursive
    Batch walk runs over every directory it meets must answer "no" for an
    unreadable one, not raise.
    """
    return os.path.isfile(Path(directory) / cfgmod.PROJECT_FILENAME)


def find_project_root(directory: str | Path) -> Path | None:
    """The Project a directory belongs to: itself, or its parent."""
    d = Path(directory).resolve()
    if is_project_dir(d):
        return d
    if is_project_dir(d.parent):
        return d.parent
    return None


class Project:
    """A loaded Project: its defaults, its members, its scripts and styles."""

    def __init__(self, directory: str | Path):
        self.directory = Path(directory).resolve()
        path = self.directory / cfgmod.PROJECT_FILENAME
        if not path.is_file():
            raise ProjectError(
                f"{self.directory} is not a Project — no {cfgmod.PROJECT_FILENAME}. "
                f"Create one with the Hub's Create/Load card."
            )
        try:
            self.config = cfgmod.read_yaml(path)
        except ValueError as exc:
            raise ProjectConfigError(str(exc)) from exc
        self._members: list[SurvivalExperiment] | None = None

    # ── identity ───────────────────────────────────────────────────────────

    @property
    def name(self) -> str:
        return str(self.config.get("name") or self.directory.name)

    @property
    def question(self) -> str:
        """The one-line question the members address, shown on the report cover."""
        return str(self.config.get("question") or "")

    @property
    def experiment_factor(self) -> bool:
        """Whether ``experiment_factor:`` (top level, off by default) turns on
        the test across experiments. ``False`` when its value is neither true
        nor false — :meth:`validate` says so."""
        from .. import across_experiments

        try:
            return across_experiments.is_on(self.config)
        except ValueError:
            return False

    @property
    def analysis_dir(self) -> Path:
        """The Project's own results folder, which only the test across
        experiments writes into. Never a member: ``analysis`` is an output
        folder's name (:mod:`.layout`)."""
        return self.directory / "analysis"

    @property
    def config_path(self) -> Path:
        return self.directory / cfgmod.PROJECT_FILENAME

    @property
    def specs_path(self) -> Path:
        return self.directory / cfgmod.SPECS_FILENAME

    @property
    def report_path(self) -> Path:
        return self.directory / f"{self.directory.name}_report.pdf"

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<Project {self.name} members={len(self.member_dirs())}>"

    # ── defaults and type ──────────────────────────────────────────────────

    @property
    def defaults(self) -> dict:
        """Project Defaults — the seed inherited by members."""
        d = self.config.get("defaults") or {}
        return dict(d) if isinstance(d, dict) else {}

    @property
    def type_key(self) -> str | None:
        """The Experiment Type every member must share, as written in
        ``defaults:`` (``None`` = not stated, which is Standard Lifespan)."""
        return self.defaults.get("experiment_type")

    @property
    def type(self):
        from ..experiment_types import get_type

        return get_type(self.type_key)

    @property
    def data_source(self) -> str:
        """What the members' data is: ``"dam"`` (DAM monitor files) when the
        Project Defaults say ``input.format: dam``, ``"worm"`` (worm plate
        workbooks) when they say ``input.format: worm``, else ``"dlife"``."""
        return cfgmod.data_source(self.defaults)

    # ── members ────────────────────────────────────────────────────────────

    def member_dirs(self) -> list[Path]:
        """Immediate subdirectories holding a ``survival_config.yaml`` — less
        a hidden (dot) folder, a symlinked copy of a member already listed
        (ADR-0009), and any **duplicate**: one reading a data file an earlier
        member already reads (:meth:`duplicates`, ADR-0013). The same members
        :func:`layout.members_in` finds, so the Batch Preflight's count is
        what a run analyses."""
        return self._discover()[0]

    def duplicates(self) -> dict[str, str]:
        """Members left out because an earlier one, in sorted order, already
        reads their data file: ``{skipped: kept}``. The rule
        :func:`layout.members_in` applies, so the Project and Batch discovery
        agree on who the duplicate is — and, as there, it applies only when
        one of the two names its file with ``data_file:``."""
        return {name: first for name, (first, _location)
                in self._discover()[1].items()}

    def _discover(self) -> tuple[list[Path], dict]:
        from . import layout as layout_mod

        if not self.directory.is_dir():
            return [], {}
        ## members_in's rules, so the two cannot disagree: no dot folders, and
        ## one member per real directory — a symlinked copy analysed under a
        ## second name would be bound into the Project Report twice.
        configured: list[Path] = []
        seen: set[str] = set()
        for d in sorted(self.directory.iterdir(), key=lambda p: p.name):
            if d.name.startswith(".") or not d.is_dir() \
                    or not cfgmod.is_experiment_dir(d):
                continue
            real = os.path.realpath(d)
            if real in seen:
                continue
            seen.add(real)
            configured.append(d)
        reads = layout_mod.DataLocations()
        kept: list[Path] = []
        skipped: dict = {}
        for d in configured:
            location = layout_mod.data_location(d)
            first = reads.claim(d.name, location)
            if first is not None:
                skipped[d.name] = (first, location)
                continue
            kept.append(d)
        return kept, skipped

    def duplicate_notes(self) -> list[str]:
        """One sentence per duplicate, naming it and the member kept — what
        the Hub, Validate YAMLs and the Project Report say about it."""
        from . import layout as layout_mod

        return [f"{name} is a duplicate: it "
                + layout_mod.duplicate_detail(first, location)
                for name, (first, location) in self._discover()[1].items()]

    def warnings(self) -> list[str]:
        """Said, never fatal: each duplicate by name (the way a Blocked
        Member is named), each member's :meth:`SurvivalExperiment.warnings`
        — an absolute ``data_file:``, say — and :meth:`about_warnings`.
        :meth:`validate`'s problems stop a run; these do not. Nothing here
        goes on a report: ``about:`` text never does (ADR-0014)."""
        out = self.duplicate_notes()
        for member in self.members():
            out.extend(f"{member.name}: {w}" for w in member.warnings())
        return out + self.about_warnings()

    def about_warnings(self) -> list[str]:
        """Where ``about:`` is worth a word at the Project level (ADR-0014):
        members that describe one factor's kind or one level differently
        (:func:`config.about_spread`) — their Focus sections sit side by side
        in the Project Report under the same level names — and a
        ``defaults: about:``, which no member inherits. Never an error, and
        never on a report."""
        out: list[str] = []
        if cfgmod.about_mod.ABOUT_KEY in self.defaults:
            out.append(
                f"{cfgmod.PROJECT_FILENAME}: `defaults: about:` is ignored — an "
                f"About describes one recording, so it belongs in that member's "
                f"{cfgmod.CONFIG_FILENAME} and is never inherited.")
        abouts = {member.name: member.raw_config.get(cfgmod.about_mod.ABOUT_KEY)
                  for member in self.members()
                  if isinstance(member.raw_config, dict)
                  and cfgmod.about_mod.ABOUT_KEY in member.raw_config}
        if len(abouts) > 1:
            out.extend(cfgmod.about_spread(abouts))
        return out

    def candidate_dirs(self) -> list[Path]:
        """Subdirectories that could become members but hold no config yet.

        One walk, not two: :func:`layout.initializable_dirs` answers exactly
        this question for the Hub's *Initialize existing directory…* picker,
        and a second implementation here would be free to disagree with the
        picker about what the Project can still adopt.
        """
        from . import layout as layout_mod

        return [item.directory for item in
                layout_mod.initializable_dirs(self.directory)]

    def unconfigured_dirs(self) -> list[str]:
        """Names of :meth:`candidate_dirs` — the third state a folder can be
        in, and the one the members table cannot show by itself."""
        return [d.name for d in self.candidate_dirs()]

    def member_dir(self, name: str) -> Path:
        """Where a member of this Project called *name* would live.

        *name* is joined onto the Project directory, so it must be a single
        folder name: a separator or a ``..`` in it would place the member —
        and its ``data/`` — outside the Project entirely. A folder not made
        yet must also be one Windows can hold, or the Project would not open
        there; a folder already on disk is taken as it is.
        """
        if not name or name != Path(name).name or name in (".", ".."):
            raise ProjectError(
                f"{name!r} is not a member name — it must be a single folder "
                f"name inside the project.")
        directory = self.directory / name
        ## A Project made on a Mac or on Linux is opened on Windows too, from
        ## the Lab Data Store or a share (Scott, 2026-12-12). isdir, since
        ## Windows says that `nul`, a device, exists in every folder.
        why = name_problem(name)
        if why and not os.path.isdir(directory):
            raise ProjectError(
                f"{name!r} cannot be a member's folder name: {why}, and a "
                f"Project must open on every computer. Choose another name"
                f" (or rename the data file it is named after).")
        return directory

    def members(self, reload: bool = False) -> list[SurvivalExperiment]:
        if self._members is None or reload:
            self._members = [
                SurvivalExperiment(d, defaults=self.defaults, project=self)
                for d in self.member_dirs()
            ]
        return list(self._members)

    def member(self, name: str) -> SurvivalExperiment:
        for m in self.members():
            if m.name == name:
                return m
        raise ProjectError(
            f"{self.name} has no member named {name!r}. Members: "
            f"{', '.join(m.name for m in self.members()) or 'none'}."
        )

    def __iter__(self) -> Iterator[SurvivalExperiment]:
        return iter(self.members())

    # ── validation ─────────────────────────────────────────────────────────

    def validate(self) -> list[str]:
        """The one hard cross-member rule, plus each member's own problems.

        Differing factors, levels, treatments and chamber counts are *not*
        errors — members' designs differ by default, and the Focus Inventory
        shows each one.
        """
        problems: list[str] = []
        try:
            expected = self.type
        except ValueError as exc:
            return [f"{cfgmod.PROJECT_FILENAME}: {exc}"]
        if "focuses" in self.defaults:
            problems.append(
                f"{cfgmod.PROJECT_FILENAME}: `defaults: focuses:` is ignored — a "
                f"member never inherits Focuses. Copy them into the members "
                f"that share the design (the Focus window's Copy Focuses from…).")
        if "factors" in self.defaults:
            problems.append(
                f"{cfgmod.PROJECT_FILENAME}: `defaults: factors:` predates "
                f"Focuses. Members that inherit it become an `Interaction` Focus "
                f"on their next analysis; remove it once each has been analysed.")
        if "data_file" in self.defaults:
            problems.append(
                f"{cfgmod.PROJECT_FILENAME}: `defaults: data_file:` is ignored — "
                f"it names one member's own file, so it belongs in that "
                f"member's {cfgmod.CONFIG_FILENAME} and is never inherited.")
        from .. import across_experiments

        option = across_experiments.option_problem(self.config)
        if option:
            problems.append(option)

        for member in self.members():
            try:
                actual = member.type
            except ValueError as exc:
                problems.append(f"{member.name}: {exc}")
                continue
            if actual.key != expected.key:
                problems.append(
                    f"{member.name} is a {actual.label} but the Project's type is "
                    f"{expected.label}. Every Member Experiment must share the "
                    f"Project's Experiment Type — it describes the data source: "
                    f"the input shape, time unit, censoring and report sections."
                )
            problems.extend(f"{member.name}: {p}" for p in member.validate())
        if self.data_source == "dam":
            problems.extend(self._not_dam())
        return problems

    def _not_dam(self) -> list[str]:
        """Members of a DAM Project whose data is not DAM monitor files. A
        member with no data yet is not one: its Monitor files are to come."""
        from .. import dam

        problems = []
        for member in self.members():
            path = member.data_location().path
            if path is not None and os.path.exists(path) and not dam.is_recording(path):
                problems.append(
                    f"{member.name} reads {path.name}, but the Project's data is "
                    f"DAM monitor files: put the member's Monitor<N>.txt files "
                    f"in its data/ folder, or make the Project's Data a DLife "
                    f"workbook (Project design…).")
        return problems

    def type_problems_for(self, config: dict, label: str = "config") -> list[str]:
        """Why *config* could not be a member of this Project (empty = it can).

        Exactly one rule, and the same one :meth:`validate` enforces every
        time the Project loads (ADR-0001): a member must share the Project's
        Experiment Type. Differing factors, levels and censoring policy are
        **Divergence** — legal, declared on the report — so they are not
        checked here; refusing them would enforce a uniformity this Project
        deliberately does not have.

        Nor are ordinary config problems: an unusable ``input.format`` makes a
        member fail, but it does not stop the *Project* loading, so it is
        something to report after the write rather than grounds to refuse one.
        This answers "can this be a member", and nothing else. Factors and
        Focuses are not checked: members' designs differ by default.

        *config* is read as a member is when the Project loads: resolved
        against the Project's ``defaults:``. So a config that names no
        ``experiment_type`` takes the Project's type, as it would once copied,
        and is not refused.

        Used before a config is copied over a scaffold, so a file that would
        make the Project refuse to load is never written in the first place.
        """
        from ..experiment_types import type_for_config

        try:
            expected = self.type
        except ValueError as exc:
            return [f"this Project's own type is unusable: {exc}"]
        try:
            actual = type_for_config(cfgmod.merge_defaults(config, self.defaults))
        except ValueError as exc:
            return [f"{label}: {exc}"]
        if actual.key != expected.key:
            return [f"{label} is a {actual.label} but the Project's type is "
                    f"{expected.label}. Every Member Experiment must share it "
                    f"— the type describes the data source: the input shape, "
                    f"time unit, censoring and report sections."]
        return []

    def divergences(self) -> list[Divergence]:
        """Where members' **data-source** settings differ — censoring policy,
        active Exclusion Group, time unit. Declared on the Project Report,
        never fatal.

        Design divergence is not here: members rarely share factors, so a note
        saying so on every Project would teach readers to skip it. The Focus
        Inventory shows every design side by side instead.
        """
        members = self.members()
        if len(members) < 2:
            return []

        out: list[Divergence] = []
        censoring: dict[str, bool] = {}
        groups: dict[str, str | None] = {}
        units: dict[str, str] = {}
        for m in members:
            if m.config_error:
                continue        # its settings are unknown; validate() lists it
            try:
                exp_type = m.type
            except ValueError:
                continue        # an unknown type: validate() lists it
            censoring[m.name] = exp_type.resolve_assume_censored(m.config)
            groups[m.name] = m.exclusion_group
            unit = str((m.config.get("global") or {}).get("time_unit")
                       or exp_type.default_global.get("time_unit", ""))
            ## "Days" and "days" are one unit; only a real difference is one.
            units[m.name] = time_units.canonical(unit) or unit

        if len(set(units.values())) > 1:
            out.append(Divergence(
                "time unit",
                "; ".join(f"{n}: {u}" for n, u in units.items()),
            ))
        if len(set(censoring.values())) > 1:
            out.append(Divergence(
                "censoring",
                "; ".join(f"{n}: {'assumed' if v else 'not assumed'}"
                          for n, v in censoring.items()),
            ))
        if len({g for g in groups.values()}) > 1:
            out.append(Divergence(
                "exclusion group",
                "; ".join(f"{n}: {g or 'none'}" for n, g in groups.items()),
            ))
        return out

    # ── scripts ────────────────────────────────────────────────────────────

    def scripts(self) -> list[dict]:
        """Project Scripts saved in ``project.yaml``."""
        return cfgmod.scripts_of(self.config, "scripts")

    def experiment_scripts(self) -> list[dict]:
        """The central Experiment Scripts one recipe serves every member from."""
        return cfgmod.scripts_of(self.config, "experiment_scripts")

    def save(self) -> Path:
        ## A file with no `scripts:` key at all predates the seeded default
        ## (or was hand-written): give it one on the next write so every
        ## Project ships a visible, editable run. An existing block is never
        ## touched — an empty list is a deliberate deletion, and re-seeding it
        ## would undo the user's edit.
        if "scripts" not in self.config:
            self.config["scripts"] = [default_project_script()]
        return cfgmod.write_yaml(self.config_path, self.config)

    # ── creation ───────────────────────────────────────────────────────────

    @staticmethod
    def create(directory: str | Path, *, name: str | None = None,
               question: str = "", type_key: str | None = None,
               defaults: dict | None = None, overwrite: bool = False,
               experiment_factor: bool = False,
               data_source: str | None = None) -> "Project":
        """Write a ``project.yaml`` and return the loaded Project.

        *experiment_factor* writes ``experiment_factor: true``; off, the key is
        not written at all, as in every Project made before it existed.
        *data_source* ``"dam"`` makes the members' data DAM monitor files
        (``input.format: dam`` in the defaults); ``None`` leaves *defaults*
        saying what they say."""
        from ..experiment_types import get_type

        d = Path(directory).resolve()
        refuse_unportable_folder(d)
        d.mkdir(parents=True, exist_ok=True)
        path = d / cfgmod.PROJECT_FILENAME
        if path.is_file() and not overwrite:
            raise ProjectError(f"{path} already exists.")

        exp_type = get_type(type_key)
        seed = {k: v for k, v in dict(defaults or {}).items()
                if k not in cfgmod.NEVER_INHERITED and k != "factors"}
        seed.setdefault("global", dict(exp_type.default_global))
        if data_source is not None:
            seed = cfgmod.with_data_source(seed, data_source)
        seed = {"experiment_type": exp_type.key, **seed}
        body = {
            "name": name or d.name,
            "question": question,
            "defaults": seed,
            "scripts": [default_project_script()],
            "experiment_scripts": [],
        }
        if experiment_factor:
            from .. import across_experiments

            body = across_experiments.with_option(body, True)
        cfgmod.write_yaml(path, body)
        return Project(d)

    def adopt_directory(self, source: str | Path) -> SurvivalExperiment:
        """Take an existing experiment directory into this Project.

        *source* must hold a ``data/`` subdirectory with a DLife or worm plate
        workbook in it. A directory that is not already a direct child of the Project is
        **copied** in — the Project owns its members, and analysing a folder
        that lives somewhere else would write outputs outside the Project.
        A directory with no ``survival_config.yaml`` gets a default one from
        the Project's Experiment Type.
        """
        import shutil

        from .. import data_loader

        src = Path(source).expanduser().resolve()
        if not src.is_dir():
            raise ProjectError(f"{src} is not a directory.")
        if src == self.directory:
            raise ProjectError("That is the Project directory itself.")
        if src in self.directory.parents:
            ## Copying an ancestor of the Project into the Project would copy
            ## the Project into itself.
            raise ProjectError(f"{src} contains this Project.")
        if is_project_dir(src):
            raise ProjectError(f"{src.name} is a Project, not an experiment "
                               f"directory.")

        from . import layout as layout_mod

        location = layout_mod.data_location(src)
        if location.external:
            ## A relative path means something else once the folder is
            ## copied, and an absolute one points the copy at a file the
            ## Project does not own: that is Reference data file…'s job.
            raise ProjectError(
                f"{src.name}'s {cfgmod.CONFIG_FILENAME} reads its data from "
                f"`data_file: {location.written}`, outside the folder — copying "
                f"it in would change what that path points to. Use Reference "
                f"data file… on that workbook instead.")
        data_dir = src / "data"
        if not data_dir.is_dir():
            raise ProjectError(f"{src.name} has no data/ subdirectory.")
        candidates = [p for p in sorted(data_dir.iterdir()) if is_data_file(p)]
        workbooks = [p for p in candidates if p.suffix.lower() == ".xlsx"]
        if not workbooks:
            raise ProjectError(f"No .xlsx file in {src.name}/data.")

        chosen, problems = None, []
        for book in workbooks:
            found = data_loader.validate_workbook(book)
            if not found:
                chosen = book
                break
            problems = problems or found
        if chosen is None:
            raise ProjectError("; ".join(problems))

        if src.parent == self.directory:
            dest = src                       # already a member's home: adopt in place
        else:
            dest = self.directory / src.name
            if dest.exists():
                raise ProjectError(f"{dest} already exists.")
            shutil.copytree(src, dest)

        if not cfgmod.is_experiment_dir(dest):
            config = self._member_config_for(dest / "data" / chosen.name)
            if len(candidates) > 1:
                ## More than one data file: name the one that was validated,
                ## or loading the member is ambiguous.
                config["data_file"] = f"data/{chosen.name}"
            cfgmod.save_config(dest, config)
        self._members = None
        return SurvivalExperiment(dest, defaults=self.defaults, project=self)

    def adopt_data_file(self, source: str | Path, *,
                        name: str | None = None) -> SurvivalExperiment:
        """Scaffold a Member Experiment around one DLife or worm plate workbook.

        The member is named after the file (``cohort_a.xlsx`` →
        ``cohort_a/``), the file lands in its ``data/``, and a default config
        comes from the Project's Experiment Type. A file already inside the
        Project is **moved** rather than copied — it was loose in the tree,
        and leaving a copy behind would make the Project ambiguous about which
        one is the member's data.
        """
        import shutil

        from .. import data_loader

        src = Path(source).expanduser().resolve()
        problems = data_loader.validate_workbook(src)
        if problems:
            raise ProjectError("; ".join(problems))

        member_name = (name or src.stem).strip()
        if not member_name:
            raise ProjectError(f"{src.name} has no usable base name.")
        ## One folder inside the Project, as every other way in requires: a
        ## separator or `..` here put the member — and the moved workbook —
        ## outside it.
        dest = self.member_dir(member_name)
        target = dest / "data" / src.name
        inside = self.directory in src.parents

        if target.exists() and target.samefile(src):
            pass                              # already where it belongs
        elif dest.exists():
            raise ProjectError(f"{dest} already exists.")
        else:
            if inside and _WINDOWS:
                _refuse_if_open(src)
            target.parent.mkdir(parents=True)
            if inside:
                shutil.move(str(src), str(target))
            else:
                shutil.copy2(src, target)

        if not cfgmod.is_experiment_dir(dest):
            cfgmod.save_config(dest, self._member_config_for(target))
        self._members = None
        return SurvivalExperiment(dest, defaults=self.defaults, project=self)

    def reference_data_file(self, source: str | Path, *,
                            name: str | None = None) -> SurvivalExperiment:
        """Make a Member Experiment that reads one DLife or worm plate workbook
        where it is (ADR-0013, amending ADR-0008's "copy in, never reference").

        The workbook is validated as :meth:`adopt_data_file` validates it and
        is **never copied or moved**. The member folder — named after the
        file unless *name* is given — gets a minimal config whose
        ``data_file:`` is the workbook's path relative to that folder, in
        forward slashes. The Project owns the member folder and everything
        written to it; the workbook is only ever read.

        Refused, with nothing written: a file inside the Project tree (that is
        **Add experiment**'s, which moves it into a member); a file with no
        relative path from the Project (another drive, on Windows); a
        destination that already exists; and a file a member already reads —
        one data file, one member.
        """
        from .. import data_loader
        from . import layout as layout_mod

        src = Path(os.path.realpath(Path(source).expanduser()))
        problems = data_loader.validate_workbook(src)
        if problems:
            raise ProjectError("; ".join(problems))

        root = os.path.normcase(str(self.directory))
        try:
            inside = os.path.commonpath([root, os.path.normcase(str(src))]) == root
        except ValueError:                      # another drive: not inside
            inside = False
        if inside:
            raise ProjectError(
                f"{src.name} is already inside this Project. Use Add "
                f"experiment… to make it a member: it moves the file into the "
                f"member's data/, so the Project keeps exactly one copy.")

        member_name = (name or src.stem).strip()
        if not member_name:
            raise ProjectError(f"{src.name} has no usable base name.")
        dest = self.member_dir(member_name)
        if os.path.lexists(dest):
            raise ProjectError(f"{dest} already exists.")

        identity = os.path.normcase(str(src))
        for member in sorted(d for d in self.directory.iterdir()
                             if d.is_dir() and cfgmod.is_experiment_dir(d)):
            if layout_mod.data_location(member).identity == identity:
                raise ProjectError(
                    f"{member.name} already reads {src} — one data file, one "
                    f"member. A second member reading it would be a duplicate.")

        try:
            value = os.path.relpath(str(src), str(dest))
        except ValueError as exc:
            raise ProjectError(
                f"{src} has no relative path from {self.directory} ({exc}) — on "
                f"Windows, it is on another drive. `data_file:` must be "
                f"relative, so the Project and the data can move together.") from None
        value = value.replace(os.sep, "/")

        ## Minimal, like an adopted workbook's — and the key beside the type,
        ## where a reader of the file looks first.
        config: dict = {}
        for key, item in self._member_config_for(src).items():
            config[key] = item
            if key == "experiment_type":
                config[layout_mod.DATA_FILE_KEY] = value
        config.setdefault(layout_mod.DATA_FILE_KEY, value)
        dest.mkdir()
        cfgmod.save_config(dest, config)
        self._members = None
        return SurvivalExperiment(dest, defaults=self.defaults, project=self)

    def _member_config_for(self, data_file: Path) -> dict:
        """A config for a member built around *data_file*.

        Minimal on purpose (as in :meth:`add_member`) — everything the
        Project's ``defaults:`` supplies is inherited — plus the two things
        only the file itself can say: how to read it, and whether its
        PrivateData sheet turns off assumed censoring.
        """
        from . import upgrade as upgrade_mod

        config = self.type.scaffold_config(minimal=True)
        sniffed = upgrade_mod.sniff_config(data_file, self.type_key)
        if sniffed.get("input"):
            config["input"] = sniffed["input"]
        assume = (sniffed.get("global") or {}).get("assume_censored")
        inherited = (self.defaults.get("global") or {}).get("assume_censored", True)
        if assume is not None and bool(assume) != bool(inherited):
            config.setdefault("global", {})["assume_censored"] = bool(assume)
        return config

    def add_member(self, name: str, *, config: dict | None = None) -> SurvivalExperiment:
        """Scaffold a new Member Experiment from the Project Defaults.

        *name* is a single folder name inside the Project. It is joined onto
        the Project directory, so a separator or a ``..`` in it would write a
        config — and a ``data/`` folder — outside the Project entirely.
        """
        d = self.member_dir(name)
        d.mkdir(parents=True, exist_ok=True)
        if not cfgmod.is_experiment_dir(d):
            body = dict(config or {})
            if not body:
                # Minimal on purpose: everything the Project's `defaults:`
                # already supplies is inherited, so editing the Project keeps
                # reaching this member.
                body = self.type.scaffold_config(minimal=True)
            cfgmod.save_config(d, body)
        (d / "data").mkdir(exist_ok=True)
        self._members = None
        return SurvivalExperiment(d, defaults=self.defaults, project=self)


#: Written into every new ``project.yaml``. A Batch Run executes this copy by
#: default, so zero authoring already means "report on every Project".
def default_project_script() -> dict:
    """The Project Script a new ``project.yaml`` is seeded with — the
    ``batch`` script a Batch Run executes here (see
    :mod:`pysurvanalysis.script_editor.project_actions`)."""
    from ..script_editor.project_actions import default_project_script as seed

    return seed()
