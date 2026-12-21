# Installing and launching

pySurv is a Python application with a Qt interface. It runs on Windows, macOS and Linux, needs **Python 3.13 or later**, and is installed into its own environment with [uv](https://github.com/astral-sh/uv). No separate Qt installation is needed: PyQt6 brings its own.

## Installing

In the lab, the Lab Hub normally does this for you: it fetches pySurv, builds its environment and starts it from its card. The full setup of a computer (what to install, signing in to GitHub, every repository) is in the Lab Hub's user guide, chapter 2, *Setting up a computer* (`PletcherLabHub/docs/user-guide/2-running-the-lab-hub.md`). In short:

1. Install **git** (on Windows, Git for Windows from git-scm.com; on a Mac, type `xcode-select --install` in Terminal) and **uv**, then open a new PowerShell or Terminal window so it finds them:

```
# Windows (PowerShell)
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"

# macOS / Linux
curl -LsSf https://astral.sh/uv/install.sh | sh
```

2. Have a **GitHub account with access to the lab's private repositories**: the Lab Hub, pyLabKit, pyEggs, pyConEx and LabData are private. Ask the person who looks after the lab's software.

3. Make a **Software Folder** on the computer's own disk, and clone pySurv into it beside **pyLabKit**, the library the lab's analysis apps share. The library's folder must be named exactly `pyLabKit`: pySurv finds it at `../pyLabKit`. The commands are the same in PowerShell on Windows and in Terminal on a Mac or Linux:

```
cd C:\LabSoftware            # on a Mac or Linux: cd ~/LabSoftware
git clone -b alpha_trial https://github.com/spletcher1/pyLabKit.git
git clone -b alpha_trial https://github.com/spletcher1/pySurvAnalysis.git
cd pySurvAnalysis
uv sync
```

Keep the Software Folder out of any online, synced folder, such as OneDrive, iCloud Drive (including a Mac's Desktop and Documents when they are synced), Dropbox or Google Drive: syncing makes building and running the apps slow, and can lock or half-sync files. Use `C:\LabSoftware` on Windows, and a folder `LabSoftware` in your home folder on a Mac.

`uv sync` creates a `.venv` folder inside the repository and installs everything the app needs: lifelines (Kaplan-Meier, log-rank, Cox models), statsmodels (the RMST regressions), scipy, numpy and pandas, matplotlib and plotnine (figures), openpyxl (DLife workbooks), reportlab (PDF reports), PyQt6 with its theme and icon packages, PyYAML, and the anthropic and openai client libraries used only by the optional [AI narrative](help:ai-narrative).

## Updating

In the lab, the Lab Hub's **Get the latest** brings every app up to date and rebuilds its environment. By hand, after pulling a newer version (`git pull`, in `pySurvAnalysis` and in `pyLabKit`), run `uv sync` again so the environment matches. Leave out `uv sync --upgrade`: it rewrites `uv.lock`, which the lab keeps as committed so every computer builds the same environment.

## Launching

From the repository folder:

| Command | Opens |
|---|---|
| `uv run pysurv` | The Analysis Hub (also `uv run pysurv-hub`) |
| `uv run pysurv-hub path/to/Project` | The Hub with that Project, Batch folder or Experiment Directory already selected |
| `uv run pysurv-qc path/to/experiment` | The Chamber QC viewer on one experiment |
| `uv run pysurv-plots path/to/experiment` | The Plot Editor on one experiment |
| `uv run pysurv-config path/to/recording` | The About Editor: describe one recording folder in the `about:` section of its `survival_config.yaml` ([details](help:config-about)) |
| `uv run python main.py` | The Hub (the same program, through the script in the repository) |

The Hub opens with nothing selected unless a path is given: choose **Open project…** on the Project panel, or **Recent** to the right of the output area's clear buttons. Everything else — analysis, figures, reports, scripts, batches — is done from the Hub. The same work can also be run without the interface; see [Command-line use](help:command-line).

## On Windows and a Mac

pySurv works the same on Windows, macOS and Linux, and a Project written on one opens on the others. A few things differ:

- **Close a file in Excel before pySurv writes it.** Windows will not let pySurv write a results table, a report's PDF or `qc/remove_chambers.csv` while Excel or a PDF reader has it open. A run that finds one of its tables or figures open stops before it writes anything and names the file, and a task that fails at a file says which one, on its `✘` line in the log; a report whose PDF is open is written as Markdown only; the Chamber QC viewer keeps your clicks and asks you to close the file and save again. See *A file open in Excel* in [Troubleshooting](help:troubleshooting).
- **Names that work everywhere.** A name you give to something new, on any computer, must be one Windows can make: Windows does not allow `< > : " / \ | ? *` in a name, drops a space or a dot at its end, and keeps `CON`, `PRN`, `AUX`, `NUL`, `COM1`–`COM9` and `LPT1`–`LPT9` for devices. So a new member, a new Project folder or a new Focus (whose results go in `analysis/<focus>/`) may not be called `Con`. A folder already on disk is taken as it is. Windows and a Mac do not tell capitals apart either: two Focuses called `Males` and `males` would share one results folder, so pySurv refuses them.
- **Result tables open in Excel as written.** The CSV tables a run writes are UTF-8 with a Byte Order Mark, which tells Excel their encoding, so `25°C` or `χ²` reads correctly when you double-click one.
- **The same file on every computer.** Every text file pySurv writes (a config, a Run Summary, a report's Markdown, a table) ends its lines the same way on Windows, macOS and Linux, so a file saved on one computer differs from the same file saved on another only where its content does.
- **`data_file:` with forward slashes.** A backslash separates folders only on Windows; *Validate YAMLs* warns about one. pySurv itself always writes forward slashes.
- **CSV files from Excel** are read whether saved as *CSV UTF-8* or as plain *CSV (Comma delimited)*.

## The manual

This manual is part of the app. Open it with the **?** button to the right of the Hub's clear buttons or with **F1** in any window (it opens at the page for whatever you are looking at), or with any small **?** button beside a control. A copy of the whole manual is kept in the repository as `doc/user_guide.md`.

## See also
- [Your first analysis](help:quickstart)
- [Command-line use](help:command-line)
- [The Analysis Hub](help:hub)
- [Troubleshooting](help:troubleshooting)
