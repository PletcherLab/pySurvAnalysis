"""Action registry for the visual Script Editor.

Each action wraps an existing function in :mod:`pysurvanalysis` and
exposes its parameters via :class:`ParamSpec` for the inspector form.
The registry mirrors PyTrackingAnalysis's pattern.
"""

from __future__ import annotations

from typing import Any

from labkit.ui.theme import Category

from ..plotting import SMOOTHED_HAZARD_SIGMA
from .spec import Action, ParamSpec, ProjectRunContext, RunContext, step_problems  # noqa: F401


# ---------------------------------------------------------------------------
# Specs
# ---------------------------------------------------------------------------

def _parse_list(s: Any) -> list:
    if s is None:
        return []
    if isinstance(s, (list, tuple)):
        return list(s)
    return [x.strip() for x in str(s).split(",") if x.strip()]


def _require_data(ctx: RunContext, action: str) -> None:
    if ctx.data is None:
        raise RuntimeError(
            f"{action}: no data loaded — add a 'Load data' step first."
        )


def focus_into(ctx: RunContext, focus) -> None:
    """Point *ctx* at *focus*: cut its slice from the loaded frame.

    Downstream state computed for another slice (lifetables, a result) is
    dropped, so nothing from one Focus can leak into the next.
    """
    from ..domain.focus import apply_focus

    ctx.focus = focus
    ctx.lifetables = None
    ctx.result = None
    if ctx.raw_data is not None:
        ctx.data = apply_focus(ctx.raw_data, focus)
        ctx.factors = list(focus.varying_factors)
    else:
        ## Whatever is in `data` was cut for another Focus (a run_analysis
        ## leaves its own slice there); keeping it would judge this Focus by
        ## the last one's treatments.
        ctx.data = None


def _model_inputs(params: dict, ctx: RunContext) -> tuple:
    """``(frame, factors, selected)`` for a general Cox/RMST step.

    Under a Focus the default factors are its varying ones — a factor the
    Focus pools over must not quietly re-enter the model — and the frame puts
    each Reference Level first.
    """
    selected = _parse_list(params.get("factors"))
    data = ctx.data
    if ctx.focus is not None:
        from ..domain.focus import model_frame

        data = model_frame(ctx.data, ctx.focus)
        selected = selected or list(ctx.focus.varying_factors)
    selected = selected or (ctx.factors or [])
    factors = ctx.factors or selected
    return data, list(dict.fromkeys(list(factors) + list(selected))), selected


def _figure_options(ctx: RunContext) -> dict:
    """The keywords a quick-look figure takes from its context — the
    experiment's time label, the Focus's colours and display names — from
    the same function the Plot Set uses, so a script's figure draws a Focus
    exactly as the saved ones do."""
    from .. import plot_registry

    return plot_registry.figure_options(ctx.experiment, ctx.focus)


def applied_exclusion_group(ctx: RunContext) -> str | None:
    """The Exclusion Group this run applies, as its outputs must name it.

    The config's active group, then every group an ``apply_exclusions`` step
    added, joined with `` + `` — so a report never names one group while
    counting the chambers of two.
    """
    base = ctx.experiment.exclusion_group if ctx.experiment is not None else None
    names = [base] if base else []
    names += [g for g in (ctx.script_groups or []) if g not in names]
    return " + ".join(names) or None


def applied_experiment(ctx: RunContext):
    """``(experiment, extra_excluded)`` for an analysis this step runs.

    With no extra group, the experiment itself. With one, a shallow copy whose
    in-memory config names :func:`applied_exclusion_group` — the pipeline
    stamps the report and the Run Summary from the config, so this is what
    makes them say what was actually removed — and every chamber removed
    passed explicitly. A copy, not the experiment: the Hub holds the loaded
    experiment while the run happens, and must never see the script's group
    as the config's. The Run Summary then differs from the config, so the
    Hub shows the result as Out of Date — true: the config alone would not
    reproduce it. The command line's ``run --exclusion-group`` uses it too.
    """
    import copy

    experiment = ctx.experiment
    extra = set(ctx.excluded_chambers or set())
    label = applied_exclusion_group(ctx)
    if label == experiment.exclusion_group:
        return experiment, extra
    ## Before the copy: materialising writes and re-reads the config, which
    ## on the copy would replace the group set below.
    experiment.materialize_focuses()
    applied = copy.copy(experiment)
    config = dict(experiment.config)
    config["exclusions"] = {"group": label}
    applied.config = config
    return applied, set(experiment.excluded_chambers(strict=True)) | extra


# ---------------------------------------------------------------------------
# Action implementations
# ---------------------------------------------------------------------------

def _exec_load_data(params: dict, ctx: RunContext) -> None:
    from .. import data_loader

    # An Experiment Directory is self-describing: its config names the format,
    # the columns, the censoring policy and the Exclusion Group, so nothing has
    # to be guessed from the run context. Factors are discovered from the data,
    # and the step's Focus — when it runs under one — selects the slice.
    if ctx.experiment is not None:
        raw, factors = ctx.experiment.load(extra_excluded=ctx.excluded_chambers)
        ctx.raw_data, ctx.factors = raw, factors
        ctx.exclusion_group = applied_exclusion_group(ctx)
        group = f" · exclusion group '{ctx.exclusion_group}'" if ctx.exclusion_group else ""
        if ctx.focus is None:
            ctx.data = raw
            ctx.log(f"Loaded {len(raw)} individuals · factors={factors}{group}")
            return
        focus_into(ctx, ctx.focus)
        ctx.log(
            f"Loaded {len(ctx.data)} individuals under Focus {ctx.focus.name!r} · "
            f"{ctx.data['treatment'].nunique()} treatment(s){group}"
        )
        return

    if ctx.project_dir is None:
        raise RuntimeError("load_data: no project directory in context")
    fmt = ctx.input_format or "excel"
    pdir = ctx.project_dir
    target = None
    if fmt == "excel":
        for f in pdir.glob("*.xlsx"):
            target = f
            break
    else:
        for ext in ("*.csv", "*.tsv"):
            for f in pdir.glob(ext):
                target = f
                break
            if target is not None:
                break
    if target is None:
        raise RuntimeError("load_data: no input file found")
    kwargs = dict(
        assume_censored=ctx.assume_censored,
        excluded_chambers=ctx.excluded_chambers or set(),
    )
    if fmt == "csv_long":
        kwargs["csv_format"] = "long"
    elif fmt == "csv_wide":
        if not ctx.wide_factor_names:
            raise RuntimeError(
                "load_data: csv_wide format requires wide_factor_names in the run context"
            )
        kwargs["csv_format"] = "wide"
        kwargs["factor_names"] = ctx.wide_factor_names
    elif fmt == "csv":
        # Auto-detect long vs wide; supply factor_names as a fallback for wide.
        kwargs["csv_format"] = "auto"
        if ctx.wide_factor_names:
            kwargs["factor_names"] = ctx.wide_factor_names
    data, factors = data_loader.load_experiment(target, **kwargs)
    ctx.data = data
    ctx.factors = factors
    ctx.log(
        f"Loaded {len(data)} individuals · {data['treatment'].nunique()} treatments · "
        f"factors={factors}"
    )


def _exec_apply_exclusions(params: dict, ctx: RunContext) -> None:
    """Add a group's chambers to what this run excludes.

    Every later load and analysis leaves them out, and already-loaded data
    loses them too — the whole loaded frame as well as the current Focus's
    slice, or the next Focus cut from it would get them back. The group is
    recorded beside the config's own (:func:`applied_exclusion_group`), so the
    run's outputs name both.
    """
    from .. import exclusions
    from ..domain.focus import norm_chamber

    directory = (ctx.experiment.directory if ctx.experiment is not None
                 else ctx.project_dir)
    if directory is None:
        raise RuntimeError("apply_exclusions: no experiment directory in context")
    group = str(params.get("group") or "default").strip()
    chambers = exclusions.chambers_for_group(directory, group, strict=True)
    ## A group the file does not hold is a mistyped name, not an empty group:
    ## recorded, it excluded nothing yet renamed the run ("base + typo") and
    ## marked its results Out of Date.
    groups = exclusions.list_groups(directory)
    if group not in groups:
        raise RuntimeError(
            f"apply_exclusions: no Exclusion Group named {group!r} in "
            f"{exclusions.read_path(directory).name} "
            f"({'groups: ' + ', '.join(groups) if groups else 'it holds none'}).")
    ctx.excluded_chambers = (ctx.excluded_chambers or set()) | chambers
    ## Whatever was computed from the frame before (life tables a figure step
    ## cached, an analysis) no longer describes it.
    ctx.lifetables = None
    ctx.result = None
    if group not in ctx.script_groups:
        ctx.script_groups.append(group)
    ctx.exclusion_group = applied_exclusion_group(ctx)
    ctx.log(f"Applied {len(chambers)} chamber exclusion(s) from group '{group}'.")
    ## Compared the way the run compares chamber ids, so "12" in the file
    ## and 12.0 in the data are the same chamber.
    gone = {norm_chamber(c) for c in chambers}
    if not gone:
        return
    for attr in ("raw_data", "data"):
        frame = getattr(ctx, attr)
        if frame is None or "chamber" not in frame.columns:
            continue
        keep = ~frame["chamber"].map(norm_chamber).isin(gone)
        setattr(ctx, attr, frame[keep].reset_index(drop=True))
        if attr == "data":
            ctx.log(f"  dropped {int((~keep).sum())} rows from in-memory data.")


def _text(value: Any) -> str:
    """A text setting as text: YAML reads a level written ``2.5`` as a number."""
    return "" if value is None else str(value).strip()


def _exec_filter(params: dict, ctx: RunContext) -> None:
    _require_data(ctx, "filter")
    factor = _text(params.get("factor"))
    value = _text(params.get("value"))
    if not factor:
        raise RuntimeError("filter: 'factor' is required")
    if factor not in ctx.data.columns:
        raise RuntimeError(f"filter: unknown column {factor!r}")
    before = len(ctx.data)
    ctx.data = ctx.data[ctx.data[factor].astype(str) == value].reset_index(drop=True)
    ## Life tables a figure step cached, and an analysis, were of the frame
    ## before the filter: a later figure drew them, beside a test of this one.
    ctx.lifetables = None
    ctx.result = None
    ctx.log(f"filter: kept {len(ctx.data)}/{before} rows where {factor}={value!r}")


def _exec_km(params: dict, ctx: RunContext) -> None:
    from .. import lifetable, plotting

    _require_data(ctx, "km_curves")
    if ctx.lifetables is None:
        ctx.lifetables = lifetable.compute_lifetables(ctx.data)
    treatments = _parse_list(params.get("treatments")) or None
    show_ci = bool(params.get("show_ci", True))
    if params.get("with_risk_table"):
        fig = plotting.plot_km_with_risk_table(
            ctx.lifetables, show_ci=show_ci, treatments=treatments,
            **_figure_options(ctx),
        )
    else:
        fig = plotting.plot_km_curves(
            ctx.lifetables, show_ci=show_ci, treatments=treatments,
            **_figure_options(ctx),
        )
    ctx.figure("KM curves", fig)


def _exec_nelson_aalen(params: dict, ctx: RunContext) -> None:
    from .. import lifetable, plotting

    _require_data(ctx, "nelson_aalen")
    if ctx.lifetables is None:
        ctx.lifetables = lifetable.compute_lifetables(ctx.data)
    treatments = _parse_list(params.get("treatments")) or None
    fig = plotting.plot_nelson_aalen(ctx.lifetables, treatments=treatments,
                                     **_figure_options(ctx))
    ctx.figure("Nelson-Aalen", fig)


def _exec_hazard(params: dict, ctx: RunContext) -> None:
    from .. import lifetable, plotting

    _require_data(ctx, "hazard")
    if ctx.lifetables is None:
        ctx.lifetables = lifetable.compute_lifetables(ctx.data)
    if params.get("smoothed"):
        fig = plotting.plot_smoothed_hazard(
            ctx.lifetables,
            sigma=float(params.get("sigma", SMOOTHED_HAZARD_SIGMA)),
            **_figure_options(ctx),
        )
    else:
        fig = plotting.plot_hazard(ctx.lifetables, **_figure_options(ctx))
    ctx.figure("Hazard rate", fig)


def _exec_mortality(_params: dict, ctx: RunContext) -> None:
    from .. import lifetable, plotting

    _require_data(ctx, "mortality")
    if ctx.lifetables is None:
        ctx.lifetables = lifetable.compute_lifetables(ctx.data)
    ctx.figure("Mortality (qx)", plotting.plot_mortality(
        ctx.lifetables, **_figure_options(ctx)))


def _exec_forest(_params: dict, ctx: RunContext) -> None:
    from .. import plotting, statistics

    _require_data(ctx, "forest_plot")
    hr = statistics.pairwise_hazard_ratios(ctx.data)
    if hr is None or len(hr) == 0:
        ctx.log("forest_plot: no pairwise hazard ratios to display.")
        return
    ctx.figure("Hazard-ratio forest", plotting.plot_hazard_ratio_forest(
        hr, display_names=_figure_options(ctx)["display_names"]))


def _log_pairwise(ctx: RunContext, title: str, table) -> None:
    from .. import statistics

    ctx.log(title)
    ctx.log(table.to_string(index=False, na_rep="—"))
    note = statistics.pairwise_note(table)
    if note:
        ctx.log(note)


def _exec_logrank_pairwise(_params: dict, ctx: RunContext) -> None:
    from .. import statistics

    _require_data(ctx, "log_rank_pairwise")
    _log_pairwise(ctx, "Pairwise log-rank tests:", statistics.pairwise_logrank(ctx.data))


def _exec_logrank_omnibus(_params: dict, ctx: RunContext) -> None:
    from .. import statistics

    _require_data(ctx, "log_rank_omnibus")
    res = statistics.logrank_multi(ctx.data)
    note = statistics.comparison_note(res)
    if not statistics.has_p_value(res):
        ctx.log(f"Omnibus log-rank: {note}.")
        return
    ctx.log("Omnibus log-rank: " + ", ".join(
        f"{k}={res[k]}" for k in ("chi2", "p_value", "df", "groups")))
    if note:
        ctx.log(f"  {note[0].upper()}{note[1:]}.")


def _exec_gehan_wilcoxon(_params: dict, ctx: RunContext) -> None:
    from .. import statistics

    _require_data(ctx, "gehan_wilcoxon")
    _log_pairwise(ctx, "Pairwise Gehan-Wilcoxon tests:",
                  statistics.pairwise_gehan_wilcoxon(ctx.data))


def _exec_cox(params: dict, ctx: RunContext) -> None:
    from .. import statistics

    _require_data(ctx, "cox_ph")
    data, factors, selected = _model_inputs(params, ctx)
    include_inter = bool(params.get("include_interactions", True))
    res = statistics.cox_interaction_analysis(
        data, factors=factors, selected_factors=selected,
        interactions=include_inter,
    )
    if "error" in res:
        ctx.log(f"cox_ph: {res['error']}")
        return
    ctx.log(
        f"Cox PH — n={res.get('n_subjects')} events={res.get('n_events')} "
        f"AIC={res.get('AIC'):.2f} C={res.get('concordance'):.3f}"
    )
    coefs = res.get("coefficients")
    if coefs is not None and len(coefs):
        ctx.log(coefs.to_string(index=False))
    lr = res.get("lr_interaction")
    if lr:
        from ..ai.narrative import lr_statistic

        ctx.log(f"LR interaction: chi2={lr_statistic(lr)}, df={lr.get('df')}, "
                f"p={lr.get('p_value')}")


def _exec_rmst(params: dict, ctx: RunContext) -> None:
    from .. import statistics

    _require_data(ctx, "rmst")
    data, factors, selected = _model_inputs(params, ctx)
    tau = params.get("tau")
    try:
        tau_val = float(tau) if tau not in (None, "", 0, 0.0) else None
    except (TypeError, ValueError):
        tau_val = None
    res = statistics.rmst_interaction_analysis(
        data, factors=factors, selected_factors=selected, tau=tau_val,
    )
    if "error" in res:
        ctx.log(f"rmst: {res['error']}")
        return
    ctx.log(f"RMST regression — tau={res.get('tau')}")
    coefs = res.get("coefficients")
    if coefs is not None and len(coefs):
        ctx.log(coefs.to_string(index=False))


def _exec_parametric(_params: dict, ctx: RunContext) -> None:
    from .. import statistics

    _require_data(ctx, "parametric_aft")
    res = statistics.fit_parametric_models(ctx.data)
    ## The AIC table, one row per treatment × model, a treatment too small
    ## to fit carrying its reason — not the raw result dict, whose fitted
    ## lifelines objects printed as a wall of reprs.
    table = statistics.parametric_table(res)
    if table is None or not len(table):
        ctx.log("parametric_aft: no models fit.")
        return
    ctx.log("Parametric AFT models (AIC — lower is better):")
    ctx.log(table.to_string(index=False))
    best = (res or {}).get("best_model_per_treatment") or {}
    if best:
        ctx.log("Best model: " + "; ".join(f"{t}: {m}" for t, m in best.items()))


def _qc_frame(ctx: RunContext) -> tuple:
    """``(frame, excluded)`` for the chamber QC overlay: every chamber of the
    treatments in ``ctx.data``, excluded ones included, and the ids of those
    excluded — the config's Exclusion Group and the workbook's ChamberFlags,
    with whatever this script's ``apply_exclusions`` steps added.

    The QC Viewer's frame (``load(apply_exclusions=False)``): ``ctx.data``
    has lost the excluded chambers already, so marking them there marked
    nothing. A chamber an earlier ``filter`` step dropped stays out, unless
    it is one of the excluded.
    """
    from ..domain.focus import norm_chamber

    script_excluded = {norm_chamber(c) for c in ctx.excluded_chambers or ()}
    if ctx.experiment is None:
        return ctx.data, script_excluded
    frame, _factors = ctx.experiment.load(focus=ctx.focus, apply_exclusions=False)
    excluded = {norm_chamber(c) for c in ctx.experiment.all_excluded_chambers()}
    excluded |= script_excluded
    kept = {norm_chamber(c) for c in ctx.data["chamber"]} | excluded
    treatments = {str(t) for t in ctx.data["treatment"].unique()}
    keep = (frame["chamber"].map(norm_chamber).isin(kept)
            & frame["treatment"].astype(str).isin(treatments))
    return frame[keep].reset_index(drop=True), excluded


def _tube_overlay(tubes: list, excluded: set, treatment: str):
    """A treatment's DAM tubes, one small movement trace each with its death
    marked, an excluded tube shaded and titled so: what the QC Viewer shows
    for a recording whose every chamber is one fly (ADR-0017)."""
    import matplotlib.pyplot as plt

    from .. import activity_plots
    from ..domain.focus import norm_chamber

    cols = max(1, min(8, len(tubes)))
    rows = max(1, -(-len(tubes) // cols))
    fig, axes = plt.subplots(rows, cols, squeeze=False,
                             figsize=(2.6 * cols, 1.5 * rows + 0.6))
    for ax in axes.flat[len(tubes):]:
        ax.set_visible(False)
    for ax, tube in zip(axes.flat, tubes):
        activity_plots.draw_tube(ax, tube, compact=True)
        out = norm_chamber(tube.chamber) in excluded
        ax.set_facecolor("#fee2e2" if out else "white")
        ax.set_title(f"{tube.chamber}{' — excluded' if out else ''}", fontsize=7,
                     color="#dc2626" if out else "black")
    fig.suptitle(f"{treatment} — movement of each tube", fontsize=10)
    fig.tight_layout()
    return fig


def _exec_chamber_qc(params: dict, ctx: RunContext) -> None:
    """Every chamber of each treatment, the excluded ones marked
    (:func:`_qc_frame`). A DAM recording draws each tube's movement trace,
    since a chamber of one fly has a survival curve of one step."""
    from .. import lifetable, plotting, statistics
    from ..domain.focus import norm_chamber

    _require_data(ctx, "chamber_overlay_qc")
    if "chamber" not in ctx.data.columns:
        ctx.log("chamber_overlay_qc: data has no chamber column — skipping.")
        return
    frame, excluded = _qc_frame(ctx)
    ## In the Focus's display order, as every other figure — not alphabetical.
    present = {str(t) for t in frame["treatment"].unique()}
    treatments = [t for t in statistics.treatment_order(frame) if str(t) in present]
    wanted = _text(params.get("treatment"))
    if wanted:
        treatments = [wanted]

    data_file = ctx.experiment.data_file() if ctx.experiment is not None else None
    if data_file is not None and data_file.is_dir():
        from .. import dam
        from ..domain import config as cfgmod

        tubes, _notes = dam.tubes(data_file, detection=cfgmod.input_options(
            ctx.experiment.config).get(dam.DETECTION_KEY))
        for t in treatments:
            chambers = frame.loc[frame["treatment"].astype(str) == str(t), "chamber"]
            flies = sorted((tubes[str(c)] for c in chambers if str(c) in tubes),
                           key=lambda tube: (tube.monitor, tube.channel))
            ctx.figure(f"QC chamber overlay: {t}", _tube_overlay(flies, excluded, t))
        return

    pcl = lifetable.compute_lifetables_per_chamber(frame)
    marked = {c for c in pcl["chamber"].unique() if norm_chamber(c) in excluded}
    label = _figure_options(ctx)["time_label"]
    for t in treatments:
        ctx.figure(
            f"QC chamber overlay: {t}",
            plotting.plot_chamber_overlay_km(
                pcl, t, excluded_chambers=marked, time_label=label),
        )


def _exec_run_analysis(params: dict, ctx: RunContext) -> None:
    """Run the whole battery under the step's Focus, into ``analysis/<focus>/``.

    With no Focus in force — a step before ``run_in_focuses`` in an unattended
    run, where there is no Active Focus to take — it analyses **every** Focus,
    because an unattended run that analysed one and stayed quiet about the
    rest would be the silent gap the Focus exists to close.
    """
    if ctx.experiment is None:
        raise RuntimeError(
            "run_analysis: no experiment loaded — this action needs an "
            "Experiment Directory."
        )
    experiment, extra = applied_experiment(ctx)
    if ctx.focus is not None:
        result = experiment.run_analysis(
            focus=ctx.focus, log=ctx.log, extra_excluded=extra,
        )
        ctx.log(f"Focus {ctx.focus.name!r}: analysis written to {result.output_dir}")
        ctx.result = result
        ctx.data = result.individual_data
        ctx.lifetables = result.lifetables
        return
    outcome = experiment.run_all(log=ctx.log, extra_excluded=extra)
    if outcome["failed"]:
        raise RuntimeError("; ".join(f"{n}: {m}" for n, m in outcome["failed"].items()))


def _exec_render_publication_figures(params: dict, ctx: RunContext) -> None:
    from .. import pubfigures

    if ctx.experiment is None:
        raise RuntimeError(
            "render_publication_figures: no experiment loaded."
        )
    fmt = str(params.get("format") or "svg")
    written = pubfigures.render_all(ctx.experiment, fmt=fmt, log=ctx.log,
                                    focus=ctx.focus)
    ctx.log(f"{len(written)} publication figure(s) in {ctx.experiment.figures_dir}")


def _report_copy(result, directory) -> dict:
    """Write *result*'s report into *directory* as well, every file named by
    its member and its Focus (``<member>_report_<focus>.md`` and ``.pdf``),
    so several members and Focuses can share one folder. The Markdown copy
    used to be ``report_<focus>.md``, and a central Experiment Script writing
    every member's report into one folder left the last member's alone."""
    import copy
    from pathlib import Path

    from .. import report_builder
    from ..domain.focus import FocusOutputs

    moved = copy.copy(result)
    if getattr(result, "focus", None) is not None:
        moved.outputs = FocusOutputs.at(Path(directory), result.focus, by_member=True)
    return report_builder.write_experiment_report(moved, Path(directory))


def _exec_report(params: dict, ctx: RunContext) -> None:
    """Write the experiment report — into each Focus's ``analysis/<focus>/``,
    and also into ``output_dir`` when one is given (it used to be ignored
    whenever an experiment was loaded)."""
    from .. import report_builder
    from ..pipeline import run_analysis

    out = str(params.get("output_dir") or "").strip() or None
    if ctx.experiment is not None:
        results = []
        failed: dict = {}
        if ctx.result is None:
            experiment, extra = applied_experiment(ctx)
            if ctx.focus is not None:
                results.append(experiment.run_analysis(
                    focus=ctx.focus, log=ctx.log, extra_excluded=extra))
                ctx.result = results[-1]
            else:
                ## Every Focus, by run_analysis's own rule: a Blocked Focus is
                ## said and skipped, and one that fails does not stop the
                ## others. One Blocked Focus used to end the whole script.
                outcome = experiment.run_all(log=ctx.log, extra_excluded=extra)
                results = list(outcome["results"].values())
                failed = outcome["failed"]
            for result in results:
                ctx.log(f"Report: {result.output_dir}")
        else:
            report_builder.write_experiment_report(
                ctx.result, ctx.result.output_dir, log=ctx.log)
            ctx.log(f"Report: {ctx.result.output_dir}")
            results.append(ctx.result)
        if out:
            for result in results:
                written = _report_copy(result, out)
                for path in written.values():
                    ctx.log(f"  also written to {path}")
        if failed:
            raise RuntimeError("; ".join(f"{n}: {m}" for n, m in failed.items()))
        return

    if ctx.project_dir is None:
        raise RuntimeError("report: no experiment or directory in context")
    out = params.get("output_dir") or None
    result = run_analysis(
        input_path=str(ctx.project_dir),
        output_dir=out,
        assume_censored=ctx.assume_censored,
        extra_excluded_chambers=ctx.excluded_chambers or set(),
    )
    ctx.log(f"Saved: {result.outputs.report(result.input_file.stem, '.md')}")


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------

POOL: dict[str, Action] = {
    "load_data": Action(
        key="load_data",
        title="Load data",
        description="Load the project's data file (Excel, CSV-long, or CSV-wide).",
        category=Category.LOAD,
        icon_name="load",
        params=(),
        execute_fn=_exec_load_data,
    ),
    "apply_exclusions": Action(
        key="apply_exclusions",
        title="Apply exclusions",
        description="Exclude chambers from a remove_chambers.csv group.",
        category=Category.LOAD,
        icon_name="filter",
        params=(
            ParamSpec("group", "string", "Group", default="default"),
        ),
        execute_fn=_exec_apply_exclusions,
    ),
    "filter": Action(
        key="filter",
        title="Filter rows",
        description="Keep only rows where factor == value.",
        category=Category.LOAD,
        icon_name="filter",
        params=(
            ParamSpec("factor", "factor", "Factor", required=True),
            ParamSpec("value", "string", "Value", required=True),
        ),
        execute_fn=_exec_filter,
    ),
    "km_curves": Action(
        key="km_curves",
        title="KM curves",
        description="Plot Kaplan-Meier survival curves.",
        category=Category.PLOTS,
        icon_name="km",
        params=(
            ParamSpec("treatments", "list", "Treatments (blank = all)"),
            ParamSpec("show_ci", "bool", "Show 95% CI", default=True),
            ParamSpec("with_risk_table", "bool", "With risk table", default=False),
        ),
        execute_fn=_exec_km,
    ),
    "nelson_aalen": Action(
        key="nelson_aalen",
        title="Nelson-Aalen",
        description="Cumulative hazard plot.",
        category=Category.PLOTS,
        icon_name="hazard",
        params=(
            ParamSpec("treatments", "list", "Treatments (blank = all)"),
        ),
        execute_fn=_exec_nelson_aalen,
    ),
    "hazard_plot": Action(
        key="hazard_plot",
        title="Hazard rate",
        description="Instantaneous hazard rate (raw or smoothed).",
        category=Category.PLOTS,
        icon_name="hazard",
        params=(
            ParamSpec("smoothed", "bool", "Smoothed", default=False),
            ## The Plot Set's own bandwidth, so a script step and the saved
            ## figure draw the same estimate unless someone asks otherwise.
            ParamSpec("sigma", "float", "Smoothing σ", default=SMOOTHED_HAZARD_SIGMA,
                      min=0.1, max=20.0, enabled_when="smoothed"),
        ),
        execute_fn=_exec_hazard,
    ),
    "mortality": Action(
        key="mortality",
        title="Mortality (qx)",
        description="Interval mortality rate.",
        category=Category.PLOTS,
        icon_name="plot",
        params=(),
        execute_fn=_exec_mortality,
    ),
    "forest_plot": Action(
        key="forest_plot",
        title="Hazard-ratio forest",
        description="Forest plot of pairwise hazard ratios.",
        category=Category.PLOTS,
        icon_name="forest",
        params=(),
        execute_fn=_exec_forest,
        requires="comparison",
    ),
    "log_rank_pairwise": Action(
        key="log_rank_pairwise",
        title="Log-rank pairwise",
        description="Mantel-Cox log-rank test for every treatment pair.",
        category=Category.ANALYZE,
        icon_name="logrank",
        params=(),
        execute_fn=_exec_logrank_pairwise,
        requires="comparison",
    ),
    "log_rank_omnibus": Action(
        key="log_rank_omnibus",
        title="Log-rank omnibus",
        description="K-sample log-rank test across all treatments.",
        category=Category.ANALYZE,
        icon_name="logrank",
        params=(),
        execute_fn=_exec_logrank_omnibus,
        requires="comparison",
    ),
    "gehan_wilcoxon": Action(
        key="gehan_wilcoxon",
        title="Gehan-Wilcoxon pairwise",
        description="Wilcoxon-style weighted log-rank for every pair.",
        category=Category.ANALYZE,
        icon_name="logrank",
        params=(),
        execute_fn=_exec_gehan_wilcoxon,
        requires="comparison",
    ),
    "cox_ph": Action(
        key="cox_ph",
        title="Cox PH (interactions)",
        description="Cox proportional hazards with full-factorial interactions.",
        category=Category.ANALYZE,
        icon_name="cox",
        params=(
            ParamSpec("factors", "factors", "Factors (blank = all)"),
            ParamSpec("include_interactions", "bool", "Include interactions", default=True),
        ),
        execute_fn=_exec_cox,
    ),
    "rmst": Action(
        key="rmst",
        title="RMST regression",
        description="RMST pseudo-value regression with full-factorial interactions.",
        category=Category.ANALYZE,
        icon_name="rmst",
        params=(
            ## No "include_interactions": the model always carries every
            ## pairwise term, and the box changed nothing. A main-effects-only
            ## fit needs a parameter statistics.rmst_interaction_analysis does
            ## not have.
            ParamSpec("factors", "factors", "Factors (blank = all)"),
            ParamSpec("tau", "float", "τ (in the time unit, 0 = auto)", default=0.0, min=0.0, max=1e6),
        ),
        execute_fn=_exec_rmst,
        ## Older scripts carry it (script-actions.md says so): let through.
        retired=("include_interactions",),
    ),
    "parametric_aft": Action(
        key="parametric_aft",
        title="Parametric AFT models",
        description="Fit Weibull, log-normal, and log-logistic AFT models.",
        category=Category.ANALYZE,
        icon_name="parametric",
        params=(),
        execute_fn=_exec_parametric,
    ),
    "chamber_overlay_qc": Action(
        key="chamber_overlay_qc",
        title="Chamber QC overlay",
        description=(
            "Per-chamber KM overlay, one figure per treatment, with every "
            "excluded chamber drawn and marked. For a DAM recording, each "
            "tube's movement trace, as the QC Viewer shows it."),
        category=Category.QC,
        icon_name="chamber",
        params=(
            ParamSpec("treatment", "string", "Treatment (blank = all)"),
        ),
        execute_fn=_exec_chamber_qc,
    ),
    "report": Action(
        key="report",
        title="Generate report",
        description=(
            "Write the experiment report (PDF and markdown) from the current "
            "analysis, running it first if nothing has been computed yet."
        ),
        category=Category.TOOLS,
        icon_name="report",
        params=(
            ParamSpec("output_dir", "path",
                      "Also write the report to (blank = only analysis/<focus>/)"),
        ),
        execute_fn=_exec_report,
    ),
}

def _exec_run_in_focuses(_params: dict, ctx: RunContext) -> None:
    # Structural: the runner splits the script at this step and runs the rest
    # once per Focus. Reaching here means something executed it as a plain
    # step, which would silently analyse one Focus only.
    raise RuntimeError(
        "run_in_focuses can only run inside an Experiment Script — it repeats "
        "the steps after it once per Focus.")


POOL["run_in_focuses"] = Action(
    key="run_in_focuses",
    title="Run in focuses",
    description=(
        "Run the rest of the script once per Focus, continue-on-error — every "
        "Focus when 'only' is blank, or just those named. The experiment-level "
        "twin of the Project's run_in_experiments."
    ),
    category=Category.SCRIPTS,
    icon_name="script",
    params=(
        ParamSpec("only", "list", "Only these Focuses (blank = all)"),
    ),
    execute_fn=_exec_run_in_focuses,
)

POOL["run_analysis"] = Action(
    key="run_analysis",
    title="Run analysis",
    description=(
        "Run the battery — the analyses and the Plot Set, the Factorial "
        "Battery when the Focus is a 2×2, less anything the config's omit: "
        "block leaves out — and write it under analysis/<focus>/. Unattended "
        "with no Focus, it runs every Focus."
    ),
    category=Category.ANALYZE,
    icon_name="analyze",
    params=(),
    execute_fn=_exec_run_analysis,
)
POOL["render_publication_figures"] = Action(
    key="render_publication_figures",
    title="Render publication figures",
    description="Write the vector Publication Figures from plot_specs.yaml.",
    category=Category.PLOTS,
    icon_name="figures",
    params=(
        ParamSpec("format", "choice", "Format", default="svg",
                  choices=("svg", "pdf", "png")),
    ),
    execute_fn=_exec_render_publication_figures,
)


def _factorial_actions() -> dict[str, Action]:
    from ..experiment_types.factorial import FACTORIAL_ACTIONS

    return FACTORIAL_ACTIONS


POOL.update(_factorial_actions())


# ---------------------------------------------------------------------------
# core ∪ type (ADR-0002)
#
# The core holds what every Experiment Type has; the type contributes the rest,
# and a Hub button and its script action are the same declaration. A step
# naming an action outside the union is a hard error — see :func:`validate_steps`.
# ---------------------------------------------------------------------------

CORE_KEYS: tuple[str, ...] = (
    "load_data",
    "apply_exclusions",
    "filter",
    "run_in_focuses",
    "run_analysis",
    "chamber_overlay_qc",
    "render_publication_figures",
    "report",
)


def registry_for(exp_type=None) -> dict[str, Action]:
    """The actions available to *exp_type*: core ∪ type.

    Shape-gated actions are in the registry whatever the Focus: their name is
    real, so a script naming one is valid. Whether they *apply* is decided per
    Focus at run time (``Action.requires``) and a mismatch is Not Applicable,
    not an error (ADR-0011 amending ADR-0002).
    """
    if exp_type is None:
        from ..experiment_types import STANDARD

        exp_type = STANDARD
    core = {k: POOL[k] for k in CORE_KEYS if k in POOL}
    registry = dict(core)
    for key in (exp_type.action_keys or ()):
        if key in POOL:
            registry[key] = POOL[key]
    for action in exp_type.extra_actions():
        registry[action.key] = action
    return registry


def validate_steps(steps, exp_type=None) -> list[str]:
    """Problems that must stop a run before its first step executes.

    Unknown actions are a hard error rather than a skip: a silently skipped
    analysis step produces a report that looks complete and is not. So is
    everything else decision 3 of the Lab Hub's batch plan lists
    (:func:`~pysurvanalysis.script_editor.spec.step_problems`): a misspelt
    setting used to be dropped without a word, and a wrong value failed only
    when its step was reached.
    """
    registry = registry_for(exp_type)
    label = getattr(exp_type, "label", "Standard Lifespan")
    problems = step_problems(steps, registry, lambda i, key: (
        f"Step {i} uses action {key!r}, which a {label} does not provide. "
        f"Available: {', '.join(sorted(registry))}."))
    bridges = sum(1 for step in (steps if isinstance(steps, (list, tuple)) else ())
                  if isinstance(step, dict) and step.get("action") == "run_in_focuses")
    if bridges > 1:
        problems.append(
            "run_in_focuses appears more than once; it repeats everything "
            "after it once per Focus, so a second one has nothing to split.")
    return problems


#: Backwards-compatible view: every action this build knows about.
ACTIONS: dict[str, Action] = dict(POOL)
