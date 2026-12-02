"""Hub, Plot Editor and Script Editor: state, not pixels.

Every test runs against the offscreen Qt platform; nothing here opens a window
a human has to close, and no test triggers a modal (``_warn`` would hang).
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

pytest.importorskip("PyQt6")

from PyQt6.QtCore import QEvent, QPoint, QPointF, QRect, Qt  # noqa: E402
from PyQt6.QtGui import QMouseEvent  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from pysurvanalysis.ui import apply_theme  # noqa: E402


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance() or QApplication([])
    apply_theme(app, "light")
    return app


@pytest.fixture
def hub(qapp, analysed_project):
    from pysurvanalysis.apps.hub import HubWindow

    project, _results = analysed_project
    window = HubWindow(str(project.directory))
    yield window
    window.close()


def _load_first_member(hub):
    index = hub._members_table.model().index(0, 0)
    hub._on_member_double_clicked(index)


@pytest.fixture
def own_hub(qapp, tmp_path):
    """A Hub over a Project of its own, for tests that change a member's
    Focuses — the session's analysed project is shared and must stay put."""
    from pysurvanalysis.apps.hub import HubWindow
    from pysurvanalysis.domain import Project
    from tests.conftest import make_experiment_dir

    root = tmp_path / "own"
    Project.create(root, name="Own")
    make_experiment_dir(root / "rep_a", minimal=True, n_per_cell=12)
    window = HubWindow(str(root))
    yield window
    window.close()


def test_the_strip_is_two_tiers(hub):
    """Five ribbon tiles, with the four experiment-level surfaces one level
    down behind the Experiment tile — they all wait on the same loaded
    experiment, and four dimmed ribbon chips said that four times over."""
    assert list(hub._tiles) == ["batch", "project", "experiment"]
    ## QC precedes Analyze: you decide what to exclude before you analyse it.
    assert list(hub._subtiles) == ["qc", "analyze", "plots", "scripts", "ai"]
    ## The wide tier: all three ribbon tiles share one width, 220% of a plain
    ## tile's; the status panel takes the rest of the strip.
    wide = [hub._tiles[k] for k in ("batch", "project", "experiment")]
    assert len({t.minimumWidth() for t in wide}) == 1
    assert wide[0].minimumWidth() == round(118 * 2.2)
    ## Colour follows the sister app's tiles of the same name, so the two
    ## Hubs read alike: Batch blue, Project slate, Experiment red, and the
    ## sub-tiles their own categories.
    from pysurvanalysis.ui import Category

    assert hub._tiles["batch"]._category is Category.LOAD
    assert hub._tiles["project"]._category is Category.NEUTRAL
    assert hub._tiles["experiment"]._category is Category.QC
    assert hub._subtiles["analyze"]._category is Category.ANALYZE
    ## And the sub-panels are the narrow tier — a button column, not tables.
    from pysurvanalysis.apps.hub import NARROW_PANEL_WIDTH, PANEL_WIDTH

    for key in ("qc", "analyze", "plots", "scripts", "ai"):
        assert hub._panels[key]._panel_width == NARROW_PANEL_WIDTH
    for key in ("batch", "project", "experiment"):
        assert hub._panels[key]._panel_width == PANEL_WIDTH


def test_a_project_selection_lights_the_project_tile(hub):
    assert hub._project is not None
    assert not hub._tiles["project"].is_dimmed()
    assert hub._batch is None


def test_the_two_ways_in_are_never_dimmed(hub):
    """Batch and Project stay lit whatever is selected.

    Their panels hold the pickers that create the state every other tile
    waits on, so a dimmed Batch tile would say "unavailable" about the one
    control that makes it available. They say what to do next in words
    instead.
    """
    assert not hub._tiles["batch"].is_dimmed()
    assert not hub._tiles["project"].is_dimmed()
    assert "project" in hub._tiles["batch"].summary_text()


def test_experiment_tiles_dim_until_something_is_loaded(hub):
    assert hub._tiles["experiment"].is_dimmed()
    for key in ("qc", "analyze", "plots", "scripts"):
        assert hub._subtiles[key].is_dimmed(), key
    _load_first_member(hub)
    assert not hub._tiles["experiment"].is_dimmed()
    for key in ("qc", "analyze", "plots", "scripts"):
        assert not hub._subtiles[key].is_dimmed(), key


def test_the_experiment_tile_refuses_to_open_with_nothing_loaded(hub):
    """Its panel holds nothing but the four sub-tiles, all waiting on the
    same missing thing — so unlike every other tile it is disabled, and the
    log says where the fix is."""
    assert hub._experiment is None
    hub._toggle_panel("experiment")
    assert hub._open_panel is None
    _load_first_member(hub)
    hub.close_panel()
    hub._toggle_panel("experiment")
    assert hub._open_panel == "experiment"
    hub.close_panel()


def test_a_sub_tile_opens_its_panel_anchored_at_the_experiment_tile(hub):
    _shown(hub)
    _load_first_member(hub)
    hub._toggle_panel("experiment")
    hub._subtiles["plots"].clicked.emit("plots")
    assert hub._open_panel == "plots"
    assert hub._panels["plots"].isVisible()
    assert not hub._panels["experiment"].isVisible()
    ## The ribbon shows where the panel hangs: the Experiment tile is the
    ## anchor, and closing clears it.
    assert hub._tiles["experiment"]._active
    hub.close_panel()
    assert not hub._tiles["experiment"]._active


def test_the_members_table_is_the_way_to_load(hub):
    assert hub._experiment is None
    assert hub._members_table.rowCount() == 2
    _load_first_member(hub)
    assert hub._experiment.name == "rep_a"
    # The selection did not move down into the member.
    assert hub._selection == hub._project.directory


def _boxes(card) -> dict:
    """The card's checkboxes, by label, in order (each sits in a row with
    its help button)."""
    from PyQt6.QtWidgets import QCheckBox

    return {w.text(): w for w in card.findChildren(QCheckBox)}


def _push_buttons(card) -> list[str]:
    from PyQt6.QtWidgets import QAbstractButton, QCheckBox

    layout = card.body_layout()
    widgets = [layout.itemAt(i).widget() for i in range(layout.count())]
    return [w.text().strip() for w in widgets
            if isinstance(w, QAbstractButton) and not isinstance(w, QCheckBox)]


def test_analyze_is_a_box_per_analysis_over_one_run_button(hub):
    """You choose, then run: one button, the analyses it includes ticked
    above it — not a button per analysis."""
    _load_first_member(hub)
    boxes = _boxes(hub._analyze_card)
    assert "Interaction analyses" in boxes        # 2×2: Cox + RMST factorial, one box
    assert "Parametric AFT models" in boxes       # the general case withholds nothing
    assert all(box.isChecked() for box in boxes.values())   # untouched config: everything
    assert _push_buttons(hub._analyze_card) == ["Run analysis"]
    layout = hub._analyze_card.body_layout()
    widgets = [layout.itemAt(i).widget() for i in range(layout.count())]
    run_at = next(i for i, w in enumerate(widgets)
                  if getattr(w, "text", lambda: "")().strip() == "Run analysis")
    assert all(widgets.index(box.parent()) < run_at for box in boxes.values())


def test_plots_is_a_box_per_figure_over_one_generate_button(hub):
    _load_first_member(hub)
    experiment = hub._experiment
    boxes = _boxes(hub._plot_actions_card)
    shape = experiment.estimated_shape(experiment.active())
    assert list(boxes) == [p.label for p in experiment.type.plot_set_for(shape)]
    assert "Faceted Kaplan-Meier" in boxes        # the 2×2 earns it
    assert _push_buttons(hub._plot_actions_card) == ["Generate plots"]
    ## A figure is never on Analyze, and an analysis never on Plots.
    assert set(boxes).isdisjoint(_boxes(hub._analyze_card))


def test_what_the_focus_does_not_ask_is_not_offered(own_hub):
    ## A one-factor Focus asks no interaction question: no box at all, and
    ## one quiet line saying what is not offered and why.
    from pysurvanalysis.domain.focus import Focus

    hub = own_hub
    _load_first_member(hub)
    member = hub._experiment
    member.save_focuses(member.focuses() + [Focus("Geno", {"Genotype": ["wt", "mut"]})])
    member.active_focus = "Geno"
    hub._refresh_all()
    analyze = _boxes(hub._analyze_card)
    plots = _boxes(hub._plot_actions_card)
    assert "Interaction analyses" not in analyze
    for title in ("Faceted Kaplan-Meier", "Lifespan interaction plot"):
        assert title not in plots
    assert "Log-rank pairwise" in analyze                 # still two treatments
    for card, title in ((hub._analyze_card, "Interaction analyses"),
                        (hub._plot_actions_card, "Faceted Kaplan-Meier")):
        note = next(t for t in _button_labels(card) if t.startswith("Not offered"))
        assert title in note


def test_a_relevant_but_uncomputable_box_is_greyed_with_the_reason(qapp, tmp_path):
    import pandas as pd

    from pysurvanalysis.apps.hub import HubWindow
    from tests.conftest import make_experiment_dir

    directory = make_experiment_dir(tmp_path / "hole", n_per_cell=10)
    path = directory / "data" / "cohort.csv"
    frame = pd.read_csv(path)
    frame[~((frame.Genotype == "mut") & (frame.Treatment == "drug"))].to_csv(
        path, index=False)
    hub = HubWindow(str(directory))
    try:
        box = _boxes(hub._analyze_card)["Interaction analyses"]
        assert not box.isEnabled()
        assert "Genotype=mut × Treatment=drug" in box.toolTip()
        ## A missing cell is just a missing curve.
        assert _boxes(hub._plot_actions_card)["Faceted Kaplan-Meier"].isEnabled()
    finally:
        hub.close()


def test_a_tick_is_the_config_so_scripts_and_batches_agree(own_hub):
    from pysurvanalysis.domain import config as cfgmod

    hub = own_hub
    _load_first_member(hub)
    directory = hub._experiment.directory
    _boxes(hub._analyze_card)["Parametric AFT models"].setChecked(False)
    _boxes(hub._plot_actions_card)["Log-log diagnostic"].setChecked(False)
    assert cfgmod.load_config(directory)["omit"] == {
        "analyses": ["parametric_aft"], "plots": ["log_log"]}
    hub._refresh_all()
    assert not _boxes(hub._analyze_card)["Parametric AFT models"].isChecked()
    _boxes(hub._analyze_card)["Parametric AFT models"].setChecked(True)
    assert cfgmod.load_config(directory)["omit"] == {"plots": ["log_log"]}


def test_unticking_the_hazard_ratios_greys_the_forest(qapp, own_hub):
    hub = own_hub
    _load_first_member(hub)
    _boxes(hub._analyze_card)["Pairwise hazard ratios"].setChecked(False)
    qapp.processEvents()                          # the deferred rebuild
    forest = _boxes(hub._plot_actions_card)["Hazard-ratio forest"]
    assert not forest.isEnabled()
    assert "Pairwise hazard ratios" in forest.toolTip()


def test_generate_plots_draws_only_the_ticked_figures(own_hub, monkeypatch):
    import matplotlib.pyplot as plt

    hub = own_hub
    _load_first_member(hub)
    _boxes(hub._plot_actions_card)["Log-log diagnostic"].setChecked(False)
    jobs = []
    monkeypatch.setattr(hub, "_spawn", lambda name, fn, **_k: jobs.append((name, fn)))
    hub._generate_plots()
    ((_name, job),) = jobs
    figures = job()
    try:
        titles = [title for title, _fig in figures]
        assert any(t.startswith("Faceted Kaplan-Meier") for t in titles)
        assert not any(t.startswith("Log-log") for t in titles)
    finally:
        for _title, fig in figures:
            plt.close(fig)


def _button_labels(card) -> list[str]:
    layout = card.body_layout()
    return [layout.itemAt(i).widget().text()
            for i in range(layout.count())
            if hasattr(layout.itemAt(i).widget(), "text")]


def _buttons(card) -> list:
    layout = card.body_layout()
    return [layout.itemAt(i).widget() for i in range(layout.count())
            if hasattr(layout.itemAt(i).widget(), "isEnabled")]


def test_only_one_panel_is_open_at_a_time(hub):
    hub._toggle_panel("project")
    assert hub._open_panel == "project"
    hub._toggle_panel("batch")
    assert hub._open_panel == "batch"
    assert not hub._panels["project"].isVisible()
    hub._toggle_panel("batch")
    assert hub._open_panel is None


def _shown(hub):
    """Show the window at the origin so global press points are resolvable."""
    hub.show()
    hub.move(0, 0)
    QApplication.instance().processEvents()
    return hub


def _press(global_pos):
    """Deliver a left-press at *global_pos*, the way the app-level filter sees
    one: through QApplication.notify, to whatever widget is under the point."""
    app = QApplication.instance()
    target = QApplication.widgetAt(global_pos)
    ## The offscreen screen is 800x800 and the strip forces a wider window, so
    ## a point past its right edge resolves to nothing at all.
    assert target is not None, f"no widget at {global_pos} — point off-screen"
    event = QMouseEvent(QEvent.Type.MouseButtonPress,
                        QPointF(target.mapFromGlobal(global_pos)),
                        QPointF(global_pos),
                        Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
                        Qt.KeyboardModifier.NoModifier)
    app.sendEvent(target, event)
    app.processEvents()


def _point_beside_the_open_panel(hub):
    """A spot on the output area that the open panel leaves uncovered: outside
    the panel, never the strip, no button. The Hub has no top bar to press on,
    and a panel drops over the output area, so the spot is found beside it."""
    panel = hub._panels[hub._open_panel]
    covered = QRect(panel.mapTo(hub, QPoint(0, 0)), panel.size()).adjusted(-10, -10, 10, 10)
    dock = hub._plots
    for x in range(20, dock.width(), 20):
        point = dock.mapTo(hub, QPoint(x, dock.height() // 2))
        if not covered.contains(point):
            return hub.mapToGlobal(point)
    raise AssertionError("the open panel covers the whole output area")


def test_a_press_outside_an_open_panel_closes_it(hub):
    ## Regression: the filter forwards to HubWindow._handle_click_away, and a
    ## missing handler raised inside a Qt event filter, which PyQt escalates
    ## to an abort — the Hub died on the first click after launch.
    _shown(hub)
    _load_first_member(hub)          # so the Experiment tile opens too
    hub.close_panel()
    for key in list(hub._tiles) + list(hub._subtiles):
        hub._toggle_panel(key) if key in hub._tiles else hub._open_panel_for(key)
        assert hub._open_panel == key and hub._panels[key].isVisible(), key
        _press(_point_beside_the_open_panel(hub))
        assert hub._open_panel is None, key
        assert not hub._panels[key].isVisible(), key


def test_a_press_inside_an_open_panel_keeps_it_open(hub):
    _shown(hub)
    hub._toggle_panel("batch")
    _press(hub._panels["batch"].mapToGlobal(QPoint(8, 8)))
    assert hub._open_panel == "batch"


def test_a_press_on_the_strip_is_left_to_the_tile(hub):
    ## The filter must ignore the strip: closing there would let the tile's
    ## own toggle re-open the panel it was meant to close.
    _shown(hub)
    hub._toggle_panel("batch")
    _press(hub._tiles["batch"].mapToGlobal(QPoint(6, 6)))
    assert hub._open_panel is None
    hub._toggle_panel("batch")
    _press(hub._tiles["project"].mapToGlobal(QPoint(6, 6)))
    assert hub._open_panel == "project"


def _press_with_bogus_globals(target):
    """A left-press delivered to *target* whose global position points at
    nothing — what a Wayland session effectively hands the filter, since a
    window there has no screen position to map through."""
    app = QApplication.instance()
    event = QMouseEvent(QEvent.Type.MouseButtonPress, QPointF(4, 4),
                        QPointF(-100000, -100000),
                        Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
                        Qt.KeyboardModifier.NoModifier)
    app.sendEvent(target, event)
    app.processEvents()


def test_a_sub_tile_press_opens_its_panel_without_trusting_global_coordinates(hub):
    """Regression: a sub-tile press swaps panels (Experiment out, its own
    narrow one in) and then, unaccepted, propagated on up to the tile's
    ancestors — where the click-away filter judged it against the NEW panel
    and closed it at once. Scripts and AI, the sub-tiles beyond the narrow
    panel's width, never showed one. The tile accepts the press now, and the
    filter hit-tests in window coordinates so it needs no screen position
    (a Wayland window has none)."""
    _shown(hub)
    _load_first_member(hub)
    for key in hub._subtiles:
        hub.close_panel()
        hub._toggle_panel("experiment")
        assert hub._open_panel == "experiment"
        _press_with_bogus_globals(hub._subtiles[key])
        assert hub._open_panel == key, key
        assert hub._panels[key].isVisible(), key
    ## And a press that really lands outside still closes, coordinates or
    ## not: the receiver says where it went. The output area's own corner is
    ## at the window's left, clear of a panel anchored under Experiment.
    _press_with_bogus_globals(hub._plots)
    assert hub._open_panel is None
    ## The native-window delivery that precedes the widget one is not a hit.
    hub._toggle_panel("batch")
    hub._handle_click_away(hub.windowHandle(), None)
    assert hub._open_panel == "batch"


def test_a_resize_keeps_the_open_panel_anchored(hub):
    _shown(hub)
    hub._toggle_panel("project")
    hub.resize(hub.width() + 80, hub.height() - 40)
    QApplication.instance().processEvents()
    assert hub._open_panel == "project"
    panel, tile = hub._panels["project"], hub._tiles["project"]
    assert panel.isVisible()
    ## Still under its tile, clamped inside the window, after the tiles moved.
    tile_x = tile.mapTo(hub._central, tile.rect().bottomLeft()).x()
    assert panel.x() == max(8, min(tile_x, hub._central.width() - panel.width() - 8))


# ── No top bar: its buttons follow the output area's clear buttons ─────────

def _output_row_buttons(hub):
    """The buttons at the right of the Output tab's row, left to right."""
    row = hub._plots.cornerWidget(Qt.Corner.TopRightCorner).layout()
    return [row.itemAt(i).widget() for i in range(row.count())]


def test_the_hub_has_no_top_bar_and_its_buttons_follow_the_clear_buttons(hub):
    """The tile strip is the top of the window; Recent, Help and the theme
    toggle sit in the output area's row, to the right of its clear buttons."""
    from PyQt6.QtWidgets import QLabel

    from pysurvanalysis import APP_NAME
    from pysurvanalysis.ui import TopBar

    assert hub.findChildren(TopBar) == []
    assert hub._central.layout().itemAt(0).widget() is hub._strip
    ## Neither the name nor the badge is drawn inside the window: the window's
    ## own title and icon carry them.
    assert not [label for label in hub.findChildren(QLabel) if label.text() == APP_NAME]
    assert hub.windowTitle() == f"{APP_NAME} — Analysis Hub"

    buttons = _output_row_buttons(hub)
    assert [b.text() for b in buttons[:2]] == ["Clear plot tabs", "Clear output"]
    assert buttons[2:] == [hub._btn_recent, hub._btn_help, hub._btn_theme]
    _shown(hub)
    lefts = [b.mapTo(hub, QPoint(0, 0)).x() for b in buttons]
    assert lefts == sorted(lefts) and len(set(lefts)) == len(lefts)
    ## One row of one kind: flat, and as tall as the clear buttons.
    assert all(b.autoRaise() for b in buttons)
    assert len({b.height() for b in buttons}) == 1
    assert all(b.isVisible() and b.toolTip() for b in buttons)


def test_help_in_the_output_row_is_a_question_mark_that_follows_the_open_panel(hub):
    from pysurvanalysis.help.window import close_help, help_window
    from pysurvanalysis.ui.icons import _GLYPHS

    button = hub._btn_help
    assert button.text() == "" and not button.icon().isNull()
    assert button.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonIconOnly
    assert _GLYPHS["help"][0] == "fa5s.question-circle"
    assert button.toolTip() == "Help"
    try:
        button.click()
        assert help_window().current == "hub"
        hub._open_panel_for("plots")
        button.click()
        assert help_window().current == "plots-panel"
    finally:
        hub.close_panel()
        close_help()


def test_recent_in_the_output_row_keeps_its_menu(hub, monkeypatch):
    from PyQt6.QtWidgets import QMenu

    shown = []
    monkeypatch.setattr(
        QMenu, "exec", lambda menu, *_args: shown.append([a.text() for a in menu.actions()]))
    assert hub._btn_recent.text() == "Recent"
    hub._btn_recent.click()
    ## The folder this Hub was opened on is the most recent of them.
    assert len(shown) == 1 and shown[0][0] == str(hub._selection)


def test_the_theme_toggle_in_the_output_row_still_switches(hub, qapp):
    from pysurvanalysis.ui import current_mode

    apply_theme(qapp, "light")
    try:
        hub._btn_theme.click()
        assert current_mode() == "dark"
        hub._btn_theme.click()
        assert current_mode() == "light"
    finally:
        apply_theme(qapp, "light")


def test_the_status_readout_names_project_experiment_and_focus(hub):
    assert "none loaded" in hub._status_panel.status_text()
    _load_first_member(hub)
    text = hub._status_panel.status_text()
    assert "rep_a" in text and "Standard Lifespan" in text
    ## "Which experiment" without "which Focus" is half an answer.
    assert "Focus" in text and "Factorial" in text


def test_the_focus_selector_sits_above_the_sub_tiles_and_switches(own_hub):
    from pysurvanalysis.domain.focus import Focus

    hub = own_hub
    _load_first_member(hub)
    member = hub._experiment
    member.save_focuses(member.focuses() + [Focus("Geno", {"Genotype": ["wt", "mut"]})])
    hub._refresh_all()
    combo = hub._focus_combo
    assert [combo.itemData(i) for i in range(combo.count())] == ["Factorial", "Geno"]
    assert all("not analysed" in combo.itemText(i) for i in range(2))
    combo.setCurrentIndex(1)
    ## UI state: nothing on disk changes, the Hub just looks at another slice.
    assert hub._experiment.active_focus == "Geno"
    assert "Geno" in hub._status_panel.status_text()
    assert "pooled over Treatment" in hub._focus_shape.text()


def test_orphaned_results_are_listed_in_the_focus_card(own_hub):
    from pysurvanalysis.domain import config as cfgmod

    hub = own_hub
    _load_first_member(hub)
    member = hub._experiment
    (member.analysis_dir / "Factorial").mkdir(parents=True)
    config = cfgmod.load_config(member.directory)
    config["focuses"] = {"Renamed": config["focuses"]["Factorial"]}
    cfgmod.save_config(member.directory, config)
    hub._project.members(reload=True)
    hub._experiment = hub._project.member("rep_a")
    hub._refresh_all()
    assert not hub._orphan_row.isHidden()
    assert "Factorial" in hub._orphan_label.text()


def test_a_standalone_experiment_selects_and_loads_itself(qapp, tmp_path):
    from pysurvanalysis.apps.hub import HubWindow
    from tests.conftest import make_experiment_dir

    directory = make_experiment_dir(tmp_path / "lone", type_key="standard_lifespan")
    window = HubWindow(str(directory))
    try:
        assert window._experiment is not None
        assert window._project is None
        ## Not dimmed — the Project tile is a way in, and its panel is where
        ## "Create project…" lives. It says the state in words instead.
        assert not window._tiles["project"].is_dimmed()
        assert "standalone" in window._tiles["project"].summary_text()
    finally:
        window.close()


def test_setting_the_exclusion_group_writes_the_config(hub):
    from pysurvanalysis.domain import config as cfgmod

    _load_first_member(hub)
    hub._group_combo.setEditText("review_v2")
    hub._action_set_exclusion_group()
    saved = cfgmod.load_config(hub._experiment.directory)
    assert saved["exclusions"]["group"] == "review_v2"
    assert hub._experiment.exclusion_group == "review_v2"


def test_plot_editor_opens_on_the_headline_figure(qapp, analysed_project):
    from pysurvanalysis.apps.plot_editor import PlotEditorWindow

    project, _results = analysed_project
    editor = PlotEditorWindow(project.member("rep_a"))
    try:
        assert editor._current_id == "km_faceted"
        assert editor.spec.facet_by == "Genotype"
        editor._refresh_preview()
        assert editor._preview.pixmap() is not None
    finally:
        editor.close()


def test_plot_editor_saves_the_figure_with_its_own_style(qapp, analysed_project):
    """One save = one figure's spec plus a style OWNED by that figure, both in
    the container's plot_specs.yaml. Every member renders with them."""
    from pysurvanalysis import pubfigures as pf
    from pysurvanalysis.apps.plot_editor import PlotEditorWindow
    from pysurvanalysis.domain import config as cfgmod

    project, _results = analysed_project
    member = project.member("rep_a")
    editor = PlotEditorWindow(member)
    try:
        editor._title_edit.setText("A curated title")
        editor._width.setValue(160.0)
        editor._save_spec()
    finally:
        editor.close()

    payload = cfgmod.read_yaml(project.specs_path)
    assert payload["plots"]["km_faceted"]["title"] == "A curated title"
    assert payload["plots"]["km_faceted"]["style"] == "km_faceted"
    assert payload["styles"]["km_faceted"]["width_mm"] == 160.0
    ## And nothing was written into the member.
    assert not (member.directory / cfgmod.SPECS_FILENAME).exists() \
        or "plots" not in cfgmod.read_yaml(
            member.directory / cfgmod.SPECS_FILENAME)
    ## The other member sees the same curation, style included.
    assert pf.specs_for(project.member("rep_b"))["km_faceted"].title \
        == "A curated title"
    assert pf.resolve_style("km_faceted",
                            project.member("rep_b")).width_mm == 160.0


def test_each_figure_owns_its_style(editor):
    """Editing one figure's look must not restyle another — the shared
    'default' object used to leak every edit across the whole Plot Set."""
    editor._plot_combo.setCurrentText("km_curves")
    km_width = editor._line_width.value()

    editor._plot_combo.setCurrentText("log_log")
    editor._line_width.setValue(km_width + 1.0)
    editor._harvest()

    editor._plot_combo.setCurrentText("km_curves")
    assert editor._line_width.value() == km_width

    ## Sharing a look is deliberate: Copy style from… another figure.
    import PyQt6.QtWidgets as qtw

    editor._plot_combo.setCurrentText("km_faceted")
    orig = qtw.QInputDialog.getItem
    qtw.QInputDialog.getItem = staticmethod(
        lambda *_a, **_k: ("log_log (figure)", True))
    try:
        editor._copy_style_from()
    finally:
        qtw.QInputDialog.getItem = orig
    assert editor._line_width.value() == km_width + 1.0


def test_axis_limits_are_optional_and_round_trip(editor):
    """Each axis is pinned by its checkbox; unchecked autoscales. A lo/hi
    typed the wrong way round pins the range rather than inverting the
    axis."""
    assert not editor._xlim_check.isChecked()
    assert not editor._ylim_check.isChecked()
    spec, _style = editor._harvest()
    assert spec.x_limits == [] and spec.y_limits == []

    editor._xlim_check.setChecked(True)
    editor._xlim_lo.setValue(80.0)                # deliberately reversed
    editor._xlim_hi.setValue(10.0)
    editor._ylim_check.setChecked(True)
    editor._ylim_lo.setValue(0.0)
    editor._ylim_hi.setValue(0.8)
    spec, _style = editor._harvest()
    assert spec.x_limits == [10.0, 80.0]
    assert spec.y_limits == [0.0, 0.8]

    editor._load_spec_into_form()
    assert editor._xlim_check.isChecked()
    assert (editor._xlim_lo.value(), editor._xlim_hi.value()) == (10.0, 80.0)

    editor._xlim_check.setChecked(False)
    spec, _style = editor._harvest()
    assert spec.x_limits == []
    assert spec.y_limits == [0.0, 0.8]            # the other axis stays pinned


def test_script_editor_switches_level_and_registry(qapp, analysed_project):
    from pysurvanalysis.script_editor.window import ScriptEditorWindow

    project, _results = analysed_project
    window = ScriptEditorWindow(str(project.member("rep_a").directory))
    try:
        assert window._level == "experiment"
        assert "cox_interaction" in window._registry()
        window._level_combo.setCurrentText("Project scripts")
        assert window._level == "project"
        assert "run_in_experiments" in window._registry()
        assert "cox_interaction" not in window._registry()
        assert window._target_path().name == "project.yaml"
    finally:
        window.close()


# ---------------------------------------------------------------------------
# The recursive Batch panel, and the polish that came with it
# ---------------------------------------------------------------------------

@pytest.fixture
def nested_batch(tmp_path):
    """A Batch whose Projects sit at two different depths, one of them with a
    member that nothing can run."""
    from pysurvanalysis.domain import Project
    from tests.conftest import make_experiment_dir, write_cohort

    for group, name in (("Sept2026", "ProjA"), ("Archive/2025", "ProjB")):
        directory = tmp_path / group / name
        Project.create(directory, type_key="standard_lifespan")
        make_experiment_dir(directory / "m1", type_key="standard_lifespan",
                            minimal=True, seed=1)
    write_cohort(tmp_path / "Sept2026" / "ProjA" / "m2" / "data" / "c.csv")
    return tmp_path


@pytest.fixture
def batch_hub(qapp, nested_batch):
    from pysurvanalysis.apps.hub import HubWindow

    window = HubWindow(str(nested_batch))
    yield window
    window.close()


def _batch_rows(hub):
    return [[hub._batch_table.item(row, col).text()
             for col in range(hub._batch_table.columnCount())]
            for row in range(hub._batch_table.rowCount())]


def test_the_batch_panel_lists_projects_at_any_depth(batch_hub):
    assert batch_hub._batch is not None
    names = [row[0] for row in _batch_rows(batch_hub)]
    assert names == ["Archive/2025/ProjB", "Sept2026/ProjA"]


def test_a_row_states_its_usable_members_and_its_block_count(batch_hub):
    rows = {row[0]: row for row in _batch_rows(batch_hub)}
    assert rows["Sept2026/ProjA"][2] == "1/2"
    assert rows["Sept2026/ProjA"][4] == "1 blocked"
    assert rows["Archive/2025/ProjB"][4] == "ok"


def test_rebuilding_the_table_keeps_what_the_user_unchecked(batch_hub):
    from PyQt6.QtCore import Qt as _Qt

    batch_hub._batch_table.item(1, 0).setCheckState(_Qt.CheckState.Unchecked)
    batch_hub._refresh_all()
    assert batch_hub._batch_checked_keys() == ["Archive/2025/ProjB"]


def test_double_clicking_a_row_selects_that_project_and_shows_its_panel(batch_hub):
    index = batch_hub._batch_table.model().index(1, 0)
    batch_hub._on_batch_double_clicked(index)
    assert batch_hub._project is not None
    assert batch_hub._project.directory.name == "ProjA"
    assert batch_hub._open_panel == "project"


def test_the_preflight_states_the_target_list(qapp, nested_batch):
    from pysurvanalysis.apps.batch_preflight import BatchPreflightDialog

    dialog = BatchPreflightDialog(None, nested_batch)
    try:
        assert "2 project(s) found" in dialog._heading.text()
        assert "1 blocked member(s)" in dialog._heading.text()
        assert dialog.selected_keys == ["Archive/2025/ProjB", "Sept2026/ProjA"]
    finally:
        dialog.close()


def test_a_project_with_nothing_runnable_starts_unchecked(qapp, tmp_path):
    """It could only produce a failure — but repairing it in the preflight
    must put it back in the run, or the fix silently excludes the very Project
    the user just fixed."""
    from pysurvanalysis.apps.batch_preflight import BatchPreflightDialog
    from pysurvanalysis.domain import Project
    from tests.conftest import write_cohort

    Project.create(tmp_path / "Broken", type_key="standard_lifespan")
    write_cohort(tmp_path / "Broken" / "m" / "data" / "c.csv")
    dialog = BatchPreflightDialog(None, tmp_path)
    try:
        assert dialog.selected_keys == []
        dialog._fix_all()
        assert dialog.selected_keys == ["Broken"]
    finally:
        dialog.close()


def test_the_preflight_scaffolds_from_the_projects_own_defaults(qapp, nested_batch):
    from pysurvanalysis.apps.batch_preflight import BatchPreflightDialog
    from pysurvanalysis.domain import config as cfgmod

    dialog = BatchPreflightDialog(None, nested_batch)
    try:
        dialog._fix_all()
    finally:
        dialog.close()
    member = nested_batch / "Sept2026" / "ProjA" / "m2"
    assert cfgmod.is_experiment_dir(member)
    ## Minimal on purpose: a member that restates a default freezes it.
    assert "global" not in cfgmod.load_config(member)


def test_the_batch_tile_counts_projects_and_blocks(batch_hub):
    text = batch_hub._tiles["batch"].summary_text()
    assert "2 project(s)" in text and "1 blocked" in text


def test_cards_dim_until_they_have_a_subject(hub):
    for key in ("qc", "analyze", "plots", "scripts"):
        assert all(card.is_dimmed() for card in hub._panels[key].cards()), key
    ## ...but the two ways IN never dim: their panels hold the pickers.
    assert not any(card.is_dimmed() for card in hub._panels["batch"].cards())
    _load_first_member(hub)
    for key in ("qc", "analyze", "plots", "scripts"):
        assert not any(card.is_dimmed() for card in hub._panels[key].cards()), key


def test_loading_a_member_lands_on_the_experiment_panel(hub):
    """The Focus is chosen there, before anything acts on it (ADR-0011)."""
    _load_first_member(hub)
    assert hub._open_panel == "experiment"


def test_suppressing_tabs_closes_the_figure_only_during_a_batch_run(hub):
    """The switch is batch-scoped: a plot button clicked on one experiment is
    a request to SEE that figure, and suppressing it made the button do
    nothing visible."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    hub._chk_suppress_tabs.setChecked(True)

    ## Not a batch task: the figure is shown, box or no box.
    hub._worker_is_batch = False
    figure = plt.figure()
    before = hub._plots.count()
    hub._on_figure("a curve", figure)
    assert hub._plots.count() == before + 1

    ## A batch task: suppressed, and closed rather than merely skipped —
    ## with no tab to own it pyplot would hold the figure for the life of
    ## the process.
    hub._worker_is_batch = True
    figure = plt.figure()
    before = hub._plots.count()
    hub._on_figure("a curve", figure)
    assert hub._plots.count() == before
    assert not plt.fignum_exists(figure.number)

    ## Batch task, box off: shown.
    hub._chk_suppress_tabs.setChecked(False)
    figure = plt.figure()
    before = hub._plots.count()
    hub._on_figure("a curve", figure)
    assert hub._plots.count() == before + 1
    hub._worker_is_batch = False


def test_unsuppressed_figures_still_become_tabs(hub):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    hub._chk_suppress_tabs.setChecked(False)
    before = hub._plots.count()
    hub._on_figure("a curve", plt.figure())
    assert hub._plots.count() == before + 1


def test_the_output_log_reassembles_a_streamed_line(qapp):
    """`print` writes its text and its terminator separately, so a chunk is
    not a line. Treating each chunk as one put a blank row after every printed
    line and broke wide tables apart."""
    from pysurvanalysis.ui import OutputLog

    log = OutputLog()
    log.append_stream("one")
    log.append_stream("\n")
    log.append_stream("two\nthree")
    log.append_stream("\n")
    assert log.toPlainText().splitlines() == ["one", "two", "three"]


def test_a_finished_message_never_glues_onto_a_partial_line(qapp):
    from pysurvanalysis.ui import OutputLog

    log = OutputLog()
    log.append_stream("half a line")
    log.append_line("a complete message")
    assert log.toPlainText().splitlines() == ["half a line", "a complete message"]


def test_clearing_the_output_leaves_the_tab_in_place(hub):
    hub._log.append_line("something")
    hub._plots.clear_output()
    assert hub._log.toPlainText() == ""
    assert hub._plots.count() >= 1
    assert hub._plots.widget(0) is hub._log


def test_a_member_analysed_under_another_exclusion_group_reads_stale(analysed_project):
    """An Exclusion Group is configuration, stamped on every output so the
    same input and config always give the same result — so a changed group
    makes the saved numbers describe a population nobody asked for."""
    from pysurvanalysis.domain import config as cfgmod

    project, _results = analysed_project
    member = project.member("rep_a")
    assert not member.status().out_of_date
    config = cfgmod.load_config(member.directory)
    config["exclusions"] = {"group": "review_v2"}
    cfgmod.save_config(member.directory, config)
    ## reload=True: members() caches, which is why _refresh_all re-reads.
    project.members(reload=True)
    st = project.member("rep_a").status()
    assert st.out_of_date
    assert "review_v2" in st.focuses[0].out_of_date_reasons[0]
    ## Put back: the session's analysed project is shared.
    config.pop("exclusions")
    cfgmod.save_config(member.directory, config)
    project.members(reload=True)


def test_the_members_table_notices_a_config_written_under_it(hub):
    """The table is where member state is read, so it must reflect disk — not
    the state the Project happened to be loaded with."""
    from pysurvanalysis.domain import config as cfgmod

    _load_first_member(hub)
    hub._group_combo.setEditText("review_v2")
    hub._action_set_exclusion_group()
    row = [hub._members_table.item(0, col).text()
           for col in range(hub._members_table.columnCount())]
    assert row[0] == "rep_a"
    assert row[1] == "yes"
    assert row[4] == "re-run needed"
    assert row[5] == "review_v2"


def test_the_batch_controls_are_off_until_a_batch_is_selected(hub):
    """The Project fixture selects a Project, which is never also a Batch."""
    assert hub._batch is None
    assert hub._batch_empty.isVisible() or not hub._panels["batch"].isVisible()
    for widget in hub._batch_widgets:
        assert not widget.isEnabled()


def test_navigating_away_from_a_batch_clears_its_script_picker(batch_hub, tmp_path):
    """A designation from a folder the user has left must not look like it is
    still in force."""
    from pysurvanalysis.domain import Project
    from tests.conftest import make_experiment_dir

    assert batch_hub._batch_script.count() > 0
    elsewhere = tmp_path / "Solo"
    Project.create(elsewhere, type_key="standard_lifespan")
    make_experiment_dir(elsewhere / "m1", type_key="standard_lifespan",
                        minimal=True)
    batch_hub._set_selection(elsewhere)
    batch_hub._refresh_all()
    assert batch_hub._batch is None
    assert batch_hub._batch_script.count() == 0
    assert batch_hub._batch_table.rowCount() == 0


# ── the three states a folder can be in, at both levels ────────────────────

@pytest.fixture
def fresh_hub(qapp, tmp_path):
    """A Hub over a throwaway Project.

    Not the session-scoped ``hub`` fixture: these tests write directories into
    the Project, and the shared one is read by every other test in this file.
    """
    from pysurvanalysis.apps.hub import HubWindow
    from pysurvanalysis.domain import Project
    from tests.conftest import make_experiment_dir

    root = tmp_path / "states"
    Project.create(root, name="States", type_key="interaction")
    make_experiment_dir(root / "rep_a", minimal=True)
    (root / "rep_b_bare").mkdir()
    window = HubWindow(str(root))
    ## Every action under test reports refusals through _warn, which is modal.
    window._warned = []
    window._warn = lambda message: window._warned.append(message)
    yield window
    window.close()


def _member_rows(hub):
    return [(hub._members_table.item(r, 0).text(),
             hub._members_table.item(r, 1).text())
            for r in range(hub._members_table.rowCount())]


def test_the_members_table_shows_the_unconfigured_third_state(fresh_hub):
    """A folder with no config is not a member, so nothing else in the Hub can
    see it — and a table showing only members calls a half-set-up Project
    complete."""
    assert _member_rows(fresh_hub) == [("rep_a", "yes"), ("rep_b_bare", "missing")]


def test_double_clicking_a_missing_row_offers_to_scaffold_it(fresh_hub, monkeypatch):
    """The row is one config away from being a member, and asking beats
    sending the user to a button they have not found yet."""
    from PyQt6.QtWidgets import QMessageBox

    from pysurvanalysis.apps import hub as hub_mod

    monkeypatch.setattr(hub_mod.QMessageBox, "question",
                        lambda *a, **k: QMessageBox.StandardButton.Yes)
    index = fresh_hub._members_table.model().index(1, 0)
    fresh_hub._on_member_double_clicked(index)
    assert fresh_hub._experiment is None            # scaffolding is not loading
    assert _member_rows(fresh_hub) == [("rep_a", "yes"), ("rep_b_bare", "yes")]


def test_create_experiment_sends_an_existing_folder_to_initialize(fresh_hub):
    """The two buttons cover different states; Create must not quietly adopt
    whatever is already in the directory."""
    fresh_hub._prompt_text = lambda *a, **k: "rep_b_bare"
    fresh_hub._finish_new_member_config = lambda *a, **k: None
    fresh_hub._action_create_experiment()
    assert fresh_hub._warned and "Initialize existing directory" in fresh_hub._warned[-1]
    assert _member_rows(fresh_hub) == [("rep_a", "yes"), ("rep_b_bare", "missing")]


def test_create_experiment_scaffolds_a_minimal_member(fresh_hub):
    """Minimal on purpose: a member that restates a default freezes it."""
    from pysurvanalysis.domain import config as cfgmod

    fresh_hub._prompt_text = lambda *a, **k: "rep_c"
    fresh_hub._finish_new_member_config = lambda *a, **k: None
    fresh_hub._action_create_experiment()
    member = fresh_hub._project.member("rep_c")
    assert member.data_dir.is_dir()
    assert "global" not in cfgmod.load_config(member.directory)
    assert ("rep_c", "yes") in _member_rows(fresh_hub)


def test_initialize_existing_directory_makes_the_bare_folder_a_member(fresh_hub):
    fresh_hub._prompt_choice = lambda title, label, options: options[0]
    fresh_hub._action_initialize_experiment()
    assert [m.name for m in fresh_hub._project.members()] == ["rep_a", "rep_b_bare"]
    assert not fresh_hub._warned


def test_initialize_existing_directory_says_when_there_is_nothing_to_do(fresh_hub):
    fresh_hub._prompt_choice = lambda title, label, options: options[0]
    fresh_hub._action_initialize_experiment()
    fresh_hub._action_initialize_experiment()
    assert "already has a" in fresh_hub._warned[-1]


def test_the_member_actions_wait_for_a_project(fresh_hub, tmp_path):
    """A member with nothing to inherit from is not a member."""
    assert all(b.isEnabled() for b in fresh_hub._member_action_buttons)
    bare = tmp_path / "not_a_project"
    bare.mkdir()
    fresh_hub._set_selection(bare)
    fresh_hub._refresh_all()
    assert not any(b.isEnabled() for b in fresh_hub._member_action_buttons)


def test_the_fourth_project_button_only_ever_edits(fresh_hub, tmp_path):
    """It is the editor for the Project that is open, and nothing else.

    Writing a project.yaml into a directory that has none is what 'Initialize
    existing directory…' does; having this button do it too gave the card two
    controls with one behaviour.
    """
    assert fresh_hub._btn_edit_project_cfg.text() == "Project design…"
    assert fresh_hub._btn_edit_project_cfg.isEnabled()

    bare = tmp_path / "not_a_project"
    bare.mkdir()
    fresh_hub._set_selection(bare)
    fresh_hub._refresh_all()
    assert fresh_hub._btn_edit_project_cfg.text() == "Project design…"
    assert not fresh_hub._btn_edit_project_cfg.isEnabled()

    ## And it refuses rather than quietly creating one, naming the button
    ## that does create it.
    fresh_hub._action_edit_project_config()
    assert "Initialize existing directory" in fresh_hub._warned[-1]
    assert not (bare / "project.yaml").exists()


def test_the_summary_line_describes_what_is_loaded(fresh_hub):
    text = fresh_hub._project_summary.text()
    assert "States" in text and "Standard Lifespan" in text
    assert "1 member(s)" in text
    assert "rep_b_bare" in text                     # the unconfigured folder


# ── the project.yaml editor the three ways in share ────────────────────────

def test_project_info_dialog_creates_the_directory_it_is_given(qapp, tmp_path):
    from pysurvanalysis.apps.project_dialogs import ProjectInfoDialog
    from pysurvanalysis.domain import Project

    target = tmp_path / "brand_new"
    dialog = ProjectInfoDialog(None, start_dir=str(target))
    dialog.name_edit.setText("Brand new")
    dialog.question_edit.setText("Does it help?")
    ## No factors editor: factors are discovered per member (ADR-0011).
    assert not hasattr(dialog, "factors_table")
    dialog.accept()

    assert dialog.saved_dir == str(target.resolve())
    project = Project(target)
    assert project.name == "Brand new"
    assert project.question == "Does it help?"
    assert project.type_key == "standard_lifespan"
    assert "factors" not in project.defaults
    ## Every Project ships a batch script, however it was made.
    assert [s["name"] for s in project.scripts()] == ["batch"]


def test_editing_a_project_carries_through_what_the_form_does_not_own(qapp, project):
    """Scripts, styles, a key from a future version: an edit here must not be
    a truncation."""
    from pysurvanalysis.apps.project_dialogs import ProjectInfoDialog
    from pysurvanalysis.domain import Project

    project.config["defaults"]["something_new"] = {"kept": True}
    ## A pre-Focus factors block is carried, not edited: members may still be
    ## inheriting it until they migrate it into their own Focus.
    project.config["defaults"]["factors"] = {"Genotype": ["wt", "mut"]}
    project.save()

    dialog = ProjectInfoDialog(None, start_dir=str(project.directory))
    assert dialog.name_edit.text() == "Test project"
    assert dialog.type_combo.currentData() == "standard_lifespan"
    dialog.question_edit.setText("A sharper question")
    dialog.accept()

    reloaded = Project(project.directory)
    assert reloaded.question == "A sharper question"
    assert reloaded.type_key == "standard_lifespan"
    assert reloaded.defaults["something_new"] == {"kept": True}
    assert reloaded.defaults["factors"] == {"Genotype": ["wt", "mut"]}
    assert [s["name"] for s in reloaded.scripts()] == ["batch"]


def test_initializing_infers_the_type_from_what_is_already_there(qapp, tmp_path):
    """A study started before there were Projects already knows its type;
    offering the alphabetically-first one would propose one its own contents
    refute."""
    from pysurvanalysis.apps.project_dialogs import ProjectInfoDialog
    from pysurvanalysis.domain import Project
    from tests.conftest import make_experiment_dir

    legacy = tmp_path / "legacy_study"
    make_experiment_dir(legacy / "run1", type_key="standard_lifespan")

    dialog = ProjectInfoDialog(None, start_dir=str(legacy),
                               initialize_existing=True)
    assert dialog.type_combo.currentData() == "standard_lifespan"
    assert dialog.name_edit.text() == "legacy_study"     # keeps its own name
    dialog.accept()

    project = Project(legacy)
    assert project.type_key == "standard_lifespan"
    assert [m.name for m in project.members()] == ["run1"]
    assert project.validate() == []


def test_initializing_refuses_a_directory_that_is_already_a_project(qapp, project,
                                                                    monkeypatch):
    from pysurvanalysis.apps import project_dialogs

    warned = []
    monkeypatch.setattr(project_dialogs.QMessageBox, "warning",
                        lambda *a, **k: warned.append(a[-1]))
    dialog = project_dialogs.ProjectInfoDialog(
        None, start_dir=str(project.directory), initialize_existing=True)
    assert dialog._resolved_target() is None
    assert warned and "already a Project" in warned[-1]


def test_member_configs_dialog_lists_both_states_and_creates_the_missing(
        qapp, project, monkeypatch):
    from pysurvanalysis.apps.project_dialogs import MemberConfigsDialog
    from PyQt6.QtWidgets import QMessageBox
    from pysurvanalysis.apps import project_dialogs

    (project.directory / "rep_c").mkdir()
    dialog = MemberConfigsDialog(None, project)
    assert [(r.name, r.configured) for r in dialog._rows] == [
        ("rep_a", True), ("rep_b", True), ("rep_c", False)]
    assert dialog._btn_create_all.isEnabled()

    monkeypatch.setattr(project_dialogs.QMessageBox, "question",
                        lambda *a, **k: QMessageBox.StandardButton.Yes)
    dialog._create_all_missing()
    assert all(r.configured for r in dialog._rows)
    assert dialog.changed
    assert not dialog._btn_create_all.isEnabled()


def test_no_panel_asks_for_more_width_than_it_gets(hub, qapp):
    """A panel clips rather than scrolls sideways, so over-wide content just
    disappears — silently, and only for whoever has the narrowest labels.

    Measured against every panel, not just the one that broke: the failure is
    a button row whose labels do not fit, and any card can grow one.
    """
    for key, panel in hub._panels.items():
        hub._open_panel_for(key)
        qapp.processEvents()
        host = panel._scroll.widget()
        ## Each panel's OWN width — the experiment sub-panels are narrower
        ## than the container panels — minus the frame and host margins the
        ## content does not get (see TilePanel.__init__).
        available = panel._panel_width - 8 - 16
        assert host.minimumSizeHint().width() <= available, (
            f"the {key} panel needs {host.minimumSizeHint().width()}px of "
            f"content width but has {available}px")
    hub.close_panel()


# ── publication figures live in two places, not four ───────────────────────

def test_the_plots_panel_holds_only_contributed_actions(hub):
    """Authoring a figure is Plot Editor work and rendering one is a Project
    action, so neither belongs on this tile."""
    from PyQt6.QtWidgets import QAbstractButton

    cards = hub._panels["plots"].cards()
    assert cards == [hub._plot_actions_card]
    labels = [b.text() for c in cards for b in c.findChildren(QAbstractButton)]
    assert not [t for t in labels if "figure" in t.lower() or "editor" in t.lower()]


def test_rendering_figures_is_a_project_action_over_every_member(hub, tmp_path,
                                                                 monkeypatch):
    """One implementation, shared with a Batch Run: the rule about which
    members get figures (ADR-0005) is stated in the action, not twice."""
    from pysurvanalysis.script_editor import project_actions

    calls = []
    monkeypatch.setattr(project_actions, "run_script",
                        lambda project, steps, **kw: calls.append((project, steps)))
    monkeypatch.setattr(hub, "_spawn", lambda _name, fn: fn())

    hub._fig_format.setCurrentText("pdf")
    hub._action_render_figures()
    assert len(calls) == 1
    project, steps = calls[0]
    assert project is hub._project                  # the Project, not a member
    assert steps == [{"action": "render_publication_figures", "format": "pdf"}]


def test_rendering_figures_needs_a_project_not_an_experiment(fresh_hub, tmp_path):
    bare = tmp_path / "nothing"
    bare.mkdir()
    fresh_hub._set_selection(bare)
    fresh_hub._refresh_all()
    fresh_hub._action_render_figures()
    assert fresh_hub._warned and "Select a Project first" in fresh_hub._warned[-1]


def test_the_plot_editor_resolves_a_member_from_the_project_panel(fresh_hub,
                                                                  monkeypatch):
    """It is the only way into the editor now, so it resolves a subject rather
    than refusing without a loaded experiment.

    Specs are still per-experiment (ADR-0005) — the button just answers "which
    member" from the panel it lives on instead of making the user load one.
    """
    opened = []

    class _FakeEditor:
        def __init__(self, experiment):
            opened.append(experiment.name)

        def show(self):
            pass

    import pysurvanalysis.apps.plot_editor as pe
    monkeypatch.setattr(pe, "PlotEditorWindow", _FakeEditor)

    ## One member: no question to ask.
    fresh_hub._action_open_plot_editor()
    assert opened == ["rep_a"]

    ## Two members and a selected row: the selection decides.
    fresh_hub._prompt_choice = lambda *a, **k: pytest.fail(
        "should not ask when a row is selected")
    fresh_hub._prompt_text = lambda *a, **k: "rep_z"
    fresh_hub._finish_new_member_config = lambda *a, **k: None
    fresh_hub._action_create_experiment()
    row = next(r for r in range(fresh_hub._members_table.rowCount())
               if fresh_hub._members_table.item(r, 0).text() == "rep_z")
    fresh_hub._members_table.selectRow(row)
    fresh_hub._action_open_plot_editor()
    assert opened[-1] == "rep_z"


def test_the_plot_editor_asks_which_member_when_nothing_points_at_one(fresh_hub,
                                                                     monkeypatch):
    import pysurvanalysis.apps.plot_editor as pe

    opened = []

    class _FakeEditor:
        def __init__(self, experiment):
            opened.append(experiment.name)

        def show(self):
            pass

    monkeypatch.setattr(pe, "PlotEditorWindow", _FakeEditor)
    fresh_hub._prompt_text = lambda *a, **k: "rep_z"
    fresh_hub._finish_new_member_config = lambda *a, **k: None
    fresh_hub._action_create_experiment()
    fresh_hub._members_table.clearSelection()

    asked = []
    fresh_hub._prompt_choice = lambda title, label, options: (
        asked.append(options) or options[-1])
    fresh_hub._action_open_plot_editor()
    assert asked == [["rep_a", "rep_z"]]
    assert opened == ["rep_z"]


# ── the Plot Editor's expanded controls ────────────────────────────────────

@pytest.fixture
def editor(qapp, tmp_path):
    from pysurvanalysis.apps.plot_editor import PlotEditorWindow
    from pysurvanalysis.domain import SurvivalExperiment
    from tests.conftest import make_experiment_dir

    directory = make_experiment_dir(tmp_path / "curated")
    window = PlotEditorWindow(SurvivalExperiment(directory))
    window.resize(1300, 900)
    ## The curves are not known until the lifetables are read, which happens
    ## on the first render.
    window._refresh_preview()
    yield window
    window.close()


def test_every_style_field_is_reachable_from_the_form(editor):
    """A style with forty fields fails silently: a control is added, its field
    is never harvested, and the figure just ignores it.

    So the mapping tables are asserted to COVER the dataclass. ``name`` is the
    Style's identity — chosen by the Save dialog, not edited in the form.
    """
    from dataclasses import fields

    from pysurvanalysis import pubfigures as pf

    mapped = {f for _attr, f in (editor._NUMBERS + editor._FLAGS
                                 + editor._CHOICES + editor._COLOURS)}
    mapped |= {"font_family", "risk_table_times", "palette", "palette_cycle"}
    declared = {f.name for f in fields(pf.PlotStyle)} - {"name"}
    assert declared - mapped == set(), \
        f"style fields with no control: {sorted(declared - mapped)}"


def test_every_mapped_control_round_trips(editor):
    """Load → harvest must be lossless, or an edit made in one card is undone
    by switching to another figure and back."""
    style = editor.style
    style.show_points = True
    style.point_stroke = 0.7
    style.point_shape = "s"
    style.point_at = "all"
    style.point_fill = "none"
    style.title_pt = 13.0
    style.tick_pt = 6.5
    style.text_color = "#223344"
    style.grid = "y"
    style.strip_style = "boxed"
    style.panel_border = True
    style.panel_bg = "#fafafa"
    style.line_pt = 1.4
    style.risk_table_times = [0.0, 25.0, 50.0]

    editor._load_style_into_form()
    _spec, harvested = editor._harvest()

    assert harvested.show_points is True
    assert harvested.point_stroke == 0.7
    assert harvested.point_shape == "s"
    assert harvested.point_at == "all"
    assert harvested.point_fill == "none"
    assert harvested.title_pt == 13.0
    assert harvested.tick_pt == 6.5
    assert harvested.text_color == "#223344"
    assert harvested.grid == "y"
    assert harvested.strip_style == "boxed"
    assert harvested.panel_border is True
    assert harvested.panel_bg == "#fafafa"
    assert harvested.line_pt == 1.4
    assert harvested.risk_table_times == [0.0, 25.0, 50.0]


def test_a_swatch_left_on_its_cycle_colour_is_not_pinned(editor):
    """A per-curve colour means "explicitly assigned" — and belongs to the
    Focus now, not the figure's Style (ADR-0005, third amendment).

    Without this, merely opening the editor and touching anything would pin
    every curve's colour, and the fallback cycle would stop meaning anything.
    """
    assert set(editor._series_swatches) == {"ctrl", "drug"}
    _spec, style = editor._harvest()
    assert style.palette == {} and editor._focus_colours == {}

    editor._series_swatches["drug"].set_color("#aa3355")
    _spec, style = editor._harvest()
    assert editor._focus_colours == {"drug": "#aa3355"}
    assert style.palette == {}                    # one source, the Focus

    editor._reset_series_colours()
    _spec, style = editor._harvest()
    assert style.palette == {} and editor._focus_colours == {}


def test_saving_a_figure_writes_its_curve_colours_into_the_focus(editor):
    from pysurvanalysis.domain import config as cfgmod

    editor._series_swatches["drug"].set_color("#aa3355")
    editor._save_spec()
    written = cfgmod.load_config(editor.experiment.directory)
    assert written["focuses"]["Factorial"]["colours"] == {"drug": "#aa3355"}
    assert "Curve colours saved to Focus Factorial" in editor._status.currentMessage()


def test_the_at_risk_times_field_ignores_a_half_typed_list(editor):
    """It is read on every edit, so a list mid-typing is not an error."""
    editor._risk_times.setText("0, 20, , 40x, 60")
    _spec, style = editor._harvest()
    assert style.risk_table_times == [0.0, 20.0, 60.0]


def test_the_plot_editor_has_no_output_log(editor):
    """Nothing in this window streams.

    The log printed four things: a failure the preview already states in full,
    and three one-line save confirmations. A 150px terminal for those was
    space taken from the figure, so the confirmations moved to the status bar.
    """
    from pysurvanalysis.ui import OutputLog

    assert not editor.findChildren(OutputLog)
    assert not hasattr(editor, "_log")


def test_saving_confirms_on_the_status_bar(editor):
    editor._save_spec()
    message = editor._status.currentMessage()
    assert "Saved" in message and "plot_specs.yaml" in message


def test_save_writes_only_the_current_figure(editor):
    """The working set fills defaults for the whole Plot Set so every figure
    is editable — but only what the user saves over lands in the yaml, or a
    render would produce every possible plot instead of the curated ones."""
    from pysurvanalysis import pubfigures as pf
    from pysurvanalysis.domain import config as cfgmod

    editor._title_edit.setText("Only me")
    editor._save_spec()
    payload = cfgmod.read_yaml(editor._specs_root / cfgmod.SPECS_FILENAME)
    current = editor._current_id
    assert list(payload["plots"]) == [current]
    assert payload["plots"][current]["title"] == "Only me"
    ## And the style it references was saved with it, under the figure's own
    ## name: a spec against an unsaved style would render with the stale copy
    ## on disk.
    assert payload["plots"][current]["style"] == current
    assert current in payload["styles"]


def test_a_failed_preview_still_says_so_in_the_preview(editor, monkeypatch):
    """It was said twice — in the label and in the log. Removing the log must
    not have removed the message."""
    from pysurvanalysis import pubfigures as pf

    def _boom(*_a, **_k):
        raise ValueError("boom")

    monkeypatch.setattr(pf, "build_ggplot", _boom)
    editor._refresh_preview()
    assert editor._preview.text() == "Preview failed:\nboom"


def test_the_reference_line_is_governed_by_its_checkbox(editor):
    """Unchecked = no line. "none" used to be spelled -1.0, which both hid a
    legal value (a log-log reference is negative) and made "no line" a thing
    you scroll to rather than a thing you say."""
    assert editor._ref_check.isChecked()          # KM seeds the 0.5 median line

    editor._ref_check.setChecked(False)
    spec, _style = editor._harvest()
    assert spec.reference_line is None
    assert not editor._reference_line.isEnabled()

    editor._ref_check.setChecked(True)
    editor._reference_line.setValue(-0.25)        # legal now: log-log space
    spec, _style = editor._harvest()
    assert spec.reference_line == -0.25

    editor._load_spec_into_form()                 # and it round-trips
    assert editor._ref_check.isChecked()
    assert editor._reference_line.value() == -0.25


def test_export_writes_to_project_figures_without_asking(editor, monkeypatch):
    """One click, one file: the figure lands in <container>/figures/ named for
    the plot, and a taken name gets _1, _2… rather than overwriting — so two
    iterations of a figure can sit side by side."""
    import PyQt6.QtWidgets as qtw

    monkeypatch.setattr(
        qtw.QFileDialog, "getSaveFileName",
        staticmethod(lambda *a, **k: pytest.fail("export must not open a "
                                                 "file dialog")))
    editor._export()
    editor._export()
    figures = editor._specs_root / "figures"
    current = editor._current_id
    assert sorted(p.name for p in figures.iterdir()) == [
        f"{current}_Factorial.svg", f"{current}_Factorial_1.svg"]
    assert str(figures) in editor._status.currentMessage()


def test_add_directory_refuses_a_folder_already_inside_the_project(fresh_hub,
                                                                   monkeypatch):
    """Add directory is strictly the way in from OUTSIDE (ADR-0010): for a
    folder already in the Project it overlapped Initialize with stricter
    rules, so an empty inside folder failed confusingly here and worked
    there. Now it refuses and names the right button."""
    import PyQt6.QtWidgets as qtw

    inside = fresh_hub._project.directory / "rep_b_bare"
    monkeypatch.setattr(qtw.QFileDialog, "getExistingDirectory",
                        staticmethod(lambda *a, **k: str(inside)))
    fresh_hub._action_add_directory()
    assert "Initialize existing directory" in fresh_hub._warned[-1]
    assert not (inside / "survival_config.yaml").exists()


def test_pyplot_runs_on_agg_so_worker_figures_are_thread_safe(hub):
    """Analyses run on worker threads and build their figures with pyplot.
    Under the auto-selected QtAgg backend every one constructed a Qt canvas
    off the main thread — a warning per figure, and a genuine hazard. Nothing
    needs pyplot's GUI machinery: tabs re-bind explicitly with
    FigureCanvasQTAgg."""
    import matplotlib

    assert matplotlib.get_backend().lower() == "agg"


def test_the_facet_field_offers_the_real_factors(editor):
    """A combo of the experiment's declared factors, not free text: a typed
    name that matched nothing was silently ignored."""
    items = [(editor._facet_by.itemText(i), editor._facet_by.itemData(i))
             for i in range(editor._facet_by.count())]
    assert items == [("(none)", ""), ("Genotype", "Genotype"),
                     ("Treatment", "Treatment")]

    editor._plot_combo.setCurrentText("km_faceted")
    assert editor._facet_by.currentData() == "Genotype"   # the seeded default
    editor._facet_by.setCurrentIndex(editor._facet_by.findData("Treatment"))
    spec, _style = editor._harvest()
    assert spec.facet_by == "Treatment"

    editor._load_spec_into_form()                          # round-trips
    assert editor._facet_by.currentData() == "Treatment"


def test_apply_exclusions_is_a_script_step_not_a_button(hub):
    """As a button it dropped a hard-coded group from a context discarded one
    line later, while every real run already applies the config's active
    Exclusion Group. In a script it is real: steps share a context, so a
    script can run under a different group than the config's."""
    from pysurvanalysis.script_editor import actions as action_mod

    _load_first_member(hub)
    labels = _button_labels(hub._analyze_card)
    assert "Apply exclusions" not in labels
    ## Same figures as the Chamber QC viewer, minus the flagging and Save
    ## Exclusions that make the viewer worth opening — one way in, not two.
    assert "Chamber QC overlay" not in labels
    assert "Run analysis" in labels
    registry = action_mod.registry_for(hub._experiment.type)
    assert "apply_exclusions" in registry
    assert "chamber_overlay_qc" in registry


def test_the_tools_tile_is_gone(hub):
    """Every Tools button duplicated a control that lives where the work is:
    Validate config → the Project panel's Validate YAMLs (standalone case
    included), Clear log → the output area's Clear output, Upgrade / Wrap in
    a project → the Create/Load card's Create and Initialize. The freed strip
    goes to the status panel."""
    assert "tools" not in hub._tiles
    assert "tools" not in hub._panels
    assert not hasattr(hub, "_action_upgrade")
    assert not hasattr(hub, "_action_wrap_in_project")
    assert not hasattr(hub, "_action_open_analysis")


def test_validate_yamls_checks_a_standalone_experiment(qapp, standalone):
    """ADR-0003: a standalone loads without a Project, and its one config
    still deserves the Validate button."""
    from pysurvanalysis.apps.hub import HubWindow

    window = HubWindow(str(standalone.directory))
    try:
        assert window._project is None and window._experiment is not None
        window._action_validate_project()
        assert "config is valid" in window._log.toPlainText()
    finally:
        window.close()


# ── the Focus window ───────────────────────────────────────────────────────

@pytest.fixture
def focus_member(tmp_path):
    from pysurvanalysis.domain import Project
    from tests.conftest import make_experiment_dir

    root = tmp_path / "fw"
    Project.create(root, name="FW")
    make_experiment_dir(root / "rep_a", minimal=True, n_per_cell=10, seed=1)
    make_experiment_dir(root / "rep_b", minimal=True, n_per_cell=10, seed=2,
                        focus="Theirs")
    return Project(root).member("rep_a")


def test_the_focus_window_authors_a_focus(qapp, focus_member):
    from pysurvanalysis.apps.focus_window import FocusWindow
    from pysurvanalysis.domain import config as cfgmod

    window = FocusWindow(None, focus_member, new=True)
    try:
        window._name.setText("Drug, by genotype")
        window._on_edit()
        ## Keep only the drug level of Treatment: a filter, not a label.
        box = window._boxes["Treatment"]
        box.levels.item(0).setCheckState(Qt.CheckState.Unchecked)   # ctrl
        ## Reverse Genotype's display order, but baseline on wt explicitly.
        geno = window._boxes["Genotype"]
        geno.levels.setCurrentRow(1)
        geno._move(-1)
        geno.reference.setCurrentIndex(geno.reference.findData("wt"))
        window._on_edit()
        assert "only Treatment = drug" in window._preview.text()
        assert "offers a comparison between treatments" in window._preview.text()
        assert "Factorial Battery" not in window._preview.text()
        window.accept()
    finally:
        window.close()
    written = cfgmod.load_config(focus_member.directory)["focuses"]["Drug, by genotype"]
    assert written["factors"] == {"Genotype": ["mut", "wt"], "Treatment": ["drug"]}
    assert written["reference"] == {"Genotype": "wt"}


def test_every_level_list_shows_four_rows(qapp, focus_member):
    """A two-level factor's list collapsed to one visible row on Windows,
    where rows run taller than the 22px its height was guessed from."""
    from pysurvanalysis.apps.focus_window import VISIBLE_LEVELS, FocusWindow

    window = FocusWindow(None, focus_member)
    try:
        window.show()
        qapp.processEvents()
        for factor, box in window._boxes.items():
            levels = box.levels
            assert (levels.viewport().height()
                    >= VISIBLE_LEVELS * levels.sizeHintForRow(0)), factor
    finally:
        window.close()


def test_a_colour_picked_on_an_auto_swatch_is_kept(qapp, monkeypatch):
    """The dialog carries its alpha through a pick, and an auto swatch opened
    it at alpha 0 — so every colour chosen came back as "none". Parented to
    the swatch, it also inherited the swatch's button stylesheet."""
    from PyQt6.QtGui import QColor
    from PyQt6.QtWidgets import QColorDialog, QWidget

    from pysurvanalysis.apps.plot_editor import ColorButton

    seen = {}

    def _get_color(initial, parent, *_args):
        seen["parent"] = parent
        picked = QColor("#ff0000")
        picked.setAlpha(initial.alpha())     # what the real dialog does
        return picked

    monkeypatch.setattr(QColorDialog, "getColor", staticmethod(_get_color))
    host = QWidget()
    swatch = ColorButton("", host)
    swatch._pick()
    assert swatch.color() == "#ff0000"
    assert seen["parent"] is host


def test_renaming_in_the_focus_window_moves_the_results(qapp, focus_member):
    from pysurvanalysis.apps.focus_window import FocusWindow

    focus_member.run_analysis()
    window = FocusWindow(None, focus_member, select="Factorial")
    try:
        window._name.setText("Main")
        window._on_edit()
        window.accept()
    finally:
        window.close()
    assert focus_member.outputs("Main").summary.is_file()
    assert not (focus_member.analysis_dir / "Factorial").exists()
    assert focus_member.status().focuses[0].state == "analysed"


def test_deleting_in_the_focus_window_orphans_the_results(qapp, focus_member):
    from pysurvanalysis.apps.focus_window import FocusWindow
    from pysurvanalysis.domain.focus import Focus

    focus_member.save_focuses(focus_member.focuses()
                              + [Focus("Other", {"Genotype": ["wt", "mut"]})])
    (focus_member.analysis_dir / "Factorial").mkdir(parents=True)
    window = FocusWindow(None, focus_member, select="Factorial")
    try:
        window._delete()
        window.accept()
    finally:
        window.close()
    assert [f.name for f in focus_member.focuses()] == ["Other"]
    assert focus_member.orphaned_results() == ["Factorial"]


def test_copy_focuses_from_checks_them_against_this_member(qapp, focus_member,
                                                           monkeypatch):
    import PyQt6.QtWidgets as qtw

    from pysurvanalysis.apps.focus_window import FocusWindow

    monkeypatch.setattr(qtw.QInputDialog, "getItem",
                        staticmethod(lambda *a, **k: ("rep_b", True)))
    window = FocusWindow(None, focus_member)
    try:
        window._copy_from()
        assert [f.name for f in window._focuses] == ["Factorial", "Theirs"]
    finally:
        window.close()


def test_import_from_defined_plots_offers_only_rectangular_plots(qapp, tmp_path):
    from pysurvanalysis.apps.focus_window import FocusWindow
    from pysurvanalysis.domain import SurvivalExperiment, config as cfgmod
    from tests.conftest import write_dlife_workbook

    directory = tmp_path / "dp"
    write_dlife_workbook(directory / "data" / "dp.xlsx", defined_plots={
        "Bs": ["b/a", "b/b"], "Diagonal": ["b/a", "a/b"]})
    cfgmod.save_config(directory, {"input": {"format": "excel"}})
    window = FocusWindow(None, SurvivalExperiment(directory))
    offered: list = []

    def _pick(_title, rows):
        offered.extend(rows)
        return [label for label, _tip, ok in rows if ok]

    window._pick_many = _pick
    try:
        window._import_defined()
        assert {(label, ok) for label, _tip, ok in offered} == {
            ("Bs", True), ("Diagonal", False)}
        assert [f.name for f in window._focuses] == ["Unfiltered", "Bs"]
        assert window._focuses[1].factors == {"Genotype": ["b"],
                                              "Treatment": ["a", "b"]}
    finally:
        window.close()


def test_the_qc_viewer_shows_only_the_active_focus(qapp, tmp_path):
    from pysurvanalysis.apps.qc_viewer import QcViewerWindow
    from pysurvanalysis.domain import config as cfgmod
    from pysurvanalysis.domain.focus import Focus
    from tests.conftest import write_dlife_workbook

    directory = tmp_path / "qc"
    write_dlife_workbook(directory / "data" / "qc.xlsx")
    cfgmod.save_config(directory, {"input": {"format": "excel"}})
    focus = Focus("Bs", {"Genotype": ["b"], "Treatment": ["a", "b"]})
    viewer = QcViewerWindow(str(directory), focus=focus)
    try:
        assert sorted(viewer._panels) == ["a", "b"]       # Focus labels
        viewer._focus_box.setChecked(False)             # every chamber
        assert sorted(viewer._panels) == ["a/a", "a/b", "b/a", "b/b"]
    finally:
        viewer.close()


# ── reports open as tabs in the output dock ───────────────────────────────

@pytest.fixture
def report_hub(own_hub):
    """``own_hub``, torn down fully: a Hub whose log was written to segfaulted
    at interpreter exit when only ``close()`` was called on it."""
    yield own_hub
    own_hub.deleteLater()
    QApplication.processEvents()


def _tab_titles(hub):
    dock = hub._plots
    return [dock.tabText(i) for i in range(dock.count())]


def _finish(hub):
    """Wait for the worker, then let its queued signals reach the GUI thread."""
    worker = hub._worker
    assert worker is not None
    worker.wait(120000)
    for _ in range(5):
        QApplication.processEvents()


def test_the_project_report_opens_as_a_tab(report_hub):
    hub = report_hub
    hub._action_project_report()
    _finish(hub)
    assert "own_report" in _tab_titles(hub)
    ## A second run replaces the tab rather than adding one.
    hub._action_project_report()
    _finish(hub)
    assert _tab_titles(hub).count("own_report") == 1
    ## The PDF is still written beside it.
    assert (hub._project.directory / "own_report.pdf").is_file()


def test_a_member_report_opens_as_a_tab(report_hub):
    hub = report_hub
    _load_first_member(hub)
    hub._run_action("run_analysis")
    _finish(hub)
    titles = [t for t in _tab_titles(hub) if t.startswith("rep_a_report")]
    assert len(titles) == 1
    hub._run_action("run_analysis")
    _finish(hub)
    assert len([t for t in _tab_titles(hub) if t.startswith("rep_a_report")]) == 1


def test_view_reports_opens_tabs(report_hub, monkeypatch):
    hub = report_hub
    hub._action_project_report()
    _finish(hub)
    _load_first_member(hub)
    hub._run_action("run_analysis")
    _finish(hub)
    hub._plots.clear_figures()
    monkeypatch.setattr(hub, "_open_pdf", lambda p: pytest.fail("PDF viewer used"))
    hub._action_view_reports()
    titles = _tab_titles(hub)
    assert "own_report" in titles
    assert any(t.startswith("rep_a_report") for t in titles)


def test_a_missing_markdown_logs_and_opens_nothing(report_hub, tmp_path):
    hub = report_hub
    before = _tab_titles(hub)
    assert hub.open_report(tmp_path / "gone.md", "gone_report") is False
    assert _tab_titles(hub) == before
    assert "gone_report" in hub._log.toPlainText()


def test_an_old_report_without_markdown_falls_back_to_the_pdf(report_hub, monkeypatch):
    hub = report_hub
    pdf = hub._project.report_path
    pdf.write_bytes(b"%PDF-1.4\n")
    opened = []
    monkeypatch.setattr(hub, "_open_pdf", lambda p: opened.append(p) or True)
    before = _tab_titles(hub)
    hub._action_view_reports()
    assert opened == [pdf]
    assert _tab_titles(hub) == before
    assert "no Markdown copy" in hub._log.toPlainText()


def test_report_figures_resolve_beside_the_markdown(qapp, tmp_path):
    from PyQt6.QtGui import QImage

    from pysurvanalysis.ui import ZoomableMarkdownView

    image = QImage(20, 10, QImage.Format.Format_RGB32)
    image.fill(0xFF0000)
    assert image.save(str(tmp_path / "fig.png"))
    md = tmp_path / "report.md"
    md.write_text("# T\n\n![alt](fig.png)\n", encoding="utf-8")
    view = ZoomableMarkdownView(md)
    from PyQt6.QtCore import QUrl
    from PyQt6.QtGui import QTextDocument

    loaded = view._browser.loadResource(
        QTextDocument.ResourceType.ImageResource.value, QUrl("fig.png"))
    assert loaded is not None and not loaded.isNull()
