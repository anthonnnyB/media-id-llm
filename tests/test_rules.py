import pytest

from mediaid import rules


@pytest.mark.parametrize(
    "name, kind, title, year, season, episodes",
    [
        ("Breaking.Bad.S03E07.720p.HDTV.x264-GRP.mkv", "episode", "Breaking Bad", None, 3, [7]),
        ("Friends.S02E12-E13.The.One.After.the.Superbowl.DVDRip.mkv", "episode", "Friends", None, 2, [12, 13]),
        ("Seinfeld.S04E03E04.720p.mkv", "episode", "Seinfeld", None, 4, [3, 4]),
        ("The.Simpsons.1x01.DVDRip.avi", "episode", "The Simpsons", None, 1, [1]),
        ("Fargo.2014.S03E01.1080p.mkv", "episode", "Fargo", 2014, 3, [1]),
        ("24.S02E05.720p.mkv", "episode", "24", None, 2, [5]),
        ("Dark.S01.COMPLETE.1080p.NF.WEB-DL", "series", "Dark", None, 1, []),
        ("The Wire (2002) Season 1 S01 (480p DVD x265)", "series", "The Wire", 2002, 1, []),
        ("Predator.1987.1080p.BluRay.x264-GRP.mkv", "movie", "Predator", 1987, None, []),
        ("2012.2009.1080p.BluRay.x264-GRP.mkv", "movie", "2012", 2009, None, []),
        ("Blade.Runner.2049.2017.1080p.WEB.mkv", "movie", "Blade Runner 2049", 2017, None, []),
        ("Blade.Runner.1982.Final.Cut.1080p.BluRay.mkv", "movie", "Blade Runner", 1982, None, []),
        ("Kill Bill Vol. 1 (2003) [1080p].mkv", "movie", "Kill Bill Vol. 1", 2003, None, []),
        ("Arrival.2016.P.WEB-DL.1O8Op.mkv", "movie", "Arrival", 2016, None, []),
        ("www.Example-Tracker.org  -  Dune Part Two 2024 MULTi 1080p WEB", "movie", "Dune Part Two", 2024, None, []),
    ],
)
def test_parses_unambiguous_names(name, kind, title, year, season, episodes):
    media, why = rules.parse(name)
    assert media is not None, why
    assert (media.kind, media.title, media.year, media.season, media.episodes) == (kind, title, year, season, episodes)


@pytest.mark.parametrize(
    "name",
    [
        "S.W.A.T.2017.S07E03.1080p.mkv",            # dotted acronym
        "L.A.Confidential.1997.1080p.mkv",
        "[SubsGroup] One Piece - 1089 (1080p).mkv",  # absolute numbering
        "Samurai Jack (2001-2017) - 1080p BluRay",   # year range
        "Ghost in the Shell (1995) - 2160p",         # folder: movie or show?
        "Paprika.mkv",                               # nothing to go on
    ],
)
def test_abstains_on_ambiguous_names(name):
    media, why = rules.parse(name)
    assert media is None and why


@pytest.mark.parametrize("name", ["Show.S04E02.1080p.WEB.H264-GRP.exe", "Movie.2023.1080p.scr", "x.lnk"])
def test_executables_rejected(name):
    assert "executable" in rules.reject_reason(name)


def test_videos_and_folders_not_rejected():
    assert rules.reject_reason("Movie.2023.1080p.mkv") is None
    assert rules.reject_reason("Birth.2004.MULTi.1080p.WEB.H264-GRP") is None  # folder: '.H264-GRP' is not an extension


@pytest.mark.parametrize("name", ["New folder (2)", "Multiple files", "Fichiers multiples", "[Tag] Downloads"])
def test_generic_names(name):
    assert rules.is_generic(name)


@pytest.mark.parametrize("name, stripped", [
    ("www.Example-Tracker.org - The.Bear.S03E02.mkv", "The.Bear.S03E02.mkv"),
    ("Example-Tracker.org - The.Bear.S03E02.mkv", "The.Bear.S03E02.mkv"),
    ("Kill.me - Show.S01E02.mkv", "Kill.me - Show.S01E02.mkv"),   # a title, not a website
    ("Mr.Robot.S01E01.mkv", "Mr.Robot.S01E01.mkv"),
])
def test_site_prefix_only_strips_website_names(name, stripped):
    assert rules.strip_site(name) == stripped
