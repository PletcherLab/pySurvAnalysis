"""A DAM recording's activity (ADR-0017): counts per hour while alive, the
tests across treatments, activity over time, the raster, the figures, and
how they are offered, recorded, reported and shown in the QC viewer."""

from __future__ import annotations

import json
import math
import warnings
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from pysurvanalysis import activity, dam
from pysurvanalysis.domain import SurvivalExperiment, config as cfgmod
from pysurvanalysis.domain import focus as fm
from pysurvanalysis.experiment_types import get_type

from tests.dam_fixtures import fly, write_monitor

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _tube(chamber, counts, *, fate=dam.DEAD, until=None, minutes=60,
          monitor=1, channel=1):
    """A tube read every *minutes*, its first reading at hour 0."""
    counts = np.asarray(counts, dtype=float)
    hours = np.arange(len(counts)) * minutes / 60.0
    return dam.Tube(chamber, monitor, channel, hours, counts, minutes / 60.0,
                    dam.Fate(fate, until), ())


#: The recording :func:`_recording` writes: Genotype → each fly's
#: (moves every N one-minute readings, last reading with movement or None).
FLIES = {
    "fic":  [(2, 1800), (2, 2040), (3, 2280), (2, None)],
    "nsyb": [(5, 1500), (6, 1620), (5, 1740), (4, 1860)],
}
N = 2880                                       # 48 hours of one-minute readings


def _recording(folder, *, never_alive: int = 1):
    """Monitor 1: the flies of :data:`FLIES` in channels 1, 2, …, then
    *never_alive* tubes with a fly listed that never moved."""
    counts = np.zeros((N, dam.CHANNELS), dtype=int)
    rows, channel = ["DAM,Channel,Genotype"], 0
    for genotype, flies in FLIES.items():
        for every, last in flies:
            counts[:, channel] = fly(N, last, every)
            channel += 1
            rows.append(f"1,{channel},{genotype}")
    for _ in range(never_alive):
        channel += 1
        rows.append(f"1,{channel},nsyb")
    folder.mkdir(parents=True, exist_ok=True)
    write_monitor(folder / "Monitor1.txt", counts)
    (folder / dam.DESIGN_FILENAME).write_text("\n".join(rows) + "\n")
    return folder


def _member(directory, *, type_key="starvation", activity_section=None, **kw):
    _recording(directory / "data", **kw)
    config = get_type(type_key).scaffold_config()
    config["input"] = {"format": "dam"}
    if activity_section is not None:
        config["input"]["activity"] = activity_section
    cfgmod.save_config(directory, config)
    return directory


def _outputs(member):
    [summary] = (member / "analysis").rglob("run_summary_*.json")
    return summary.parent, json.loads(summary.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------

def test_the_settings_default_to_the_first_day_in_hourly_bins():
    assert activity.settings(None) == {"windows_hours": [[0, 24]], "bin_minutes": 60,
                                       "raster_bin_minutes": 30}


def test_settings_as_written_are_kept_and_whole_numbers_stay_whole():
    found = activity.settings({"windows_hours": [[0, 12.0], [12, 24.5]],
                               "bin_minutes": 30.0})
    assert found == {"windows_hours": [[0, 12], [12, 24.5]], "bin_minutes": 30,
                     "raster_bin_minutes": 30}


def test_a_setting_that_cannot_be_used_keeps_its_default():
    found = activity.settings({"windows_hours": [[12, 0]], "bin_minutes": 0,
                               "raster_bin_minutes": "x"})
    assert found == activity.settings(None)


@pytest.mark.parametrize("section, words", [
    ({"windows": [[0, 24]]}, "has no setting windows"),
    ({"windows_hours": "0-24"}, "must be a list of [start, end] hours"),
    ({"windows_hours": []}, "must be a list of [start, end] hours"),
    ({"windows_hours": [[24, 12]]}, "each window is [start, end] in hours"),
    ({"windows_hours": [[-1, 12]]}, "start 0 or more"),
    ({"bin_minutes": 0}, "`input.activity.bin_minutes` must be a number of minutes above 0"),
    ({"raster_bin_minutes": "x"}, "`input.activity.raster_bin_minutes` must be a number"),
    ([0, 24], "`input.activity:` must be a mapping"),
])
def test_settings_that_cannot_be_used_are_named(section, words):
    assert any(words in p for p in activity.problems(section)), activity.problems(section)


def test_good_settings_and_none_have_no_problem():
    assert activity.problems(None) == []
    assert activity.problems({"windows_hours": [[0, 24], [24, 48]], "bin_minutes": 15,
                              "raster_bin_minutes": 10}) == []


def test_the_config_check_names_bad_activity_settings():
    config = {"input": {"format": "dam", "activity": {"bin_minutes": -5}}}
    assert any("input.activity.bin_minutes" in p for p in cfgmod.validate_config(config))


def test_a_window_is_named_in_hours():
    assert activity.window_name((0, 24)) == "0–24 h"
    assert activity.window_name([0.5, 12.0]) == "0.5–12 h"


# ---------------------------------------------------------------------------
# Per fly: counts per hour while alive
# ---------------------------------------------------------------------------

def test_a_fly_s_activity_counts_only_while_it_was_alive():
    tubes = {
        ## Hourly readings of 6 counts; dead at hour 4: readings 1–4 count.
        "dies": _tube("dies", [6] * 11, until=4.0),
        ## Censored at hour 10: readings 1–8 of the 0–8 window count.
        "lives": _tube("lives", [6] * 11, fate=dam.CENSORED, until=10.0),
        ## Alive but still: in the table at 0 counts per hour.
        "still": _tube("still", [0] * 11, fate=dam.CENSORED, until=10.0),
        "never": _tube("never", [0] * 11, fate=dam.NEVER_ALIVE),
        "elsewhere": _tube("elsewhere", [6] * 11, until=9.0),
    }
    treatments = {"dies": "a", "lives": "a", "still": "b", "never": "b"}
    table = activity.per_tube(tubes, treatments, [[0, 8]]).set_index("chamber")
    assert list(table.columns) == [c for c in activity.PER_TUBE_COLUMNS if c != "chamber"]
    assert set(table.index) == {"dies", "lives", "still"}
    assert table.loc["dies", ["counts", "hours_alive", "counts_per_hour"]].tolist() == [24, 4, 6]
    assert table.loc["lives", ["counts", "hours_alive", "counts_per_hour"]].tolist() == [48, 8, 6]
    assert table.loc["still", "counts_per_hour"] == 0
    assert table.loc["dies", "fate"] == dam.DEAD and table.loc["lives", "fate"] == dam.CENSORED
    assert set(table["window"]) == {"0–8 h"}


def test_a_fly_dead_before_a_window_is_not_in_it():
    tubes = {"early": _tube("early", [6] * 11, until=2.0)}
    table = activity.per_tube(tubes, {"early": "a"}, [[0, 4], [4, 8]])
    assert table["window"].tolist() == ["0–4 h"]
    assert table["hours_alive"].tolist() == [2]


# ---------------------------------------------------------------------------
# By treatment, and the tests
# ---------------------------------------------------------------------------

def _table(values: dict, window="0–24 h"):
    rows = [{"window": window, "treatment": t, "counts_per_hour": v}
            for t, vs in values.items() for v in vs]
    return pd.DataFrame(rows)


def test_the_summary_follows_the_focus_s_order():
    found = activity.summary(_table({"a": [1, 2, 3], "b": [4]}), ["b", "a"])
    assert found["treatment"].tolist() == ["b", "a"]
    b, a = found.to_dict("records")
    assert (a["n"], a["mean"], a["sd"], a["median"]) == (3, 2, 1, 2)
    assert a["sem"] == pytest.approx(1 / math.sqrt(3))
    assert b["n"] == 1 and math.isnan(b["sd"]) and math.isnan(b["sem"])


def test_the_tests_are_scipy_s_and_the_pairs_are_bonferroni_adjusted():
    from scipy import stats

    groups = {"a": [1.0, 2.0, 3.0, 2.5], "b": [4.0, 5.0, 6.0, 5.5], "c": [1.0, 2.0, 3.5, 2.0]}
    overall, pairs = activity.tests(_table(groups), ["a", "b", "c"])
    [row] = overall.to_dict("records")
    assert list(overall.columns) == list(activity.TESTS_COLUMNS)
    assert (row["n_treatments"], row["n_flies"]) == (3, 12)
    assert row["anova_p"] == pytest.approx(stats.f_oneway(*groups.values()).pvalue)
    assert row["kruskal_p"] == pytest.approx(stats.kruskal(*groups.values()).pvalue)
    assert list(pairs.columns) == list(activity.PAIRWISE_COLUMNS)
    assert list(zip(pairs["group1"], pairs["group2"])) == [("a", "b"), ("a", "c"), ("b", "c")]
    ab = pairs.iloc[0]
    welch = stats.ttest_ind(groups["a"], groups["b"], equal_var=False)
    assert ab["p_value"] == pytest.approx(welch.pvalue)
    assert ab["p_bonferroni"] == pytest.approx(min(1.0, 3 * welch.pvalue))
    assert ab["difference"] == pytest.approx(2.125 - 5.125)
    assert bool(ab["significant_0.05"]) == (ab["p_bonferroni"] < 0.05)


def test_a_test_the_data_cannot_support_has_no_p_and_no_warning():
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        overall, pairs = activity.tests(_table({"a": [3.0, 3.0], "b": [3.0, 3.0], "c": [7.0]}),
                                        ["a", "b", "c"])
    [row] = overall.to_dict("records")
    assert math.isnan(row["anova_p"])                       # c has one fly
    pair_c = pairs[pairs["group2"] == "c"]
    assert pair_c["p_value"].isna().all() and not pair_c["significant_0.05"].any()


def test_a_window_with_one_treatment_has_nothing_to_compare():
    overall, pairs = activity.tests(_table({"a": [1, 2, 3]}), ["a"])
    assert overall.empty and pairs.empty


# ---------------------------------------------------------------------------
# Over time, and the raster
# ---------------------------------------------------------------------------

def test_a_bin_counts_only_the_flies_alive_through_it():
    tubes = {"x1": _tube("x1", [2] * 7, until=3.0),
             "x2": _tube("x2", [4] * 7, fate=dam.CENSORED, until=6.0)}
    found = activity.over_time(tubes, {"x1": "x", "x2": "x"}, 60, ["x"])
    assert list(found.columns) == list(activity.OVER_TIME_COLUMNS)
    assert found["bin_start_hours"].tolist() == [0, 1, 2, 3, 4, 5]
    assert found["n"].tolist() == [2, 2, 2, 1, 1, 1]
    assert found["mean"].tolist() == [3, 3, 3, 4, 4, 4]
    assert found["sem"].iloc[0] == pytest.approx(1.0)       # sd √2 over √2
    assert math.isnan(found["sem"].iloc[3])


def test_a_wider_bin_is_counts_per_hour_over_its_width():
    tubes = {"x1": _tube("x1", [2] * 7, until=3.0),
             "x2": _tube("x2", [4] * 7, fate=dam.CENSORED, until=6.0)}
    found = activity.over_time(tubes, {"x1": "x", "x2": "x"}, 120, ["x"])
    assert found["bin_end_hours"].tolist() == [2, 4, 6]
    assert found["n"].tolist() == [2, 1, 1]
    assert found["mean"].tolist() == [3, 4, 4]


def test_the_raster_is_blank_from_a_fly_s_death_and_kept_for_one_censored():
    tubes = {"dead": _tube("dead", [1, 2, 3, 4, 5, 6, 7], until=3.0),
             "kept": _tube("kept", [1] * 7, fate=dam.CENSORED, until=6.0)}
    edges, matrix = activity.raster(tubes, ["kept", "dead"], 60)
    assert edges.tolist() == [0, 1, 2, 3, 4, 5, 6]
    assert matrix[0].tolist() == [1] * 6
    assert matrix[1, :3].tolist() == [2, 3, 4] and np.isnan(matrix[1, 3:]).all()


def test_the_raster_ranks_flies_longest_lived_first():
    tubes = {"a": _tube("a", [1] * 5, until=2.0, channel=1),
             "b": _tube("b", [1] * 5, until=4.0, channel=2),
             "c": _tube("c", [1] * 5, until=2.0, channel=3)}
    assert activity.lifespan_order(tubes, ["c", "a", "b"]) == ["b", "a", "c"]


# ---------------------------------------------------------------------------
# A DAM member's run
# ---------------------------------------------------------------------------

def test_a_dam_run_measures_activity_and_writes_its_tables(tmp_path):
    member = _member(tmp_path)
    result = SurvivalExperiment(member).run_analysis()
    root, payload = _outputs(member)
    slug = root.name
    ## Moving every 2, 2, 3, 2 readings, and 5, 6, 5, 4: 30, 30, 20, 30
    ## counts an hour against 12, 10, 12, 15.
    per_fly = pd.read_csv(root / "data_output" / f"activity_per_fly_{slug}.csv")
    assert per_fly["chamber"].tolist() == [f"M1-0{i}" for i in range(1, 9)]
    assert per_fly["counts_per_hour"].tolist() == [30, 30, 20, 30, 12, 10, 12, 15]
    summary = pd.read_csv(root / "statistics" / f"activity_summary_{slug}.csv")
    assert summary["mean"].tolist() == [27.5, 12.25]
    for stem in ("activity_tests", "activity_pairwise"):
        assert (root / "statistics" / f"{stem}_{slug}.csv").is_file()
    assert (root / "data_output" / f"activity_over_time_{slug}.csv").is_file()
    assert payload["activity"] == activity.settings(None)
    [tested] = payload["activity_tests"]
    assert tested["window"] == "0–24 h" and tested["n_flies"] == 8
    assert 0 < tested["anova_p"] < 0.01
    for plot_id in ("tube_traces", "activity_raster", "activity_over_time",
                    "activity_by_treatment"):
        assert plot_id in payload["figures"], plot_id
        assert (root / "plots" / payload["figures"][plot_id]).is_file()
    assert result.activity is not None and len(result.activity.per_tube) == 8


def test_an_untestable_window_is_null_in_the_run_summary(tmp_path):
    member = _member(tmp_path, activity_section={"windows_hours": [[0, 24], [40, 48]]})
    SurvivalExperiment(member).run_analysis()
    _root, payload = _outputs(member)
    text = (_root / f"run_summary_{_root.name}.json").read_text(encoding="utf-8")
    assert "NaN" not in text
    windows = {t["window"]: t for t in payload["activity_tests"]}
    ## 40–48 h: only the censored fic fly is alive, so nothing to compare.
    assert set(windows) == {"0–24 h"}


def test_leaving_the_analysis_out_keeps_the_figures_that_need_no_test(tmp_path):
    member = _member(tmp_path)
    SurvivalExperiment(member).run_analysis()
    config = cfgmod.load_config(member)
    config["omit"] = {"analyses": ["activity"]}
    cfgmod.save_config(member, config)
    assert cfgmod.validate_omit_block(config) == []
    SurvivalExperiment(member).run_analysis()
    root, payload = _outputs(member)
    assert "activity_tests" not in payload
    assert not list((root / "statistics").glob("activity_*"))
    assert not list((root / "data_output").glob("activity_*"))
    assert {"activity_raster", "activity_over_time", "tube_traces"} <= set(payload["figures"])
    assert "activity_by_treatment" not in payload["figures"]
    left_out = {entry["id"] for entry in payload["left_out"]}
    assert {"activity", "activity_by_treatment"} <= left_out


def test_what_makes_a_dam_run_s_activity_out_of_date(tmp_path):
    member = _member(tmp_path)
    SurvivalExperiment(member).run_analysis()

    def reasons():
        [focus] = SurvivalExperiment(member).status().focuses
        return " ".join(focus.out_of_date_reasons)

    assert reasons() == ""
    config = cfgmod.load_config(member)
    config["input"]["activity"] = {"windows_hours": [[0, 12], [12, 24]]}
    cfgmod.save_config(member, config)
    assert ("activity was measured over 0–24 h in 60-minute bins (raster 30 minutes), "
            "config now asks for over 0–12 h, 12–24 h") in reasons()

    config["input"].pop("activity")
    cfgmod.save_config(member, config)
    assert reasons() == ""
    root, payload = _outputs(member)
    payload.pop("activity")
    (root / f"run_summary_{root.name}.json").write_text(json.dumps(payload), encoding="utf-8")
    assert "analysed before pySurv measured a DAM recording's activity" in reasons()


# ---------------------------------------------------------------------------
# Offered only for data that record movement
# ---------------------------------------------------------------------------

ACTIVITY_PLOTS = {"tube_traces", "activity_raster", "activity_over_time",
                  "activity_by_treatment"}


@pytest.mark.parametrize("type_key", ["standard_lifespan", "starvation"])
def test_activity_is_offered_only_for_a_recording_of_movement(type_key):
    exp_type = get_type(type_key)
    focus = fm.Focus("G", {"Genotype": ["a", "b"]})
    lifespan = fm.shape_of(focus, ["a", "b"])
    recording = fm.shape_of(focus, ["a", "b"], activity=True)

    assert not ACTIVITY_PLOTS & {p.id for p in exp_type.plot_set_for(lifespan)}
    assert "activity" not in {a.id for a in exp_type.analysis_set_for(lifespan)}
    ## Not even named as not offered: no Focus of that data could have them.
    assert not ACTIVITY_PLOTS & {p.id for p in exp_type.plots_not_offered(lifespan)}
    assert "activity" not in {a.id for a in exp_type.analyses_not_offered(lifespan)}
    assert not ACTIVITY_PLOTS & {p.id for p in exp_type.plot_set_for(None)}

    assert ACTIVITY_PLOTS <= {p.id for p in exp_type.plot_set_for(recording)}
    assert "activity" in {a.id for a in exp_type.analysis_set_for(recording)}
    relevant, why = lifespan.relevant("activity")
    assert not relevant and "DAM monitor data" in why


def test_a_single_treatment_recording_still_gets_its_activity():
    focus = fm.Focus("One", {"Genotype": ["a"]})
    shape = fm.shape_of(focus, ["a"], activity=True)
    assert shape.admits("activity")[0]


def test_a_dam_member_is_estimated_to_record_movement(tmp_path):
    member = SurvivalExperiment(_member(tmp_path))
    assert member.records_activity()
    [focus] = member.focuses()
    assert member.estimated_shape(focus).activity


def test_a_workbook_run_has_no_activity(tmp_path):
    from tests.conftest import make_experiment_dir

    directory = make_experiment_dir(tmp_path / "wb")
    exp = SurvivalExperiment(directory)
    assert not exp.records_activity()
    exp.run_analysis()
    root, payload = _outputs(directory)
    assert "activity" not in payload and "activity_tests" not in payload
    assert not ACTIVITY_PLOTS & set(payload["figures"])
    assert not list(root.rglob("activity_*"))


# ---------------------------------------------------------------------------
# The report, the Project Report's saved copy, and the QC viewer
# ---------------------------------------------------------------------------

def test_the_report_has_an_activity_section_without_the_traces(tmp_path):
    from pysurvanalysis import report_builder

    member = _member(tmp_path)
    result = SurvivalExperiment(member).run_analysis()
    text = "\n".join(str(getattr(b, "text", "")) + str(getattr(b, "title", ""))
                     for b in report_builder._section_activity(result))
    assert "Activity while alive, by treatment" in text
    assert "Treatments compared, per window" in text
    assert "while it was alive" in text and "tube_traces_" in text
    assert [s.key for s in get_type("starvation").report_sections()].count("activity") == 1


def test_the_project_report_reads_the_saved_activity(tmp_path):
    from pysurvanalysis import project_report

    member = _member(tmp_path)
    exp = SurvivalExperiment(member)
    result = exp.run_analysis()
    saved = project_report.SavedAnalysis(exp, result.focus)
    assert saved.activity_settings == activity.settings(None)
    assert saved.activity.summary["treatment"].astype(str).tolist() == ["fic", "nsyb"]
    assert len(saved.activity.tests) == 1


def test_the_project_report_of_a_workbook_has_no_activity(tmp_path):
    from pysurvanalysis import project_report
    from tests.conftest import make_experiment_dir

    exp = SurvivalExperiment(make_experiment_dir(tmp_path / "wb"))
    result = exp.run_analysis()
    saved = project_report.SavedAnalysis(exp, result.focus)
    assert saved.activity is None and saved.activity_settings is None


def test_the_qc_viewer_shows_a_recording_as_tube_traces(qapp, tmp_path):
    from pysurvanalysis.apps.qc_viewer import QcViewerWindow

    member = _member(tmp_path)
    viewer = QcViewerWindow(str(member))
    try:
        assert [viewer._tabs.tabText(i) for i in range(viewer._tabs.count())] == \
            ["fic", "nsyb", "Never alive (1)"]
        panel = viewer._panels["fic"]
        ax = next(a for a, t in panel._axes.items() if t.chamber == "M1-04")
        panel._on_move(SimpleNamespace(inaxes=ax))
        assert panel.hover.text().startswith("M1-04: alive at the last reading")
        panel._on_click(SimpleNamespace(inaxes=ax))
        assert "M1-04" in viewer._excluded
        assert ax.get_title().endswith("— excluded")
        panel._on_move(SimpleNamespace(inaxes=ax))
        assert panel.hover.text().endswith("— excluded")
        panel.toggle("M1-04")
        assert "M1-04" not in viewer._excluded
        ## The never-alive tubes are shown, not offered for exclusion.
        never = viewer._panels["(never alive)"]
        [never_ax] = never._axes
        never._on_click(SimpleNamespace(inaxes=never_ax))
        assert "M1-09" not in viewer._excluded
    finally:
        viewer._saved = set(viewer._excluded)
        viewer.close()


def test_a_left_out_activity_figure_s_old_file_is_deleted(tmp_path):
    from pysurvanalysis import plot_registry

    assert not ACTIVITY_PLOTS & set(plot_registry.available())
    assert ACTIVITY_PLOTS <= set(plot_registry.known())
    member = _member(tmp_path)
    SurvivalExperiment(member).run_analysis()
    root, payload = _outputs(member)
    traces = root / "plots" / payload["figures"]["tube_traces"]
    assert traces.is_file()
    config = cfgmod.load_config(member)
    config["omit"] = {"plots": ["tube_traces"]}
    cfgmod.save_config(member, config)
    SurvivalExperiment(member).run_analysis()
    assert not traces.exists()
