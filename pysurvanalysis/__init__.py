"""pySurvAnalysis — survival analysis pipeline for census-based experiments."""

from importlib.metadata import PackageNotFoundError, version as _pkg_version

# The version comes from git (hatch-vcs, pyproject.toml) and is never typed. It was typed
# twice, here as 0.3.0 and in pyproject.toml as 0.4.0, and the two disagreed.
try:
    __version__: str = _pkg_version("pysurvanalysis")
except PackageNotFoundError:
    __version__ = "unknown"
