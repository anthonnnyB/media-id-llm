from mediaid.naming import target_path
from mediaid.schema import MediaID


def test_movie_path():
    m = MediaID(kind="movie", title="Dune: Part Two", year=2024)
    assert str(target_path(m, ".mkv")) == "Movies/Dune - Part Two (2024)/Dune - Part Two (2024).mkv"


def test_episode_path_multi():
    m = MediaID(kind="episode", title="Friends", season=2, episodes=[12, 13])
    assert str(target_path(m, ".mkv")) == "Shows/Friends/Season 02/Friends S02E12-E13.mkv"


def test_absolute_episode_path():
    m = MediaID(kind="episode", title="One Piece", episodes=[1089])
    assert str(target_path(m, ".mkv")) == "Shows/One Piece/One Piece - 1089.mkv"


def test_illegal_characters_removed():
    m = MediaID(kind="movie", title='What? "Really" / No.', year=2001)
    assert str(target_path(m, ".mp4")) == "Movies/What Really No (2001)/What Really No (2001).mp4"
