# Shared UI and scripting code is duplicated, with a drift manifest

**Superseded in part, 2026-12-10:** for what pyLabKit holds, the Lab Hub's ADR-0012 replaces "copy, don't share". The shell the analysis apps share (the UI kit, the report block model, the tile strip, the worker, the manual's reader, the figure core, the About and Handover code and the rest that `MIRRORED.md` lists at its top) is the library `labkit` (`../pyLabKit`), imported, never copied. The dependency-floor conflict no longer stands in the way: the library requires only PyQt6 and PyYAML, and its optional pandas pin is the lowest the apps use. For code that is this app's own, ported from a sibling (the Script Editor, the Hub's body, `pubfigures.py`'s kinds and builders, the domain), this decision stands, and `MIRRORED.md` is its ledger.

The generic layers this overhaul needs — `ui/` (theme, widgets, zoom, icons),
`script_editor/`, the report block model, the tile strip, `pubfigures.py` —
all exist in PyTrackingAnalysis. We copy them rather than extract a shared
package. Extraction is the theoretically right answer and was rejected for two
concrete reasons: the apps' dependency floors already conflict
(pySurvAnalysis pins `pandas>=3.0.2`, PyTrackingAnalysis `>=2.2.3`), and their
domains have diverged in ways that reach into this code — no pooling,
standalone-first, and type-contributed Hub buttons, none of which exist
upstream. The cost is drift, which is already happening: the `ui/` and
`script_editor/` copies in the two repos differ by 40–60% in size today.

To make that cost visible rather than silent, `MIRRORED.md` lists every
duplicated file with its upstream path and the commit it was copied at, so
drift is reviewable and a future extraction is mechanical.
