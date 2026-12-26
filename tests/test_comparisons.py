"""The comparisons of treatments: one K-sample log-rank test, whatever the
order of the groups, and no p-value for a comparison that could not be made
(the Lab Hub's REVIEW_FIXES_PLAN, REV-surv).

The hand-worked example. A and B, ten each: every A dies on day 2, every B on
day 5. The one individual of C leaves the experiment alive on day 1.

* Day 2: 20 at risk, 10 of them A; 10 die. A's expected deaths are 5, its
  variance 10 · 10 · 10 · 10 / (20² · 19) = 10000 / 7600 = 25/19.
* Day 5: only B is at risk, and all of it dies: nothing to compare.

So χ² = (10 − 5)² / (25/19) = 19 on 1 degree of freedom. C was never at risk
at a death, so no test of these data says anything about it.
"""

from __future__ import annotations

import itertools
import json
import shutil

import pandas as pd
import pytest
from labkit.report import model as m
from scipy import stats

from pysurvanalysis import across_experiments as across
from pysurvanalysis import plot_registry, project_report
from pysurvanalysis import report_builder as rb
from pysurvanalysis import statistics as st
from pysurvanalysis.ai import narrative
from pysurvanalysis.domain import Project, SurvivalExperiment
from pysurvanalysis.domain.focus import Focus
from pysurvanalysis.script_editor import actions

from conftest import make_experiment_dir

COULD_NOT = "could not be compared"
NO_TEST = "no test could be made"


def _frame(groups, order=None):
    """``{treatment: [(age, died, how many), …]}`` as individual data, the
    treatments in *order*."""
    rows = [{"time": float(age), "event": died, "treatment": name}
            for name, lots in groups.items()
            for age, died, count in lots for _ in range(count)]
    data = pd.DataFrame(rows)
    data["treatment"] = pd.Categorical(data["treatment"], list(order or groups),
                                       ordered=True)
    return data


#: A and B compared with each other, C with nobody.
APART = {"A": [(2, 1, 10)], "B": [(5, 1, 10)], "C": [(1, 0, 1)]}
#: Nobody can be compared with anybody: no death at all; every individual at
#: risk dies on one day; the only deaths are A's, once B has left.
NOTHING = {
    "no deaths": {"A": [(9, 0, 5)], "B": [(9, 0, 5)]},
    "all on one day": {"A": [(3, 1, 5)], "B": [(3, 1, 5)]},
    "alone at every death": {"A": [(4, 1, 3), (6, 1, 3)], "B": [(2, 0, 6)]},
}


def _ordinary(groups, n, step, census, censor_every):
    """Made by a formula, never a random generator: the same ages for ever."""
    rows = []
    for g, name in enumerate(groups):
        for i in range(n):
            age = 20 + 6 * g + (7 * i * i + 3 * i * (g + 1)) % step
            age = census * -(-age // census) if census else age + i / 100
            rows.append({"time": float(age), "event": int((i + g) % censor_every != 0),
                         "treatment": name})
    return pd.DataFrame(rows)


ORDINARY = {
    "two": _ordinary(["wt", "mut"], 40, 41, 2, 9),
    "three": _ordinary(["wt", "mut", "res"], 30, 37, 3, 7),
    "four": _ordinary(["a", "b", "c", "d"], 25, 53, 0, 5),
}

#: What d50095f, the code before this change, gave for them.
BEFORE_OMNIBUS = {
    "two": (2.0168, 0.15556532340042228, 1),
    "three": (7.5256, 0.023218771605692523, 2),
    "four": (10.1275, 0.017512764036226258, 3),
}
BEFORE_PAIRS = {
    ("two", "logrank"): [("wt", "mut", 2.0168, 0.15556532340042217, 0.15556532340042217)],
    ("two", "gehan"): [("wt", "mut", 0.5545, 0.4564791069650981, 0.4564791069650981)],
    ("three", "logrank"): [
        ("wt", "mut", 2.2086, 0.1372458758017231, 0.4117376274051693),
        ("wt", "res", 6.6082, 0.010151302727378408, 0.030453908182135225),
        ("mut", "res", 2.6236, 0.105285058179027, 0.315855174537081)],
    ("three", "gehan"): [
        ("wt", "mut", 1.6973, 0.19263696552348808, 0.5779108965704642),
        ("wt", "res", 7.4817, 0.006233064580401848, 0.018699193741205544),
        ("mut", "res", 3.5056, 0.0611599602409415, 0.1834798807228245)],
    ("four", "logrank"): [
        ("a", "b", 1.2318, 0.26706253421924975, 1.0),
        ("a", "c", 7.8065, 0.005205992259015413, 0.031235953554092477),
        ("a", "d", 4.3698, 0.03658161383094971, 0.21948968298569826),
        ("b", "c", 4.3444, 0.03713151296095207, 0.22278907776571244),
        ("b", "d", 1.8246, 0.1767674000570667, 1.0),
        ("c", "d", 0.2227, 0.6370074593239241, 1.0)],
    ("four", "gehan"): [
        ("a", "b", 1.1798, 0.27740174864037026, 1.0),
        ("a", "c", 5.7632, 0.016365306574768312, 0.09819183944860987),
        ("a", "d", 4.62, 0.03160115306637068, 0.18960691839822408),
        ("b", "c", 1.9174, 0.16614840262919595, 0.9968904157751757),
        ("b", "d", 1.2986, 0.25447607203259537, 1.0),
        ("c", "d", 0.0087, 0.9257879350455168, 1.0)],
}
PAIRWISE = {"logrank": st.pairwise_logrank, "gehan": st.pairwise_gehan_wilcoxon}


# ── the test itself ─────────────────────────────────────────────────────────

@pytest.mark.parametrize("order", list(itertools.permutations("ABC")))
def test_the_order_of_the_groups_changes_nothing(order):
    """Bug: the covariance matrix of all but the last group could not be
    inverted unless C, compared with nobody, was that last one — and then the
    answer was χ² = 0, p = 1 for groups that differ at p = 0.00001."""
    result = st.logrank_multi(_frame(APART, order))
    assert result["chi2"] == pytest.approx(19.0)
    assert result["df"] == 1
    assert result["p_value"] == pytest.approx(stats.chi2.sf(19.0, 1), rel=1e-9)
    assert result["groups"] == list(order)
    assert result["not_compared"] == ["C"]


@pytest.mark.parametrize("name", list(ORDINARY))
def test_ordinary_data_do_not_depend_on_the_order_either(name):
    data = ORDINARY[name]
    labels = list(dict.fromkeys(data["treatment"]))
    first = st.logrank_multi(data)
    for order in itertools.permutations(labels):
        turned = st.logrank_multi(data.assign(
            treatment=pd.Categorical(data["treatment"], list(order))))
        assert turned["chi2"] == pytest.approx(first["chi2"], abs=1.1e-4)
        assert turned["p_value"] == pytest.approx(first["p_value"], rel=1e-9)
        assert turned["df"] == first["df"]


@pytest.mark.parametrize("data", [
    *(pytest.param(_frame(APART, order), id="apart-" + "".join(order))
      for order in itertools.permutations("ABC")),
    *(pytest.param(_frame(groups), id=name) for name, groups in NOTHING.items()),
    *(pytest.param(data, id=name) for name, data in ORDINARY.items()),
])
def test_one_stratum_agrees_with_the_ordinary_test(data):
    ordinary = st.logrank_multi(data)
    stratified = st.stratified_logrank(data.assign(experiment="E1"))
    assert (stratified["statistic"], stratified["df"], stratified["p_value"],
            stratified["groups"], stratified["not_compared"]) == (
        ordinary["chi2"], ordinary["df"], ordinary["p_value"],
        ordinary["groups"], ordinary["not_compared"])


def test_many_death_times_do_not_add_a_degree_of_freedom():
    """Three groups are two degrees of freedom. The stratified test gave these
    data three: it asked numpy for the rank of the covariance matrix, which
    the rounding of some 800 sums had made look full."""
    data = _ordinary(["a", "b", "c"], 300, 10012, 0, 11)
    assert st.logrank_multi(data)["df"] == 2
    assert st.stratified_logrank(data.assign(experiment="E1"))["df"] == 2


def test_two_groups_are_the_pairwise_test():
    data = ORDINARY["two"]
    pair = st.logrank_test(data, "wt", "mut")
    omnibus = st.logrank_multi(data)
    assert omnibus["chi2"] == pair["chi2"]
    assert omnibus["p_value"] == pytest.approx(pair["p_value"], rel=1e-9)


# ── ordinary data give what they gave ───────────────────────────────────────

@pytest.mark.parametrize("name", list(ORDINARY))
def test_the_omnibus_test_of_ordinary_data_has_not_moved(name):
    chi2, p, df = BEFORE_OMNIBUS[name]
    result = st.logrank_multi(ORDINARY[name])
    assert result["chi2"] == chi2 and result["df"] == df
    assert result["p_value"] == pytest.approx(p, rel=1e-12)
    assert result["not_compared"] == [] and st.comparison_note(result) == ""


@pytest.mark.parametrize("name,test", list(BEFORE_PAIRS))
def test_the_pairwise_tables_of_ordinary_data_have_not_moved(name, test):
    table = PAIRWISE[test](ORDINARY[name])
    rows = BEFORE_PAIRS[name, test]
    assert len(table) == len(rows)
    for (_, row), (group1, group2, chi2, p, adjusted) in zip(table.iterrows(), rows):
        assert (row["group1"], row["group2"], row["chi2"]) == (group1, group2, chi2)
        assert row["p_value"] == pytest.approx(p, rel=1e-12)
        assert row["p_bonferroni"] == pytest.approx(adjusted, rel=1e-12)
        assert row["significant_0.05"] == (adjusted < 0.05)
    assert st.pairwise_note(table) == ""


# ── very small p-values ─────────────────────────────────────────────────────

def test_a_very_small_p_value_is_never_zero():
    """Bug: 1 − cdf is exactly 0 once p is below about 1e-16. Two groups of
    60, all of one dead on day 2 and all of the other on day 5: 30² over
    60⁴ / (120² · 119) is χ² = 119."""
    data = _frame({"A": [(2, 1, 60)], "B": [(5, 1, 60)]})
    expected = stats.chi2.sf(119.0, 1)
    assert 1e-27 < expected < 1.1e-27
    for result in (st.logrank_multi(data), st.logrank_test(data, "A", "B"),
                   st.gehan_wilcoxon_test(data, "A", "B")):
        assert result["chi2"] == pytest.approx(119.0)
        assert result["p_value"] == pytest.approx(expected, rel=1e-6)


# ── a comparison that cannot be made ────────────────────────────────────────

@pytest.mark.parametrize("name", list(NOTHING))
def test_no_comparison_means_no_p_value(name):
    data = _frame(NOTHING[name])
    omnibus = st.logrank_multi(data)
    assert omnibus["p_value"] is None and omnibus["df"] == 0
    assert NO_TEST in st.comparison_note(omnibus)
    for test in (st.logrank_test, st.gehan_wilcoxon_test):
        assert test(data, "A", "B")["p_value"] is None


def test_one_treatment_is_no_comparison():
    result = st.logrank_multi(_frame({"A": [(2, 1, 4), (5, 1, 4)]}))
    assert result["p_value"] is None and result["df"] == 0
    assert "fewer than two treatments" in st.comparison_note(result)


@pytest.mark.parametrize("test", list(PAIRWISE))
def test_a_pair_that_cannot_be_compared_has_an_empty_p_value(test):
    table = PAIRWISE[test](_frame(APART)).set_index(["group1", "group2"])
    alone = table.loc[[("A", "C"), ("B", "C")]]
    assert alone[["p_value", "p_bonferroni"]].isna().all(axis=None)
    assert not alone["significant_0.05"].any()
    assert table["significant_0.05"].dtype == bool
    ## The correction still counts the three pairs asked about.
    pair = table.loc[("A", "B")]
    assert pair["p_value"] == pytest.approx(stats.chi2.sf(19.0, 1), rel=1e-9)
    assert pair["p_bonferroni"] == pytest.approx(3 * pair["p_value"])
    assert pair["significant_0.05"]
    assert COULD_NOT in st.pairwise_note(table)


@pytest.mark.parametrize("test", list(PAIRWISE))
@pytest.mark.parametrize("name", list(NOTHING))
def test_a_table_of_nothing_but_such_pairs_can_be_made(test, name):
    table = PAIRWISE[test](_frame(NOTHING[name]))
    assert table["p_value"].dtype == float and table["p_value"].isna().all()
    assert table["p_bonferroni"].isna().all() and not table["significant_0.05"].any()


# ── a run, its files and its reports ────────────────────────────────────────

def _member(directory, groups, focus="Apart", **kwargs):
    """An Experiment Directory whose cohort is *groups*, with one Focus over
    them in the order given."""
    make_experiment_dir(directory, focus=None, **kwargs)
    data = _frame(groups)
    pd.DataFrame({"Age": data["time"], "Event": data["event"],
                  "Genotype": "wt", "Treatment": data["treatment"].astype(str)}
                 ).to_csv(directory / "data" / "cohort.csv", index=False)
    member = SurvivalExperiment(directory)
    member.save_focuses([Focus(focus, {"Treatment": list(groups)})])
    member = SurvivalExperiment(directory)
    ## Slow, and read by no test here.
    member.set_included("analyses", "parametric_aft", False)
    for plot_id in plot_registry.known():
        member.set_included("plots", plot_id, False)
    return member


C_FIRST = {name: APART[name] for name in "CAB"}


@pytest.fixture(scope="module")
def apart(tmp_path_factory):
    member = _member(tmp_path_factory.mktemp("apart") / "exp", C_FIRST)
    return member, member.run_analysis()


@pytest.fixture(scope="module")
def nothing(tmp_path_factory):
    member = _member(tmp_path_factory.mktemp("nothing") / "exp", NOTHING["all on one day"])
    return member, member.run_analysis()


def _strict(path):
    def refuse(name):
        raise AssertionError(f"{name} is not JSON")
    return json.loads(path.read_text(encoding="utf-8"), parse_constant=refuse)


def _tables(blocks, title):
    return [b for b in blocks if isinstance(b, m.Table) and title in (b.title or "")]


def _cover_line(result):
    [line] = [s.text for s in rb._cover(result, "exp").status_lines()
              if s.text.startswith("Omnibus")]
    return line


def test_the_files_of_a_run_hold_no_p_value_for_what_was_not_compared(apart):
    _member_, result = apart
    omnibus = _strict(result.outputs.summary)["omnibus_lr"]
    assert omnibus["chi2"] == pytest.approx(19.0) and omnibus["df"] == 1
    assert omnibus["groups"] == ["C", "A", "B"] and omnibus["not_compared"] == ["C"]
    for stem in ("logrank_pairwise", "gehan_wilcoxon_pairwise"):
        text = pd.read_csv(result.outputs.stats(stem), dtype=str, keep_default_na=False)
        by_pair = text.set_index(["group1", "group2"])
        for pair in (("C", "A"), ("C", "B")):
            row = by_pair.loc[pair]
            assert (row["p_value"], row["p_bonferroni"], row["significant_0.05"]) == \
                ("", "", "False")
        assert float(by_pair.loc[("A", "B"), "p_value"]) < 1e-4


def test_the_run_summary_says_null_when_no_test_could_be_made(nothing):
    _member_, result = nothing
    omnibus = _strict(result.outputs.summary)["omnibus_lr"]
    assert omnibus["p_value"] is None and omnibus["df"] == 0


@pytest.mark.parametrize("saved", [False, True], ids=["run", "read back"])
def test_the_report_names_the_treatment_that_was_not_compared(apart, saved):
    member, result = apart
    if saved:
        result = project_report.SavedAnalysis(member, member.focus("Apart"))
    blocks = rb._section_tests(result)
    [overall] = _tables(blocks, "Overall comparison")
    assert overall.rows == [["Omnibus log-rank", "19.00", "1", "<0.0001", "***"]]
    assert "Not compared: C " in overall.caption
    for title in ("Pairwise log-rank", "Pairwise Gehan-Wilcoxon"):
        [table] = _tables(blocks, title)
        p, adjusted = table.columns.index("p_value"), table.columns.index("p_bonferroni")
        assert [(row[p], row[adjusted]) for row in table.rows[:2]] == [("—", "—")] * 2
        assert table.rows[2][p] == "<0.0001"
        assert table.row_levels == [m.Level.NEUTRAL, m.Level.NEUTRAL, m.Level.OK]
        assert COULD_NOT in table.caption


@pytest.mark.parametrize("saved", [False, True], ids=["run", "read back"])
def test_the_report_says_when_no_test_could_be_made(nothing, saved):
    member, result = nothing
    if saved:
        result = project_report.SavedAnalysis(member, member.focus("Apart"))
    [overall] = _tables(rb._section_tests(result), "Overall comparison")
    assert overall.rows == [["Omnibus log-rank", "—", "—", "—", ""]]
    assert "No test could be made" in overall.caption


def test_the_cover_never_calls_a_missing_test_no_difference(apart, nothing):
    assert "treatments differ (p = <0.0001)" in _cover_line(apart[1])
    assert "Not compared: C " in _cover_line(apart[1])
    assert NO_TEST in _cover_line(nothing[1])
    assert "no overall difference" not in _cover_line(nothing[1])


def test_the_ai_digest_never_reads_a_missing_test_as_a_null_result(apart, nothing):
    def digest(run):
        member, _result = run
        text = narrative.member_digest(
            project_report.SavedAnalysis(member, member.focus("Apart")))
        return text[text.index("Omnibus"):]         # the tests, not the medians

    text = digest(apart)
    assert "chi2=19.0, df=1, p=1.3" in text and "not compared: C " in text
    assert "NaN" not in text and "not tested" in text
    text = digest(nothing)
    assert f"Omnibus log-rank: {NO_TEST}" in text and "not a null result" in text
    assert "p=None" not in text and "NaN" not in text


def _logged(action, groups):
    lines: list[str] = []
    ctx = actions.RunContext(log=lines.append)
    ctx.data = _frame(groups)
    actions.POOL[action].execute({}, ctx)
    return "\n".join(lines)


def test_the_script_actions_print_what_was_and_was_not_compared():
    text = _logged("log_rank_omnibus", C_FIRST)
    assert "Omnibus log-rank: chi2=19.0, p_value=1.3" in text
    assert "df=1, groups=['C', 'A', 'B']" in text and "Not compared: C " in text
    text = _logged("log_rank_omnibus", NOTHING["no deaths"])
    assert f"Omnibus log-rank: {NO_TEST}" in text and "None" not in text
    for action in ("log_rank_pairwise", "gehan_wilcoxon"):
        text = _logged(action, C_FIRST)
        assert "—" in text and "NaN" not in text and COULD_NOT in text


def test_the_script_actions_print_ordinary_data_as_before():
    lines = _logged("log_rank_omnibus", {"A": [(2, 1, 5), (6, 1, 5)], "B": [(4, 1, 9)]})
    assert lines.startswith("Omnibus log-rank: chi2=") and "\n" not in lines
    assert "not_compared" not in lines


# ── a Run Summary written before ────────────────────────────────────────────

def test_a_run_summary_written_before_still_opens(apart, tmp_path):
    """p = 1 with χ² = 0 was all the older code wrote: it is shown as saved,
    since only a new run can tell what it stood for."""
    shutil.copytree(apart[0].directory, tmp_path / "exp")
    member = SurvivalExperiment(tmp_path / "exp")
    summary = member.outputs("Apart").summary
    payload = json.loads(summary.read_text(encoding="utf-8"))
    payload["omnibus_lr"] = {"chi2": 0.0, "p_value": 1.0, "df": 2, "groups": ["C", "A", "B"]}
    summary.write_text(json.dumps(payload), encoding="utf-8")
    saved = project_report.SavedAnalysis(member, member.focus("Apart"))
    [overall] = _tables(rb._section_tests(saved), "Overall comparison")
    assert overall.rows == [["Omnibus log-rank", "0.00", "2", "1.0000", "ns"]]
    assert not overall.caption
    assert "p=1.0" in narrative.member_digest(saved)


# ── across experiments ──────────────────────────────────────────────────────

def _across(tmp_path, first, second):
    root = tmp_path / "proj"
    Project.create(root, name="P", experiment_factor=True)
    _member(root / "rep_a", first, minimal=True)
    _member(root / "rep_b", second, minimal=True)
    project = Project(root)
    logged: list[str] = []
    record = across.run(project, log=logged.append)
    return project, record["focuses"][0], "\n".join(logged)


def _across_report(entry):
    blocks = project_report._across_focus_blocks(entry)
    [table] = _tables(blocks, "Tests across experiments")
    return table.rows[0], " ".join(b.text for b in blocks if isinstance(b, m.Paragraph))


def test_across_experiments_names_what_it_did_not_compare(tmp_path):
    project, entry, _logged_ = _across(tmp_path, C_FIRST, C_FIRST)
    assert entry["logrank"]["statistic"] == pytest.approx(38.0)
    assert entry["logrank"]["df"] == 1 and entry["logrank"]["p_value"] < 1e-8
    note = pd.read_csv(across.Outputs.of(project).tests).loc[0, "note"]
    assert note.startswith("not compared: C ")
    row, prose = _across_report(entry)
    assert row[:3] == [across.LOGRANK, "38.00", "1"]
    assert "not compared: C " in prose


def test_across_experiments_says_when_no_test_could_be_made(tmp_path):
    nothing = NOTHING["all on one day"]
    project, entry, logged = _across(tmp_path, nothing, nothing)
    assert entry["logrank"]["p_value"] is None
    assert f"stratified log-rank: {NO_TEST}" in logged
    first = pd.read_csv(across.Outputs.of(project).tests).loc[0]
    assert pd.isna(first["p_value"]) and NO_TEST in first["note"]
    row, _prose = _across_report(entry)
    assert row[1] == "—" and NO_TEST in row[3]


def test_a_record_written_before_still_shows(tmp_path):
    _project, entry, _logged_ = _across(tmp_path, C_FIRST, C_FIRST)
    entry["logrank"] = {"statistic": 38.0, "df": 1, "p_value": 7e-10}
    row, prose = _across_report(entry)
    assert row[:3] == [across.LOGRANK, "38.00", "1"] and "not compared" not in prose
