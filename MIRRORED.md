# Mirrored files

> **2026-12-10: survey corrections and four carries.** The Lab Hub's shared-shell
> plan (`../PletcherLabHub/docs/SHARED_SHELL_PLAN.md`, phase 0) found this ledger
> wrong in about a dozen places and four fixes this app lacked. Each corrected row was
> checked against the code: PyTrackingAnalysis `@139fb85` (branch `ddrop`; its
> shell files are the same on `alpha_trial@69acd58`), pyEggAnalysis `@2994cf4`
> and pyflic `@73fb65f`. Carried in, each with its test in
> `tests/test_fixes_g.py` (the narrative's in `tests/test_fixes_d.py`):
> 1. **`apps/common.py`**: the task worker routes output per thread
>    (`route_output`) instead of swapping the whole process's stdout and stderr,
>    plus `shutdown_worker` and a `capture_figures` that is safe when captures
>    overlap. From pyEggAnalysis `@2994cf4`, which has PyTrackingAnalysis's
>    (fixed there in `2106387`). The Hub's `closeEvent` now waits for a running
>    task, as pyEggAnalysis's does.
> 2. **`ui/zoom.py`**: `zoom_by` divides by the current zoom, not
>    `max(1.0, zoom)`, so zooming below 100% stays on the point under the
>    pointer. From PyTrackingAnalysis `@139fb85` (fixed in `2106387`); the same
>    lines are in pyEggAnalysis `@2994cf4` and pyflic `@73fb65f`.
> 3. **`report_builder.write_experiment_report`**: a PDF that fails is logged,
>    and the Markdown is still written. It was `except Exception: pass`. The
>    message is pyEggAnalysis's (`write_report` `@2994cf4`); printing when no log
>    is given is PyTrackingAnalysis's (`render_with_markdown` `@139fb85`).
> 4. **`ai/narrative.load`**: reads with no side effects. It used to rewrite the
>    file, and delete it once empty. From pyEggAnalysis's `load_narrative`
>    `@2994cf4` (`611def0`).

pySurvAnalysis duplicates generic UI and scripting code from
[PyTrackingAnalysis](../PyTrackingAnalysis) rather than sharing a package
(see [ADR-0006](docs/adr/0006-duplicate-not-shared-package.md)). Duplication
is the cheaper option today — the two apps' dependency floors conflict
(`pandas>=3.0.2` here, `>=2.2.3` there) and their domains have diverged — but
its cost is drift, and drift that nobody can see is drift nobody fixes.

This file makes it visible. Each row records what was copied, from where, and
at which upstream commit, so a future extraction into a shared package is
mechanical rather than archaeological.

**Upstream baseline:** two dates, by row.
- **Re-checked on 2026-12-10** against `PyTrackingAnalysis@139fb85` (2026-12-09,
  branch `ddrop`; its shell files are the same at `alpha_trial@69acd58`): the
  report package, `gui_env.py`, `ui/` (`theme`, `settings`, `zoom`,
  `__init__`), `apps/common.py`, the Script Editor and `spec.py`,
  `domain/project.py`, `exclusions.py` (against pyflic) and
  `pubfigures.resolve_font_family`.
- **Every other row** was last compared at `@8e41914` (2026-08-27). That was
  raised from `@07199a6` by the Project/Experiment creation pass below, itself
  raised from `@5499e8a` by the recursive-discovery and UI pass. The
  data-location rule is from `referenced-data@e91adf5`, and the `batch`-script
  rules (ADR-0007) were re-checked against `@4008526`.

| File here | Upstream path | Relationship |
|---|---|---|
| `pysurvanalysis/report_pkg/model.py` | `pytrackinganalysis/report/model.py` | **verbatim** (module path renamed) |
| `pysurvanalysis/report_pkg/__init__.py` | `pytrackinganalysis/report/__init__.py` | **verbatim** (module path renamed) |
| `pysurvanalysis/report_pkg/render.py` | `pytrackinganalysis/report/render.py` | **verbatim** (module path renamed) **minus `render_with_markdown`**. The `markdown` backend entry was added here first. Upstream has had the same entry since `f6e3d2f` (2026-12-01), together with `render_with_markdown`, which writes the PDF and its `.md` copy in one call and prints a PDF that fails. This app's writers (`report_builder.write_experiment_report`, `project_report.write_project_report`) call `render` once per format themselves |
| `pysurvanalysis/report_pkg/backends/__init__.py` | `pytrackinganalysis/report/backends/__init__.py` | **verbatim** (module path renamed) |
| `pysurvanalysis/report_pkg/backends/reportlab_backend.py` | same | was verbatim (module path renamed); now + `_start_page`, which collapses consecutive page breaks. Since 2026-11-28 the PDF's Author is this app's own name (`APP_NAME`, pySurv), as upstream's is now pyTrack; it had been the string `"PyTrackingAnalysis"`, copied with the file. Upstream carries the same hazard — a `SectionDivider` emits its own leading `PageBreak` — but no upstream caller writes one in front of a divider, so it has never produced the blank page it produced here. **Worth backporting** |
| `pysurvanalysis/report_pkg/backends/markdown_backend.py` | — (origin here) | **new here**; a second backend over the same blocks. PyTrackingAnalysis copied it at this app's `f80a497` (its `f6e3d2f`, 2026-12-01), and pyEggAnalysis at `9ce0e5b`. Upstream's copy percent-encodes the figure link (`urllib.parse.quote`), so a figures folder whose name has a space still links; this one writes the bare name. **Worth taking back** |
| `pysurvanalysis/apps/_hub_tiles.py` | `pytrackinganalysis/apps/_hub_tiles.py` | was verbatim (`Ptrack*` objectNames → `Psurv*`); now + the full dim treatment (background/title/icon), `TilePanel._content_height`, and `TilePanel.cards()` so the Hub can dim a whole panel. `StatusTile.mousePressEvent` now **accepts** a left press instead of passing it to QFrame: an ignored press is re-delivered to every ancestor, and after a sub-tile has swapped panels the Hub's click-away filter judged that late delivery against the new, narrower panel and closed it at once (the Scripts and AI sub-tiles, beyond its width, never showed one). `ClickAwayFilter` also hands the Hub the press's receiver, and `_handle_click_away` hit-tests in window coordinates rather than `QApplication.widgetAt(globalPosition)`, which needs a screen position a Wayland window does not have. Upstream's tile and handler have the same construction. **Worth backporting** |
| `pysurvanalysis/ui/theme.py` | `pytrackinganalysis/ui/theme.py` | vendored earlier (`Ptrack*` → `Psurv*`; upstream's was itself pyflic's). `surface_colors()` and `Category.AI` are upstream's too now, so the local additions are two: the card-label rule (every `QLabel` in a `PsurvCard` takes the resolved text colour), and `apply_theme` installing the tooltip wrapper. **Behind upstream's dark theme.** Since `1c624cc` (2026-08-21) upstream takes every surface, text and border colour in its extra QSS from `surface_colors()` (sidebar, cards, top bar, table combos; only the selection highlight stays a palette role), and `5499e8a` (2026-08-22) added Script Editor tile, step and inspector rules this file lacks. Its log font is proportional. Here those rules still read `palette(base)`, `palette(mid)` and `palette(midlight)`, which qdarktheme leaves at light values, and the log is monospace |
| `pysurvanalysis/ui/settings.py` | `pytrackinganalysis/ui/settings.py` | same API (`config_dir`, `load`, `save`, `get`, `set_value`, `add_recent_project`), renamed (folder `pysurvanalysis`), and both read an empty `XDG_CONFIG_HOME` as unset. Diverges: `_DEFAULTS` adds `interactive_plots`; and `save` writes `ui.json` in place, where upstream writes it through `io_utils.atomic_write_text` (since `2106387`, 2026-08-03). An interrupted save here can still leave a half-written file, which `load` replaces with the defaults. This app has no `io_utils` |
| `pysurvanalysis/ui/__init__.py` | `pytrackinganalysis/ui/__init__.py` | same shape, renamed. The exports differ: here `apply_app_identity`, `render_app_badge` and `surface_colors`; upstream has `set_windows_app_id` |
| `pysurvanalysis/ui/tooltips.py` | — | **new here**; an application event filter that shows every tooltip wrapped to 440px (and escaped, so `<focus>` survives) without changing the tooltip text — worth backporting, upstream's long tooltips run off the screen the same way |
| `pysurvanalysis/ui/widgets.py` | `pytrackinganalysis/ui/widgets.py` | vendored earlier; Card paints from `surface_colors()` and now has `set_dimmed`/`restyle`; OutputLog has `append_stream`/`clear_log`; PlotDock has the clear bar; Card has `set_help` (the in-app manual's `?`); PlotDock has `add_corner_widget` (pyflic's name for it), which appends a widget after the clear buttons — the Hub's Recent, Help and theme toggle live there since 2026-11-28. No Errors tab here, so the bar has two clear buttons rather than three |
| `pysurvanalysis/gui_env.py` | `pytrackinganalysis/gui_env.py` | `sanitize_input_method_environment` is **verbatim** (same toolkit, same Wayland/IBus complaint at startup). **Local:** `use_agg_matplotlib` (since `03dc756`, 2026-08-29), which pins pyplot to Agg before anything imports it, so a figure drawn on a worker thread never builds a Qt canvas off the GUI thread. pyEggAnalysis copied this whole file at `9ce0e5b` |
| `pysurvanalysis/apps/common.py` | pyEggAnalysis `pyegganalysis/apps/common.py` at `2994cf4`, which is PyTrackingAnalysis's `apps/common.py` (verbatim + renamed, at `0380772`) | **verbatim but for the worker**, since 2026-12-10. `_SignalIO`, `route_output`, `shutdown_worker` and `capture_figures` are as there, lint comments and one `typing` import aside. `TaskWorker` diverges in two ways. It keeps this app's `figure_ready` signal, emitted for each `(title, figure)` a task returns; the sister apps' worker has neither. And a failure logs its traceback and emits a short `failed` message, where theirs puts the traceback in the message. Until then this was the original vendored worker: its `redirect_stdout` swapped the whole process's output to the log while a task ran, and the Hub did not wait for it on close |
| `pysurvanalysis/ui/icons.py` | `pytrackinganalysis/ui/icons.py` | vendored earlier; survival-specific glyphs added. Since 2026-11-28 also the app's badge under upstream's two names, `render_app_badge` and `app_icon` (16–256 px) — here the badge the Lab Hub shows on this app's card: the glyph in white, centred in 58% of the side, on a rounded square (corner 22%) of the app's colour, with the name, glyph and colour stated once in `pysurvanalysis/__init__.py` and held to `labapp.toml` by `tests/test_app_identity.py` — and `apply_app_identity(app)`, the one call each `main()` makes after its `QApplication` exists: the window icon, and on Windows an AppUserModelID (`PletcherLab.pySurv`) so the taskbar shows the badge and not Python's icon. pyflic and PyTrackingAnalysis were asked for the same badge on the same day, each with its own glyph and colour; this one was written here to the shared numbers, not copied from either, so compare the three before calling any of them verbatim |
| `pysurvanalysis/ui/zoom.py` | `pytrackinganalysis/ui/zoom.py` | vendored earlier. **Origin here:** `ZoomableMarkdownView` and `_ImageScalingBrowser`, which PyTrackingAnalysis copied at this app's `f80a497`, and pyEggAnalysis at `9ce0e5b`. **Was behind** on `ZoomableImageView.zoom_by`: it divided by `max(1.0, zoom)`, so zooming below 100% (Fit is routinely about 0.3) drifted off the point under the pointer. Upstream fixed that in `2106387` (2026-08-03). **Carried on 2026-12-10** from PyTrackingAnalysis `@139fb85`; the same lines are in pyEggAnalysis `@2994cf4` and pyflic `@73fb65f`. **Still behind** on `ZoomableTextView`: upstream's renders through `ui/textformat.py` in a `QTextEdit` (CSVs as tables, prose in the proportional font). This one is a monospace `QPlainTextEdit`, and this app has no `textformat` |
| `pysurvanalysis/script_editor/{canvas,inspector,palette,window}.py` | same | **rewritten.** The same four-pane editor (palette, canvas of step cards, inspector form, YAML preview) under the same class names (`Palette`, `Canvas`, `_StepCard`, `Inspector`, `ScriptEditorWindow`), but the bodies share almost no function with upstream's. `window.py` is level-aware: experiment, Project and central experiment scripts, each over its own registry. `palette.py` is a rebuildable `QListWidget`, not upstream's tiles. **The step format differs:** a step here is flat, `{action: key, <param>: value, …}`, where upstream nests the parameters under `params:` (`{action: key, params: {…}}`). pyEggAnalysis writes flat steps, as this app does. A script cannot move between this app and upstream without converting its steps |
| `pysurvanalysis/script_editor/spec.py` | the top of `pytrackinganalysis/script_editor/actions.py` (`ParamSpec`, `RunContext`, `Action`) | **structure ported, split out.** `ParamSpec` matches upstream's field for field, with two more kinds (`factor`, `factors`). `Action` has upstream's core fields (`key` to `params`, and `execute_fn`) and its `execute`, which merges defaults. It adds `requires` and `check_shape` (Not Applicable under a Focus), has `applicable_formats` where upstream has `applicable_types`, and has no `validate_fn`. `RunContext` is this app's own, and `ProjectRunContext` is new. It is a module of its own so an Experiment Type can declare its Type Actions without importing the analysis stack (ADR-0002) |
| `pysurvanalysis/{apps,script_editor}/__init__.py` | same | a one-line docstring each, worded for this app; nothing else to mirror |
| `pysurvanalysis/apps/hub.py` | `pytrackinganalysis/apps/hub.py` | **structure ported, body rewritten** — same tile strip and panel model, survival domain, the Analyze and Plots panels as checkboxes over one run button (ADR-0012), `?` help buttons and F1 into the in-app manual, a top-level excepthook that logs instead of aborting; now also the cached recursive scan, batch table with keys/status/red rows/context menu, card dimming, always-lit Batch and Project tiles, tab suppression, stream logging, and the Create/Load ∥ Experiments card pair with a button per state (ADR-0010). The strip is two-tier, converging with upstream's own `_EXPERIMENT_SUBTILES` redesign: a wide Batch/Project/Experiment rank (tile categories matched to upstream's by name — LOAD/NEUTRAL/QC), with QC/Analyze/Plots/Scripts/AI as compact sub-tiles inside the Experiment tile's panel, and the five sub-panels at a narrower width than the container panels. Since the 2026-11-17 pass (ADR-0013), also a **Reference data file…** button under the outside divider, a red `blocked: duplicate` row per duplicate member, a `conflict` fix hint, the referenced path in the "Loaded …" line, and `warning —` lines in Validate YAMLs; upstream shows a broken reference as "no data" plus a Project note and has no duplicate row. Since the 2026-11-27 pass (ADR-0014), also a right-click **Edit About…** on a member row, the shared-About rule in **Copy config from…**, and the meaning-spread lines in Validate YAMLs. Since 2026-11-28 the Hub has no top bar, following pyflic's Hub: the tile strip is the top of the window, the name and badge are the window's own title and icon, and Recent, Help (a `?` icon, tooltip "Help") and the theme toggle are flat tool buttons after the dock's clear buttons. PyTrackingAnalysis was asked for the same layout the same day; the other windows here keep their `TopBar`. Since 2026-12-10 `closeEvent` waits for a running task through `shutdown_worker`, as pyEggAnalysis's Hub does at `2994cf4`. It also removes that task's report listener, which the worker's `finished` (blocked while it waits) can no longer remove |
| `pysurvanalysis/apps/plot_editor.py` | `pytrackinganalysis/apps/plot_editor.py` | **structure ported** — same Spec/Style editing model, experiment-level (ADR-0005); `ColorButton` (alpha-aware, "none" = transparent; diverges in `_pick`, which opens an empty swatch opaque and parents the dialog to the window — upstream's alpha-0 start turned every pick into "none", and its swatch stylesheet bled onto the dialog's buttons; and a right-click menu resets a swatch to its automatic value, which upstream has no way back to) and the wheel-transparent `_NoWheelSpin`/`_NoWheelCombo`/`_NoWheelFontCombo` are **near-verbatim**. The style form is grouped into four Cards rather than one QGroupBox column, and the preview renders at widget resolution × device pixel ratio (upstream's is fixed-DPI) |
| `pysurvanalysis/pubfigures.py` | `pytrackinganalysis/pubfigures.py` | **reimplemented** on the same Spec/Style contract for survivorship curves + the At-Risk Band (ADR-0004). `resolve_font_family` is upstream's logic but **not verbatim**: its docstring is reworded, and its filter has one more condition (`if c and c in _INSTALLED_FAMILIES`), so an empty family name is skipped. The per-element font sizes, `text_color`, `line_pt`, `strip_style`/`strip_bg`/`panel_bg` and the outlined-point treatment (`fill` = series, `color` = edge, `stroke` = weight) follow upstream's `PlotStyle`/`_theme_for` field for field. `step_expand` and `point_data` are local — a step curve has knots where a jittered dot plot has none. Now also `ProjectSpecs`/`load_project_specs`/`save_project_specs` — upstream's single project-root `plot_specs.yaml`, adopted here (ADR-0005 amendment) with `specs_root` falling back to a standalone experiment's own directory, plus a `PlotKind` table dispatching the whole Plot Set (series / forest / distribution / interaction) where upstream has one figure shape. `render_all` follows upstream's curated-only rule, but stricter: an empty `plots:` renders nothing here, where upstream falls back to every plot type |
| `pysurvanalysis/script_editor/project_actions.py` | `pytrackinganalysis/script_editor/project_actions.py` | **reimplemented**; no pooling actions, adds the type-registry hard error |
| `pysurvanalysis/domain/batch.py` | `pytrackinganalysis/batch.py` | **reimplemented** on the same contract — structural Batch, lazy `batch.yaml`, `resolve_designated_script` central→own→built-in, no implicit fallback (ADR-0007); now also the recursive walk, `project_kind`, relative-path keys, scoped `run()` (ADR-0009 ← upstream ADR-0011), `designate()` writing the Hub picker's choice, a `batch.yaml` that will not parse listed but refused, and `project_directory` refusing Windows-rooted keys |
| `pysurvanalysis/domain/layout.py` | `pytrackinganalysis/layout.py` | **structure ported, body rewritten** — same `classify`/`members_in` contract and the same "decide with the loader's own rule" principle, but this loader accepts data at the root *or* `data/`, so there is no Unfiled Recording and none of the filing machinery. Its blocked set is no-config / no-data / ambiguous / bad config (a YAML that will not parse); `initializable_dirs` came across for the Initialize picker, with an added `<stem>_figures` suffix rule this app's report backend needs. **Data-location rule ported from `@e91adf5`** (upstream ADR-0018 → [ADR-0013](docs/adr/0013-a-member-may-reference-its-data-file.md)): `DataLocation` (`.referenced`, `.identity` = `normcase(realpath)`), `configured_data_file` (no parse unless the text mentions the key), `resolve_data_file` (`realpath` of the joined path), `data_location` / `require_data_location`, `DataLocationError`, `DataLocations.claim` (the lenient duplicate rule, verbatim), `duplicate_detail`, the `DUPLICATE` status, and `classify` split into `classify` → `_classify(dir, location)` so `members_in` resolves each member once. Diverges: the key is the existing `data_file:`, naming a **file**, where upstream's new `data_folder:` names a folder, so there is no "holds the replicate" refusal and the wrong-kind check is "a folder, not a file"; a `data_file:` *inside* the member folder keeps its old job (Set data file…) with no conflict check; the conflict test is "a file `data_candidates` would offer, in `data/` or at the root, never a hidden one" rather than upstream's xlsx/csv rule; and a conflict gets its own `CONFLICT` status rather than upstream's `ambiguous`, because here `ambiguous` has a one-click fix that would pick a local file. **Local, no upstream counterpart:** a `data/` that exists but cannot be listed is `unreadable` (naming the folder) for the classifier and a `DataLocationError` for the loader, never a fall-through to the root — upstream's loader reads `data/` alone, so it has no root to fall through to; and `data_file_value()`, which **Set data file…** writes through |
| `pysurvanalysis/domain/project.py` | `pytrackinganalysis/project.py` | **reimplemented** on the same contract. A Project is a directory with `project.yaml`, whose immediate subdirectories holding the app's config are its members; it has `is_project_dir`, `unconfigured_dirs`, Project scripts and central experiment scripts. The body is this app's own: no Combined Analysis, no pooling and no mixed model (ADR-0001); `defaults:` is a seed, not a shared design; and members are computed on demand. The data-location rule came across in the 2026-11-17 pass (below) |
| `pysurvanalysis/exclusions.py` | **pyflic**'s `pyflic/base/exclusions.py` (compared at `73fb65f`) | **structure ported, body rewritten.** The same Exclusion Groups in `remove_chambers.csv`, with columns `group`, `chamber`, `note`: pyflic's `dfm_id` is dropped, as a survival chamber has no DFM. The same `read_exclusions` and `write_exclusions` pair; `read_notes` stands for pyflic's `read_exclusion_notes`. Here the file lives in `qc/`: a copy at the root, from before, is read, and carried over on the first write. Chambers are normalised, and an unreadable file raises `ExclusionsUnreadable`. `list_groups` and `chambers_for_group` are local; pyflic's `read_applied` and `read_csv_text` have no counterpart. In this app since `68a4781` (2026-04-25); no pyflic commit was recorded then |
| `pysurvanalysis/apps/project_dialogs.py` | `ProjectInfoDialog` + `ExperimentConfigsDialog` in `pytrackinganalysis/apps/hub.py` | **structure ported, body rewritten** — same shared-dialog-for-three-ways-in shape and the same bulk config table. Its group box edits Project Defaults (a seed) rather than a shared design (an authority), so it has no design-conformance half; its bulk dialog offers "Set data file…" where upstream offers a Config Editor, and "Edit config…" hands the YAML to the desktop; "Edit About…" opens `pysurv-config` (ADR-0014). Lives in its own module rather than at the bottom of `hub.py` |
| `pysurvanalysis/report_builder.py` (`_curated_figure`) | `pytrackinganalysis/report_figures.py` | **rule ported, body local** — upstream's report-native figures replace pasted-in analysis PNGs; here the same precedence (curated Publication Figure over the analysis's default PNG, default as the fallback, a failing render never sinking the report) is applied per plot id from the container's `plot_specs.yaml`, rendered through the plotnine path at 200 dpi |
| `pysurvanalysis/report_builder.py` (`write_experiment_report`) | pyEggAnalysis `report_builder.write_report` at `2994cf4`; PyTrackingAnalysis `report/render.render_with_markdown` at `139fb85` | **rule carried on 2026-12-10.** A PDF that fails is reported and the Markdown is still written. The message is pyEggAnalysis's words ("The PDF report … could not be written (…); writing the Markdown only."), sent to the caller's `log`. With no log it is printed, as upstream does, and the Hub's worker routes that to its log. It was `except Exception: pass`. `project_report.write_project_report` already logged its own |
| `pysurvanalysis/ai/narrative.py` (`load`) | pyEggAnalysis `ai/narrative.load_narrative` at `2994cf4` (`611def0`) | **origin here**: pyEggAnalysis ported the module's structure at `9ce0e5b`. **Rule carried back on 2026-12-10:** a load never writes or deletes. It used to rewrite the file without the paragraphs a re-run had made stale, and delete the file once none was left. Now it leaves them out and leaves the file alone; the next `generate` that writes a paragraph saves a whole new file. The manual's pages say so |
| `pysurvanalysis/about.py` | **pyflic**'s `pyflic/base/about.py` at `30211ab` | **verbatim** — mirrored from pyflic rather than PyTrackingAnalysis, which keeps the same copy (`handover.py` is pyflic's too, and `exclusions.py` is modelled on pyflic's). Differs only in its header and the word "pyflic" before pyflic's ADR numbers; `tests/test_about_mirror.py` pins it with the origin's SHA-256, and `tests/test_about.py` is pyflic's tests with the import changed. Its messages are translated where they are shown (`config.check_about`, `config.about_spread`), never edited here ([ADR-0014](docs/adr/0014-about-describes-the-recording.md)) |
| `pysurvanalysis/handover.py` | **pyflic**'s `pyflic/handover.py` at `e4921bc` (pyflic's `labapp` branch; copied on 2026-11-27, before that commit, which holds the same text) | **verbatim** apart from the note above its docstring; `tests/test_handover_mirror.py` pins the text by its digest. It holds what the three apps agree on with the Pletcher Lab's Lab Hub: the person a launcher hands over (`--person`, then `LABHUB_PERSON`), how a window's title names them, and the answer to `pysurvanalysis version --json`. Change it in pyflic first, then copy, and name the commit copied here and in the file's note |
| `pysurvanalysis/apps/config_editor.py` | `AboutTab` in `pytrackinganalysis/apps/_config_tabs.py` + the changed-on-disk check in `pytrackinganalysis/apps/config_editor.py` (`labdata@0380772`) | **structure ported, body rewritten** — the About form (`AboutForm`: the field order, `run:` read-only, kinds and meanings rows, `section`/`dump`/untouched-is-written-back-as-read, `start_from`/`start_from_file`) follows upstream's `AboutTab` closely; the ask-before-overwrite dialog follows its `_ask_changed_on_disk`, comparing bytes rather than text. Diverges: a window of its own (`pysurv-config`) that edits `about:` alone (upstream's tab is one of four in a whole-file Config Editor); the factor rows are the workbook's discovered factors, fixed for the session, where upstream's follow its Global tab live; a read-only **Design** tab shows the workbook's factors, chambers and ChamberFlags; organism, age at start and protocol name are prefilled with the lab's usual values (upstream prefills the organism alone); and a save with nothing changed writes nothing. Since 2026-11-28 the window can be opened for a person (`--person`, then `LABHUB_PERSON`, through `handover.take_person`): its title names them, and a lifespan whose About names no experimenter starts with their handle, prefilled exactly as the three values above. pyflic's Experiment Editor was given the same change that day, and upstream's Config Editor had it in progress, uncommitted; this one was written here, after pyflic's, so compare before calling them alike |
| `pysurvanalysis/apps/batch_preflight.py` | `pytrackinganalysis/apps/batch_preflight.py` | **structure ported** — same always-shown review modal, tree of Projects → blocked children, reason-matched repair, Rescan, derive-don't-remember check state. Repairs differ (scaffold a config, name a `data_file:`); no Removal Sheet section. `_selected_member` re-reads a row through `members_in` rather than `classify`, so a `duplicate` (a fact about two members) keeps its status and its no-fix tooltip (ADR-0013) |

### The 2026-08-24 pass (`@5499e8a`..`@07199a6`)

Ported: recursive Batch discovery with pruning and relative-path keys, the
Blocked-Experiment concept, the always-shown preflight, the scoped run and its
coverage-aware summary, `StatusTile`'s full dim treatment (background, title
*and* icon), `TilePanel._content_height`, `Card.set_dimmed`/`restyle`,
`OutputLog.append_stream`, the `PlotDock` clear bar, the suppress-tabs switch,
neutral buttons within a panel, "View reports", project-wide YAML validation,
and the panel-flow changes (double-click a member → Analyze; double-click a
Batch row → Project).

### The 2026-08-27 pass (`@07199a6`..`@8e41914`)

Upstream's `Project_Experiment_Updates` reorganised both creation surfaces
around **the three states a folder can be in** — it is one already, it does
not exist, its directory exists but its marker file does not — with the
editor for the open one as a fourth button and Validate on its own full-width
row. Ported: that layout at both levels, the shared create/initialize/edit
dialog, the bulk per-experiment configs dialog, the `Config` column and
`missing` rows in the members table, the double-click-to-scaffold offer, the
type check run *before* a copied config is written, and `initializable_dirs`.
The result is [ADR-0010](docs/adr/0010-three-states-not-three-origins.md),
which explains how the new state buttons sit beside ADR-0008's origin
buttons rather than replacing them.

Not ported: the filing half of upstream's Initialize (there is nothing to
file here — see below), and its "shared design (enforced on every replicate)"
framing, which ADR-0001 forbids.

### The 2026-11-17 pass (`referenced-data@e91adf5`)

Upstream's `referenced-data` branch let a replicate read its recording from a
folder its config names (its ADR-0018). Ported: the rule, from
`pytrackinganalysis/layout.py` and `project.py` at `e91adf5`, into
`domain/layout.py` (row above) and `domain/project.py` (`Project.member_dirs`
applies `DataLocations`; `duplicates()`, `duplicate_notes()` and
`warnings()` stand in for upstream's `duplicates`, `data_locations` and
`warnings` attributes, because this `Project` computes its members on
demand rather than in `__init__`). `domain/batch.py` needed no change, as
upstream's did not: discovery reaches the rule through `project_kind` →
`members_in`. Not ported, because there is nothing here to port it to:
filing (none here), clock repair, Arena's CSV exports, the Config Editor's
Data folder field (no member Config Editor), and `scaffold_replicate_config`'s
key-dropping (here `data_file` is in `NEVER_INHERITED`, and the Hub's
*Copy config from…* — the one place a member's config is copied from
another's — leaves `data_file:` behind, as upstream's scaffold does).

### The 2026-11-27 pass (`about:`, pyflic `30211ab`, PyTrackingAnalysis `labdata@0380772`)

The shared `about:` contract (labdata's P10, P15 for this app). Copied
verbatim: pyflic's `about.py` and its tests (rows above). Ported from
PyTrackingAnalysis's ADR-0019: the About form, Start from another recording…,
the ask-before-overwrite check, scaffolding that carries only the shared
About (here **Copy config from…**), and the Project's meaning-spread warning,
kept out of every report. Local: `save_config` re-reads the file's `about:`
at save time for every writer (upstream's writers each re-read the file
themselves), Windows-1252 configs, and the check against the workbook's
discovered design rather than a design declared in the config.

## Not mirrored — deliberate divergences

* **No pooling anywhere.** `Project` has no combined analysis, no pooled
  statistics, no mixed model (ADR-0001).
* **Standalone experiments load without a Project** (ADR-0003), inverting the
  sister app's ADR-0008.
* **Experiment Types contribute script actions** (ADR-0002), and an Analysis
  Set and Plot Set to the Hub. This idea originates here. Upstream has four
  Experiment Types at `@139fb85` (Custom, Valence, Paired Open Field, and
  DDrop, new on `ddrop` in `785ac10`; `alpha_trial` has three), but still one
  fixed action registry, which its palette filters by each action's
  `applicable_types`: no type contributes an action. It is the first thing to
  backport.
* **The Analyze and Plots panels are checkboxes over one button** (ADR-0012),
  where upstream has a button per action. The ticks are an `omit:` block in
  the experiment's config, so scripts and Batch Runs leave out the same
  things, and every run states what it left out.
* **An in-app manual** (`pysurvanalysis/help/`): an indexed, searchable
  Markdown manual opened by **?** buttons beside actions, card titles and
  checkboxes, by the Hub's Help button and by F1 in every window, each at its
  own page. `doc/user_guide.md` is exported from it. Upstream has had in-app
  help of its own since `0d46607` (2026-08-05): `help/`, with a topic
  registry, a dialog and browser, `?` buttons, and Markdown pages in
  `help/content/`. It is a separate framework; the two share no module. The
  pages stay in each app.
* **Double-clicking a member lands on the Experiment panel**, not Analyze as
  ported in the 2026-08-24 pass: every experiment-level surface acts on the
  Active Focus, and the Experiment panel is where it is chosen or created.
* **Styles are per-figure, not a named shared library.** Upstream's styles
  are named and reusable, with one `default_style` many plots reference; here
  each saved figure carries a style under its own name, and reuse is the
  explicit *Copy style from…*. Direct experience showed the shared object was
  a trap: editing one plot's look silently restyled every other plot
  referencing the same name. `default_style` survives as the seed for a
  figure's first edit, and old files that reference it still resolve.
* **The style vocabulary differs where the figure does.** Upstream styles a
  jittered dot/box plot: `jitter_width`, `mean_style`, `mean_color`, `geom`,
  `p_value_pt`, `facet_width_mm`/`facet_height_mm`. Here the equivalents are
  curve decisions — `point_at` (which knots carry a marker), `censor_shape`
  and `censor_color`, `ci_alpha`, `grid`, and the At-Risk Band's own size and
  times. `point_size`/`point_alpha`/`point_stroke`/`point_fill` and the
  outlined-point mechanics are shared with upstream exactly.
* **The Plot Editor opens on a member; the curation is the Project's**
  (ADR-0005 as amended, matching upstream's project-root `plot_specs.yaml`).
  A member supplies the preview's data; Specs and Styles save to the
  container. Rendering is project-level — its button lives on the Project
  panel and nowhere else, and the Plots tile carries only the Type Actions
  the loaded Experiment Type contributes.
* **No Unfiled Recording, and no filing.** Upstream's loader reads `data/`
  alone, so a recording loose at the experiment root is a repairable blocked
  state and its preflight moves the file. `SurvivalExperiment.data_file`
  searches `data/` *and then* the root, so that state cannot arise here
  (ADR-0009). Roughly half of upstream's `layout.py` — `plan_filing`,
  `file_recording`, `extra_files/`, the YAML-exemption rule protecting
  sidecars from being swept into `data/` — has no counterpart.
* **No Removed Regions and no Removal Sheet** (upstream ADR-0010). The unit
  there is a tracking region and the sidecar is new machinery; here the
  **Exclusion Group** (`qc/remove_chambers.csv`, active group named in
  `survival_config.yaml`) already removes chambers from the analysis
  population and is already stamped on every output. What *was* taken across
  is ADR-0010's **stale rule**: a member whose active Exclusion Group differs
  from the one stamped on its saved run reads "re-run needed" rather than
  showing a date, because those results describe a population nobody asked
  for. The bulk-authoring half (a spreadsheet at the Batch root writing down
  into each member) is the part still worth having, and is not built.
* **No Batch AI narrative.** Upstream synthesises the Projects'
  `ai_narrative.md` files into one at the Batch root. It is a synthesis, not a
  pooling, so ADR-0001 does not forbid it — but this app's AI Narrative is a
  Project-level artifact with no fixed-name companion to glob for, so the
  prerequisite is missing. Worth building on top of one.
* **No whole-file Config Editor for a member.** Upstream needs a whole window
  for `tracking_config.yaml` — a rig and its per-region treatments are not
  hand-editable. A `survival_config.yaml` is a dozen lines, so the Experiment
  configs dialog hands it to the desktop's own YAML editor and offers **Set
  data file…** in the slot upstream gives the editor. That repair (naming one
  of several candidates in `data_file:`) has no upstream counterpart at all,
  because upstream's ambiguous state is unrepairable. The one section a person
  cannot be expected to keep right by hand — `about:`, which a catalogue
  rewrites — has its own window, `pysurv-config` (ADR-0014), reached from the
  members table's right-click and the dialog's **Edit About…**.
* **The Experiments card has six buttons where upstream's has three**
  (ADR-0010). The three state buttons are upstream's; the three below the
  divider are the ways a member arrives from *outside* the Project — ADR-0008's
  two copy-ins and ADR-0013's **Reference data file…** — which upstream has no
  need for: its replicates are always made in place, and a referencing one is
  written by hand or by another tool.
* **Project Defaults are edited as a seed, never as a design.** Upstream's
  `ProjectInfoDialog` edits an authority: facet cutoffs, phase names, counting
  regions and `design.global` keys every replicate is hard-validated against,
  and its copy-config check refuses anything that disagrees. Here the same
  dialog edits `defaults:`, only the Experiment Type is enforced, and
  `Project.type_problems_for` deliberately passes a config whose factors and
  levels diverge (ADR-0001).
* **Upstream's `script_editor/palette.py` height fix does not apply.** That
  fix un-clips a wrapped description inside a custom tile widget; this palette
  is a plain `QListWidget` of one-line items with the description in the
  tooltip, so there is no clipping to fix.

## Keeping this honest

When you copy something new across, add a row. When you edit a file marked
*verbatim*, change its relationship to describe the edit — a row that claims
"verbatim" while the file has diverged is worse than no row at all.
