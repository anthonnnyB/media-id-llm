"""Deterministic stage: safety prechecks plus a conservative regex parser.

The parser is meant to be *right or silent*. It handles the common, unambiguous
shapes (Show.S01E02, Title.2019.1080p, Show.S01 packs) and abstains on anything
that has fooled real parsers in practice, returning the reason it abstained. Those
names go to the LLM stage.
"""
from __future__ import annotations

import re
from datetime import date

from .schema import MediaID

VIDEO_EXTS = {
    ".mkv", ".mp4", ".avi", ".m4v", ".mov", ".wmv", ".ts", ".m2ts",
    ".webm", ".mpg", ".mpeg", ".flv", ".ogv",
}
# Executables dressed up as episodes ("Show.S04E02.1080p.WEB.exe") are a real thing on
# public trackers. They are rejected before any parsing, so no stage can ever rename one
# into the library.
EXECUTABLE_EXTS = {".exe", ".scr", ".bat", ".cmd", ".com", ".msi", ".lnk", ".js", ".vbs", ".ps1", ".jar", ".pif"}
NON_VIDEO_EXTS = EXECUTABLE_EXTS | {
    ".zip", ".rar", ".7z", ".iso", ".srt", ".ass", ".sub", ".idx", ".nfo", ".txt", ".url",
    ".jpg", ".jpeg", ".png", ".gif", ".torrent", ".part", ".tmp",
}

# A leading website name: "www.anything.tld - " or a hyphenated "Some-Site.tld - ".
# A bare "Word.me - " is not enough: that is as likely to be the title.
SITE_PREFIX = re.compile(
    r"^\s*(?:www\.[a-z0-9-]+|[a-z0-9]+(?:-[a-z0-9]+)+)\.(?:org|com|net|to|cc|se|io|xyz|me)\s*-+\s*", re.I
)
LEADING_TAG = re.compile(r"^\s*\[[^\]]*\]\s*")
GENERIC_NAME = re.compile(
    r"^(?:new folder(?: \(\d+\))?|multiple files|fichiers multiples|varios archivos|mehrere dateien"
    r"|untitled|videos?|downloads?|sample|movie|episode|complete)$",
    re.I,
)
ACRONYM = re.compile(r"(?<![A-Za-z])(?:[A-Za-z]\.){2,}")
YEAR_RANGE = re.compile(r"(?:19|20)\d{2}\s*-\s*(?:19|20)\d{2}")
YEAR = re.compile(r"(?<![0-9])((?:19|20)\d{2})(?![0-9])")
EPISODE = re.compile(
    r"(?<![a-z0-9])s(?P<s>\d{1,2}) ?e(?P<e>\d{1,4})(?P<more>(?: ?-? ?e\d{1,4})*)(?![0-9])", re.I
)
CROSS_EPISODE = re.compile(r"(?<![a-z0-9])(?P<s>\d{1,2})x(?P<e>\d{2,3})(?![0-9a-z])", re.I)
SEASON = re.compile(r"(?<![a-z0-9])(?:s(?P<s>\d{1,2})(?![0-9e])|season (?P<s2>\d{1,2})(?![0-9]))", re.I)
JUNK = re.compile(
    r"(?:\d{3,4}[pi]|[0-9o]{3,4}p|4k|uhd|hdr(?:10)?\+?|dv|sdr|web(?:-?dl|-?rip)?|blu-?ray|bdrip|brrip"
    r"|b[dr]remux|remux|dvd(?:rip|5|9)?|hdtv|hdrip|x26[45]|h\.?26[45]|hevc|avc|xvid|divx|aac\S*|e?ac3"
    r"|dts\S*|ddp?\S*|truehd|atmos|flac|opus|10bit|8bit|multi|dual(?:-audio)?|dubbed|subbed|complete"
    r"|amzn|nf|hmax|dsnp|atvp|hulu|pcok|korean|french|japanese|german|italian|spanish|hindi|ita|eng"
    r"|final|cut|directors|director's|theatrical|extended|uncut|unrated|remastered|definitive|edition"
    r"|criterion|anniversary|special|imax|limited|proper|repack|internal|hybrid|hc)",
    re.I,
)


def split_ext(name: str) -> tuple[str, str]:
    """('Show.S01E01.1080p', '.mkv'). Folder/release names come back with ext ''."""
    base = re.split(r"[\\/]", name.strip())[-1]
    if "." in base:
        stem, ext = base.rsplit(".", 1)
        ext = "." + ext.lower()
        if ext in VIDEO_EXTS or ext in NON_VIDEO_EXTS:
            return stem, ext
    return base, ""


def reject_reason(name: str) -> str | None:
    """Why this name must never be identified or moved, or None."""
    _, ext = split_ext(name)
    if ext in EXECUTABLE_EXTS:
        return f"'{ext}' is an executable, not a video (fake release?)"
    if ext in NON_VIDEO_EXTS:
        return f"'{ext}' is not a video file"
    return None


def strip_site(name: str) -> str:
    """Drop only a leading website name. Used for the LLM's input: [tags] after it may hold the title or year."""
    return SITE_PREFIX.sub("", name).strip()


def strip_noise(stem: str) -> str:
    """Drop a leading website name and leading [group] tags."""
    s = SITE_PREFIX.sub("", stem)
    while LEADING_TAG.match(s):
        s = LEADING_TAG.sub("", s, count=1)
    return s.strip()


def is_generic(name: str) -> bool:
    return bool(GENERIC_NAME.match(strip_noise(split_ext(name)[0])))


def _words(s: str) -> str:
    """Dots/underscores to spaces, but only where dots are separators ('5.1' and 'Vol. 1' survive)."""
    s = s.replace("_", " ")
    if s.count(".") > s.count(" "):
        s = re.sub(r"(?<!\d)\.|\.(?!\d)", " ", s)
    return " ".join(s.split())


def _clean(t: str) -> str:
    return t.strip(" -([{.,").strip()


def _title_and_year(prefix: str) -> tuple[str, int | None]:
    """'Doctor Who 2005' -> ('Doctor Who', 2005); 'The Wire (2002)' -> ('The Wire', 2002)."""
    t = _clean(prefix)
    m = re.search(r"[ (]((?:19|20)\d{2})\)?$", t)
    if m and _clean(t[: m.start()]):
        return _clean(t[: m.start()]), int(m[1])
    return t, None


def _episodes(first: int, more: str) -> list[int]:
    nums = [int(n) for n in re.findall(r"\d+", more)]
    if "-" in more and len(nums) == 1 and 0 < nums[0] - first < 12:
        return list(range(first, nums[0] + 1))
    return sorted({first, *nums})


def parse(name: str) -> tuple[MediaID | None, str]:
    """Return (MediaID, '') when the name is unambiguous, else (None, why it abstained)."""
    stem, ext = split_ext(name)
    s = strip_noise(stem)
    if ACRONYM.search(s):
        return None, "dotted acronym (S.W.A.T.-style) makes word splitting ambiguous"
    w = _words(s)

    m = EPISODE.search(w) or CROSS_EPISODE.search(w)
    if m:
        title, year = _title_and_year(w[: m.start()])
        if not title:
            return None, "no title before the episode marker"
        eps = _episodes(int(m["e"]), m.groupdict().get("more") or "")
        return MediaID(kind="episode", title=title, year=year, season=int(m["s"]), episodes=eps), ""

    m = SEASON.search(w)
    if m:
        title, year = _title_and_year(w[: m.start()])
        if not title:
            return None, "no title before the season marker"
        return MediaID(kind="series", title=title, year=year, season=int(m["s"] or m["s2"])), ""

    if YEAR_RANGE.search(w):
        return None, "year range: a whole show, or a collection of movies?"

    latest = date.today().year + 1
    for ym in reversed(list(YEAR.finditer(w))):
        year = int(ym[1])
        title = _clean(w[: ym.start()])
        if not title or year > latest:
            continue
        if ext == "" and w[ym.start() - 1 : ym.start()] == "(":
            return None, "folder named 'Title (Year)' could be a movie or a whole show"
        after = re.sub(r"[\[\](){}]", " ", w[ym.end() :]).split()[:2]
        if not after or any(JUNK.fullmatch(t) for t in after):
            return MediaID(kind="movie", title=title, year=year), ""

    return None, "no episode marker and no release year"
