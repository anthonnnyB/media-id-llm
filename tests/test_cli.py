"""organize/undo end to end on a temp folder, rules mode (no LLM)."""
from mediaid.cli import main


def test_organize_dry_run_apply_and_undo(tmp_path, capsys):
    inbox, lib, manifest = tmp_path / "inbox", tmp_path / "lib", tmp_path / "m.jsonl"
    inbox.mkdir()
    (inbox / "Breaking.Bad.S03E07.720p.HDTV.x264-GRP.mkv").write_text("x")
    (inbox / "The.Matrix.1999.1080p.BluRay.x264-GRP.mkv").write_text("x")
    (inbox / "Show.S01E01.1080p.WEB.exe").write_text("x")
    (inbox / "Paprika.mkv").write_text("x")  # rules abstain; no LLM in rules mode -> review

    main(["organize", str(inbox), str(lib), "--mode", "rules"])
    assert not lib.exists(), "dry run must not touch the disk"

    main(["organize", str(inbox), str(lib), "--mode", "rules", "--apply", "--manifest", str(manifest)])
    assert (lib / "Shows/Breaking Bad/Season 03/Breaking Bad S03E07.mkv").exists()
    assert (lib / "Movies/The Matrix (1999)/The Matrix (1999).mkv").exists()
    assert (inbox / "Show.S01E01.1080p.WEB.exe").exists(), "executables are never moved"
    assert (inbox / "Paprika.mkv").exists()

    main(["undo", str(manifest)])
    assert (inbox / "Breaking.Bad.S03E07.720p.HDTV.x264-GRP.mkv").exists()
    assert (inbox / "The.Matrix.1999.1080p.BluRay.x264-GRP.mkv").exists()
    assert not (lib / "Movies/The Matrix (1999)/The Matrix (1999).mkv").exists()
