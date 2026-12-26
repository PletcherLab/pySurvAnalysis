"""The Experiment Directory — one data file, analysed one Focus at a time.

``survival_config.yaml`` at the root marks it; the input workbook/CSV sits at
the root or in ``data/``; outputs go to ``analysis/<focus>/``, one subdirectory
per **Focus**; QC state lives in ``qc/``; publication figures land in
``figures/``. An Experiment Directory is either standalone or a **Member
Experiment** of a Project (ADR-0003) — nothing about the object changes between
those two cases.

The data file may hold several experiments. The directory holds them all and
the Focuses tell them apart (ADR-0011): each is a named slice of the factors and
levels *discovered* in the file, analysed on its own, with its own results.
"""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import config as cfgmod
from . import focus as focusmod
from .focus import Focus, FocusOutputs

#: ``input:``'s DAM death-detection settings (:data:`pysurvanalysis.dam.DETECTION_KEY`).
DETECTION_KEY = "death_detection"

DATA_SUFFIXES = (".xlsx", ".csv", ".tsv")

#: Sidecar CSVs that live beside the data and must never be mistaken for it.
#: A DAM recording's design file is one: it says which fly is in which tube,
#: and is read with the monitor files beside it (ADR-0016).
NON_DATA_NAMES = frozenset({"remove_chambers.csv", "dam_design.csv"})

#: What ``analysis/`` held before Focuses existed. Those results carry no
#: Focus and no recorded definition, so they are listed — never adopted.
LEGACY_RESULT_NAMES = ("run_summary.json", "plots", "statistics", "data_output",
                       "report.md")


def is_data_file(path: Path) -> bool:
    """True for a plausible input file (not a sidecar, not an Excel lock file).

    Nor a Mac's ``._`` file: macOS writes ``._cohort.xlsx`` beside every
    workbook it touches on a share or drive that cannot hold its metadata,
    and Windows and Linux list it, which made one workbook two.

    ``os.path.isfile`` last, and tolerant: the Batch walk classifies
    directories it does not own, and a stat that raises would take down the
    whole scan over one unreadable file.
    """
    return (
        path.suffix.lower() in DATA_SUFFIXES
        and path.name.lower() not in NON_DATA_NAMES
        and not path.name.startswith(("~$", "._"))
        and os.path.isfile(path)
    )


def _same_directory(a: Path, b: Path) -> bool:
    """*a* and *b* name one folder. On Windows and macOS disks, which ignore
    case, ``analysis/males`` and ``analysis/Males`` do."""
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


#: sha256 digests keyed on (path, size, mtime). The Hub asks for a member's
#: status on every refresh; hashing a workbook each time would make a status
#: check cost a file read, and an unchanged file needs hashing once.
_SHA_CACHE: dict[tuple, str] = {}


def file_sha256(path: str | Path) -> str | None:
    """Hex sha256 of a file's bytes — what a Run Summary records as
    ``data_sha256`` — or ``None`` when it cannot be read.

    A DAM recording, a folder, is hashed as its design file and monitor files
    together (:func:`pysurvanalysis.dam.fingerprint`), each file cached here.
    """
    import hashlib

    p = Path(path)
    if os.path.isdir(p):
        from .. import dam

        return dam.fingerprint(p, file_sha256) if dam.is_recording(p) else None
    try:
        st = p.stat()
        key = (str(p.resolve()), st.st_size, st.st_mtime_ns)
        if key in _SHA_CACHE:
            return _SHA_CACHE[key]
        digest = hashlib.sha256()
        with p.open("rb") as fh:
            for block in iter(lambda: fh.read(1 << 20), b""):
                digest.update(block)
    except OSError:
        return None
    _SHA_CACHE[key] = digest.hexdigest()
    return _SHA_CACHE[key]


class ExperimentError(RuntimeError):
    """A problem that prevents an Experiment Directory being used."""


class BlockedFocusError(ExperimentError):
    """A **Blocked Focus**: it cannot run as declared. Its member is not
    blocked — the member's other Focuses run."""

    def __init__(self, focus: Focus, reasons: list):
        self.focus = focus
        self.reasons = list(reasons)
        super().__init__(
            f"Focus {focus.name!r} is blocked:\n  - "
            + "\n  - ".join(str(r) for r in self.reasons))


@dataclass
class FocusStatus:
    """One Focus as the Hub and the Focus Inventory show it — read from its
    Run Summary, never by re-analysing."""

    name: str
    slug: str
    description: str = ""
    origin: str = "declared"
    analyzed: bool = False
    #: The saved results were produced under a different analytic definition
    #: or Exclusion Group than the config now declares.
    out_of_date: bool = False
    out_of_date_reasons: tuple[str, ...] = ()
    #: Why the Focus cannot run as declared (stale names, or a cell an
    #: exclusion emptied — estimated from the Design sheet).
    blocked: tuple[str, ...] = ()
    n_total: int | None = None
    n_deaths: int | None = None
    n_censored: int | None = None
    n_treatments: int | None = None
    analyzed_at: str | None = None
    shape: str | None = None
    #: The Exclusion Group the SAVED results were produced under.
    analysed_group: str | None = None
    n_excluded: int = 0
    #: ``(action, reason)`` pairs recorded by the run.
    not_applicable: tuple[tuple[str, str], ...] = ()

    @property
    def state(self) -> str:
        """analysed / not analysed / out of date / blocked — the Inventory's
        word for it."""
        if self.blocked:
            return "blocked"
        if not self.analyzed:
            return "not analysed"
        if self.out_of_date:
            return "out of date"
        return "analysed"


@dataclass
class ExperimentStatus:
    """What the Hub's members table and the Project Report's inventory show."""

    name: str
    type_key: str = "standard_lifespan"
    exclusion_group: str | None = None
    problems: tuple[str, ...] = ()
    factors: tuple[str, ...] = ()
    focuses: tuple[FocusStatus, ...] = ()
    #: Result directories under ``analysis/`` that no declared Focus names.
    orphaned: tuple[str, ...] = ()
    #: Pre-Focus results sitting in bare ``analysis/``.
    legacy_results: bool = False

    @property
    def analyzed(self) -> bool:
        return any(f.analyzed for f in self.focuses)

    @property
    def n_analyzed(self) -> int:
        return sum(1 for f in self.focuses if f.analyzed and not f.out_of_date)

    @property
    def out_of_date(self) -> bool:
        return any(f.analyzed and f.out_of_date for f in self.focuses)

    @property
    def blocked(self) -> tuple[FocusStatus, ...]:
        return tuple(f for f in self.focuses if f.blocked)

    def _first(self) -> FocusStatus | None:
        return next((f for f in self.focuses if f.analyzed), None)

    @property
    def n_total(self) -> int | None:
        first = self._first()
        return first.n_total if first else None

    @property
    def analyzed_at(self) -> str | None:
        stamps = [f.analyzed_at for f in self.focuses if f.analyzed_at]
        return max(stamps) if stamps else None

    @property
    def n_excluded(self) -> int:
        first = self._first()
        return first.n_excluded if first else 0


class SurvivalExperiment:
    """One Experiment Directory, its config resolved and its type in hand."""

    def __init__(self, directory: str | Path, defaults: dict | None = None,
                 project: Any = None):
        self.directory = Path(directory).resolve()
        if not self.directory.is_dir():
            raise ExperimentError(f"Not a directory: {self.directory}")
        self.defaults = dict(defaults or {})
        self.project = project
        self._reload_config()

        # Populated by :meth:`load` / :meth:`run_analysis`.
        self.data = None
        self.factors: list[str] = []
        self.result = None
        #: The **Active Focus** — UI state, deliberately: every Focus's
        #: outputs coexist under their own names, so switching it changes
        #: nothing on disk. ``None`` means the first Focus.
        self.active_focus: str | None = None

    def _reload_config(self) -> None:
        from ..experiment_types import type_for_config

        ## A config that is not valid YAML is a listed problem (validate(),
        ## status()), not an exception, for the same reason as an unknown type
        ## below: one hand-edited file must not stop the Project listing its
        ## members, or abort the Hub. It reads as empty — so its type is the
        ## Project's, which every member shares anyway — but nothing may run
        ## or write under it (_require_config): a write would replace the
        ## user's file with defaults, and a run would analyse a guess.
        try:
            self.raw_config, self.config_error = cfgmod.load_config(self.directory), None
        except ValueError as exc:
            self.raw_config, self.config_error = {}, str(exc)
        self.config = cfgmod.merge_defaults(self.raw_config, self.defaults)
        ## Resolved now, raised on use: a member naming a type this build does
        ## not have must still be constructible, so the Project can list it
        ## and say what is wrong instead of failing to load at all.
        try:
            self._type, self._type_error = type_for_config(self.config), None
        except ValueError as exc:
            self._type, self._type_error = None, exc

    def _require_config(self) -> None:
        """Refuse to run or write while ``survival_config.yaml`` cannot be read."""
        if self.config_error:
            raise ExperimentError(f"{self.name}: {self.config_error}")

    def _config_on_disk(self) -> dict:
        """The member's own config as the file holds it *now* — the base every
        write starts from.

        :attr:`raw_config` is the copy read at construction, and the Hub and
        the Plot Editor keep an experiment for a whole session: writing that
        copy back would drop whatever was written to the file since — a
        script saved in the Script Editor, a key typed in by hand. A file
        that no longer parses is refused, never written over.
        """
        try:
            return cfgmod.load_config(self.directory)
        except ValueError as exc:
            raise ExperimentError(f"{self.name}: {exc}") from None

    @property
    def type(self):
        if self._type_error is not None:
            raise ValueError(str(self._type_error))
        return self._type

    # ── identity ───────────────────────────────────────────────────────────

    @property
    def name(self) -> str:
        return self.directory.name

    @property
    def is_configured(self) -> bool:
        return cfgmod.config_path(self.directory).is_file()

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        key = self._type.key if self._type is not None else "?"
        return f"<SurvivalExperiment {self.name} type={key}>"

    # ── paths ──────────────────────────────────────────────────────────────

    @property
    def config_path(self) -> Path:
        return cfgmod.config_path(self.directory)

    @property
    def data_dir(self) -> Path:
        return self.directory / "data"

    @property
    def analysis_dir(self) -> Path:
        return self.directory / "analysis"

    @property
    def qc_dir(self) -> Path:
        return self.directory / "qc"

    @property
    def figures_dir(self) -> Path:
        return self.directory / "figures"

    @property
    def specs_path(self) -> Path:
        return self.directory / cfgmod.SPECS_FILENAME

    def outputs(self, focus: Focus | str) -> FocusOutputs:
        """Where *focus*'s results live (``analysis/<focus>/``)."""
        return FocusOutputs(self.analysis_dir, focus)

    def focus_dir(self, focus: Focus | str) -> Path:
        return self.outputs(focus).root

    def ensure_dirs(self) -> None:
        for d in (self.analysis_dir, self.qc_dir):
            d.mkdir(parents=True, exist_ok=True)

    # ── the input file ─────────────────────────────────────────────────────

    def data_location(self):
        """Which file this experiment reads, and how that was decided — the
        one resolver the classifier, the Project and Batch discovery ask too
        (:func:`~pysurvanalysis.domain.layout.data_location`, ADR-0013).

        From the member's own config: ``data_file:`` is never inherited from
        the Project Defaults, because it names this member's file.
        """
        from . import layout

        return layout.data_location(self.directory, config=self.raw_config)

    def data_file(self) -> Path:
        """The input workbook/CSV.

        A ``data_file:`` key in the config wins; otherwise ``data/`` is searched
        before the directory root. Exactly one candidate must survive — an
        ambiguous directory is an error naming what it found, never a silent
        pick. A ``data/`` that exists but cannot be listed is refused, naming
        it, rather than searched past to an older copy at the root. A
        ``data_file:`` outside the directory is a Referenced Data File
        (ADR-0013): returned resolved, and refused with a
        :class:`~pysurvanalysis.domain.layout.DataLocationError` — naming the
        key, the value as written and the resolved path — when it is missing,
        a folder, or beside a data file of the directory's own. Nothing is
        written either way.
        """
        from . import layout

        location = layout.require_data_location(
            self.directory, config=self.raw_config, name=self.name)
        if location.referenced:
            return location.path

        found = list(location.candidates)
        if len(found) == 1:
            return found[0]
        if len(found) > 1:
            raise ExperimentError(
                f"{self.name}: {len(found)} data files in "
                f"{location.base.name or '.'} "
                f"({', '.join(p.name for p in found)}). Name one with "
                f"`data_file:` in {cfgmod.CONFIG_FILENAME}."
            )
        raise ExperimentError(
            f"{self.name}: no .xlsx/.csv/.tsv found in {self.directory} or its "
            f"data/ subdirectory, nor DAM monitor files (Monitor<N>.txt)."
        )

    def warnings(self) -> list[str]:
        """What works but is worth saying — never fatal, unlike
        :meth:`validate`: an absolute or backslashed ``data_file:``, anything
        odd in ``about:`` checked against this folder's data file
        (:func:`config.config_warnings`, ADR-0014), and a DLife workbook
        whose PrivateData sheet says the lifespan is still running."""
        if self.config_error:
            return []
        out = cfgmod.config_warnings(self.raw_config, self.directory,
                                     defaults=self.defaults)
        return out + self._unfinished_warning()

    def _unfinished_warning(self) -> list[str]:
        """One line when the workbook's ``PrivateData.IsCompleted`` is 0: its
        survivors so far are censored at the last census, so every number is
        provisional until the lifespan is finished."""
        try:
            path = self.data_file()
        except ExperimentError:
            return []
        if path.suffix.lower() != ".xlsx":
            return []
        from .. import data_loader

        if data_loader.read_is_completed(path) is not False:
            return []
        return [f"{path.name}: the lifespan is still running (PrivateData "
                f"IsCompleted is 0) — its survivors are censored at the last "
                f"census, so its results are provisional until it is complete "
                f"and analysed again."]

    def has_data(self) -> bool:
        try:
            self.data_file()
        except ExperimentError:
            return False
        return True

    # ── discovery ──────────────────────────────────────────────────────────

    def design(self) -> focusmod.DiscoveredDesign:
        """The factors, levels and cells the data file holds, before any
        exclusion. Cached on the file's size and mtime."""
        return focusmod.discover_design(self.data_file(),
                                        cfgmod.input_options(self.config))

    def try_design(self) -> focusmod.DiscoveredDesign | None:
        """:meth:`design`, or ``None`` when the file cannot be read — status
        and listing surfaces must answer for a broken member, not raise."""
        try:
            return self.design()
        except Exception:  # noqa: BLE001
            return None

    # ── Focuses ────────────────────────────────────────────────────────────

    def declared_focuses(self) -> list[Focus]:
        """Focuses the config states — declared, or migrated from a pre-Focus
        ``factors:`` block. No data is read."""
        return focusmod.resolve_focuses(self.config, None)

    def focuses(self) -> list[Focus]:
        """Every Focus this experiment has: declared, else migrated, else
        **Unfiltered** (which needs the data file's design).

        None while the config cannot be read: what it declares is unknown,
        and an Unfiltered stand-in would be a Focus nobody chose.
        """
        if self.config_error:
            return []
        declared = self.declared_focuses()
        if declared:
            return declared
        return focusmod.resolve_focuses(self.config, self.try_design())

    def focus(self, name: str) -> Focus:
        for f in self.focuses():
            if f.name == name:
                return f
        raise ExperimentError(
            f"{self.name} has no Focus named {name!r}. Focuses: "
            f"{', '.join(f.name for f in self.focuses()) or 'none'}.")

    def active(self) -> Focus | None:
        """The Active Focus, falling back to the first when unset or gone."""
        focuses = self.focuses()
        if not focuses:
            return None
        for f in focuses:
            if f.name == self.active_focus:
                return f
        return focuses[0]

    def save_focuses(self, focuses: list[Focus]) -> Path:
        """Write the ``focuses:`` block, retiring any pre-Focus declaration.

        A legacy ``factors:`` block is dropped (its content lives on in the
        Focus it migrated to) and a retired ``experiment_type`` is rewritten,
        so the file says what the app now does with it. Every other key is
        the file's as it is now (:meth:`_config_on_disk`), not as it was
        when this experiment was loaded.
        """
        from ..experiment_types import STANDARD, is_retired

        self._require_config()
        names = [f.name for f in focuses]
        if len(set(names)) != len(names):
            raise ExperimentError("Two Focuses share a name.")
        ## Without case: one folder on Windows and macOS (validate_focus_block).
        slugs = [f.slug.casefold() for f in focuses]
        if len(set(slugs)) != len(slugs):
            raise ExperimentError("Two Focuses would write to the same output "
                                  "directory; rename one.")
        self._refuse_unportable(focuses)
        config = self._config_on_disk()
        config["focuses"] = focusmod.focuses_to_config(focuses)
        config.pop("factors", None)
        if is_retired(config.get("experiment_type")):
            config["experiment_type"] = STANDARD.key
        path = cfgmod.save_config(self.directory, config)
        self._reload_config()
        return path

    def _refuse_unportable(self, focuses: list[Focus]) -> None:
        """Refuse a Focus named now whose results folder Windows cannot make
        (:func:`focus.folder_problem`). A Focus the config already declares is
        not named now, and stays as it is."""
        try:
            declared = {f.name for f in self.declared_focuses()}
        except ValueError:
            declared = set()
        for focus in focuses:
            if focus.name in declared:
                continue
            problem = focusmod.folder_problem(focus, self.focus_dir(focus))
            if problem:
                raise ExperimentError(problem)

    def materialize_focuses(self) -> bool:
        """Write the Focuses this experiment *implicitly* has into its config.

        ``Unfiltered`` and a migrated ``Interaction`` are materialised on first
        use, so they can be seen and renamed, and so a later re-sort of the
        Design sheet cannot move a Reference Level.

        Decided against the file as it is now: a ``focuses:`` block written
        since this experiment was loaded (by hand, say, while the Hub held
        it) is the declaration, and is read rather than replaced by the
        ``Unfiltered`` the loaded copy implies. Returns whether the declared
        Focuses changed — written here, or found on disk — so a caller
        holding a Focus resolves it again.
        """
        if self.config_error or focusmod.has_focus_block(self.raw_config):
            return False
        if self._config_on_disk() != self.raw_config:
            self._reload_config()
            if focusmod.has_focus_block(self.raw_config):
                return True
        focuses = self.focuses()
        if not focuses:
            return False
        self.save_focuses([f.copy(origin="declared") for f in focuses])
        return True

    def rename_focus(self, old: str, new: str) -> Focus:
        """Rename a Focus and move its results with it.

        The directory and its name-suffixed files are renamed as part of the
        rename, so renaming through here cannot orphan anything.
        """
        new = str(new).strip()
        if not new:
            raise ExperimentError("A Focus needs a name.")
        self.materialize_focuses()
        focuses = self.focuses()
        target = next((f for f in focuses if f.name == old), None)
        if target is None:
            raise ExperimentError(f"{self.name} has no Focus named {old!r}.")
        renamed = target.copy(name=new)
        if any(f.slug.casefold() == renamed.slug.casefold()
               for f in focuses if f.name != old):
            raise ExperimentError(f"Another Focus already writes to "
                                  f"analysis/{renamed.slug}/.")
        ## Before anything moves: the results would land in that folder.
        self._refuse_unportable([renamed])
        old_dir, new_dir = self.focus_dir(target), self.focus_dir(renamed)
        ## Compared as text: a Windows path equals itself in other capitals,
        ## and `males` → `Males` must still rename the folder and its files.
        if old_dir.is_dir() and str(old_dir) != str(new_dir):
            if new_dir.exists() and not _same_directory(old_dir, new_dir):
                raise ExperimentError(f"analysis/{renamed.slug}/ already exists; "
                                      f"delete or adopt it first.")
            self._move_results(old_dir, target.slug, renamed)
        self.save_focuses([renamed if f.name == old else f for f in focuses])
        if self.active_focus == old:
            self.active_focus = new
        return renamed

    def apply_focus_edits(self, focuses: list[Focus],
                          renames: dict[str, str] | None = None) -> None:
        """Save an edited set of Focuses in one go — the Focus window's Save.

        *renames* maps each renamed Focus's old name to its new one; their
        results move with them, exactly as :meth:`rename_focus` would move
        them. A Focus left out of *focuses* is deleted, and its results become
        Orphaned Results. Nothing is written if a rename would land on results
        that already exist.
        """
        by_name = {f.name: f for f in focuses}
        self._refuse_unportable(list(focuses))      # before anything moves
        moves = []
        for old, new in (renames or {}).items():
            if old == new or new not in by_name:
                continue
            source = self.focus_dir(old)
            if not source.is_dir():
                continue
            target = by_name[new]
            if self.focus_dir(target).exists() and \
                    not _same_directory(self.focus_dir(target), source):
                raise ExperimentError(f"analysis/{target.slug}/ already exists; "
                                      f"delete or adopt it before renaming "
                                      f"{old!r} to {new!r}.")
            moves.append((source, focusmod.slugify(old), target))
        for source, old_slug, target in moves:
            if str(source) != str(self.focus_dir(target)):    # as in rename_focus
                self._move_results(source, old_slug, target)
        self.save_focuses(list(focuses))
        if self.active_focus in (renames or {}):
            self.active_focus = renames[self.active_focus]

    def repair_focus(self, name: str) -> Focus | None:
        """Rename a stale Focus's factors and levels to their close matches in
        the data file — the fix a Blocked Focus offers in the preflight.
        Returns the repaired Focus, or ``None`` when no full repair exists."""
        self.materialize_focuses()
        focuses = self.focuses()
        target = next((f for f in focuses if f.name == name), None)
        if target is None:
            raise ExperimentError(f"{self.name} has no Focus named {name!r}.")
        repaired = focusmod.repair_stale(target, self.design())
        if repaired is None:
            return None
        self.save_focuses([repaired if f.name == name else f for f in focuses])
        return repaired

    def delete_focus(self, name: str, *, results: bool = False) -> None:
        """Remove a Focus from the config.

        Its results stay on disk and are listed as **Orphaned Results** until
        adopted or deleted — unless *results*, when its ``analysis/<focus>/``
        goes with it. The last Focus is refused: an experiment needs one.
        """
        self.materialize_focuses()
        every = self.focuses()
        target = next((f for f in every if f.name == name), None)
        if target is None:
            raise ExperimentError(f"{self.name} has no Focus named {name!r}.")
        if len(every) == 1:
            raise ExperimentError("An experiment needs at least one Focus; "
                                  "create another before deleting this one.")
        self.save_focuses([f for f in every if f.name != name])
        if results and self.focus_dir(target).is_dir():
            self.delete_results(self.focus_dir(target).name)
        if self.active_focus == name:
            self.active_focus = None

    # ── results on disk ────────────────────────────────────────────────────

    def _move_results(self, source: Path, old_slug: str, focus: Focus) -> None:
        """Move a result directory to *focus*'s place, renaming the
        ``_<old>`` suffix of every file and rewriting the name in the Run
        Summary and in the stamp of the version that made them.

        The Markdown report's image directory (``report_<old>_figures/``,
        named for the report) is renamed with it and the report's image links
        rewritten, so a renamed Focus's ``report_<new>.md`` still shows its
        figures.
        """
        import json

        dest = self.focus_dir(focus)
        ## A rename, not shutil.move: both folders are in analysis/. On Windows
        ## a folder holding a file open in Excel cannot be renamed, and
        ## shutil.move then copied it and deleted what it could of the
        ## original, leaving neither Focus's results whole.
        try:
            os.rename(source, dest)
        except OSError as exc:
            raise ExperimentError(
                f"analysis/{source.name}/ could not be renamed to "
                f"analysis/{dest.name}/ ({exc.strerror or exc}). Close any of "
                f"its files open in Excel or another program, and try again."
                ) from None
        suffix = f"_{old_slug}"
        assets = f"{suffix}_figures"
        moved_assets: dict[str, str] = {}
        for path in sorted(dest.rglob("*"), key=lambda p: len(p.parts), reverse=True):
            if path.is_file() and path.stem.endswith(suffix):
                path.rename(path.with_name(
                    path.stem[: -len(suffix)] + f"_{focus.slug}" + path.suffix))
            elif path.is_dir() and path.name.endswith(assets):
                new_name = path.name[: -len(assets)] + f"_{focus.slug}_figures"
                path.rename(path.with_name(new_name))
                moved_assets[path.name] = new_name
        for report in dest.rglob("*.md"):
            try:
                text = report.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            updated = text
            for old_name, new_name in moved_assets.items():
                updated = updated.replace(f"]({old_name}/", f"]({new_name}/")
            if updated != text:
                report.write_text(updated, encoding="utf-8", newline="\n")
        from .. import made_with

        made_with.rename_focus(self.outputs(focus).made_with, focus.name)
        summary = self.outputs(focus).summary
        if summary.is_file():
            try:
                payload = json.loads(summary.read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001
                return
            record = payload.setdefault("focus", {})
            record["name"], record["slug"] = focus.name, focus.slug
            figures = payload.get("figures") or {}
            payload["figures"] = {
                k: (Path(v).stem[: -len(suffix)] + f"_{focus.slug}" + Path(v).suffix
                    if Path(v).stem.endswith(suffix) else v)
                for k, v in figures.items()}
            summary.write_text(json.dumps(payload, indent=2, default=str),
                               encoding="utf-8", newline="\n")

    def result_dirs(self) -> list[Path]:
        """Subdirectories of ``analysis/`` that hold a Focus's results."""
        if not self.analysis_dir.is_dir():
            return []
        return sorted(d for d in self.analysis_dir.iterdir()
                      if d.is_dir() and d.name not in LEGACY_RESULT_NAMES)

    def orphaned_results(self) -> list[str]:
        """Result directories no declared Focus names — left by a hand rename
        in the YAML or a deleted Focus. Never bound into a report."""
        taken = {f.slug for f in self.focuses()}
        return [d.name for d in self.result_dirs() if d.name not in taken]

    def legacy_results(self) -> list[Path]:
        """Pre-Focus outputs in bare ``analysis/``. Shown as not analysed and
        offered for deletion, never adopted: they record no definition, so
        adopting them would vouch for a slice nobody can check."""
        if not self.analysis_dir.is_dir():
            return []
        out = [self.analysis_dir / n for n in LEGACY_RESULT_NAMES
               if (self.analysis_dir / n).exists()]
        out += sorted(p for p in self.analysis_dir.glob("*_report.pdf"))
        return out

    def adopt_orphan(self, directory_name: str, focus_name: str) -> None:
        """Make an orphaned result directory a declared Focus's results.

        Only into a Focus with no results of its own; what is adopted is then
        judged like any other result — Out of Date if its recorded definition
        differs from the Focus it now belongs to.
        """
        source = self.analysis_dir / directory_name
        if not source.is_dir():
            raise ExperimentError(f"analysis/{directory_name}/ does not exist.")
        focus = self.focus(focus_name)
        if self.focus_dir(focus).exists() and \
                not _same_directory(self.focus_dir(focus), source):
            raise ExperimentError(f"Focus {focus_name!r} already has results.")
        self._move_results(source, directory_name, focus)

    def delete_results(self, directory_name: str | None = None) -> None:
        """Delete an orphaned result directory, or (``None``) the pre-Focus
        legacy results."""
        if directory_name is None:
            for path in self.legacy_results():
                if path.is_dir():
                    shutil.rmtree(path)
                else:
                    path.unlink()
            return
        target = self.analysis_dir / directory_name
        if target.resolve().parent != self.analysis_dir.resolve():
            raise ExperimentError(f"{directory_name!r} is not a result directory.")
        if target.is_dir():
            shutil.rmtree(target)

    # ── configuration ──────────────────────────────────────────────────────

    @property
    def exclusion_group(self) -> str | None:
        return cfgmod.exclusion_group(self.config)

    def excluded_chambers(self, *, strict: bool = False) -> set:
        """The active Exclusion Group's chambers. *strict* (a run): an
        exclusion file that cannot be read is an :class:`ExperimentError`
        naming it, never an empty group; a listing surface gets the empty
        set and goes on answering."""
        from .. import exclusions

        group = self.exclusion_group
        if not group:
            return set()
        try:
            return exclusions.chambers_for_group(self.directory, group,
                                                 strict=strict)
        except exclusions.ExclusionsUnreadable as exc:
            raise ExperimentError(f"{self.name}: {exc}") from None

    def all_excluded_chambers(self) -> set:
        """The Exclusion Group's chambers plus the workbook's ChamberFlags —
        everything a run removes."""
        excluded = set(self.excluded_chambers())
        try:
            path = self.data_file()
        except ExperimentError:
            return excluded
        if path.suffix.lower() == ".xlsx":
            from .. import data_loader

            excluded |= set(data_loader.load_chamber_flags(path))
        return excluded

    def omitted(self, kind: str) -> frozenset[str]:
        """The analysis or plot ids every run of this experiment leaves out."""
        return cfgmod.omitted(self.config, kind)

    def set_included(self, kind: str, item_id: str, included: bool) -> None:
        """Tick or untick one analysis or plot: written to ``omit:``, so the
        Hub, a script and a Batch Run all leave out the same things."""
        if kind not in cfgmod.OMIT_KINDS:
            raise ValueError(f"Unknown omit kind {kind!r}.")
        self._require_config()
        ## The file as it is now, for the selection as much as for the rest:
        ## a box unticked by hand since loading stays unticked.
        config = cfgmod.load_config(self.directory)
        left_out = set(cfgmod.omitted(cfgmod.merge_defaults(config, self.defaults),
                                      kind))
        if included:
            left_out.discard(item_id)
        else:
            left_out.add(item_id)
        section = config.get("omit") if isinstance(config.get("omit"), dict) else {}
        inherited = (self.defaults.get("omit") or {}) if isinstance(
            self.defaults.get("omit"), dict) else {}
        ## An empty list is kept only when it overrides a Project default —
        ## otherwise a config nobody narrowed stays free of the block.
        if left_out or inherited.get(kind):
            section[kind] = sorted(left_out)
        else:
            section.pop(kind, None)
        if section:
            config["omit"] = section
        else:
            config.pop("omit", None)
        cfgmod.save_config(self.directory, config)
        self._reload_config()

    def scripts(self) -> list[dict]:
        """Experiment Scripts this experiment can run, one per name: the
        Project's central ``experiment_scripts:`` first, then the member's own
        ``scripts:`` that no central script shadows.

        The resolution rule (ADR-0007), applied to the listing: a name both
        sets define runs the central recipe everywhere — from a Batch Run's
        ``run_in_experiments`` and from the Hub alike — so the central one is
        the one listed. Built-ins are not included; they are resolvable by
        name only (:func:`~pysurvanalysis.script_editor.project_actions.resolve_experiment_script`).
        """
        own = cfgmod.scripts_of(self.raw_config, "scripts")
        if self.project is None:
            return own
        central = self.project.experiment_scripts()
        names = {s["name"] for s in central}
        return central + [s for s in own if s["name"] not in names]

    def validate(self) -> list[str]:
        """Config-level problems (no data is loaded)."""
        if self.config_error:
            ## Nothing else can be checked against a file that did not parse.
            return [self.config_error]
        problems = list(cfgmod.validate_config(self.config))
        if not self.has_data():
            location = self.data_location()
            if location.refusal:
                ## Say what it did look at — a referenced file, or a data/
                ## it could not list — not where it never looked.
                problems.append(f"{location.refusal}.")
            elif str(cfgmod.input_options(self.config).get("format")) == "dam":
                ## Its own config, or its Project's Data, says DAM: what is
                ## missing is the monitor files, not a workbook.
                problems.append(
                    f"No DAM monitor files (Monitor<N>.txt) in "
                    f"{self.directory.name}'s data/ folder yet."
                )
            elif str(cfgmod.input_options(self.config).get("format")) == "worm":
                problems.append(
                    f"No worm plate workbook (.xlsx) in "
                    f"{self.directory.name}'s data/ folder yet."
                )
            else:
                problems.append(
                    f"No input data file found in {self.directory.name} "
                    f"(looked in data/ and the directory root)."
                )
        else:
            problems.extend(self._worm_problems())
        return problems

    def _worm_problems(self) -> list[str]:
        """What stops a worm plate workbook being read (ADR-0018): a Day 0
        that is not a date, a row that cannot be read — said before a run,
        never guessed. And a config naming ``worm`` for data that is not
        one."""
        from .. import worm

        try:
            path = self.data_file()
        except ExperimentError:
            return []
        fmt = str(cfgmod.input_options(self.config).get("format"))
        if worm.is_workbook(path):
            return list(worm.problems(path))
        if fmt == "worm":
            return [f"`input.format: worm` (its own, or its Project's Data), but "
                    f"{path.name} is not a worm plate workbook (About, Design and "
                    f"Data sheets; Date, Plate and Dead columns in Data): put the "
                    f"workbook in its data/ folder, or change the Data."]
        return []

    # ── blocking ───────────────────────────────────────────────────────────

    def block_reasons(self, focus: Focus, data=None) -> list:
        """Why *focus* cannot run. With *data* (the slice, exclusions applied)
        the empty-cell check is exact; without it, it is estimated from the
        Design sheet so no RawData is read."""
        design = self.design()
        if data is not None:
            populated = focusmod.populated_labels(data)
        else:
            populated = focusmod.labels_after_exclusion(
                focus, design, self.all_excluded_chambers())
        return focusmod.block_reasons(focus, design, populated)

    def estimated_shape(self, focus: Focus):
        """*focus*'s Shape as the Design sheet and the active exclusions
        predict it — no RawData read, so the Hub can say before anything runs
        which analyses the Focus will be offered and which it cannot compute.
        ``None`` when the data file cannot be read."""
        design = self.try_design()
        if design is None:
            return None
        populated = focusmod.labels_after_exclusion(
            focus, design, self.all_excluded_chambers())
        return focusmod.shape_of(focus, populated, activity=self.records_activity())

    def reads_worm_workbook(self) -> bool:
        """Whether the data is a worm plate workbook (ADR-0018), whose
        OtherDead worms the run counts as :meth:`other_deaths` says."""
        from .. import worm

        try:
            return worm.is_workbook(self.data_file())
        except ExperimentError:
            return False

    def other_deaths(self) -> str:
        """How a run counts this experiment's OtherDead worms: ``death`` or
        ``censored`` — its own ``input.other_deaths`` over its Project's."""
        from .. import worm

        return worm.other_deaths_setting(
            cfgmod.input_options(self.config).get(worm.OTHER_DEATHS_KEY))

    def set_other_deaths(self, setting: str) -> None:
        """Count this experiment's OtherDead worms as *setting* in every
        future run: written to its own ``input.other_deaths``, or taken away
        when it is what the Project Defaults already say, so a later change
        to the Project still reaches it."""
        from .. import worm

        if setting not in worm.OTHER_DEATHS:
            raise ValueError(f"OtherDead worms are {' or '.join(worm.OTHER_DEATHS)} "
                             f"(got {setting!r}).")
        self._require_config()
        ## The file as it is now: writing the copy loaded earlier would undo
        ## an edit made since.
        config = cfgmod.load_config(self.directory)
        project_input = self.defaults.get("input") if isinstance(
            self.defaults.get("input"), dict) else {}
        inherited = worm.other_deaths_setting(project_input.get(worm.OTHER_DEATHS_KEY))
        section = config.get("input")
        section = dict(section) if isinstance(section, dict) else {}
        if setting == inherited:
            section.pop(worm.OTHER_DEATHS_KEY, None)
        else:
            section[worm.OTHER_DEATHS_KEY] = setting
        if section:
            config["input"] = section
        else:
            config.pop("input", None)
        cfgmod.save_config(self.directory, config)
        self._reload_config()

    def records_activity(self) -> bool:
        """Whether the data record each fly's movement — a DAM recording —
        so its Focuses are offered the activity analysis (ADR-0017)."""
        try:
            return self.data_file().is_dir()
        except ExperimentError:
            return False

    # ── loading and analysis ───────────────────────────────────────────────

    def load(self, extra_excluded: set | None = None, focus: Focus | None = None,
             *, apply_exclusions: bool = True):
        """Load the individual-level frame, exclusions applied.

        With *focus*, the frame is that Focus's slice — ``treatment``
        relabelled by its varying factors and ordered by its levels — and the
        factors returned are the varying ones. Without, it is the whole file
        with every discovered factor.

        ``apply_exclusions=False`` keeps every chamber — the Exclusion Group's
        and the workbook's ChamberFlags alike — for the QC Viewer, which must
        show a chamber to let anyone decide about it. Everything else (the
        censoring policy, the ``input:`` options) is the run's own, so a QC
        curve is the curve an analysis would use. Such a frame is returned
        only — never kept as :attr:`data`, which is the analysable slice.
        """
        from .. import data_loader

        self._require_config()
        opts = cfgmod.input_options(self.config)
        path = self.data_file()
        if str(opts.get("format")) == "dam" and not path.is_dir():
            raise ExperimentError(
                f"{self.name}: `input.format: dam`, but {path.name} is a file, not "
                f"a folder of DAM monitor files (Monitor<N>.txt).")
        from .. import worm

        if str(opts.get("format")) == "worm" and not worm.is_workbook(path):
            raise ExperimentError(
                f"{self.name}: `input.format: worm`, but {path.name} is not a worm "
                f"plate workbook (About, Design and Data sheets).")
        excluded: set = set()
        if apply_exclusions:
            excluded = (set(self.excluded_chambers(strict=True))
                        | set(extra_excluded or set()))
            if path.suffix.lower() == ".xlsx":
                excluded |= set(data_loader.load_chamber_flags(path))

        fmt = str(opts.get("format", "auto"))
        csv_format = "auto" if fmt in {"auto", "excel", "dam", "worm"} else fmt
        data, factors = data_loader.load_experiment(
            path,
            assume_censored=self.type.resolve_assume_censored(self.config),
            excluded_chambers=excluded,
            time_col=str(opts.get("time_col") or "Age"),
            event_col=str(opts.get("event_col") or "Event"),
            factor_cols=opts.get("factor_cols"),
            csv_format=csv_format,
            col_mapping=opts.get("col_mapping"),
            factor_names=opts.get("factor_names"),
            factor_levels=opts.get("factor_levels"),
            ## Every number and axis downstream is in this unit: a
            ## workbook's hours are converted as they load.
            time_unit=self.type.resolve_time_unit(self.config),
            detection=opts.get(DETECTION_KEY),
            other_deaths=opts.get(worm.OTHER_DEATHS_KEY),
        )
        if focus is not None:
            data = focusmod.apply_focus(data, focus)
            factors = list(focus.varying_factors)
        if apply_exclusions:
            self.data, self.factors = data, list(factors)
        return data, list(factors)

    def run_analysis(self, focus: Focus | str | None = None, log=None,
                     extra_excluded: set | None = None):
        """Run the battery under one Focus and write ``analysis/<focus>/``.

        *focus* defaults to the Active Focus. The implicit Focuses are written
        into the config first, so the Focus a result names is one the file
        declares. A Blocked Focus raises :class:`BlockedFocusError`.
        """
        from .. import pipeline

        self._require_config()
        if isinstance(focus, str):
            focus = self.focus(focus)
        if focus is None:
            focus = self.active()
        if focus is None:
            raise ExperimentError(f"{self.name}: no Focus could be resolved — is "
                                  f"the data file readable?")
        if self.materialize_focuses():
            focus = self.focus(focus.name)
        if self.data_location().refusal:
            ## A location the loader refuses on sight — a Referenced Data File
            ## it cannot read, a data/ it cannot list — is refused before
            ## anything is created (ADR-0013). Every other case is as it was.
            self.data_file()
        ## Read before anything is created: an exclusion file that cannot be
        ## read refuses the run rather than reading as "exclude nothing".
        excluded = set(extra_excluded or set()) | set(self.excluded_chambers(strict=True))
        self.ensure_dirs()
        result = pipeline.run_analysis(
            self.data_file(),
            output_dir=self.focus_dir(focus),
            experiment=self,
            focus=focus,
            extra_excluded_chambers=excluded,
            log=log,
        )
        self.result = result
        self.data = result.individual_data
        self.factors = list(result.factors)
        return result

    def run_all(self, log=None, extra_excluded: set | None = None,
                only: list[str] | None = None) -> dict:
        """Run every Focus (or those in *only*), continue-on-error.

        Returns ``{"results": {name: result}, "blocked": {name: reasons},
        "failed": {name: message}, "unknown": [names]}``. A Blocked Focus is
        reported, not a failure: the member just has fewer Focuses the run can
        use.
        """
        emit = log or (lambda _m: None)
        self._require_config()
        self.materialize_focuses()
        focuses = self.focuses()
        wanted = set(only or [])
        out: dict = {"results": {}, "blocked": {}, "failed": {},
                     "unknown": sorted(wanted - {f.name for f in focuses})}
        for name in out["unknown"]:
            emit(f"  Focus {name!r}: not declared here — skipped.")
        for focus in focuses:
            if wanted and focus.name not in wanted:
                continue
            try:
                out["results"][focus.name] = self.run_analysis(
                    focus, log=log, extra_excluded=extra_excluded)
            except BlockedFocusError as exc:
                out["blocked"][focus.name] = [str(r) for r in exc.reasons]
                emit(f"  Focus {focus.name!r}: BLOCKED")
                for reason in exc.reasons:
                    emit(f"    - {reason}")
            except Exception as exc:  # noqa: BLE001 - continue-on-error
                out["failed"][focus.name] = str(exc)
                emit(f"  Focus {focus.name!r}: FAILED: {exc}")
        return out

    # ── status ─────────────────────────────────────────────────────────────

    def run_inputs(self) -> dict:
        """What a run would use now, in the Run Summary's own keys — the
        other half of the **Out of Date** comparison.

        Cheap enough for every Hub refresh: the data file's hash is cached on
        its size and mtime, and nothing else reads data. A key that cannot be
        known (no data file) is simply absent, and is then not compared.
        """
        current: dict = {"omit": {kind: sorted(self.omitted(kind))
                                  for kind in cfgmod.OMIT_KINDS}}
        try:
            path = self.data_file()
        except ExperimentError:
            return current
        current["data_sha256"] = file_sha256(path)
        try:
            current["excluded_chambers"] = sorted(
                {str(focusmod.norm_chamber(c)) for c in self.all_excluded_chambers()})
        except Exception:  # noqa: BLE001 - an unreadable flag sheet is not a change
            pass
        ## Assumed censoring changes no number of a CSV cohort (already
        ## individual-level), so flipping it there is not a reason to re-run.
        if path.suffix.lower() == ".xlsx" and self._type is not None:
            current["assume_censored"] = self._type.resolve_assume_censored(self.config)
        ## Nor does the unit: a CSV's ages are never converted. A workbook's
        ## and a DAM recording's hours are, so their numbers change with it.
        dam_recording = path.is_dir()
        if (path.suffix.lower() == ".xlsx" or dam_recording) and self._type is not None:
            try:
                current["time_unit"] = self._type.resolve_time_unit(self.config)
            except ValueError:  # an unknown unit is Validate YAMLs' to name
                pass
        if dam_recording:
            ## Every death is found by these settings (ADR-0016).
            from .. import dam

            from .. import activity

            opts = cfgmod.input_options(self.config)
            current[DETECTION_KEY] = dam.detection_settings(opts.get(DETECTION_KEY))
            ## And the activity measured by these (ADR-0017).
            current[activity.ACTIVITY_KEY] = activity.settings(
                opts.get(activity.ACTIVITY_KEY))
        from .. import worm

        if worm.is_workbook(path):
            ## Counting OtherDead as deaths or censoring them changes every
            ## number (ADR-0018).
            opts = cfgmod.input_options(self.config)
            current["worm"] = {worm.OTHER_DEATHS_KEY: worm.other_deaths_setting(
                opts.get(worm.OTHER_DEATHS_KEY))}
        return current

    def focus_status(self, focus: Focus, design=None,
                     check_blocked: bool = True,
                     current: dict | None = None) -> FocusStatus:
        """A cheap, filesystem-only summary of one Focus — never re-analyses.

        *current* is :meth:`run_inputs`, passed in by :meth:`status` so it is
        worked out once per experiment rather than once per Focus.
        """
        import json

        if current is None:
            current = self.run_inputs()
        fs = FocusStatus(name=focus.name, slug=focus.slug, origin=focus.origin,
                         description=focus.describe(design))
        if check_blocked and design is not None:
            try:
                excluded = current.get("excluded_chambers")
                populated = focusmod.labels_after_exclusion(
                    focus, design,
                    excluded if excluded is not None else self.all_excluded_chambers())
                fs.blocked = tuple(str(r) for r in
                                   focusmod.block_reasons(focus, design, populated))
            except Exception:  # noqa: BLE001 - a status must still list
                pass
        path = self.outputs(focus).summary
        if not path.is_file():
            return fs
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001 - a corrupt summary reads as "not analysed"
            return fs
        fs.analyzed = True
        fs.n_total = payload.get("n_total")
        fs.n_deaths = payload.get("n_deaths")
        fs.n_censored = payload.get("n_censored")
        fs.n_treatments = payload.get("n_treatments")
        fs.analyzed_at = payload.get("analyzed_at")
        fs.n_excluded = int(payload.get("n_excluded") or 0)
        fs.shape = (payload.get("focus") or {}).get("shape")
        fs.analysed_group = payload.get("exclusion_group")
        fs.not_applicable = tuple(
            (str(item.get("action", "")), str(item.get("reason", "")))
            for item in payload.get("not_applicable") or [] if isinstance(item, dict))
        ## Out of Date = what a run would use now disagrees with what the
        ## saved run recorded: the Focus's analytic definition, the Exclusion
        ## Group and the chambers it removes, the data file's contents, the
        ## censoring policy, the selection. Compared by content, not by mtime
        ## — copying a Project between drives reorders mtimes but never the
        ## record.
        reasons = focusmod.out_of_date_reasons(
            focus, payload, self.exclusion_group, current=current, design=design)
        fs.out_of_date = bool(reasons)
        fs.out_of_date_reasons = tuple(reasons)
        return fs

    def status(self, check_blocked: bool = True) -> ExperimentStatus:
        """A cheap summary — reads the config, the Run Summaries and (cached)
        the Design sheet; never the raw census."""
        st = ExperimentStatus(name=self.name,
                              type_key=self._type.key if self._type else "?",
                              exclusion_group=self.exclusion_group)
        try:
            st.problems = tuple(self.validate())
        except Exception as exc:  # noqa: BLE001 - a broken config must still list
            st.problems = (str(exc),)
        design = self.try_design()
        if design is not None:
            st.factors = tuple(design.factors)
        try:
            focuses = self.focuses()
        except Exception:  # noqa: BLE001
            focuses = []
        current = self.run_inputs() if focuses else {}
        st.focuses = tuple(self.focus_status(f, design, check_blocked, current)
                           for f in focuses)
        try:
            st.orphaned = tuple(self.orphaned_results())
            st.legacy_results = bool(self.legacy_results())
        except OSError:
            pass
        return st
