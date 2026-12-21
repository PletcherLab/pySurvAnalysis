"""``survival_config.yaml`` — read, write, merge, validate.

The config is the authority for everything that used to be UI state: the input
format, the time/event columns, the censoring policy, the active **Exclusion
Group**, the Experiment Type, the declared **Focuses** — named slices of the
factors and levels discovered in the data file (ADR-0011) — and what a run
leaves out (``omit:``, ADR-0012). Factors themselves are never declared.

Unknown keys ride through a write untouched, so a config edited by a future
version of the app — or by hand — is never silently truncated.

One top-level key is not the analysis's at all: ``about:``, what the
recording is in a person's own words (ADR-0014, :mod:`labkit.about`).
No analysis reads it, it is never inherited, and every writer here writes the
section the file holds at that moment rather than the copy it loaded — a
catalogue that files the recording may have rewritten it since. Only
:func:`write_about` (``pysurv-config``) edits it.
"""

from __future__ import annotations

import copy
import os
from pathlib import Path
from typing import Any

import yaml

from labkit import about as about_mod

CONFIG_FILENAME = "survival_config.yaml"
PROJECT_FILENAME = "project.yaml"
BATCH_FILENAME = "batch.yaml"
SPECS_FILENAME = "plot_specs.yaml"

#: Sections merged key-by-key when a Member Experiment inherits Project
#: Defaults. Anything else is replaced wholesale by the member's value.
_DEEP_SECTIONS = ("global", "input", "exclusions", "omit")

#: What an ``omit:`` block can name: the Analysis Set and the Plot Set.
OMIT_KINDS = ("analyses", "plots")

#: Sections a member never inherits. Members rarely share factors, so an
#: inherited Focus would be a Blocked Focus in every member it does not fit,
#: and editing one would put every member's results Out of Date at once.
#: Sharing a design is the explicit *Copy Focuses from…* instead.
#: ``data_file`` names one member's own file (ADR-0013): inherited, it would
#: point every member at one file — and the classifier never honoured an
#: inherited one, so the loader and the classifier disagreed. ``about``
#: describes one recording (ADR-0014): a Project's defaults never carry one.
NEVER_INHERITED = ("focuses", "data_file", about_mod.ABOUT_KEY)

DEFAULT_INPUT: dict[str, Any] = {
    "format": "auto",          # auto | excel | long | wide | dam | worm
    "time_col": "Age",
    "event_col": "Event",
    "factor_cols": None,
    "factor_names": None,
    "col_mapping": None,
    #: Wide format without ``col_mapping``: each factor's levels, from which
    #: the loader matches column names (``Female_20x_death``) to cells.
    "factor_levels": None,
}


#: What ``input.format`` may say. ``auto`` reads a workbook, a CSV or a DAM
#: recording by what it is; ``dam`` is a folder of TriKinetics monitor files
#: (ADR-0016); ``worm`` a worm plate workbook (ADR-0018).
INPUT_FORMATS = ("auto", "excel", "long", "wide", "dam", "worm")

#: What a Project's data is, as its dialog offers it: key → label. Kept as the
#: Project Default ``input.format``, so every member that states no format of
#: its own reads its data that way (ADR-0016, amended 2026-12-19). DLife states
#: nothing: ``auto`` reads a workbook (or a table), as every Project made
#: before the choice did.
#: A worm plate workbook (ADR-0018) is ``input.format: worm``.
DATA_SOURCES = {"dlife": "DLife workbook", "dam": "DAM monitor files",
                "worm": "Worm plate workbook"}


def data_source(defaults: Any) -> str:
    """``"dam"`` when Project Defaults read DAM monitor files, ``"worm"`` when
    they read worm plate workbooks, else ``"dlife"``."""
    section = defaults.get("input") if isinstance(defaults, dict) else None
    if isinstance(section, dict) and str(section.get("format")) in DATA_SOURCES:
        return str(section.get("format"))
    return "dlife"


def with_data_source(defaults: Any, source: str) -> dict:
    """*defaults* stating *source*, and nothing else changed.

    ``dam`` writes ``input.format: dam``, ``worm`` ``input.format: worm``.
    ``dlife`` takes either away and leaves any other format as it was (a
    table's ``long``, say), so a Project saved without touching the choice is
    written as it was read.
    """
    if source not in DATA_SOURCES:
        raise ValueError(f"A Project's data is {' or '.join(DATA_SOURCES)} "
                         f"(got {source!r}).")
    out = dict(defaults) if isinstance(defaults, dict) else {}
    section = out.get("input")
    if source == "dlife" and data_source(out) == "dlife":
        return out
    section = dict(section) if isinstance(section, dict) else {}
    if source != "dlife":
        section["format"] = source
    else:
        section.pop("format", None)
    if section:
        out["input"] = section
    else:
        out.pop("input", None)
    return out


def with_other_deaths(defaults: Any, setting: str) -> dict:
    """*defaults* counting a worm plate workbook's OtherDead worms as
    *setting* says (ADR-0018): ``censored`` writes ``input.other_deaths:
    censored``; ``death``, the default, writes nothing, and takes away a
    ``censored`` there was."""
    from .. import worm

    if setting not in worm.OTHER_DEATHS:
        raise ValueError(f"OtherDead worms are {' or '.join(worm.OTHER_DEATHS)} "
                         f"(got {setting!r}).")
    out = dict(defaults) if isinstance(defaults, dict) else {}
    section = out.get("input")
    section = dict(section) if isinstance(section, dict) else {}
    if setting == worm.DEFAULT_OTHER_DEATHS:
        section.pop(worm.OTHER_DEATHS_KEY, None)
    else:
        section[worm.OTHER_DEATHS_KEY] = setting
    if section:
        out["input"] = section
    else:
        out.pop("input", None)
    return out


def config_path(directory: str | Path) -> Path:
    return Path(directory) / CONFIG_FILENAME


def is_experiment_dir(directory: str | Path) -> bool:
    """True when *directory* is an Experiment Directory (has the marker file).

    ``os.path.isfile``, not ``Path.is_file`` — the latter propagates
    ``PermissionError`` on Python 3.13, and this predicate is called over
    arbitrary trees by the recursive Batch walk. A directory nobody can read
    is "not an experiment", which the walk then reports; it must never be an
    exception out of a structural test.
    """
    return os.path.isfile(config_path(directory))


def load_config(directory: str | Path) -> dict:
    """Read a directory's ``survival_config.yaml`` (``{}`` when absent)."""
    path = config_path(directory)
    if not path.is_file():
        return {}
    return read_yaml(path)


class ConfigSyntaxError(ValueError):
    """A YAML file that cannot be parsed at all — a tab used for indentation,
    an unclosed quote, a missing colon.

    A :class:`ValueError` naming the file, the line and the problem in plain
    words, so every caller that already reports a bad value reports this too;
    ``yaml.YAMLError`` escaped all of them and could abort the Hub over one
    hand-edited file.
    """

    def __init__(self, path: Path, line: int | None, problem: str):
        self.path, self.line, self.problem = Path(path), line, problem
        where = f"{self.path.name}, line {line}" if line else self.path.name
        super().__init__(f"{where}: not valid YAML — {problem}. "
                         f"({self.path})")


def _yaml_problem(exc: yaml.YAMLError) -> tuple[int | None, str]:
    """``(line, plain message)`` from a PyYAML error.

    PyYAML's own text is a multi-line dump with a caret diagram; the first
    sentence of it ("found character '\\t' that cannot start any token") is
    the part a person can act on, and its marks are 0-based. The context
    mark, when there is one, is where the broken construct *began* — the
    line with the unclosed quote or the key missing its colon — which is
    the line to fix; the problem mark is often the line after.
    """
    mark = getattr(exc, "context_mark", None) or getattr(exc, "problem_mark", None)
    line = mark.line + 1 if mark is not None else None
    problem = getattr(exc, "problem", None) or str(exc).splitlines()[0]
    context = getattr(exc, "context", None)
    text = f"{context}, {problem}" if context else str(problem)
    if "'\\t'" in text:
        text += " (YAML indents with spaces, never tabs)"
    return line, text


class ConfigEncodingError(ValueError):
    """A YAML file whose bytes are text in neither encoding a config is read
    in. A :class:`ValueError` naming the file, like :class:`ConfigSyntaxError`,
    so every caller that reports a bad config reports this too — where a bare
    ``UnicodeDecodeError`` named no file and stopped a whole Project."""

    def __init__(self, path: Path):
        self.path = Path(path)
        super().__init__(f"{self.path.name}: cannot be read as text — it is "
                         f"neither UTF-8 nor Windows-1252. Save it again as "
                         f"UTF-8. ({self.path})")


def read_text(path: str | Path) -> str:
    """A YAML file's text: UTF-8, with or without a Byte Order Mark, else
    Windows-1252 — what Notepad on a lab PC saves a config in, so one accented
    name does not make the file unreadable (the rule ``exclusions`` applies to
    CSV). Bytes that are neither raise :class:`ConfigEncodingError`, naming
    the file, and so do bytes holding a NUL: no config has one (YAML forbids
    the character), but Windows-1252 decodes it, so a UTF-16 save — Notepad's
    "Unicode" — read as noise and was called invalid YAML instead. Every
    write is UTF-8 (:func:`write_yaml`).
    """
    p = Path(path)
    raw = p.read_bytes()
    if b"\x00" not in raw:
        for encoding in ("utf-8-sig", "cp1252"):
            try:
                return raw.decode(encoding)
            except UnicodeDecodeError:
                continue
    raise ConfigEncodingError(p)


def read_yaml(path: str | Path) -> dict:
    """Read a YAML mapping, returning ``{}`` for an empty or absent file.

    A file that is not valid YAML raises :class:`ConfigSyntaxError` (a
    ``ValueError``) naming the file and line, never ``yaml.YAMLError``; one
    that is not text, :class:`ConfigEncodingError` (:func:`read_text`).
    """
    p = Path(path)
    if not p.is_file():
        return {}
    text = read_text(p)
    try:
        data = yaml.safe_load(text) or {}
    except yaml.YAMLError as exc:
        raise ConfigSyntaxError(p, *_yaml_problem(exc)) from None
    if not isinstance(data, dict):
        raise ValueError(f"{p} must contain a YAML mapping, got {type(data).__name__}.")
    return data


def write_yaml(path: str | Path, data: dict) -> Path:
    """Write a YAML mapping, preserving key order.

    Through pyLabKit's ``atomic_write_text``: a temporary file beside it,
    then renamed over it, so a write that fails part-way (a value YAML cannot
    hold, a full disk) leaves the file as it was. A plain write emptied the
    file first, and every config, ``project.yaml`` and ``batch.yaml`` — the
    scripts in them too — is written here.
    """
    from labkit.io_utils import atomic_write_text

    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(p, lambda fh: yaml.safe_dump(
        data, fh, sort_keys=False, indent=2, default_flow_style=False,
        allow_unicode=True))
    return p.resolve()


#: :func:`save_config`'s default for ``about=``: whatever the file holds.
ABOUT_ON_DISK = object()


def save_config(directory: str | Path, config: dict, *,
                about: Any = ABOUT_ON_DISK) -> Path:
    """Write a directory's ``survival_config.yaml``.

    A config with no ``scripts:`` key at all is seeded with the default
    Experiment Script on the way out — the rule :meth:`Project.save` applies
    to ``project.yaml`` (ADR-0007), one level down: every Experiment Directory
    ships a visible, editable ``Standard analysis``, the script a Project's
    ``batch`` script runs in each member. An existing block is never touched —
    an empty list is a deliberate deletion, and re-seeding it would undo the
    user's edit. The config is updated in place so memory matches disk.

    ``about:`` is not the writer's (ADR-0014). By default the section written
    is the one the file holds **now**, read again at save time, wherever the
    *config* came from: a catalogue may have rewritten it since the writer
    loaded the file, and writing the loaded copy back would undo that. A file
    that holds none gets none. Only where there is no file yet — or one that
    cannot be read, which no writer here overwrites anyway — does *config*'s
    own ``about:`` stand. A writer that sets the section — scaffolding a
    member from another's config — passes it as *about* (``None`` for none).
    """
    if "scripts" not in config:
        from ..script_editor.project_actions import default_experiment_script

        config["scripts"] = [default_experiment_script()]
    path = config_path(directory)
    if about is ABOUT_ON_DISK:
        _keep_about_on_disk(path, config)
    elif about:
        _place_about(config, about, ())
    else:
        config.pop(about_mod.ABOUT_KEY, None)
    return write_yaml(path, config)


def _keep_about_on_disk(path: Path, config: dict) -> None:
    """Give *config* the ``about:`` the file at *path* holds now — in place,
    where the file has it — or none when the file has none."""
    if not path.is_file():
        return
    try:
        on_disk = read_yaml(path)
    except (OSError, ValueError):
        return
    if about_mod.ABOUT_KEY in on_disk:
        _place_about(config, on_disk[about_mod.ABOUT_KEY], list(on_disk))
    else:
        config.pop(about_mod.ABOUT_KEY, None)


def _place_about(config: dict, section: Any, disk_order: list) -> None:
    """Set *config*'s ``about:`` to *section*, in place. A config that has
    the key keeps it where it is. Otherwise it goes after the key that came
    before it in *disk_order* (the file's key order), or first — what the
    recording is reads before how it is analysed."""
    key = about_mod.ABOUT_KEY
    if key in config:
        config[key] = copy.deepcopy(section)
        return
    before = disk_order[:disk_order.index(key)] if key in disk_order else []
    anchor = next((k for k in reversed(before) if k in config), None)
    items = list(config.items())
    at = 0 if anchor is None else [k for k, _v in items].index(anchor) + 1
    items.insert(at, (key, copy.deepcopy(section)))
    config.clear()
    config.update(items)


def write_about(directory: str | Path, section: Any) -> Path | None:
    """Write *section* as the ``about:`` of *directory*'s config and change
    nothing else — the one writer that edits the section (``pysurv-config``).

    The rest of the file is taken as it is on disk at this moment and written
    back equal in value: ``focuses:``, ``scripts:``, ``exclusions:``,
    ``omit:``, ``global:`` and any key this version does not know. Nothing is
    seeded — a file the editor creates holds ``about:`` alone. A blank
    *section* removes the key; with no file to remove it from, nothing is
    written and ``None`` is returned. A file that cannot be read is never
    written over: its :class:`ValueError` is raised.
    """
    path = config_path(directory)
    config = read_yaml(path) if path.is_file() else None
    if config is None:
        if not section:
            return None
        config = {}
    elif not section and about_mod.ABOUT_KEY not in config:
        return path.resolve()                   # nothing to remove: untouched
    if section:
        _place_about(config, section, ())
    else:
        config.pop(about_mod.ABOUT_KEY, None)
    return write_yaml(path, config)


def merge_defaults(member: dict, defaults: dict | None) -> dict:
    """Resolve a member config against its Project's ``defaults:``.

    Project Defaults are a *seed and template*, not an authority (ADR-0001):
    anything the member states wins, and the deep sections merge key-by-key so
    a member can override one setting without restating the section.
    """
    resolved = {k: copy.deepcopy(v) for k, v in (defaults or {}).items()
                if k not in NEVER_INHERITED}
    member = member or {}
    for key, value in member.items():
        if key in _DEEP_SECTIONS and isinstance(value, dict) \
                and isinstance(resolved.get(key), dict):
            merged = dict(resolved[key])
            merged.update(value)
            resolved[key] = merged
        else:
            resolved[key] = copy.deepcopy(value)
    return resolved


def input_options(config: dict) -> dict:
    """The ``input:`` section with defaults filled in."""
    opts = dict(DEFAULT_INPUT)
    section = (config or {}).get("input") or {}
    if isinstance(section, dict):
        opts.update({k: v for k, v in section.items() if v is not None
                     or k in DEFAULT_INPUT})
    return opts


def exclusion_group(config: dict) -> str | None:
    """The active Exclusion Group, or ``None`` when exclusions are off.

    The group is configuration, never UI state — the same input and config
    always give the same result, and the name is stamped on every output.
    """
    section = (config or {}).get("exclusions") or {}
    if not isinstance(section, dict):
        return None
    group = section.get("group")
    if group is None or str(group).strip() == "":
        return None
    return str(group).strip()


def omitted(config: dict, kind: str) -> frozenset[str]:
    """The analysis or plot ids (*kind* ``"analyses"`` or ``"plots"``) a run
    leaves out — the boxes unticked in the Hub.

    Stored as what is left *out*, so an untouched config runs everything and
    an analysis added by a later version is included until someone unticks it.
    """
    section = (config or {}).get("omit") or {}
    if not isinstance(section, dict):
        return frozenset()
    items = section.get(kind) or []
    if isinstance(items, str):
        items = [items]
    if not isinstance(items, list):
        return frozenset()
    return frozenset(str(i).strip() for i in items if str(i).strip())


def validate_omit_block(config: dict) -> list[str]:
    from ..experiment_types.base import ALL_ANALYSIS_DEFS, ALL_PLOT_DEFS

    section = (config or {}).get("omit")
    if section is None:
        return []
    if not isinstance(section, dict):
        return ["`omit:` must be a mapping, e.g. `{analyses: [parametric_aft]}`."]
    known = {"analyses": [a.id for a in ALL_ANALYSIS_DEFS],
             "plots": [p.id for p in ALL_PLOT_DEFS]}
    problems: list[str] = []
    for kind, items in section.items():
        if kind not in known:
            problems.append(f"`omit.{kind}` is not something a run can leave out "
                            f"(use {' or '.join(OMIT_KINDS)}).")
            continue
        if items is not None and not isinstance(items, (list, str)):
            problems.append(f"`omit.{kind}` must be a list of ids.")
            continue
        ## A misspelt id leaves nothing out — the run then includes what the
        ## user meant to drop, and nothing on screen says why.
        for item in sorted(omitted(config, kind) - set(known[kind])):
            problems.append(f"`omit.{kind}` names {item!r}, which no run "
                            f"produces. Known: {', '.join(known[kind])}.")
    return problems


def validate_input_block(config: dict) -> list[str]:
    """Problems with the wide-format keys of ``input:`` — no data is read.

    A wide CSV needs its two factor names and one way to tell which cell
    each column holds: ``col_mapping`` (explicit), or ``factor_levels``, from
    which the loader matches column names. Checked here so a typo is a
    Validate YAMLs line rather than a load failure mid-run.
    """
    opts = input_options(config)
    problems: list[str] = []
    names = opts.get("factor_names")
    names_bad = names is not None and (
        not isinstance(names, list)
        or not all(isinstance(n, str) and n.strip() for n in names))
    if names_bad:
        problems.append("`input.factor_names` must be a list of factor names, "
                        "e.g. `[Sex, Density]`.")
        names = None
    levels = opts.get("factor_levels")
    if levels is not None:
        if not isinstance(levels, dict):
            problems.append("`input.factor_levels` must map each factor to its "
                            "levels, e.g. `{Sex: [F, M], Density: [20x, 40x]}`.")
        else:
            for factor, values in levels.items():
                if not isinstance(values, list) or not values:
                    problems.append(f"`input.factor_levels.{factor}` must be a "
                                    f"non-empty list of levels.")
                elif len({str(v) for v in values}) != len(values):
                    problems.append(f"`input.factor_levels.{factor}` lists a "
                                    f"level twice.")
            if names is None:
                if not names_bad:
                    problems.append("`input.factor_levels` needs "
                                    "`input.factor_names` to say which factor "
                                    "is which.")
            elif {str(f) for f in levels} != set(names):
                problems.append(f"`input.factor_levels` must give levels for "
                                f"exactly the factors in `input.factor_names` "
                                f"({', '.join(names)}).")
    mapping = opts.get("col_mapping")
    if mapping is not None and not isinstance(mapping, list):
        problems.append("`input.col_mapping` must be a list of "
                        "`{column, factor1_level, factor2_level, event}` entries.")
    if str(opts.get("format")) == "wide":
        if names is not None and len(names) != 2:
            problems.append("`input.factor_names` must name exactly two factors "
                            "for the wide format.")
        elif names is None and not names_bad:
            problems.append("`input.format: wide` needs `input.factor_names` "
                            "(the two factor names).")
        if mapping is None and levels is None:
            problems.append("`input.format: wide` needs `input.col_mapping` or "
                            "`input.factor_levels` to say which cell each "
                            "column holds.")
    return problems


def config_warnings(config: dict, directory: str | Path | None = None, *,
                    defaults: dict | None = None) -> list[str]:
    """What works but is fragile — a separate channel from
    :func:`validate_config`, whose problems stop a run.

    A ``data_file:`` written as an absolute path (it breaks when the folders
    move, or are opened from a computer that mounts the share elsewhere) or
    with backslashes (a separator only on Windows). Both still load where
    they were written; neither is ever fatal (ADR-0013).

    Anything odd in ``about:`` (:func:`about_warnings`), checked against the
    factors and levels of the data file in *directory* when one is given.
    No analysis reads the section, so nothing in it is more than advice.
    """
    return _data_file_warnings(config) + about_warnings(config, directory,
                                                        defaults=defaults)


def _data_file_warnings(config: dict) -> list[str]:
    value = (config or {}).get("data_file") if isinstance(config, dict) else None
    if not value or not isinstance(value, str):
        return []
    from pathlib import PureWindowsPath

    warnings: list[str] = []
    if os.path.isabs(value) or PureWindowsPath(value).is_absolute():
        warnings.append(
            f"`data_file: {value}` is an absolute path — it works, but not "
            f"once the folders move or are opened from another computer. "
            f"Write it relative to the experiment directory.")
    if "\\" in value:
        warnings.append(
            f"`data_file: {value}` uses backslashes, which are a separator "
            f"only on Windows — write forward slashes.")
    return warnings


def about_warnings(config: dict, directory: str | Path | None = None, *,
                   defaults: dict | None = None) -> list[str]:
    """What is odd about *config*'s ``about:`` (ADR-0014): a field of the
    wrong type, an unknown factor kind, a title over 60 characters, and —
    when *directory*'s data file can be read — a factor or level that file
    does not have. Never an error: nothing in the section may stop a load, a
    save or a run, and that holds for a check that fails, too.

    The data file is found and read the way the classifier reads it
    (:func:`layout.folder_design`), never by constructing an Experiment,
    which would create ``analysis/`` and ``qc/``. A config without the key
    reads nothing. Without a readable file the section is checked on its
    own: its factors and levels are taken as declared.
    """
    section = config.get(about_mod.ABOUT_KEY) if isinstance(config, dict) else None
    if section is None:
        return []
    declared = None
    try:
        if directory is not None and _describes_factors(section):
            from . import layout

            design = layout.folder_design(
                directory, config,
                input_opts=input_options(merge_defaults(config, defaults)))
            if design is not None:
                declared = {str(f): list(design.levels.get(f, ()))
                            for f in design.factors}
    except Exception:  # noqa: BLE001 — checked without the design instead
        declared = None
    return check_about(section, declared)


def check_about(section: Any, declared: dict | None = None) -> list[str]:
    """:func:`about.about_problems` for *section*, in this package's words.

    *declared* is the data file's ``{factor: [levels]}``; ``None`` when it is
    unknown, and then the section is checked on its own — its factors and
    levels taken as declared, so none is called undeclared. A check that
    fails is one more warning, never an exception.
    """
    if section is None:
        return []
    try:
        if declared is None:
            declared = _declared_by(section)
        problems = about_mod.about_problems(section, declared)
    except Exception as err:  # noqa: BLE001 — nothing in about: may stop a load
        return [f"{about_mod.ABOUT_KEY}: could not be checked "
                f"({type(err).__name__}: {err})"]
    return [_in_our_words(message) for _where, message in problems]


def _describes_factors(section: Any) -> bool:
    return isinstance(section, dict) and section.get(about_mod.FACTORS_KEY) is not None


def _declared_by(section: Any) -> dict:
    """The factors and levels *section* describes, as if a design declared
    them: what the section is checked against when the data file cannot be
    read, so a check without the design never calls a factor undeclared."""
    raw = section.get(about_mod.FACTORS_KEY) if isinstance(section, dict) else None
    if not isinstance(raw, dict):
        return {}
    return {name: (list(body["levels"]) if isinstance(body.get("levels"), dict) else [])
            for name, body in raw.items() if isinstance(body, dict)}


def _in_our_words(message: str) -> str:
    """A line of the mirrored module, in this package's language: factors and
    levels are the data file's here, never declared in a config."""
    message = message.replace(
        "which experimental_design_factors does not declare",
        "which is not a factor of the data file")
    head, sep, factor = message.rpartition(", which ")
    if sep and " describes level " in head and factor.endswith(" does not declare"):
        factor = factor[:-len(" does not declare")]
        return f"{head}, which is not a level of {factor} in the data file"
    return message


#: The closing words of a :func:`about_mod.meaning_spread` line. True of
#: pyflic, which pools members' levels by name; false here (ADR-0001). Its
#: line for members of different genotypes closes with
#: ``about_mod.POOLED_GENOTYPES``, left out here too.
_POOLED = "; the pooled results treat them as one level"


def about_spread(abouts: dict[str, Any]) -> list[str]:
    """Where Member Experiments describe one factor's kind or one level
    differently in ``about:`` — *abouts* is each member's section by name.
    Worth a word, because members' Focus sections sit side by side in the
    Project Report under the same level names; never an error. A comparison
    that fails is one more line, never an exception."""
    try:
        lines = about_mod.meaning_spread(
            {name: about_mod.read_about({about_mod.ABOUT_KEY: section})
             for name, section in abouts.items()})
    except Exception as err:  # noqa: BLE001 — nothing in about: may stop a load
        return [f"{about_mod.ABOUT_KEY}: the members' descriptions could not be "
                f"compared ({type(err).__name__}: {err})"]
    out = []
    for line in lines:
        for pooled in (_POOLED, about_mod.POOLED_GENOTYPES):
            if line.endswith(pooled):
                line = line[:-len(pooled)]
        out.append(line)
    return out


def scripts_of(config: dict, key: str = "scripts") -> list[dict]:
    """The saved step lists under *key* (``[]`` when absent or malformed)."""
    scripts = (config or {}).get(key) or []
    if not isinstance(scripts, list):
        return []
    return [s for s in scripts if isinstance(s, dict) and s.get("name")]


def validate_config(config: dict) -> list[str]:
    """Problems with a resolved config, type-specific checks included."""
    from ..experiment_types import type_for_config

    problems: list[str] = []
    if not isinstance(config, dict):
        return ["Config must be a YAML mapping."]

    try:
        exp_type = type_for_config(config)
    except ValueError as exc:
        return [str(exc)]

    fmt = input_options(config).get("format", "auto")
    if fmt not in INPUT_FORMATS:
        problems.append(
            f"`input.format` must be auto, excel, long, wide, worm or dam "
            f"(got {fmt!r})."
        )
    problems.extend(validate_input_block(config))
    from .. import dam

    problems.extend(dam.detection_problems(
        input_options(config).get(dam.DETECTION_KEY)))
    from .. import activity

    problems.extend(activity.problems(input_options(config).get(activity.ACTIVITY_KEY)))
    from .. import worm

    problems.extend(worm.other_deaths_problems(
        input_options(config).get(worm.OTHER_DEATHS_KEY)))
    section = config.get("exclusions")
    if section is not None and not isinstance(section, dict):
        problems.append("`exclusions:` must be a mapping, e.g. `{group: default}`.")

    from .focus import validate_focus_block

    problems.extend(validate_focus_block(config))
    problems.extend(validate_omit_block(config))
    problems.extend(exp_type.validate_config(config))
    return problems
