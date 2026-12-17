"""Jellyfin library paths from a validated MediaID.

Movies/Title (Year)/Title (Year).ext
Shows/Title (Year)/Season 01/Title (Year) S01E02.ext      (multi-episode: S01E02-E03)
Shows/Title/Title - 1089.ext                              (absolute numbering, no season)
"""
from __future__ import annotations

import re
from pathlib import PurePosixPath

from .schema import MediaID

_ILLEGAL = re.compile(r'[<>"/\\|?*\x00-\x1f]')


def safe(s: str) -> str:
    """Filesystem-safe on Linux, Windows and SMB shares."""
    s = s.replace(": ", " - ").replace(":", "-")
    s = _ILLEGAL.sub("", s)
    return " ".join(s.split()).strip(" .")  # trailing dots/spaces break Windows clients


def target_path(media: MediaID, ext: str) -> PurePosixPath:
    if media.kind not in ("movie", "episode"):
        raise ValueError(f"only single movie or episode files get a path, not kind '{media.kind}'")
    name = safe(media.title)
    if not name:
        raise ValueError("title is empty after sanitizing")
    label = f"{name} ({media.year})" if media.year else name
    if media.kind == "movie":
        return PurePosixPath("Movies", label, f"{label}{ext}")
    eps = media.episodes
    if media.season is None:
        num = f"{eps[0]}-{eps[-1]}" if len(eps) > 1 else str(eps[0])
        return PurePosixPath("Shows", label, f"{label} - {num}{ext}")
    code = f"S{media.season:02d}E{eps[0]:02d}" + (f"-E{eps[-1]:02d}" if len(eps) > 1 else "")
    return PurePosixPath("Shows", label, f"Season {media.season:02d}", f"{label} {code}{ext}")
