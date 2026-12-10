"""Write the in-app manual out as one document — ``doc/user_guide.md`` and
its PDF — so the copy in the repository is generated, never hand-kept.

    python -m pysurvanalysis.help.export            # doc/user_guide.md + .pdf
    python -m pysurvanalysis.help.export --no-pdf

The writing is pyLabKit's (:mod:`labkit.help.export`), from pySurv's manual. The test
suite checks the Markdown copy matches the pages, so a page edited without re-exporting
is caught rather than left to drift (the old hand-written guide described a command
line that no longer existed).
"""

from __future__ import annotations

from pathlib import Path

from labkit.help import export as _export

from .pages import MANUAL

REPO_DOC = Path(__file__).resolve().parents[2] / "doc"

HEADER = _export.guide_header(
    command="python -m pysurvanalysis.help.export", pages="pysurvanalysis/help/topics/"
)


def manual_markdown() -> str:
    """Every page in manual order behind a linked table of contents; links
    between pages become links within the document."""
    return _export.manual_markdown(MANUAL, header=HEADER)


def main(argv: list[str] | None = None) -> None:
    _export.main(MANUAL, header=HEADER, doc_folder=REPO_DOC, argv=argv,
                 description=__doc__.splitlines()[0])


if __name__ == "__main__":
    main()
