"""Fixes from the 2026-11-28 review of the ``labapp`` branch — each test would
have caught its bug.

Domain tests first; the few that need a window import Qt inside the test and
never wait on a modal.
"""

from __future__ import annotations

import pandas as pd

from pysurvanalysis import data_loader


# ---------------------------------------------------------------------------
# An empty cohort is an empty frame, with any number of factors
# ---------------------------------------------------------------------------

def _two_factor_census():
    design = pd.DataFrame([(1, 5, 0, "wt", "AL"), (2, 5, 0, "mut", "DR")],
                          columns=["Chamber", "SampleSize", "StartTime",
                                   "Genotype", "Diet"])
    raw = pd.DataFrame([(24, 1, 2, 0), (24, 2, 1, 0)],
                       columns=["AgeH", "Chamber", "IntDeaths", "Censored"])
    return raw, design


def test_every_chamber_excluded_is_an_empty_frame_with_two_factors_too():
    """With two factors — what a DLife workbook usually has — joining an
    empty frame's factor columns gave a frame, not a column, and setting it
    as ``treatment`` raised. One factor happened to work."""
    raw, design = _two_factor_census()
    df = data_loader.build_individual_data(raw, design, ["Genotype", "Diet"],
                                           excluded_chambers={1, 2})
    assert len(df) == 0
    assert list(df.columns) == ["time", "event", "chamber", "treatment",
                                "Genotype", "Diet"]


def test_a_lifespan_with_no_census_yet_is_an_empty_frame():
    """A workbook DLife has only just started: a Design sheet, no RawData
    rows yet."""
    raw, design = _two_factor_census()
    df = data_loader.build_individual_data(raw.iloc[0:0], design,
                                           ["Genotype", "Diet"])
    assert len(df) == 0
    assert list(df.columns) == ["time", "event", "chamber", "treatment",
                                "Genotype", "Diet"]
