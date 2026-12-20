"""Project-level action registry — the second script level.

Same step shape and the same visual editor as an Experiment Script, but a
separate registry dispatching over a
:class:`~pysurvanalysis.script_editor.spec.ProjectRunContext` that holds a
Project, never an experiment. The levels cannot mix by construction.

The only bridge downward is ``run_in_experiments``, which runs a named
Experiment Script in every Member Experiment — or, with ``only:``, in just
those named — continue-on-error, because one broken member must not cost you
the other nine.
"""

from __future__ import annotations

from typing import Any

from labkit.ui.theme import Category

from .spec import Action, ParamSpec, ProjectRunContext, RunContext, step_problems


def _parse_list(value: Any) -> list[str]:
    if not value:
        return []
    if isinstance(value, (list, tuple)):
        return [str(v).strip() for v in value if str(v).strip()]
    return [v.strip() for v in str(value).split(",") if v.strip()]


def provider_choices() -> tuple[str, ...]:
    """The AI providers a step may name: blank (the first one set up), then
    each of pyLabKit's (``labkit.ai.PROVIDERS``) by name, so a provider the
    library gains is offered here too, never a list typed in."""
    import labkit.ai

    return ("", *(provider.name for provider in labkit.ai.PROVIDERS))


def single_script(scripts: list, name: str, where: str, level: str) -> dict | None:
    """The one script in *scripts* called *name*; ``None`` when none is.

    Two of one name raise ``ValueError`` naming *where* they are: which one
    ran depended on the level — a Project Script the last, an Experiment
    Script the first — and nothing said there were two (decision 3 of the Lab
    Hub's batch plan). *level* is ``"Project"`` or ``"Experiment"``.
    """
    named = [s for s in scripts if s.get("name") == name]
    if len(named) > 1:
        raise ValueError(
            f"{where} has two {level} Scripts named {name!r}: rename one in the "
            f"Script Editor, so a run does not pick one by its place in the file.")
    return named[0] if named else None


# ---------------------------------------------------------------------------
# Actions
# ---------------------------------------------------------------------------

def _exec_validate_project(_params: dict, ctx: ProjectRunContext) -> None:
    problems = ctx.project.validate()
    if problems:
        raise RuntimeError(
            "Project validation failed:\n  - " + "\n  - ".join(problems)
        )
    ctx.log(f"{len(ctx.project.members())} member(s) validated.")
    for divergence in ctx.project.divergences():
        ctx.log(f"  divergence — {divergence}")


def _exec_run_in_experiments(params: dict, ctx: ProjectRunContext) -> None:
    """Run the named Experiment Script in each member, continue-on-error.

    Every member's script is found and checked before the first runs: a
    script that cannot run stops the step (ADR-0002) before an hour of
    analysis, not after. A member that cannot be read or whose type is
    unknown fails alone, named. A **Blocked** member, as the Batch Preflight
    lists it (no data, a config that is not YAML, …), is not run, and is
    reported rather than counted as a failure: the Batch already counts it as
    not analysed. The line closing the step counts this step's members only.
    """
    from . import actions as experiment_actions
    from ..domain import layout

    name = str(params.get("script") or "").strip()
    if not name:
        raise RuntimeError("run_in_experiments: no script named.")
    only = set(_parse_list(params.get("only")))
    try:
        ## Two central scripts of one name refuse every member alike: said
        ## once, before any of them runs.
        single_script(ctx.project.experiment_scripts(), name,
                      f"{ctx.project.name}'s experiment_scripts:", "Experiment")
    except ValueError as exc:
        raise RuntimeError(f"run_in_experiments: {exc}") from None

    members = [m for m in ctx.project.members() if not only or m.name in only]
    failed: list[str] = []
    unknown = only - {m.name for m in ctx.project.members()}
    for missing in sorted(unknown):
        ctx.log(f"  {missing}: not a member of this Project — skipped.")
        failed.append(missing)
    if not members:
        ctx.log("run_in_experiments: no members to run.")
        ctx.failures.extend(failed)
        return

    layouts = {m.name: m for m in layout.members_in(ctx.project.directory)}
    not_run: list[str] = []
    runs: list[tuple] = []
    for member in members:
        prefix = f"  [{member.name}] "
        where = layouts.get(member.name)
        if where is not None and where.blocked:
            ctx.log(f"{prefix}not run — {where.describe()}")
            not_run.append(f"{member.name} ({where.status})")
            continue
        try:
            steps = resolve_experiment_script(member, ctx.project, name)
            member_type = member.type
        except ValueError as exc:
            ## An unknown experiment_type, two scripts of one name: this
            ## member's, so the others still run.
            ctx.log(f"{prefix}FAILED: {exc}")
            failed.append(member.name)
            continue
        if steps is None:
            ctx.log(f"{prefix}no Experiment Script named {name!r} — skipped.")
            failed.append(member.name)
            continue
        problems = experiment_actions.validate_steps(steps, member_type)
        if problems:
            # ADR-0002: a hard error, and the Project's run stops here rather
            # than producing a report that looks complete.
            ctx.failures.extend(failed)
            raise RuntimeError(
                f"{member.name}: script {name!r} cannot run as a "
                f"{member_type.label}:\n  - " + "\n  - ".join(problems)
            )
        runs.append((member, steps, prefix))

    for member, steps, prefix in runs:
        try:
            run_experiment_script(member, steps,
                                  log=lambda m, p=prefix: ctx.log(f"{p}{m}"))
        except Exception as exc:  # noqa: BLE001 - continue-on-error across members
            ctx.log(f"{prefix}FAILED: {exc}")
            failed.append(member.name)

    ctx.failures.extend(failed)
    ## This step's members only: ctx.failures holds every step's, and a
    ## second step that ran everywhere said 0/2 after a first that failed.
    failed_here = sorted({n for n in failed if n in {m.name for m in members}})
    done = len(members) - len(failed_here) - len(not_run)
    line = f"run_in_experiments({name}): {done}/{len(members)} member(s) completed"
    if failed_here:
        line += f"; failed: {', '.join(failed_here)}"
    if not_run:
        line += f"; not run: {', '.join(not_run)}"
    ctx.log(line + ".")


def _exec_render_publication_figures(params: dict, ctx: ProjectRunContext) -> None:
    """Render the Project's curated Publication Figures for every member.

    The curation lives in the **Project's** ``plot_specs.yaml`` — one set of
    Specs and Styles every member renders with. A Project that has curated
    nothing renders nothing: this runs unattended inside a Batch Run, and
    nobody asked for default-spec figures. (A Spec a member still carries
    from the old per-member layout is honoured via the same adoption rule
    the Plot Editor uses.)
    """
    from .. import pubfigures

    fmt = str(params.get("format") or "svg")
    total = 0
    rendered = 0
    members = ctx.project.members()
    for member in members:
        if not pubfigures.adopt_legacy_member_specs(member).plots:
            ctx.log(f"  [{member.name}] nothing curated — skipped.")
            continue
        ctx.log(f"  [{member.name}] publication figures…")
        rendered += 1
        total += len(pubfigures.render_all(
            member, fmt=fmt, log=lambda m, p=member.name: ctx.log(f"  [{p}] {m}")))
    if not rendered:
        ctx.log("render_publication_figures: this Project has no curated "
                "figure specs — nothing rendered. Curate figures in the "
                "Plot Editor first.")
        return
    ctx.log(f"{total} publication figure(s) across {rendered}/{len(members)} member(s).")


def _exec_project_report(params: dict, ctx: ProjectRunContext) -> None:
    from .. import project_report

    formats = tuple(_parse_list(params.get("formats")) or ("pdf", "md"))
    narrative = None
    if params.get("with_narrative"):
        from ..ai import narrative as ai_narrative

        narrative = ai_narrative.generate(ctx.project, log=ctx.log,
                                          provider=params.get("provider") or None)
    written = project_report.write_project_report(
        ctx.project, formats=formats, narrative=narrative, log=ctx.log)
    if not written:
        raise RuntimeError("project_report: nothing was written.")


def _exec_test_across_experiments(_params: dict, ctx: ProjectRunContext) -> None:
    """Test the treatments across the Project's experiments, when
    ``experiment_factor:`` is on (ADR-0001 as amended 2026-12-11).

    Off — the default — it says so and does nothing, so it can sit in every
    built-in script. An unreadable value fails the step: running as though
    it were off would hide a typo in the file.
    """
    from .. import across_experiments

    try:
        across_experiments.run(ctx.project, log=ctx.log)
    except ValueError as exc:
        raise RuntimeError(str(exc)) from None


def _exec_generate_ai_narrative(params: dict, ctx: ProjectRunContext) -> None:
    """Write the AI Narrative and keep it.

    It is saved beside the Project Report (``<project>_narrative.json``) as it
    is generated — a step whose only product was a count in the log did work
    nobody could read.
    """
    from ..ai import narrative as ai_narrative

    # Soft-fail by contract: a provider outage logs and the pipeline continues.
    try:
        result = ai_narrative.generate(ctx.project, log=ctx.log,
                                       provider=params.get("provider") or None)
    except Exception as exc:  # noqa: BLE001
        ctx.log(f"AI narrative skipped: {exc}")
        return
    if result:
        ctx.log(f"AI narrative written for {len(result)} section(s) — saved to "
                f"{ai_narrative.narrative_path(ctx.project).name}.")


PROJECT_ACTIONS: dict[str, Action] = {
    "validate_project": Action(
        key="validate_project",
        title="Validate project",
        description=(
            "Check that every member shares the Project's Experiment Type and "
            "is configured; report divergence without failing on it."
        ),
        category=Category.TOOLS,
        icon_name="validate",
        params=(),
        execute_fn=_exec_validate_project,
    ),
    "run_in_experiments": Action(
        key="run_in_experiments",
        title="Run in experiments",
        description=(
            "Run a named Experiment Script in every Member Experiment "
            "(or just those listed)."
        ),
        category=Category.SCRIPTS,
        icon_name="script",
        params=(
            ParamSpec("script", "string", "Experiment script name", required=True),
            ParamSpec("only", "list", "Only these members (blank = all)"),
        ),
        execute_fn=_exec_run_in_experiments,
    ),
    "render_publication_figures": Action(
        key="render_publication_figures",
        title="Render publication figures",
        description="Write every member's vector Publication Figures.",
        category=Category.PLOTS,
        icon_name="figures",
        params=(
            ParamSpec("format", "choice", "Format", default="svg",
                      choices=("svg", "pdf", "png")),
        ),
        execute_fn=_exec_render_publication_figures,
    ),
    "test_across_experiments": Action(
        key="test_across_experiments",
        title="Test across experiments",
        description=(
            "With 'Treat each experiment as a factor' on: for each Focus two "
            "or more experiments share, a log-rank test stratified by "
            "experiment and a Cox model with the experiment as strata, into "
            "the Project's analysis/. Curves stay per experiment. Off, it "
            "does nothing."
        ),
        category=Category.ANALYZE,
        icon_name="analyze",
        params=(),
        execute_fn=_exec_test_across_experiments,
    ),
    "project_report": Action(
        key="project_report",
        title="Project report",
        description=(
            "Bind one independent section per Focus into "
            "<project>_report.pdf, with the Focus Inventory and, when members' "
            "data-source settings differ, the divergence note."
        ),
        category=Category.ANALYZE,
        icon_name="report",
        params=(
            ParamSpec("formats", "list", "Formats", default="pdf,md"),
            ParamSpec("with_narrative", "bool", "Include AI narrative",
                      default=False),
            ParamSpec("provider", "choice", "Narrative provider", default="",
                      choices=provider_choices(),
                      enabled_when="with_narrative"),
        ),
        execute_fn=_exec_project_report,
    ),
    "generate_ai_narrative": Action(
        key="generate_ai_narrative",
        title="Generate AI narrative",
        description=(
            "Write a per-Focus summary plus a labelled across-Focuses "
            "paragraph, saved as <project>_narrative.json. Summarizes saved "
            "numbers; never computes its own."
        ),
        category=Category.AI,
        icon_name="ai",
        params=(
            ParamSpec("provider", "choice", "Provider", default="",
                      choices=provider_choices()),
        ),
        execute_fn=_exec_generate_ai_narrative,
    ),
}


# ---------------------------------------------------------------------------
# Built-in Project Scripts
# ---------------------------------------------------------------------------

#: The Experiment Script every ``survival_config.yaml`` is created with, and
#: the one the built-in Project Scripts (and so every ``batch`` script) name
#: in ``run_in_experiments``. The two defaults are a pair: a Batch Run works
#: out of the box because the Project's ``batch`` script names this, and
#: every member's file carries it.
DEFAULT_EXPERIMENT_SCRIPT_NAME = "Standard analysis"

BUILTIN_SCRIPTS: dict[str, list[dict]] = {
    "Standard pipeline": [
        {"action": "validate_project"},
        {"action": "run_in_experiments", "script": DEFAULT_EXPERIMENT_SCRIPT_NAME},
        {"action": "render_publication_figures"},
        {"action": "test_across_experiments"},
        {"action": "project_report"},
    ],
    # Preferred for an unattended run: it does not gate on validation, which
    # would fail a Project mid-migration. The test across experiments does
    # nothing unless the Project turns it on (experiment_factor:).
    "Report pipeline": [
        {"action": "run_in_experiments", "script": DEFAULT_EXPERIMENT_SCRIPT_NAME},
        {"action": "render_publication_figures"},
        {"action": "test_across_experiments"},
        {"action": "project_report"},
    ],
}

#: The built-in Experiment Scripts, resolvable by name when neither the
#: Project's central ``experiment_scripts:`` nor the member's own file defines
#: one — which keeps a ``survival_config.yaml`` written before the default was
#: seeded runnable.
BUILTIN_EXPERIMENT_SCRIPTS: dict[str, list[dict]] = {
    DEFAULT_EXPERIMENT_SCRIPT_NAME: [
        {"action": "run_in_focuses"},
        {"action": "run_analysis"},
    ],
}


def default_experiment_script() -> dict:
    """A fresh copy of the default Experiment Script, for seeding a
    ``survival_config.yaml``.

    The experiment-level counterpart of :func:`default_project_script`: written
    into the file rather than left in code so a user reading their config can
    see what the Project's ``batch`` script will run here, and change it.
    """
    return {
        "name": DEFAULT_EXPERIMENT_SCRIPT_NAME,
        "notes": ("Created with the experiment, and what the Project's `batch` "
                  "script runs in every member through run_in_experiments. "
                  "Runs the standard analysis battery once per Focus, each "
                  "into analysis/<focus>/. Edit or replace it in the Script "
                  "Editor; a script of the same name in the Project's central "
                  "experiment_scripts: takes precedence."),
        "steps": [dict(step) for step in
                  BUILTIN_EXPERIMENT_SCRIPTS[DEFAULT_EXPERIMENT_SCRIPT_NAME]],
    }


#: The Project Script every ``project.yaml`` is created with. It is named
#: after what it *is* — the script a Batch Run executes in this Project —
#: rather than after the built-in it was copied from, which hid that.
DEFAULT_PROJECT_SCRIPT_NAME = "batch"


def default_project_script() -> dict:
    """A fresh copy of the default Project Script, for seeding a
    ``project.yaml``.

    A copy, not a shared constant: the caller writes it into a file the user
    then edits. Written out rather than left in code so a user reading their
    ``project.yaml`` can see what a Batch Run will do here, and change it.
    """
    return {
        "name": DEFAULT_PROJECT_SCRIPT_NAME,
        "notes": ("Created with the project, and what a Batch Run runs here "
                  "unless another script is designated. Analyses every member, "
                  "renders their curated publication figures, tests the "
                  "treatments across experiments when 'Treat each experiment "
                  "as a factor' is on, then builds the project report. Edit or "
                  "replace it in the Script Editor — a "
                  "project with no script here fails a Batch Run that "
                  "designates none (the Project card still offers the "
                  "built-ins)."),
        "steps": [dict(step) for step in BUILTIN_SCRIPTS["Report pipeline"]],
    }


def report_pipeline_for(project) -> tuple[list[dict], str | None]:
    """The Report pipeline as it will actually run on *project*.

    The figure step is dropped up front when no member has curated Specs, so
    an unattended run says so before it starts rather than logging a skip per
    member. Returns ``(steps, note)``; *note* explains a dropped step.
    """
    from .. import pubfigures

    steps = list(BUILTIN_SCRIPTS["Report pipeline"])
    ## The curation is the Project's now; a leftover per-member spec still
    ## counts, through the same adoption rule the renderer applies.
    if pubfigures.load_specs(project.directory) or any(
            pubfigures.adopt_legacy_member_specs(m).plots
            for m in project.members()):
        return [dict(s) for s in steps], None
    kept = [dict(s) for s in steps if s.get("action") != "render_publication_figures"]
    return kept, "no curated figure specs in this project — figure step skipped"


def add_across_step(scripts: list) -> bool:
    """Put ``test_across_experiments`` into the Project's ``batch`` script,
    before its ``project_report`` step (last when it has none), unless it is
    there already. Returns whether the script changed.

    What turning the option on in Project design… does, so a Batch Run of a
    Project made before the step existed runs it too. Only ``batch``: any
    other script is the person's own recipe.
    """
    for script in scripts if isinstance(scripts, list) else []:
        if not isinstance(script, dict) or script.get("name") != DEFAULT_PROJECT_SCRIPT_NAME:
            continue
        steps = script.get("steps")
        if not isinstance(steps, list):
            return False
        actions = [step.get("action") if isinstance(step, dict) else None
                   for step in steps]
        if "test_across_experiments" in actions:
            return False
        at = actions.index("project_report") if "project_report" in actions else len(steps)
        steps.insert(at, {"action": "test_across_experiments"})
        return True
    return False


def builtin_steps(name: str) -> list[dict] | None:
    steps = BUILTIN_SCRIPTS.get(name)
    return list(steps) if steps else None


def builtin_names() -> list[str]:
    return list(BUILTIN_SCRIPTS)


def resolve_experiment_script(member, project, name: str) -> list[dict] | None:
    """Resolve an Experiment Script name: the Project's central
    ``experiment_scripts:``, then the member's own ``scripts:``, then the
    built-ins (ADR-0007) — ``None`` when it resolves nowhere.

    Central first, so one recipe really does serve every member. The one
    resolver for every way a script is started — ``run_in_experiments``, the
    Hub's Experiment scripts card — because two rules meant the same name ran
    one recipe from the Hub and another in a Batch Run. *project* may be
    ``None`` for a standalone Experiment Directory.

    Raises ``ValueError`` when the place the name resolves from holds two
    scripts of that name (:func:`single_script`).
    """
    if project is not None:
        script = single_script(project.experiment_scripts(), name,
                               f"{project.name}'s experiment_scripts:", "Experiment")
        if script is not None:
            return list(script.get("steps") or [])
    from ..domain import config as cfgmod

    script = single_script(cfgmod.scripts_of(member.raw_config, "scripts"), name,
                           f"{member.name}'s {cfgmod.CONFIG_FILENAME}", "Experiment")
    if script is not None:
        return list(script.get("steps") or [])
    steps = BUILTIN_EXPERIMENT_SCRIPTS.get(name)
    return list(steps) if steps else None


# ---------------------------------------------------------------------------
# Running
# ---------------------------------------------------------------------------

def _close_figure(_title: str, figure: Any) -> None:
    """Where a quick-look figure goes when nobody is watching: closed, since
    pyplot holds every figure it made until it is (12 were left open after
    four steps in three members)."""
    import matplotlib.pyplot as plt

    plt.close(figure)


def _split_at_bridge(steps: list[dict]) -> tuple[list[dict], dict | None, list[dict]]:
    """``(before, run_in_focuses step or None, after)``."""
    for i, step in enumerate(steps):
        if (step or {}).get("action") == "run_in_focuses":
            return list(steps[:i]), step, list(steps[i + 1:])
    return [], None, list(steps)


def _record_not_applicable(experiment, focus, items: list[tuple[str, str]]) -> None:
    """Merge Not Applicable steps into the Focus's Run Summary.

    Only when this run wrote that summary — a later, unrelated script must not
    rewrite the record of an analysis it did not perform.
    """
    import json

    if not items:
        return
    path = experiment.outputs(focus).summary
    if not path.is_file():
        return
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return
    recorded = payload.setdefault("not_applicable", [])
    seen = {(i.get("action"), i.get("reason")) for i in recorded if isinstance(i, dict)}
    for action, reason in items:
        if (action, reason) not in seen:
            recorded.append({"action": action, "reason": reason})
            seen.add((action, reason))
    path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8",
                    newline="\n")


def run_experiment_script(experiment, steps, log=None, figure=None,
                          focus=None) -> RunContext:
    """Execute an Experiment Script against one Experiment Directory.

    Every step runs under a **Focus**. A ``run_in_focuses`` step splits the
    script: what comes before it runs once, what comes after runs once per
    Focus (every one, or those its ``only:`` names). With no such step the
    script runs under *focus* — the Hub's Active Focus — or, unattended with
    no Focus given, once per Focus: an unattended run that analysed one Focus
    and stayed quiet about the rest would be the silent gap Focuses close.

    Each Focus runs continue-on-error. A step whose Focus Shape does not admit
    it is **Not Applicable** — logged, written into that Focus's Run Summary,
    and the run goes on. A **Blocked Focus** is reported and skipped; its
    member is not blocked. Any other failure stops that Focus only, and is
    raised once every Focus has had its turn, so a Project counts the member
    as failed.
    """
    from ..domain.experiment import BlockedFocusError
    from ..domain.focus import NotApplicable
    from . import actions as experiment_actions

    emit = log or (lambda _m: None)
    steps = list(steps or [])
    problems = experiment_actions.validate_steps(steps, experiment.type)
    if problems:
        raise RuntimeError(
            f"{experiment.name}: this script cannot run as a "
            f"{experiment.type.label}:\n  - " + "\n  - ".join(problems)
        )

    registry = experiment_actions.registry_for(experiment.type)
    ctx = RunContext(
        project_dir=experiment.directory,
        experiment=experiment,
        log=emit,
        figure=figure or _close_figure,
        assume_censored=experiment.type.resolve_assume_censored(experiment.config),
        exclusion_group=experiment.exclusion_group,
    )
    total = len(steps)

    def _run(step: dict, number: int) -> None:
        action = registry[step["action"]]
        emit(f"[{number}/{total}] {action.title}")
        params = {k: v for k, v in step.items() if k != "action"}
        action.execute(params, ctx)

    before, bridge, after = _split_at_bridge(steps)
    if bridge is None and focus is not None:
        targets = [focus]
    else:
        experiment.materialize_focuses()
        targets = experiment.focuses()
        only = experiment_actions._parse_list((bridge or {}).get("only"))
        if only:
            known = {f.name for f in targets}
            for name in only:
                if name not in known:
                    emit(f"  Focus {name!r}: not declared in {experiment.name} — skipped.")
            targets = [f for f in targets if f.name in set(only)]

    ctx.focus = focus if bridge is not None else None
    for i, step in enumerate(before, 1):
        ## The same rule as after the bridge: a step that does not apply here
        ## is said and skipped, and a Blocked Focus is said and stops these
        ## steps. Either used to end the whole script.
        try:
            _run(step, i)
        except NotApplicable as exc:
            emit(f"  Not applicable — {registry[step['action']].title}: {exc.reason}")
        except BlockedFocusError as exc:
            emit(f"  Focus {exc.focus.name!r}: BLOCKED")
            for reason in exc.reasons:
                emit(f"    - {reason}")
            break

    offset = len(before) + (1 if bridge is not None else 0)
    failed: dict[str, str] = {}
    for target in targets:
        record = ctx.focus_log.setdefault(target.name, {
            "not_applicable": [], "blocked": [], "failed": None})
        if len(targets) > 1 or bridge is not None:
            emit(f"── Focus {target.name!r} ──")
        experiment_actions.focus_into(ctx, target)
        ctx.not_applicable = []
        try:
            reasons = experiment.block_reasons(target, ctx.data)
        except Exception:  # noqa: BLE001 - an unreadable design blocks at load
            reasons = []
        if reasons:
            record["blocked"] = [str(r) for r in reasons]
            emit(f"  Focus {target.name!r}: BLOCKED — skipped")
            for reason in reasons:
                emit(f"    - {reason}")
            continue
        for j, step in enumerate(after, offset + 1):
            try:
                _run(step, j)
            except NotApplicable as exc:
                item = (registry[step["action"]].title, exc.reason)
                ctx.not_applicable.append(item)
                emit(f"  Not applicable — {item[0]}: {item[1]}")
            except BlockedFocusError as exc:
                record["blocked"] = [str(r) for r in exc.reasons]
                emit(f"  Focus {target.name!r}: BLOCKED")
                for reason in exc.reasons:
                    emit(f"    - {reason}")
                break
            except Exception as exc:  # noqa: BLE001 - continue-on-error per Focus
                record["failed"] = str(exc)
                failed[target.name] = str(exc)
                emit(f"  Focus {target.name!r}: FAILED: {exc}")
                break
        record["not_applicable"] = list(ctx.not_applicable)
        if ctx.result is not None:
            _record_not_applicable(experiment, target, ctx.not_applicable)

    if failed:
        raise RuntimeError(
            f"{experiment.name}: {len(failed)} Focus(es) failed — "
            + "; ".join(f"{n}: {m}" for n, m in failed.items()))
    return ctx


def run_script(project, steps, log=None, figure=None) -> ProjectRunContext:
    """Execute a Project Script against one Project."""
    emit = log or (lambda _m: None)
    problems = validate_project_steps(steps)
    if problems:
        raise RuntimeError(
            "This Project Script cannot run:\n  - " + "\n  - ".join(problems)
        )

    ctx = ProjectRunContext(project=project, log=emit,
                            figure=figure or (lambda _t, _f: None))
    for i, step in enumerate(steps or [], 1):
        action = PROJECT_ACTIONS[step["action"]]
        emit(f"[{i}/{len(steps)}] {action.title}")
        params = {k: v for k, v in step.items() if k != "action"}
        action.execute(params, ctx)
    if ctx.failures:
        ## Each member once, however many steps it failed in.
        names = sorted(set(ctx.failures))
        emit(f"Completed with {len(names)} member failure(s): {', '.join(names)}")
    return ctx


def validate_project_steps(steps) -> list[str]:
    """Problems that must stop a Project Script before its first step: the
    experiment level's check (:func:`~.spec.step_problems`), over the
    Project registry."""
    return step_problems(steps, PROJECT_ACTIONS, lambda i, key: (
        f"Step {i} uses project action {key!r}, which does not exist. "
        f"Available: {', '.join(sorted(PROJECT_ACTIONS))}."))
