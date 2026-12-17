"""Cross-checks between a structured answer and the filename it came from.

Grammar-constrained decoding guarantees the *shape* of the JSON, not that it is true.
A small model can return perfectly valid JSON naming the wrong show, or an episode
number that appears nowhere in the name. These checks catch that class of
hallucination cheaply, with no network lookups:

* every season/episode number must literally occur in the filename
  (season 1 is the one allowed inference, for absolute-numbered anime);
* most of the title's words must occur in the filename (no swapping in a
  translated or "better known" title);
* a year that is not in the filename is dropped rather than trusted.
"""
from __future__ import annotations

import re
import unicodedata

from .rules import split_ext
from .schema import MediaID

STOPWORDS = {"the", "a", "an", "of", "and", "in", "on", "to", "la", "le", "el", "de"}
MIN_TITLE_OVERLAP = 0.6


class GuardError(ValueError):
    """The answer is well-formed but not supported by the filename."""


def _fold(s: str) -> str:
    s = unicodedata.normalize("NFKD", s)
    return "".join(c for c in s if not unicodedata.combining(c)).lower()


def _squash(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", _fold(s))


def numbers_in(name: str) -> set[int]:
    return {int(n) for n in re.findall(r"\d+", split_ext(name)[0])}


def check(media: MediaID, name: str) -> tuple[MediaID, list[str]]:
    """Return (possibly repaired MediaID, notes) or raise GuardError."""
    notes: list[str] = []
    if media.kind == "unknown":
        return media, notes

    nums = numbers_in(name)
    if media.season is not None and media.season != 1 and media.season not in nums:
        raise GuardError(f"season {media.season} does not appear in the filename")
    if media.episodes:
        lo, hi = media.episodes[0], media.episodes[-1]
        missing = [e for e in {lo, hi} if e not in nums]
        if missing:
            raise GuardError(f"episode {missing[0]} does not appear in the filename")

    words = re.findall(r"[a-z0-9]+", _fold(media.title))
    significant = [t for t in words if t not in STOPWORDS] or words
    hay = _squash(split_ext(name)[0])
    found = sum(t in hay for t in significant)
    if not significant or found / len(significant) < MIN_TITLE_OVERLAP:
        raise GuardError(
            f"title '{media.title}' is not taken from the filename "
            f"({found}/{len(significant)} of its words appear); keep the title as the filename spells it"
        )

    if media.year is not None and media.year not in nums:
        notes.append(f"dropped year {media.year}: not in the filename")
        media = media.model_copy(update={"year": None})
    return media, notes
