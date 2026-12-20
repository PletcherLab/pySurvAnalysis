"""The manual's pages on scripts and batches say what is so.

The Lab Hub's batch plan (`docs/BATCH_SCRIPTING_PLAN.md`, work package BS-A6)
fixes pySurv's D21 from its audit (`docs/batch-audit/pysurv.md` there): nine
places that said what was no longer so, and no script page that spoke of
Starvation, DAM recordings or activity. The Lab Hub's Ask Claude Chat answers
from these pages, so a stale one becomes a wrong answer. These tests failed
before the pages were brought up to date.
"""

from __future__ import annotations

from pysurvanalysis.help import pages


def _page(topic: str) -> str:
    return pages.page_path(topic).read_text(encoding="utf-8")


#: What each page said that is no longer so.
STALE = {
    "command-line": [
        "Everything the Hub runs can also be run from a terminal",
        "Default script: `Report pipeline`",
        "or a folder holding one `.xlsx`)",
        "`1` a Focus or Project failed,",
    ],
    "preflight": ["naming a file that does not exist (or a folder)"],
    "script-actions": ["The Standard Lifespan type offers all of them."],
    "script-editor": ["It does not check parameter values"],
    "batch-panel": ["Suppress plot tabs", "suppress-tabs"],
    "hub": ["Suppress plot tabs"],
}


def test_no_script_or_batch_page_says_what_is_no_longer_so():
    for topic, phrases in STALE.items():
        text = _page(topic)
        for phrase in phrases:
            assert phrase not in text, (topic, phrase)


def test_the_command_line_page_lists_every_subcommand_and_input():
    text = _page("command-line")
    for name in ("hub", "qc", "plots", "config", "run", "project", "batch",
                 "upgrade", "version"):
        assert f"| `{name}" in text, name
    assert "--person HANDLE" in text
    assert "DAM monitor files" in text and "worm plate workbook" in text


def test_the_script_pages_speak_of_starvation_dam_and_activity():
    for topic in ("script-actions", "scripts-overview"):
        text = _page(topic)
        for word in ("Starvation", "DAM", "Activity"):
            assert word in text, (topic, word)


def test_the_pages_describe_what_the_windows_now_do():
    assert "## The script check" in _page("preflight")
    assert "while a Batch Run is going" in _page("batch-panel")
    editor = _page("script-editor")
    assert "(unnamed)" in editor
    assert "refuse a name another script at this level already has" in editor
