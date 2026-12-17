"""mediaid: identify messy media filenames for a Jellyfin library.

Rules first, a local LLM only for what the rules can't place, and nothing is ever
renamed from an answer that failed schema validation or the filename cross-checks.
"""
from .schema import Identification, MediaID
from .pipeline import identify

__all__ = ["Identification", "MediaID", "identify"]
__version__ = "0.1.0"
