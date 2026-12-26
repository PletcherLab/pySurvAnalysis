"""Which pySurv made a set of results: ``made_with_<set>.json``, the stamp beside them.

pyLabKit makes and writes it (:mod:`labkit.project.made_with`): the version and commit of
pySurv and of pyLabKit, the libraries, the settings, each raw file's SHA-256 and the
chambers left out. pySurv says here what those are for its two kinds of results, a Focus's
(beside its Run Summary) and the tests across a Project's experiments. LabData reads it
when an analysis is marked done.

It is written last of all, after the results it describes, and never stops an analysis. It
is no part of the **Out of Date** comparison, which stays the Run Summary's.
"""

from __future__ import annotations

import contextlib
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

from labkit.project import made_with as kit

from . import APP_NAME, __version__

#: What pySurv's numbers rest on beside the libraries every app names: its Cox and
#: parametric models are lifelines'.
LIBRARIES = ("lifelines",)

#: The Run Summary's keys that are settings. Its others are the data's, or results.
_SETTINGS = ("experiment_type", "assume_censored", "time_unit", "death_detection", "activity",
             "exclusion_group", "excluded_chambers", "omit", "min_n_per_chamber")


def version() -> str:
    """This pySurv as a report says it: ``pySurv 0.4.1 (commit a36f8ed)``."""
    try:
        return kit.version_text(kit.stamp(what=""))
    except Exception:  # noqa: BLE001 - a report is worth more than its version line
        return f"{APP_NAME} {__version__}"


# ---------------------------------------------------------------------------
# What a stamp says
# ---------------------------------------------------------------------------

def settings_of(summary: Mapping[str, Any]) -> dict:
    """The settings *summary* holds: a Run Summary, or what the tests across experiments
    keep of one experiment, which is in the Run Summary's own keys. The Focus is its
    definition alone; its name is in the stamp's ``what``."""
    from . import worm

    settings = {"focus": (summary.get("focus") or {}).get("definition")}
    settings.update((key, summary[key]) for key in _SETTINGS if key in summary)
    if summary.get("worm"):
        settings["worm"] = {worm.OTHER_DEATHS_KEY: summary["worm"].get(worm.OTHER_DEATHS_KEY)}
    return settings


def inputs_of(data_file: Path, prefix: str = "") -> Iterator[dict]:
    """The raw files behind *data_file*: itself, or a DAM recording's design file and
    monitor files. A generator, so a problem is met inside ``save``, which says it."""
    from . import dam

    for path in dam.recording_files(data_file) if data_file.is_dir() else [data_file]:
        yield kit.file_input(path, prefix + path.name)


def clear(path: Path) -> None:
    """Take away the stamp a run is about to replace, before its first file is written: a
    run that stops part way leaves no stamp that speaks for a mixture. One that cannot be
    removed is said when the new one is written."""
    with contextlib.suppress(OSError):
        path.unlink(missing_ok=True)


def _focus_title(name: str) -> str:
    return f"Focus {name}"


# ---------------------------------------------------------------------------
# A Focus's results
# ---------------------------------------------------------------------------

def save_focus(outputs, summary: Mapping[str, Any], data_file: Path) -> str:
    """Write the stamp of the results *outputs* (a FocusOutputs) holds, from the Run
    Summary just written. ``""``, or a sentence saying why it was not written."""
    return kit.save(
        outputs.made_with, what=_focus_title(summary["focus"].get("name")),
        settings=settings_of(summary), inputs=inputs_of(data_file),
        left_out=[f"Chamber {chamber}" for chamber in summary["excluded_chambers"]],
        libraries=LIBRARIES)


def rename_focus(path: Path, name: str) -> None:
    """The stamp at *path* belongs to the Focus called *name* now. Nothing else of it
    changes, and a stamp that cannot be rewritten does not stop the rename."""
    content = kit.read(path)
    if content is not None:
        with contextlib.suppress(OSError):
            kit.write(path, {**content, "what": _focus_title(name)})


# ---------------------------------------------------------------------------
# The tests across a Project's experiments
# ---------------------------------------------------------------------------

def save_across(path: Path, what: str, project, record: Mapping[str, Any]) -> str:
    """Write the stamp of the tests across *project*'s experiments, from the record just
    written: each tested Focus's settings in each experiment, and the data files of every
    experiment in a test, as ``<experiment>/<file>``."""
    from .domain.focus import chambers_held

    tested = {entry["focus"]: {e["experiment"]: e["inputs"] for e in entry["experiments"]}
              for entry in record["focuses"] if entry.get("experiments")}
    used = {name: inputs for experiments in tested.values()
            for name, inputs in experiments.items()}
    members = {member.name: member for member in project.members()}

    def inputs() -> Iterator[dict]:
        for name in used:
            yield from inputs_of(members[name].data_file(), f"{name}/")

    def left_out() -> Iterator[str]:
        for name, about in used.items():
            for chamber in chambers_held(members[name].try_design(),
                                         about.get("excluded_chambers")):
                yield f"Chamber {chamber} ({name})"

    return kit.save(
        path, what=what,
        settings={focus: {name: settings_of(about) for name, about in experiments.items()}
                  for focus, experiments in tested.items()},
        inputs=inputs(), left_out=left_out(), libraries=LIBRARIES)
