"""The ``pysurvanalysis`` command line.

Inside the package, so the installed command finds it: the wheel ships
``pysurvanalysis/`` alone. ``python -m pysurvanalysis`` and the checkout's
``main.py`` both call :func:`main` here.

Subcommands::

    pysurvanalysis hub [path] [--person HANDLE]
                                          # launch the Analysis Hub, for a
                                          # person when a launcher names one
    pysurvanalysis qc [experiment_dir]    # launch the QC Viewer
    pysurvanalysis plots <experiment_dir> # launch the Plot Editor
    pysurvanalysis config [folder] [--person HANDLE]
                                          # launch the About Editor (pysurv-config),
                                          # for a person when a launcher names one
    pysurvanalysis run <path> [opts]      # analyse one experiment
    pysurvanalysis project <dir> [--script NAME]
    pysurvanalysis batch <dir> [--script NAME]
    pysurvanalysis upgrade <dir> [--type KEY] [--dry-run]
    pysurvanalysis version [--json]       # the installed version; with --json,
                                          # the name, version and commit

``run`` takes an Experiment Directory (config-driven, writes ``analysis/``) or
a bare data file (analysed under ``Unfiltered``, writes ``<stem>_results/``).

Without a subcommand, launches the Hub.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from pysurvanalysis import APP_NAME


def _add_run_args(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "input_path",
        metavar="INPUT",
        help="Experiment Directory, a directory holding one .xlsx, or a data file.",
    )
    p.add_argument("--output-dir", "-o", default=None,
                   help="Output dir for a bare data file (defaults to "
                        "<stem>_results/Unfiltered/). An Experiment Directory "
                        "always writes analysis/<focus>/.")
    p.add_argument("--focus", action="append", default=None, metavar="NAME",
                   help="Experiment Directory: analyse only this Focus "
                        "(repeatable). Default: every declared Focus.")
    p.add_argument("--no-assume-censored", action="store_true",
                   help="Excel: don't assume unaccounted individuals are censored.")
    p.add_argument("--time-col", default="Age", help="CSV time column (default: Age).")
    p.add_argument("--event-col", default="Event", help="CSV event column (default: Event).")
    p.add_argument("--factor-cols", nargs="+", default=None, metavar="COL",
                   help="CSV long: factor column names.")
    p.add_argument("--format", dest="csv_format", choices=["auto", "long", "wide"],
                   default="auto", help="CSV format hint.")
    p.add_argument("--col-mapping", default=None, metavar="YAML",
                   help="CSV wide: YAML file with column-to-group mapping.")
    p.add_argument("--factor-names", nargs=2, default=None, metavar=("F1", "F2"),
                   help="CSV wide: two factor names.")
    p.add_argument("--exclusion-group", default=None,
                   help="Also exclude this group's chambers, on top of the "
                        "config's active group (which is still applied).")
    p.add_argument("--figures", action="store_true",
                   help="Also render the Publication Figures.")


def _cmd_hub(args: argparse.Namespace) -> int:
    from pysurvanalysis.apps.hub import main as hub_main

    sys.argv = [sys.argv[0]] + ([str(args.path)] if args.path else [])
    person = getattr(args, "person", None)
    if person is not None:
        sys.argv.append(f"--person={person}")
    hub_main()
    return 0


def _cmd_qc(args: argparse.Namespace) -> int:
    from pysurvanalysis.apps.qc_viewer import main as qc_main

    sys.argv = [sys.argv[0]] + ([str(args.path)] if args.path else [])
    qc_main()
    return 0


def _cmd_plots(args: argparse.Namespace) -> int:
    from pysurvanalysis.apps.plot_editor import main as plots_main

    sys.argv = [sys.argv[0], str(args.path)]
    plots_main()
    return 0


def _cmd_config(args: argparse.Namespace) -> int:
    from pysurvanalysis.apps.config_editor import main as config_main

    argv = [str(args.path)] if args.path else []
    person = getattr(args, "person", None)
    if person is not None:
        argv.append(f"--person={person}")
    return config_main(argv)


def _cmd_version(args: argparse.Namespace) -> int:
    from labkit.version import print_version

    return print_version(args.json)


def _load_experiment(path: Path):
    """An Experiment Directory (with its Project's defaults), or ``None``."""
    from pysurvanalysis.domain import (
        Project, SurvivalExperiment, is_experiment_dir, is_project_dir,
    )

    if not path.is_dir() or not is_experiment_dir(path):
        return None
    project = Project(path.parent) if is_project_dir(path.parent) else None
    return SurvivalExperiment(path, defaults=project.defaults if project else {},
                              project=project)


def _cmd_run(args: argparse.Namespace) -> int:
    from pysurvanalysis.pipeline import run_analysis

    path = Path(args.input_path)
    experiment = _load_experiment(path)

    extra_excluded: set = set()
    if args.exclusion_group:
        from pysurvanalysis import exclusions

        base = path if path.is_dir() else path.parent
        extra_excluded = exclusions.chambers_for_group(base, args.exclusion_group,
                                                       strict=True)
        if extra_excluded:
            print(f"Excluding {len(extra_excluded)} chamber(s) from group "
                  f"'{args.exclusion_group}'.")

    if experiment is not None:
        print(f"{experiment.name}: {experiment.type.label}")
        problems = experiment.validate()
        if problems:
            print("Configuration problems:")
            for problem in problems:
                print(f"  - {problem}")
            return 2
        if args.exclusion_group:
            ## Stamped as a script's apply_exclusions is (`base + extra`): a
            ## report naming the config's group alone while removing the
            ## chambers of two would describe a run the config cannot redo.
            from pysurvanalysis.script_editor.actions import applied_experiment
            from pysurvanalysis.script_editor.spec import RunContext

            experiment, extra_excluded = applied_experiment(RunContext(
                experiment=experiment, script_groups=[args.exclusion_group],
                excluded_chambers=extra_excluded))
        ## Never fatal: it works, but will not travel (ADR-0013).
        for warning in experiment.warnings():
            print(f"  warning — {warning}")
        ## Every Focus unless named: an unattended run that analysed one and
        ## stayed quiet about the rest is the gap Focuses close (ADR-0011).
        outcome = experiment.run_all(log=print, extra_excluded=extra_excluded,
                                     only=args.focus)
        if args.figures:
            from pysurvanalysis import pubfigures

            pubfigures.render_all(experiment, log=print)
        for name, result in outcome["results"].items():
            print(f"\nFocus {name}: results in {result.output_dir}")
            _print_summary(result)
        for name, reasons in outcome["blocked"].items():
            print(f"\nFocus {name}: BLOCKED — not analysed")
            for reason in reasons:
                print(f"  - {reason}")
        for name, message in outcome["failed"].items():
            print(f"\nFocus {name}: FAILED — {message}")
        if outcome["unknown"]:
            print(f"\nNo Focus named: {', '.join(outcome['unknown'])}")
        return 1 if outcome["failed"] or outcome["unknown"] else 0
    else:
        if args.focus:
            print("--focus needs an Experiment Directory: a bare data file has "
                  "no declared Focuses, and runs under Unfiltered.")
            return 2
        col_mapping = None
        if args.col_mapping:
            import yaml

            with open(args.col_mapping, "r", encoding="utf-8") as fh:
                col_mapping = yaml.safe_load(fh)
        result = run_analysis(
            args.input_path,
            args.output_dir,
            assume_censored=not args.no_assume_censored,
            time_col=args.time_col,
            event_col=args.event_col,
            factor_cols=args.factor_cols,
            csv_format=args.csv_format,
            col_mapping=col_mapping,
            factor_names=args.factor_names,
            extra_excluded_chambers=extra_excluded,
            log=print,
        )

    print(f"Analysis complete. Results in {result.output_dir}")
    _print_summary(result)
    return 0


def _print_summary(result) -> None:
    es = result.experiment_summary or {}
    for item in getattr(result, "not_applicable", None) or []:
        print(f"  Not applicable — {item.get('action')}: {item.get('reason')}")
    if es:
        print("\nExperiment summary:")
        print(f"  Treatments:  {es.get('n_treatments', '?')}")
        print(f"  Chambers:    {es.get('n_chambers', 'N/A')}")
        print(f"  Total N:     {es.get('n_total', '?')}")
        print(f"  Deaths:      {es.get('n_deaths', '?')}")
        print(f"  Censored:    {es.get('n_censored', '?')} "
              f"({es.get('pct_censored', '?')}%)")
        print(f"  Time range:  {es.get('time_min', '?')} – {es.get('time_max', '?')}")


def _cmd_project(args: argparse.Namespace) -> int:
    """Run one Project Script: the one named, else the Project's own
    ``batch`` script — what a Batch Run runs in it, resolved by the same rule
    (``resolve_designated_script``). It used to default to the built-in
    Report pipeline, so the command and a Batch Run ran different recipes.
    Exit 1 when a member failed, as a Batch Run fails the Project."""
    from pysurvanalysis.domain import Project
    from pysurvanalysis.domain.batch import resolve_designated_script
    from pysurvanalysis.script_editor import project_actions

    project = Project(Path(args.path))
    name = args.script or None
    steps, _source, note = resolve_designated_script(name, [], project)
    if steps is None:
        available = [s["name"] for s in project.scripts()] + project_actions.builtin_names()
        wanted = (f"No Project Script named {name!r}" if name else
                  "This Project has no Project Script to run (the default is "
                  f"named {project_actions.DEFAULT_PROJECT_SCRIPT_NAME!r})")
        print(f"{wanted}. Available: {', '.join(available)}")
        return 2
    if note:
        print(f"! {note}")
    ctx = project_actions.run_script(project, steps, log=print)
    return 1 if ctx.failures else 0


def _cmd_batch(args: argparse.Namespace) -> int:
    """Run a Batch. Exit 1 when any Project failed, a Project whose members
    failed included."""
    from pysurvanalysis.domain import Batch

    batch = Batch(Path(args.path))
    result = batch.run(args.script, log=print)
    return 1 if result.failures else 0


def _cmd_upgrade(args: argparse.Namespace) -> int:
    from pysurvanalysis.domain import upgrade

    plan = upgrade.plan(Path(args.path), args.type)
    if plan.is_noop:
        print("Nothing to upgrade." + ("\n  " + "\n  ".join(plan.warnings)
                                       if plan.warnings else ""))
        return 0
    print("This upgrade will:")
    for action in plan.actions:
        print(f"  - {action}")
    for warning in plan.warnings:
        print(f"  ! {warning}")
    if args.dry_run:
        print("(dry run — nothing written)")
        return 0
    upgrade.apply(plan)
    print(f"Upgraded {plan.directory}.")
    return 0


def _utf8_output() -> None:
    """Print UTF-8 when the output is not already.

    Windows writes a file or a pipe in its ANSI code page (Windows-1252),
    which has no ``→`` or ``─``: ``pysurvanalysis run … > log.txt`` stopped
    with a UnicodeEncodeError at the first one the log printed. A console, and
    Linux and macOS, are UTF-8 already, and an encoding the person chose with
    ``PYTHONIOENCODING`` is left alone.
    """
    if os.environ.get("PYTHONIOENCODING"):
        return
    for stream in (sys.stdout, sys.stderr):
        encoding = (getattr(stream, "encoding", None) or "").lower()
        if encoding.replace("-", "").replace("_", "") != "utf8" \
                and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")


def main() -> None:
    _utf8_output()
    parser = argparse.ArgumentParser(
        prog="pysurvanalysis",
        description=f"{APP_NAME} — survival analysis pipeline + apps",
    )
    sub = parser.add_subparsers(dest="cmd")

    for name, summary in (
        ("hub", "Launch the Analysis Hub (default)."),
        ("qc", "Launch the QC Viewer."),
    ):
        sp = sub.add_parser(name, help=summary)
        sp.add_argument("path", nargs="?", help="Optional directory.")
        if name == "hub":
            sp.add_argument("--person", metavar="HANDLE", default=None,
                            help="Who the Hub is opened for. By default, the "
                                 "environment variable LABHUB_PERSON.")

    sp_plots = sub.add_parser("plots", help="Launch the Plot Editor.")
    sp_plots.add_argument("path", help="Experiment Directory.")

    sp_config = sub.add_parser(
        "config", help="Launch the About Editor: describe one recording folder.")
    sp_config.add_argument("path", nargs="?",
                           help="Recording folder (a DLife workbook at its root "
                                "or in data/).")
    sp_config.add_argument("--person", metavar="HANDLE", default=None,
                           help="Who the About Editor is opened for. By default, "
                                "the environment variable LABHUB_PERSON.")

    sp_run = sub.add_parser("run", help="Analyse one experiment.")
    _add_run_args(sp_run)

    sp_project = sub.add_parser("project", help="Run a Project Script.")
    sp_project.add_argument("path", help="Project directory.")
    sp_project.add_argument("--script", default=None,
                            help="Project Script name (default: the Project's own "
                                 "'batch' script, as a Batch Run runs it).")

    sp_batch = sub.add_parser("batch", help="Run a Project Script in every Project.")
    sp_batch.add_argument("path", help="Batch directory.")
    sp_batch.add_argument("--script", default=None,
                          help="Project Script name (default: batch.yaml's).")

    sp_upgrade = sub.add_parser("upgrade", help="Upgrade a pre-overhaul directory.")
    sp_upgrade.add_argument("path", help="Directory to upgrade.")
    sp_upgrade.add_argument("--type", default=None,
                            help="Experiment type key to seed the config with.")
    sp_upgrade.add_argument("--dry-run", action="store_true",
                            help="Describe the upgrade without writing.")

    sp_version = sub.add_parser("version", help="Print the installed version.")
    sp_version.add_argument("--json", action="store_true",
                            help="Print the name, version and commit as JSON.")

    args = parser.parse_args()
    handlers = {
        "version": _cmd_version,
        "qc": _cmd_qc,
        "plots": _cmd_plots,
        "config": _cmd_config,
        "run": _cmd_run,
        "project": _cmd_project,
        "batch": _cmd_batch,
        "upgrade": _cmd_upgrade,
    }
    if args.cmd in handlers:
        try:
            sys.exit(handlers[args.cmd](args))
        except ValueError as exc:
            ## A config that will not parse (ConfigSyntaxError, a broken
            ## project.yaml) is the user's file to fix, not a crash: say which
            ## file and line, without a traceback.
            print(f"error: {exc}", file=sys.stderr)
            sys.exit(2)
    if args.cmd is None:
        args = argparse.Namespace(path=None)
    sys.exit(_cmd_hub(args))


if __name__ == "__main__":
    main()
