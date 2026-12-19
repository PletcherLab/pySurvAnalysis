"""DAM recordings (ADR-0016): TriKinetics monitor files read as survival data —
the reader, death detection by the lab's R rule, the design file, and a DAM
member analysed end to end."""

from __future__ import annotations

import json

import numpy as np
import pytest

from pysurvanalysis import dam, data_loader
from pysurvanalysis.domain import SurvivalExperiment, config as cfgmod, layout
from pysurvanalysis.domain import experiment as experiment_mod
from pysurvanalysis.domain import upgrade
from pysurvanalysis.exclusions import normalize_chamber
from pysurvanalysis.experiment_types import get_type

from tests.dam_fixtures import (
    N_READINGS,
    TUBES,
    fly,
    last_movement,
    write_monitor,
    write_recording,
)

HOUR = 60                                   # one-minute readings per hour


def _member(directory, *, type_key="starvation", input_=None, **recording):
    write_recording(directory / "data", **recording)
    config = get_type(type_key).scaffold_config()
    config["input"] = {"format": "dam", **(input_ or {})}
    cfgmod.save_config(directory, config)
    return directory


# ---------------------------------------------------------------------------
# the R rule
# ---------------------------------------------------------------------------

def test_the_window_is_centred_as_zoo_centres_it():
    """``rollapply(x, w, sum, partial=TRUE)``, worked by hand: width 4 takes
    one reading before and two after, width 3 one and one, cut at the ends."""
    x = np.array([0, 1, 1, 0, 0, 1, 0, 0], dtype=bool)
    assert dam.rolling_counts(x, 4).tolist() == [2, 2, 2, 2, 1, 1, 1, 0]
    assert dam.rolling_counts(x, 3).tolist() == [1, 2, 2, 1, 1, 1, 1, 0]
    assert dam.rolling_counts(x, 1).tolist() == x.astype(int).tolist()


def test_six_hours_of_one_minute_readings_is_a_window_of_360():
    assert dam.window_readings(6, 1 / 60) == 360
    assert dam.window_readings(6, 5 / 60) == 72
    assert dam.window_readings(0.001, 1) == 1


def test_a_fly_dies_at_its_last_busy_reading_with_movement():
    hours = np.arange(N_READINGS) / HOUR
    fate = dam.detect_death(fly(N_READINGS, 1200), hours)
    assert fate == dam.Fate(dam.DEAD, 1200 / HOUR)
    ## A last movement that is not on a reading of its own is the one before.
    fate = dam.detect_death(fly(N_READINGS, 1201), hours)
    assert fate.hours == 1200 / HOUR


def test_a_lone_twitch_after_death_is_not_life():
    hours = np.arange(N_READINGS) / HOUR
    counts = fly(N_READINGS, 900)
    counts[2500] = 4                                   # one count, long after
    assert dam.detect_death(counts, hours) == dam.Fate(dam.DEAD, 900 / HOUR)


def test_a_fly_moving_at_the_end_is_censored_there():
    hours = np.arange(N_READINGS) / HOUR
    fate = dam.detect_death(fly(N_READINGS), hours)
    assert fate == dam.Fate(dam.CENSORED, hours[-1])


def test_more_than_the_threshold_is_alive_and_the_threshold_itself_is_not():
    hours = np.arange(1000) / HOUR
    counts = np.zeros(1000)
    counts[[100, 110, 120]] = 1                        # three movements: not > 3
    assert dam.detect_death(counts, hours).fate == dam.NEVER_ALIVE
    counts[130] = 1                                    # four
    assert dam.detect_death(counts, hours) == dam.Fate(dam.DEAD, 130 / HOUR)
    assert dam.detect_death(counts, hours, threshold=4).fate == dam.NEVER_ALIVE


def test_a_tube_that_never_moves_was_never_alive():
    hours = np.arange(500) / HOUR
    assert dam.detect_death(np.zeros(500), hours) == dam.Fate(dam.NEVER_ALIVE)
    assert dam.detect_death([], []) == dam.Fate(dam.NEVER_ALIVE)


def test_a_shorter_window_needs_its_movements_closer_together():
    hours = np.arange(2000) / HOUR
    counts = np.zeros(2000)
    counts[0:401:50] = 1                               # one every 50 minutes
    assert dam.detect_death(counts, hours) == dam.Fate(dam.DEAD, 400 / HOUR)
    ## Two hours hold at most three of them: never busy.
    assert dam.detect_death(counts, hours, window_hours=2).fate == dam.NEVER_ALIVE


def test_alive_means_moving_at_a_busy_reading():
    """The R rule's second half: a busy window around a reading with no
    movement of its own is not the fly's last sign of life."""
    hours = np.arange(2000) / HOUR
    counts = np.zeros(2000)
    counts[[0, 100, 200, 300, 400]] = 1               # four in a window only between them
    assert dam.detect_death(counts, hours).fate == dam.NEVER_ALIVE


# ---------------------------------------------------------------------------
# a monitor's file
# ---------------------------------------------------------------------------

def test_a_monitor_file_is_read_from_its_first_status_1_reading(tmp_path):
    counts = np.zeros((120, 2), dtype=int)
    counts[::2, 0] = 1
    path = write_monitor(tmp_path / "Monitor5.txt", counts, before=30)
    reading = dam.read_monitor(path, 5)
    assert reading.counts.shape == (120, dam.CHANNELS)
    assert reading.counts[:, 0].sum() == 60
    assert reading.hours[0] == 0 and reading.hours[-1] == pytest.approx(119 / 60)
    assert reading.interval == pytest.approx(1 / 60)
    assert str(reading.start) == "2025-12-17 09:00:00"


def test_a_restart_with_no_movement_after_the_experiment_is_passed_over(tmp_path):
    counts = np.zeros((100, 1), dtype=int)
    counts[:50:3, 0] = 1
    path = write_monitor(tmp_path / "Monitor1.txt", counts, after_empty=40)
    reading = dam.read_monitor(path)
    assert len(reading.hours) == 100                   # the experiment, not the restart


def test_both_date_styles_are_read_whatever_the_language(tmp_path):
    import locale

    counts = np.ones((10, 1), dtype=int)
    dashed = dam.read_monitor(write_monitor(tmp_path / "Monitor1.txt", counts, dashes=True))
    spaced = dam.read_monitor(write_monitor(tmp_path / "Monitor2.txt", counts))
    assert dashed.start == spaced.start
    before = locale.setlocale(locale.LC_TIME)
    try:
        for name in ("de_DE.UTF-8", "fr_FR.UTF-8"):
            try:
                locale.setlocale(locale.LC_TIME, name)
                break
            except locale.Error:
                continue
        assert dam.read_monitor(tmp_path / "Monitor2.txt").start == spaced.start
    finally:
        locale.setlocale(locale.LC_TIME, before)


def test_a_file_that_is_not_a_monitor_file_is_said_to_be_one(tmp_path):
    path = tmp_path / "Monitor3.txt"
    path.write_text("1\t17 Dec 25\t09:00:00\t1\n")
    with pytest.raises(dam.DamError, match="42"):
        dam.read_monitor(path)
    counts = np.ones((5, 1), dtype=int)
    write_monitor(path, counts, before=5)
    text = path.read_text().replace("\t1\t0\t0\t0\t0\t0\t1\t", "\t51\t0\t0\t0\t0\t0\t1\t")
    path.write_text(text)
    with pytest.raises(dam.DamError, match="status 1"):
        dam.read_monitor(path)


def test_monitor_files_are_found_by_their_name(tmp_path):
    for name in ("Monitor2.txt", "monitor16.TXT", "._Monitor3.txt", "Monitor.txt",
                 "notes.txt", "Monitor4.csv"):
        (tmp_path / name).write_text("x")
    assert {n: p.name for n, p in dam.monitor_files(tmp_path).items()} == {
        2: "Monitor2.txt", 16: "monitor16.TXT"}
    assert dam.is_recording(tmp_path)
    assert not dam.is_recording(tmp_path / "Monitor2.txt")
    assert not dam.is_recording(tmp_path / "absent")


# ---------------------------------------------------------------------------
# the design file
# ---------------------------------------------------------------------------

def test_the_design_file_names_each_tube_s_levels(tmp_path):
    write_recording(tmp_path)
    design = dam.read_design(tmp_path)
    assert design.factors == {"Sex": ["m", "f"], "Genotype": ["fic", "nsyb"]}
    assert design.monitors() == [2, 16]
    assert design.tubes[(16, 5)] == ("f", "nsyb")
    assert list(design.frame().columns) == ["DAM", "Channel", "chamber", "Sex", "Genotype"]


def test_the_lab_s_older_design_file_is_read_and_dam_design_comes_first(tmp_path):
    (tmp_path / "ExpDesign.csv").write_text(
        "dam,channel,Trt,Genotype\n2,1,m_fic,fic\n2,2,m_fic,fic\n")
    assert dam.read_design(tmp_path).factors == {"Trt": ["m_fic"], "Genotype": ["fic"]}
    (tmp_path / "dam_design.csv").write_text("Monitor,Channel,Diet\n2,1,sugar\n")
    assert dam.read_design(tmp_path).factors == {"Diet": ["sugar"]}


def test_a_tube_with_every_factor_blank_is_empty_and_blank_rows_are_skipped(tmp_path):
    """A tube with no fly needs no level: a row that gives none is an empty
    tube, as is a tube with no row."""
    (tmp_path / "dam_design.csv").write_text(
        "DAM,Channel,Sex,Diet,Unnamed: 4\n2,1,m,none,\n2,2,,,\n2,3,f,sugar,\n,,,,\n")
    design = dam.read_design(tmp_path)
    assert design.factors == {"Sex": ["m", "f"], "Diet": ["none", "sugar"]}
    assert design.tubes == {(2, 1): ("m", "none"), (2, 3): ("f", "sugar")}


def test_a_tube_the_lab_marks_empty_has_no_fly_and_empty_is_no_level(tmp_path):
    """The lab writes Empty for a tube with no fly (Scott, 2026-12-19): in any
    capitals, alone or beside blanks, it marks the tube empty."""
    (tmp_path / "ExpDesign.csv").write_text(
        "DAM,Channel,Trt,Diet\n40,1,SI,none\n40,2,Empty,Empty\n40,3,EMPTY,\n"
        "40,4, empty , EMPTY\n40,5,20,sugar\n")
    design = dam.read_design(tmp_path)
    assert design.factors == {"Trt": ["SI", "20"], "Diet": ["none", "sugar"]}
    assert sorted(design.tubes) == [(40, 1), (40, 5)]


def test_empty_beside_a_level_is_refused(tmp_path):
    (tmp_path / "dam_design.csv").write_text("DAM,Channel,Trt,Sex\n2,1,Empty,m\n2,2,SI,f\n")
    with pytest.raises(dam.DamError) as caught:
        dam.read_design(tmp_path)
    assert "row 2: M2-01 reads Empty for Trt but has a level of Sex" in str(caught.value)


def test_a_level_called_empty_cannot_be_saved(tmp_path):
    design = dam.DamDesign({"Trt": ["SI", "empty"]}, {(2, 1): ("SI",)})
    assert any("level called Empty" in p for p in design.problems())
    with pytest.raises(dam.DamError, match="level called Empty"):
        dam.write_design(tmp_path, design)


def test_a_recording_with_tubes_marked_empty_runs_under_its_default_focus(tmp_path):
    member = _member(tmp_path)
    design = member / "data" / "dam_design.csv"
    with open(design, "a") as handle:
        handle.write("2,9,Empty,Empty\n2,10,empty,\n")
    result = SurvivalExperiment(member).run_analysis()
    assert set(result.individual_data["treatment"]) == {"m/fic", "m/nsyb", "f/fic", "f/nsyb"}


def test_a_fly_with_a_blank_level_is_refused_naming_the_row_and_factor(tmp_path):
    """Every fly has a level of every factor; where one does not apply, a
    level such as none says so."""
    (tmp_path / "dam_design.csv").write_text(
        "DAM,Channel,Sex,Diet,Age\n2,1,m,sugar,5\n2,2,f,,\n")
    with pytest.raises(dam.DamError) as caught:
        dam.read_design(tmp_path)
    assert "row 3: M2-02 has no level of Diet, Age" in str(caught.value)
    assert "such as none" in str(caught.value)


def test_an_empty_tube_listed_again_is_listed_twice(tmp_path):
    (tmp_path / "dam_design.csv").write_text("DAM,Channel,Sex\n2,1,\n2,1,m\n")
    with pytest.raises(dam.DamError, match="M2-01 is listed twice"):
        dam.read_design(tmp_path)


@pytest.mark.parametrize("text, words", [
    ("Monitor,Sex\n2,m\n", "Channel column"),
    ("DAM,Channel\n2,1\n", "no factor columns"),
    ("DAM,Channel,Sex\n2,33,m\n", "channels 1 to 32"),
    ("DAM,Channel,Sex\n2,x,m\n", "whole numbers"),
    ("DAM,Channel,Sex\n2,1,m\n2,1,f\n", "M2-01 is listed twice"),
    ("DAM,Channel,Sex\n", "lists no fly"),
    ("DAM,Channel,Sex\n2,1,\n", "lists no fly"),
])
def test_a_design_file_that_cannot_be_read_says_which_row(tmp_path, text, words):
    (tmp_path / "dam_design.csv").write_text(text)
    with pytest.raises(dam.DamError, match=words):
        dam.read_design(tmp_path)


def test_no_design_file_says_where_to_make_one(tmp_path):
    with pytest.raises(dam.DamError, match="Design tab"):
        dam.read_design(tmp_path)


def test_a_written_design_reads_back_the_same(tmp_path):
    design = dam.DamDesign({"Sex": ["m", "f"], "Diet": ["sugar", "yeast"]},
                           {(16, 2): ("f", "yeast"), (2, 1): ("m", "sugar"),
                            (2, 3): ("m", "sugar")})
    path = dam.write_design(tmp_path, design)
    assert path.name == "dam_design.csv"
    assert path.read_text().splitlines()[:2] == ["DAM,Channel,Sex,Diet", "2,1,m,sugar"]
    again = dam.read_design(tmp_path)
    assert again.tubes == design.tubes
    assert again.factors == {"Sex": ["m", "f"], "Diet": ["sugar", "yeast"]}


@pytest.mark.parametrize("factors, tubes, words", [
    ({"Channel": ["a"]}, {}, "cannot be called"),
    ({"Sex": ["m", ""]}, {}, "blank level"),
    ({"Sex": ["m", "m"]}, {}, "twice"),
    ({"Sex": []}, {}, "no levels"),
    ({"Sex": ["m"]}, {(2, 1): ("f",)}, "not a level of Sex"),
    ({"Sex": ["m"]}, {(2, 40): ("m",)}, "channels 1 to 32"),
    ({"Sex": ["m"], "Diet": ["none"]}, {(2, 1): ("m", None), (2, 2): ("m", None)},
     r"2 tube\(s\) hold a fly but no level of Diet \(M2-01, M2-02\)"),
])
def test_a_design_that_cannot_be_saved_is_refused(tmp_path, factors, tubes, words):
    with pytest.raises(dam.DamError, match=words):
        dam.write_design(tmp_path, dam.DamDesign(factors, tubes))
    assert not (tmp_path / "dam_design.csv").exists()


# ---------------------------------------------------------------------------
# a recording, loaded
# ---------------------------------------------------------------------------

def test_a_recording_loads_as_one_row_per_fly(tmp_path):
    write_recording(tmp_path)
    frame, factors = dam.load(tmp_path)
    assert factors == ["Sex", "Genotype"]
    assert list(frame.columns) == ["time", "event", "chamber", "treatment", "Sex", "Genotype"]
    assert len(frame) == len(TUBES) - 1                    # M2-08 never moved
    rows = frame.set_index("chamber")
    for (monitor, channel), (sex, genotype, last) in TUBES.items():
        chamber = dam.chamber_id(monitor, channel)
        if last == -1:
            assert chamber not in rows.index
            continue
        row = rows.loc[chamber]
        assert row["treatment"] == f"{sex}/{genotype}"
        if last is None:
            assert row["event"] == 0
            assert row["time"] == pytest.approx((N_READINGS - 1) / HOUR)
        else:
            assert row["event"] == 1
            assert row["time"] == pytest.approx(last_movement(last) / HOUR)
    [warning] = frame.attrs["load_warnings"]
    assert "M2-08" in warning and "never moved" in warning


def test_the_time_unit_converts_hours(tmp_path):
    write_recording(tmp_path)
    hours, _ = dam.load(tmp_path)
    days, _ = dam.load(tmp_path, time_unit="days")
    minutes, _ = dam.load(tmp_path, time_unit="minutes")
    assert days["time"].tolist() == pytest.approx((hours["time"] / 24).tolist())
    assert minutes["time"].tolist() == pytest.approx((hours["time"] * 60).tolist())


def test_excluded_tubes_are_left_out_however_they_are_typed(tmp_path):
    write_recording(tmp_path)
    frame, _ = dam.load(tmp_path, excluded_chambers={"m2-1", "M16-05"})
    assert not {"M2-01", "M16-05"} & set(frame["chamber"])
    assert len(frame) == len(TUBES) - 3


def test_the_detection_settings_change_the_deaths(tmp_path):
    write_recording(tmp_path)
    strict, _ = dam.load(tmp_path, detection={"threshold": 200})
    assert len(strict) < len(TUBES) - 1


def test_a_monitor_the_design_names_but_the_folder_lacks_is_said(tmp_path):
    write_recording(tmp_path)
    (tmp_path / "Monitor16.txt").unlink()
    with pytest.raises(dam.DamError, match="Monitor16.txt is not there"):
        dam.load(tmp_path)


def test_a_monitor_with_no_tube_in_the_design_is_said(tmp_path):
    write_recording(tmp_path, extra_monitors=[9])
    frame, _ = dam.load(tmp_path)
    assert any("Monitor9.txt" in w for w in frame.attrs["load_warnings"])


def test_the_data_loader_routes_a_recording_to_the_dam_reader(tmp_path):
    write_recording(tmp_path)
    frame, factors = data_loader.load_experiment(tmp_path, time_unit="hours",
                                                 detection={"window_hours": 6})
    assert factors == ["Sex", "Genotype"] and len(frame) == len(TUBES) - 1


def test_a_tube_id_is_canonical():
    assert dam.chamber_id(2, 5) == "M2-05"
    assert normalize_chamber("m2-5") == "M2-05"
    assert normalize_chamber(" M16 - 05 ") == "M16-05"
    assert normalize_chamber("12") == 12 and normalize_chamber("A3") == "A3"


@pytest.mark.parametrize("section, words", [
    ({"window_hours": 0}, "above 0"),
    ({"window_hours": "six"}, "above 0"),
    ({"threshold": 2.5}, "whole number"),
    ({"threshold": -1}, "whole number"),
    ({"thresold": 3}, "no setting thresold"),
    ("6 hours", "must be a mapping"),
])
def test_bad_detection_settings_are_named(section, words):
    [problem] = dam.detection_problems(section)
    assert words in problem
    assert dam.detection_settings(section) == dam.DEFAULT_DETECTION


def test_the_detection_key_is_one_key():
    assert experiment_mod.DETECTION_KEY == dam.DETECTION_KEY


# ---------------------------------------------------------------------------
# a member folder
# ---------------------------------------------------------------------------

def test_a_folder_of_monitor_files_is_one_data_location(tmp_path):
    member = tmp_path / "run1"
    write_recording(member / "data")
    (member / "data" / "notes.csv").write_text("a,b\n1,2\n")    # not a candidate
    location = layout.data_location(member)
    assert location.path == member / "data"
    assert location.candidates == (member / "data",)
    item = layout.classify(member)
    assert item.status == layout.NO_CONFIG
    assert "2 DAM monitor files in data/" in item.detail
    cfgmod.save_config(member, {"experiment_type": "starvation"})
    assert layout.classify(member).status == layout.OK


def test_a_design_file_alone_is_not_data(tmp_path):
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "dam_design.csv").write_text("DAM,Channel,Sex\n2,1,m\n")
    assert layout.data_location(tmp_path).candidates == ()


def test_data_file_may_name_a_recording_kept_elsewhere(tmp_path):
    recording = write_recording(tmp_path / "store" / "R-1" / "data")
    member = tmp_path / "project" / "run1"
    member.mkdir(parents=True)
    cfgmod.save_config(member, {"experiment_type": "starvation",
                                "data_file": "../../store/R-1/data"})
    location = layout.data_location(member)
    assert location.external and not location.problem
    assert location.path == recording.resolve()
    assert layout.classify(member).status == layout.OK
    empty = tmp_path / "store" / "empty"
    empty.mkdir()
    cfgmod.save_config(member, {"data_file": "../../store/empty"})
    location = layout.data_location(member)
    assert "DAM monitor files" in location.problem


def test_a_new_member_s_config_says_dam(tmp_path):
    write_recording(tmp_path / "data")
    config = upgrade.plan(tmp_path, "starvation").proposed_config
    assert config["input"] == {"format": "dam"}
    assert config["experiment_type"] == "starvation"


def test_the_config_accepts_dam_and_names_bad_settings(tmp_path):
    member = _member(tmp_path, input_={"death_detection": {"threshold": -2}})
    problems = SurvivalExperiment(member).validate()
    assert any("threshold" in p for p in problems)
    member = _member(tmp_path / "ok")
    assert SurvivalExperiment(member).validate() == []
    assert any("or dam" in p for p in cfgmod.validate_config({"input": {"format": "dim"}}))


def test_a_dam_member_s_design_is_its_design_file(tmp_path):
    exp = SurvivalExperiment(_member(tmp_path))
    design = exp.design()
    assert design.factors == ("Sex", "Genotype")
    assert design.levels == {"Sex": ("m", "f"), "Genotype": ("fic", "nsyb")}
    assert ("M2-08", ("m", "nsyb")) in design.chamber_cells


def test_a_dam_member_is_analysed_end_to_end(tmp_path):
    exp = SurvivalExperiment(_member(tmp_path))
    result = exp.run_analysis()
    assert len(result.individual_data) == len(TUBES) - 1
    assert result.time_unit == "hours"
    [summary] = (tmp_path / "analysis").rglob("run_summary*.json")
    payload = json.loads(summary.read_text())
    assert payload["death_detection"] == {"window_hours": 6.0, "threshold": 3}
    assert payload["time_unit"] == "hours"
    assert payload["data_sha256"]
    assert payload["n_censored"] == 1
    assert payload["min_n_per_chamber"] == 0 and payload["small_chambers"] == []
    assert any("M2-08" in w for w in payload["load_warnings"])
    [focus] = exp.status().focuses
    assert focus.analyzed and not focus.out_of_date


def test_what_makes_a_dam_result_out_of_date(tmp_path):
    member = _member(tmp_path)
    SurvivalExperiment(member).run_analysis()

    def reasons():
        [focus] = SurvivalExperiment(member).status().focuses
        return " ".join(focus.out_of_date_reasons)

    config = cfgmod.load_config(member)
    config["input"]["death_detection"] = {"window_hours": 4}
    cfgmod.save_config(member, config)
    assert "found with a 6-hour window and threshold 3" in reasons()
    assert "a 4-hour window" in reasons()

    config["input"].pop("death_detection")
    config["global"]["time_unit"] = "days"
    cfgmod.save_config(member, config)
    assert "ages in hours, config now asks for days" in reasons()

    config["global"]["time_unit"] = "hours"
    cfgmod.save_config(member, config)
    assert reasons() == ""
    with open(member / "data" / "Monitor2.txt", "a") as handle:
        handle.write("\t".join(["9999", "19 Dec 25", "09:00:00", "1"] + ["0"] * 38) + "\n")
    assert "contents changed" in reasons()


def test_an_excluded_tube_is_out_of_the_run(tmp_path):
    member = _member(tmp_path)
    (member / "qc").mkdir(exist_ok=True)
    (member / "qc" / "remove_chambers.csv").write_text("group,chamber,note\ndefault,M2-01,\n")
    config = cfgmod.load_config(member)
    config["exclusions"] = {"group": "default"}
    cfgmod.save_config(member, config)
    result = SurvivalExperiment(member).run_analysis()
    assert "M2-01" not in set(result.individual_data["chamber"])
    assert len(result.individual_data) == len(TUBES) - 2


def test_format_dam_on_a_workbook_is_refused(tmp_path):
    from tests.conftest import write_dlife_workbook

    write_dlife_workbook(tmp_path / "data" / "run.xlsx")
    cfgmod.save_config(tmp_path, {"experiment_type": "starvation",
                                  "input": {"format": "dam"}})
    with pytest.raises(experiment_mod.ExperimentError, match="not a folder of DAM"):
        SurvivalExperiment(tmp_path).load()
