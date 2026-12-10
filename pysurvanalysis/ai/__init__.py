"""AI narrative subsystem — opt-in, soft-failing, summarizing only.

The providers are pyLabKit's (:mod:`labkit.ai`); the narrative is this package's.
"""

from labkit.ai import Provider, ProviderError

from . import narrative

__all__ = ["Provider", "ProviderError", "narrative"]
