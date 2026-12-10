# pySurv: notes for agents

The user guide is `README.md`; the decisions are in `docs/adr/`.

The shell pySurv shares with the lab's other analysis apps is pyLabKit (`../pyLabKit`, package `labkit`; the Lab Hub's ADR-0012): the About and Handover code, the worker, the UI kit, the reports, the manual's reader, the AI providers, the figure core, the description layer and the test setup. Import it, never copy its code here, and change it by its own `CLAUDE.md`. pySurv's choices for it are listed at the top of `MIRRORED.md`.

## Lab Hub integration: read before changing windows, commands, configs or labels

pySurv is a Lab App: the lab's Lab Hub (`../PletcherLabHub`) opens it from a card and from step-by-step Wizards, and LabData (`../labdata_project`) files what it analyses. Read **`docs/LAB_HUB_INTEGRATION.md`** before you change any of these:
- `labapp.toml`;
- the commands it names, or how they read their arguments;
- the version;
- `survival_config.yaml`, its `about:` section, the DLife workbook's place in `data/`, a member's `data_file:` or a Project's files;
- a button, tab, field or window title the Wizards quote.

In short:
- **`labapp.toml` stays true**, changed in the same commit as what it names. Never rename or remove the Windows `main` and `about` or the Lookup `version`. Keep `needs_folder = true` where it is.
- **The Handover:** `--person HANDLE` / `--person=HANDLE`, then `LABHUB_PERSON`; `--person=` means nobody. A folder is a bare path. Both are read by pyLabKit's `labkit.handover` (`take_person`, `titled`).
- **With nothing handed over, behave exactly as before.** Existing tests pass unedited.
- **A Lookup prints only JSON to stdout.** It writes nothing, gives absolute paths, answers within seconds, and on failure ends stderr with a sentence a person can act on.
- **The version comes from git** (hatch-vcs and uv `cache-keys`), and is never typed. Never create a version tag.
- **One name and one badge:** pySurv, in every window and report. Identifiers (package, commands, keys, columns) never change for it.
- **Carry no copy of another Lab App.** Never import another lab app or add it as a dependency; what the apps share is pyLabKit, and what is still ported from a sibling is listed in `MIRRORED.md`.
- **The files LabData reads or writes here are a shared contract** (`../labdata_project/specs/SOURCE_FORMATS.md`). Change them only together with LabData, and tell Scott.
- **Before renaming a label, search for it:** `grep -rn "Label" ../PletcherLabHub/src/labhub/wizards ../PletcherLabHub/src/labhub/help/content`. If it is quoted there, tell Scott.
- **Never edit `../PletcherLabHub` or `../labdata_project` from here.** Write what they need under **For the Lab Hub** or **For LabData** in your handoff note or changelog entry.
