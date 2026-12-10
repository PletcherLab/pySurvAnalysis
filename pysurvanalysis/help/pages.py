"""pySurv's manual: its pages, its contents and its words, as pyLabKit's reader takes them.

A page is ``topics/<topic-id>.md``: Markdown in the subset Qt's text browser renders
(headings, paragraphs, lists, tables, code, emphasis, links). A link to another page is
written ``[text](help:<topic-id>)``. The contents are :mod:`.manifest`'s; reading,
searching and checking the pages is pyLabKit's (:mod:`labkit.help.pages`), through
:data:`MANUAL`. No Qt, so the tests and the export can use it.
"""

from __future__ import annotations

from pathlib import Path

from labkit.help import Contents, HelpLabels, Manual

from .manifest import CHAPTERS, HOME

TOPICS_DIR = Path(__file__).with_name("topics")

#: Every word the manual window and its ``?`` buttons show.
LABELS = HelpLabels(
    window_title="{app} Manual",
    window_title_topic="{app} Manual",
    back="◀ Back",
    forward="Forward ▶",
    search_placeholder="Search the manual…",
    no_matches="No matching pages",
    previous="‹ {title}",
    next="{title} ›",
    no_neighbour="—",
    missing_page=(
        "# {title}\n\nThis page has not been written yet. "
        "Browse the contents on the left, or search."
    ),
    button_tooltip="Help: {title}",
    contents_tip="",
)

#: The manual: an unknown topic opens the contents page (:data:`HOME`).
MANUAL = Manual(
    folder=TOPICS_DIR,
    contents=Contents.from_chapters(CHAPTERS, home=HOME),
    labels=LABELS,
    unknown_opens_home=True,
    default_size=(1000, 720),
)


def page_path(topic: str) -> Path:
    return TOPICS_DIR / f"{topic}.md"
