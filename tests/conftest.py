"""Shared fixtures: synthetic cohorts and scaffolded directories.

Everything here is written on the fly and small, so the structural suite runs
in seconds and never depends on a workbook that might move.

The shell's fixtures come from pyLabKit's plugin (``labkit.testing``): Qt
offscreen and pyplot on Agg, one session ``qapp``, each test's own config
folder (so the Hub's recent list never reaches the user's ``ui.json``), no AI
keys, and the excepthook put back. pySurv adds one of its own: the windows a
test leaves behind are deleted when it ends (``_delete_windows_left_behind``).
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from pysurvanalysis.domain import Project, config as cfgmod

pytest_plugins = ["labkit.testing"]


def write_cohort(path, *, factors=None, n_per_cell=25, seed=0):
    """A long-format CSV cohort with the given factor levels."""
    factors = factors or {"Genotype": ["wt", "mut"], "Treatment": ["ctrl", "drug"]}
    rng = np.random.default_rng(seed)
    names = list(factors)
    rows = []
    for i, level_a in enumerate(factors[names[0]]):
        for j, level_b in enumerate(factors[names[1]]):
            scale = 40.0 + 10.0 * i - 8.0 * j
            times = rng.gamma(shape=6.0, scale=scale / 6.0, size=n_per_cell)
            for k, t in enumerate(times):
                rows.append({
                    "Age": round(float(t), 3),
                    "Event": 0 if k % 20 == 0 else 1,   # a few censored
                    names[0]: level_a,
                    names[1]: level_b,
                })
    frame = pd.DataFrame(rows)
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(path, index=False)
    return path


def write_dlife_workbook(path, *, chambers=4, censuses=6, sample_size=20,
                         factors=("Genotype", "Treatment"), assume_censored=None,
                         drop_column=None, defined_plots=None):
    """A minimal DLife workbook: a Design sheet, a RawData census, and an
    optional PrivateData flag.

    Chamber *n*'s level of factor *i* is ``"a"`` or ``"b"`` by bit *i* of *n*,
    so four chambers cover a 2×2. *drop_column* omits one required column, for
    the validator's tests. *defined_plots* (``{name: [treatment, …]}``) writes
    a DefinedPlots sheet in the workbook's own layout: one column per plot,
    the name in row 1, treatments from row 6.
    """
    directory = Path(path).parent
    directory.mkdir(parents=True, exist_ok=True)

    design_rows = []
    for chamber in range(1, chambers + 1):
        row = {"Chamber": chamber, "SampleSize": sample_size, "StartTime": 0}
        for i, factor in enumerate(factors):
            row[factor] = ["a", "b"][(chamber >> i) & 1]
        design_rows.append(row)
    raw_rows = []
    for chamber in range(1, chambers + 1):
        for step in range(censuses):
            raw_rows.append({"AgeH": 24 * (step + 1), "Chamber": chamber,
                             "IntDeaths": 2, "Censored": 1 if step == 0 else 0})

    design = pd.DataFrame(design_rows)
    raw = pd.DataFrame(raw_rows)
    if drop_column:
        design = design.drop(columns=[drop_column], errors="ignore")
        raw = raw.drop(columns=[drop_column], errors="ignore")

    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        design.to_excel(writer, sheet_name="Design", index=False)
        raw.to_excel(writer, sheet_name="RawData", index=False)
        if assume_censored is not None:
            pd.DataFrame([{"AssumeCensored": int(assume_censored)}]).to_excel(
                writer, sheet_name="PrivateData", index=False)
    if defined_plots:
        import openpyxl

        book = openpyxl.load_workbook(path)
        sheet = book.create_sheet("DefinedPlots")
        for col, (name, labels) in enumerate(defined_plots.items(), start=1):
            sheet.cell(row=1, column=col, value=name)
            for row, label in enumerate(labels, start=6):
                sheet.cell(row=row, column=col, value=label)
        book.save(path)
    return Path(path)


#: The 2×2 Focus most fixtures declare.
FACTORIAL = "Factorial"


def make_experiment_dir(directory, *, type_key="standard_lifespan", factors=None,
                        n_per_cell=25, seed=0, exclusion_group=None,
                        minimal=False, focus=FACTORIAL, legacy=False):
    """A ready-to-analyse Experiment Directory.

    The config declares one 2×2 Focus named *focus* over *factors*, in their
    order (``focus=None`` declares none, leaving the implicit Unfiltered).
    ``legacy=True`` writes the pre-Focus form instead — ``experiment_type:
    interaction`` and a ``factors:`` block — for the migration tests.
    ``minimal=True`` writes the member config a Project would scaffold — no
    ``global:`` of its own, so the Project's defaults are what is under test.
    """
    from pysurvanalysis.experiment_types import get_type

    factors = factors or {"Genotype": ["wt", "mut"], "Treatment": ["ctrl", "drug"]}
    directory.mkdir(parents=True, exist_ok=True)
    write_cohort(directory / "data" / "cohort.csv", factors=factors,
                 n_per_cell=n_per_cell, seed=seed)
    config = get_type(type_key).scaffold_config(minimal=minimal)
    config["input"] = {"format": "long", "time_col": "Age", "event_col": "Event"}
    if legacy:
        config["experiment_type"] = "interaction"
        config["factors"] = factors
    elif focus:
        config["focuses"] = {focus: {"factors": factors}}
    if exclusion_group:
        config["exclusions"] = {"group": exclusion_group}
    cfgmod.save_config(directory, config)
    return directory


@pytest.fixture
def project(tmp_path):
    """A Project with two members, each declaring a 2×2 Focus; their level
    orders — and so their Reference Levels — differ."""
    root = tmp_path / "proj"
    Project.create(root, name="Test project", question="Does the drug help?")
    make_experiment_dir(root / "rep_a", seed=1, minimal=True)
    make_experiment_dir(root / "rep_b", seed=2, minimal=True,
                        factors={"Genotype": ["mut", "wt"],
                                 "Treatment": ["ctrl", "drug"]})
    return Project(root)


@pytest.fixture
def standalone(tmp_path):
    """A standalone Experiment Directory with no Project above it."""
    from pysurvanalysis.domain import SurvivalExperiment

    directory = make_experiment_dir(tmp_path / "lone", type_key="standard_lifespan")
    return SurvivalExperiment(directory)


@pytest.fixture(scope="session")
def analysed_project(tmp_path_factory):
    """A Project whose members are analysed exactly once for the whole session.

    The factorial battery (Cox + the RMST jackknife) is the slowest thing in
    the suite; sharing one run keeps the report tests fast without weakening
    what they assert.
    """
    root = tmp_path_factory.mktemp("analysed")
    Project.create(root, name="Analysed project",
                   question="Does the drug help?")
    make_experiment_dir(root / "rep_a", seed=1, minimal=True)
    make_experiment_dir(root / "rep_b", seed=2, minimal=True,
                        factors={"Genotype": ["mut", "wt"],
                                 "Treatment": ["ctrl", "drug"]})
    project = Project(root)
    results = {m.name: m.run_analysis() for m in project.members()}
    return project, results


def _top_level_windows() -> list:
    """The QApplication's top-level widgets; none when no test has used Qt."""
    if "PyQt6.QtWidgets" not in sys.modules:
        return []
    from PyQt6.QtWidgets import QApplication

    if QApplication.instance() is None:
        return []
    return QApplication.topLevelWidgets()


@pytest.fixture(autouse=True)
def _delete_windows_left_behind():
    """Delete the windows a test made and left, once the test is over.

    ``close()`` hides a window; it does not delete it, and the lambdas its
    signals hold keep the Python object alive, so every Hub, Focus window and
    editor a test made stayed until the QApplication went. Then PyQt deletes
    each window Python still owns *while it walks sip's table of wrapped
    objects*. Deleting a Hub runs Python code (its event filters, its slots)
    that wraps new objects, sip reorganises the table under the walk, and the
    walk reads freed memory: the suite ended in "Fatal Python error:
    Segmentation fault" after every test had passed. Deleted here, one test at
    a time, the windows go while nothing walks the table.

    Only windows Python owns and this test made: a dialog with a parent goes
    with its parent, and Qt's own (a tooltip) are Qt's. Addresses, not the
    wrappers, are remembered, so the remembering keeps nothing alive.
    """
    before = _top_level_windows()
    if before:
        from PyQt6 import sip

        known = {sip.unwrapinstance(w) for w in before}
    else:
        known = set()
    del before
    yield
    after = _top_level_windows()
    if not after:
        return
    from PyQt6 import sip
    from PyQt6.QtCore import QCoreApplication, QEvent

    left = [w for w in after
            if sip.unwrapinstance(w) not in known and sip.ispyowned(w)]
    del after
    for window in left:
        window.close()
        window.deleteLater()
    del left
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
