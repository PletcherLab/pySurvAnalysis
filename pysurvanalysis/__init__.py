"""pySurvAnalysis — survival analysis pipeline for census-based experiments."""

from importlib.metadata import PackageNotFoundError, version as _pkg_version

# The version comes from git (hatch-vcs, pyproject.toml) and is never typed. It was typed
# twice, here as 0.3.0 and in pyproject.toml as 0.4.0, and the two disagreed.
try:
    __version__: str = _pkg_version("pysurvanalysis")
except PackageNotFoundError:
    __version__ = "unknown"

# The app's signature: what the Pletcher Lab's Lab Hub shows on this app's card, and what
# labapp.toml states for it (tests/test_app_identity.py holds the two together). It is
# defined here, beside the version, because `pysurvanalysis version --json` states the
# name and must not import Qt to do it. pyLabKit draws the badge from these three
# (labkit.ui.icons).

#: The app's name as a person reads it, in window titles, dialogs and the manual. The
#: package, its commands and its settings folder keep ``pysurvanalysis`` and ``pysurv``.
APP_NAME = "pySurv"
#: The Font Awesome 5 glyph on the app's badge.
APP_GLYPH = "fa5s.heartbeat"
#: The colour of the app's badge.
APP_COLOR = "#db2777"

# What pyLabKit, the lab's shared shell, needs to know about this app: its name and badge,
# the prefix of its widgets' object names, its settings folder and its Windows identity.
from labkit import appinfo as _appinfo  # noqa: E402

_appinfo.configure(_appinfo.AppInfo(
    name=APP_NAME, package="pysurvanalysis", glyph=APP_GLYPH, color=APP_COLOR,
    object_prefix="Psurv", config_folder="pysurvanalysis",
    windows_app_id="PletcherLab.pySurv"))
