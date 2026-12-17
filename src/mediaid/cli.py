"""Command line.

  mediaid identify "Some.Show.S01E02.1080p.mkv" ...      print one JSON result per name
  mediaid organize SRC LIBRARY                          dry run: show planned moves
  mediaid organize SRC LIBRARY --apply                  move files, write an undo manifest
  mediaid undo MANIFEST                                 move them back
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from datetime import datetime
from pathlib import Path

from . import naming, rules
from .config import Settings
from .llm import OllamaClient
from .pipeline import identify


def _client(args) -> OllamaClient | None:
    return None if args.mode == "rules" else OllamaClient(Settings.from_env())


def cmd_identify(args) -> int:
    client, s = _client(args), Settings.from_env()
    for name in args.names:
        res = identify(name, client, mode=args.mode, max_retries=s.max_retries)
        print(res.model_dump_json(exclude={"calls"}))
    return 0


def _candidates(src: Path):
    for p in sorted(src.rglob("*")):
        if p.is_file() and (p.suffix.lower() in rules.VIDEO_EXTS or p.suffix.lower() in rules.EXECUTABLE_EXTS):
            yield p


def cmd_organize(args) -> int:
    src, lib = Path(args.src), Path(args.library)
    client, s = _client(args), Settings.from_env()
    manifest = Path(args.manifest or f"manifests/organize-{datetime.now():%Y%m%d-%H%M%S}.manifest.jsonl")
    moved = review = 0
    for p in _candidates(src):
        res = identify(p.name, client, mode=args.mode, max_retries=s.max_retries)
        if res.status != "identified" or res.media.kind not in ("movie", "episode"):
            review += 1
            print(f"SKIP  {p.name}\n      {res.status}: {'; '.join(res.reasons) or res.media.kind}")
            continue
        dst = lib / naming.target_path(res.media, p.suffix.lower())
        if dst.exists():
            review += 1
            print(f"SKIP  {p.name}\n      target exists: {dst}")
            continue
        print(f"{'MOVE' if args.apply else 'PLAN'}  {p.name}\n   -> {dst}  [{res.source}]")
        if args.apply:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(p), str(dst))
            manifest.parent.mkdir(parents=True, exist_ok=True)
            with manifest.open("a", encoding="utf-8") as f:  # append per file: a crash mid-run still leaves a full undo log
                f.write(json.dumps({"src": str(p), "dst": str(dst)}) + "\n")
        moved += 1
    verb = "moved" if args.apply else "would move (dry run, nothing changed)"
    print(f"\n{verb}: {moved} file(s); {review} left for review")
    if args.apply and moved:
        print(f"undo with: mediaid undo {manifest}")
    return 0


def cmd_undo(args) -> int:
    lines = Path(args.manifest).read_text(encoding="utf-8").splitlines()
    for line in reversed(lines):
        m = json.loads(line)
        src, dst = Path(m["src"]), Path(m["dst"])
        if not dst.exists() or src.exists():
            print(f"skip (moved or replaced since): {dst}")
            continue
        src.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(dst), str(src))
        print(f"restored {src}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="mediaid", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("identify", help="identify names and print JSON")
    p.add_argument("names", nargs="+")
    p.add_argument("--mode", choices=["rules", "llm", "hybrid"], default="hybrid")
    p.set_defaults(fn=cmd_identify)

    p = sub.add_parser("organize", help="plan (or with --apply, do) moves into a Jellyfin library")
    p.add_argument("src")
    p.add_argument("library")
    p.add_argument("--apply", action="store_true", help="actually move files (default is a dry run)")
    p.add_argument("--manifest", help="undo-log path (default manifests/organize-<time>.manifest.jsonl)")
    p.add_argument("--mode", choices=["rules", "llm", "hybrid"], default="hybrid")
    p.set_defaults(fn=cmd_organize)

    p = sub.add_parser("undo", help="reverse an --apply run from its manifest")
    p.add_argument("manifest")
    p.set_defaults(fn=cmd_undo)

    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
