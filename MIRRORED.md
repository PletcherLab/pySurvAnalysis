# Mirrored files

pySurvAnalysis duplicates generic UI and scripting code from
[PyTrackingAnalysis](../PyTrackingAnalysis) rather than sharing a package
(see [ADR-0006](docs/adr/0006-duplicate-not-shared-package.md)). Duplication
is the cheaper option today — the two apps' dependency floors conflict
(`pandas>=3.0.2` here, `>=2.2.3` there) and their domains have diverged — but
its cost is drift, and drift that nobody can see is drift nobody fixes.

This file makes it visible. Each row records what was copied, from where, and
at which upstream commit, so a future extraction into a shared package is
mechanical rather than archaeological.

**Upstream baseline:** `PyTrackingAnalysis@8e41914` (2026-08-27), raised from
`@07199a6` by the Project/Experiment creation pass below, itself raised from
`@5499e8a` by the recursive-discovery and UI pass. The `batch`-script rules
(ADR-0007) were re-checked against `@4008526`.

| File here | Upstream path | Relationship |
|---|---|---|
| `pysurvanalysis/report_pkg/model.py` | `pytrackinganalysis/report/model.py` | **verbatim** (module path renamed) |
| `pysurvanalysis/report_pkg/render.py` | `pytrackinganalysis/report/render.py` | verbatim + a `markdown` backend entry |
| `pysurvanalysis/report_pkg/backends/reportlab_backend.py` | same | was verbatim (module path renamed); now + `_start_page`, which collapses consecutive page breaks. Since 2026-11-28 the PDF's Author is this app's own name (`APP_NAME`, pySurv), as upstream's is now pyTrack; it had been the string `"PyTrackingAnalysis"`, copied with the file. Upstream carries the same hazard — a `SectionDivider` emits its own leading `PageBreak` — but no upstream caller writes one in front of a divider, so it has never produced the blank page it produced here. **Worth backporting** |
| `pysurvanalysis/report_pkg/backends/markdown_backend.py` | — | **new here**; a second backend over the same blocks |
| `pysurvanalysis/apps/_hub_tiles.py` | `pytrackinganalysis/apps/_hub_tiles.py` | was verbatim (`Ptrack*` objectNames → `Psurv*`); now + the full dim treatment (background/title/icon), `TilePanel._content_height`, and `TilePanel.cards()` so the Hub can dim a whole panel. `StatusTile.mousePressEvent` now **accepts** a left press instead of passing it to QFrame: an ignored press is re-delivered to every ancestor, and after a sub-tile has swapped panels the Hub's click-away filter judged that late delivery against the new, narrower panel and closed it at once (the Scripts and AI sub-tiles, beyond its width, never showed one). `ClickAwayFilter` also hands the Hub the press's receiver, and `_handle_click_away` hit-tests in window coordinates rather than `QApplication.widgetAt(globalPosition)`, which needs a screen position a Wayland window does not have. Upstream's tile and handler have the same construction. **Worth backporting** |
| `pysurvanalysis/ui/theme.py` | `pytrackinganalysis/ui/theme.py` | vendored earlier; + `surface_colors()`, `Category.AI`, card-label QSS; `apply_theme` installs the tooltip wrapper |
| `pysurvanalysis/ui/tooltips.py` | — | **new here**; an application event filter that shows every tooltip wrapped to 440px (and escaped, so `<focus>` survives) without changing the tooltip text — worth backporting, upstream's long tooltips run off the screen the same way |
| `pysurvanalysis/ui/widgets.py` | `pytrackinganalysis/ui/widgets.py` | vendored earlier; Card paints from `surface_colors()` and now has `set_dimmed`/`restyle`; OutputLog has `append_stream`/`clear_log`; PlotDock has the clear bar; Card has `set_help` (the in-app manual's `?`); PlotDock has `add_corner_widget` (pyflic's name for it), which appends a widget after the clear buttons — the Hub's Recent, Help and theme toggle live there since 2026-11-28. No Errors tab here, so the bar has two clear buttons rather than three |
| `pysurvanalysis/gui_env.py` | `pytrackinganalysis/gui_env.py` | **verbatim** — same toolkit, same Wayland/IBus complaint at startup |
| `pysurvanalysis/ui/icons.py` | `pytrackinganalysis/ui/icons.py` | vendored earlier; survival-specific glyphs added. Since 2026-11-28 also the app's badge under upstream's two names, `render_app_badge` and `app_icon` (16–256 px) — here the badge the Lab Hub shows on this app's card: the glyph in white, centred in 58% of the side, on a rounded square (corner 22%) of the app's colour, with the name, glyph and colour stated once in `pysurvanalysis/__init__.py` and held to `labapp.toml` by `tests/test_app_identity.py` — and `apply_app_identity(app)`, the one call each `main()` makes after its `QApplication` exists: the window icon, and on Windows an AppUserModelID (`PletcherLab.pySurv`) so the taskbar shows the badge and not Python's icon. pyflic and PyTrackingAnalysis were asked for the same badge on the same day, each with its own glyph and colour; this one was written here to the shared numbers, not copied from either, so compare the three before calling any of them verbatim |
| `pysurvanalysis/ui/zoom.py` | `pytrackinganalysis/ui/zoom.py` | vendored earlier; has since grown locally |
| `pysurvanalysis/script_editor/{canvas,inspector,palette,window}.py` | same | vendored earlier; `window.py` is now level-aware, `palette.py` rebuildable |
| `pysurvanalysis/apps/hub.py` | `pytrackinganalysis/apps/hub.py` | **structure ported, body rewritten** — same tile strip and panel model, survival domain, the Analyze and Plots panels as checkboxes over one run button (ADR-0012), `?` help buttons and F1 into the in-app manual, a top-level excepthook that logs instead of aborting; now also the cached recursive scan, batch table with keys/status/red rows/context menu, card dimming, always-lit Batch and Project tiles, tab suppression, stream logging, and the Create/Load ∥ Experiments card pair with a button per state (ADR-0010). The strip is two-tier, converging with upstream's own `_EXPERIMENT_SUBTILES` redesign: a wide Batch/Project/Experiment rank (tile categories matched to upstream's by name — LOAD/NEUTRAL/QC), with QC/Analyze/Plots/Scripts/AI as compact sub-tiles inside the Experiment tile's panel, and the five sub-panels at a narrower width than the container panels. Since the 2026-11-17 pass (ADR-0013), also a **Reference data file…** button under the outside divider, a red `blocked: duplicate` row per duplicate member, a `conflict` fix hint, the referenced path in the "Loaded …" line, and `warning —` lines in Validate YAMLs; upstream shows a broken reference as "no data" plus a Project note and has no duplicate row. Since the 2026-11-27 pass (ADR-0014), also a right-click **Edit About…** on a member row, the shared-About rule in **Copy config from…**, and the meaning-spread lines in Validate YAMLs. Since 2026-11-28 the Hub has no top bar, following pyflic's Hub: the tile strip is the top of the window, the name and badge are the window's own title and icon, and Recent, Help (a `?` icon, tooltip "Help") and the theme toggle are flat tool buttons after the dock's clear buttons. PyTrackingAnalysis was asked for the same layout the same day; the other windows here keep their `TopBar` |
| `pysurvanalysis/apps/plot_editor.py` | `pytrackinganalysis/apps/plot_editor.py` | **structure ported** — same Spec/Style editing model, experiment-level (ADR-0005); `ColorButton` (alpha-aware, "none" = transparent; diverges in `_pick`, which opens an empty swatch opaque and parents the dialog to the window — upstream's alpha-0 start turned every pick into "none", and its swatch stylesheet bled onto the dialog's buttons; and a right-click menu resets a swatch to its automatic value, which upstream has no way back to) and the wheel-transparent `_NoWheelSpin`/`_NoWheelCombo`/`_NoWheelFontCombo` are **near-verbatim**. The style form is grouped into four Cards rather than one QGroupBox column, and the preview renders at widget resolution × device pixel ratio (upstream's is fixed-DPI) |
| `pysurvanalysis/pubfigures.py` | `pytrackinganalysis/pubfigures.py` | **reimplemented** on the same Spec/Style contract for survivorship curves + the At-Risk Band (ADR-0004). `resolve_font_family` is **verbatim**; the per-element font sizes, `text_color`, `line_pt`, `strip_style`/`strip_bg`/`panel_bg` and the outlined-point treatment (`fill` = series, `color` = edge, `stroke` = weight) follow upstream's `PlotStyle`/`_theme_for` field for field. `step_expand` and `point_data` are local — a step curve has knots where a jittered dot plot has none. Now also `ProjectSpecs`/`load_project_specs`/`save_project_specs` — upstream's single project-root `plot_specs.yaml`, adopted here (ADR-0005 amendment) with `specs_root` falling back to a standalone experiment's own directory, plus a `PlotKind` table dispatching the whole Plot Set (series / forest / distribution / interaction) where upstream has one figure shape. `render_all` follows upstream's curated-only rule, but stricter: an empty `plots:` renders nothing here, where upstream falls back to every plot type |
| `pysurvanalysis/script_editor/project_actions.py` | `pytrackinganalysis/script_editor/project_actions.py` | **reimplemented**; no pooling actions, adds the type-registry hard error |
| `pysurvanalysis/domain/batch.py` | `pytrackinganalysis/batch.py` | **reimplemented** on the same contract — structural Batch, lazy `batch.yaml`, `resolve_designated_script` central→own→built-in, no implicit fallback (ADR-0007); now also the recursive walk, `project_kind`, relative-path keys, scoped `run()` (ADR-0009 ← upstream ADR-0011), `designate()` writing the Hub picker's choice, a `batch.yaml` that will not parse listed but refused, and `project_directory` refusing Windows-rooted keys |
| `pysurvanalysis/domain/layout.py` | `pytrackinganalysis/layout.py` | **structure ported, body rewritten** — same `classify`/`members_in` contract and the same "decide with the loader's own rule" principle, but this loader accepts data at the root *or* `data/`, so there is no Unfiled Recording and none of the filing machinery. Its blocked set is no-config / no-data / ambiguous / bad config (a YAML that will not parse); `initializable_dirs` came across for the Initialize picker, with an added `<stem>_figures` suffix rule this app's report backend needs. **Data-location rule ported from `@e91adf5`** (upstream ADR-0018 → [ADR-0013](docs/adr/0013-a-member-may-reference-its-data-file.md)): `DataLocation` (`.referenced`, `.identity` = `normcase(realpath)`), `configured_data_file` (no parse unless the text mentions the key), `resolve_data_file` (`realpath` of the joined path), `data_location` / `require_data_location`, `DataLocationError`, `DataLocations.claim` (the lenient duplicate rule, verbatim), `duplicate_detail`, the `DUPLICATE` status, and `classify` split into `classify` → `_classify(dir, location)` so `members_in` resolves each member once. Diverges: the key is the existing `data_file:`, naming a **file**, where upstream's new `data_folder:` names a folder, so there is no "holds the replicate" refusal and the wrong-kind check is "a folder, not a file"; a `data_file:` *inside* the member folder keeps its old job (Set data file…) with no conflict check; the conflict test is "a file `data_candidates` would offer, in `data/` or at the root, never a hidden one" rather than upstream's xlsx/csv rule; and a conflict gets its own `CONFLICT` status rather than upstream's `ambiguous`, because here `ambiguous` has a one-click fix that would pick a local file. **Local, no upstream counterpart:** a `data/` that exists but cannot be listed is `unreadable` (naming the folder) for the classifier and a `DataLocationError` for the loader, never a fall-through to the root — upstream's loader reads `data/` alone, so it has no root to fall through to; and `data_file_value()`, which **Set data file…** writes through |
| `pysurvanalysis/apps/project_dialogs.py` | `ProjectInfoDialog` + `ExperimentConfigsDialog` in `pytrackinganalysis/apps/hub.py` | **structure ported, body rewritten** — same shared-dialog-for-three-ways-in shape and the same bulk config table. Its group box edits Project Defaults (a seed) rather than a shared design (an authority), so it has no design-conformance half; its bulk dialog offers "Set data file…" where upstream offers a Config Editor, and "Edit config…" hands the YAML to the desktop; "Edit About…" opens `pysurv-config` (ADR-0014). Lives in its own module rather than at the bottom of `hub.py` |
| `pysurvanalysis/report_builder.py` (`_curated_figure`) | `pytrackinganalysis/report_figures.py` | **rule ported, body local** — upstream's report-native figures replace pasted-in analysis PNGs; here the same precedence (curated Publication Figure over the analysis's default PNG, default as the fallback, a failing render never sinking the report) is applied per plot id from the container's `plot_specs.yaml`, rendered through the plotnine path at 200 dpi |
| `pysurvanalysis/about.py` | **pyflic**'s `pyflic/base/about.py` at `30211ab` | **verbatim** — the one file here mirrored from pyflic rather than PyTrackingAnalysis, which keeps the same copy. Differs only in its header and the word "pyflic" before pyflic's ADR numbers; `tests/test_about_mirror.py` pins it with the origin's SHA-256, and `tests/test_about.py` is pyflic's tests with the import changed. Its messages are translated where they are shown (`config.check_about`, `config.about_spread`), never edited here ([ADR-0014](docs/adr/0014-about-describes-the-recording.md)) |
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
  Set and Plot Set to the Hub. This idea originates here; upstream has a
  fixed registry because it has one Experiment Type. It is the first thing to
  backport.
* **The Analyze and Plots panels are checkboxes over one button** (ADR-0012),
  where upstream has a button per action. The ticks are an `omit:` block in
  the experiment's config, so scripts and Batch Runs leave out the same
  things, and every run states what it left out.
* **An in-app manual** (`pysurvanalysis/help/`): an indexed, searchable
  Markdown manual opened by **?** buttons beside actions, card titles and
  checkboxes, by the Hub's Help button and by F1 in every window, each at its
  own page. `doc/user_guide.md` is exported from it. Upstream has none; the
  framework (`help/window.py`, `Card.set_help`) carries over unchanged, the
  pages do not.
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
