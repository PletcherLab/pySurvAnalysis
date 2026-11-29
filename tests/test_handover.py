"""The person a launcher hands pySurvAnalysis, and the version it states.

``pysurvanalysis/handover.py`` is pyflic's module, copied whole
(``test_handover_mirror.py``); the first two sections below are pyflic's tests of it.
The rest is this package's own use of it: the Hub's title and
``pysurvanalysis version``, the About Editor opened for a person, and the App
Manifest's Window for it.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

import pysurvanalysis
from pysurvanalysis import cli
from pysurvanalysis.handover import clone_commit, take_person, titled, version_answer


@pytest.fixture(scope="module")
def qapp():
    pytest.importorskip("PyQt6")
    from PyQt6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


# --------------------------------------------------------------------------- the person


@pytest.mark.parametrize(
    ("argv", "person", "rest"),
    [
        (["--person", "scott"], "scott", []),
        (["--person=scott"], "scott", []),
        (["/data/A-1", "--person=scott"], "scott", ["/data/A-1"]),
        (["--person", "scott", "/data/A-1"], "scott", ["/data/A-1"]),
        (["/data/A-1"], None, ["/data/A-1"]),
        ([], None, []),
    ],
)
def test_the_option_names_the_person_wherever_it_stands(argv, person, rest):
    assert take_person(argv, environ={}) == (person, rest)


def test_without_the_option_the_person_is_the_environment_variable():
    assert take_person(["/data/A-1"], environ={"LABHUB_PERSON": "ada"}) == ("ada", ["/data/A-1"])


def test_the_option_beats_the_environment_variable():
    assert take_person(["--person=scott"], environ={"LABHUB_PERSON": "ada"})[0] == "scott"


@pytest.mark.parametrize("argv", [["--person="], ["--person", ""], ["--person"]])
def test_an_empty_handle_is_no_person_whatever_the_environment_says(argv):
    assert take_person(argv, environ={"LABHUB_PERSON": "ada"}) == (None, [])


def test_a_title_names_the_person_only_when_there_is_one():
    assert titled("Analysis Hub", "scott") == "Analysis Hub · scott"
    assert titled("Analysis Hub", None) == "Analysis Hub"


# --------------------------------------------------------------------------- the commit


def _git(folder: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(folder), "-c", "user.name=t", "-c", "user.email=t@example.org", *args],
        capture_output=True, text=True, check=True,
    )
    return done.stdout.strip()


@pytest.fixture
def clone(tmp_path):
    """A clone with a package folder at its top and one commit."""
    root = tmp_path / "clone"
    (root / "package").mkdir(parents=True)
    (root / "package" / "__init__.py").write_text("")
    try:
        _git(root, "init", "-q")
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("git is not available")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "one")
    return root


def test_the_commit_is_the_one_checked_out_in_the_clone(clone):
    assert clone_commit(clone / "package") == _git(clone, "rev-parse", "--short", "HEAD")


def test_a_copy_installed_inside_another_repository_reports_no_commit(clone):
    installed = clone / ".venv" / "site-packages" / "package"
    installed.mkdir(parents=True)
    assert clone_commit(installed) is None


def test_outside_a_clone_there_is_no_commit(tmp_path):
    (tmp_path / "package").mkdir()
    assert clone_commit(tmp_path / "package") is None


def test_the_version_answer_carries_the_name_the_version_and_the_commit(clone):
    answer = version_answer("package", "1.2.3", clone / "package")
    assert answer == {
        "name": "package",
        "version": "1.2.3",
        "commit": _git(clone, "rev-parse", "--short", "HEAD"),
    }


# --------------------------------------------------------------------------- this package


def test_the_hub_says_whose_it_is_and_keeps_the_person(qapp):
    from pysurvanalysis.apps.hub import HubWindow

    opened = HubWindow(person="scott")
    try:
        assert opened.windowTitle() == "pySurv — Analysis Hub · scott"
        assert opened.person == "scott"
    finally:
        opened.close()


def test_the_hub_opened_for_nobody_is_titled_with_the_app_name_alone(qapp):
    from pysurvanalysis.apps.hub import HubWindow

    opened = HubWindow()
    try:
        assert opened.windowTitle() == "pySurv — Analysis Hub"
        assert opened.person is None
    finally:
        opened.close()


def test_the_version_is_not_typed():
    assert pysurvanalysis.__version__ not in ("", "unknown", "0.3.0")


def _run(monkeypatch, *args: str) -> int:
    monkeypatch.setattr(sys, "argv", ["pysurvanalysis", *args])
    with pytest.raises(SystemExit) as stopped:
        cli.main()
    return stopped.value.code


def test_version_json_prints_one_json_object(capsys, monkeypatch):
    assert _run(monkeypatch, "version", "--json") == 0
    answer = json.loads(capsys.readouterr().out)
    assert set(answer) == {"name", "version", "commit"}
    assert answer["name"] == "pySurv"
    assert answer["version"] == pysurvanalysis.__version__


def test_version_alone_prints_the_version(capsys, monkeypatch):
    assert _run(monkeypatch, "version") == 0
    assert capsys.readouterr().out.strip() == pysurvanalysis.__version__


def test_the_hub_command_hands_the_person_on(monkeypatch):
    seen = {}

    def hub_main():
        seen["person"], seen["rest"] = take_person(sys.argv[1:], environ={})

    import pysurvanalysis.apps.hub as hub_module

    monkeypatch.setattr(hub_module, "main", hub_main)
    assert _run(monkeypatch, "hub", "/data/A-1", "--person", "scott") == 0
    assert seen == {"person": "scott", "rest": ["/data/A-1"]}


# --------------------------------------------------------------------------- the About Editor
#
# The Lab Hub's wizards open the About Editor on a lifespan's folder for the
# Current Person (2026-11-28). ``pysurv-config`` and ``pysurvanalysis config`` take
# the person as the Hub does; the window's title names them, and a lifespan whose
# About names no experimenter starts with their handle (the starting value itself is
# tested in ``test_about_editor.py``).

ABOUT_EDITOR = "pySurv — About Editor"


@pytest.fixture
def lifespan(tmp_path):
    """A lifespan's folder: a DLife workbook in ``data/`` and a config whose about:
    names no experimenter."""
    from pysurvanalysis.domain import config as cfgmod
    from tests.conftest import write_dlife_workbook

    folder = tmp_path / "R-1"
    write_dlife_workbook(folder / "data" / "R-1.xlsx")
    cfgmod.write_about(folder, {"title": "Replicate 1"})
    return folder


@pytest.fixture
def started(qapp, monkeypatch):
    """Start ``pysurv-config`` or ``pysurvanalysis config`` with an argv and an
    environment, as a launcher would, and return the About Editor it opened, never
    shown."""
    from PyQt6.QtWidgets import QApplication

    from pysurvanalysis.apps import config_editor as module

    opened: list = []

    class Recorded(module.ConfigEditorWindow):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            opened.append(self)

        def show(self):  # the test looks at the window; nobody else has to
            pass

    monkeypatch.setattr(module, "ConfigEditorWindow", Recorded)
    monkeypatch.setattr(module, "apply_theme", lambda *args, **kwargs: None)
    monkeypatch.setattr(QApplication, "exec", lambda *args: 0)
    icon_before = qapp.windowIcon()
    windows: list = []

    def start(argv: list[str], environ: dict[str, str] | None = None):
        monkeypatch.delenv("LABHUB_PERSON", raising=False)
        for key, value in (environ or {}).items():
            monkeypatch.setenv(key, value)
        monkeypatch.setattr(sys, "argv", list(argv))
        if argv[0] == "pysurvanalysis":
            with pytest.raises(SystemExit) as stopped:
                cli.main()
            assert stopped.value.code == 0
        else:
            assert module.main() == 0
        window = opened.pop()
        windows.append(window)
        return window

    yield start
    for window in windows:
        window._confirm_discard = lambda: True
        window.close()
    qapp.setWindowIcon(icon_before)


@pytest.mark.parametrize(
    "argv",
    [
        ["pysurv-config", "{folder}", "--person=scott"],
        ["pysurv-config", "--person=scott", "{folder}"],
        ["pysurv-config", "{folder}", "--person", "scott"],
        ["pysurv-config", "--person", "scott", "{folder}"],
        ["pysurv-config", "--person", "scott", "{workbook}"],
        ["pysurv-config", "{data}", "--person=scott"],
        ["pysurvanalysis", "config", "{folder}", "--person=scott"],
        ["pysurvanalysis", "config", "--person", "scott", "{workbook}"],
    ],
)
def test_the_about_editor_takes_the_person_wherever_the_path_stands(
        started, lifespan, argv):
    """The workbook in data/, or data/ itself, still opens the lifespan's folder."""
    argv = [arg.format(folder=lifespan, data=lifespan / "data",
                       workbook=lifespan / "data" / "R-1.xlsx") for arg in argv]
    window = started(argv)
    assert window.person == "scott"
    assert window.directory == lifespan.resolve()
    assert window.windowTitle() == f"{ABOUT_EDITOR} · scott — R-1"
    assert window.about_form.experimenter.text() == "scott"
    assert not window.is_dirty()


def test_the_about_editors_option_beats_the_environment_variable(started, lifespan):
    window = started(["pysurv-config", str(lifespan), "--person=scott"],
                     {"LABHUB_PERSON": "ada"})
    assert window.person == "scott"
    window = started(["pysurvanalysis", "config", str(lifespan), "--person", "scott"],
                     {"LABHUB_PERSON": "ada"})
    assert window.person == "scott"
    ## An option with an empty handle is nobody, whatever the environment says.
    window = started(["pysurv-config", str(lifespan), "--person="],
                     {"LABHUB_PERSON": "ada"})
    assert window.person is None
    assert window.about_form.experimenter.text() == ""


def test_without_the_option_the_about_editor_takes_the_environment_variable(
        started, lifespan):
    for argv in (["pysurv-config", str(lifespan)],
                 ["pysurvanalysis", "config", str(lifespan)]):
        window = started(argv, {"LABHUB_PERSON": "ada"})
        assert window.person == "ada"
        assert window.windowTitle() == f"{ABOUT_EDITOR} · ada — R-1"
        assert window.about_form.experimenter.text() == "ada"


def test_the_about_editor_opened_for_nobody_is_as_it_always_was(
        started, lifespan, monkeypatch):
    from pysurvanalysis.domain import config as cfgmod

    window = started(["pysurv-config", str(lifespan)])
    assert window.person is None
    assert window.windowTitle() == f"{ABOUT_EDITOR} — R-1"
    assert window.about_form.experimenter.text() == ""
    assert window.about_form.experimenter.toolTip() == ""
    window.about_form.title.setText("Replicate 1, again")
    assert window.save()
    ## No experimenter; the lab's usual values, as before.
    assert cfgmod.load_config(lifespan)["about"] == {
        "title": "Replicate 1, again", "organism": "Drosophila melanogaster",
        "age_at_start": "2-3 days old", "protocol": {"name": "DLife Lifespan"}}

    ## With no folder either, no folder open, as before.
    monkeypatch.chdir(lifespan)
    for argv in (["pysurv-config"], ["pysurvanalysis", "config"]):
        window = started(argv)
        assert window.directory is None
        assert window.person is None
        assert window.windowTitle() == ABOUT_EDITOR


def test_the_about_editors_help_is_printed_with_or_without_a_person(capsys, monkeypatch):
    from pysurvanalysis.apps import config_editor

    monkeypatch.delenv("LABHUB_PERSON", raising=False)
    for argv in (["--help"], ["-h"], ["--person=scott", "--help"]):
        assert config_editor.main(argv) == 0
        out = capsys.readouterr().out
        assert out.startswith("usage: pysurv-config [FOLDER] [--person HANDLE]")
        assert "LABHUB_PERSON" in out


def test_the_about_editors_title_names_the_person_and_keeps_them(qapp, tmp_path, lifespan):
    from pysurvanalysis.apps.config_editor import APP_TITLE, ConfigEditorWindow
    from tests.conftest import write_dlife_workbook

    assert APP_TITLE == ABOUT_EDITOR
    editor = ConfigEditorWindow(person="scott")
    editor._confirm_discard = lambda: True
    try:
        assert editor.windowTitle() == f"{ABOUT_EDITOR} · scott"
        assert editor.about_form.experimenter.text() == "scott"   # no folder yet
        editor.open_folder(lifespan)
        assert editor.windowTitle() == f"{ABOUT_EDITOR} · scott — R-1"
        ## Another folder opened in the same window is still opened for scott.
        other = tmp_path / "R-2"
        write_dlife_workbook(other / "data" / "R-2.xlsx")
        editor.open_folder(other)
        assert editor.person == "scott"
        assert editor.about_form.experimenter.text() == "scott"
        assert editor.windowTitle() == f"{ABOUT_EDITOR} · scott — R-2"
        editor.about_form.title.setText("Replicate 2")
        assert editor.save()
        assert editor.windowTitle() == f"{ABOUT_EDITOR} · scott — R-2"
    finally:
        editor.close()
    nobody = ConfigEditorWindow()
    try:
        assert nobody.windowTitle() == ABOUT_EDITOR
        assert nobody.person is None
    finally:
        nobody.close()


def test_the_config_command_hands_the_person_on(monkeypatch):
    seen = {}

    def config_main(argv):
        seen["person"], seen["rest"] = take_person(argv, environ={})
        return 0

    import pysurvanalysis.apps.config_editor as config_module

    monkeypatch.setattr(config_module, "main", config_main)
    assert _run(monkeypatch, "config", "/data/A-1", "--person", "scott") == 0
    assert seen == {"person": "scott", "rest": ["/data/A-1"]}
    assert _run(monkeypatch, "config", "/data/A-1") == 0
    assert seen == {"person": None, "rest": ["/data/A-1"]}


# --------------------------------------------------------------------------- the App Manifest


def _manifest() -> dict:
    import tomllib

    return tomllib.loads(
        (Path(__file__).resolve().parent.parent / "labapp.toml").read_text(encoding="utf-8"))


def _filled(start: list[str], **values: str | None) -> list[str]:
    """*start* as the Lab Hub fills it in: each ``{name}`` replaced by its value, and
    an argument whose placeholder has no value left out whole."""
    out = []
    for arg in start:
        names = [name for name in values if "{" + name + "}" in arg]
        if any(values[name] is None for name in names):
            continue
        out.append(arg.format(**{name: values[name] for name in names}))
    return out


def test_the_manifest_has_the_about_editor_titled_as_its_window_is():
    from pysurvanalysis.apps.config_editor import APP_TITLE

    window = _manifest()["windows"]["about"]
    assert window["title"] == APP_TITLE == ABOUT_EDITOR
    assert window["start"] == ["pysurv-config", "{folder}", "--person={person}"]
    ## Opened only on a folder: started bare it would open on none.
    assert window["needs_folder"] is True
    assert set(window) == {"title", "start", "needs_folder"}


def test_the_manifests_about_window_opens_the_folder_for_the_person(started, lifespan):
    start = _manifest()["windows"]["about"]["start"]
    window = started(_filled(start, folder=str(lifespan), person="scott"))
    assert window.person == "scott"
    assert window.directory == lifespan.resolve()
    assert window.windowTitle() == f"{ABOUT_EDITOR} · scott — R-1"
    assert window.about_form.experimenter.text() == "scott"
    ## With no Current Person the Lab Hub leaves the option out: for nobody.
    assert _filled(start, folder=str(lifespan), person=None) == [
        "pysurv-config", str(lifespan)]
    window = started(_filled(start, folder=str(lifespan), person=None))
    assert window.person is None
    assert window.windowTitle() == f"{ABOUT_EDITOR} — R-1"
    assert window.about_form.experimenter.text() == ""
